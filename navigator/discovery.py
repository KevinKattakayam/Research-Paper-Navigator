"""Academic provider adapters and conservative identity matching."""

import json
import re
import unicodedata
from datetime import date
from html.parser import HTMLParser
from typing import Literal, Protocol
from urllib.parse import quote, unquote, urlencode, urlsplit
from xml.etree import ElementTree as ET

from pydantic import BaseModel, Field, model_validator

from navigator.discovery_http import DiscoveryError

ProviderName = Literal["crossref", "arxiv"]
DOI = re.compile(r"10\.\d{4,9}/[-._;()/:a-z0-9]+", re.I | re.ASCII)
ARXIV_ID = re.compile(r"\d{2}(?:0[1-9]|1[0-2])\.\d{4,5}(?:v[1-9]\d{0,2})?", re.ASCII)
ARXIV_CAT = re.compile(r"[a-z][a-z-]*(?:\.[a-zA-Z-]+)?", re.ASCII)
ATOM = "{http://www.w3.org/2005/Atom}"
ARXIV = "{http://arxiv.org/schemas/atom}"
OPENSEARCH = "{http://a9.com/-/spec/opensearch/1.1/}"


class SearchFilters(BaseModel):
    query: str = Field(default="", max_length=300)
    title: str = Field(default="", max_length=160)
    author: str = Field(default="", max_length=120)
    venue: str = Field(default="", max_length=120)
    topic: str = Field(default="", max_length=120)
    from_year: int | None = Field(default=None, ge=1600, le=2100)
    to_year: int | None = Field(default=None, ge=1600, le=2100)
    open_only: bool = False
    providers: list[ProviderName] = Field(default_factory=lambda: ["crossref", "arxiv"], min_length=1, max_length=2)
    page: int = Field(default=1, ge=1, le=5)
    limit: int = Field(default=8, ge=1, le=12)

    @model_validator(mode="after")
    def has_terms(self):
        if not any(value.strip() for value in (self.query, self.title, self.author, self.venue, self.topic)):
            raise ValueError("Provide a keyword, title, author, venue, or topic.")
        if self.from_year and self.to_year and self.from_year > self.to_year:
            raise ValueError("The publication year range is reversed.")
        return self


class PaperRecord(BaseModel):
    schema_version: Literal[1] = 1
    provider: ProviderName
    identifier: str
    doi: str | None = None
    title: str
    authors: list[str]
    publication_date: str | None = None
    publication_year: int | None = None
    venue: str | None = None
    abstract: str | None = None
    topic_labels: list[str] = Field(default_factory=list)
    access: Literal["metadata_only", "abstract_available", "public_preprint_pdf"]
    open_access: Literal["public_preprint", "unknown"]
    landing_url: str
    pdf_id: str | None = None
    editorial_status: Literal["unknown", "retraction_notice", "correction_notice", "withdrawal_notice"] = "unknown"
    reference_dois: list[str] = Field(default_factory=list)
    citation_count: int | None = None


class MetadataProvider(Protocol):
    name: ProviderName

    def search(self, filters: SearchFilters) -> tuple[list[PaperRecord], bool, int]: ...

    def resolve(self, doi: str) -> PaperRecord | None: ...


def normalize_doi(value):
    if not isinstance(value, str) or len(value) > 500:
        return None
    text = unquote(value.strip())
    text = re.sub(r"^(?:doi:\s*|https?://(?:dx\.)?doi\.org/)", "", text, flags=re.I)
    if not DOI.fullmatch(text) or any(part in {".", ".."} for part in text.split("/")):
        return None
    return text.lower()


def _strings(value, limit=30):
    return value[:limit] if isinstance(value, list) else []


def _clean(value, limit):
    return " ".join(value.split())[:limit] if isinstance(value, str) else ""


class PlainMarkup(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)


def _abstract(value):
    if not isinstance(value, str):
        return None
    parser = PlainMarkup()
    parser.feed(value[:24000])
    return _clean(" ".join(parser.parts), 6000) or None


def _dates(raw):
    for key in ("published", "published-print", "published-online", "issued"):
        group = raw.get(key)
        if not isinstance(group, dict):
            continue
        entries = group.get("date-parts")
        if not isinstance(entries, list) or not entries or not isinstance(entries[0], list):
            continue
        parts = entries[0]
        if not parts or len(parts) > 3 or any(type(n) is not int for n in parts) or not 1 <= parts[0] <= 9999:
            continue
        try:
            date(*parts, *([1] * (3 - len(parts))))
        except ValueError:
            continue
        return "-".join(f"{n:04d}" if i == 0 else f"{n:02d}" for i, n in enumerate(parts)), parts[0]
    return None, None


def _crossref(raw):
    doi = normalize_doi(raw.get("DOI"))
    titles = _strings(raw.get("title"), 1)
    title = _clean(titles[0], 400) if titles else ""
    if not doi or not title:
        return None
    published, year = _dates(raw)
    venue = _strings(raw.get("container-title"), 1)
    abstract = _abstract(raw.get("abstract"))
    refs = [normalize_doi(item.get("DOI")) for item in _strings(raw.get("reference"), 60)
            if isinstance(item, dict)]
    notices = {item.get("type") for item in _strings(raw.get("update-to"), 25)
               if isinstance(item, dict) and isinstance(item.get("type"), str)}
    notice = ("retraction_notice" if "retraction" in notices else "correction_notice" if "correction" in notices else "unknown")
    count = raw.get("is-referenced-by-count")
    names = []
    for author in _strings(raw.get("author")):
        if isinstance(author, dict):
            name = _clean(author.get("name"), 180) or " ".join(
                part for key in ("given", "family") if (part := _clean(author.get(key), 90)))
            if name:
                names.append(name)
    return PaperRecord(provider="crossref", identifier=doi, doi=doi, title=title, authors=names,
                       publication_date=published, publication_year=year,
                       venue=(_clean(venue[0], 240) or None) if venue else None, abstract=abstract,
                       access="abstract_available" if abstract else "metadata_only", open_access="unknown",
                       landing_url="https://doi.org/" + quote(doi, safe="/"),
                       reference_dois=list(dict.fromkeys(ref for ref in refs if ref)), editorial_status=notice,
                       citation_count=count if type(count) is int and count >= 0 else None)


class Crossref:
    name = "crossref"

    def __init__(self, fetch, contact=""):
        self.fetch = fetch
        self.contact = contact

    def _get(self, path, params):
        if self.contact:
            params["mailto"] = self.contact
        try:
            payload = json.loads(self.fetch(self.name, path + ("?" + urlencode(params) if params else "")))
            message = payload["message"]
            if not isinstance(message, dict):
                raise TypeError
            return message
        except (KeyError, TypeError, ValueError):
            raise DiscoveryError("malformed_provider_response") from None

    def search(self, filters):
        if filters.open_only:
            return [], False, 0
        terms = {}
        for name, value in (("query.bibliographic", f"{filters.query} {filters.topic}".strip()),
                            ("query.title", filters.title), ("query.author", filters.author),
                            ("query.container-title", filters.venue)):
            if value.strip():
                terms[name] = value.strip()
        years = []
        if filters.from_year:
            years.append(f"from-pub-date:{filters.from_year}-01-01")
        if filters.to_year:
            years.append(f"until-pub-date:{filters.to_year}-12-31")
        if years:
            terms["filter"] = ",".join(years)
        offset = (filters.page - 1) * filters.limit
        message = self._get("/works", terms | {"rows": filters.limit, "offset": offset})
        rows = message.get("items")
        total = message.get("total-results")
        if not isinstance(rows, list) or type(total) is not int or not 0 <= total:
            raise DiscoveryError("malformed_provider_response")
        records = [record for item in rows[:filters.limit] if isinstance(item, dict) and (record := _crossref(item))]
        return records, total > offset + filters.limit, len(rows[:filters.limit]) - len(records)

    def resolve(self, doi):
        try:
            record = _crossref(self._get("/works/" + quote(doi, safe=""), {}))
        except DiscoveryError as exc:
            if exc.code == "record_not_found":
                return None
            raise
        if record is None or record.doi != doi:
            raise DiscoveryError("malformed_provider_response")
        return record


def _arxiv_record(entry):
    raw_id = entry.findtext(ATOM + "id", "")
    try:
        parsed = urlsplit(raw_id)
    except ValueError:
        return None
    identifier = parsed.path.removeprefix("/abs/")
    title = _clean(entry.findtext(ATOM + "title"), 400)
    if parsed.hostname not in {"arxiv.org", "www.arxiv.org"} or not parsed.path.startswith("/abs/") or not ARXIV_ID.fullmatch(identifier) or not title:
        return None
    raw_date = entry.findtext(ATOM + "published", "")
    try:
        published = date.fromisoformat(raw_date[:10])
    except ValueError:
        published = None
    venue = _clean(entry.findtext(ARXIV + "journal_ref"), 240)
    abstract = _clean(entry.findtext(ATOM + "summary"), 6000)
    withdrawn = "withdrawn" in (title + " " + _clean(entry.findtext(ARXIV + "comment"), 600)).casefold()
    return PaperRecord(provider="arxiv", identifier=identifier,
                       doi=normalize_doi(entry.findtext(ARXIV + "doi")) or f"10.48550/arxiv.{identifier.split('v')[0]}",
                       title=title, authors=[name for author in entry.findall(ATOM + "author")[:30]
                                             if (name := _clean(author.findtext(ATOM + "name"), 180))],
                       publication_date=published.isoformat() if published else None,
                       publication_year=published.year if published else None, venue=venue or None,
                       abstract=abstract or None, topic_labels=[item.get("term", "")[:50] for item in
                                                                entry.findall(ATOM + "category")[:16]],
                       access="abstract_available" if withdrawn and abstract else
                              "metadata_only" if withdrawn else "public_preprint_pdf",
                       open_access="unknown" if withdrawn else "public_preprint",
                       landing_url=f"https://arxiv.org/abs/{identifier}",
                       pdf_id=None if withdrawn else identifier,
                       editorial_status="withdrawal_notice" if withdrawn else "unknown")


def _literal(value):
    # Quote only words and punctuation suitable for arXiv's search grammar.
    return " ".join(re.findall(r"[^\W_]+(?:[.-][^\W_]+)*", value))


class Arxiv:
    name = "arxiv"

    def __init__(self, fetch):
        self.fetch = fetch

    def _feed(self, params):
        raw = self.fetch(self.name, "/api/query?" + urlencode(params))
        if b"<!DOCTYPE" in raw.upper() or b"<!ENTITY" in raw.upper():
            raise DiscoveryError("malformed_provider_response")
        try:
            # Decode UTF-8 before parsing so alternate XML encodings cannot hide markup declarations.
            root = ET.fromstring(raw.decode("utf-8"))
            if root.tag != ATOM + "feed":
                raise ValueError
            total = int(root.findtext(OPENSEARCH + "totalResults", "-1"))
            if total < 0:
                raise ValueError
            return root.findall(ATOM + "entry")[:12], total
        except (ET.ParseError, ValueError):
            raise DiscoveryError("malformed_provider_response") from None

    def search(self, filters):
        terms = [f'{kind}:"{text}"' for kind, value in (("all", filters.query), ("ti", filters.title),
                                                        ("au", filters.author), ("jr", filters.venue))
                 if (text := _literal(value))]
        if topic := _literal(filters.topic):
            terms.append("cat:" + topic if ARXIV_CAT.fullmatch(topic) and "." in topic else f'all:"{topic}"')
        if filters.from_year or filters.to_year:
            terms.append(f"submittedDate:[{filters.from_year or 1991}01010000 TO {filters.to_year or 2100}12312359]")
        if not terms:
            return [], False, 0
        start = (filters.page - 1) * filters.limit
        rows, total = self._feed({"search_query": " AND ".join(terms), "start": start, "max_results": filters.limit})
        records = [record for entry in rows[:filters.limit] if (record := _arxiv_record(entry))]
        invalid = len(rows[:filters.limit]) - len(records)
        if filters.open_only:
            records = [item for item in records if item.pdf_id]
        return records, total > start + filters.limit, invalid

    def by_id(self, identity):
        if not ARXIV_ID.fullmatch(identity):
            raise DiscoveryError("invalid_arxiv_identifier")
        entries, _ = self._feed({"id_list": identity, "max_results": 1})
        record = _arxiv_record(entries[0]) if entries else None
        if record and (record.identifier == identity or ("v" not in identity and record.identifier.split("v")[0] == identity)):
            return record
        return None

    def resolve(self, doi):
        return self.by_id(doi.removeprefix("10.48550/arxiv.")) if doi.startswith("10.48550/arxiv.") else None


def _identity(record):
    if not record.authors or record.publication_year is None:
        return None
    title = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", record.title).casefold()))
    first = " ".join(re.findall(r"[^\W_]+", unicodedata.normalize("NFKC", record.authors[0]).casefold()))
    return (title, first, record.publication_year) if len(title.split()) >= 3 and first else None


def merge(records):
    """Never collapse different declared DOIs or explicitly distinct versions."""
    buckets = []
    counts = {}
    declared = {}
    for item in records:
        if key := _identity(item):
            counts[key] = counts.get(key, 0) + 1
            declared.setdefault(key, set()).add(item.doi)
    for record in records:
        key = _identity(record)
        existing = None
        for group in buckets:
            first = group[0]
            same_source = first.provider == record.provider
            matched = (same_source and first.identifier == record.identifier) or (
                not same_source and first.doi is not None and first.doi == record.doi
            )
            conservative = (key is not None and key == _identity(first) and counts[key] == 2
                            and not same_source and declared.get(key) == {None})
            if matched or conservative:
                existing = group
                break
        if existing is None:
            buckets.append([record])
        else:
            existing.append(record)
    return [{"primary": max(group, key=lambda item: bool(item.pdf_id) * 2 + bool(item.abstract)).model_dump(),
             "sources": [item.model_dump() for item in group], "identity_status": "matched" if len(group) > 1 else "single"}
            for group in buckets]
