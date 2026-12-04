"""Bounded academic discovery workflows, cache, history and authorized import."""

import json
import re
from time import time

from navigator.discovery import ARXIV_ID, Arxiv, Crossref, PaperRecord, SearchFilters, merge, normalize_doi
from navigator.discovery_http import DiscoveryError, DiscoveryHTTP
from navigator.pdf import MAX_PDF_BYTES, has_pdf_header
from navigator.store import fingerprint

CACHE_TTL = 60 * 60
MAX_CACHE = 120
MAX_HISTORY = 200
MAX_STRATEGIES = 40
IMPORT_TTL = 24 * 60 * 60


class DiscoveryService:
    def __init__(self, corpus, queue, *, contact="", fetch=None, authorize=None):
        if contact and not re.fullmatch(r"[a-zA-Z0-9._+%-]{1,80}@[a-zA-Z0-9.-]{1,100}\.[a-zA-Z]{2,16}", contact):
            raise ValueError("Use a valid, optional discovery contact address.")
        self.corpus = corpus
        self.queue = queue
        self.authorize = authorize
        self.fetch = fetch or DiscoveryHTTP(contact)
        self.providers = {"crossref": Crossref(self.fetch, contact), "arxiv": Arxiv(self.fetch)}

    def _request(self, provider, operation, spec, load):
        if self.authorize:
            self.authorize()
        key = fingerprint(json.dumps([provider, operation, spec], sort_keys=True).encode())
        now = int(time())
        with self.corpus.connect() as db:
            entry = db.execute("SELECT response, fetched_at FROM discovery_cache WHERE cache_key = ? AND fetched_at >= ?",
                               (key, now - CACHE_TTL)).fetchone()
        if entry:
            return json.loads(entry["response"]), entry["fetched_at"], True
        response = load()
        with self.corpus.connect() as db:
            db.execute("INSERT OR REPLACE INTO discovery_cache VALUES (?,?,?)", (key, json.dumps(response), now))
            db.execute("""DELETE FROM discovery_cache WHERE cache_key IN (
                            SELECT cache_key FROM discovery_cache ORDER BY fetched_at DESC, cache_key LIMIT -1 OFFSET ?
                          )""", (MAX_CACHE,))
        return response, now, False

    def _record(self, operation, filters, results):
        with self.corpus.connect() as db:
            identity = db.execute("INSERT INTO discovery_history(operation, filters, results) VALUES (?,?,?)",
                                  (operation, json.dumps(filters), json.dumps(results))).lastrowid
            db.execute("""DELETE FROM discovery_history WHERE id IN (
                            SELECT id FROM discovery_history WHERE strategy IS NULL ORDER BY id DESC LIMIT -1 OFFSET ?
                          )""", (MAX_HISTORY,))
            groups = results.get("records", [])
            for group in groups:
                for item in group["sources"]:
                    identity_pdf = item.get("pdf_id")
                    if (item["provider"] == "arxiv" and identity_pdf and ARXIV_ID.fullmatch(identity_pdf)):
                        db.execute(
                            """INSERT INTO discovery_preprints VALUES (?,?)
                               ON CONFLICT(arxiv_id) DO UPDATE SET observed_at=max(discovery_preprints.observed_at, excluded.observed_at)""",
                            (identity_pdf, results.get("preprint_observed_at", 0)),
                        )
                    elif item["provider"] == "arxiv" and item["editorial_status"] == "withdrawal_notice":
                        db.execute("DELETE FROM discovery_preprints WHERE arxiv_id = ?", (item["identifier"],))
            db.execute("DELETE FROM discovery_preprints WHERE observed_at < ?", (int(time()) - IMPORT_TTL,))
        return results | {"history_id": identity}

    def search(self, filters: SearchFilters):
        records = []
        statuses = []
        observed = 0
        for name in dict.fromkeys(filters.providers):
            if name == "crossref" and filters.open_only:
                statuses.append({"provider": name, "status": "open_access_filter_unavailable"})
                continue
            provider = self.providers[name]

            def load():
                papers, has_more, dropped = provider.search(filters)
                return {"papers": [paper.model_dump() for paper in papers], "has_more": has_more, "invalid": dropped}
            try:
                page, stamp, cached = self._request(name, "search", filters.model_dump(), load)
                records.extend(PaperRecord.model_validate(record) for record in page["papers"])
                statuses.append({"provider": name, "status": "partial" if page["invalid"] else "ok",
                                 "invalid_records": page["invalid"], "has_more": page["has_more"],
                                 "retrieved_at": stamp, "cached": cached})
                if name == "arxiv":
                    observed = stamp
            except DiscoveryError as exc:
                statuses.append({"provider": name, "status": exc.code})
        return self._record("search", filters.model_dump(), {
            "schema_version": 1, "records": merge(records), "providers": statuses, "page": filters.page,
            "has_more": filters.page < 5 and any(status.get("has_more") for status in statuses),
            "preprint_observed_at": observed,
        })

    def resolve(self, value):
        doi = normalize_doi(value)
        if doi is None:
            raise ValueError("Provide a supported DOI.")
        name = "arxiv" if doi.startswith("10.48550/arxiv.") else "crossref"
        provider = self.providers[name]

        def load():
            record = provider.resolve(doi)
            return record.model_dump() if record else None
        raw, stamp, cached = self._request(name, "doi", doi, load)
        return self._record("doi", {"doi": doi}, {
            "schema_version": 1, "records": merge([PaperRecord.model_validate(raw)]) if raw else [],
            "providers": [{"provider": name, "status": "ok" if raw else "record_not_found",
                           "retrieved_at": stamp, "cached": cached}],
            "preprint_observed_at": stamp if name == "arxiv" and raw else 0,
        })

    def queue_preprint(self, identity):
        if self.authorize:
            self.authorize()
        if not ARXIV_ID.fullmatch(identity):
            raise DiscoveryError("invalid_arxiv_identifier")
        with self.corpus.connect() as db:
            observed = db.execute("SELECT observed_at FROM discovery_preprints WHERE arxiv_id = ?", (identity,)).fetchone()
        if not observed or observed[0] < int(time()) - IMPORT_TTL:
            raise DiscoveryError("preprint_not_recently_discovered")
        # Neither the user nor the metadata response chooses the download host or path format.
        payload = self.fetch("arxiv_pdf", f"/pdf/{identity}")
        if len(payload) > MAX_PDF_BYTES or not has_pdf_header(payload):
            raise DiscoveryError("invalid_pdf_response")
        result = self.queue.submit(f"arxiv-{identity}.pdf", payload)
        with self.corpus.connect() as db:
            db.execute("INSERT OR IGNORE INTO discovery_imports(job_id,arxiv_id) VALUES(?,?)", (result["id"], identity))
        return result

    def related(self, doi):
        source = self.resolve(doi)
        if not source["records"]:
            return source
        paper = source["records"][0]["primary"]
        topic = " ".join(re.findall(r"[^\W_]+", paper["title"])[:7])
        if not topic:
            return source
        result = self.search(SearchFilters(query=topic))
        result["records"] = [group for group in result["records"]
                             if not any(record["doi"] == paper["doi"] for record in group["sources"])]
        return result | {"related_basis": "title_keywords", "source_doi": paper["doi"]}

    def history(self, limit, saved=False, history_id=None):
        terms = ["strategy IS NOT NULL"] if saved else []
        parameters = []
        if history_id is not None:
            terms.append("id = ?")
            parameters.append(history_id)
        where = " WHERE " + " AND ".join(terms) if terms else ""
        with self.corpus.connect() as db:
            return [dict(item) | {"filters": json.loads(item["filters"]), "results": json.loads(item["results"])}
                    for item in db.execute(
                        f"SELECT * FROM discovery_history{where} ORDER BY id DESC LIMIT ?", [*parameters, limit],
                    )]

    def save_strategy(self, history_id, name):
        with self.corpus.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            current = db.execute("SELECT operation,strategy FROM discovery_history WHERE id = ?", (history_id,)).fetchone()
            if not current or current["operation"] != "search":
                return False
            count = db.execute("SELECT count(*) FROM discovery_history WHERE strategy IS NOT NULL").fetchone()[0]
            if current["strategy"] is None and count >= MAX_STRATEGIES:
                raise DiscoveryError("saved_strategy_limit")
            db.execute("UPDATE discovery_history SET strategy = ? WHERE id = ?", (name, history_id))
            return True
