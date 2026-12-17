#!/usr/bin/env python3
"""Generate deterministic, animated SVG profile cards (Python 3.11+)."""
import argparse
import datetime as dt
import html
import io
import json
import math
import os
import pathlib
import sys
import urllib.error
import urllib.request

ROOT = pathlib.Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "config.json").read_text(encoding="utf-8"))
DATA_FILE = ROOT / "data.json"
DATA = json.loads(DATA_FILE.read_text(encoding="utf-8")) if DATA_FILE.exists() else {}
CARDS = ROOT / "cards"
THEMES = {
    "ice-blue": {
        "dark": ["#0b1424", "#22374f", "#edf6fd", "#a2b9d0", "#13263c", "#214369", "#386ca8", "#67aceb", "#a7dbff"],
        "light": ["#f0f7fe", "#c5d9ed", "#162f49", "#526d89", "#dae7f4", "#b4d0ea", "#72adda", "#377db7", "#1b517f"],
    },
    "red": {
        "dark": ["#1a1118", "#442932", "#fff3f0", "#c5a4ae", "#2d1720", "#592739", "#9b3f50", "#e96c76", "#ffc3bd"],
        "light": ["#fff4f2", "#e5c8c7", "#391c23", "#845e62", "#f2dedb", "#edb8b4", "#de8a8e", "#b64456", "#752837"]
    },
    "green": {
        "dark": ["#0c1b17", "#203b2e", "#e4fff0", "#9bbbac", "#12281e", "#20563c", "#2e8658", "#56ca83", "#a1f0b4"],
        "light": ["#f0faf2", "#c0dec9", "#163e2a", "#51735d", "#d6eadb", "#a8dab8", "#66bf8a", "#2f8d55", "#1b5938"]
    }
}
FONT = "ui-monospace, SFMono-Regular, Consolas, Liberation Mono, monospace"
PIXEL = {
    "A": ["01110","10001","10001","11111","10001","10001","10001"],
    "B": ["11110","10001","10001","11110","10001","10001","11110"],
    "O": ["01110","10001","10001","10001","10001","10001","01110"],
    "R": ["11110","10001","10001","11110","10100","10010","10001"],
    "N": ["10001","11001","10101","10011","10001","10001","10001"],
}
def esc(s): return html.escape(str(s), quote=True)
def api(path, token="", payload=None):
    url = path if path.startswith("https://") else "https://api.github.com" + path
    headers = {"Accept":"application/vnd.github+json","User-Agent":"SimpleAnarchist-profile-cards"}
    if token: headers["Authorization"] = "Bearer " + token
    body = None if payload is None else json.dumps(payload).encode()
    if body: headers["Content-Type"]="application/json"
    req = urllib.request.Request(url, data=body, headers=headers)
    with urllib.request.urlopen(req, timeout=25) as r:
        return json.load(r)

def online_refresh():
    user = CONFIG["username"]
    token = os.environ.get("GITHUB_TOKEN","")
    # Use public REST endpoints; an Actions token may be repository-scoped.
    def public_get(path):
        if token:
            try: return api(path, token)
            except urllib.error.HTTPError as e:
                if e.code not in (401,403,404): raise
        return api(path)
    try:
        repos, page = [], 1
        while True:
            batch = public_get(f"/users/{user}/repos?type=owner&per_page=100&page={page}")
            repos += [r for r in batch if not r.get("private")]
            if len(batch) < 100: break
            page += 1
        DATA["public_repos"] = len(repos)
        DATA["stars"] = sum(r["stargazers_count"] for r in repos)
        langs = {}
        for repo in repos:
            if repo.get("fork"): continue
            raw = public_get(f"/repos/{user}/{repo['name']}/languages")
            for name, size in raw.items(): langs[name] = langs.get(name,0)+size
        DATA["language_bytes"] = langs
    except Exception as e:
        print(f"Public repository data could not refresh: {type(e).__name__}", file=sys.stderr)
    if token:
        query = """query($login:String!) { user(login:$login) { contributionsCollection {
 totalCommitContributions totalIssueContributions totalPullRequestContributions
 contributionCalendar { totalContributions weeks { contributionDays { date contributionCount } } }
 } } }"""
        try:
            response = api("/graphql", token, {"query":query,"variables":{"login":user}})
            if response.get("errors"): raise RuntimeError("GraphQL query declined")
            coll = response["data"]["user"]["contributionsCollection"]
            calendar = coll["contributionCalendar"]
            DATA["contributions"] = {
                "commits":coll["totalCommitContributions"],
                "issues":coll["totalIssueContributions"],
                "prs":coll["totalPullRequestContributions"],
                "total":calendar["totalContributions"],
                "weeks":[[{"date":d["date"],"count":d["contributionCount"]} for d in w["contributionDays"]] for w in calendar["weeks"]]
            }
        except Exception as e:
            print(f"Contribution calendar unavailable: {type(e).__name__}; preserving last valid data.", file=sys.stderr)
    if CONFIG.get("avatar")=="github":
        try:
            from PIL import Image, ImageOps
            # Public avatar request deliberately carries no GitHub token.
            with urllib.request.urlopen(CONFIG["avatar_url"], timeout=25) as r:
                img = Image.open(io.BytesIO(r.read()))
            img = ImageOps.fit(img.convert("L"), (40,40), method=Image.Resampling.LANCZOS)
            img = ImageOps.autocontrast(img)
            DATA["avatar_pixels"] = [round(p/255*4) for p in img.getdata()]
        except Exception as e:
            print(f"Avatar unavailable: {type(e).__name__}; using last valid pixels or monogram.", file=sys.stderr)
    DATA_FILE.write_text(json.dumps(DATA,indent=2,ensure_ascii=False)+"\n",encoding="utf-8")

class Canvas:
    def __init__(self,w,h,mode,title):
        self.w,self.h,self.mode = w,h,mode
        self.bg,self.border,self.text,self.muted,*self.shades = THEMES[CONFIG["theme"]][mode]
        self.accent=self.shades[-1]
        self.items=[f'<title>{esc(title)}</title>',
          '<style>text{font-family:'+FONT+'} .live{animation:appear 12s infinite both;animation-delay:var(--d,0s)} @keyframes appear{0%{opacity:.13} 12%,86%{opacity:1} 95%,100%{opacity:.13}} .sweep{animation:scan 12s infinite; opacity:.6} @keyframes scan{0%,100%{opacity:0;transform:translateX(0)} 20%{opacity:.7} 52%{opacity:0;transform:translateX(490px)}} @media(prefers-reduced-motion:reduce){.live,.sweep{animation:none}.sweep{display:none}}</style>']
        self.rect(1,1,w-2,h-2,self.bg,rx=19,stroke=self.border)
        # discreet HUD corners
        for xx in (18,w-34):
            self.rect(xx,18,16,2,self.shades[2])
            self.rect(xx,18,2,14,self.shades[2])
    def rect(self,x,y,w,h,fill,rx=0,stroke=None,delay=None):
        style=f' class="live" style="--d:{delay:.2f}s"' if delay is not None else ""
        border=f' stroke="{stroke}"' if stroke else ""
        self.items.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{rx}" fill="{fill}"{border}{style}/>')
    def txt(self,x,y,s,size=18,color=None,weight=400,anchor="start"):
        self.items.append(f'<text x="{x}" y="{y}" fill="{color or self.text}" font-size="{size}" font-weight="{weight}" text-anchor="{anchor}">{esc(s)}</text>')
    def line(self,x1,y1,x2,y2,col=None,width=1):
        self.items.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="{col or self.border}" stroke-width="{width}"/>')
    def heading(self,name,subtitle=""):
        self.rect(35,27,10,10,self.accent,rx=2)
        self.txt(57,39,name,19,weight=700)
        if subtitle:self.txt(self.w-35,39,subtitle,13,self.muted,anchor="end")
        self.line(35,55,self.w-35,55)
    def cell(self,x,y,s,level,delay=None):self.rect(x,y,s,s,self.shades[min(4,max(0,level))],rx=2,delay=delay)
    def save(self,name):
        p=CARDS/f"{name}-{self.mode}.svg"
        p.write_text(f'<svg xmlns="http://www.w3.org/2000/svg" width="{self.w}" height="{self.h}" viewBox="0 0 {self.w} {self.h}">'+"".join(self.items)+"</svg>\n",encoding="utf-8")

def render(mode):
    c = Canvas(1200,360,mode,"Boran - Computer Vision & AI Developer")
    c.txt(41,43,"SIMPLEANARCHIST / PROFILE",14,c.muted,700)
    c.txt(1159,43,"VISION SYSTEMS  ●",14,c.accent,700,"end")
    c.line(41,59,1159,59)
    # 40x40 pixel avatar or hand-designed BA monogram on a square grid.
    av=DATA.get("avatar_pixels") if CONFIG["avatar"]=="github" else None
    if not isinstance(av,list) or len(av)!=1600: av=None
    for iy in range(40):
        for ix in range(40):
            if av is not None: v=av[iy*40+ix] if mode=="dark" else 4-av[iy*40+ix]
            else:
                # 17x21 BA mark, centered in 40x40 pixel canvas.
                yy=(iy-9)//3
                xx=(ix-3)//3
                if 0<=yy<7 and 0<=xx<11 and xx!=5:
                    glyph=PIXEL["B" if xx<5 else "A"]
                    v=4 if glyph[yy][xx if xx<5 else xx-6]=="1" else 0
                else: v=1 if (ix*13+iy*7)%19==0 else 0
            c.cell(42+ix*6.5,76+iy*6.5,5.4,v,((ix+iy)%15)*.045 if v else None)
    c.line(326,91,326,316)
    x0,y0,step=356,105,17
    for chidx,ch in enumerate(CONFIG["name"]):
        glyph=PIXEL.get(ch)
        if not glyph:continue
        for y,row in enumerate(glyph):
            for x,char in enumerate(row):
                v=4 if char=="1" else (1 if (x*3+y*7+chidx)%6==0 else 0)
                c.cell(x0+(chidx*6+x)*step,y0+y*step,14,v,(chidx*6+x)*.045+y*.035 if char=="1" else None)
    c.txt(358,258,CONFIG["role"],20,weight=700)
    c.txt(358,290,"Python  /  OpenCV  /  YOLO  /  PyTorch  /  CUDA",15,c.muted)
    c.txt(358,323,"@"+CONFIG["username"],15,c.accent,700)
    c.save("header")
    c=Canvas(1200,286,mode,"Hakkımda"); c.heading("git log --graph / about","Aktif öğrenme ve geliştirme")
    for i,item in enumerate(CONFIG["about"]):
        y=91+i*48
        if i<3:c.line(49,y,49,y+48,c.shades[2],3)
        c.cell(44,y-6,11,4 if i==0 else 2,i*.17)
        c.txt(76,y,item["title"],17,weight=700)
        c.txt(76,y+19,item["detail"],14,c.muted)
        if i==0:c.txt(1142,y,"HEAD → main",14,c.accent,700,"end")
    c.save("about")
    c=Canvas(1200,250,mode,"Teknoloji seti");c.heading("tech stack","Geliştirme araçları")
    for i,item in enumerate(CONFIG["stack"]):
        x=36+(i%6)*189;y=75+(i//6)*81
        c.rect(x,y,175,67,c.shades[0],rx=9,stroke=c.border)
        c.rect(x+10,y+10,47,47,c.shades[1],rx=7,delay=i*.065)
        c.txt(x+33.5,y+39,item["tag"],13,c.accent,700,"middle")
        c.rect(x+66,y+17,6,6,item["color"],rx=1)
        c.txt(x+77,y+36,item["name"],14,weight=700)
    c.save("stack")
    c=Canvas(1200,265,mode,"GitHub istatistikleri");c.heading("github / metrics","Herkese açık veriler")
    contrib=DATA.get("contributions") or {}
    stats=[("DEPOLAR",DATA.get("public_repos")),("STAR",DATA.get("stars")),("COMMIT · 1Y",contrib.get("commits")),("PR · 1Y",contrib.get("prs")),("ISSUE · 1Y",contrib.get("issues"))]
    maxvalue=max([v for _,v in stats if isinstance(v,int)]+[1])
    for i,(label,num) in enumerate(stats):
        x=35+i*226
        c.rect(x,76,215,157,c.shades[0],rx=10,stroke=c.border)
        c.txt(x+13,99,label,12,c.muted,700)
        c.txt(x+13,143,num if num is not None else "—",36,weight=700)
        level=0 if num is None or num==0 else max(1,round(10*math.log1p(num)/math.log1p(maxvalue)))
        for j in range(10):c.cell(x+13+j*18,172,14,3 if j<level else 0,j*.06 if j<level else None)
        c.txt(x+13,218,"Veri bekleniyor" if num is None else "GitHub",12,c.muted)
    c.save("stats")
    c=Canvas(1200,262,mode,"Programlama dilleri");c.heading("languages / source bytes","Kamuya açık, fork olmayan depolar")
    lang=sorted((DATA.get("language_bytes") or {}).items(),key=lambda a:-a[1])
    total=sum(v for _,v in lang)
    if not total:
        for i in range(100):c.cell(37+(i%20)*13,79+(i//20)*13,10,0)
        c.txt(36,183,"Dil verisi ilk GitHub Actions çalışmasında hesaplanır.",18,c.muted)
    else:
        lang=lang[:5]+([("Other",sum(v for _,v in lang[5:]))] if len(lang)>5 else [])
        exact=[100*v/total for _,v in lang]
        counts=[math.floor(v) for v in exact]
        for i in sorted(range(len(exact)),key=lambda i:exact[i]-counts[i],reverse=True)[:100-sum(counts)]:counts[i]+=1
        colors=[c.shades[-1],c.shades[-2],c.shades[-3],"#d9a65d","#8b83c6","#8795a1"]
        idx=0
        for k,(name,num) in enumerate(lang):
            for _ in range(counts[k]):
                c.rect(35+(idx%25)*19,79+(idx//25)*19,16,16,colors[k],rx=2,delay=(idx%25)*.035)
                idx+=1
            x=555+(k//3)*307;y=89+(k%3)*40
            c.rect(x,y-11,12,12,colors[k],rx=2)
            c.txt(x+22,y,name,16,weight=700)
            c.txt(x+229,y,f"{num*100/total:.1f}%",15,c.muted,anchor="end")
        c.txt(35,191,"100 kare ≈ 100% kod baytı",15,c.muted)
    c.save("languages")
    c=Canvas(1200,257,mode,"Contribution calendar");c.heading("contribution / calendar","Son 12 ay")
    weeks=contrib.get("weeks") or []
    if weeks:
        days=sorted([d for week in weeks for d in week],key=lambda d:d["date"])
        best=cur=0; best_dates=set(); run=[]
        for day in days:
            if day["count"]>0:
                run.append(day["date"])
                if len(run)>best: best=len(run);best_dates=set(run)
            else:run=[]
        cur=len(run)
        maxcnt=max([d["count"] for d in days]+[1])
        for ix,week in enumerate(weeks[:54]):
            for d in week:
                weekday=(dt.date.fromisoformat(d["date"]).weekday()+1)%7
                lvl=0 if d["count"]==0 else max(1,math.ceil(4*math.log1p(d["count"])/math.log1p(maxcnt)))
                c.cell(35+ix*15,81+weekday*15,12,lvl,(ix%16)*.055 if d["date"] in best_dates else None)
        c.txt(905,95,f"{contrib.get('total',0)}",29,weight=700);c.txt(905,113,"Toplam katkı",13,c.muted)
        c.txt(905,151,f"{cur} / {best}",29,weight=700);c.txt(905,170,"Mevcut / en uzun seri",13,c.muted)
        c.txt(35,219,"En uzun serideki kareler animasyonlu olarak vurgulanır.",14,c.muted)
    else:
        for x in range(53):
            for y in range(7):c.cell(35+x*15,81+y*15,12,0)
        c.txt(35,219,"Katkı takvimi: GitHub verisi bekleniyor.",14,c.muted)
    c.save("activity")
    for i,p in enumerate(CONFIG["projects"]):
        c=Canvas(590,175,mode,p["name"])
        c.rect(26,22,10,10,c.accent,rx=2);c.txt(46,33,"REPOSITORY",12,c.muted,700)
        c.txt(26,65,p["name"],21,weight=700)
        c.txt(26,93,p["description"],13,c.muted)
        x=26
        for tag in p["tags"]:
            w=len(tag)*8+19;c.rect(x,120,w,27,c.shades[0],rx=5,stroke=c.border);c.txt(x+9,138,tag,12,c.accent);x+=w+8
        c.txt(563,33,"↗",19,c.accent,700,"end");c.save("project"+str(i))
    c=Canvas(1200,165,mode,"Öğrenme yolculuğu");c.heading("learning / current focus")
    for i,item in enumerate(CONFIG["learning"]):
        x=35+(i%2)*577;y=86+(i//2)*40
        c.cell(x,y-10,11,3,i*.15);c.txt(x+22,y,item,16)
    c.save("learning")
    c=Canvas(1200,118,mode,"git push origin main");c.txt(36,45,"$ git push origin main",17,weight=700);c.txt(1160,45,"Everything up-to-date",14,c.accent,700,"end")
    for i in range(55):c.cell(36+i*20,70,16,3,i*.025)
    c.save("footer")

def picture(name,alt,width="100%"):
    return f'<picture><source media="(prefers-color-scheme: dark)" srcset="profile/cards/{name}-dark.svg"><img width="{width}" alt="{esc(alt)}" src="profile/cards/{name}-light.svg"></picture>'
def readme():
    lines=["<!-- Generated by profile/generate.py. Edit profile/config.json. -->","<div align=\"center\">"]
    for name,alt in [("header","Boran | Computer Vision & AI Developer"),("about","Hakkımda: bilgisayarlı görü ve AI"),("stack","Teknoloji seti"),("stats","GitHub istatistikleri"),("languages","Programlama dilleri"),("activity","GitHub katkı takvimi")]:
        lines.append(picture(name,alt))
    lines += ["</div>","","## Öne çıkan projeler","<div align=\"center\">"]
    for i,p in enumerate(CONFIG["projects"]):
        lines.append(f'<a href="https://github.com/{CONFIG["username"]}/{p["repo"]}">{picture("project"+str(i),p["name"],"49%")}</a>')
    lines+= [picture("learning","Öğrenme yolculuğu"),"",f'<a href="https://github.com/{CONFIG["username"]}">GitHub</a> · <a href="mailto:{CONFIG["email"]}">E-posta</a>', "",picture("footer","Git push animation"),"</div>","", "<!-- Data: GitHub public REST and GraphQL APIs. Unknown values remain blank. -->",""]
    (ROOT.parent/"README.md").write_text("\n".join(lines),encoding="utf-8")
def main():
    parser=argparse.ArgumentParser();parser.add_argument("--online",action="store_true");args=parser.parse_args()
    if args.online:online_refresh()
    CARDS.mkdir(exist_ok=True)
    for mode in ("dark","light"):render(mode)
    readme()
if __name__=="__main__":main()
