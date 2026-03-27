"""Map file URLs to safe local mirror paths under an output root."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import unquote, urlparse


def mirror_path(output_root: Path, file_url: str) -> Path:
    """
    Join output_root with the URL path (percent-decoded segments).
    Rejects paths that escape output_root via '..' after resolution.
    """
    parsed = urlparse(file_url)
    if parsed.scheme not in ("http", "https"):
        raise ValueError(f"Unsupported URL scheme: {parsed.scheme!r}")
    path = parsed.path or "/"
    if not path.startswith("/"):
        path = "/" + path
    rel = path.lstrip("/")
    if not rel:
        raise ValueError("URL has no file path component")
    parts = tuple(unquote(p) for p in rel.split("/") if p and p != ".")
    if ".." in parts:
        raise ValueError("URL path contains '..' which is not allowed")
    if not parts:
        raise ValueError("URL has no file path component")
    out = output_root.resolve()
    target = (out / Path(*parts)).resolve()
    try:
        target.relative_to(out)
    except ValueError as e:
        raise ValueError("Resolved path escapes output root") from e
    return target


def ensure_parent(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
