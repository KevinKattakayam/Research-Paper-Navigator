"""Bounded native PDF layout extraction. Geometry uses unrotated PyMuPDF points."""

from __future__ import annotations

import math
from typing import TYPE_CHECKING
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    import pymupdf

Box = tuple[float, float, float, float]
MAX_GRID_PAGES = 40
MAX_GRID_CELLS = 4000
MAX_CELLS_PER_TABLE = 500
MAX_GRID_TEXT = 100_000
MAX_VECTOR_PATHS = 2500
MAX_IMAGE_REGIONS = 500


class Cell(BaseModel):
    row: int
    column: int
    bbox: Box | None
    text: str | None


class Grid(BaseModel):
    page: int
    bbox: Box
    rows: int
    columns: int
    cells: list[Cell]


class PageLayout(BaseModel):
    page: int
    bounds: Box
    images: list[Box]
    horizontal_rules: list[Box] = Field(default_factory=list)


class Layout(BaseModel):
    pages: list[PageLayout]
    grids: list[Grid]
    grid_uninspected_pages: list[int]
    grid_incomplete_pages: list[int]
    image_incomplete_pages: list[int]


def _box(rect) -> Box:
    return tuple(rect)


def _valid_box(rect) -> bool:
    return rect is not None and all(map(math.isfinite, rect)) and rect[0] < rect[2] and rect[1] < rect[3]


def extract_layout(document: pymupdf.Document) -> Layout:
    result = Layout(pages=[], grids=[], grid_uninspected_pages=[],
                    grid_incomplete_pages=[], image_incomplete_pages=[])
    grid_cells = grid_text = image_count = 0
    for page in document:
        number = page.number + 1
        bounds = page.rect * page.derotation_matrix
        images = []
        if image_count < MAX_IMAGE_REGIONS:
            try:
                regions = (info["bbox"] for info in page.get_image_info())
                images = [tuple(region) for region in regions if _valid_box(region)]
                images = sorted(set(images), key=lambda box: (box[1], box[0], box[3], box[2]))
            except (RuntimeError, ValueError, OverflowError):
                result.image_incomplete_pages.append(number)
        remaining_images = MAX_IMAGE_REGIONS - image_count
        if not remaining_images or len(images) > remaining_images:
            result.image_incomplete_pages.append(number)
            images = images[:remaining_images]
        image_count += len(images)
        page_layout = PageLayout(page=number, bounds=_box(bounds), images=images)
        result.pages.append(page_layout)

        if number > MAX_GRID_PAGES or grid_cells >= MAX_GRID_CELLS or grid_text >= MAX_GRID_TEXT:
            result.grid_uninspected_pages.append(number)
            continue
        try:
            paths = page.get_drawings()
            if len(paths) > MAX_VECTOR_PATHS or sum(len(path["items"]) for path in paths) > MAX_VECTOR_PATHS:
                result.grid_uninspected_pages.append(number)
                continue
            if not paths:
                continue
            page_layout.horizontal_rules = sorted({
                _box(path["rect"]) for path in paths
                if all(map(math.isfinite, path["rect"]))
                and path["rect"].width >= 100 and 0 <= path["rect"].height <= 1
                and 1 <= len(path["items"]) <= 4
                and all(item[0] in {"l", "re"} for item in path["items"])
            }, key=lambda box: (box[1], box[0], box[2], box[3]))[:40]
            grids = page.find_tables(strategy="lines_strict", paths=paths).tables
            for grid in sorted(grids, key=lambda item: (item.bbox[1], item.bbox[0])):
                slots = grid.row_count * grid.col_count
                if not _valid_box(grid.bbox) or slots > min(MAX_CELLS_PER_TABLE, MAX_GRID_CELLS - grid_cells):
                    result.grid_incomplete_pages.append(number)
                    break
                texts = grid.extract()
                if len(texts) != grid.row_count or any(len(row) != grid.col_count for row in texts):
                    result.grid_incomplete_pages.append(number)
                    break
                cells = []
                for row_index, row in enumerate(grid.rows):
                    for column, rect in enumerate(row.cells):
                        bbox = _box(rect) if _valid_box(rect) else None
                        cells.append(Cell(row=row_index + 1, column=column + 1, bbox=bbox,
                                          text=texts[row_index][column] if bbox else None))
                char_count = sum(len(cell.text or "") for cell in cells)
                if len(cells) != slots or grid_text + char_count > MAX_GRID_TEXT:
                    result.grid_incomplete_pages.append(number)
                    break
                result.grids.append(Grid(page=number, bbox=_box(grid.bbox), rows=grid.row_count,
                                         columns=grid.col_count, cells=cells))
                grid_cells += slots
                grid_text += char_count
        except (RuntimeError, ValueError, IndexError, OverflowError):
            result.grid_incomplete_pages.append(number)
    return result
