"""Replay selected, licensed PDF table results through the application extraction core.

Input manifests are private and contain result selectors, never expected scores or
verdicts. Gold annotations are scored separately by result_comparability.py.
"""

import argparse
import json
import re
from pathlib import Path

from navigator.cloud_claims import compare_cloud_claims
from navigator.cloud_workspaces import CloudCitation
from navigator.comparisons import normalize
from navigator.table_provenance import table_result_candidates


def _corpus(path):
    import pypdfium2 as pdfium
    from evaluation.pdfium_probe import native_manifest

    data = Path(path).read_bytes()
    with pdfium.PdfDocument(data) as document:
        manifest = native_manifest(pdfium, document, data, max_lines=10000)
    return [CloudCitation(id=manifest["sha256"] + f".{item['ordinal']}.{item['page']}",
                          paper_id=manifest["sha256"], page=item["page"], bbox=item["bbox"],
                          section=item["section"], kind=item["kind"], quote=item["quote"],
                          provenance="server_verified") for item in manifest["passages"]]


def _selected(spec, sources):
    page = [item for item in sources if item.page == spec["page"]]
    by_id = {item.id: item for item in page}
    anchors = [index for index, item in enumerate(sources)
               if re.search(r"testing|test set|validation set", item.quote, re.I)][:40]
    context = [sources[index] for index in sorted({position for anchor in anchors
                   for position in range(max(0, anchor - 3), anchor + 1)})][:160]
    candidates = table_result_candidates(page, context_passages=context, limit=500)
    found = []
    for candidate in candidates:
        if not candidate["table_caption"].casefold().startswith(spec["table"].casefold()):
            continue
        if normalize(candidate["row_label"]) != normalize(spec["row"]):
            continue
        if normalize(candidate["column_heading"]) != normalize(spec["column"]):
            continue
        if "dataset" in spec and normalize(candidate["context"].get("dataset", ""), "dataset") != normalize(
                spec["dataset"], "dataset"):
            continue
        if "group" in spec:
            cell = by_id[candidate["score_citation_id"]]
            caption = by_id[candidate["table_links"]["table_caption"]]
            named = [item for item in page if item.kind == "text" and item.id != cell.id
                     and caption.bbox[3] < item.bbox[1] < cell.bbox[1]
                     and item.bbox[0] > by_id[candidate["table_links"]["row_label"]].bbox[2]
                     and item.quote.strip() in spec["group_options"]]
            if not named or max(named, key=lambda item: item.bbox[1]).quote.strip() != spec["group"]:
                continue
        found.append(candidate)
    if len(found) != 1:
        return None, None, None, {"status": "missing_or_ambiguous", "candidate_count": len(found)}
    item = found[0]
    root = by_id[item["citation_id"]]
    all_by_id = {item.id: item for item in [*page, *context]}
    linked = {identity: all_by_id[identity] for identity in
              set(item["context_sources"].values()) | set(item["table_links"].values())}
    node = {"id": item["score_citation_id"], "statement": item["statement"], "reviews": [],
            "context": item["context"] | {"_provenance": {"sources": item["context_sources"],
                                                       "table": item["table_links"]}}}
    citation = {"page": item["page"], "table": spec["table"], "row": item["row_label"],
                "column": item["column_heading"],
                "score_quote": by_id[item["score_citation_id"]].quote,
                "score_citation_id": item["score_citation_id"]}
    return node, root, linked, citation


def replay(manifest):
    sources = {name: _corpus(path) for name, path in manifest["papers"].items()}
    predictions = []
    for pair in manifest["pairs"]:
        selected = [_selected(side, sources[side["paper"]]) for side in pair["results"]]
        if any(item[0] is None for item in selected):
            profiles = [{"citation_id": item[3].get("score_citation_id"),
                         "fields": {"numerical_result": "Not reported"},
                         "citation_context": item[3]} for item in selected]
            verdict = "Insufficient evidence"
        else:
            result = compare_cloud_claims((item[:3] for item in selected))["result_comparison"]
            profiles, verdict = result["profiles"], result["verdict"]
            for profile, item in zip(profiles, selected, strict=True):
                profile["citation_id"] = item[3]["score_citation_id"]
                profile["citation_context"] = item[3]
        predictions.append({"pair_id": pair["pair_id"], "profiles": profiles,
                            "verdict": verdict, "performance_winner": None})
    return predictions


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", help="Untracked selection manifest without expected results")
    parser.add_argument("predictions", help="Untracked output JSONL path")
    arguments = parser.parse_args()
    predicted = replay(json.loads(Path(arguments.manifest).read_text()))
    Path(arguments.predictions).write_text("".join(json.dumps(item) + "\n" for item in predicted))
    print(f"Replayed {len(predicted)} pairs from exact PDF passages.")
