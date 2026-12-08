"""robots.txt (RFC 9309): what we may fetch, how fast, and where the sitemaps are."""

from __future__ import annotations

from dataclasses import dataclass, field
from urllib.robotparser import RobotFileParser


@dataclass(frozen=True)
class RobotsPolicy:
    _parser: RobotFileParser | None = None
    _deny_all: bool = False
    sitemaps: tuple[str, ...] = field(default=())

    @classmethod
    def allow_all(cls) -> RobotsPolicy:
        return cls()

    @classmethod
    def deny_all(cls) -> RobotsPolicy:
        return cls(_deny_all=True)

    @classmethod
    def from_response(cls, status_code: int, text: str) -> RobotsPolicy:
        """4xx means there are no rules; 5xx means we must assume everything is disallowed."""
        if 200 <= status_code < 300:
            parser = RobotFileParser()
            parser.parse(text.splitlines())
            return cls(_parser=parser, sitemaps=tuple(parser.site_maps() or ()))
        if 400 <= status_code < 500:
            return cls.allow_all()
        return cls.deny_all()

    def allowed(self, url: str, user_agent: str) -> bool:
        if self._deny_all:
            return False
        return self._parser is None or self._parser.can_fetch(user_agent, url)

    def crawl_delay(self, user_agent: str) -> float:
        if self._parser is None:
            return 0.0
        delay = self._parser.crawl_delay(user_agent)
        return float(delay) if delay else 0.0
