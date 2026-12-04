"""Versioned projection of stored passages and native layout observations."""

import math
import re
from collections import defaultdict
from itertools import groupby

from navigator.layout import Layout

NUMERIC_HEADING = re.compile(r"^(\d{1,2}(?:\.\d{1,2}){0,5})\.?\s+([^\n]{2,100})$")
RULE_HEADING = re.compile(r"^Rule \d{1,2}:\s+[^.!?]{3,100}$", re.I)
INLINE_CAPTION_REFERENCE = re.compile(
    r"^(?:figure|fig\.|table)\s+[A-Z]?\d+[A-Za-z]?\s+(?:shows?|displays?|illustrates?|presents?)\b", re.I,
)
REFERENCE_START = re.compile(r"^(?:\[\d{1,4}\]|\d{1,4}[.)])\s+\S")
CITATION_MARK = re.compile(r"\[\d{1,4}(?:\s*[,;–-]\s*\d{1,4})*\]")
DOI = re.compile(r"(?<!\w)10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I)
EQUATION = re.compile(r"^[^\n]{1,100}[=≤≥≈][^\n]{1,100}\(\d{1,3}[a-z]?\)\s*$", re.I)
FOOTNOTE = re.compile(r"^(?:[*†‡]|\d{1,2}[.)]?)\s+\S")
MAX_INLINE_MARKERS = 1000
SECTION_ROLES = {
    "abstract": "abstract",
    "methods": "methods",
    "method": "methods",
    "methodology": "methods",
    "materials and methods": "methods",
    "experimental setup": "methods",
    "experiments": "methods",
    "results": "results",
    "results and discussion": "results",
    "references": "references",
    "bibliography": "references",
}


def _region(paper_id, element_id, page, bbox):
    return {"id": element_id, "paper_id": paper_id, "page": page, "bbox": bbox, "extraction": "native"}


def _candidate_figures(paper_id, layout, captions):
    by_page = {page.page: page.images for page in layout.pages}
    pairs = []
    for caption in captions:
        if caption["kind"] != "figure_caption":
            continue
        x0, y0, x1, _ = caption["bbox"]
        regions = [
            _region(paper_id, f"{paper_id}.layout1.image.{caption['page']}.{index}", caption["page"], image)
            for index, image in enumerate(by_page.get(caption["page"], []), 1)
            if 0 <= y0 - image[3] <= 85
            and max(0, min(x1, image[2]) - max(x0, image[0])) >= 0.5 * min(x1 - x0, image[2] - image[0])
        ]
        figure = {"caption_id": caption["id"], "image": None, "status": "unresolved", "regions": regions}
        if len(regions) == 1:
            figure.update(image=regions[0], status="candidate")
        elif len(regions) > 1:
            figure["status"] = "ambiguous"
            if len(regions) <= 4 and all(
                _image_overlap(left["bbox"], right["bbox"])
                for index, left in enumerate(regions) for right in regions[index + 1:]
            ):
                figure["status"] = "overlapping_candidates"
        pairs.append(figure)
    seen = defaultdict(list)
    for figure in pairs:
        for region in figure["regions"]:
            seen[region["id"]].append(figure)
    for uses in seen.values():
        if len(uses) > 1:
            for figure in uses:
                figure.update(image=None, status="ambiguous")
    return pairs


def _image_overlap(left, right):
    """Recognize overlapping native placements without choosing a visible clip."""
    return all(
        min(left[axis + 2], right[axis + 2]) - max(left[axis], right[axis])
        >= 0.7 * min(left[axis + 2] - left[axis], right[axis + 2] - right[axis])
        for axis in (0, 1)
    )


def _tables(paper_id, layout, captions):
    by_page = defaultdict(list)
    for caption in captions:
        if caption["kind"] == "table_caption":
            by_page[caption["page"]].append(caption)
    for ordinal, grid in enumerate(layout.grids, 1):
        grid_id = f"{paper_id}.layout1.grid.{ordinal}"
        candidates = [
            caption for caption in by_page[grid.page]
            if 0 <= grid.bbox[1] - caption["bbox"][3] <= 72
            and min(grid.bbox[2], caption["bbox"][2]) > max(grid.bbox[0], caption["bbox"][0])
        ]
        yield _region(paper_id, grid_id, grid.page, grid.bbox) | {
            "rows": grid.rows, "columns": grid.columns,
            "caption_id": candidates[0]["id"] if len(candidates) == 1 else None,
            "cells": [
                _region(paper_id, f"{grid_id}.{cell.row}.{cell.column}", grid.page, cell.bbox)
                | {"row": cell.row, "column": cell.column, "text": cell.text}
                for cell in grid.cells
            ],
        }


def _margin_candidates(passages, pages):
    groups = defaultdict(list)
    for source in passages:
        bounds = pages.get(source["page"])
        if not bounds or source["extraction"] != "native":
            continue
        _, top, _, bottom = bounds
        _, y0, _, y1 = source["bbox"]
        margin = min(48, (bottom - top) * 0.08)
        if y1 <= top + margin or y0 >= bottom - margin:
            quote = source["quote"].strip()
            if len(quote) <= 120 and "\n" not in quote and quote:
                side = "header" if y1 <= top + margin else "footer"
                groups[(side, re.sub(r"\d+", "#", quote.casefold()))].append(source)
    minimum = max(2, math.ceil(len(pages) * 0.5))
    return {source["id"]: side for (side, _), group in groups.items()
            if len({source["page"] for source in group}) >= minimum for source in group}


def _reading_order(passages, pages, margins):
    """Reorder only pages with clear three-column geometry and marginal spanning blocks."""
    ordered = []
    adjusted = []
    for page, group in groupby(passages, key=lambda item: item["page"]):
        group = list(group)
        bounds = pages.get(page)
        body = [item for item in group if item["id"] not in margins and item["extraction"] == "native"]
        if bounds is None or len(body) < 9:
            ordered.extend(group)
            continue
        left = min(item["bbox"][0] for item in body)
        right = max(item["bbox"][2] for item in body)
        width = (right - left) / 3
        cuts = [left + width, left + 2 * width]
        columns = [[], [], []]
        spanning = []
        for item in group:
            x0, _, x1, _ = item["bbox"]
            if item["id"] in margins or any(x0 < cut < x1 for cut in cuts):
                spanning.append(item)
            else:
                columns[sum(x0 >= cut for cut in cuts)].append(item)
        if any(len(column) < 3 for column in columns):
            ordered.extend(group)
            continue
        tops = [min(item["bbox"][1] for item in column) for column in columns]
        bottoms = [max(item["bbox"][3] for item in column) for column in columns]
        top, bottom = min(tops), max(bottoms)
        shared_height = min(bottoms) - max(tops)
        if (shared_height < (bounds[3] - bounds[1]) * 0.15
                or any(item["bbox"][3] > top and item["bbox"][1] < bottom for item in spanning)):
            ordered.extend(group)
            continue
        spanning.sort(key=lambda item: (item["bbox"][1], item["bbox"][0]))
        ordered.extend(item for item in spanning if item["bbox"][3] <= top)
        for column in columns:
            ordered.extend(sorted(column, key=lambda item: (item["bbox"][1], item["bbox"][0])))
        ordered.extend(item for item in spanning if item["bbox"][1] >= bottom)
        adjusted.append(page)
    return ordered, adjusted


def _unresolved_table_regions(layout, evidence, captions):
    by_page = defaultdict(list)
    for item in evidence:
        if item["kind"] == "text" and item["extraction"] == "native":
            by_page[item["page"]].append(item)
    rules = {page.page: page.horizontal_rules for page in layout.pages}
    for caption in captions:
        x0, _, x1, y1 = caption["bbox"]
        rails = rules.get(caption["page"], [])
        matches = []
        for top in rails:
            if not (0 <= top[1] - y1 <= 24 and top[0] - 2 <= x0 and x1 <= top[2] + 2):
                continue
            for bottom in rails:
                if (12 <= bottom[1] - top[3] <= 350
                        and abs(bottom[0] - top[0]) <= 2 and abs(bottom[2] - top[2]) <= 2):
                    matches.append((top, bottom))
                    break
        if len(matches) != 1:
            continue
        top, bottom = matches[0]
        fragments = [item["id"] for item in by_page[caption["page"]]
                     if item["bbox"][0] >= top[0] - 2 and item["bbox"][2] <= top[2] + 2
                     and item["bbox"][1] >= top[3] - 1 and item["bbox"][3] <= bottom[1] + 1]
        if fragments:
            yield {"caption_id": caption["id"], "page": caption["page"], "status": "unverified_region",
                   "bbox": (top[0], top[1], top[2], bottom[3]), "fragment_ids": fragments}


def build_structure(paper, passages, serialized_layout):
    layout = Layout.model_validate_json(serialized_layout) if serialized_layout is not None else None
    pages = {page.page: page.bounds for page in layout.pages} if layout else {}
    margins = _margin_candidates(passages, pages)
    passages, adjusted_pages = _reading_order(passages, pages, margins)
    sections = []
    stack = []
    evidence = []
    doi_candidates = []
    citation_markers = []
    continuations = []
    captions = []
    previous = None
    marker_limit_reached = False
    for source in passages:
        current = dict(source)
        page = source["page"]
        quote = source["quote"].strip()
        anchor = source["id"]
        role = margins.get(anchor) or source["kind"]
        if role in {"figure_caption", "table_caption"} and INLINE_CAPTION_REFERENCE.match(quote):
            role = "text"
        heading = NUMERIC_HEADING.fullmatch(quote)
        numbered = (heading and ("." in heading[1] or quote.startswith(heading[1] + "."))
                    and heading[2][0].isupper() and not heading[2].endswith((".", "!", "?")))
        name = (heading[2] if heading else quote).casefold()
        under_references = bool(stack and stack[-1]["role"] == "references")
        if anchor not in margins and (
            source["kind"] == "heading" or name in SECTION_ROLES
            or (not under_references and (numbered or RULE_HEADING.fullmatch(" ".join(quote.split()))))
        ):
            depth = heading[1].count(".") + 1 if heading else 1
            while stack and stack[-1]["depth"] >= depth:
                stack.pop()
            section = {"id": anchor, "parent_id": stack[-1]["id"] if stack else None,
                       "depth": depth, "title": quote,
                       "role": SECTION_ROLES.get(name, "appendix" if name.startswith("appendix") else "section")}
            sections.append(section)
            stack.append(section)
            role = "section_heading"
        elif role in {"table_caption", "figure_caption"}:
            captions.append(source)
        elif role == "text":
            if under_references:
                role = "reference_start" if REFERENCE_START.match(quote) else "reference_text"
            elif EQUATION.fullmatch(quote):
                role = "equation_candidate"
            elif page in pages and source["bbox"][1] >= 0.82 * pages[page][3] and FOOTNOTE.match(quote):
                role = "footnote_candidate"

        current.update(role=role, section_id=stack[-1]["id"] if stack and anchor not in margins else None)
        evidence.append(current)
        if anchor in margins:
            continue
        for match in DOI.finditer(source["quote"]):
            if len(doi_candidates) >= MAX_INLINE_MARKERS:
                marker_limit_reached = True
                break
            value = match.group().rstrip(".,;:")
            while value.endswith(")") and value.count(")") > value.count("("):
                value = value[:-1]
            doi_candidates.append({"value": value, "evidence_id": anchor, "in_references": under_references})
        if not under_references:
            for match in CITATION_MARK.finditer(source["quote"]):
                if len(citation_markers) >= MAX_INLINE_MARKERS:
                    marker_limit_reached = True
                    break
                citation_markers.append({"text": match.group(), "evidence_id": anchor, "offset": match.start()})
        if (
            previous and page == previous["page"] + 1 and current["section_id"] == previous["section_id"]
            and current["role"] == previous["role"] == "text"
            and previous["page"] in pages and page in pages
            and previous["bbox"][3] >= 0.8 * pages[previous["page"]][3]
            and source["bbox"][1] <= 0.2 * pages[page][3]
            and previous["quote"].rstrip()[-1:] not in {".", "!", "?", ":"}
            and quote[:1].islower()
        ):
            continuations.append({"from_id": previous["id"], "to_id": anchor, "status": "candidate"})
        previous = current
    tables = list(_tables(paper["id"], layout, captions)) if layout else []
    associated_captions = {table["caption_id"] for table in tables}
    unresolved = [caption for caption in captions
                  if caption["kind"] == "table_caption" and caption["id"] not in associated_captions]
    return {
        "schema_version": 1,
        "paper": paper,
        "sections": sections,
        "elements": evidence,
        "doi_candidates": doi_candidates,
        "citation_markers": citation_markers,
        "continuations": continuations,
        "tables": tables,
        "table_regions": list(_unresolved_table_regions(layout, evidence, unresolved)) if layout else [],
        "figures": _candidate_figures(paper["id"], layout, captions) if layout else [],
        "quality": {
            "native_layout": "available" if layout else "not_recorded",
            "grid_strategy": "ruled_native" if layout else None,
            "grid_uninspected_pages": layout.grid_uninspected_pages if layout else [],
            "grid_incomplete_pages": layout.grid_incomplete_pages if layout else [],
            "image_incomplete_pages": layout.image_incomplete_pages if layout else [],
            "three_column_order_pages": adjusted_pages,
            "unresolved_table_caption_ids": [caption["id"] for caption in unresolved],
            "marker_limit_reached": marker_limit_reached,
        },
    }
