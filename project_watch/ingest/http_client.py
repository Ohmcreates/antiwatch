"""Polite HTTP client with robots.txt compliance, rate limiting, retries, and disk caching."""

import hashlib
import ipaddress
import time
from pathlib import Path
from typing import Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

import httpx

from project_watch.config.logging import get_logger
from project_watch.config.settings import get_settings

logger = get_logger(__name__)


class PoliteHTTPClient:
    """HTTP fetcher that obeys robots.txt, rate-limits requests, retries failures, and caches to disk."""

    def __init__(
        self,
        cache_dir: Optional[Path] = None,
        delay_seconds: Optional[float] = None,
        user_agent: Optional[str] = None,
        max_retries: Optional[int] = None,
        obey_robots: bool = True,
    ) -> None:
        settings = get_settings()
        self.cache_dir = cache_dir or settings.cache_data_dir / "http"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.delay_seconds = settings.scrape_delay_seconds if delay_seconds is None else delay_seconds
        self.user_agent = user_agent or settings.scrape_user_agent
        self.max_retries = max_retries or settings.scrape_max_retries
        self.obey_robots = obey_robots
        self._last_request_ts: float = 0.0
        self._robots_cache: dict[str, RobotFileParser] = {}

    def _cache_path(self, url: str, suffix: str = ".html") -> Path:
        digest = hashlib.sha256(url.encode("utf-8")).hexdigest()
        return self.cache_dir / f"{digest}{suffix}"

    def _is_allowed_by_robots(self, url: str) -> bool:
        if not self.obey_robots:
            return True
        parsed = urlparse(url)
        base = f"{parsed.scheme}://{parsed.netloc}"
        if base not in self._robots_cache:
            rp = RobotFileParser()
            robots_url = f"{base}/robots.txt"
            try:
                resp = httpx.get(
                    robots_url,
                    headers={"User-Agent": self.user_agent},
                    timeout=10.0,
                )
                if resp.status_code == 200:
                    rp.parse(resp.text.splitlines())
                else:
                    rp.allow_all = True
            except Exception as exc:
                logger.warning("Could not fetch robots.txt at %s (%s); allowing cautiously.", robots_url, exc)
                rp.allow_all = True
            self._robots_cache[base] = rp
        return self._robots_cache[base].can_fetch(self.user_agent, url)

    def _respect_rate_limit(self) -> None:
        elapsed = time.monotonic() - self._last_request_ts
        if elapsed < self.delay_seconds:
            time.sleep(self.delay_seconds - elapsed)

    def _is_safe_url(self, url: str) -> bool:
        """SSRF guard: allow only http/https and block loopback, link-local, and private IPs."""
        parsed = urlparse(url)
        if parsed.scheme not in ("http", "https") or not parsed.hostname:
            return False
        host = parsed.hostname.lower()
        if host in ("localhost", "127.0.0.1", "::1", "169.254.169.254"):
            return False
        try:
            ip = ipaddress.ip_address(host)
            if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved:
                return False
        except ValueError:
            pass
        return True

    def fetch_bytes(self, url: str, suffix: str = ".bin", force_refresh: bool = False) -> Optional[bytes]:
        """Fetch URL bytes with disk caching, robots.txt check, rate limit, and retries.

        Args:
            url: Target URL.
            suffix: Cache file suffix.
            force_refresh: Bypass cache if True.

        Returns:
            Response bytes, or None if disallowed by robots.txt or all retries failed.
        """
        cache_file = self._cache_path(url, suffix=suffix)
        if cache_file.exists() and not force_refresh:
            logger.debug("Cache hit for %s -> %s", url, cache_file)
            return cache_file.read_bytes()

        if not self._is_safe_url(url):
            logger.warning("Blocked unsafe/SSRF URL: %s", url)
            return None

        if not self._is_allowed_by_robots(url):
            logger.warning("Blocked by robots.txt: %s", url)
            return None

        headers = {"User-Agent": self.user_agent}
        for attempt in range(1, self.max_retries + 1):
            self._respect_rate_limit()
            try:
                with httpx.Client(headers=headers, timeout=30.0, follow_redirects=True) as client:
                    resp = client.get(url)
                    self._last_request_ts = time.monotonic()
                    resp.raise_for_status()
                    cache_file.write_bytes(resp.content)
                    return resp.content
            except Exception as exc:
                logger.warning("Attempt %d/%d failed for %s: %s", attempt, self.max_retries, url, exc)
                if attempt < self.max_retries:
                    time.sleep(min(2.0 * attempt, 10.0))
        return None

    def fetch_text(self, url: str, suffix: str = ".html", force_refresh: bool = False) -> Optional[str]:
        """Fetch URL as UTF-8 text using fetch_bytes."""
        raw = self.fetch_bytes(url, suffix=suffix, force_refresh=force_refresh)
        if raw is None:
            return None
        return raw.decode("utf-8", errors="replace")
