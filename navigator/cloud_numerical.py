"""Authenticated point-value verification using the original numerical engine."""

from decimal import Decimal, localcontext
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from navigator.numerical import (
    LIMITATIONS, VERSION, Operand, UNITS, Unit, compare_reported_points, source_operand,
)


class CloudCalculation(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operands: list[Operand] = Field(min_length=1, max_length=2)
    operation: Literal["absolute_difference", "relative_change", "percentage_points", "ratio",
                       "signed_difference", "sample_size_difference", "convert"]
    target_unit: Unit | None = None
    direction: Literal["unknown", "higher", "lower"] = "unknown"
    context_note: str = Field(default="", max_length=400)


def verify_calculation(request, evidence):
    """Resolve each value from trusted PDF text before reporting arithmetic."""
    expected = 1 if request.operation == "convert" else 2
    if len(request.operands) != expected or len(evidence) != expected:
        raise ValueError(f"This operation requires {expected} exact source values.")
    if any(row.provenance != "server_verified" for row in evidence):
        raise ValueError("Select values from a server-verified PDF.")
    with localcontext() as precision:
        precision.prec = 100
        operands = [source_operand(row.model_dump(mode="json") | {"extraction": "native"}, operand)
                    for row, operand in zip(evidence, request.operands, strict=True)]
        first = operands[0]
        if request.operation == "convert":
            if request.target_unit is None or UNITS[request.target_unit][0] != first["family"]:
                raise ValueError("Choose a conversion target in the same unit family.")
            value = Decimal(first["normalized"]) / Decimal(UNITS[request.target_unit][1])
            result = {"operands": operands, "formula": "value × source scale / target scale",
                      "result": {"value": format(value, "f"), "unit": request.target_unit}}
        else:
            if request.target_unit is not None:
                raise ValueError("Target units apply only to conversions.")
            if first["family"] != operands[1]["family"]:
                raise ValueError("The selected values use incompatible units.")
            if (evidence[0].id, first["original"]) == (evidence[1].id, operands[1]["original"]):
                raise ValueError("Select distinct reported values.")
            if evidence[0].paper_id != evidence[1].paper_id:
                raise ValueError("Cross-paper arithmetic requires reviewed matching claim contexts.")
            if not request.context_note.strip():
                raise ValueError("Record why the data, metric and evaluation settings are comparable.")
            result = compare_reported_points(request, operands, {
                "status": "researcher_attested_single_paper", "note": request.context_note.strip(),
            })
    for operand in operands:
        # The original PDF and passage remain the authoritative source text.
        operand["source"].pop("quote")
    return result | {"version": VERSION, "operation": request.operation, "limitations": LIMITATIONS}
