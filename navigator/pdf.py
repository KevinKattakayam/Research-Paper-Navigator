"""Bounded extraction of source passages from text PDFs."""

import math
import re
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Literal

import pymupdf

from navigator.layout import Layout, extract_layout

MAX_PDF_BYTES = 12 * 1024 * 1024
MAX_PAGES = 250
MAX_TEXT_CHARS = 2_000_000
MAX_PASSAGES = 10_000
MAX_OCR_PAGES = 10
OCR_DPI = 144
MAX_OCR_PIXELS = 8_000_000
MAX_OCR_EDGE = 4096
PARSER_VERSION = "1"
OCR_PARSER_VERSION = "2"
PDF_LOCK = Lock()  # PyMuPDF does not support concurrent threads.
BBox = tuple[float, float, float, float]
ElementKind = Literal["text", "heading", "figure_caption", "table_caption"]
ExtractionMethod = Literal["native", "ocr"]
OCRIssue = Literal["page_budget", "page_dimensions", "recognition_failed"]

HEADINGS = re.compile(
    r"(?:\d+(?:\.\d+)*\.?\s+)?(?:abstract|introduction|background|related work|"
    r"materials and methods|methods?|methodology|experimental setup|experiments?|results?|"
    r"results and discussion|discussion|limitations?|conclusions?|future work|"
    r"references|acknowledg[e]?ments?|appendix(?:\s+[a-z0-9]+)?)",
    re.IGNORECASE,
)
CAPTION = re.compile(r"^(figure|fig\.|table)\s+[A-Z]?\d+[A-Za-z]?(?:[.:\s]|$)", re.I)


class InvalidPDF(ValueError):
    """An upload could not be safely processed within the local profile."""


@dataclass(frozen=True)
class OCRConfig:
    language: str
    tessdata: Path

    def validate(self) -> None:
        if not re.fullmatch(r"[a-z0-9_]+(?:\+[a-z0-9_]+)*", self.language):
            raise RuntimeError("RPN_OCR_LANGUAGE must list Tesseract language codes.")
        if not all((self.tessdata / f"{code}.traineddata").is_file()
                   for code in self.language.split("+")):
            raise RuntimeError("Requested OCR language data are missing from TESSDATA_PREFIX.")


@dataclass(frozen=True)
class Passage:
    page: int
    bbox: BBox
    section: str | None
    kind: ElementKind
    quote: str
    extraction: ExtractionMethod = "native"


@dataclass(frozen=True)
class Paper:
    title: str | None
    authors: str | None
    page_count: int
    pages_without_text: list[int]
    passages: list[Passage]
    ocr_pages: list[int]
    ocr_issues: dict[int, OCRIssue]
    layout: Layout | None = None

    @property
    def parser_version(self) -> str:
        return OCR_PARSER_VERSION if self.ocr_pages or self.ocr_issues else PARSER_VERSION


def has_pdf_header(data: bytes) -> bool:
    return data.startswith(b"%PDF-")


def parse_pdf(data: bytes, ocr: OCRConfig | None = None, *, structured: bool = False) -> Paper:
    if len(data) > MAX_PDF_BYTES:
        raise InvalidPDF("The PDF exceeds the 12 MiB limit.")
    if not has_pdf_header(data):
        raise InvalidPDF("Expected a PDF file.")
    with PDF_LOCK:
        try:
            with pymupdf.open(stream=data, filetype="pdf") as document:
                if document.needs_pass:
                    raise InvalidPDF("Encrypted PDFs require an unlocked copy.")
                if document.is_repaired:
                    raise InvalidPDF("The PDF is damaged and required repair.")
                if not 1 <= document.page_count <= MAX_PAGES:
                    raise InvalidPDF(f"The PDF must contain between 1 and {MAX_PAGES} pages.")
                return _extract(document, ocr, structured)
        except (pymupdf.FileDataError, RuntimeError, OverflowError) as exc:
            raise InvalidPDF("The PDF could not be parsed.") from exc


def _extract(document: pymupdf.Document, ocr: OCRConfig | None, structured: bool) -> Paper:
    metadata = document.metadata or {}
    passages = []
    empty_pages = []
    section = None
    characters = 0
    ocr_pages = []
    ocr_issues = {}
    attempts = 0
    for page in document:
        page_number = page.number + 1
        extraction: ExtractionMethod = "native"
        blocks = _ordered_blocks(page)
        if ocr and not blocks and page.get_image_info():
            if attempts >= MAX_OCR_PAGES:
                ocr_issues[page_number] = "page_budget"
            elif not _within_ocr_dimensions(page.rect):
                ocr_issues[page_number] = "page_dimensions"
            else:
                attempts += 1
                try:
                    blocks = _recognize_page(page, ocr)
                except (pymupdf.FileDataError, RuntimeError, ValueError, OverflowError):
                    ocr_issues[page_number] = "recognition_failed"
                if blocks:
                    ocr_pages.append(page_number)
                    extraction = "ocr"
        for bbox, quote in blocks:
            if HEADINGS.fullmatch(quote.strip()):
                section = quote.strip()
                kind: ElementKind = "heading"
            elif match := CAPTION.match(quote.lstrip()):
                kind = "table_caption" if match[1].lower() == "table" else "figure_caption"
            else:
                kind = "text"
            passages.append(Passage(page_number, bbox, section, kind, quote, extraction))
            characters += len(quote)
            if characters > MAX_TEXT_CHARS or len(passages) > MAX_PASSAGES:
                raise InvalidPDF("The extracted text exceeds this workspace's processing limits.")
        if not blocks:
            empty_pages.append(page_number)
    return Paper(
        (metadata.get("title") or "").strip()[:300] or None,
        (metadata.get("author") or "").strip()[:300] or None,
        document.page_count,
        empty_pages,
        passages,
        ocr_pages,
        ocr_issues,
        extract_layout(document) if structured else None,
    )


def _within_ocr_dimensions(rect: pymupdf.Rect) -> bool:
    if not math.isfinite(rect.width) or not math.isfinite(rect.height):
        return False
    width = math.ceil(rect.width * OCR_DPI / 72)
    height = math.ceil(rect.height * OCR_DPI / 72)
    return 1 <= width <= MAX_OCR_EDGE and 1 <= height <= MAX_OCR_EDGE and width * height <= MAX_OCR_PIXELS


def _recognize_page(page: pymupdf.Page, config: OCRConfig) -> list[tuple[BBox, str]]:
    # Recognize the displayed orientation, then map regions back into the source page.
    pixmap = page.get_pixmap(dpi=OCR_DPI, annots=False)
    data = pixmap.pdfocr_tobytes(language=config.language, tessdata=str(config.tessdata))
    with pymupdf.open(stream=data, filetype="pdf") as recognized:
        layer = recognized[0]
        transform = layer.rect.torect(page.rect) * page.derotation_matrix
        return [(tuple(pymupdf.Rect(bbox) * transform), quote)
                for bbox, quote in _ordered_blocks(layer)]


def _ordered_blocks(page: pymupdf.Page) -> list[tuple[BBox, str]]:
    center = (page.rect * page.derotation_matrix).width / 2
    blocks = []
    for block in page.get_text("dict", flags=pymupdf.TEXTFLAGS_BLOCKS)["blocks"]:
        if block["type"] != 0:
            continue
        bbox = tuple(block["bbox"])
        lines = [(tuple(line["bbox"]), "".join(span["text"] for span in line["spans"]))
                 for line in block["lines"]]
        lines = [(box, text) for box, text in lines if text.strip() and all(map(math.isfinite, box))]
        if not lines or not all(map(math.isfinite, bbox)):
            continue
        # MuPDF can group aligned lines across a gutter into a single wide block.
        on_left = [line for line in lines if line[0][2] <= center - 4]
        on_right = [line for line in lines if line[0][0] >= center + 4]
        if on_left and on_right and len(on_left) + len(on_right) == len(lines):
            blocks.extend(lines)
        else:
            blocks.append((bbox, "\n".join(text for _, text in lines)))
    # Only assume two columns when two separated groups overlap vertically.
    left = [item for item in blocks if item[0][2] <= center - 4]
    right = [item for item in blocks if item[0][0] >= center + 4]

    def position(item: tuple[BBox, str]) -> tuple[float, float]:
        return item[0][1], item[0][0]

    if not left or not right:
        return sorted(blocks, key=position)
    upper = max(min(item[0][1] for item in left), min(item[0][1] for item in right))
    lower = min(max(item[0][3] for item in left), max(item[0][3] for item in right))
    if lower <= upper:
        return sorted(blocks, key=position)
    # Full-width elements act as separators between independently ordered columns.
    spanning = sorted(
        (item for item in blocks if item[0][2] > center - 4 and item[0][0] < center + 4),
        key=position,
    )
    pending = sorted(left, key=position) + sorted(right, key=position)
    ordered = []
    for item in spanning:
        ordered.extend(block for block in pending if block[0][1] < item[0][1])
        pending = [block for block in pending if block[0][1] >= item[0][1]]
        ordered.append(item)
    return ordered + pending


def render_passage(data: bytes, page_number: int, bbox: BBox) -> bytes:
    with PDF_LOCK, pymupdf.open(stream=data, filetype="pdf") as document:
        page = document[page_number - 1]
        page.draw_rect(pymupdf.Rect(bbox), color=(0.75, 0.16, 0.09), width=2, overlay=True)
        longest_edge = max(page.rect.width, page.rect.height, 1)
        scale = min(2, 1400 / longest_edge)
        return page.get_pixmap(matrix=pymupdf.Matrix(scale, scale), annots=False).tobytes("png")
