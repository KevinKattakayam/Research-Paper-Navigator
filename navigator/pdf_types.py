"""Types and upload limit shared by the parser and the research API."""

from typing import Literal

MAX_PDF_BYTES = 12 * 1024 * 1024
BBox = tuple[float, float, float, float]
ElementKind = Literal["text", "heading", "figure_caption", "table_caption"]
ExtractionMethod = Literal["native", "ocr"]
OCRIssue = Literal["page_budget", "page_dimensions", "recognition_failed"]
