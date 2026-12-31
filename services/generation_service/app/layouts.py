"""Compose the editable 960 × 540 slide shared by the classroom and both exports."""
import json
from math import ceil
from unicodedata import east_asian_width
from uuid import uuid4

from .skill_prompts import SKILLS_DIR
from .visuals import edges_for, network, equation, luminance
from .ppt_import import fit_template, matching_layout

PALETTES = json.loads((SKILLS_DIR/"eduagent-ppt/assets/palettes.json").read_text("utf8"))


def fit(text, width, height, preferred):
    lines = [sum(1 if east_asian_width(c) in "WFA" else .59 for c in line) for line in text.splitlines()]
    for size in range(preferred, 12, -1):
        count = sum(max(1,ceil(units*size/(width*.91))) for units in lines)
        if count*size*1.34 <= height:
            return size
    return 12


def on_white(color, fallback):
    if not color or not color.startswith("#") or len(color)!=7:
        return fallback
    return color if 1.05/(luminance(color)+.05) >= 4.5 else fallback


def compose_slide(slide, request, figure=None, page_index=0):
    kind, parts = slide.layout, slide.sections
    n = len(parts)
    numeric = [(i,p) for i,p in enumerate(parts) if p.value is not None]
    bg, ink, accent, wash, alt = PALETTES[request.get("design","fresh")]
    theme = request.get("ppt_theme")
    font = None
    if theme:
        ink = on_white(theme["ink"], ink)
        accent = on_white(theme["accent"], accent)
        font = theme.get("font")
        wash = "#" + "".join(f"{round(255*.9+int(accent[i:i+2],16)*.1):02x}" for i in (1,3,5))
        alt = ink
    template = matching_layout(request.get("ppt_layouts"), kind, page_index)
    if template and len(template["slots"])==n+1 and not figure and not slide.matrix and kind in {"concept","comparison","sequence","summary"}:
        items = fit_template(template,slide.title,parts)
        for item in items:
            if item["type"] == "text" and not item.get("fill"):
                item["color"] = on_white(item.get("color"), ink)
        return items, bg
    items = []

    def box(text,x,y,w,h,size=21,color=ink,bold=False,fill=None,anchor=None,family=font):
        item = dict(id=str(uuid4()),type="text",x=round(x),y=round(y),width=round(w),height=round(h),
                    rotation=0,text=text,fontSize=fit(text,w,h,size),color=color,bold=bold)
        if anchor is not None:
            item["paragraph"]=anchor
        if fill:
            item["fill"]=fill
        if family:
            item["fontFamily"]=family
        items.append(item)

    def pair(i,x,y,w,h,highlight=False):
        section=parts[i]
        pad=14 if highlight else 0
        if highlight:
            box("",x,y,w,h,fill=wash)
        header=min(72,h*.34)
        box(section.heading,x+pad,y+pad,w-2*pad,header,25,accent,True)
        box(section.body,x+pad,y+pad+header,w-2*pad,h-header-pad*2,22,anchor=i)

    def stack(first,x,y,w,h):
        step=h/(n-first)
        for i in range(first,n):
            top=y+(i-first)*step
            box(parts[i].heading,x,top,w,step*.34,23,accent,True)
            box(parts[i].body,x,top+step*.34,w,step*.61,21,anchor=i)

    if kind in {"cover","divider"}:
        box("",62,46,96,6,fill=accent)
        box("",162,47,736,4,fill=wash)
        box(slide.title,62,76,825,138,54,ink,True)
        stack(0,68,248,810,254)
        return items,bg

    box(slide.title,44,20,872,72,36,ink,True)
    box("",44,94,58,4,fill=accent)
    box("",102,95,812,1,fill=wash)
    if slide.matrix:
        rows,cols=len(slide.matrix),max(map(len,slide.matrix))
        size=min(364/rows,364/cols)
        for r,row in enumerate(slide.matrix):
            for c,v in enumerate(row):
                shade=v
                box(str(v),48+c*size,126+r*size,size-3,size-3,38,"#FFFFFF" if shade<135 else "#102438",True,"#"+f"{shade:02x}"*3)
                items[-1]["matrixCell"]=[r,c]
        stack(0,454,110,458,396)
    elif figure:
        items.append(dict(id=str(uuid4()),type="image",src=figure,x=42,y=110,width=435,height=392,
                          rotation=0,fontSize=18))
        stack(0,506,110,409,395)
    elif kind in {"chart","experiment"} and numeric and all(p.value>=0 for _,p in numeric) and len({p.unit for _,p in numeric})==1:
        peak=max(s.value for _,s in numeric) or 1
        step=376/len(numeric)
        for j,(i,p) in enumerate(numeric):
            y=124+j*step
            color=p.swatch or (accent if i==0 else alt)
            box(p.heading,44,y,255,step*.44,21,ink,True)
            items[-1]["chartRole"]="label"
            box(f"{p.value:g} {p.unit}".strip(),310,y,156,step*.44,21,accent,True)
            items[-1]["chartRole"]="value"
            box("",44,y+step*.48,396,min(40,step*.28),fill=wash)
            items[-1]["chartRole"]="track"
            if p.value:
                box("",44,y+step*.48,max(1,396*p.value/peak),min(40,step*.28),fill=color)
                items[-1].update(chartRole="bar",seriesIndex=i)
            items[-1]["seriesColor"]=color
        for i,p in enumerate(parts):
            caption = p.body if p.value is not None else p.heading+" · "+p.body
            box(caption,484,124+i*376/n,422,358/n,21,anchor=i)
    elif kind in {"diagram","architecture","sequence"} and n>1 and not any(p.swatch for p in parts):
        links=edges_for(kind,n,slide.links)
        if any(a==b or min(a,b)<0 or max(a,b)>=n for a,b in links):
            raise ValueError("links must use different zero-based section indices")
        network(items,parts,links,box,accent,ink,wash)
    elif kind in {"comparison","misconception","experiment"} or any(p.swatch for p in parts):
        step=884/n
        for i,p in enumerate(parts):
            x=42+step*i
            w=step-20
            if p.swatch:
                box("",x,126,w,116,fill=p.swatch)
            else:
                tag = f"{i+1:02}" + ("   →" if kind=="sequence" and i<n-1 else "")
                box(tag,x,120,w,90,48,accent if i==0 else alt,True)
            pair(i,x,258 if p.swatch else 220,w,242 if p.swatch else 277)
    elif kind in {"formula","worked_example","architecture","agenda","objectives","summary","code"}:
        step=396/n
        for i,p in enumerate(parts):
            top=111+i*step
            w=380 if kind=="formula" else 242
            if kind=="formula":
                source=p.latex or p.heading
                try:
                    equation(source)
                except Exception as exc:
                    raise ValueError(f"Use basic valid LaTeX for equation {source}") from exc
                box(source,44,top,w-12,step-10,min(26,round(step*.31)),accent,True)
                items[-1]["equation"]=True
            else:
                box(p.heading,44,top,w-12,step-10,22,accent,True)
            if kind=="code":
                box("",w+42,top,867-w,step-10,fill=wash)
            box(p.body,w+55,top+4,840-w,step-18,22,anchor=i,family="Consolas" if kind=="code" else font)
    elif kind=="check":
        pair(0,44,122,868,150,True)
        for i in range(1,n):
            pair(i,44+(i-1)*876/(n-1),296,856/(n-1),202)
    elif n==1:
        pair(0,72,144,814,312,True)
    else:
        pair(0,42,114,348,380,True)
        stack(1,430,112,478,390)
    return items,bg
