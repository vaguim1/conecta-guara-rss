#!/usr/bin/env python3
"""Conecta: publish editorial leads (not republished news) from public RSS.
Run in repository root. Only the five pautas-*.xml files may change.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone, timedelta
from email.utils import parsedate_to_datetime, format_datetime
from html import escape, unescape
from pathlib import Path
import re, unicodedata, urllib.request, urllib.parse, xml.etree.ElementTree as ET

SOURCES = [
    ("pautas-g1-eptv.xml", "G1 Ribeirão e Franca / EPTV", "https://g1.globo.com/rss/g1/sp/ribeirao-preto-franca/"),
    ("pautas-cbn-ribeirao.xml", "CBN Ribeirão", "https://cbnribeirao.com.br/feed/"),
    ("pautas-acidadeon-ribeirao.xml", "ACidade ON Ribeirão", "https://www.acidadeon.com/ribeiraopreto/feed/"),
    ("pautas-jornal-da-franca.xml", "Jornal da Franca", "https://www.jornaldafranca.com.br/feed/"),
    ("pautas-tribuna-ituverava.xml", "Tribuna de Ituverava", "https://www.tribunadeituverava.com.br/feed/"),
]
CONTENT = "http://purl.org/rss/1.0/modules/content/"
MEDIA = "http://search.yahoo.com/mrss/"
ET.register_namespace("content", CONTENT)
ET.register_namespace("media", MEDIA)
PORTAL = "https://www.conectaguararegiao.com.br/"
PLACEHOLDER = PORTAL + "uploads/images/2026/12/logo-tema-a.png?v=94123"
LOCAL = re.compile(r"\b(?:guara|ituverava|sao joaquim da barra|orlandia|ipua|miguelopolis|igarapava|nuporanga|sao jose da bela vista|franca|francanos?|francanas?|rifaina|morro agudo|buritizal|aramina|jeriquara|restinga|pedregulho|ribeirao preto|barretos|regiao de franca|regiao de ribeirao|regiao de ituverava|alta mogiana|anhanguera)\b", re.I)
NOW = datetime.now(timezone.utc)
def norm(s):
    return ''.join(c for c in unicodedata.normalize("NFD", unescape(s or "")) if unicodedata.category(c) != "Mn").replace("-", " ").lower()
def date(s):
    try:
        d=parsedate_to_datetime(s); return d.replace(tzinfo=timezone.utc) if d.tzinfo is None else d.astimezone(timezone.utc)
    except (ValueError,TypeError): return None
def make_root(name):
    root=ET.Element("rss",{"version":"2.0"}); channel=ET.SubElement(root,"channel")
    for k,v in (("title","Conecta — Pautas "+name),("link",PORTAL),("description","Referências editoriais para revisão. Não são notícias prontas."),("language","pt-br")): ET.SubElement(channel,k).text=v
    return root,channel
def refresh(src):
    filename,name,url=src; path=Path(filename)
    if path.exists():
        root=ET.parse(path).getroot(); channel=root.find("channel")
        if channel is None: raise ValueError("RSS local inválido")
    else: root,channel=make_root(name)
    known={i.findtext("link") for i in channel.findall("item")}
    with urllib.request.urlopen(urllib.request.Request(url,headers={"User-Agent":"Conecta Guara RSS Reader/1.0"}),timeout=25) as r:
        data=r.read(5_000_001)
    if len(data)>5_000_000: raise ValueError("RSS upstream excede limite")
    upstream=ET.fromstring(data).findall(".//item")
    if not upstream: raise ValueError("Nenhum item RSS encontrado")
    new=[]
    for x in upstream:
        title=" ".join((x.findtext("title") or "").split()); link=(x.findtext("link") or "").strip()
        when=date(x.findtext("pubDate"))
        if not title or not link or not when or when < NOW-timedelta(days=3) or when>NOW+timedelta(hours=2) or link in known: continue
        if urllib.parse.urlsplit(link).scheme not in ("https","http"): continue
        # Do not use category/site name or generic footer as a geographic signal.
        desc=re.sub(r"<[^>]*>", " ", x.findtext("description") or "")
        desc=re.split(r"The post|O post|O artigo|O conteúdo|Leia mais|Apareceu primeiro",desc,flags=re.I)[0][:450]
        probe=norm(title+" "+desc+" "+urllib.parse.urlsplit(link).path.rstrip("/").split("/")[-1])
        probe=re.sub(r"jornal da franca|tribuna de ituverava|g1 ribeirao preto e franca|g1 ribeirao e franca|cbn ribeirao preto|acidade on ribeirao preto", "",probe)
        if re.match(r"(?i)^(assista ao|bom dia cidade|jornal da eptv|eptv[12]$|previsão do tempo hoje)",title): continue
        if name=="Jornal da Franca" and not LOCAL.search(norm(title)): continue
        if not LOCAL.search(probe): continue
        known.add(link); new.append((when,title,link))
    new.sort(reverse=True)
    # Preserve existing GUIDs and actual source dates; no copied bodies/photos.
    for when,title,link in new[:12]:
        item=ET.Element("item")
        for k,v in (("title","PAUTA | "+' '.join(title.split()[:24])),("link",link),("pubDate",format_datetime(when)),("description",f"Pauta em apuração. Referência: {name}. Não publicar sem revisão editorial.")):
            ET.SubElement(item,k).text=v
        ET.SubElement(item,"guid",{"isPermaLink":"false"}).text="pauta:"+link
        ET.SubElement(item,"{"+CONTENT+"}encoded").text=f'<p><strong>PAUTA INTERNA — NÃO PUBLICAR.</strong> Referência de {escape(name)}. Apure o fato, a data e a localidade antes de publicar.</p><p><a href="{escape(link,quote=True)}">Abrir referência original</a>.</p><p>Escreva matéria original e substitua a imagem provisória por material autorizado.</p>'
        ET.SubElement(item,"{"+MEDIA+"}content",{"url":PLACEHOLDER,"medium":"image","type":"image/png","width":"500","height":"140"})
        ET.SubElement(item,"source",{"url":url}).text=name
        channel.append(item)
    if new or not path.exists():
        items=channel.findall("item")
        for i in items: channel.remove(i)
        items.sort(key=lambda i:date(i.findtext("pubDate")) or datetime.min.replace(tzinfo=timezone.utc),reverse=True)
        channel.extend(items[:35])
        stamp=channel.find("lastBuildDate")
        if stamp is None: stamp=ET.Element("lastBuildDate"); channel.insert(4,stamp)
        stamp.text=format_datetime(NOW)
        ET.indent(root,space="  ")
        temp=path.with_suffix(".tmp"); ET.ElementTree(root).write(temp,encoding="utf-8",xml_declaration=True); ET.parse(temp); temp.replace(path)
    return f"{name}: {len(upstream)} lidos, {min(12,len(new))} novos; último item: {upstream[0].findtext('pubDate')}"
def safe(src):
    try:return refresh(src)
    except Exception as ex:return f"ERRO {src[1]}: {type(ex).__name__}: {ex}"
if __name__=="__main__":
    with ThreadPoolExecutor(max_workers=5) as pool:
        results=list(pool.map(safe,SOURCES))
    for line in results: print(line)
    if all(line.startswith("ERRO") for line in results): raise SystemExit(1)
