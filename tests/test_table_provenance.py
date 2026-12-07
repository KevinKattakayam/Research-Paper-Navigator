"""Synthetic layouts exercise citation associations without licensed PDFs."""

from navigator.cloud_claims import compare_cloud_claims
from navigator.cloud_workspaces import CloudCitation
from navigator.table_provenance import find_table_association, table_association, table_result_candidates


def citation(number, quote, box, *, paper="a", kind="text", page=1):
    return CloudCitation(id=paper * 64 + f".1.{number}", paper_id=paper * 64, page=page,
                         bbox=box, section="Results", kind=kind, quote=quote,
                         provenance="server_verified")


def table(paper="a", score="91.19 ± 0.18"):
    caption = citation(1, "Table 3. CIFAR-10 test results", (10, 10, 300, 22), paper=paper,
                       kind="table_caption")
    heading = citation(2, "Top-1 accuracy", (184, 35, 240, 46), paper=paper)
    other_heading = citation(3, "Top-5 accuracy", (270, 35, 330, 46), paper=paper)
    row = citation(4, "ResNet-20 baseline", (20, 70, 145, 82), paper=paper)
    cell = citation(5, score, (192, 70, 232, 82), paper=paper)
    other = citation(6, "99.2", (280, 70, 315, 82), paper=paper)
    return caption, heading, other_heading, row, cell, other


def test_multicolumn_cell_and_repeated_headings_are_geometry_scoped():
    caption, heading, other_heading, row, cell, other = table()
    assert table_association(cell, row, heading, caption)
    assert not table_association(cell, row, other_heading, caption)
    assert table_association(other, row, other_heading, caption)
    repeated = citation(7, heading.quote, (270, 35, 330, 46))
    assert not table_association(cell, row, repeated, caption)
    assert find_table_association(cell, (caption, heading, other_heading, row, cell, other)) == {
        "row_label": row.id, "column_heading": heading.id, "table_caption": caption.id}


def test_same_number_in_second_table_does_not_resolve_to_first_table():
    caption, heading, _, row, cell, _ = table(score="94.68")
    second = citation(8, "94.68", (192, 270, 232, 282))
    assert table_association(cell, row, heading, caption)
    assert not table_association(second, row, heading, caption)
    assert find_table_association(second, (caption, heading, row, cell, second)) is None


def test_missing_or_ambiguous_associations_abstain():
    caption, heading, _, row, cell, _ = table()
    assert not table_association(cell, row, heading, citation(9, "Table 4", (10, 300, 300, 315), kind="table_caption"))
    assert not table_association(cell, row, heading, citation(9, caption.quote, caption.bbox, page=2,
                                                              kind="table_caption"))
    ambiguous_cell = citation(10, "91.19 92.01", cell.bbox)
    assert not table_association(ambiguous_cell, row, heading, caption)
    competing = citation(11, "Top-1 Accuracy", heading.bbox)
    assert find_table_association(cell, (caption, heading, competing, row, cell)) is None


def test_table_candidates_keep_original_line_and_exact_cell_citation():
    caption, heading, _, row, cell, _ = table()
    full_row = citation(16, "ResNet-20 baseline 91.19 ± 0.18 for the reported experiment.",
                        (20, 70, 240, 82))
    found = table_result_candidates((caption, heading, row, cell, full_row))
    assert len(found) == 1
    assert found[0]["citation_id"] == full_row.id
    assert found[0]["score_citation_id"] == cell.id
    assert found[0]["context"]["numerical_result"] == "91.19"
    assert found[0]["context"]["variability"] == "± 0.18"
    assert found[0]["table_links"]["row_label"] == row.id


def test_detached_cell_requires_linked_evidence_and_preserves_field_citations():
    def result(paper):
        caption, heading, _, row, cell, _ = table(paper)
        root = citation(11, "We report comparison results in Table 3 for CIFAR-10 test accuracy.",
                        (10, 3, 300, 8), paper=paper)
        context = {"dataset": "CIFAR-10", "metric": "accuracy", "evaluation_split": "test",
                   "numerical_result": "91.19", "_provenance": {
                       "sources": {"dataset": caption.id, "metric": heading.id,
                                   "evaluation_split": caption.id, "numerical_result": cell.id},
                       "table": {"row_label": row.id, "column_heading": heading.id,
                                 "table_caption": caption.id}}}
        node = {"id": paper, "statement": root.quote, "context": context, "reviews": []}
        return node, root, {item.id: item for item in (caption, heading, row, cell)}
    left, right = result("a"), result("b")
    compared = compare_cloud_claims((left, right))["result_comparison"]
    assert compared["profiles"][0]["fields"]["numerical_result"] == "91.19"
    assert compared["profiles"][0]["field_citations"]["numerical_result"] == left[2][next(
        identity for identity, item in left[2].items() if "91.19" in item.quote)].id
    broken = result("b")
    broken[0]["context"]["_provenance"]["table"].pop("column_heading")
    assert compare_cloud_claims((left, broken))["result_comparison"]["verdict"] == "Insufficient evidence"


def test_shared_table_is_descriptively_comparable_but_referenced_baseline_abstains():
    caption, heading, _, row, cell, _ = table()
    other_row = citation(12, "Proposed architecture", (20, 90, 145, 102))
    other_cell = citation(13, "92.01 ± 0.20", (192, 90, 232, 102))
    def record(identity, label, value):
        root = citation(14 + identity, "We report the evaluated results in Table 3 for CIFAR-10.",
                        (10, 2, 300, 9))
        node = {"id": str(identity), "statement": root.quote, "reviews": [], "context": {
            "dataset": "CIFAR-10", "metric": "Top-1 accuracy", "numerical_result": value,
            "_provenance": {"sources": {"dataset": caption.id, "metric": heading.id,
                                        "numerical_result": (cell if identity == 0 else other_cell).id},
                            "table": {"row_label": label.id, "column_heading": heading.id,
                                      "table_caption": caption.id}}}}
        return node, root, {item.id: item for item in (caption, heading, label,
                                                       cell if identity == 0 else other_cell)}
    left, right = record(0, row, "91.19"), record(1, other_row, "92.01")
    # Literal metric wording must be in its own cited heading.
    heading.quote = "Top-1 accuracy"
    assert compare_cloud_claims((left, right))["result_comparison"]["verdict"] == "Comparable"
    referenced_row = citation(15, "Baseline [44]", row.bbox)
    referenced = record(0, referenced_row, "91.19")
    assert compare_cloud_claims((referenced, right))["result_comparison"]["verdict"] == "Insufficient evidence"
