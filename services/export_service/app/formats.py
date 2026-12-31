from html import escape
from io import BytesIO
from json import dumps
from zipfile import ZIP_DEFLATED, ZipFile

STYLE = """
body{margin:0;background:#f1f5f9;color:#172033;font:22px system-ui,sans-serif}
.frame{position:relative;width:960px;height:540px;margin:24px auto;background:white;overflow:hidden}
.frame.render{margin:0}.content{padding:40px 55px}.visual{position:absolute;white-space:pre-wrap;overflow:hidden}
iframe{width:100%;height:395px;border:1px solid #ddd} li{margin:12px 0} p{white-space:pre-wrap}
"""


def elements(scene):
    return [
        {"x": 55, "y": 50 + 70 * index, "width": 850, "height": 65,
         "rotation": 0, "fontSize": 25, **element}
        for index, element in enumerate(scene["payload"]["elements"])
    ]


def lines(scene):
    body = scene["payload"]
    if scene["type"] == "quiz":
        return [line for q in body["questions"] for line in [q["stem"], *["• " + o for o in q["options"]]]]
    if scene["type"] == "pbl":
        return [body["goal"], *[str(t.get("title", "")) for t in body["tasks"]]]
    if scene["type"] == "discussion":
        return [body["topic"]]
    return []


def section(scene, *, render=False):
    kind = scene["type"]
    blocks = []
    if kind == "slide":
        for item in elements(scene):
            text = escape(str(item.get("text", "")))
            style = (f"left:{float(item['x'])}px;top:{float(item['y'])}px;width:{float(item['width'])}px;"
                     f"height:{float(item['height'])}px;transform:rotate({float(item['rotation'])}deg);"
                     f"font-size:{float(item['fontSize'])}px")
            if item.get("type") == "image" and str(item.get("src", "")).startswith("data:image/"):
                text = '<img alt="' + text + '" src="' + escape(item["src"], quote=True) + '" style="width:100%;height:100%;object-fit:contain">'
            blocks.append(f'<div class="visual" style="{style}">{text}</div>')
    else:
        body = [f'<h2>{escape(scene["title"])}</h2>']
        body.extend(f'<p>{escape(line)}</p>' for line in lines(scene))
        if kind == "interactive":
            restricted = "<meta http-equiv=\"Content-Security-Policy\" content=\"default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:;\">"
            srcdoc = escape(restricted + scene["payload"]["html"], quote=True)
            body.append(f'<iframe sandbox="allow-scripts" title="Interactive scene" srcdoc="{srcdoc}"></iframe>')
        blocks.append('<div class="content">' + "".join(body) + "</div>")
    css = "frame render" if render else "frame"
    background = scene["payload"].get("canvas_background")
    style = f' style="background:{escape(background, quote=True)}"' if background else ""
    return f'<section class="{css}" aria-label="{escape(scene["title"], quote=True)}"{style}>' + "".join(blocks) + "</section>"


def html_document(doc, *, scene=None):
    title = escape(doc["course_metadata"]["title"])
    content = section(scene, render=True) if scene else "".join(section(item) for item in doc["scenes"])
    return f'<!doctype html><html lang="en"><meta charset="utf-8"><title>{title}</title><style>{STYLE}</style><body>{content}</body></html>'


def zip_document(doc):
    output = BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("index.html", html_document(doc))
        archive.writestr("course.json", dumps(doc, ensure_ascii=False, indent=2))
    return output.getvalue()
