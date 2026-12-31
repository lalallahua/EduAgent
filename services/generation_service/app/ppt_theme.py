from io import BytesIO
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile

from eduagent_course_dsl.models import PptTheme

NS = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}


def extract_theme(content: bytes):
    try:
        with ZipFile(BytesIO(content)) as archive:
            item = archive.getinfo("ppt/theme/theme1.xml")
            if item.file_size > 128 * 1024:
                raise ValueError("PPT theme is too large")
            root = ElementTree.fromstring(archive.read(item))
        scheme = root.find(".//a:clrScheme", NS)
        if scheme is None:
            raise ValueError("No readable PPT theme found")
        colors = {}
        for target, name in (("surface", "dk2"), ("ink", "dk1"), ("accent", "accent1"),
                             ("background", "lt1"), ("white", "lt1")):
            node = scheme.find("a:" + name + "/*", NS)
            colors[target] = "#" + (node.get("lastClr") or node.get("val", ""))
        font = root.find(".//a:fontScheme/a:minorFont/a:latin", NS)
        if font is not None and font.get("typeface"):
            colors["font"] = font.get("typeface")
        return PptTheme.model_validate(colors)
    except (BadZipFile, ElementTree.ParseError, KeyError, AttributeError, ValueError) as exc:
        raise ValueError("Choose a PPTX file with a supported theme") from exc
