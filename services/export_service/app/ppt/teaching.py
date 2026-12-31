import json
import re
from base64 import b64decode, b64encode
from dataclasses import dataclass
from html import escape
from io import BytesIO
from string import Template

from PIL import Image
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.chart.data import CategoryChartData
from pptx.enum.chart import XL_CHART_TYPE, XL_LABEL_POSITION, XL_TICK_LABEL_POSITION
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from services.generation_service.app.layouts import fit, on_white
from pptx.enum.text import MSO_AUTO_SIZE
from pptx.oxml.xmlchemy import OxmlElement
from pptx.util import Pt
from pptx.enum.shapes import MSO_CONNECTOR
from pptx.oxml import parse_xml
from services.generation_service.app.visuals import equation

from services.generation_service.app.skill_prompts import (
    PAPER_PPT_SKILL,
    PPT_SKILL,
    SKILLS_DIR,
)

from .paper_master import PAPER_COLORS, build_svg, fit_paper_block

ASSETS = SKILLS_DIR / PPT_SKILL / "assets"
WIDTH, HEIGHT = 960, 540


@dataclass
class Block:
    text: str
    x: float
    y: float
    width: float
    height: float
    size: float
    color: str
    bold: bool = False
    fill: str | None = None
    rotation: float = 0
    image: bytes | None = None
    font: str | None = None
    matrix_cell: tuple[int, int] | None = None
    chart_role: str | None = None
    series_color: str | None = None
    equation: bool = False
    connector: list | None = None


def embedded_image(source):
    if not re.fullmatch(r"data:image/[\w.+-]+;base64", source.partition(",")[0]):
        return None
    with Image.open(BytesIO(b64decode(source.partition(",")[2]))) as image:
        normalized = BytesIO()
        image.convert("RGBA").save(normalized, format="PNG")
    return normalized.getvalue()


def canvas_blocks(page, theme):
    canvas = theme["canvas"]
    scale = canvas["sourceScale"] if page.sources else 1
    blocks = []
    for item in page.canvas:
        text = str(item.get("text") or "")
        is_image = item.get("type") == "image"
        connector = item.get("connector")
        image = embedded_image(str(item.get("src") or "")) if is_image and not connector else None
        fill = str(item.get("fill") or "")
        if not text and not image and not fill and not connector:
            continue
        size = float(item["fontSize"])
        color = str(item.get("color", ""))
        font = str(item.get("fontFamily", ""))
        if not fill and page.background and page.background.upper() != "#FFFFFF":
            color = on_white(color, theme["ink"])
        blocks.append(Block(
            text, (WIDTH * (1 - scale)) / 2 + float(item["x"]) * scale,
            float(item["y"]) * scale, float(item["width"]) * scale,
            float(item["height"]) * scale, size * scale,
            color if re.fullmatch(r"#[0-9A-Fa-f]{6}", color) else theme["ink"],
            bold=bool(item.get("bold", size >= canvas["headingSize"])),
            fill=fill if re.fullmatch(r"#[0-9A-Fa-f]{6}", fill) else None,
            rotation=float(item["rotation"]), image=image, matrix_cell=item.get("matrixCell"),
            equation=item.get("equation",False),connector=[[dx*scale,dy*scale] for dx,dy in connector] if connector else None,
            chart_role=item.get("chartRole"), series_color=item.get("seriesColor"),
            font=font if re.fullmatch(r"[\w ,.()\-]{1,100}", font) else None,
        ))
    return blocks


def layout(deck, page, number, theme):
    if page.kind in {"cover", "section"}:
        cover = page.kind == "cover"
        label = deck.label("课程讲义", "COURSE NOTES") if cover else deck.label("章节", "CHAPTER")
        if not cover:
            label += f"   {sum(p.kind=='section' for p in deck.pages[:number]):02}"
        title = re.sub(r"[:：]\s*", "\n", page.title, count=1) if cover and len(page.title)>17 else page.title
        title_size = fit(title, 820, 165, 46 if cover else 42)
        blocks = [
            Block(label, 68, 70, 680, 40, 17, theme["accent"], bold=True),
            Block("", 68, 124, 76, 5, 12, theme["ink"], fill=theme["accent"]),
            Block(title, 66, 165, 820, 165, title_size, theme["ink"], bold=True),
        ]
        if cover and deck.description:
            blocks.append(Block(deck.description,68,344,824,134,fit(deck.description,824,134,22),theme["muted"]))
        return "#FFFFFF", blocks
    if page.canvas is not None:
        blocks = canvas_blocks(page, theme)
    else:
        blocks = [Block(page.title, 56, 42, 846, 94, 32, theme["ink"], bold=True)]
        row_height = 69 if page.kind == "quiz" else 84
        size = 20 if page.kind == "quiz" else 22
        for index, text in enumerate(page.body):
            blocks.append(Block(text, 58, 150 + row_height * index, 840, row_height, size, theme["ink"]))
    if page.sources:
        source = " · ".join(dict.fromkeys(page.sources))
        footer = theme["canvas"]["sourceFooter"]
        blocks.append(Block(source, footer["x"], footer["y"], footer["width"], footer["height"],
                            footer["fontSize"], theme["muted"]))
    if not page.background:
        blocks.append(Block(str(number), 905, 514, 45, 24, 11, theme["muted"]))
    return "#FFFFFF", blocks


def ppt_color(color):
    return RGBColor.from_string(color[1:].upper())


def draw_ppt_block(slide, block, theme):
    x, y, width, height = block.x, block.y, block.width, block.height
    if width <= 0 or height <= 0:
        return
    if block.connector:
        pts = [(Pt(x+dx),Pt(y+dy)) for dx,dy in block.connector]
        for start,end in zip(pts,pts[1:]):
            shape = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT,*start,*end)
            shape.line.color.rgb = ppt_color(block.color)
            shape.line.width = Pt(2)
        tip=OxmlElement("a:tailEnd")
        tip.set("type","triangle")
        shape.line._get_or_add_ln().append(tip)
        return
    if block.image:
        with Image.open(BytesIO(block.image)) as image:
            image_width, image_height = image.size
        scale = min(width / image_width, height / image_height)
        w, h = image_width * scale, image_height * scale
        shape = slide.shapes.add_picture(
            BytesIO(block.image), Pt(x + (width - w) / 2), Pt(y + (height - h) / 2),
            width=Pt(w), height=Pt(h),
        )
        shape.rotation = block.rotation
        return
    shape = slide.shapes.add_textbox(Pt(x), Pt(y), Pt(width), Pt(height))
    shape.rotation = block.rotation
    frame = shape.text_frame
    canvas = theme["canvas"]
    frame.margin_left = frame.margin_right = Pt(canvas["fillPaddingX"] if block.fill else 0)
    frame.margin_top = frame.margin_bottom = Pt(canvas["fillPaddingY"] if block.fill else 0)
    frame.word_wrap = True
    frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
    if block.equation:
        frame.vertical_anchor = MSO_ANCHOR.MIDDLE
        math = parse_xml(equation(block.text)[1].encode())
        paragraph = frame.paragraphs[0]
        paragraph._p.append(math)
        paragraph.font.size = Pt(block.size)
        paragraph.font.color.rgb = ppt_color(block.color)
        return
    frame.text = block.text
    if block.fill:
        shape.fill.solid()
        shape.fill.fore_color.rgb = ppt_color(block.fill)
    font = block.font or theme["font"]
    if font == "Noto Sans CJK SC":
        font = "Microsoft YaHei"
    for paragraph in frame.paragraphs:
        paragraph.font.name = font
        paragraph.font.size = Pt(block.size)
        paragraph.font.bold = block.bold
        paragraph.font.color.rgb = ppt_color(block.color)
        east_asian = OxmlElement("a:ea")
        east_asian.set("typeface", font)
        paragraph._p.get_or_add_pPr().get_or_add_defRPr().append(east_asian)


def bounds(items):
    left, top = min(b.x for b in items), min(b.y for b in items)
    return (Pt(left), Pt(top), Pt(max(b.x+b.width for b in items)-left), Pt(max(b.y+b.height for b in items)-top))


def draw_matrix(slide, cells, theme):
    rows = 1 + max(b.matrix_cell[0] for b in cells)
    cols = 1 + max(b.matrix_cell[1] for b in cells)
    table = slide.shapes.add_table(rows, cols, *bounds(cells)).table
    table.first_row = table.horz_banding = False
    for b in cells:
        cell = table.cell(*b.matrix_cell)
        cell.fill.solid()
        cell.fill.fore_color.rgb = ppt_color(b.fill)
        cell.vertical_anchor = MSO_ANCHOR.MIDDLE
        cell.margin_left = cell.margin_right = Pt(1)
        cell.margin_top = cell.margin_bottom = Pt(1)
        cell.text = b.text
        para = cell.text_frame.paragraphs[0]
        para.alignment = PP_ALIGN.CENTER
        para.font.name = b.font or "Microsoft YaHei"
        para.font.size, para.font.bold = Pt(b.size), True
        para.font.color.rgb = ppt_color(b.color)


def draw_chart(slide, parts, theme):
    """Use the current slide labels and values, including edits made in the studio."""
    labels = [b.text for b in parts if b.chart_role=="label"]
    values = [b.text.split(maxsplit=1) for b in parts if b.chart_role=="value"]
    colors = [b.series_color for b in parts if b.series_color]
    if not labels or len(labels)!=len(values) or len(labels)!=len(colors):
        return False
    try:
        numbers = [float(v[0]) for v in values]
    except (IndexError, ValueError):
        return False
    units = {v[1] if len(v)>1 else "" for v in values}
    if len(units)!=1:
        return False
    unit = units.pop()
    data = CategoryChartData()
    data.categories = labels
    data.add_series(unit or "Value", numbers)
    x,y,w,height = bounds(parts)
    if unit:
        draw_ppt_block(slide, Block(unit, x.pt,y.pt,w.pt,30,16,theme["muted"],bold=True),theme)
        y, height = y+Pt(32),height-Pt(32)
    chart = slide.shapes.add_chart(XL_CHART_TYPE.BAR_CLUSTERED, x,y,w,height, data).chart
    chart.has_legend = False
    chart.has_title = False
    chart.category_axis.reverse_order = True
    chart.category_axis.tick_labels.font.size = Pt(15)
    chart.category_axis.tick_labels.font.name = "Microsoft YaHei"
    chart.category_axis.tick_labels.font.color.rgb = ppt_color(theme["ink"])
    axis = chart.value_axis
    axis.visible = False
    axis.tick_label_position = XL_TICK_LABEL_POSITION.NONE
    axis.has_major_gridlines = False
    axis.minimum_scale = 0
    axis.maximum_scale = (max(numbers) or 1)*1.45
    plot = chart.plots[0]
    plot.gap_width = 110
    plot.has_data_labels = True
    fmt = plot.data_labels
    fmt.position = XL_LABEL_POSITION.OUTSIDE_END
    fmt.show_value = True
    fmt.number_format = "General"
    fmt.font.name = "Microsoft YaHei"
    fmt.font.size = Pt(14)
    fmt.font.color.rgb = ppt_color(theme["ink"])
    for point,color in zip(chart.series[0].points, colors):
        point.format.fill.solid()
        point.format.fill.fore_color.rgb = ppt_color(color)
    return True


def render_pptx(deck, layouts, theme):
    ppt = Presentation()
    ppt.slide_width, ppt.slide_height = Pt(WIDTH), Pt(HEIGHT)
    for background, blocks in layouts:
        slide = ppt.slides.add_slide(ppt.slide_layouts[6])
        slide.background.fill.solid()
        slide.background.fill.fore_color.rgb = ppt_color(background)
        matrix = [b for b in blocks if b.matrix_cell is not None]
        if matrix:
            draw_matrix(slide, matrix, theme)
        parts = [b for b in blocks if b.chart_role]
        native = parts and draw_chart(slide, parts, theme)
        for block in blocks:
            if block.matrix_cell is None and not (native and block.chart_role):
                draw_ppt_block(slide, block, theme)
    return complete_pptx(ppt, deck)


def complete_pptx(ppt, deck):
    ppt.core_properties.title = deck.title
    ppt.core_properties.keywords = f"Template: {deck.skill}; Renderer: python-pptx"
    for page, slide in zip(deck.pages, ppt.slides, strict=True):
        notes = [page.notes, *dict.fromkeys(page.sources)]
        if any(notes):
            slide.notes_slide.notes_text_frame.text = "\n\n".join(note for note in notes if note)
    output = BytesIO()
    ppt.save(output)
    return output.getvalue()


def html_block(block, theme):
    css = (
        f"left:{block.x}px;top:{block.y}px;width:{block.width}px;height:{block.height}px;"
        f"font-size:{block.size}px;color:{block.color};transform:rotate({block.rotation}deg);"
    )
    if block.matrix_cell is not None:
        css += "display:grid;place-items:center;"
    if block.bold:
        css += "font-weight:700;"
    if block.font:
        css += f"font-family:{block.font};"
    if block.fill:
        canvas = theme["canvas"]
        css += f"background:{block.fill};padding:{canvas['fillPaddingY']}px {canvas['fillPaddingX']}px;"
    text = escape(block.text)
    if block.equation:
        text = equation(block.text)[0]
        css += "display:grid;align-items:center;"
    if block.connector:
        points = " ".join(f"{x},{y}" for x,y in block.connector)
        x,y = block.connector[-1]
        text = (f'<svg width="100%" height="100%" viewBox="0 0 {block.width} {block.height}">'
                f'<polyline points="{points}" fill="none" stroke="{block.color}" stroke-width="2"/>'
                f'<path d="M{x-3},{y-2}h6l-3,8Z" fill="{block.color}"/></svg>')
    if block.image:
        data = b64encode(block.image).decode("ascii")
        text = f'<img alt="{text}" src="data:image/png;base64,{data}">'
    return f'<div class="block" style="{css}">{text}</div>'


def render_html(deck, layouts, theme, svgs=None):
    sections = []
    for index, (page, (background, blocks)) in enumerate(zip(deck.pages, layouts, strict=True)):
        notes = "".join(f"<p>{escape(part)}</p>" for part in page.notes.split("\n\n") if part.strip())
        if deck.skill != PPT_SKILL and page.sources:
            notes += "".join(f"<p>{escape(source)}</p>" for source in dict.fromkeys(page.sources))
        hidden = " hidden" if index else ""
        content = svgs[index] if svgs is not None else "".join(html_block(block, theme) for block in blocks)
        sections.append(
            f'<section class="slide" aria-label="{escape(page.title)}" style="background:{background}"{hidden}>'
            + content
            + f'<aside class="notes" hidden>{notes}</aside></section>'
        )
    template = Template((ASSETS / "presenter.html").read_text(encoding="utf-8"))
    return template.substitute(
        title=escape(deck.title), lang="zh-CN" if deck.zh else "en", slides="".join(sections),
        theme="".join(f"--{name}:{value};" for name, value in theme.items() if name != "canvas"),
        previous=deck.label("上一页", "Previous"), forward=deck.label("下一页", "Next"),
        presenter=deck.label("讲者视图", "Presenter view"),
        notes_label=deck.label("本页讲解", "Speaker notes"),
        no_notes=deck.label("本页暂无讲稿。", "No speaker notes for this slide."),
        end=deck.label("已到最后一页", "End of presentation"),
        reset=deck.label("重置计时", "Reset timer"),
    ).encode("utf-8")


def render_course_ppt(deck):
    theme = json.loads((ASSETS / "theme.json").read_text(encoding="utf-8"))
    if deck.skill == PAPER_PPT_SKILL:
        theme.update(PAPER_COLORS)
        theme["canvas"].update(
            sourceScale=.91, sourceFooter={"x": 55, "y": 495, "width": 795, "height": 42, "fontSize": 11},
        )
    if not deck.theme:
        theme["accent"] = next((el["color"] for page in deck.pages for el in (page.canvas or [])
                                if el.get("bold") and el.get("color") and el.get("text")==page.title),
                               theme["accent"])
    if deck.theme:
        theme.update({name: value for name, value in deck.theme.items() if value is not None})
    theme["ink"] = on_white(theme["ink"], "#16293E")
    theme["accent"] = on_white(theme["accent"], "#006B5D")
    theme["background"] = "#FFFFFF"
    layouts = [layout(deck, page, number, theme) for number, page in enumerate(deck.pages, 1)]
    svgs = None
    if deck.skill == PAPER_PPT_SKILL:
        layouts = [(bg, [fit_paper_block(block, theme) for block in blocks]) for bg, blocks in layouts]
        language = "zh-CN" if deck.zh else "en"
        svgs = [
            build_svg(page, bg, blocks, theme, language)
            for page, (bg, blocks) in zip(deck.pages, layouts, strict=True)
        ]
    return render_pptx(deck, layouts, theme), render_html(deck, layouts, theme, svgs)
