"""Fixed-origin, bounded HTTPS for scholarly metadata and PDF retrieval."""

import ipaddress
import socket
import ssl
from collections import defaultdict
from datetime import date
from http.client import HTTPSConnection, HTTPException
from threading import Lock
from time import monotonic, sleep

from navigator.pdf_types import MAX_PDF_BYTES

TARGETS = {
    "crossref": ("api.crossref.org", "crossref", 1.0, 2 * 1024 * 1024, {"application/json"}),
    "arxiv": ("export.arxiv.org", "arxiv", 3.0, 2 * 1024 * 1024, {"application/atom+xml", "application/xml", "text/xml"}),
    "arxiv_pdf": ("arxiv.org", "arxiv", 3.0, MAX_PDF_BYTES, {"application/pdf"}),
}


class DiscoveryError(RuntimeError):
    def __init__(self, code: str, *, retry_after=0):
        super().__init__(code)
        self.code = code
        self.retry_after = retry_after


def public_addresses(host):
    addresses = []
    for answer in socket.getaddrinfo(host, 443, type=socket.SOCK_STREAM):
        raw = answer[4][0]
        ip = ipaddress.ip_address(raw)
        checked = (ip.ipv4_mapped or ip) if isinstance(ip, ipaddress.IPv6Address) else ip
        if (not checked.is_global or checked.is_multicast or checked.is_loopback or checked.is_link_local
                or checked.is_reserved):
            raise DiscoveryError("unsafe_dns_address")
        if raw not in addresses:
            addresses.append(raw)
    if not addresses:
        raise DiscoveryError("provider_unavailable")
    return addresses


class PinnedHTTPS(HTTPSConnection):
    """TLS still validates the provider hostname while TCP uses a checked address."""

    def connect(self):
        deadline = monotonic() + self.timeout
        for address in public_addresses(self.host):
            remaining = deadline - monotonic()
            if remaining <= 0:
                break
            raw = None
            try:
                raw = socket.create_connection((address, self.port), remaining)
                raw.settimeout(max(0.01, deadline - monotonic()))
                self.sock = self._context.wrap_socket(raw, server_hostname=self.host)
                return
            except OSError:
                if raw:
                    raw.close()
        raise DiscoveryError("provider_unavailable")


class DiscoveryHTTP:
    def __init__(self, contact: str = ""):
        self.contact = contact
        self.locks = {"crossref": Lock(), "arxiv": Lock()}
        self.next_slot = defaultdict(float)
        self.attempts = {}

    def __call__(self, provider, path):
        if provider not in TARGETS or not path.startswith("/") or path.startswith("//") or "\\" in path or any(
            ord(character) < 33 or ord(character) > 126 for character in path
        ):
            raise DiscoveryError("unsafe_request_target")
        host, family, spacing, limit, media = TARGETS[provider]
        if not self.locks[family].acquire(timeout=0.2):
            raise DiscoveryError("provider_busy")
        try:
            for attempt in range(2):
                today = date.today()
                last_day, count = self.attempts.get(family, (today, 0))
                if last_day != today:
                    count = 0
                if count >= 100:
                    raise DiscoveryError("daily_request_limit")
                delay = self.next_slot[family] - monotonic()
                if delay > max(3.1, spacing):
                    raise DiscoveryError("rate_limited")
                if delay > 0:
                    sleep(delay)
                self.attempts[family] = (today, count + 1)
                self.next_slot[family] = monotonic() + spacing
                try:
                    return self._get(host, path, limit, media)
                except DiscoveryError as exc:
                    if exc.retry_after:
                        self.next_slot[family] = max(self.next_slot[family], monotonic() + exc.retry_after)
                    if attempt or exc.retry_after > 3 or exc.code not in {"provider_unavailable", "rate_limited"}:
                        raise
            raise AssertionError("bounded retry exhausted")
        finally:
            self.locks[family].release()

    def _get(self, host, path, limit, media):
        connection = PinnedHTTPS(host, timeout=7, context=ssl.create_default_context())
        deadline = monotonic() + 10
        try:
            agent = "ResearchPaperNavigator/2"
            if self.contact:
                agent += f" (mailto:{self.contact})"
            connection.request("GET", path, headers={"User-Agent": agent, "Accept": ", ".join(sorted(media)),
                                                      "Accept-Encoding": "identity"})
            response = connection.getresponse()
            if 300 <= response.status < 400:
                raise DiscoveryError("redirect_refused")
            if response.status == 429:
                delay = response.getheader("Retry-After", "")
                # An unrecognized Retry-After is treated as a cooldown, never as permission to retry now.
                raise DiscoveryError("rate_limited", retry_after=min(int(delay), 600) if delay.isdecimal() and
                                     len(delay) < 6 else 30)
            if response.status == 404:
                raise DiscoveryError("record_not_found")
            if response.status >= 500:
                raise DiscoveryError("provider_unavailable")
            if response.status != 200:
                raise DiscoveryError("provider_rejected")
            if response.getheader("Content-Type", "").split(";", 1)[0].strip().lower() not in media:
                raise DiscoveryError("unexpected_content_type")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise DiscoveryError("unexpected_content_encoding")
            length = response.getheader("Content-Length")
            if length is not None and (not length.isdecimal() or len(length) > 9 or int(length) > limit):
                raise DiscoveryError("response_too_large")
            body = bytearray()
            while len(body) <= limit:
                if monotonic() >= deadline:
                    raise DiscoveryError("provider_unavailable")
                block = response.read1(min(65536, limit + 1 - len(body)))
                if not block:
                    break
                body.extend(block)
            if len(body) > limit:
                raise DiscoveryError("response_too_large")
            if length is not None and len(body) != int(length):
                raise DiscoveryError("incomplete_response")
            return bytes(body)
        except (OSError, HTTPException):
            raise DiscoveryError("provider_unavailable") from None
        finally:
            connection.close()
