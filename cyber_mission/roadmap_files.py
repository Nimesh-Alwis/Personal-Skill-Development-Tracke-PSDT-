"""Offline roadmap examples and image export file handling."""
import base64
import csv
import io
import json
import os
import re
from pathlib import Path
from tempfile import NamedTemporaryFile
from xml.etree import ElementTree

from .roadmap_import import COLUMNS, document


def example(extension):
    outline = "# Learning Roadmap\n\n## Foundation\n\n### Practice the basics\n\n- [x] Read the guide\n- [ ] Complete an exercise\n"
    if extension == "md":
        return outline.encode()
    if extension == "txt":
        return ("PROJECT: Learning Roadmap\nPHASE: Foundation\nMAIN TASK: Practice the basics\n"
                "SUBTASK: [x] Read the guide\nSUBTASK: [ ] Complete an exercise\n").encode()
    if extension == "json":
        sample = document([
            dict(id="root", type="project", parent=None, title="Learning Roadmap"),
            dict(id="phase", type="phase", parent="root", title="Foundation"),
            dict(id="main", type="task", parent="phase", title="Practice the basics"),
            dict(id="guide", type="task", parent="main", title="Read the guide", status="Completed"),
            dict(id="exercise", type="task", parent="main", title="Complete an exercise"),
        ], [dict(source="guide", target="exercise", kind="FS")])
        return json.dumps(sample, indent=2).encode()
    rows = [COLUMNS, ("Learning Roadmap", "Foundation", "Practice the basics", "Read the guide", "", "", "Completed"),
            ("Learning Roadmap", "Foundation", "Practice the basics", "Complete an exercise", "", "High", "Not Started")]
    if extension == "csv":
        stream = io.StringIO()
        csv.writer(stream).writerows(rows)
        return stream.getvalue().encode()
    if extension == "xlsx":
        from openpyxl import Workbook
        book = Workbook()
        book.active.title = "Roadmap"
        for row in rows:
            book.active.append(row)
        stream = io.BytesIO()
        book.save(stream)
        book.close()
        return stream.getvalue()
    raise ValueError("Unknown example format.")


def image_bytes(content):
    if not isinstance(content, str) or len(content) > 48 * 1024 * 1024:
        raise ValueError("The export is too large. Export a smaller branch or lower the scale.")
    return base64.b64decode(content, validate=True)


def write_export(path, extension, content, page=None):
    if extension in ("json", "md", "svg"):
        if not isinstance(content, str) or len(content) > 24 * 1024 * 1024:
            raise ValueError("The text export is too large.")
        output = content.encode("utf-8")
        if extension == "svg":
            validate_svg(content)
    elif extension == "png":
        output = image_bytes(content)
        if not output.startswith(b"\x89PNG\r\n\x1a\n"):
            raise ValueError("The diagram is not a PNG image.")
    elif extension == "pdf":
        from PIL import Image
        if not isinstance(page, dict):
            raise ValueError("Choose PDF page settings.")
        sizes = {"A4": (794, 1123), "Letter": (816, 1056), "A3": (1123, 1587)}
        width, height = sizes.get(page.get("size"), sizes["A4"])
        if page.get("orientation") == "landscape":
            width, height = height, width
        margin = max(0, min(160, int(page.get("margin", 32))))
        available = width - margin * 2, height - margin * 2
        with Image.open(io.BytesIO(image_bytes(content)), formats=["PNG"]) as image:
            if image.width * image.height > 32_000_000:
                raise ValueError("Use a smaller canvas area for PDF export.")
            diagram = image.convert("RGBA")
            pages = []
            if page.get("paginate"):
                for y in range(0, diagram.height, available[1]):
                    for x in range(0, diagram.width, available[0]):
                        if len(pages) >= 100:
                            raise ValueError("The PDF would exceed 100 pages. Reduce the scale or select a branch.")
                        sheet = Image.new("RGB", (width, height), "white")
                        crop = diagram.crop((x, y, min(x + available[0], diagram.width), min(y + available[1], diagram.height)))
                        sheet.paste(crop, (margin, margin), crop)
                        pages.append(sheet)
            else:
                diagram.thumbnail(available, Image.Resampling.LANCZOS)
                sheet = Image.new("RGB", (width, height), "white")
                sheet.paste(diagram, ((width - diagram.width) // 2, (height - diagram.height) // 2), diagram)
                pages.append(sheet)
            stream = io.BytesIO()
            pages[0].save(stream, format="PDF", save_all=True, append_images=pages[1:], resolution=96)
            output = stream.getvalue()
    else:
        raise ValueError("Unknown export format.")
    atomic_write(path, output)


def atomic_write(path, output):
    with NamedTemporaryFile(dir=Path(path).parent, delete=False) as file:
        staging = Path(file.name)
        try:
            file.write(output)
            file.close()
            os.replace(staging, path)
        finally:
            file.close()
            staging.unlink(missing_ok=True)


def validate_svg(content):
    if re.search(r"<!\s*(?:DOCTYPE|ENTITY)|<\?", content, re.IGNORECASE):
        raise ValueError("The SVG contains unsupported markup.")
    try:
        root = ElementTree.fromstring(content)
    except ElementTree.ParseError as error:
        raise ValueError("The SVG could not be parsed.") from error
    namespace = "{http://www.w3.org/2000/svg}"
    tags = {namespace + tag for tag in ("svg", "g", "defs", "marker", "path", "rect", "polygon", "ellipse", "text")}
    attributes = {"width", "height", "viewBox", "id", "refX", "refY", "markerWidth", "markerHeight", "orient",
                  "x", "y", "cx", "cy", "rx", "ry", "points", "d", "fill", "stroke", "stroke-width", "stroke-dasharray",
                  "font-family", "font-size", "font-weight", "transform", "marker-end"}
    for element in root.iter():
        if element.tag not in tags or any(key not in attributes or
                "url(" in value.lower() and (key != "marker-end" or value != "url(#arrow)")
                for key, value in element.attrib.items()):
            raise ValueError("The SVG contains unsupported elements or links.")
