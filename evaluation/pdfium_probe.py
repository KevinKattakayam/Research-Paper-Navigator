"""Offline feasibility probe for born-digital PDFium text and highlighted previews.

This is a lab command, with no upload handler and no integration with the hosted image.
"""

import codecs
import errno
import io
import json
import resource
import socket
import sys
from contextlib import closing

from navigator.pdf_confinement import confine

MAX_BYTES = 2 * 1024 * 1024
MAX_TEXT = 16_000
MAX_PAGES = 12
MAX_PIXELS = 2_000_000


def denied(operation):
    try:
        operation()
    except OSError as error:
        if error.errno in (errno.EACCES, errno.EPERM):
            return True
        raise
    return False


def run():
    memory = 160 * 1024 * 1024
    resource.setrlimit(resource.RLIMIT_AS, (memory, memory))
    resource.setrlimit(resource.RLIMIT_CPU, (3, 3))
    resource.setrlimit(resource.RLIMIT_FSIZE, (MAX_BYTES, MAX_BYTES))
    resource.setrlimit(resource.RLIMIT_NOFILE, (32, 32))
    resource.setrlimit(resource.RLIMIT_CORE, (0, 0))

    import pypdfium2 as pdfium
    from PIL import Image, ImageDraw

    codecs.lookup("utf-16-le")
    # Load the built-in RGB drawing and PNG paths before filesystem access is blocked.
    image = Image.new("RGB", (8, 8))
    ImageDraw.Draw(image).rectangle((1, 1, 5, 5), outline="red")
    image.save(io.BytesIO(), format="PNG")
    confine()
    if not denied(lambda: open("/etc/hosts", "rb").close()) or not denied(lambda: socket.socket().close()):
        raise RuntimeError("PDFium confinement checks failed.")

    source = sys.stdin.buffer.read(MAX_BYTES + 1)
    if len(source) > MAX_BYTES or not source.startswith(b"%PDF-"):
        raise ValueError("The fixture is not a bounded PDF.")
    with pdfium.PdfDocument(source) as document:
        if not 1 <= len(document) <= MAX_PAGES:
            raise ValueError("The fixture exceeds the page limit.")
        if sys.argv[1] not in ("extract", "preview"):
            raise ValueError("Choose extract or preview.")
        with closing(document[0]) as page:
            width, height = page.get_size()
            if page.get_rotation() or page.get_bbox() != (0, 0, width, height):
                raise ValueError("The feasibility probe requires an upright, uncropped fixture.")
            if not 1 <= width <= 2000 or not 1 <= height <= 2000 or width * height > MAX_PIXELS:
                raise ValueError("The first page exceeds the preview limit.")
            with closing(page.get_textpage()) as text:
                count = text.count_chars()
                if not 1 <= count <= MAX_TEXT:
                    raise ValueError("The first page has no bounded native text.")
                # The fixture command highlights a single first line. Preserve its exact returned text.
                line = text.get_text_range().splitlines()[0]
                if not line.strip() or not line.isascii():
                    raise ValueError("The first native line must be a nonempty ASCII fixture.")
                spans = [text.get_charbox(index) for index in range(len(line))]
                x1 = min(box[0] for box in spans)
                y1 = height - max(box[3] for box in spans)
                x2 = max(box[2] for box in spans)
                y2 = height - min(box[1] for box in spans)
            bbox = [x1, y1, x2, y2]
            if not (0 <= x1 < x2 <= width and 0 <= y1 < y2 <= height):
                raise ValueError("The fixture requires unsupported page coordinate normalization.")
            if sys.argv[1] == "extract":
                print(json.dumps({"page": 1, "pages": len(document), "quote": line, "bbox": bbox,
                                  "size": [width, height], "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                                  "filesystem_denied": True, "network_denied": True}))
                return
            with closing(page.render(scale=1)) as bitmap:
                preview = bitmap.to_pil()
                ImageDraw.Draw(preview).rectangle(tuple(bbox), outline="red", width=2)
                preview.save(sys.stdout.buffer, format="PNG")


if __name__ == "__main__":
    run()
