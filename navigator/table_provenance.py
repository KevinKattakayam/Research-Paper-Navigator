"""Conservative geometry checks for a separately cited table result."""

import re

MEAN_SD = re.compile(r"^\s*\d+(?:\.\d+)?\s*(?:±|\+/-)\s*\d+(?:\.\d+)?\s*%?\s*$")
SINGLE_SCORE = re.compile(r"^\s*\d+(?:\.\d+)?\s*%?\s*$")
TABLE_CAPTION = re.compile(r"^\s*Table\s+\d+[A-Za-z]?[.:\s]", re.I)
DATASET_LABEL = re.compile(r"\b(?:CIFAR[- ]?\d+|ImageNet(?:[- ]?\d+\w*)?|SVHN|MNIST|COCO|SQuAD|GLUE)\b", re.I)
METRIC_LABEL = re.compile(r"\b(?:Top[- ]?\d+\s*Acc\.?|F1(?:@Top-\d+)?|Prec\.?@Top-\d+|Rec\.?@Top-\d+|Accuracy)\b", re.I)


def _overlap(a, b):
    return max(0.0, min(a[1], b[1]) - max(a[0], b[0]))


def table_association(score, row, column, caption):
    """Accept only one numeric cell under a cited heading in a cited table.

    The caller supplies exact stored passages. Geometry establishes a local
    association, not semantic equivalence of experimental conditions.
    """
    passages = (score, row, column, caption)
    if (len({item.id for item in passages}) != 4
            or len({(item.paper_id, item.page) for item in passages}) != 1
            or any(item.provenance != "server_verified" for item in passages)
            or any(item.kind != "text" for item in passages[:3])
            or not re.search(r"[A-Za-z]", row.quote)
            or not re.search(r"[A-Za-z]", column.quote)
            or len(re.findall(r"\d+\.\d+", row.quote)) > 0
            or len(re.findall(r"\d+\.\d+", column.quote)) > 0
            or (caption.kind != "table_caption" and not (caption.kind == "text"
                 and TABLE_CAPTION.match(caption.quote)))
            or not (SINGLE_SCORE.fullmatch(score.quote) or MEAN_SD.fullmatch(score.quote))):
        return False
    s, r, c, t = (item.bbox for item in passages)
    if any(box[0] >= box[2] or box[1] >= box[3] for box in (s, r, c, t)):
        return False
    score_height = s[3] - s[1]
    if c[2] - c[0] > max(90, 4 * (s[2] - s[0])):
        return False
    # A row label must be left of, and level with, the selected cell.
    if not (r[2] <= s[0] and _overlap((r[1], r[3]), (s[1], s[3]))
            >= min(score_height, r[3] - r[1]) * .45):
        return False
    # The selected column heading must actually cover the cell's centre.
    centre = (s[0] + s[2]) / 2
    if not (c[0] <= centre <= c[2] and c[3] <= s[1]
            and c[3] > t[1] and t[3] <= c[1]):
        return False
    # Caption and heading must be close enough to rule out a second table.
    return s[1] - c[3] <= 250 and c[1] - t[3] <= 150


def find_table_association(score, page_passages):
    """Find a unique cited row, column and caption, or abstain.

    Identical text in another table is irrelevant: each candidate must match
    the selected cell's geometry. Multi-column spanning headings remain
    ambiguous unless one heading covers only the cell's column.
    """
    peers = [item for item in page_passages if item.id != score.id and
             item.paper_id == score.paper_id and item.page == score.page]
    captions = [item for item in peers if item.kind == "table_caption" or
                (item.kind == "text" and TABLE_CAPTION.match(item.quote))]
    captions = [item for item in captions if item.bbox[3] < score.bbox[1]]
    if not captions:
        return None
    nearest_caption = max(captions, key=lambda item: item.bbox[3])
    # Ties in caption placement are not safely resolvable.
    if sum(item.bbox[3] == nearest_caption.bbox[3] for item in captions) != 1:
        return None
    rows = [item for item in peers if item.kind == "text" and item.bbox[2] <= score.bbox[0]
            and _overlap((item.bbox[1], item.bbox[3]), (score.bbox[1], score.bbox[3])) > 0
            and re.search(r"[A-Za-z]", item.quote) and not re.search(r"\d+\.\d+", item.quote)]
    columns = [item for item in peers if item.kind == "text" and item.bbox[3] <= score.bbox[1]
               and item.bbox[1] > nearest_caption.bbox[3]
               and item.bbox[0] <= (score.bbox[0] + score.bbox[2]) / 2 <= item.bbox[2]
               and re.search(r"[A-Za-z]", item.quote) and not re.search(r"\d+\.\d+", item.quote)
               and item.bbox[2] - item.bbox[0] <= max(90, 4 * (score.bbox[2] - score.bbox[0]))]
    if len(rows) > 12 or len(columns) > 12:
        return None
    valid = [(row, column) for row in rows for column in columns
             if table_association(score, row, column, nearest_caption)]
    if not valid:
        return None
    # Prefer the closest row label and nearest column heading. Equal or
    # crossing candidates signal a layout we cannot resolve deterministically.
    ranked = sorted(valid, key=lambda pair: (score.bbox[0] - pair[0].bbox[2],
                                             score.bbox[1] - pair[1].bbox[3]))
    best = ranked[0]
    if len(ranked) > 1 and (score.bbox[0] - ranked[1][0].bbox[2],
                            score.bbox[1] - ranked[1][1].bbox[3]) == (
                            score.bbox[0] - best[0].bbox[2], score.bbox[1] - best[1].bbox[3]):
        return None
    return {"row_label": best[0].id, "column_heading": best[1].id,
            "table_caption": nearest_caption.id}


def table_result_candidates(page_passages, *, context_passages=(), limit=80):
    """Suggest only cells with a unique cited row, heading, caption and root line."""
    from navigator.evidence_text import reported_numbers

    sources = list(page_passages)
    context_passages = list(context_passages)
    if len(sources) > 500 or len(context_passages) > 160:
        return []
    by_id = {item.id: item for item in sources}
    candidates = []
    for cell in sources:
        if cell.provenance != "server_verified" or cell.kind != "text":
            continue
        if not (SINGLE_SCORE.fullmatch(cell.quote) or MEAN_SD.fullmatch(cell.quote)):
            continue
        association = find_table_association(cell, sources)
        if association is None:
            continue
        roots = [item for item in sources if item.id != cell.id and item.kind == "text"
                 and 30 <= len(item.quote) <= 700 and cell.quote in item.quote
                 and item.bbox[0] <= cell.bbox[0] and item.bbox[1] <= cell.bbox[1]
                 and item.bbox[2] >= cell.bbox[2] and item.bbox[3] >= cell.bbox[3]]
        if len(roots) != 1:
            continue
        numbers = reported_numbers(cell.quote)
        if not numbers:
            continue
        score = numbers[0][0]
        fields = {"numerical_result": score}
        field_sources = {"numerical_result": cell.id}
        variation = re.search(r"(?:±|\+/-)\s*\d+(?:\.\d+)?", cell.quote)
        if variation:
            fields["variability"] = variation.group()
            field_sources["variability"] = cell.id
        context, citations, extra_links = _table_fields(cell, association,
                                                         [*sources, *context_passages], fields, field_sources)
        candidates.append({"citation_id": roots[0].id, "paper_id": cell.paper_id,
                           "page": cell.page, "section": cell.section,
                           "statement": roots[0].quote, "context": context,
                           "context_sources": citations, "table_links": association | extra_links,
                           "row_label": by_id[association["row_label"]].quote,
                           "column_heading": by_id[association["column_heading"]].quote,
                           "table_caption": by_id[association["table_caption"]].quote,
                           "score_citation_id": cell.id})
    candidates.sort(key=lambda item: (by_id[item["score_citation_id"]].bbox[1],
                                      by_id[item["score_citation_id"]].bbox[0]))
    return candidates[:limit]


def _table_fields(cell, association, sources, fields, citations):
    by_id = {item.id: item for item in sources}
    row, column, caption = (by_id[association[key]] for key in
                            ("row_label", "column_heading", "table_caption"))
    fields, citations = fields.copy(), citations.copy()
    lateral = [(abs((item.bbox[1] + item.bbox[3]) / 2 - (row.bbox[1] + row.bbox[3]) / 2), item)
               for item in sources if item.id not in association.values()
               and item.bbox[2] <= row.bbox[0] and DATASET_LABEL.fullmatch(item.quote.strip())
               and abs((item.bbox[1] + item.bbox[3]) / 2 - (row.bbox[1] + row.bbox[3]) / 2) <= 42]
    lateral.sort(key=lambda pair: pair[0])
    dataset_source = None
    if lateral and (len(lateral) == 1 or lateral[0][0] < lateral[1][0]):
        dataset_source = lateral[0][1]
    elif DATASET_LABEL.fullmatch(column.quote.strip()):
        dataset_source = column
    elif len(DATASET_LABEL.findall(caption.quote)) == 1:
        dataset_source = caption
    if dataset_source:
        match = DATASET_LABEL.search(dataset_source.quote)
        fields["dataset"] = match.group()
        citations["dataset"] = dataset_source.id
    metric_source = column if METRIC_LABEL.search(column.quote) else None
    if metric_source is None:
        headings = [item for item in sources if item.id != cell.id and item.kind == "text"
                    and METRIC_LABEL.search(item.quote) and caption.bbox[3] < item.bbox[1] < cell.bbox[1]
                    and cell.bbox[1] - item.bbox[3] <= 65]
        headings.sort(key=lambda item: (cell.bbox[1] - item.bbox[3], item.bbox[2] - item.bbox[0]))
        if headings:
            metric_source = headings[0]
    if metric_source is None and METRIC_LABEL.search(caption.quote):
        metric_source = caption
    if metric_source:
        metric = METRIC_LABEL.search(metric_source.quote)
        fields["metric"] = metric.group()
        citations["metric"] = metric_source.id
        split = re.search(r"\b(?:test|validation|training)\b", metric_source.quote, re.I)
        if split:
            fields["evaluation_split"] = split.group()
            citations["evaluation_split"] = metric_source.id
    if "evaluation_split" not in fields and "dataset" in fields:
        selected_dataset = re.sub(r"[\s-]", "", fields["dataset"].casefold())
        ordered = sorted((item for item in sources if item.paper_id == cell.paper_id),
                         key=lambda item: (item.page, int(item.id.split(".")[-2])))
        split_matches = []
        for index, item in enumerate(ordered):
            for match in re.finditer(r"\b(?:reserved for testing|test set|validation set)\b", item.quote, re.I):
                lead = " ".join(source.quote for source in ordered[max(0, index - 3):index])
                lead += " " + item.quote[:match.start()]
                names = DATASET_LABEL.findall(lead)
                if names and re.sub(r"[\s-]", "", names[-1].casefold()) == selected_dataset:
                    split_matches.append(("testing" if "testing" in match.group().casefold() or
                                           "test" in match.group().casefold() else "validation", item))
        labels = {label for label, _ in split_matches}
        if len(labels) == 1:
            label, cited = split_matches[0]
            literal = re.search(r"\b(?:testing|test|validation)\b", cited.quote, re.I)
            if literal:
                fields["evaluation_split"] = literal.group()
                citations["evaluation_split"] = cited.id
    protocol = re.search(r"\b\d+\s+epochs?\b", caption.quote, re.I)
    if protocol:
        fields["protocol"] = protocol.group()
        citations["protocol"] = caption.id
    links = {}
    context = [item for item in sources if item.page == cell.page and
               caption.bbox[1] <= item.bbox[1] < cell.bbox[1]]
    unique = {(item.quote, item.bbox): item for item in reversed(context)}
    stats = [item for item in unique.values() if re.search(r"\bmean\s*±\s*(?:std|standard deviation)\b", item.quote, re.I)]
    trials = [item for item in unique.values() if re.search(r"\b\d+\s+trials?\b", item.quote, re.I)]
    if len(stats) == 1 and len(trials) == 1:
        links = {"statistical_context": stats[0].id, "trial_count": trials[0].id}
    return fields, citations, links
