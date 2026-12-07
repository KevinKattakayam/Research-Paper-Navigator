"""Offline feasibility probe for born-digital PDFium text and highlighted previews.

This is a lab command, with no upload handler and no integration with the hosted image.
"""

import codecs
import errno
import hashlib
import io
import json
import os
import re
import resource
import socket
import sys
from contextlib import closing

from navigator.pdf_confinement import confine

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 16_000
MAX_PAGES = 12
MAX_PIXELS = 2_000_000
MAX_LINES = 512
MAX_MANIFEST_BYTES = 1024 * 1024
SECTION_NAMES = {"abstract", "introduction", "methods", "materials and methods", "results", "discussion",
                 "conclusion", "conclusions", "references"}
TABLE_CAPTION = re.compile(r"^\s*Table\s+\d+[A-Za-z]?[.:\s]", re.I)
TABLE_VALUE = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:\s*±\s*\d+(?:\.\d+)?)?%?(?![\w.])")


def display_box(page_box, rotation, source_box):
    left, bottom, right, top = page_box
    x1, y1, x2, y2 = source_box
    if not (left <= x1 < x2 <= right and bottom <= y1 < y2 <= top):
        raise ValueError("The exact source line is partially outside the visible page.")
    # Convert PDF canvas coordinates to points from the displayed top-left corner.
    transforms = {
        0: (x1 - left, top - y2, x2 - left, top - y1),
        90: (y1 - bottom, x1 - left, y2 - bottom, x2 - left),
        180: (right - x2, y1 - bottom, right - x1, y2 - bottom),
        270: (top - y2, right - x2, top - y1, right - x1),
    }
    return transforms[rotation]


def denied(operation):
    try:
        operation()
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EPERM):
            return True
        raise
    return False


def source_line_box(pdfium, text, line, offset):
    # PDFium indexes UTF-16 code units, including one entry per surrogate.
    if any(char in "\ufffd\x00" for char in line):
        raise ValueError("The fixture line contains an unmappable character.")
    encoded = line.encode("utf-16-le")
    units = [int.from_bytes(encoded[pos:pos + 2], "little") for pos in range(0, len(encoded), 2)]
    spans = []
    for pos, unit in enumerate(units):
        index = pdfium.raw.FPDFText_GetCharIndexFromTextIndex(text, offset + pos)
        if index < 0:
            raise ValueError("The fixture line could not be matched to exact glyph coordinates.")
        glyph = pdfium.raw.FPDFText_GetUnicode(text, index)
        # PDFium's text stream uses U+FFFE for the soft hyphen glyph it exposes as 0x02.
        matched = (glyph == 2 and pdfium.raw.FPDFText_IsHyphen(text, index) == 1
                   if unit == 0xfffe else glyph == unit)
        if not matched:
            raise ValueError("The fixture line could not be matched to exact glyph coordinates.")
        spans.append(text.get_charbox(index))
    return (min(box[0] for box in spans), min(box[1] for box in spans),
            max(box[2] for box in spans), max(box[3] for box in spans))


def dimensions(page):
    width, height = page.get_size()
    if not 1 <= width <= 2000 or not 1 <= height <= 2000 or width * height > MAX_PIXELS:
        raise ValueError("The page exceeds the preview limit.")
    return width, height


def native_manifest(pdfium, document, source, *, max_lines=MAX_LINES):
    pages, passages, extras = [], [], []
    section = None
    for number in range(1, len(document) + 1):
        with closing(document[number - 1]) as page, closing(page.get_textpage()) as text:
            width, height = dimensions(page)
            if text.count_chars() > MAX_TEXT:
                raise ValueError("A page exceeds the native text limit.")
            pages.append({"page": number, "size": [width, height]})
            if not text.count_chars():
                continue
            page_text = text.get_text_range(errors="strict")
            previous_end = offset = 0
            page_lines = []
            for match in re.finditer(r"[^\r\n]+", page_text):
                quote = match.group()
                offset += len(page_text[previous_end:match.end()].encode("utf-16-le")) // 2
                previous_end = match.end()
                if not quote.strip():
                    continue
                if len(passages) >= max_lines:
                    raise ValueError("The document exceeds the passage limit.")
                start = offset - len(quote.encode("utf-16-le")) // 2
                box = source_line_box(pdfium, text, quote, start)
                bbox = display_box(page.get_bbox(), page.get_rotation(), box)
                quote = quote.replace("\ufffe", "\u00ad")
                heading = quote.strip().casefold() in SECTION_NAMES
                caption = bool(TABLE_CAPTION.match(quote))
                if heading:
                    section = quote.strip()
                passages.append({"ordinal": len(passages) + 1, "page": number, "quote": quote, "bbox": bbox,
                                 "kind": "heading" if heading else "table_caption" if caption else "text",
                                 "section": section})
                page_lines.append((quote, start, bbox, caption, section))
            # Add only exact, independently boxed subpassages from apparent table rows.
            # Originals retain their ordinal order and remain the canonical full lines.
            caption_box = None
            table_rows = []
            seen = set()
            for quote, start, bbox, caption, part_section in page_lines:
                if caption:
                    caption_box = bbox
                    continue
                if caption_box is None or bbox[1] - caption_box[3] > 500:
                    continue
                values = [item for item in TABLE_VALUE.finditer(quote)
                          if "." in item.group() or "±" in item.group() or "%" in item.group()]
                if len(values) < 3:
                    continue
                table_rows.append((bbox, caption_box))
                first_decimal = re.search(r"\d+\.\d+", quote)
                prefix = quote[:first_decimal.start()].strip() if first_decimal else ""
                parts = [(prefix, quote.index(prefix))] if prefix else []
                parts.extend((item.group(), item.start()) for item in values)
                for value, position in parts:
                    key = (number, start, position, value)
                    if key in seen or len(extras) >= 1200:
                        continue
                    seen.add(key)
                    unit_offset = len(quote[:position].encode("utf-16-le")) // 2
                    try:
                        child_box = display_box(page.get_bbox(), page.get_rotation(),
                                                source_line_box(pdfium, text, value, start + unit_offset))
                    except ValueError:
                        continue
                    extras.append({"page": number, "quote": value.replace("\ufffe", "\u00ad"),
                                   "bbox": child_box, "kind": "text", "section": part_section})
            # Split adjacent header words only when they sit immediately above a
            # numeric table row. Wide gaps delimit separate metric columns.
            for quote, start, bbox, caption, part_section in page_lines:
                if caption or any(bbox == row[0] for row in table_rows) or not any(
                                      0 <= row[0][1] - bbox[3] <= 55 and
                                      bbox[1] > row[1][3] for row in table_rows):
                    continue
                words = []
                for word in re.finditer(r"\S+", quote):
                    unit_offset = len(quote[:word.start()].encode("utf-16-le")) // 2
                    try:
                        box = display_box(page.get_bbox(), page.get_rotation(),
                                          source_line_box(pdfium, text, word.group(), start + unit_offset))
                    except ValueError:
                        words = []
                        break
                    words.append((word, box))
                if len(words) < 2:
                    continue
                groups = [[words[0]]]
                for current in words[1:]:
                    if current[1][0] - groups[-1][-1][1][2] > 9:
                        groups.append([])
                    groups[-1].append(current)
                for group in groups:
                    first, last = group[0][0], group[-1][0]
                    value = quote[first.start():last.end()]
                    if not value or len(extras) >= 1200:
                        continue
                    box = (min(item[1][0] for item in group), min(item[1][1] for item in group),
                           max(item[1][2] for item in group), max(item[1][3] for item in group))
                    extras.append({"page": number, "quote": value.replace("\ufffe", "\u00ad"),
                                   "bbox": box, "kind": "text", "section": part_section})
    if len(passages) + len(extras) > max_lines:
        raise ValueError("The document exceeds the passage limit.")
    for item in extras:
        passages.append({"ordinal": len(passages) + 1, **item})
    return {"sha256": hashlib.sha256(source).hexdigest(), "pages": pages, "passages": passages}


def page_preview(document, page_number, box, draw):
    if not 1 <= page_number <= len(document):
        raise ValueError("Citation page is outside the source PDF.")
    with closing(document[page_number - 1]) as page:
        width, height = dimensions(page)
        if box is not None:
            x1, y1, x2, y2 = box
            if not 0 <= x1 < x2 <= width or not 0 <= y1 < y2 <= height:
                raise ValueError("Citation geometry is outside the displayed source page.")
        with closing(page.render(scale=1)) as bitmap:
            preview = bitmap.to_pil()
            if box is not None:
                draw.Draw(preview).rectangle(box, outline="red", width=2)
            preview.save(sys.stdout.buffer, format="PNG")


def run():
    mode = sys.argv[1] if len(sys.argv) > 1 else ""
    if mode not in ("manifest", "extract", "preview", "citation-preview", "page-preview"):
        raise ValueError("Choose a supported PDF worker mode.")
    memory = 160 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_BYTES, MAX_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    import pypdfium2 as pdfium

    codecs.lookup("utf-16-le")
    hashlib.sha256(b"").digest()
    re.compile(r"[^\r\n]+")
    if mode in ("preview", "citation-preview", "page-preview"):
        from PIL import Image, ImageDraw

        # Load PNG dependencies before the filesystem is blocked.
        image = Image.new("RGB", (8, 8))
        ImageDraw.Draw(image).rectangle((1, 1, 5, 5), outline="red")
        image.save(io.BytesIO(), format="PNG")
    confine()
    if not denied(lambda: open("/etc/hosts", "rb").close()) or not denied(lambda: socket.socket().close()):
        raise RuntimeError("PDFium confinement checks failed.")

    input_limit = int(os.environ.get("RPN_PDFIUM_INPUT_BYTES", MAX_BYTES))
    if input_limit not in (MAX_BYTES, 10 * 1024 * 1024):
        raise ValueError("Unsupported PDF input bound.")
    source = sys.stdin.buffer.read(input_limit + 1)
    if len(source) > input_limit or not source.startswith(b"%PDF-"):
        raise ValueError("The fixture is not a bounded PDF.")
    max_pages, max_lines = (24, 2200) if input_limit > MAX_BYTES else (MAX_PAGES, MAX_LINES)
    with pdfium.PdfDocument(source) as document:
        if not 1 <= len(document) <= max_pages:
            raise ValueError("The fixture exceeds the page limit.")
        if mode == "manifest":
            manifest = json.dumps(native_manifest(pdfium, document, source, max_lines=max_lines), allow_nan=False)
            if len(manifest) > MAX_MANIFEST_BYTES:
                raise ValueError("The evidence manifest exceeds its size limit.")
            print(manifest)
            return
        if mode == "citation-preview" and len(sys.argv) == 7:
            page_preview(document, int(sys.argv[2]), tuple(map(float, sys.argv[3:])), ImageDraw)
            return
        if mode == "page-preview" and len(sys.argv) == 3:
            page_preview(document, int(sys.argv[2]), None, ImageDraw)
            return
        if mode in ("citation-preview", "page-preview"):
            raise ValueError("Missing or invalid page preview arguments.")
        with closing(document[0]) as page:
            width, height = dimensions(page)
            with closing(page.get_textpage()) as text:
                count = text.count_chars()
                if not 1 <= count <= MAX_TEXT:
                    raise ValueError("The first page has no bounded native text.")
                # The fixture command highlights a single first line. Preserve its exact returned text.
                line = text.get_text_range().partition("\r")[0].partition("\n")[0]
                if not line.strip() or not line.isascii():
                    raise ValueError("The first native line must be a nonempty ASCII fixture.")
                source_box = source_line_box(pdfium, text, line, 0)
                bbox = display_box(page.get_bbox(), page.get_rotation(), source_box)
            x1, y1, x2, y2 = bbox
            if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                raise ValueError("The fixture requires unsupported page coordinate normalization.")
            if mode == "extract":
                print(json.dumps({"page": 1, "pages": len(document), "quote": line, "bbox": bbox,
                                  "size": [width, height], "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                  "filesystem_denied": True, "network_denied": True}))
                return
            with closing(page.render(scale=1)) as bitmap:
                preview = bitmap.to_pil()
                position = bitmap.get_posconv(page)
                first_x, first_y = position.to_bitmap(*source_box[:2])
                last_x, last_y = position.to_bitmap(*source_box[2:])
                pixel_box = (min(first_x, last_x), min(first_y, last_y), max(first_x, last_x), max(first_y, last_y))
                ImageDraw.Draw(preview).rectangle(pixel_box, outline="red", width=2)
                preview.save(sys.stdout.buffer, format="PNG")


if __name__ == "__main__":
    run()
