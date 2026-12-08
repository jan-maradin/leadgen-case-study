"""Polite HTTP fetching (principle 8): honest User-Agent, robots.txt, per-host rate limit."""

from __future__ import annotations

import asyncio
import re
import time
from collections.abc import Awaitable, Callable, Iterable
from dataclasses import dataclass
from urllib.parse import urljoin, urlsplit

import httpx

from leadgen.crawl.robots import RobotsPolicy

MAX_REDIRECTS = 5
MAX_BYTES = 3_000_000
# A site asking for a longer pause between requests than this is treated as not crawlable.
MAX_CRAWL_DELAY_S = 30.0
# The tenant's own site (one-off capture of its materials) is crawled even when it asks for a
# longer pause; we then wait as long as robots.txt asks, up to this limit.
MAX_PATIENT_CRAWL_DELAY_S = 300.0

_META_CHARSET = re.compile(rb"<meta[^>]+charset=[\"']?([\w-]+)", re.IGNORECASE)
_PLACEHOLDER_HOSTS = ("example.com", "example.org", "example.net")


class UserAgentError(ValueError):
    pass


def require_honest_user_agent(user_agent: str) -> None:
    """The User-Agent must say who we are and point to a real page or mailbox about the bot."""
    contact = re.search(r"\+(https?://[^\s)]+|[^\s@()]+@[^\s@()]+)", user_agent)
    if contact is None:
        raise UserAgentError(
            "CRAWLER_USER_AGENT must contain a contact, e.g. 'Name/1.0 (+https://site/bot)'"
        )
    if any(host in contact.group(1).lower() for host in _PLACEHOLDER_HOSTS):
        raise UserAgentError(
            "CRAWLER_USER_AGENT still points to a placeholder address; publish the page about "
            "the crawler first (docs/odlocitve.md, Q15)"
        )


@dataclass(frozen=True)
class Fetched:
    """One fetch attempt. ``error`` is None on success, otherwise a short reason code:
    robots, network, http_<status>, not_html, too_large, offsite, redirects."""

    url: str  # final URL after redirects
    status_code: int = 0
    text: str = ""
    error: str | None = None

    @property
    def ok(self) -> bool:
        return self.error is None


def origin_of(url: str) -> str:
    parts = urlsplit(url)
    return f"{parts.scheme}://{parts.netloc}"


def bare_host(url_or_host: str) -> str:
    """'https://www.Firma.si/x' or 'www.firma.si' -> 'firma.si'."""
    host = urlsplit(url_or_host if "//" in url_or_host else f"//{url_or_host}").hostname or ""
    return host.removeprefix("www.")


def _decode(body: bytes, header_charset: str | None) -> str:
    candidates = [header_charset]
    meta = _META_CHARSET.search(body[:4096])
    if meta:
        candidates.append(meta.group(1).decode("ascii", "replace"))
    for charset in (*candidates, "utf-8"):
        if not charset:
            continue
        try:
            return body.decode(charset)
        except (LookupError, UnicodeDecodeError):
            continue
    return body.decode("utf-8", errors="replace")


class Fetcher:
    def __init__(
        self,
        client: httpx.AsyncClient,
        *,
        user_agent: str,
        max_rps_per_host: float = 1.0,
        patient_hosts: Iterable[str] = (),
        sleep: Callable[[float], Awaitable[None]] = asyncio.sleep,
        clock: Callable[[], float] = time.monotonic,
    ):
        """``patient_hosts``: domains (the tenant's own site) for which a Crawl-delay above
        MAX_CRAWL_DELAY_S is honoured instead of skipping the site."""
        if max_rps_per_host <= 0:
            raise ValueError("max_rps_per_host must be positive")
        self._client = client
        self.user_agent = user_agent
        self._patient_hosts = frozenset(bare_host(h) for h in patient_hosts)
        self._min_interval = 1.0 / max_rps_per_host
        self._sleep = sleep
        self._clock = clock
        self._robots: dict[str, RobotsPolicy] = {}
        self._robots_unreachable: set[str] = set()
        self._locks: dict[str, asyncio.Lock] = {}
        self._next_allowed: dict[str, float] = {}
        self.requests = 0

    # ------------------------------------------------------------------ low level

    async def _request(self, url: str) -> tuple[httpx.Response, bytes | None]:
        """One rate-limited GET without following redirects. Body is None if over the limit."""
        host = urlsplit(url).netloc
        lock = self._locks.setdefault(host, asyncio.Lock())
        async with lock:
            wait = self._next_allowed.get(host, 0.0) - self._clock()
            if wait > 0:
                await self._sleep(wait)
            try:
                self.requests += 1
                async with self._client.stream(
                    "GET", url, headers={"User-Agent": self.user_agent}, follow_redirects=False
                ) as response:
                    body: bytes | None = b""
                    declared = response.headers.get("content-length", "")
                    if declared.isdigit() and int(declared) > MAX_BYTES:
                        body = None
                    else:
                        async for chunk in response.aiter_bytes():
                            body += chunk
                            if len(body) > MAX_BYTES:
                                body = None
                                break
                    return response, body
            finally:
                policy = self._robots.get(origin_of(url))
                delay = policy.crawl_delay(self.user_agent) if policy else 0.0
                self._next_allowed[host] = self._clock() + max(self._min_interval, delay)

    async def robots(self, origin: str) -> RobotsPolicy:
        if origin not in self._robots:
            try:
                response, body = await self._request(f"{origin}/robots.txt")
                if response.is_redirect:
                    # robots.txt that redirects (typically http -> https or to www): follow once
                    target = urljoin(f"{origin}/robots.txt", response.headers.get("location", ""))
                    response, body = await self._request(target)
                text = _decode(body or b"", response.charset_encoding)
                policy = RobotsPolicy.from_response(response.status_code, text)
            except httpx.HTTPError:
                # no answer at all: we may not fetch; the site counts as down, not as refusing us
                policy = RobotsPolicy.deny_all()
                self._robots_unreachable.add(origin)
            patient = bare_host(origin) in self._patient_hosts
            limit = MAX_PATIENT_CRAWL_DELAY_S if patient else MAX_CRAWL_DELAY_S
            if policy.crawl_delay(self.user_agent) > limit:
                policy = RobotsPolicy.deny_all()
            self._robots[origin] = policy
        return self._robots[origin]

    # ------------------------------------------------------------------ public

    async def get(
        self,
        url: str,
        *,
        allow_host: Callable[[str], bool] | None = None,
        content_types: tuple[str, ...] = ("text/html", "application/xhtml+xml"),
    ) -> Fetched:
        """GET ``url`` following redirects; every hop is checked against robots.txt.

        ``allow_host`` limits which hosts a redirect may lead to.
        """
        for _ in range(MAX_REDIRECTS + 1):
            parts = urlsplit(url)
            if parts.scheme not in ("http", "https") or not parts.hostname:
                return Fetched(url, error="offsite")
            if allow_host is not None and not allow_host(parts.hostname):
                return Fetched(url, error="offsite")
            if not (await self.robots(origin_of(url))).allowed(url, self.user_agent):
                unreachable = origin_of(url) in self._robots_unreachable
                return Fetched(url, error="network" if unreachable else "robots")
            try:
                response, body = await self._request(url)
            except httpx.HTTPError:
                return Fetched(url, error="network")
            if response.is_redirect and response.headers.get("location"):
                url = urljoin(url, response.headers["location"]).split("#")[0]
                continue
            if not response.is_success:
                return Fetched(url, response.status_code, error=f"http_{response.status_code}")
            content_type = response.headers.get("content-type", "").split(";")[0].strip().lower()
            if content_type not in content_types:
                return Fetched(url, response.status_code, error="not_html")
            if body is None:
                return Fetched(url, response.status_code, error="too_large")
            return Fetched(url, response.status_code, _decode(body, response.charset_encoding))
        return Fetched(url, error="redirects")
