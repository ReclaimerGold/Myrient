# myrient-dl

`myrient-dl` is a CLI downloader for Apache-style HTML directory listings (like Myrient index pages).

It supports:
- Multiple directory URLs in one run
- Parallel downloads with automatic worker defaults
- Live progress display (active downloads, speed, completion)
- Mirrored output folders based on URL paths

## Requirements

- Python 3.10 or newer
- Internet access to target URLs

## Quick Start

### Linux / macOS (bash, zsh, etc.)

```bash
cd /path/to/Myrient
python -m venv .venv
source .venv/bin/activate
pip install -e .
python -m myrient_dl --help
```

### Windows PowerShell

```powershell
cd C:\path\to\Myrient
py -m venv .venv
.\.venv\Scripts\Activate.ps1
py -m pip install -e .
py -m myrient_dl --help
```

### Windows Command Prompt (cmd.exe)

```bat
cd C:\path\to\Myrient
py -m venv .venv
.\.venv\Scripts\activate.bat
py -m pip install -e .
py -m myrient_dl --help
```

## Run the Downloader

### Interactive mode

You will be prompted for URL(s):

```bash
python -m myrient_dl
```

### Non-interactive mode (pass URLs directly)

Linux/macOS:

```bash
python -m myrient_dl -o ./downloads \
  "https://myrient.erista.me/files/No-Intro/Nintendo%20-%20Nintendo%20DSi%20%28Decrypted%29/" \
  "https://myrient.erista.me/files/No-Intro/Nintendo%20-%20Nintendo%20DSi%20%28Encrypted%29/"
```

Windows PowerShell:

```powershell
py -m myrient_dl -o .\downloads `
  "https://myrient.erista.me/files/No-Intro/Nintendo%20-%20Nintendo%20DSi%20%28Decrypted%29/" `
  "https://myrient.erista.me/files/No-Intro/Nintendo%20-%20Nintendo%20DSi%20%28Encrypted%29/"
```

## Options

- `-o`, `--output`  
  Output root directory (default: `./downloads`).

- `-w`, `--workers`  
  Number of parallel download threads.  
  Default is auto-detected from available CPU count (`os.process_cpu_count()` when available, otherwise `os.cpu_count()`).

- `--timeout`  
  Per-request timeout in seconds (default: `120`).

- `urls`  
  Zero or more directory URLs. If omitted, interactive prompts are used.

## Output Layout

Files are mirrored from URL paths under your output root.

Example:
- URL: `https://host/files/a/b.zip`
- Output root: `./downloads`
- Saved to: `./downloads/files/a/b.zip`

## Notes

- Existing files may be skipped when the on-disk size matches the server's reported content length.
- Partial downloads are written as temporary `.part` files and renamed when complete.
- Default output `downloads/` is gitignored in this repo.

## Troubleshooting

- **`externally-managed-environment` on Linux:** use a virtual environment (`python -m venv .venv`) as shown above.
- **PowerShell script execution blocked:** run `Set-ExecutionPolicy -Scope Process Bypass` in the current shell, then activate the venv again.
- **Too many/few parallel downloads:** set `-w` manually (for example `-w 8`).
