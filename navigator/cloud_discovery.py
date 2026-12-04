"""Consent-gated academic metadata search for authenticated cloud workspaces."""

from collections import OrderedDict
from datetime import date
from threading import Lock
from time import monotonic

from navigator.discovery import Arxiv, Crossref, merge
from navigator.discovery_http import DiscoveryError, DiscoveryHTTP

CACHE_SECONDS = 3600
MAX_CACHE = 64
DAILY_SEARCHES = 50
DAILY_ACCOUNT_SEARCHES = 10


class CloudDiscovery:
    def __init__(self, fetch=None):
        transport = fetch or DiscoveryHTTP()
        self.providers = {"crossref": Crossref(transport), "arxiv": Arxiv(transport)}
        self.cache = OrderedDict()
        self.lock = Lock()
        self.day = date.today()
        self.counts = {}

    def search(self, account, workspace, filters):
        key = (account, workspace, filters.model_dump_json())
        if not self.lock.acquire(timeout=0.2):
            raise DiscoveryError("provider_busy")
        try:
            now = monotonic()
            if cached := self.cache.get(key):
                if cached[0] > now:
                    self.cache.move_to_end(key)
                    return cached[1] | {"cached": True}
            today = date.today()
            if self.day != today:
                self.day = today
                self.counts.clear()
            if sum(self.counts.values()) >= DAILY_SEARCHES or self.counts.get(account, 0) >= DAILY_ACCOUNT_SEARCHES:
                raise DiscoveryError("daily_request_limit")
            self.counts[account] = self.counts.get(account, 0) + 1

            records, statuses = [], []
            for name in dict.fromkeys(filters.providers):
                if filters.open_only and name == "crossref":
                    statuses.append({"provider": name, "status": "open_access_filter_unavailable"})
                    continue
                try:
                    papers, more, invalid = self.providers[name].search(filters)
                    records.extend(papers)
                    statuses.append({"provider": name, "status": "partial" if invalid else "ok", "has_more": more})
                except DiscoveryError as error:
                    statuses.append({"provider": name, "status": error.code})
            result = {"records": merge(records), "providers": statuses, "cached": False}
            if any(item["status"] in ("ok", "partial") for item in statuses):
                self.cache[key] = (monotonic() + CACHE_SECONDS, result)
                self.cache.move_to_end(key)
                while len(self.cache) > MAX_CACHE:
                    self.cache.popitem(last=False)
            return result
        finally:
            self.lock.release()
