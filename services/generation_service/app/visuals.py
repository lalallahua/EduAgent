"""Shared slide primitives and deterministic layout audit on the 960 x 540 canvas."""
from base64 import b64encode
from math import ceil
from unicodedata import east_asian_width
from uuid import uuid4
from xml.etree import ElementTree as ET

from latex2mathml.converter import convert
from mathml2omml import convert as office


def equation(source):
    math = convert(source.strip().strip("$"))
    xml = '<a14:m xmlns:a14="http://schemas.microsoft.com/office/drawing/2010/main" xmlns:m="http://schemas.openxmlformats.org/officeDocument/2006/math">' + office(math) + '</a14:m>'
    ET.fromstring(xml)
    return math, xml


def edges_for(kind, count, links):
    if links:
        return links
    if kind=="diagram":
        return [(0,i) for i in range(1,count)]
    return [(i,i+1) for i in range(count-1)]


def network(items, parts, links, box, accent, ink, wash):
    """Place the nodes in reading order. Use a separate channel for each long edge."""
    width = 878 / len(parts)
    for lane,(start,end) in enumerate(links):
        direction = 1 if start < end else -1
        x1 = 42 + (start+.5)*width + direction*(18+lane*3)
        x2 = 42 + (end+.5)*width - direction*(18+lane*3)
        y = 118 + 12*lane
        w,h = round(abs(x2-x1)),round(220-y)
        a,b=(3,w-3) if direction==1 else (w-3,3)
        path = [(a,h),(a,4),(b,4),(b,h-7)]
        points = " ".join(f"{x},{y}" for x,y in path)
        svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" preserveAspectRatio="none">'
               f'<polyline points="{points}" fill="none" stroke="{accent}" stroke-width="2"/>'
               f'<path d="M{b-3},{h-9}h6l-3,9Z" fill="{accent}"/></svg>')
        items.append(dict(id=str(uuid4()),type="image",src="data:image/svg+xml;base64,"+b64encode(svg.encode()).decode(),
                          x=round(min(x1,x2)),y=y,width=w,height=h,rotation=0,fontSize=12,
                          connector=path,color=accent))
    for i,p in enumerate(parts):
        x=42+width*i
        box(p.heading,x+5,222,width-10,72,22,accent,True,fill=wash)
        box(p.body,x+10,310,width-20,187,21,ink,anchor=i)


def luminance(color):
    rgb = [int(color[i:i+2],16)/255 for i in (1,3,5)]
    return sum(w*(c/12.92 if c<=.04045 else ((c+.055)/1.055)**2.4) for w,c in zip((.2126,.7152,.0722),rgb))


def audit(elements, background="#FFFFFF"):
    issues=[]
    visible=[]
    def flag(code,index):
        issues.append({"element": index, "issue": code})
    for i,e in enumerate(elements):
        x,y,w,h=(e[k] for k in ("x","y","width","height"))
        if min(x,y)<0 or x+w>961 or y+h>541:
            flag("outside",i)
        if not e.get("text"):
            continue
        size=e["fontSize"]
        if size<15:
            flag("small_text",i)
        if not e.get("equation"):
            rows=sum(max(1,ceil(size*sum(1 if east_asian_width(c) in "WF" else .55 for c in line)/w))
                     for line in e["text"].splitlines())
            if rows*size*1.15>h+2:
                flag("overflow",i)
        fill=e.get("fill") or background
        a,b=sorted([luminance(e.get("color") or "#172C2B"),luminance(fill)])
        if (b+.05)/(a+.05)<(3 if size>=18 else 4.5):
            flag("contrast",i)
        for left,top,right,bottom in visible:
            if min(right,x+w)-max(left,x)>2 and min(bottom,y+h)-max(top,y)>2:
                flag("overlap",i)
                break
        visible.append((x,y,x+w,y+h))
    return {"score":max(0,100-sum(4 if x["issue"]=="small_text" else 15 for x in issues)), "issues":issues}
