from base64 import b64encode
from dataclasses import dataclass, field
from io import BytesIO
from math import ceil, isfinite
from uuid import uuid4
from zipfile import BadZipFile, ZipFile

from eduagent_course_dsl.models import HexColor
from lxml.etree import XMLSyntaxError
from PIL import Image, UnidentifiedImageError
from pptx import Presentation
from pptx.enum.chart import XL_CHART_TYPE
from pptx.enum.dml import MSO_COLOR_TYPE, MSO_FILL_TYPE
from pptx.enum.shapes import MSO_SHAPE_TYPE
from pptx.exc import PackageNotFoundError
from pydantic import BaseModel, Field

MAX_UPLOAD = 10 * 1024 * 1024
MAX_IMAGE = 900 * 1024
MAX_ARCHIVE = 80 * 1024 * 1024
MAX_SLIDES = 60


@dataclass
class ImportedPage:
    title: str = ""
    elements: list[dict] = field(default_factory=list)
    warnings: set[str] = field(default_factory=set)
    narration: str | None = None
    background: str = "#FFFFFF"


class TemplateSlot(BaseModel):
    x: float = Field(ge=-960, le=1920)
    y: float = Field(ge=-540, le=1080)
    width: float = Field(gt=0, le=1920)
    height: float = Field(gt=0, le=1080)
    rotation: float = Field(default=0, ge=-360, le=360)
    fontSize: float = Field(default=20, ge=8, le=100)
    fontFamily: str | None = Field(default=None, max_length=100, pattern=r"^[\w ,.()\-]+$")
    fill: HexColor | None = None
    color: HexColor | None = None
    bold: bool | None = None


class TemplateLogo(TemplateSlot):
    src: str = Field(max_length=85000, pattern=r"^data:image/(png|jpeg);base64,[A-Za-z0-9+/]+=*$")


class TemplateLayout(BaseModel):
    background: HexColor
    slots: list[TemplateSlot] = Field(min_length=4, max_length=4)
    logos: list[TemplateLogo] = Field(default_factory=list, max_length=2)


def color(value):
    return "#" + str(value.rgb) if value.type == MSO_COLOR_TYPE.RGB else None


def solid(fill):
    return color(fill.fore_color) if fill.type == MSO_FILL_TYPE.SOLID else None


def picture_source(shape):
    with Image.open(BytesIO(shape.image.blob)) as image:
        if image.width * image.height > 24_000_000:
            raise ValueError("Oversized picture")
        box = (
            max(0, round(shape.crop_left * image.width)),
            max(0, round(shape.crop_top * image.height)),
            min(image.width, round((1 - shape.crop_right) * image.width)),
            min(image.height, round((1 - shape.crop_bottom) * image.height)),
        )
        image = image.crop(box).convert("RGBA")
        image.thumbnail((1600, 1200))
        output = BytesIO()
        image.save(output, "PNG", optimize=True)
        if output.tell() > MAX_IMAGE:
            image = image.convert("RGB")
            output = BytesIO()
            image.save(output, "JPEG", quality=86, optimize=True)
            return "data:image/jpeg;base64," + b64encode(output.getvalue()).decode("ascii")
        return "data:image/png;base64," + b64encode(output.getvalue()).decode("ascii")


def add_text(page, frame, box, default_size, *, fill=None, title=False):
    text = frame.text.strip() if frame is not None else ""
    if not text and not fill:
        return
    first = next((run for paragraph in frame.paragraphs for run in paragraph.runs
                  if run.text.strip()), None) if text else None
    font = first.font if first and first.font.size else next(
        (paragraph.font for paragraph in frame.paragraphs if paragraph.text.strip()), None,
    ) if text else None
    size = float(font.size.pt) if font is not None and font.size else default_size
    page.elements.append({
        **box, "type": "text", "text": text, "fontSize": round(min(100, max(8, size)), 1),
        **({"fill": fill} if fill else {}),
        **({"color": color(font.color)} if font is not None and color(font.color) else {}),
        **({"bold": font.bold} if font is not None and font.bold is not None else {}),
        **({"fontFamily": font.name} if font is not None and font.name else {}),
        **({"slot": "title"} if title else {}),
    })


def add_chart(page, chart, box):
    if chart.chart_type not in {XL_CHART_TYPE.COLUMN_CLUSTERED, XL_CHART_TYPE.BAR_CLUSTERED} or len(chart.plots) != 1:
        return False
    categories = [str(element.label)[:80] for element in chart.plots[0].categories]
    series = list(chart.series)
    if not (1 <= len(categories) <= 12 and 1 <= len(series) <= 4):
        return False
    values = [list(group.values) for group in series]
    if any(len(row) != len(categories) for row in values) or any(
        value is None or not isfinite(value) for row in values for value in row
    ):
        return False
    palette = ("#315B79", "#14776D", "#B2671D", "#6B4B91")
    x, y, width, height = (box[key] for key in ("x", "y", "width", "height"))
    low = min(0, *(value for row in values for value in row))
    high = max(0, *(value for row in values for value in row))
    scale = (height * .58) / max(1e-9, high - low)
    baseline = y + height * .15 + high * scale
    group_width = width / len(categories)

    def element(text, left, top, w, h, fill=None):
        page.elements.append({
            "id": str(uuid4()), "type": "text", "text": text, "x": left, "y": top, "width": w,
            "height": h, "rotation": 0, "fontSize": max(8, min(14, h - 1)),
            **({"fill": fill} if fill else {}),
        })

    title = chart.chart_title.text_frame.text if chart.has_title else ""
    if title:
        element(title, x, y, width, max(16, height * .13))
    for group, category in enumerate(categories):
        start = x + group_width * group
        element(category, start, y + height * .78, group_width, max(13, height * .1))
        bar_width = group_width * .82 / len(series)
        for index, row in enumerate(values):
            value = row[group]
            top = baseline - max(0, value) * scale
            left = start + group_width * .09 + index * bar_width
            element("", left, top, max(1, bar_width - 2), max(1, abs(value * scale)), palette[index])
            element(f"{value:g}", left, top - 15, bar_width, 15)
    for index, group in enumerate(series):
        slot = width / len(series)
        element("", x + slot * index, y + height * .91, 10, 10, palette[index])
        element(group.name, x + slot * index + 13, y + height * .90, max(1, slot - 14), max(15, height * .1))
    return True


def convert_shapes(page, shapes, transform, title_id):
    ox, oy, sx, sy = transform
    for shape in shapes:
        if shape.shape_type == MSO_SHAPE_TYPE.GROUP:
            xf = shape._element.grpSpPr.xfrm
            if not xf.chExt.cx or not xf.chExt.cy:
                page.warnings.add("group")
                continue
            gx = sx * xf.ext.cx / xf.chExt.cx
            gy = sy * xf.ext.cy / xf.chExt.cy
            if shape.rotation:
                page.warnings.add("rotated group")
            convert_shapes(page, shape.shapes,
                           (ox + shape.left * sx - xf.chOff.x * gx,
                            oy + shape.top * sy - xf.chOff.y * gy, gx, gy), title_id)
            continue
        if None in (shape.left, shape.top, shape.width, shape.height):
            page.warnings.add("geometry")
            continue
        box = {
            "id": str(uuid4()), "x": round(ox + shape.left * sx, 2),
            "y": round(oy + shape.top * sy, 2), "width": round(max(1, shape.width * sx), 2),
            "height": round(max(1, shape.height * sy), 2), "rotation": round(shape.rotation, 2),
        }
        if shape.shape_type == MSO_SHAPE_TYPE.PICTURE:
            try:
                source = picture_source(shape)
            except (ValueError, OSError, UnidentifiedImageError, Image.DecompressionBombError):
                page.warnings.add("picture")
                continue
            page.elements.append({**box, "type": "image", "src": source, "text": shape.name[:200]})
        elif shape.has_table:
            table = shape.table
            x, y = box["x"], box["y"]
            for row in table.rows:
                for index, cell in enumerate(row.cells):
                    width = table.columns[index].width * sx
                    if not cell.is_spanned:
                        merged_width = sum(table.columns[i].width * sx
                                           for i in range(index, index + cell.span_width))
                        height = row.height * sy
                        if cell.span_height > 1:
                            page.warnings.add("vertically merged table cells")
                        add_text(page, cell.text_frame, {**box, "id": str(uuid4()), "x": x, "y": y,
                                 "width": round(merged_width, 2), "height": round(height, 2)},
                                 16, fill=solid(cell.fill) or "#F0F3F8")
                    x += width
                x = box["x"]
                y += row.height * sy
        elif shape.has_chart:
            if not add_chart(page, shape.chart, box):
                page.warnings.add("unsupported chart type")
        elif shape.has_text_frame:
            title = shape.shape_id == title_id
            fill = solid(shape.fill) if hasattr(shape, "fill") else None
            add_text(page, shape.text_frame, box, 32 if title else 20,
                     fill=fill, title=title)
            if not shape.text.strip() and shape.shape_type == MSO_SHAPE_TYPE.AUTO_SHAPE and not fill:
                page.warnings.add("decorative shape")
        else:
            page.warnings.add((shape.shape_type.name or "shape").lower())


def read_pptx(content):
    try:
        with ZipFile(BytesIO(content)) as archive:
            entries = archive.infolist()
            if len(entries) > 3800 or sum(item.file_size for item in entries) > MAX_ARCHIVE:
                raise ValueError("The expanded PPTX is too large")
        deck = Presentation(BytesIO(content))
    except (BadZipFile, PackageNotFoundError, KeyError, OSError, XMLSyntaxError) as exc:
        raise ValueError("Choose a readable PowerPoint .pptx file") from exc
    if not deck.slide_width or not deck.slide_height or not 1 <= len(deck.slides) <= MAX_SLIDES:
        raise ValueError(f"Choose a PPTX containing 1–{MAX_SLIDES} slides")
    scale = min(960 / deck.slide_width, 540 / deck.slide_height)
    transform = ((960 - deck.slide_width * scale) / 2, (540 - deck.slide_height * scale) / 2, scale, scale)
    pages = []
    picture_chars = 0
    for index, slide in enumerate(deck.slides, 1):
        title_shape = slide.shapes.title
        page = ImportedPage(title=title_shape.text.strip()[:200] if title_shape is not None else "")
        page.background = solid(slide.background.fill) or "#FFFFFF"
        convert_shapes(page, slide.shapes, transform, title_shape.shape_id if title_shape is not None else None)
        picture_chars += sum(len(item.get("src", "")) for item in page.elements)
        if picture_chars > 12 * 1024 * 1024 or len(page.elements) > 300:
            raise ValueError("Simplify the embedded images or complex pages, then upload the PPTX again")
        if not page.title:
            page.title = next((item["text"].splitlines()[0][:200] for item in page.elements
                               if item["type"] == "text" and item["text"]), f"Slide {index}")
        if slide.has_notes_slide and slide.notes_slide.notes_text_frame:
            page.narration = slide.notes_slide.notes_text_frame.text.strip()[:16000] or None
        pages.append(page)
    if not any(page.elements for page in pages):
        raise ValueError("The PPTX has no editable text or supported pictures")
    return pages


def template_layout(pages):
    layouts = []
    for page in pages:
        text = [item for item in page.elements if item["type"] == "text" and item["text"]]
        title = next((item for item in text if item.get("slot") == "title"), text[0] if text else None)
        slots = [item for item in text if item is not title and item["width"] >= 140 and item["height"] >= 34]
        if title is None or not slots:
            continue
        ordered = sorted(slots, key=lambda item: (round(item["y"] / 28), item["x"]))
        if len(ordered) == 1 and ordered[0]["height"] >= 126:
            row = ordered[0]
            height = row["height"] / 3
            ordered = [{**row, "y": row["y"] + height * index, "height": height} for index in range(3)]
        if len(ordered) < 3:
            continue
        # Keep structure and graphics; discard all old template wording, including slide numbers.
        fields = ("x", "y", "width", "height", "rotation", "fontSize", "fill", "color", "bold", "fontFamily")
        geometry = [{key: item[key] for key in fields if key in item} for item in [title, *ordered[:3]]]
        logos = [{**{key: item[key] for key in fields if key in item}, "src": item["src"]}
                 for item in page.elements if item["type"] == "image" and item["width"] <= 210
                 and item["height"] <= 85 and len(item["src"]) <= 85000
                 and (item["y"] < 75 or item["y"] > 448)]
        layouts.append({"background": page.background, "slots": geometry, "logos": logos[:2]})
    return layouts[:6]


def fit_template(layout, title, sections):
    elements = [{**logo, "id": str(uuid4()), "type": "image"} for logo in layout.get("logos", [])]
    for index, (box, text) in enumerate(zip(
        layout["slots"], [title, *(f"{part.heading}\n{part.body}" for part in sections)], strict=True,
    )):
        size = box.get("fontSize", 20)
        while size > 12:
            capacity = max(1, int(box["width"] / size))
            if sum(max(1, ceil(len(line) / capacity)) for line in text.splitlines()) * size * 1.15 <= box["height"]:
                break
            size -= 1
        elements.append({**box, "id": str(uuid4()), "type": "text", "text": text, "fontSize": size,
                         **({"paragraph": index - 1} if index else {})})
    return elements


def matching_layout(layouts, layout_type, page_index):
    if not layouts:
        return None
    across = layout_type in {"comparison", "sequence"}
    candidates = [layout for layout in layouts if (
        max(box["x"] for box in layout["slots"][1:]) - min(box["x"] for box in layout["slots"][1:]) > 125
    ) == across] or layouts
    return candidates[page_index % len(candidates)]
