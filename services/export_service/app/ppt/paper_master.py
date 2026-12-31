import re
from base64 import b64encode
from dataclasses import replace
from textwrap import wrap
from unicodedata import east_asian_width
from xml.etree.ElementTree import Element, SubElement, tostring

SVG_WIDTH, SVG_HEIGHT = 1280, 720
SCALE = 4 / 3
PAPER_COLORS = {
    "background": "#FFFFFF",
    "surface": "#17212D",
    "ink": "#17212D",
    "muted": "#53606F",
    "accent": "#315B79",
    "accent_light": "#DDE9F2",
}
WORD_PARTS = re.compile(r"[\u3000-\u9fff\uff00-\uffef]|[^\s\u3000-\u9fff\uff00-\uffef]+|\s+")


def pos(value):
    return f"{value * SCALE:.2f}".rstrip("0").rstrip(".")


def line_units(text):
    return sum(1 if east_asian_width(char) in {"F", "W"} else .58 for char in text)


def wrapped_lines(text, width, size):
    capacity = width / size
    for paragraph in text.splitlines():
        line = ""
        for token in WORD_PARTS.findall(paragraph):
            parts = wrap(token, width=max(1, int(capacity / .58))) if line_units(token) > capacity else [token]
            for part in parts:
                if line and line_units(line + part.rstrip()) > capacity:
                    yield line.rstrip()
                    line = ""
                line += part if line else part.lstrip()
        yield line.rstrip()


def fit_paper_block(block, theme):
    if block.image or block.equation or not block.text:
        return block
    canvas = theme["canvas"]
    inset_x = canvas["fillPaddingX"] if block.fill else 0
    inset_y = canvas["fillPaddingY"] if block.fill else 0
    width = max(1, block.width - 2 * inset_x)
    height = max(1, block.height - 2 * inset_y)
    size = max(1, block.size)
    lines = list(wrapped_lines(block.text, width, size))
    while size > 1 and (len(lines) * 1.16 + .1) * size > height:
        size = max(1, size - 1)
        lines = list(wrapped_lines(block.text, width, size))
    return replace(block, size=size)


def add_block(slide, block, index, theme):
    if block.width <= 0 or block.height <= 0:
        return
    bounds = {
        "x": pos(block.x), "y": pos(block.y), "width": pos(block.width), "height": pos(block.height)
    }
    group = SubElement(slide, "g", {
        "id": f"block-{index}", "data-pptx-bounds": " ".join(bounds.values()),
    })
    if block.rotation:
        center = f"{pos(block.x + block.width / 2)} {pos(block.y + block.height / 2)}"
        group.set("transform", f"rotate({block.rotation} {center})")
    if block.equation:
        from services.generation_service.app.visuals import equation
        from xml.etree.ElementTree import fromstring
        holder = SubElement(group, "foreignObject", bounds)
        holder.append(fromstring(equation(block.text)[0]))
        return
    if block.connector:
        pts = [(block.x+dx,block.y+dy) for dx,dy in block.connector]
        SubElement(group,"polyline",{"points":" ".join(f"{pos(x)},{pos(y)}" for x,y in pts),
                                   "stroke":block.color,"fill":"none","stroke-width":"2"})
        x,y=pts[-1]
        SubElement(group,"path",{"d":f"M{pos(x-3)},{pos(y-2)}h8l-4,10Z","fill":block.color})
        return
    if block.image:
        uri = "data:image/png;base64," + b64encode(block.image).decode("ascii")
        SubElement(group, "image", bounds | {"href": uri, "preserveAspectRatio": "xMidYMid meet"})
        return
    canvas = theme["canvas"]
    inset_x = canvas["fillPaddingX"] if block.fill else 0
    inset_y = canvas["fillPaddingY"] if block.fill else 0
    if block.fill:
        SubElement(group, "rect", bounds | {"fill": block.fill.upper()})
    size = block.size
    lines = wrapped_lines(block.text, max(1, block.width - 2 * inset_x), size)
    x = pos(block.x + inset_x)
    text = SubElement(group, "text", {
        "x": x, "y": pos(block.y + inset_y + .9 * size), "font-size": pos(size),
        "font-weight": "700" if block.bold else "400", "fill": block.color,
        **({"font-family": block.font} if block.font else {}),
    })
    for number, line in enumerate(lines):
        SubElement(text, "tspan", x=x, dy=pos(size * 1.16 if number else 0)).text = line


def build_svg(page, background, blocks, theme, language):
    slide = Element("svg", {
        "xmlns": "http://www.w3.org/2000/svg",
        "width": str(SVG_WIDTH), "height": str(SVG_HEIGHT), "viewBox": f"0 0 {SVG_WIDTH} {SVG_HEIGHT}",
        "lang": language, "font-family": theme["font"],
        "data-pptx-page-role": {"cover": "cover", "section": "section"}.get(page.kind, "content"),
    })
    SubElement(slide, "rect", {
        "x": "0", "y": "0", "width": str(SVG_WIDTH), "height": str(SVG_HEIGHT),
        "fill": background, "id": "page-background", "data-pptx-role": "background",
    })
    for index, block in enumerate(blocks, 1):
        add_block(slide, block, index, theme)
    return tostring(slide, encoding="unicode")
