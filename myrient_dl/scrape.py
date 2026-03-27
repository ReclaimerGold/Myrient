"""Fetch and parse Apache-style HTML directory listings."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urljoin, urlparse

import httpx
from bs4 import BeautifulSoup

DEFAULT_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
)


@dataclass(frozen=True)
class FileLink:
    """A downloadable file discovered on a listing page."""

    url: str
    name: str


def _is_nav_href(href: str) -> bool:
    if not href or href.startswith("#"):
        return True
    parsed = urlparse(href)
    q = parsed.query
    if q and ("C=" in q or "O=" in q):
        return True
    path = parsed.path or ""
    if path.endswith("/"):
        return True
    base = path.rstrip("/").split("/")[-1].lower()
    if base in ("", ".", ".."):
        return True
    return False


def _is_nav_label(text: str) -> bool:
    t = (text or "").strip().lower()
    if not t:
        return True
    if "parent directory" in t:
        return True
    if t in ("./", "../", ".", ".."):
        return True
    return False


def _listing_host_and_dir_path(listing_url: str) -> tuple[str, str]:
    """Host (lowercase) and directory path prefix (always ends with /)."""
    p = urlparse(listing_url)
    host = p.netloc.lower()
    path = p.path or "/"
    if not path.endswith("/"):
        path = path.rsplit("/", 1)[0] + "/"
    return host, path


def parse_listing_html(base_url: str, html: str) -> list[FileLink]:
    """
    Parse HTML from a directory index page and return file links.
    base_url is used to resolve relative hrefs and to restrict candidates to
    the same host and directory subtree (excludes footer/sidebar off-site links).
    """
    base_host, base_dir_path = _listing_host_and_dir_path(base_url)
    soup = BeautifulSoup(html, "html.parser")
    seen: set[str] = set()
    out: list[FileLink] = []

    for a in soup.find_all("a", href=True):
        href = a["href"].strip()
        if _is_nav_href(href):
            continue
        full = urljoin(base_url, href)
        if full in seen:
            continue
        label = a.get_text(strip=True)
        if _is_nav_label(label):
            continue
        p = urlparse(full)
        if p.netloc.lower() != base_host:
            continue
        fpath = p.path or ""
        if not fpath.startswith(base_dir_path):
            continue
        if fpath.endswith("/"):
            continue
        name = label or fpath.rstrip("/").split("/")[-1] or full
        if not fpath or fpath == "/":
            continue
        seen.add(full)
        out.append(FileLink(url=full, name=name))

    # Fallback: pre tags (some minimal listings) — rare; keep simple
    if not out:
        for m in re.finditer(
            r'href=["\']([^"\']+)["\']',
            html,
            re.IGNORECASE,
        ):
            href = m.group(1).strip()
            if _is_nav_href(href):
                continue
            full = urljoin(base_url, href)
            if full in seen:
                continue
            p = urlparse(full)
            if p.netloc.lower() != base_host:
                continue
            fpath = p.path or ""
            if not fpath.startswith(base_dir_path) or fpath.endswith("/"):
                continue
            if not fpath or fpath == "/":
                continue
            name = fpath.rstrip("/").split("/")[-1] or full
            seen.add(full)
            out.append(FileLink(url=full, name=name))

    return out


def _normalize_listing_url(url: str) -> str:
    """Append trailing slash for directory-style paths (last segment has no file extension)."""
    parsed = urlparse(url)
    path = parsed.path or "/"
    if path.endswith("/"):
        return url
    last = path.split("/")[-1]
    if "." in last:
        return url
    return url.rstrip("/") + "/"


def fetch_listing(
    url: str,
    *,
    client: httpx.Client | None = None,
    timeout: float = 60.0,
) -> list[FileLink]:
    """GET directory URL and return file links."""
    listing_url = _normalize_listing_url(url)
    headers = {"User-Agent": DEFAULT_USER_AGENT}

    def _do_get(c: httpx.Client) -> list[FileLink]:
        r = c.get(listing_url, headers=headers, follow_redirects=True)
        r.raise_for_status()
        return parse_listing_html(str(r.url), r.text)

    if client is not None:
        return _do_get(client)
    with httpx.Client(timeout=timeout) as c:
        return _do_get(c)
