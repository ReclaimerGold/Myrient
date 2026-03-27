"""Concurrent file downloads with retries, partial files, and Rich-friendly progress hooks."""

from __future__ import annotations

import os
import random
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

import httpx

from myrient_dl.paths import ensure_parent
from myrient_dl.scrape import DEFAULT_USER_AGENT

ProgressCallback = Callable[[int, int | None], None]  # (bytes_delta, total_or_none)


@dataclass
class DownloadResult:
    url: str
    path: Path
    skipped: bool
    error: str | None = None


def _sleep_backoff(attempt: int) -> None:
    base = min(2**attempt, 30)
    time.sleep(base + random.random())


def _content_length_from_response(r: httpx.Response) -> int | None:
    cl = r.headers.get("content-length")
    if cl is None:
        return None
    try:
        return int(cl)
    except ValueError:
        return None


def should_skip_existing(dest: Path, expected_size: int | None) -> bool:
    if expected_size is None or not dest.is_file():
        return False
    return dest.stat().st_size == expected_size


def download_one(
    url: str,
    dest: Path,
    *,
    max_retries: int = 5,
    timeout: float = 120.0,
    progress: ProgressCallback | None = None,
    client: httpx.Client | None = None,
) -> DownloadResult:
    """
    Stream url to dest (via dest + '.part' then rename).
    If dest exists and size matches Content-Length from HEAD, skip download.
    """
    headers = {"User-Agent": DEFAULT_USER_AGENT}
    part = dest.with_suffix(dest.suffix + ".part")

    def _report(delta: int, total: int | None) -> None:
        if progress:
            progress(delta, total)

    def _run(c: httpx.Client) -> DownloadResult:
        expected: int | None = None
        try:
            hr = c.head(url, headers=headers, follow_redirects=True)
            hr.raise_for_status()
            expected = _content_length_from_response(hr)
        except httpx.HTTPError:
            expected = None

        if should_skip_existing(dest, expected):
            return DownloadResult(url=url, path=dest, skipped=True)

        last_error: str | None = None
        for attempt in range(max_retries):
            try:
                if part.is_file():
                    part.unlink()

                with c.stream(
                    "GET",
                    url,
                    headers=headers,
                    follow_redirects=True,
                    timeout=timeout,
                ) as r:
                    r.raise_for_status()
                    total = _content_length_from_response(r)
                    if total is not None and should_skip_existing(dest, total):
                        return DownloadResult(url=url, path=dest, skipped=True)

                    ensure_parent(dest)
                    downloaded = 0
                    with open(part, "wb") as f:
                        for chunk in r.iter_bytes(chunk_size=1024 * 256):
                            if not chunk:
                                continue
                            f.write(chunk)
                            downloaded += len(chunk)
                            _report(len(chunk), total)

                    if total is not None and downloaded != total:
                        part.unlink(missing_ok=True)
                        raise httpx.HTTPError(
                            f"Incomplete download: got {downloaded} bytes, expected {total}"
                        )

                os.replace(part, dest)
                return DownloadResult(url=url, path=dest, skipped=False)

            except (httpx.HTTPError, OSError) as e:
                last_error = str(e)
                part.unlink(missing_ok=True)
                if attempt + 1 >= max_retries:
                    break
                if isinstance(e, httpx.HTTPStatusError) and 400 <= e.response.status_code < 500:
                    if e.response.status_code != 429:
                        break
                _sleep_backoff(attempt)

        return DownloadResult(url=url, path=dest, skipped=False, error=last_error)

    if client is not None:
        return _run(client)
    with httpx.Client(timeout=timeout) as c:
        return _run(c)
