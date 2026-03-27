# myrient-dl

CLI tool to download all files linked from Apache-style HTML directory listings (for example [Myrient](https://myrient.erista.me/) index pages). It supports multiple directory URLs, concurrent downloads, and a live progress display (speed, percentage, active transfers).

## Install

Create a virtual environment (recommended on distributions with [PEP 668](https://peps.python.org/pep-0668/), e.g. Arch Linux):

```bash
cd /path/to/Myrient
python -m venv .venv
source .venv/bin/activate   # Windows: .venv\Scripts\activate
pip install -e .
```

Or with [uv](https://github.com/astral-sh/uv):

```bash
uv venv && uv pip install -e .
uv run myrient-dl --help
```

## Usage

Interactive mode (prompts for URLs until you decline more):

```bash
python -m myrient_dl
# or
myrient-dl
```

Non-interactive (URLs on the command line):

```bash
myrient-dl -o ~/downloads "https://example.com/files/some-folder/"
```

Options:

- `-o`, `--output` — output root directory (default: `./downloads`). Files are mirrored under this root using the URL path.
- `-w`, `--workers` — parallel download threads (default: number of logical CPUs, from `os.cpu_count()`, or on Python 3.13+ the process cgroup limit via `os.process_cpu_count()`; falls back to `8` if neither is available).
- Positional `URL` arguments — if any are given, interactive URL prompts are skipped.

## Layout

With `--output ./downloads`, a file at `https://host/files/a/b.zip` is saved as `./downloads/files/a/b.zip`.
