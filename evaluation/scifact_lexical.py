"""Offline abstract retrieval on the official SciFact development split."""

import argparse
import hashlib
import json
import math
import re
import resource
import sqlite3
import statistics
import tarfile
from pathlib import Path
from time import perf_counter

ARCHIVE_SHA256 = "11c621288d41ac144d29b13b0f8503b3820b7d6e8b1f6ff24dff335c196d76be"
TOKEN = re.compile(r"[^\W_]+")


def _records(archive, member, max_bytes):
    entry = archive.getmember(member)
    if not entry.isfile() or entry.size > max_bytes:
        raise ValueError("Invalid SciFact member size or type.")
    with archive.extractfile(entry) as file:
        yield from (json.loads(line) for line in file if line.strip())


def _rank(db, claim, title_weight):
    tokens = list(dict.fromkeys(TOKEN.findall(claim.lower())))[:32]
    if not tokens:
        return []
    query = " OR ".join(f'"{token}"' for token in tokens)
    return [row[0] for row in db.execute(
        """SELECT doc_id FROM abstracts WHERE abstracts MATCH ?
           ORDER BY bm25(abstracts, 0, ?, 1), doc_id LIMIT 10""", (query, title_weight),
    )]


def _scored(rank, gold, latency):
    hits = [i for i, identity in enumerate(rank, 1) if identity in gold]
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(10, len(gold)) + 1))
    return {"recall_at_1": sum(i <= 1 for i in hits) / len(gold),
            "recall_at_5": sum(i <= 5 for i in hits) / len(gold), "recall_at_10": len(hits) / len(gold),
            "precision_at_10": len(hits) / 10, "mrr_at_10": 1 / hits[0] if hits else 0,
            "ndcg_at_10": sum(1 / math.log2(i + 1) for i in hits) / ideal, "latency_ms": latency}


def measure(path):
    if not 0 < path.stat().st_size <= 24 * 1024 * 1024 or hashlib.sha256(path.read_bytes()).hexdigest() != ARCHIVE_SHA256:
        raise ValueError("Use the verified SciFact release archive.")
    with tarfile.open(path, mode="r:gz") as archive:
        corpus = list(_records(archive, "data/corpus.jsonl", 24 * 1024 * 1024))
        claims = list(_records(archive, "data/claims_dev.jsonl", 2 * 1024 * 1024))
    identifiers = {row["doc_id"] for row in corpus}
    if len(identifiers) != len(corpus) or len({row["id"] for row in claims}) != len(claims):
        raise ValueError("The corpus and evaluation split require unique identifiers.")
    db = sqlite3.connect(":memory:")
    try:
        db.execute("CREATE VIRTUAL TABLE abstracts USING fts5(doc_id UNINDEXED,title,abstract)")
        db.executemany("INSERT INTO abstracts VALUES (?,?,?)",
                       ((row["doc_id"], row["title"], " ".join(row["abstract"])) for row in corpus))
        results = {}
        for name, weight in (("abstract_only_bm25", 0), ("title_and_abstract_bm25", 1)):
            positives, negatives, resolved, returned = [], [], 0, 0
            raw = []
            for item in claims:
                gold = {int(key) for key in item["evidence"]}
                if not gold.issubset(identifiers):
                    raise ValueError("The complete evidence corpus is required.")
                start = perf_counter()
                rank = _rank(db, item["claim"], weight)
                elapsed = (perf_counter() - start) * 1000
                if gold:
                    positives.append(_scored(rank, gold, elapsed))
                else:
                    negatives.append(not rank)
                resolved += sum(doc in identifiers for doc in rank)
                returned += len(rank)
                raw.append({"claim_id": item["id"], "gold": sorted(gold), "ranked": rank})
            results[name] = {"positive_macro": {key: round(statistics.mean(row[key] for row in positives), 5)
                                                for key in positives[0] if key != "latency_ms"},
                             "negative_no_results": sum(negatives),
                             "resolved_document_ids": resolved, "returned_document_ids": returned,
                             "positive_median_ms": round(statistics.median(row["latency_ms"] for row in positives), 4),
                             "rankings": raw}
    finally:
        db.close()
    return {"dataset": "SciFact", "split": "development", "archive_sha256": ARCHIVE_SHA256,
            "documents": len(corpus), "queries": len(claims), "labeled_evidence": len(positives),
            "unlabeled_rationale_with_cited_documents": sum(
                not item["evidence"] and bool(item["cited_doc_ids"]) for item in claims
            ),
            "no_labeled_evidence": len(negatives), "sqlite": sqlite3.sqlite_version,
            "peak_rss_kib": resource.getrusage(resource.RUSAGE_SELF).ru_maxrss, "configurations": results}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path)
    args = parser.parse_args()
    print(json.dumps(measure(args.archive), indent=2))


if __name__ == "__main__":
    main()
