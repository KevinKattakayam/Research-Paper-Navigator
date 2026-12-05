"""Deterministic arithmetic over selected PDF values and cited study context."""

import json
import re
from decimal import Decimal, localcontext
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints

from navigator.answers import DIRECTIVE, reported_numbers
from navigator.claims import get_graph
from navigator.comparisons import compatibility
from navigator.impact import current_status
from navigator.store import fingerprint

IDENTITY = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]
REFERENCE = re.compile(r"([a-f0-9]{64})\.(?:\d{1,6}\.[1-9]\d{0,5}|layout1\.grid\.([1-9]\d{0,3})\.([1-9]\d{0,3})\.([1-9]\d{0,3}))")
Unit = Literal["number", "count", "%", "fraction", "s", "ms", "min", "g", "mg", "kg", "m", "cm", "mm"]
UNITS = {
    "number": ("number", "1"), "count": ("count", "1"), "%": ("proportion", ".01"), "fraction": ("proportion", "1"),
    "s": ("time", "1"), "ms": ("time", ".001"), "min": ("time", "60"),
    "g": ("mass", "1"), "mg": ("mass", ".001"), "kg": ("mass", "1000"),
    "m": ("length", "1"), "cm": ("length", ".01"), "mm": ("length", ".001"),
}
OPERATIONS = {
    "absolute_difference": "abs(candidate - baseline)", "relative_change": "(candidate - baseline) / baseline × 100",
    "percentage_points": "(candidate proportion - baseline proportion) × 100", "ratio": "candidate / baseline",
    "signed_difference": "candidate - baseline", "sample_size_difference": "candidate count - baseline count",
}
VERSION = "pdf-arithmetic-v1"
LIMITATIONS = ["Arithmetic uses the reported point values. Source rounding and uncertainty can affect the result.",
               "Statistical significance and causal effects were not assessed."]


class MissingNumberSource(LookupError):
    pass


class Operand(BaseModel):
    model_config = ConfigDict(extra="forbid")
    source_id: Annotated[str, StringConstraints(max_length=96)]
    original: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=48)]
    unit: Unit


class Calculation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    paper_ids: list[IDENTITY] = Field(min_length=1, max_length=5)
    operands: list[Operand] = Field(min_length=1, max_length=2)
    operation: Literal["absolute_difference", "relative_change", "percentage_points", "ratio", "signed_difference",
                       "sample_size_difference", "convert", "reported_interval"]
    target_unit: Unit | None = None
    direction: Literal["unknown", "higher", "lower"] = "unknown"
    reported_change: Operand | None = None
    context_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=400)] = ""
    claim_ids: tuple[IDENTITY, IDENTITY] | None = None


def _source(db, identity, scope):
    match = REFERENCE.fullmatch(identity)
    if not match or match[1] not in scope:
        raise MissingNumberSource("The source is unavailable in the selected papers.")
    paper = match[1]
    if match[2]:
        grid, row, column = map(int, match.groups()[1:])
        stored = db.execute(
            """SELECT p.filename,json_extract(l.layout,?) AS grid FROM paper_layouts l
               JOIN papers p ON p.id=l.paper_id WHERE l.paper_id=?""", (f"$.grids[{grid - 1}]", paper),
        ).fetchone()
        if stored and stored["grid"]:
            table = json.loads(stored["grid"])
            cell = next((cell for cell in table["cells"] if (cell["row"], cell["column"]) == (row, column)), None)
            if cell and cell["bbox"] and cell["text"]:
                return {"id": identity, "paper_id": paper, "filename": stored["filename"], "page": table["page"],
                        "bbox": cell["bbox"], "quote": cell["text"], "extraction": "native", "kind": "table_cell",
                        "preview": f"/api/research/numerical/cell/{identity}/page.png"}
    else:
        row = db.execute(
            """SELECT s.*,p.filename FROM passages s JOIN papers p ON p.id=s.paper_id WHERE s.id=? AND s.paper_id=?""",
            (identity, paper),
        ).fetchone()
        if row:
            return {key: row[key] for key in ("id", "paper_id", "filename", "page", "quote", "extraction")} | {
                "bbox": json.loads(row["bbox"]), "kind": "passage", "preview": f"/api/evidence/{identity}/page.png",
            }
    raise MissingNumberSource("The source passage or readable table cell was not found.")


def cell_preview(corpus, identity):
    with corpus.connect() as db:
        db.execute("BEGIN")
        source = _source(db, identity, [identity.partition(".")[0]])
        if source["kind"] != "table_cell":
            return None
        pdf = db.execute("SELECT pdf FROM papers WHERE id=?", (source["paper_id"],)).fetchone()[0]
        return pdf, source["page"], tuple(source["bbox"])


def _number(source, original, unit, *, interval=False):
    if source["extraction"] != "native" or DIRECTIVE.search(source["quote"]):
        raise ValueError("Use a verified native value. OCR or directive-containing text cannot be calculated automatically.")
    tokens = reported_numbers(source["quote"])
    if source["kind"] == "table_cell" and len(tokens) != 1 and not interval:
        raise ValueError("The table cell contains multiple numbers or an ambiguous value.")
    matches = [(value, percent) for token, value, percent in tokens if token == original]
    if not matches:
        raise ValueError("The exact numerical token was not found in the source.")
    raw, percent = matches[0]
    if percent and unit != "%":
        raise ValueError("The source token has percentage notation. Select percent units.")
    if abs(raw.adjusted()) > 30 or len(raw.as_tuple().digits) > 32:
        raise ValueError("The value exceeds calculation bounds.")
    if unit == "count" and (raw < 0 or raw != raw.to_integral_value()):
        raise ValueError("A count must be a non-negative integer.")
    return raw


def _operand(db, operand, scope):
    return source_operand(_source(db, operand.source_id, scope), operand)


def source_operand(source, operand):
    value = _number(source, operand.original, operand.unit)
    family, scale = UNITS[operand.unit]
    return {"source": source, "original": operand.original, "value": str(value), "unit": operand.unit,
            "unit_basis": "explicit_percent_marker" if operand.original.endswith("%") else "researcher_selected",
            "reported_decimal_places": max(0, -value.as_tuple().exponent),
            "precision_quantum": str(Decimal(1).scaleb(value.as_tuple().exponent)),
            "family": family, "normalized": str(value * Decimal(scale))}


def _claimed_context(db, operands, claims):
    finding = compatibility(*claims)
    if finding["compatibility_state"] != "required_disclosures_match":
        raise ValueError("The selected claims have incompatible or incomplete disclosed context.")
    facets = {item["facet"]: item for item in finding["findings"]}
    for index, key in enumerate(("left", "right")):
        raw = facets["numerical_result"][key]
        units = facets["unit"][f"normalized_{key}"]
        operand = operands[index]
        if (len(raw) != 1 or raw[0]["passage_id"] != operand["source"]["id"]
                or [item[0] for item in reported_numbers(raw[0]["exact_value"])] != [operand["original"]]
                or units != [operand["unit"]]):
            raise ValueError("The selected operand is not the exact cited result and unit of its claim.")
    revisions = {}
    context_sources = {}
    for claim in claims:
        revision = db.execute("SELECT max(id) FROM claim_reviews WHERE claim_id=?", (claim["id"],)).fetchone()[0]
        captured = claim["review_history"][0]["id"] if claim["review_history"] else None
        if revision != captured or not db.execute("SELECT 1 FROM scientific_claims WHERE id=?", (claim["id"],)).fetchone():
            raise ValueError("A source claim changed. Reload the comparison.")
        revisions[claim["id"]] = revision
    for index, key in enumerate(("left", "right")):
        for facet in finding["findings"]:
            for entry in facet[key]:
                identity = entry["passage_id"]
                if identity not in context_sources:
                    context_sources[identity] = _source(db, identity, [claims[index]["paper_id"]])
                if entry["exact_value"] not in context_sources[identity]["quote"]:
                    raise ValueError("Cited experimental context changed. Reload the claims.")
    return {"status": "matching_claim_context", "findings": finding["findings"], "claim_revisions": revisions,
            "sources": [{key: value for key, value in source.items() if key != "quote"}
                        for source in context_sources.values()]}


INTERVAL = re.compile(r"(?P<level>\d{1,3}(?:\.\d+)?)\s*%\s*(?:CI|confidence interval)\s*[:=]?\s*"
                      r"\[\s*(?P<lower>[+−-]?\d+(?:\.\d+)?\s*%?)\s*,\s*"
                      r"(?P<upper>[+−-]?\d+(?:\.\d+)?\s*%?)\s*\]", re.I)


def _interval(db, operand, paper_ids):
    source = _source(db, operand.source_id, paper_ids)
    match = INTERVAL.fullmatch(operand.original)
    if not match or operand.original not in source["quote"]:
        raise ValueError("Select one exact explicitly labeled interval, for example 95% CI [0.82, 0.94].")
    lower, upper = (match[name].strip() for name in ("lower", "upper"))
    # Parse the bounded exact interval groups so a separator comma cannot become digit grouping.
    values = [_number(source | {"quote": token}, token, operand.unit, interval=True) for token in (lower, upper)]
    if source["extraction"] != "native" or DIRECTIVE.search(source["quote"]):
        raise ValueError("A confidence interval requires verified native evidence.")
    level = Decimal(match["level"])
    if not 0 < level < 100 or values[0] > values[1] or lower.endswith("%") != upper.endswith("%"):
        raise ValueError("The reported interval level, bounds or units are inconsistent.")
    return {"result": {"confidence_level_percent": str(level), "lower": str(values[0]), "upper": str(values[1]),
                       "unit": operand.unit}, "formula": "Verbatim interval extraction",
            "operands": [{"source": source, "original": operand.original, "unit": operand.unit}]}


def _calculate(db, request, claims):
    operation = request.operation
    expected = 1 if operation in {"convert", "reported_interval"} else 2
    if len(request.operands) != expected:
        raise ValueError(f"This operation requires {expected} source operands.")
    if request.reported_change and operation != "relative_change":
        raise ValueError("Reported change verification requires relative change.")
    if request.target_unit and operation != "convert":
        raise ValueError("Select a target unit only for conversion.")
    if claims and expected != 2:
        raise ValueError("A claim compatibility check requires two source operands.")
    if operation == "reported_interval":
        return _interval(db, request.operands[0], request.paper_ids)
    operands = [_operand(db, operand, request.paper_ids) for operand in request.operands]
    a = operands[0]
    if operation == "convert":
        if request.target_unit is None or UNITS[request.target_unit][0] != a["family"]:
            raise ValueError("Choose a conversion target in the same unit family.")
        converted = Decimal(a["normalized"]) / Decimal(UNITS[request.target_unit][1])
        return {"operands": operands, "result": {"value": format(converted, "f"), "unit": request.target_unit},
                "formula": "value × source scale / target scale"}
    b = operands[1]
    if (a["source"]["id"], a["original"]) == (b["source"]["id"], b["original"]):
        raise ValueError("Select distinct reported operands.")
    if a["family"] != b["family"]:
        raise ValueError("The operands use incompatible units.")
    if claims:
        context = _claimed_context(db, operands, claims)
    elif a["source"]["paper_id"] != b["source"]["paper_id"]:
        raise ValueError("Cross-paper arithmetic requires two matching, evidence-linked scientific claims.")
    elif not request.context_note:
        raise ValueError("Record why these two values have comparable dataset, metric, method and evaluation settings.")
    else:
        context = {"status": "researcher_attested_single_paper", "note": request.context_note}
    result = compare_reported_points(request, operands, context)
    value = Decimal(result["result"]["value"])
    if request.reported_change:
        source = _operand(db, request.reported_change, request.paper_ids)
        if source["unit"] != "%" or source["source"]["paper_id"] != b["source"]["paper_id"]:
            raise ValueError("The reported change must be a percentage from the candidate paper.")
        reported = Decimal(source["value"])
        precision = reported.as_tuple().exponent
        result["reported_change"] = source | {"matches_at_reported_precision": value.quantize(Decimal(1).scaleb(precision)) == reported}
    return result



def compare_reported_points(request, operands, context):
    """Apply the same point-value arithmetic to prevalidated scoped operands."""
    a, b = operands
    operation = request.operation
    first, second = Decimal(a["normalized"]), Decimal(b["normalized"])
    delta = second - first
    unit = a["unit"]
    scale = Decimal(UNITS[unit][1])
    value = delta / scale
    formula = OPERATIONS[operation]
    if operation == "absolute_difference":
        value = abs(value)
        if a["family"] == "proportion":
            unit, value = "percentage points", abs(delta) * 100
            formula = "abs(candidate proportion - baseline proportion) × 100"
    if operation == "sample_size_difference" and a["family"] != "count":
        raise ValueError("Sample-size differences require non-negative integer counts.")
    if operation == "percentage_points":
        if a["family"] != "proportion":
            raise ValueError("Percentage-point differences require proportions.")
        unit, value = "percentage points", delta * 100
    if operation == "signed_difference" and a["family"] == "proportion":
        unit, value = "percentage points", delta * 100
        formula = OPERATIONS["percentage_points"]
    if operation in {"relative_change", "ratio"}:
        if not first or (operation == "relative_change" and first < 0):
            raise ValueError("Relative change requires a positive baseline. A ratio requires a nonzero baseline.")
        unit, value = ("%", delta / first * 100) if operation == "relative_change" else ("ratio", second / first)
    direction = None
    if request.direction != "unknown":
        direction = "unchanged" if not delta else ("improved" if (delta > 0) == (request.direction == "higher") else "worsened")
    result = {"operands": operands, "compatibility": context, "formula": formula,
              "result": {"value": str(value), "unit": unit, "metric_direction": request.direction, "direction_outcome": direction},
              "intermediate": {"normalized_difference": str(delta)}}
    return result


def run(corpus, request):
    claims = []
    if request.claim_ids:
        indexed = {claim["id"]: claim for claim in get_graph(corpus, request.paper_ids, None, 2, 0,
                                                            claim_ids=request.claim_ids)["claims"]}
        if len(indexed) != 2:
            raise MissingNumberSource("Both claims must be distinct and belong to the selected corpus.")
        claims = [indexed[identity] for identity in request.claim_ids]
    with corpus.connect() as db, localcontext() as precision:
        db.execute("BEGIN IMMEDIATE")
        precision.prec = 100
        result = _calculate(db, request, claims)
        sources = [item["source"] for item in result["operands"]]
        sources.extend(result.get("compatibility", {}).get("sources", []))
        if "reported_change" in result:
            sources.append(result["reported_change"]["source"])
        result.update(version=VERSION, operation=request.operation, limitations=LIMITATIONS,
                      paper_ids=sorted({source["paper_id"] for source in sources}))
        snapshot = json.dumps(result, sort_keys=True, ensure_ascii=False)
        identity = fingerprint(snapshot.encode())
        saved = db.execute("INSERT OR IGNORE INTO numerical_runs(id,snapshot) VALUES(?,?)", (identity, snapshot)).rowcount
        if saved:
            db.executemany("INSERT INTO numerical_dependencies VALUES(?,?,?)", [
                (identity, source["paper_id"], source["id"]) for source in {item["id"]: item for item in sources}.values()
            ])
        return result | {"id": identity}


def inspect(corpus, identity, paper_ids):
    with corpus.connect() as db:
        db.execute("BEGIN")
        row = db.execute("SELECT * FROM numerical_runs WHERE id=?", (identity,)).fetchone()
        if not row:
            raise MissingNumberSource("Calculation is unavailable in the selected papers.")
        result = json.loads(row["snapshot"])
        if not set(result["paper_ids"]).issubset(paper_ids):
            raise MissingNumberSource("Calculation is unavailable in the selected papers.")
        stale = []
        for claim_id, revision in result.get("compatibility", {}).get("claim_revisions", {}).items():
            claim = db.execute("""SELECT (SELECT max(id) FROM claim_reviews WHERE claim_id=c.id)
                                  FROM scientific_claims c WHERE c.id=?""", (claim_id,)).fetchone()
            if claim is None or claim[0] != revision:
                stale.append(claim_id)
        return result | {"id": identity, "created_at": row["created_at"], "stale_claim_ids": stale,
                         "dependency_status": current_status(db, paper_ids, "calculation", identity)}
