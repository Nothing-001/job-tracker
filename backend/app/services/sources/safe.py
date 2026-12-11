"""Fetching a link you paste (Import a job, an RSS feed) without letting it reach this computer's own network."""

from urllib.parse import urljoin

from .base import DiscoveryError, RobotsDisallowed
from .polite import check_host, client


def safe_get(url: str, kinds: tuple[str, ...], max_bytes: int = 2_000_000) -> tuple[str, bytes, str | None]:
    """GET a public URL, re-checking every redirect hop. Returns (final_url, body, encoding)."""
    try:
        return _safe_get(url, kinds, max_bytes)
    except RobotsDisallowed as e:
        if "html" in kinds:
            raise RobotsDisallowed(e.host, message=(
                "That site asks automated tools not to read its pages (robots.txt). Copy the job description and "
                "paste it as text instead."
            )) from None
        raise RobotsDisallowed(e.host, message=f"{e.host} asks automated tools not to read this feed (robots.txt).") from None


def _safe_get(url: str, kinds: tuple[str, ...], max_bytes: int) -> tuple[str, bytes, str | None]:
    with client() as c:
        for _ in range(6):
            check_host(url)
            with c.stream("GET", url, headers={"Accept": "*/*"}) as r:
                if r.is_redirect:
                    url = urljoin(url, r.headers.get("location", ""))
                    continue
                if r.status_code != 200:
                    raise DiscoveryError(f"The page returned {r.status_code}.")
                ctype = r.headers.get("content-type", "").lower()
                if not any(k in ctype for k in kinds):
                    raise DiscoveryError("That link isn't a web page." if "html" in kinds else "That link isn't a feed.")
                body = b""
                for chunk in r.iter_bytes():
                    body += chunk
                    if len(body) > max_bytes:
                        break
                return url, body[:max_bytes], r.encoding
    raise DiscoveryError("Too many redirects.")


