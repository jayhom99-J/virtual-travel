"""Create static GitHub Pages portfolio without changing any existing work."""
from pathlib import Path
import argparse, json, re, subprocess, shutil
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from html.parser import HTMLParser
from urllib.parse import urlparse, quote

ROOT = Path(__file__).resolve().parent.parent
P = ROOT / "portfolio"
CATEGORIES = {"travel","museum","game","video","gallery","other"}
TZ = ZoneInfo("Asia/Taipei")
def history(path):
    try:
        # Exact path history is enough when names stay stable. No network needed.
        s = subprocess.check_output(["git","log","--format=%cI","--",path],cwd=ROOT,text=True,stderr=subprocess.DEVNULL).splitlines()
        return tuple(datetime.fromisoformat(x).astimezone(TZ).date().isoformat() for x in (s[-1],s[0])) if s else ("","")
    except (subprocess.CalledProcessError,FileNotFoundError): return "",""
class Head(HTMLParser):
    def __init__(self): super().__init__(convert_charrefs=True); self.meta={}; self.title=""; self.in_title=False
    def handle_starttag(self,tag,attrs):
        a=dict(attrs)
        if tag=="title":self.in_title=True
        if tag=="meta" and a.get("name"):self.meta[a["name"].lower()]=a.get("content","")
    def handle_endtag(self,tag):
        if tag=="title":self.in_title=False
    def handle_data(self,data):
        if self.in_title:self.title+=data

def metadata(p):
    # Only examine head, not embedded game images/scripts.
    with p.open(encoding="utf-8-sig",errors="replace") as f:
        text=f.read(262144)
    match=re.search(r"</head\s*>",text,re.I)
    # Some single-file games have large inline styles; title/meta near start.
    stop=match.start() if match else min(len(text), re.search(r"<(?:script|body)\b",text,re.I).start() if re.search(r"<(?:script|body)\b",text,re.I) else len(text))
    h=Head(); h.feed(text[:stop]); return h

def latest_commit(path):
    try:return subprocess.check_output(["git","log","-1","--format=%H","--",path],cwd=ROOT,text=True,stderr=subprocess.DEVNULL).strip()
    except (subprocess.CalledProcessError,FileNotFoundError):return ""

def scan():
    legacy=json.loads((P/"legacy.json").read_text())
    paths=sorted(ROOT.glob("*.html"))+sorted((ROOT/"works").rglob("*.html"))
    out=[]; urls=set()
    for p in paths:
        rel=p.relative_to(ROOT).as_posix()
        if rel=="index.html":continue
        h=metadata(p); m=h.meta; old=legacy.get(rel,{})
        if m.get("portfolio-hidden","").lower() in ("1","true","yes"):continue
        title=m.get("portfolio-title") or old.get("title") or h.title.strip() or p.stem
        cat=m.get("portfolio-category") or old.get("category")
        if cat not in CATEGORIES:
            cat="museum" if "博物館" in title else "travel" if any(x in title for x in ("漫步","漫遊","漫游")) else "game" if any(x in title for x in ("遊戲","賽車","塔防","街機")) else "other"
        first,last=history(rel)
        version_match=re.search(r"\b(?:FINAL\s*V?|V)\s*(\d+\.\d+(?:\.\d+)?)",h.title,re.I)
        row={"title":title,"category":cat,"region":m.get("portfolio-region") or old.get("region","互動作品"),
             "description":m.get("portfolio-description") or old.get("description") or m.get("description",""),
             "version":m.get("portfolio-version") or (version_match.group(1) if version_match else "") or (old.get("version","") if old.get("version_commit") and old["version_commit"]==latest_commit(rel) else ""),
             "date":m.get("portfolio-date") or first,"updated":last,"kind":"local",
             "url":quote(rel,safe="/"),"cover":m.get("portfolio-cover","")}
        out.append(row);urls.add(row["url"])
    for f in [P/"external.md",*sorted((P/"links").glob("*.md"))]:
        if not f.exists():continue
        for i,line in enumerate(f.read_text(encoding="utf-8-sig").splitlines(),1):
            if not line.startswith("|"):continue
            fields=[s.strip() for s in line.strip().strip("|").split("|")]
            if len(fields)!=6: raise ValueError(f"{f.name}:{i}: 需要6欄")
            title,cat,date,url,region,desc=fields
            if title=="名稱" or title.startswith("---"):continue
            if cat not in ("video","gallery"):raise ValueError(f"{f.name}:{i}: 分類須為video或gallery")
            parsed=urlparse(url)
            if parsed.scheme!="https" or not parsed.netloc:raise ValueError(f"{f.name}:{i}: 網址須是HTTPS")
            if url in urls:raise ValueError(f"{f.name}:{i}: 重複網址")
            if date: datetime.strptime(date,"%Y-%m-%d")
            else: date=history(f.relative_to(ROOT).as_posix())[0]
            out.append(dict(title=title,category=cat,date=date,updated="",kind=cat,url=url,region=region,description=desc,version="",cover=""));urls.add(url)
    missing=set(legacy)-{p.relative_to(ROOT).as_posix() for p in paths}
    if missing:raise ValueError(f"原有作品檔案不存在，停止部署以保護舊網址：{sorted(missing)}")
    return out

def build(dest):
    rows=scan()
    data=json.dumps(rows,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c")
    html=(P/"template.html").read_text(encoding="utf-8").replace("/*PORTFOLIO_DATA*/[]",data)
    dest.mkdir(parents=True,exist_ok=True)
    (dest/"index.html").write_text(html,encoding="utf-8")
    (dest/".nojekyll").touch()
    # Only public work files and public assets; do not deploy source registry or workflow.
    allowed={".html",".htm",".js",".mjs",".css",".json",".webp",".png",".jpg",".jpeg",".svg",".gif",".ico",".woff",".woff2",".ttf",".wasm",".mp3",".ogg",".wav",".mp4",".glb",".gltf",".bin"}
    candidates=list(ROOT.iterdir())
    for directory in ("assets","works"):
        candidates+=list((ROOT/directory).rglob("*"))
    for f in candidates:
        if not f.is_file() or f.is_symlink() or f.suffix.lower() not in allowed or f==ROOT/"index.html":continue
        rel=f.relative_to(ROOT)
        if any(x.startswith(".") for x in rel.parts):continue
        target=dest/rel;target.parent.mkdir(parents=True,exist_ok=True);shutil.copyfile(f,target)
            # Add Cloudflare Web Analytics to published work pages
    beacon = re.search(
        r'<script\b[^>]*src\s*=\s*["\']https://static\.cloudflareinsights\.com/beacon\.min\.js["\'][^>]*>\s*</script\s*>',
        html, re.I
    )
    if beacon:
        snippet = ('\n' + beacon.group(0) + '\n').encode('utf-8')
        pages = list(dest.glob('*.html')) + list((dest / 'works').rglob('*.html'))
        for page in pages:
            if page == dest / 'index.html':
                continue
            raw = page.read_bytes()
            if b'static.cloudflareinsights.com/beacon.min.js' in raw:
                continue
            matches = list(re.finditer(rb'</body\s*>', raw, re.I))
            if matches:
                pos = matches[-1].start()
                page.write_bytes(raw[:pos] + snippet + raw[pos:])
    print(f"Generated {len(rows)} entries at {dest}")
    return rows
if __name__=="__main__":
    parser=argparse.ArgumentParser();parser.add_argument("--out",type=Path,default=ROOT/"_site");args=parser.parse_args()
    build(args.out.resolve())
