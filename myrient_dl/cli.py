"""CLI: interactive URL collection, scrape listings, concurrent downloads with Rich progress."""

from __future__ import annotations

import argparse
import os
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from queue import Queue
from urllib.parse import urlparse

import httpx
from rich.console import Console, Group
from rich.live import Live
from rich.panel import Panel
from rich.progress import (
    BarColumn,
    DownloadColumn,
    Progress,
    TaskID,
    TaskProgressColumn,
    TextColumn,
    TimeRemainingColumn,
    TransferSpeedColumn,
)

from myrient_dl.download import download_one
from myrient_dl.paths import mirror_path
from myrient_dl.scrape import fetch_listing

console = Console()


def default_worker_count() -> int:
    """
    Parallel downloads are I/O-bound; default to all logical CPUs visible to the process.
    Prefer os.process_cpu_count() (Python 3.13+) so container cgroup limits are respected.
    """
    pc = getattr(os, "process_cpu_count", None)
    if pc is not None:
        try:
            n = pc()
        except NotImplementedError:
            n = None
        if n is not None and n >= 1:
            return n
    n = os.cpu_count()
    if n is not None and n >= 1:
        return n
    return 8


def _positive_int(value: str) -> int:
    n = int(value)
    if n < 1:
        raise argparse.ArgumentTypeError("must be >= 1")
    return n


@dataclass(frozen=True)
class FileJob:
    url: str
    dest: Path
    label: str


def _yes_no(prompt: str) -> bool:
    while True:
        raw = console.input(f"{prompt} [y/n]: ").strip().lower()
        if raw in ("y", "yes"):
            return True
        if raw in ("n", "no"):
            return False
        console.print("Please enter y or n.")


def collect_urls_interactive() -> list[str]:
    urls: list[str] = []
    first = console.input("Directory URL: ").strip()
    if not first:
        return urls
    urls.append(first)
    while _yes_no("Add another URL?"):
        u = console.input("Directory URL: ").strip()
        if u:
            urls.append(u)
    return urls


def _short_label(path: Path, max_len: int = 48) -> str:
    s = path.name
    if len(s) <= max_len:
        return s
    return s[: max_len - 1] + "…"


def _validate_directory_url(url: str) -> str:
    u = url.strip()
    p = urlparse(u)
    if p.scheme not in ("http", "https"):
        raise argparse.ArgumentTypeError("URL must start with http:// or https://")
    if not p.netloc:
        raise argparse.ArgumentTypeError("URL must include a host")
    return u


def run_downloads(
    jobs: list[FileJob],
    *,
    workers: int,
    timeout: float,
) -> tuple[int, int, int]:
    """
    Run downloads with one Rich progress row per worker (reused per file), embedded in Live.
    Returns (ok_count, skipped_count, error_count).
    """
    if not jobs:
        return 0, 0, 0

    w = max(1, workers)
    job_q: Queue[FileJob | None] = Queue()
    for j in jobs:
        job_q.put(j)
    for _ in range(w):
        job_q.put(None)

    lock = threading.Lock()
    tallies = {"ok": 0, "skipped": 0, "errors": 0}

    overall_prog = Progress(
        TextColumn("[bold]{task.description}"),
        BarColumn(bar_width=None),
        TextColumn("{task.completed}/{task.total} files"),
        console=console,
        expand=True,
    )
    overall_id = overall_prog.add_task("Overall", total=len(jobs))

    work_prog = Progress(
        TextColumn("{task.description}"),
        BarColumn(bar_width=36),
        TaskProgressColumn(),
        DownloadColumn(binary_units=True),
        TransferSpeedColumn(),
        TimeRemainingColumn(compact=True),
        console=console,
        expand=True,
    )
    slot_ids: list[TaskID] = []
    for i in range(w):
        slot_ids.append(work_prog.add_task(f"[{i}] idle", total=None))

    thread_local = threading.local()

    def get_client() -> httpx.Client:
        c = getattr(thread_local, "client", None)
        if c is None:
            c = httpx.Client(timeout=timeout)
            thread_local.client = c
        return c

    def worker_loop(slot: int) -> None:
        tid = slot_ids[slot]
        try:
            client = get_client()
            while True:
                job = job_q.get()
                try:
                    if job is None:
                        break

                    label = _short_label(job.dest)
                    work_prog.reset(
                        tid,
                        description=f"[{slot}] {label}",
                        completed=0,
                        total=None,
                        visible=True,
                    )

                    def on_progress(delta: int, total: int | None) -> None:
                        if total is not None:
                            work_prog.update(tid, total=total)
                        work_prog.update(tid, advance=delta)

                    try:
                        res = download_one(
                            job.url,
                            job.dest,
                            timeout=timeout,
                            progress=on_progress,
                            client=client,
                        )
                    finally:
                        work_prog.reset(
                            tid,
                            description=f"[{slot}] idle",
                            completed=0,
                            total=None,
                            visible=True,
                        )

                    with lock:
                        if res.error:
                            tallies["errors"] += 1
                            console.print(f"[red]FAIL[/] {job.url}: {res.error}")
                        elif res.skipped:
                            tallies["skipped"] += 1
                        else:
                            tallies["ok"] += 1
                        overall_prog.update(overall_id, advance=1)
                finally:
                    job_q.task_done()
        finally:
            c = getattr(thread_local, "client", None)
            if c is not None:
                c.close()
                thread_local.client = None

    layout = Group(
        overall_prog,
        Panel(work_prog, title="Active downloads (one row per worker)"),
    )
    with ThreadPoolExecutor(max_workers=w) as pool:
        futures = [pool.submit(worker_loop, i) for i in range(w)]
        with Live(layout, console=console, refresh_per_second=12):
            for f in futures:
                f.result()

    return tallies["ok"], tallies["skipped"], tallies["errors"]


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        description="Download all files from Apache-style directory index pages.",
    )
    p.add_argument(
        "-o",
        "--output",
        type=Path,
        default=Path("downloads"),
        help="Output root; URL path is mirrored beneath it (default: ./downloads)",
    )
    p.add_argument(
        "-w",
        "--workers",
        type=_positive_int,
        default=None,
        metavar="N",
        help=(
            "Number of parallel download threads "
            f"(default: {default_worker_count()} on this machine — logical CPUs, "
            "or cgroup limit with Python 3.13+)"
        ),
    )
    p.add_argument(
        "--timeout",
        type=float,
        default=120.0,
        help="Per-request timeout in seconds (default: 120)",
    )
    p.add_argument(
        "urls",
        nargs="*",
        type=_validate_directory_url,
        help="Directory listing URLs (if omitted, you are prompted interactively)",
    )
    return p


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    out_root: Path = args.output
    workers = args.workers if args.workers is not None else default_worker_count()

    if args.urls:
        urls = list(args.urls)
    else:
        urls = collect_urls_interactive()

    if not urls:
        console.print("[yellow]No URLs to process.[/]")
        return 1

    console.print(f"[dim]Output root:[/] {out_root.resolve()}")
    console.print(f"[dim]Listing URLs:[/] {len(urls)}")

    all_jobs: list[FileJob] = []
    with httpx.Client(timeout=args.timeout) as client:
        for listing_url in urls:
            console.print(f"[cyan]Fetching listing[/] {listing_url}")
            try:
                links = fetch_listing(listing_url, client=client)
            except Exception as e:
                console.print(f"[red]Could not fetch listing[/] {listing_url}: {e}")
                continue
            console.print(f"  [dim]{len(links)} file(s) found[/]")
            for link in links:
                try:
                    dest = mirror_path(out_root, link.url)
                except ValueError as e:
                    console.print(f"[yellow]Skip[/] {link.url}: {e}")
                    continue
                all_jobs.append(
                    FileJob(url=link.url, dest=dest, label=link.name)
                )

    if not all_jobs:
        console.print("[yellow]No file jobs to download.[/]")
        return 1

    console.print(
        f"[bold]Queued {len(all_jobs)} file(s)[/] with {workers} worker(s)."
    )
    ok, skipped, errors = run_downloads(
        all_jobs,
        workers=workers,
        timeout=args.timeout,
    )
    console.print(
        f"\n[bold]Done.[/] Downloaded: {ok}, skipped (already complete): {skipped}, errors: {errors}"
    )
    return 0 if errors == 0 else 2


if __name__ == "__main__":
    sys.exit(main())
