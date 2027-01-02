#!/usr/bin/env python3
"""Cross-platform (Windows + Linux) launcher and updater UI for ois-patcher.

Uses only the Python standard library (tkinter, urllib, subprocess, threading)
and reuses ois_patcher.py's install detection, version parsing, and CLI actions.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from pathlib import Path

import ois_patcher

STEAM_APP_ID = "824070"
DEFAULT_REPO_SLUG = "Voidless7125/ois-patcher"
FORK_AUTO_LABEL = "Auto (current git remote)"
LAUNCHER_FORK_PRESETS = [
    FORK_AUTO_LABEL,
    "l33way/ois-patcher",
    "Voidless7125/ois-patcher",
]
HERE = Path(__file__).resolve().parent


def launcher_settings_path() -> Path:
    """Return the per-user JSON config path for launcher preferences (outside git)."""
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "ois-patcher" / "launcher.json"


def load_launcher_settings(path: Path | None = None) -> dict[str, object]:
    """Load saved fork/channel settings, returning safe defaults if missing."""
    target = path or launcher_settings_path()
    defaults: dict[str, object] = {
        "fork": FORK_AUTO_LABEL,
        "include_prereleases": True,
    }
    if not target.is_file():
        return defaults
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            defaults["fork"] = str(raw.get("fork") or FORK_AUTO_LABEL).strip() or FORK_AUTO_LABEL
            defaults["include_prereleases"] = bool(raw.get("include_prereleases", True))
    except (OSError, ValueError):
        pass
    return defaults


def save_launcher_settings(settings: dict[str, object], path: Path | None = None) -> Path:
    """Persist launcher fork/channel preferences as JSON."""
    target = path or launcher_settings_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")
    return target


def detect_git_branch(repo_dir: Path | None = None) -> str:
    """Return the current git branch name, or 'unknown' if unavailable."""
    base = repo_dir or HERE
    try:
        res = subprocess.run(
            ["git", "rev-parse", "--abbrev-ref", "HEAD"],
            cwd=str(base),
            capture_output=True,
            text=True,
            timeout=3,
            check=False,
        )
        if res.returncode == 0 and res.stdout.strip():
            return res.stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        pass
    return "unknown"


def resolve_effective_repo(selected_fork: str | None, detected_repo: str | None) -> str:
    """Resolve the active GitHub 'owner/repo' slug from user selection and git remote."""
    choice = (selected_fork or "").strip()
    if choice and choice != FORK_AUTO_LABEL:
        parsed = parse_github_repo(choice)
        if parsed:
            return parsed
        if re.fullmatch(r"[^/\s]+/[^/\s]+", choice):
            return choice
    return detected_repo or DEFAULT_REPO_SLUG


def parse_github_repo(url: str | None) -> str | None:
    """Extract 'owner/repo' from a GitHub HTTPS or SSH URL."""
    if not url:
        return None
    m = re.match(r"^(?:https?://github\.com/|git@github\.com:)([^/]+/[^/]+?)(?:\.git)?/?$", url.strip())
    return m.group(1) if m else None


def compare_versions(installed: str | None, latest: str | None) -> int | None:
    """Compare two version strings using ois_patcher.parse_version.

    Returns -1 if installed < latest (update available), 0 if equal,
    1 if installed > latest, or None if either version cannot be parsed.
    """
    norm_a = installed.lstrip("vV") if installed else installed
    norm_b = latest.lstrip("vV") if latest else latest
    a = ois_patcher.parse_version(norm_a)
    b = ois_patcher.parse_version(norm_b)
    if a is None or b is None:
        return None
    if a < b:
        return -1
    if a > b:
        return 1
    return 0


def resolve_default_game_dir() -> Path | None:
    """Find the most likely Objects in Space install directory."""
    parent = HERE.parent
    if (parent / "ois.exe").is_file() or (parent / "ois.exe.original-backup").is_file():
        return parent
    found = ois_patcher.find_game_dirs()
    return found[0][0] if found else None


def detect_install_status(game_dir: Path) -> dict[str, object]:
    """Inspect ois.exe, ois_server.exe, backup, and oisbugfix mod state."""
    client_exe = game_dir / "ois.exe"
    server_exe = game_dir / "ois_server.exe"
    backup_exe = ois_patcher.backup_path_for(client_exe)
    mod_info = game_dir / "ObjectsInSpace" / "mods" / "oisbugfix" / "modinfo.txt"

    client_status = ois_patcher.inspect_exe(client_exe)
    server_status = ois_patcher.inspect_exe(server_exe)

    return {
        "game_dir": str(game_dir),
        "valid_dir": client_exe.is_file() or backup_exe.is_file(),
        "client_state": client_status.state,
        "client_version": client_status.version,
        "server_state": server_status.state,
        "server_version": server_status.version,
        "backup_exists": backup_exe.is_file(),
        "mod_installed": mod_info.is_file(),
    }


def fetch_latest_release(
    repo_slug: str = DEFAULT_REPO_SLUG,
    timeout: float = 6.0,
    include_prereleases: bool = False,
) -> dict[str, str]:
    """Fetch latest release metadata from GitHub Releases API."""
    api_url = (
        f"https://api.github.com/repos/{repo_slug}/releases?per_page=20"
        if include_prereleases
        else f"https://api.github.com/repos/{repo_slug}/releases/latest"
    )
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"ois-patcher-launcher/{ois_patcher.PATCHER_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = json.loads(resp.read().decode("utf-8"))
    if include_prereleases:
        if not isinstance(raw, list):
            raise ValueError("Unexpected GitHub releases list payload")
        candidates = [item for item in raw if isinstance(item, dict) and not item.get("draft")]
        if not candidates:
            raise ValueError(f"No releases found for {repo_slug}")
        payload = candidates[0]
    else:
        payload = raw
    return {
        "tag_name": str(payload.get("tag_name") or ""),
        "name": str(payload.get("name") or payload.get("tag_name") or ""),
        "body": str(payload.get("body") or ""),
        "html_url": str(payload.get("html_url") or f"https://github.com/{repo_slug}/releases"),
        "published_at": str(payload.get("published_at") or ""),
        "prerelease": "true" if payload.get("prerelease") else "false",
    }


def parse_cli_args(argv: list[str] | None = None) -> tuple[bool, list[str] | None]:
    """Parse launcher CLI flags (--from-game, --steam-cmd <cmd...>)."""
    args = list(sys.argv[1:] if argv is None else argv)
    from_game = False
    steam_cmd: list[str] | None = None
    idx = 0
    while idx < len(args):
        arg = args[idx]
        if arg == "--from-game":
            from_game = True
            idx += 1
        elif arg == "--steam-cmd":
            rest = args[idx + 1:]
            steam_cmd = rest if rest else None
            break
        else:
            idx += 1
    return from_game, steam_cmd


def format_steam_launch_option(launcher_dir: Path | None = None, system: str | None = None) -> str:
    """Return the Steam Launch Options string to wrap %command% with ois_launcher."""
    base = launcher_dir or HERE
    os_name = system or platform.system()
    script = base / ("launch_patcher_windows.bat" if os_name == "Windows" else "launch_patcher_linux.sh")
    return f'"{script}" %command%'


def create_desktop_shortcut(desktop_dir: Path | None = None, system: str | None = None) -> Path:
    """Create a desktop shortcut to launch ois_launcher.py cleanly on Linux or Windows."""
    os_name = system or platform.system()
    dest_dir = desktop_dir or (Path.home() / "Desktop")
    dest_dir.mkdir(parents=True, exist_ok=True)
    if os_name == "Windows":
        shortcut = dest_dir / "Objects in Space Launcher.bat"
        shortcut.write_text(f'@echo off\r\ncall "{HERE / "launch_patcher_windows.bat"}"\r\n', encoding="utf-8")
        return shortcut
    shortcut = dest_dir / "ois-patcher-launcher.desktop"
    content = (
        "[Desktop Entry]\n"
        "Type=Application\n"
        "Name=Objects in Space Launcher\n"
        "Comment=Launch Objects in Space with ois-patcher\n"
        f"Exec=\"{HERE / 'launch_patcher_linux.sh'}\"\n"
        f"Path={HERE}\n"
        "Terminal=false\n"
        "Categories=Game;\n"
    )
    shortcut.write_text(content, encoding="utf-8")
    shortcut.chmod(0o755)
    return shortcut


def launch_game_command(
    game_dir: Path,
    system: str | None = None,
    steam_cmd: list[str] | None = None,
) -> tuple[list[str], Path]:
    """Build the OS-appropriate command to launch Objects in Space."""
    if steam_cmd:
        return list(steam_cmd), game_dir
    os_name = system or platform.system()
    exe = game_dir / "ois.exe"
    if os_name == "Windows":
        return [str(exe)], game_dir

    # On Linux, prefer Steam URI when installed inside a Steam library so Proton handles it cleanly.
    if any(part.lower() == "steamapps" for part in game_dir.parts):
        return ["xdg-open", f"steam://rungameid/{STEAM_APP_ID}"], game_dir
    return ["wine", str(exe)], game_dir


COMMON_RESOLUTIONS = [
    "1280x720",
    "1280x800",
    "1366x768",
    "1600x900",
    "1920x1080",
    "1920x1200",
    "2560x1440",
    "2560x1600",
    "3440x1440",
    "3840x2160",
]


def resolution_exceeds_screen(res: str, screen_w: int, screen_h: int) -> bool:
    """Return True if a 'WxH' resolution string is larger than the given screen size."""
    parts = res.strip().lower().split("x")
    if len(parts) != 2 or not all(p.isdigit() and int(p) > 0 for p in parts):
        return False
    w, h = int(parts[0]), int(parts[1])
    return screen_w > 0 and screen_h > 0 and (w > screen_w or h > screen_h)


def resolve_cfg_path(game_dir: Path) -> Path:
    """Return the path to ObjectsInSpace/objectsinspace.cfg inside a game directory."""
    return game_dir / "ObjectsInSpace" / "objectsinspace.cfg"


def detect_crash_in_log(text: str) -> bool:
    """Return True if newly logged game output indicates a crash."""
    lower = text.lower()
    return (
        "[crash]:" in lower
        or "game crash" in lower
        or "exception_" in lower
        or "symgetsymfromaddr64" in lower
    )


def build_crash_issue_url(repo_slug: str, excerpt: str, version: str | None = None) -> str:
    """Build a pre-filled GitHub new-issue URL for a detected game crash."""
    ver = version or ois_patcher.PATCHER_VERSION
    title = f"[Crash]: Game crashed on ois-patcher v{ver}"
    trimmed = excerpt.strip()[-2400:]
    body = (
        f"**ois-patcher version:** v{ver}\n"
        f"**OS:** {platform.system()} {platform.release()}\n\n"
        "### DebugLog_Game.txt excerpt\n"
        "```\n"
        f"{trimmed}\n"
        "```\n"
    )
    params = urllib.parse.urlencode({"title": title, "body": body})
    return f"https://github.com/{repo_slug}/issues/new?{params}"


def read_game_config(cfg_path: Path) -> tuple[list[tuple[str, str]], dict[str, str]]:
    """Read key=value entries from objectsinspace.cfg, preserving order."""
    entries: list[tuple[str, str]] = []
    values: dict[str, str] = {}
    if not cfg_path.is_file():
        return entries, values
    for raw in cfg_path.read_text(encoding="utf-8", errors="replace").splitlines():
        line = raw.strip()
        if not line or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip()
        entries.append((key, val))
        values[key] = val
    return entries, values


def write_game_config(cfg_path: Path, updates: dict[str, str]) -> Path:
    """Update objectsinspace.cfg in place while preserving existing keys and CRLF endings."""
    entries, _ = read_game_config(cfg_path)
    remaining = dict(updates)
    out_lines: list[str] = []
    seen: set[str] = set()
    for key, val in entries:
        if key in seen:
            continue
        seen.add(key)
        if key in remaining:
            out_lines.append(f"{key}={remaining.pop(key)}")
        else:
            out_lines.append(f"{key}={val}")
    for key, val in remaining.items():
        if key not in seen:
            out_lines.append(f"{key}={val}")
    cfg_path.parent.mkdir(parents=True, exist_ok=True)
    cfg_path.write_bytes(("\r\n".join(out_lines) + "\r\n").encode("utf-8"))
    return cfg_path


# ---------------------------------------------------------------------------
# Custom music playlist helpers (assets/music.txt + MP3 / YouTube import)
# ---------------------------------------------------------------------------

def slugify_filename(text: str) -> str:
    """Turn a track title/artist into a safe lowercase ASCII filename stem."""
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return (cleaned[:80] or "custom_track")


def parse_music_txt(path: Path) -> list[dict[str, str]]:
    """Parse `begin track ... end track` entries from assets/music.txt."""
    if not path.is_file():
        return []
    tracks: list[dict[str, str]] = []
    text = path.read_text(encoding="utf-8", errors="replace")
    for block in re.findall(r"(?is)begin\s+track\s*(.*?)end\s+track", text):
        entry: dict[str, str] = {"file": "", "artist": "", "name": ""}
        for key in ("file", "artist", "name"):
            m = re.search(rf"(?im)^\s*{key}\s*=\s*(.+?)\s*$", block)
            if m:
                entry[key] = m.group(1)
        if entry["file"]:
            tracks.append(entry)
    return tracks


def format_music_track(filename: str, artist: str, name: str) -> str:
    """Format a single `begin track` block, guaranteeing a .mp3 extension."""
    fname = filename.strip()
    if not fname.lower().endswith(".mp3"):
        fname += ".mp3"
    return (
        "begin track\n"
        f"    file={fname}\n"
        f"    artist={artist.strip() or 'Unknown Artist'}\n"
        f"    name={name.strip() or Path(fname).stem}\n"
        "end track\n"
    )


def add_music_track(game_dir: Path, filename: str, artist: str, name: str) -> bool:
    """Append a track to assets/music.txt (backing up once to oisbugfix_music.txt.bak).
    Returns True if added, False if a track with that filename already exists."""
    music_path = game_dir / "assets" / "music.txt"
    backup_path = game_dir / "oisbugfix_music.txt.bak"
    if not music_path.is_file():
        music_path.parent.mkdir(parents=True, exist_ok=True)
        music_path.write_text("", encoding="utf-8")
    elif not backup_path.is_file():
        shutil.copy2(music_path, backup_path)

    fname = filename.strip()
    if not fname.lower().endswith(".mp3"):
        fname += ".mp3"
    existing = parse_music_txt(music_path)
    if any(t["file"].lower() == fname.lower() for t in existing):
        return False

    cur = music_path.read_text(encoding="utf-8", errors="replace")
    sep = "\n\n" if cur.strip() and not cur.endswith("\n\n") else ("\n" if cur.strip() and not cur.endswith("\n") else "")
    music_path.write_text(cur + sep + format_music_track(fname, artist, name), encoding="utf-8")
    return True


def remove_music_track(game_dir: Path, filename: str) -> bool:
    """Remove the matching `begin track` block from assets/music.txt (leaves MP3 on disk)."""
    music_path = game_dir / "assets" / "music.txt"
    if not music_path.is_file():
        return False
    text = music_path.read_text(encoding="utf-8", errors="replace")
    removed = False

    def _drop(m: re.Match[str]) -> str:
        nonlocal removed
        fm = re.search(r"(?im)^\s*file\s*=\s*(.+?)\s*$", m.group(0))
        if fm and fm.group(1).strip().lower() == filename.strip().lower():
            removed = True
            return ""
        return m.group(0)

    new_text = re.sub(r"(?is)begin\s+track\s*.*?end\s+track\s*", _drop, text)
    if removed:
        music_path.write_text(new_text.strip() + "\n" if new_text.strip() else "", encoding="utf-8")
    return removed


def find_yt_dlp() -> str | None:
    """Return path to yt-dlp executable if available."""
    return shutil.which("yt-dlp")


def is_spotify_url(url: str) -> bool:
    """Return whether a URL points to Spotify or one of its subdomains."""
    candidate = url.strip()
    if not candidate:
        return False
    try:
        parsed = urllib.parse.urlsplit(candidate)
        if not parsed.netloc:
            parsed = urllib.parse.urlsplit(f"//{candidate}")
        hostname = parsed.hostname
    except ValueError:
        return False
    return bool(hostname and (hostname == "spotify.com" or hostname.endswith(".spotify.com")))


def download_youtube_mp3(
    url: str,
    game_dir: Path,
    artist_override: str = "",
    name_override: str = "",
) -> list[tuple[str, str, str]]:
    """Download audio from a YouTube URL as MP3 into assets/ and add to music.txt.
    Returns list of (filename, artist, name) tuples added."""
    yt_dlp = find_yt_dlp()
    if not yt_dlp:
        raise RuntimeError(
            "yt-dlp is not installed. Install it (e.g. `pip install yt-dlp` or your package manager) "
            "along with ffmpeg, or use 'Add Local MP3...' instead."
        )
    if not shutil.which("ffmpeg"):
        raise RuntimeError(
            "ffmpeg is required to convert YouTube audio to MP3. Please install ffmpeg and try again."
        )

    assets_dir = game_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)

    meta_proc = subprocess.run(
        [yt_dlp, "--dump-json", "--no-warnings", "--ignore-errors", url],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    if meta_proc.returncode != 0 and not meta_proc.stdout.strip():
        raise RuntimeError((meta_proc.stderr or meta_proc.stdout or "Failed to fetch YouTube info").strip())

    added: list[tuple[str, str, str]] = []
    for line in meta_proc.stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        info = json.loads(line)
        vid_url = info.get("webpage_url") or url
        title = (info.get("title") or "Unknown Track").strip()
        uploader = (info.get("artist") or info.get("uploader") or info.get("channel") or "Unknown Artist").strip()
        track_name = name_override.strip() or title
        track_artist = artist_override.strip() or uploader
        fname = f"{slugify_filename(track_artist)}_-_{slugify_filename(track_name)}.mp3"
        out_tmpl = str(assets_dir / Path(fname).stem) + ".%(ext)s"

        dl_proc = subprocess.run(
            [
                yt_dlp,
                "--no-playlist",
                "-x",
                "--audio-format", "mp3",
                "--audio-quality", "0",
                "-o", out_tmpl,
                vid_url,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
        if dl_proc.returncode != 0:
            raise RuntimeError((dl_proc.stderr or dl_proc.stdout or f"Failed to download {title}").strip())
        if not (assets_dir / fname).is_file():
            raise RuntimeError(f"Expected MP3 was not created: {fname}")

        add_music_track(game_dir, fname, track_artist, track_name)
        added.append((fname, track_artist, track_name))
    if not added:
        raise RuntimeError("No downloadable tracks found at that URL.")
    return added


def load_changelog_text(max_chars: int = 36000) -> str:
    """Read local CHANGELOG.md for display in the Release Notes tab."""
    changelog = HERE / "CHANGELOG.md"
    if not changelog.is_file():
        return "CHANGELOG.md not found."
    text = changelog.read_text(encoding="utf-8", errors="replace")
    if len(text) > max_chars:
        return text[:max_chars] + "\n\n... (truncated; see CHANGELOG.md for full history)"
    return text


_INLINE_MD_RE = re.compile(r"(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def parse_inline_markdown(line: str) -> list[tuple[str, str, str | None]]:
    """Split a markdown line into (kind, text, url) tokens.

    kind is one of 'text', 'bold', 'code', 'link'.
    """
    tokens: list[tuple[str, str, str | None]] = []
    pos = 0
    for m in _INLINE_MD_RE.finditer(line):
        if m.start() > pos:
            tokens.append(("text", line[pos:m.start()], None))
        tok = m.group(0)
        if tok.startswith("**"):
            tokens.append(("bold", tok[2:-2], None))
        elif tok.startswith("`"):
            tokens.append(("code", tok[1:-1], None))
        else:
            inner = tok[1:-1]
            sep = inner.find("](")
            label, url = inner[:sep], inner[sep + 2:]
            tokens.append(("link", label, url))
        pos = m.end()
    if pos < len(line):
        tokens.append(("text", line[pos:], None))
    return tokens


def render_markdown_to_text(widget, md_text: str, link_counter: list[int] | None = None) -> None:
    """Render Markdown cleanly into a tkinter.Text widget (VS Code preview style)."""
    counter = link_counter if link_counter is not None else [0]
    widget.configure(state="normal")
    widget.delete("1.0", "end")

    def insert_inline(text: str, base_tags: tuple[str, ...] = ()) -> None:
        for kind, span, url in parse_inline_markdown(text):
            if kind == "text":
                widget.insert("end", span, base_tags)
            elif kind == "bold":
                widget.insert("end", span, (*base_tags, "md_bold"))
            elif kind == "code":
                widget.insert("end", f" {span} ", (*base_tags, "md_code"))
            elif kind == "link" and url:
                counter[0] += 1
                tag = f"md_link_{counter[0]}"
                widget.tag_configure(tag, foreground="#60a5fa", underline=False)
                widget.tag_bind(tag, "<Button-1>", lambda _e, u=url: webbrowser.open(u))
                widget.tag_bind(tag, "<Enter>", lambda _e, t=tag: (
                    widget.configure(cursor="hand2"),
                    widget.tag_configure(t, underline=True),
                ))
                widget.tag_bind(tag, "<Leave>", lambda _e, t=tag: (
                    widget.configure(cursor=""),
                    widget.tag_configure(t, underline=False),
                ))
                widget.insert("end", span, (*base_tags, tag))

    for raw_line in md_text.splitlines():
        stripped = raw_line.strip()
        if stripped in ("---", "***", "___"):
            widget.insert("end", "─" * 78 + "\n", ("md_hr",))
            continue
        if raw_line.startswith("### "):
            insert_inline(raw_line[4:], ("md_h3",))
            widget.insert("end", "\n", ("md_h3",))
            continue
        if raw_line.startswith("## "):
            insert_inline(raw_line[3:], ("md_h2",))
            widget.insert("end", "\n", ("md_h2",))
            continue
        if raw_line.startswith("# "):
            insert_inline(raw_line[2:], ("md_h1",))
            widget.insert("end", "\n", ("md_h1",))
            widget.insert("end", "─" * 78 + "\n", ("md_hr",))
            continue
        m_list = re.match(r"^(\s*)[-*]\s+(.*)$", raw_line)
        if m_list:
            indent = len(m_list.group(1))
            if indent >= 2:
                widget.insert("end", "      ◦  ", ("md_bullet_sub",))
                insert_inline(m_list.group(2), ("md_li_sub",))
            else:
                widget.insert("end", "  •  ", ("md_bullet",))
                insert_inline(m_list.group(2), ("md_li",))
            widget.insert("end", "\n")
            continue
        insert_inline(raw_line, ("md_body",))
        widget.insert("end", "\n")

    widget.configure(state="disabled")


def run_gui(from_game: bool = False, steam_cmd: list[str] | None = None) -> int:
    """Launch the tkinter GUI."""
    import tkinter as tk
    import tkinter.font as tkfont
    from tkinter import filedialog, messagebox, ttk

    BG = "#11161d"
    CARD = "#19212e"
    CARD_BORDER = "#283548"
    BORDER = "#2b384d"
    BTN_BG = "#253247"
    BTN_HOVER = "#32435e"
    BTN_PRESS = "#1d2838"
    PRIMARY_BG = "#0284c7"
    PRIMARY_HOVER = "#0ea5e9"
    PRIMARY_PRESS = "#0369a1"
    FG = "#e2e8f0"
    MUTED = "#94a3b8"
    ACCENT = "#38bdf8"
    OK = "#4ade80"
    WARN = "#fbbf24"
    ERR = "#f87171"

    class RoundedButton(tk.Canvas):
        """Canvas-drawn rounded pill button with hover, press, and disabled states."""

        def __init__(
            self,
            parent: tk.Misc,
            text: str,
            command,
            *,
            primary: bool = False,
            bg_parent: str = BG,
            padx: int = 14,
            height: int = 32,
            radius: int = 8,
            width: int | None = None,
        ) -> None:
            font = tkfont.nametofont("TkDefaultFont")
            bold_font = tkfont.Font(
                family=font.cget("family"),
                size=font.cget("size"),
                weight="bold" if primary else "normal",
            )
            text_w = bold_font.measure(text)
            btn_w = max(width or 0, text_w + padx * 2, 76)
            super().__init__(
                parent,
                width=btn_w,
                height=height,
                bg=bg_parent,
                highlightthickness=0,
                bd=0,
                cursor="hand2",
            )
            self._text = text
            self._command = command
            self._primary = primary
            self._accent: str | None = None
            self._font = bold_font
            self._radius = radius
            self._state = "normal"
            self._hovered = False
            self._pressed = False

            self.bind("<Configure>", lambda _e: self._redraw())
            self.bind("<Enter>", self._on_enter)
            self.bind("<Leave>", self._on_leave)
            self.bind("<ButtonPress-1>", self._on_press)
            self.bind("<ButtonRelease-1>", self._on_release)
            self._redraw()

        def set_primary(self, primary: bool) -> None:
            self._primary = primary
            self._font.configure(weight="bold" if primary else "normal")
            self._redraw()

        def set_accent(self, accent: str | None) -> None:
            """Set optional accent style ('warn' for out-of-date update button)."""
            self._accent = accent
            self._font.configure(weight="bold" if (self._primary or accent) else "normal")
            self._redraw()

        def configure(self, cnf=None, **kw):  # type: ignore[override]
            if "state" in kw:
                self._state = str(kw.pop("state"))
                super().configure(cursor="" if self._state == "disabled" else "hand2")
                self._redraw()
            if cnf or kw:
                return super().configure(cnf, **kw)
            return None

        config = configure

        def _palette(self) -> tuple[str, str, str]:
            if self._state == "disabled":
                return ("#1e2736", "#263244", "#64748b")
            if self._accent == "warn":
                if self._pressed:
                    return ("#b45309", "#fbbf24", "#ffffff")
                if self._hovered:
                    return ("#f59e0b", "#fde68a", "#0f172a")
                return ("#d97706", "#fbbf24", "#ffffff")
            if self._primary:
                if self._pressed:
                    return (PRIMARY_PRESS, "#38bdf8", "#ffffff")
                if self._hovered:
                    return (PRIMARY_HOVER, "#7dd3fc", "#ffffff")
                return (PRIMARY_BG, "#38bdf8", "#ffffff")
            if self._pressed:
                return (BTN_PRESS, "#475569", FG)
            if self._hovered:
                return (BTN_HOVER, "#4b6182", "#f8fafc")
            return (BTN_BG, "#35455e", FG)

        def _draw_rounded_rect(self, x1: int, y1: int, x2: int, y2: int, r: int, fill: str, outline: str) -> None:
            r = min(r, (x2 - x1) // 2, (y2 - y1) // 2)
            pts = [
                x1 + r, y1,
                x2 - r, y1,
                x2, y1,
                x2, y1 + r,
                x2, y2 - r,
                x2, y2,
                x2 - r, y2,
                x1 + r, y2,
                x1, y2,
                x1, y2 - r,
                x1, y1 + r,
                x1, y1,
            ]
            self.create_polygon(pts, smooth=True, splinesteps=16, fill=fill, outline=outline, width=1)

        def _redraw(self) -> None:
            self.delete("all")
            w = max(int(self.winfo_width()), int(self["width"]))
            h = max(int(self.winfo_height()), int(self["height"]))
            fill, outline, fg = self._palette()
            self._draw_rounded_rect(1, 1, w - 2, h - 2, self._radius, fill=fill, outline=outline)
            self.create_text(w // 2, h // 2, text=self._text, fill=fg, font=self._font)

        def _on_enter(self, _e) -> None:
            if self._state != "disabled":
                self._hovered = True
                self._redraw()

        def _on_leave(self, _e) -> None:
            self._hovered = False
            self._pressed = False
            self._redraw()

        def _on_press(self, _e) -> None:
            if self._state != "disabled":
                self._pressed = True
                self._redraw()

        def _on_release(self, event) -> None:
            was_pressed = self._pressed
            self._pressed = False
            self._redraw()
            if was_pressed and self._state != "disabled":
                if 0 <= event.x <= self.winfo_width() and 0 <= event.y <= self.winfo_height():
                    self._command()

    class LauncherApp:
        def __init__(self, root: tk.Tk, from_game: bool = False, steam_cmd: list[str] | None = None) -> None:
            self.root = root
            self.from_game = from_game
            self.steam_cmd = list(steam_cmd) if steam_cmd else None
            self.root.title(f"Objects in Space — ois-patcher v{ois_patcher.PATCHER_VERSION}")
            self.root.geometry("1000x710")
            self.root.minsize(880, 620)
            self.root.configure(bg=BG)

            repo_url = ois_patcher._detect_repo_url(HERE)
            self.detected_repo = parse_github_repo(repo_url)
            self.detected_branch = detect_git_branch(HERE)
            self.launcher_settings = load_launcher_settings()
            self.fork_var = tk.StringVar(value=str(self.launcher_settings["fork"]))
            self.include_prerelease_var = tk.BooleanVar(value=bool(self.launcher_settings["include_prereleases"]))
            self.repo_slug = resolve_effective_repo(self.fork_var.get(), self.detected_repo)
            self.release_url = f"https://github.com/{self.repo_slug}/releases"
            self.busy = False

            default_dir = resolve_default_game_dir()
            self.game_dir_var = tk.StringVar(value=str(default_dir) if default_dir else "")
            self.latest_var = tk.StringVar(value="Checking GitHub releases...")
            self.client_var = tk.StringVar(value="-")
            self.server_var = tk.StringVar(value="-")
            self.mod_var = tk.StringVar(value="-")
            self.backup_var = tk.StringVar(value="-")

            self._configure_styles()
            self._build_ui()
            self.refresh_status()
            self.check_updates_async()

        def _configure_styles(self) -> None:
            style = ttk.Style(self.root)
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
            style.configure("TFrame", background=BG)
            style.configure("Card.TFrame", background=CARD, relief="flat")
            style.configure("TLabel", background=BG, foreground=FG, font=("TkDefaultFont", 10))
            style.configure("Card.TLabel", background=CARD, foreground=FG, font=("TkDefaultFont", 10))
            style.configure("Muted.TLabel", background=CARD, foreground=MUTED, font=("TkDefaultFont", 9))
            style.configure("Title.TLabel", background=BG, foreground=FG, font=("TkDefaultFont", 15, "bold"))
            style.configure(
                "TNotebook",
                background=BG,
                borderwidth=1,
                bordercolor=CARD_BORDER,
                lightcolor=CARD_BORDER,
                darkcolor=CARD_BORDER,
            )
            style.configure(
                "TNotebook.Tab",
                background=CARD,
                foreground=MUTED,
                padding=(14, 7),
                bordercolor=CARD_BORDER,
                lightcolor=CARD_BORDER,
                focuscolor=CARD,
            )
            style.map(
                "TNotebook.Tab",
                background=[("selected", BTN_BG), ("active", "#222c3d")],
                foreground=[("selected", "#f8fafc"), ("active", FG)],
            )
            style.configure(
                "Vertical.TScrollbar",
                background=BTN_BG,
                troughcolor="#0d1117",
                bordercolor="#0d1117",
                arrowcolor=MUTED,
                gripcount=0,
            )
            style.map("Vertical.TScrollbar", background=[("active", BTN_HOVER)])

        def _build_ui(self) -> None:
            outer = ttk.Frame(self.root, padding=14)
            outer.pack(fill="both", expand=True)

            # Header
            header = ttk.Frame(outer)
            header.pack(fill="x", pady=(0, 10))
            ttk.Label(header, text="Objects in Space — Patcher Launcher", style="Title.TLabel").pack(side="left")

            badges = ttk.Frame(header)
            badges.pack(side="right", padx=(12, 0))
            ttk.Label(
                badges,
                text=f"Currently downloaded: v{ois_patcher.PATCHER_VERSION}",
                foreground=ACCENT,
                font=("TkDefaultFont", 10, "bold"),
            ).pack(anchor="e")
            self.latest_label = ttk.Label(
                badges,
                textvariable=self.latest_var,
                foreground=MUTED,
                font=("TkDefaultFont", 9),
                wraplength=420,
                justify="right",
            )
            self.latest_label.pack(anchor="e")

            # Game directory bar
            dir_card = tk.Frame(outer, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1, padx=10, pady=8)
            dir_card.pack(fill="x", pady=(0, 10))
            ttk.Label(dir_card, text="Game Directory:", style="Card.TLabel").pack(side="left", padx=(0, 8))
            entry = tk.Entry(
                dir_card,
                textvariable=self.game_dir_var,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            )
            entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=5)
            RoundedButton(dir_card, text="Browse...", command=self._browse_dir, bg_parent=CARD, height=30).pack(side="left", padx=(0, 6))
            RoundedButton(dir_card, text="Refresh", command=self.refresh_status, bg_parent=CARD, height=30).pack(side="left")

            # Action bar
            actions = ttk.Frame(outer)
            actions.pack(fill="x", pady=(0, 10))
            self.launch_btn = RoundedButton(actions, text="Launch Game", command=self._launch_game, primary=True, bg_parent=BG)
            if not self.from_game:
                self.launch_btn.pack(side="left", padx=(0, 8))
            self.patch_btn = RoundedButton(actions, text="Apply / Update Patch", command=self._apply_patch, bg_parent=BG)
            self.patch_btn.pack(side="left", padx=(0, 8))
            self.restore_btn = RoundedButton(actions, text="Restore Vanilla", command=self._restore_vanilla, bg_parent=BG)
            self.restore_btn.pack(side="left", padx=(0, 8))
            self.update_btn = RoundedButton(actions, text="Check for Updates", command=self.check_updates_async, bg_parent=BG)
            self.update_btn.pack(side="right")
            self.release_btn = RoundedButton(actions, text="Open Release Page", command=self._open_release_page, bg_parent=BG)
            self.release_btn.pack(side="right", padx=(0, 8))

            # Modern segmented pill tab bar + content host
            tab_bar_wrap = tk.Frame(outer, bg=BG)
            tab_bar_wrap.pack(fill="x", pady=(2, 10))
            tab_bar = tk.Frame(tab_bar_wrap, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1, padx=4, pady=4)
            tab_bar.pack(side="left")

            tab_host = ttk.Frame(outer)
            tab_host.pack(fill="both", expand=True)

            overview_tab = ttk.Frame(tab_host)
            settings_tab = ttk.Frame(tab_host)
            music_tab = ttk.Frame(tab_host)
            launcher_tab = ttk.Frame(tab_host)
            notes_tab = ttk.Frame(tab_host)
            self._tab_frames = {
                "overview": overview_tab,
                "settings": settings_tab,
                "music": music_tab,
                "launcher": launcher_tab,
                "notes": notes_tab,
            }
            self._tab_buttons: dict[str, RoundedButton] = {}

            for key, label in (
                ("overview", "Overview & Log"),
                ("settings", "Game Settings"),
                ("music", "Music"),
                ("launcher", "Launcher Settings"),
                ("notes", "Release Notes"),
            ):
                btn = RoundedButton(
                    tab_bar,
                    text=label,
                    command=lambda k=key: self._select_tab(k),
                    bg_parent=CARD,
                    padx=16,
                    height=30,
                    radius=7,
                )
                btn.pack(side="left", padx=2)
                self._tab_buttons[key] = btn

            self._select_tab("notes" if self.from_game else "overview")

            self._build_settings_tab(settings_tab)
            self._build_music_tab(music_tab)
            self._build_launcher_settings_tab(launcher_tab)

            # Status grid
            status_card = tk.Frame(overview_tab, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1, padx=12, pady=10)
            status_card.pack(fill="x", pady=(0, 10))
            rows = [
                ("Client (ois.exe):", self.client_var),
                ("Server (ois_server.exe):", self.server_var),
                ("Bugfix Mod (oisbugfix):", self.mod_var),
                ("Vanilla Backup:", self.backup_var),
            ]
            for idx, (label, var) in enumerate(rows):
                ttk.Label(status_card, text=label, style="Muted.TLabel").grid(row=idx, column=0, sticky="w", padx=(0, 16), pady=2)
                ttk.Label(status_card, textvariable=var, style="Card.TLabel", wraplength=430, justify="left").grid(row=idx, column=1, sticky="w", pady=2)

            shortcut_bar = tk.Frame(status_card, bg=CARD)
            shortcut_bar.grid(row=0, column=2, rowspan=4, sticky="e", padx=(16, 0))
            status_card.columnconfigure(1, weight=1)
            RoundedButton(shortcut_bar, text="Copy Steam Launch Option", command=self._copy_steam_option, bg_parent=CARD, width=240, height=30).pack(fill="x", pady=(0, 6))
            RoundedButton(shortcut_bar, text="Create Desktop Shortcut", command=self._create_shortcut, bg_parent=CARD, width=240, height=30).pack(fill="x", pady=(0, 6))
            RoundedButton(shortcut_bar, text="Open Save Editor", command=self._open_save_editor, bg_parent=CARD, width=240, height=30).pack(fill="x")

            # Live log search bar + view
            log_search_bar = tk.Frame(overview_tab, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1, padx=8, pady=5)
            log_search_bar.pack(fill="x", pady=(0, 6))
            ttk.Label(log_search_bar, text="Search log:", style="Muted.TLabel").pack(side="left", padx=(0, 8))
            self.log_search_var = tk.StringVar(value="")
            self.log_search_entry = tk.Entry(
                log_search_bar,
                textvariable=self.log_search_var,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            )
            self.log_search_entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=3)
            self.log_search_entry.bind("<Return>", lambda _e: self._search_log(step=1))
            self.log_search_entry.bind("<Shift-Return>", lambda _e: self._search_log(step=-1))
            self.log_search_count_var = tk.StringVar(value="")
            ttk.Label(log_search_bar, textvariable=self.log_search_count_var, style="Muted.TLabel").pack(side="left", padx=(0, 8))
            RoundedButton(log_search_bar, text="Prev", command=lambda: self._search_log(step=-1), bg_parent=CARD, height=26, padx=10).pack(side="left", padx=(0, 4))
            RoundedButton(log_search_bar, text="Next", command=lambda: self._search_log(step=1), bg_parent=CARD, height=26, padx=10).pack(side="left", padx=(0, 4))
            RoundedButton(log_search_bar, text="Clear", command=self._clear_log_search, bg_parent=CARD, height=26, padx=10).pack(side="left")
            self._log_matches: list[tuple[str, str]] = []
            self._log_match_idx: int = -1
            self.root.bind("<Control-f>", self._focus_log_search)

            log_frame = tk.Frame(overview_tab, bg="#0d1117", highlightbackground=CARD_BORDER, highlightthickness=1)
            log_frame.pack(fill="both", expand=True)
            log_scroll = ttk.Scrollbar(log_frame, orient="vertical")
            log_scroll.pack(side="right", fill="y")
            self.log_text = tk.Text(
                log_frame,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                font=("TkFixedFont", 9),
                wrap="word",
                padx=10,
                pady=8,
                yscrollcommand=log_scroll.set,
                state="disabled",
            )
            self.log_text.tag_configure("search_hit", background="#3b4b1f", foreground="#f8fafc")
            self.log_text.tag_configure("search_current", background="#ca8a04", foreground="#0d1117")
            log_scroll.configure(command=self.log_text.yview)
            self.log_text.pack(side="left", fill="both", expand=True)

            # Release notes view (VS Code-style Markdown preview)
            notes_frame = tk.Frame(notes_tab, bg="#181a1f", highlightbackground=CARD_BORDER, highlightthickness=1)
            notes_frame.pack(fill="both", expand=True)
            notes_scroll = ttk.Scrollbar(notes_frame, orient="vertical")
            notes_scroll.pack(side="right", fill="y")
            self.notes_text = tk.Text(
                notes_frame,
                bg="#181a1f",
                fg="#d4d4d8",
                relief="flat",
                font=("TkDefaultFont", 10),
                wrap="word",
                padx=18,
                pady=14,
                spacing1=2,
                spacing3=3,
                yscrollcommand=notes_scroll.set,
            )
            notes_scroll.configure(command=self.notes_text.yview)
            self.notes_text.pack(side="left", fill="both", expand=True)
            self._configure_markdown_tags()
            render_markdown_to_text(self.notes_text, load_changelog_text())

        def _configure_markdown_tags(self) -> None:
            t = self.notes_text
            t.tag_configure("md_h1", font=("TkDefaultFont", 16, "bold"), foreground="#f8fafc", spacing1=6, spacing3=4)
            t.tag_configure("md_h2", font=("TkDefaultFont", 13, "bold"), foreground="#f8fafc", spacing1=10, spacing3=4)
            t.tag_configure("md_h3", font=("TkDefaultFont", 11, "bold"), foreground="#e2e8f0", spacing1=8, spacing3=2)
            t.tag_configure("md_hr", foreground="#334155", spacing1=2, spacing3=6)
            t.tag_configure("md_body", foreground="#cbd5e1")
            t.tag_configure("md_bold", font=("TkDefaultFont", 10, "bold"), foreground="#f8fafc")
            t.tag_configure("md_code", font=("TkFixedFont", 9), background="#272c36", foreground="#e2e8f0")
            t.tag_configure("md_bullet", foreground="#94a3b8")
            t.tag_configure("md_bullet_sub", foreground="#64748b")
            t.tag_configure("md_li", lmargin1=10, lmargin2=28, foreground="#cbd5e1")
            t.tag_configure("md_li_sub", lmargin1=10, lmargin2=46, foreground="#cbd5e1")

        def _select_tab(self, active_key: str) -> None:
            for key, frame in self._tab_frames.items():
                if key == active_key:
                    frame.pack(fill="both", expand=True)
                else:
                    frame.pack_forget()
            for key, btn in self._tab_buttons.items():
                btn.set_primary(key == active_key)

        def _focus_log_search(self, _event=None) -> str:
            self._select_tab("overview")
            self.log_search_entry.focus_set()
            self.log_search_entry.selection_range(0, "end")
            return "break"

        def _clear_log_search(self) -> None:
            self.log_search_var.set("")
            self.log_search_count_var.set("")
            self._log_matches = []
            self._log_match_idx = -1
            self.log_text.tag_remove("search_hit", "1.0", "end")
            self.log_text.tag_remove("search_current", "1.0", "end")

        def _search_log(self, step: int = 1) -> None:
            query = self.log_search_var.get()
            self.log_text.tag_remove("search_hit", "1.0", "end")
            self.log_text.tag_remove("search_current", "1.0", "end")
            if not query:
                self.log_search_count_var.set("")
                self._log_matches = []
                self._log_match_idx = -1
                return

            matches: list[tuple[str, str]] = []
            start = "1.0"
            while True:
                pos = self.log_text.search(query, start, stopindex="end", nocase=True)
                if not pos:
                    break
                end = f"{pos}+{len(query)}c"
                matches.append((pos, end))
                self.log_text.tag_add("search_hit", pos, end)
                start = end

            self._log_matches = matches
            if not matches:
                self._log_match_idx = -1
                self.log_search_count_var.set("0 matches")
                return

            if self._log_match_idx == -1:
                self._log_match_idx = 0 if step >= 0 else len(matches) - 1
            else:
                self._log_match_idx = (self._log_match_idx + step) % len(matches)

            cur_start, cur_end = matches[self._log_match_idx]
            self.log_text.tag_add("search_current", cur_start, cur_end)
            self.log_text.see(cur_start)
            self.log_search_count_var.set(f"{self._log_match_idx + 1}/{len(matches)}")

        def _append_log(self, line: str) -> None:
            self.log_text.configure(state="normal")
            self.log_text.insert("end", line)
            self.log_text.see("end")
            self.log_text.configure(state="disabled")

        def _browse_dir(self) -> None:
            chosen = filedialog.askdirectory(initialdir=self.game_dir_var.get() or str(HERE))
            if chosen:
                self.game_dir_var.set(chosen)
                self.refresh_status()

        def refresh_status(self) -> None:
            raw = self.game_dir_var.get().strip()
            if not raw:
                self.client_var.set("No game directory selected")
                self.server_var.set("-")
                self.mod_var.set("-")
                self.backup_var.set("-")
                return
            info = detect_install_status(Path(raw))
            if not info["valid_dir"]:
                self.client_var.set("ois.exe not found in selected folder")
                self.patch_btn.set_accent(None)
            elif info["client_state"] == ois_patcher.STATE_PATCHED:
                ver = info["client_version"] or "legacy"
                if ver == ois_patcher.PATCHER_BUILD_ID:
                    self.client_var.set(f"Patched v{ver} (up to date)")
                    self.patch_btn.set_accent(None)
                else:
                    self.client_var.set(f"Patched v{ver} (out of date)")
                    self.patch_btn.set_accent("warn")
            elif info["client_state"] == "unpatched":
                self.client_var.set("Vanilla (unpatched)")
                self.patch_btn.set_accent("warn")
            else:
                self.client_var.set(str(info["client_state"]))
                self.patch_btn.set_accent(None)

            if info["server_state"] == ois_patcher.STATE_MISSING:
                self.server_var.set("Not present")
            elif info["server_state"] == ois_patcher.STATE_PATCHED:
                self.server_var.set(f"Patched v{info['server_version'] or '?'}")
            else:
                self.server_var.set(str(info["server_state"]))

            self.mod_var.set("Installed" if info["mod_installed"] else "Not installed")
            self.backup_var.set("Present (ois.exe.original-backup)" if info["backup_exists"] else "Not created yet")
            self._load_game_settings()
            self._refresh_music_list()

        def _build_music_tab(self, parent: ttk.Frame) -> None:
            self.music_url_var = tk.StringVar(value="")
            self.music_artist_var = tk.StringVar(value="")
            self.music_name_var = tk.StringVar(value="")
            self.music_status_var = tk.StringVar(value="")
            self._music_tracks: list[dict[str, str]] = []

            wrap = ttk.Frame(parent)
            wrap.pack(fill="both", expand=True)
            wrap.columnconfigure(0, weight=1)
            wrap.columnconfigure(1, weight=1)
            wrap.rowconfigure(0, weight=1)

            left = ttk.Frame(wrap, style="Card.TFrame", padding=12)
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            ttk.Label(left, text="In-Game Playlist (assets/music.txt)", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

            list_frame = tk.Frame(left, bg="#0d1117", highlightbackground=BORDER, highlightthickness=1)
            list_frame.pack(fill="both", expand=True)
            scroll = ttk.Scrollbar(list_frame, orient="vertical")
            self.music_listbox = tk.Listbox(
                list_frame,
                bg="#0d1117",
                fg=FG,
                selectbackground=ACCENT,
                selectforeground="#000000",
                relief="flat",
                borderwidth=0,
                highlightthickness=0,
                font=("Consolas", 9) if platform.system() == "Windows" else ("Monospace", 9),
                yscrollcommand=scroll.set,
            )
            scroll.configure(command=self.music_listbox.yview)
            self.music_listbox.pack(side="left", fill="both", expand=True)
            scroll.pack(side="right", fill="y")

            btn_row = tk.Frame(left, bg=CARD)
            btn_row.pack(fill="x", pady=(8, 0))
            RoundedButton(btn_row, text="Refresh", command=self._refresh_music_list, bg_parent=CARD, padx=12, height=28).pack(side="left", padx=(0, 6))
            RoundedButton(btn_row, text="Remove Selected", command=self._remove_selected_music, bg_parent=CARD, padx=12, height=28).pack(side="left", padx=(0, 6))
            RoundedButton(btn_row, text="Open assets/", command=self._open_assets_folder, bg_parent=CARD, padx=12, height=28).pack(side="right")

            right = ttk.Frame(wrap, style="Card.TFrame", padding=12)
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            ttk.Label(right, text="Add Custom Music", style="Section.TLabel").pack(anchor="w", pady=(0, 8))

            ttk.Label(right, text="YouTube URL (video or playlist):", style="Muted.TLabel").pack(anchor="w")
            tk.Entry(
                right,
                textvariable=self.music_url_var,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            ).pack(fill="x", ipady=4, pady=(2, 8))

            ttk.Label(right, text="Artist (optional override):", style="Muted.TLabel").pack(anchor="w")
            tk.Entry(
                right,
                textvariable=self.music_artist_var,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            ).pack(fill="x", ipady=4, pady=(2, 8))

            ttk.Label(right, text="Track Name (optional override):", style="Muted.TLabel").pack(anchor="w")
            tk.Entry(
                right,
                textvariable=self.music_name_var,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            ).pack(fill="x", ipady=4, pady=(2, 10))

            add_row = tk.Frame(right, bg=CARD)
            add_row.pack(fill="x", pady=(0, 10))
            self.music_yt_btn = RoundedButton(add_row, text="Add from YouTube", command=self._add_music_from_youtube, bg_parent=CARD, primary=True, padx=14, height=30)
            self.music_yt_btn.pack(side="left", padx=(0, 8))
            RoundedButton(add_row, text="Add Local MP3...", command=self._add_local_mp3, bg_parent=CARD, padx=14, height=30).pack(side="left")

            ttk.Label(
                right,
                text=(
                    "Note: YouTube downloads use yt-dlp + ffmpeg if installed on your system.\n"
                    "Spotify links are DRM-protected and can't be downloaded directly — use a "
                    "YouTube URL or import a local MP3 instead.\n\n"
                    "A backup of music.txt is saved to oisbugfix_music.txt.bak before editing "
                    "(Steam updates can overwrite music.txt, though your MP3s stay in assets/)."
                ),
                style="Muted.TLabel",
                wraplength=360,
                justify="left",
            ).pack(anchor="w", pady=(4, 10))

            ttk.Label(right, textvariable=self.music_status_var, style="Card.TLabel", wraplength=360, justify="left").pack(anchor="w")

        def _refresh_music_list(self) -> None:
            if not hasattr(self, "music_listbox"):
                return
            self.music_listbox.delete(0, "end")
            raw = self.game_dir_var.get().strip()
            if not raw:
                self._music_tracks = []
                return
            music_path = Path(raw) / "assets" / "music.txt"
            self._music_tracks = parse_music_txt(music_path)
            for t in self._music_tracks:
                self.music_listbox.insert("end", f"{t['name']} — {t['artist']} ({t['file']})")

        def _remove_selected_music(self) -> None:
            sel = self.music_listbox.curselection()
            if not sel:
                self.music_status_var.set("Select a track in the playlist first.")
                return
            raw = self.game_dir_var.get().strip()
            if not raw:
                return
            track = self._music_tracks[sel[0]]
            if remove_music_track(Path(raw), track["file"]):
                self.music_status_var.set(f"Removed '{track['name']}' from music.txt (MP3 left in assets/).")
                self._refresh_music_list()

        def _open_assets_folder(self) -> None:
            raw = self.game_dir_var.get().strip()
            if not raw:
                return
            assets = Path(raw) / "assets"
            if not assets.is_dir():
                return
            if platform.system() == "Windows":
                os.startfile(str(assets))  # type: ignore[attr-defined]
            elif platform.system() == "Darwin":
                subprocess.Popen(["open", str(assets)])
            else:
                subprocess.Popen(["xdg-open", str(assets)])

        def _add_local_mp3(self) -> None:
            raw = self.game_dir_var.get().strip()
            if not raw or not (Path(raw) / "assets").is_dir():
                self.music_status_var.set("Select a valid game directory first.")
                return
            game_dir = Path(raw)
            path_str = filedialog.askopenfilename(
                title="Select MP3 file",
                filetypes=[("MP3 audio", "*.mp3"), ("All files", "*.*")],
            )
            if not path_str:
                return
            src = Path(path_str)
            if src.suffix.lower() != ".mp3":
                self.music_status_var.set("Please choose a .mp3 file.")
                return
            stem = src.stem
            guessed_artist, guessed_name = ("Unknown Artist", stem)
            if " - " in stem:
                guessed_artist, guessed_name = [p.strip() for p in stem.split(" - ", 1)]
            artist = self.music_artist_var.get().strip() or guessed_artist
            name = self.music_name_var.get().strip() or guessed_name
            fname = f"{slugify_filename(artist)}_-_{slugify_filename(name)}.mp3"
            dst = game_dir / "assets" / fname
            if src.resolve() != dst.resolve():
                shutil.copy2(src, dst)
            if add_music_track(game_dir, fname, artist, name):
                self.music_status_var.set(f"Added '{name}' by {artist} ({fname}).")
            else:
                self.music_status_var.set(f"'{fname}' is already in music.txt.")
            self._refresh_music_list()

        def _add_music_from_youtube(self) -> None:
            raw = self.game_dir_var.get().strip()
            url = self.music_url_var.get().strip()
            if not raw or not (Path(raw) / "assets").is_dir():
                self.music_status_var.set("Select a valid game directory first.")
                return
            if not url:
                self.music_status_var.set("Paste a YouTube video or playlist URL first.")
                return
            if is_spotify_url(url):
                self.music_status_var.set(
                    "Spotify links are DRM-protected and can't be downloaded directly. "
                    "Use a YouTube URL or 'Add Local MP3...' instead."
                )
                return

            game_dir = Path(raw)
            artist = self.music_artist_var.get().strip()
            name = self.music_name_var.get().strip()
            self.music_yt_btn.configure(state="disabled")
            self.music_status_var.set("Fetching info & converting audio to MP3…")

            def worker() -> None:
                try:
                    added = download_youtube_mp3(url, game_dir, artist, name)
                except Exception as exc:
                    msg = str(exc)
                    self.root.after(0, lambda m=msg: self._on_music_done(None, m))
                    return
                self.root.after(0, lambda a=added: self._on_music_done(a, None))

            threading.Thread(target=worker, daemon=True).start()

        def _on_music_done(self, added: list[tuple[str, str, str]] | None, error: str | None) -> None:
            self.music_yt_btn.configure(state="normal")
            if error:
                self.music_status_var.set(f"Error: {error}")
                self._append_log(f"[music] Error: {error}\n")
                return
            assert added is not None
            self.music_status_var.set(f"Added {len(added)} track(s) to assets/music.txt.")
            for fname, artist, name in added:
                self._append_log(f"[music] Added '{name}' by {artist} ({fname})\n")
            self._refresh_music_list()

        def _build_settings_tab(self, parent: ttk.Frame) -> None:
            self.cfg_status_var = tk.StringVar(value="")
            self.cfg_vars: dict[str, tk.Variable] = {
                "resolution": tk.StringVar(value="1920x1080"),
                "fullscreen": tk.BooleanVar(value=True),
                "soundvolume": tk.StringVar(value="50"),
                "musicvolume": tk.StringVar(value="50"),
                "name": tk.StringVar(value="cerespilot"),
                "keysounds": tk.BooleanVar(value=True),
                "scrollwheel": tk.BooleanVar(value=True),
                "nocameramotion": tk.BooleanVar(value=False),
                "tooltips": tk.BooleanVar(value=True),
                "skipintro": tk.BooleanVar(value=False),
                "alwaysshowmenu": tk.BooleanVar(value=False),
                "alternatetextrendering": tk.BooleanVar(value=False),
                "hardware": tk.BooleanVar(value=False),
                "hardwarecrlf": tk.BooleanVar(value=False),
                "ignorecom12": tk.BooleanVar(value=True),
                "multiplayerverbosedebug": tk.BooleanVar(value=False),
            }

            grid_wrap = ttk.Frame(parent)
            grid_wrap.pack(fill="both", expand=True)
            grid_wrap.columnconfigure(0, weight=1)
            grid_wrap.columnconfigure(1, weight=1)

            left = ttk.Frame(grid_wrap, style="Card.TFrame", padding=12)
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            right = ttk.Frame(grid_wrap, style="Card.TFrame", padding=12)
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))

            ttk.Label(left, text="Display & Audio", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            ttk.Label(left, text="Resolution (WxH):", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=3, padx=(0, 10))
            res_box = ttk.Combobox(left, textvariable=self.cfg_vars["resolution"], values=COMMON_RESOLUTIONS, width=16)
            res_box.grid(row=1, column=1, sticky="w", pady=3)

            ttk.Label(left, text="Sound Volume (0-100):", style="Muted.TLabel").grid(row=2, column=0, sticky="w", pady=3, padx=(0, 10))
            tk.Spinbox(left, from_=0, to=100, textvariable=self.cfg_vars["soundvolume"], width=8, bg=BG, fg=FG, buttonbackground=BORDER, relief="flat").grid(row=2, column=1, sticky="w", pady=3)

            ttk.Label(left, text="Music Volume (0-100):", style="Muted.TLabel").grid(row=3, column=0, sticky="w", pady=3, padx=(0, 10))
            tk.Spinbox(left, from_=0, to=100, textvariable=self.cfg_vars["musicvolume"], width=8, bg=BG, fg=FG, buttonbackground=BORDER, relief="flat").grid(row=3, column=1, sticky="w", pady=3)

            left_checks = [
                ("fullscreen", "Fullscreen"),
                ("keysounds", "Keyboard Sounds"),
                ("scrollwheel", "Scroll Wheel Zoom Out"),
                ("nocameramotion", "Turn Off Camera Motion"),
                ("tooltips", "Show Tooltips"),
            ]
            for idx, (key, text) in enumerate(left_checks, start=4):
                tk.Checkbutton(
                    left,
                    text=text,
                    variable=self.cfg_vars[key],
                    bg=CARD,
                    fg=FG,
                    selectcolor=BG,
                    activebackground=CARD,
                    activeforeground=FG,
                    highlightthickness=0,
                ).grid(row=idx, column=0, columnspan=2, sticky="w", pady=2)

            ttk.Label(right, text="Player, Startup & Hardware", style="Card.TLabel", font=("TkDefaultFont", 10, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
            ttk.Label(right, text="Default Pilot / LAN Name:", style="Muted.TLabel").grid(row=1, column=0, sticky="w", pady=3, padx=(0, 10))
            tk.Entry(right, textvariable=self.cfg_vars["name"], bg=BG, fg=FG, insertbackground=FG, relief="flat", highlightthickness=1, highlightbackground=BORDER, width=20).grid(row=1, column=1, sticky="w", pady=3, ipady=2)

            right_checks = [
                ("skipintro", "Skip Intro"),
                ("alwaysshowmenu", "Always Show Menu"),
                ("alternatetextrendering", "Alternate Text Rendering"),
                ("hardware", "Hardware COM Port"),
                ("hardwarecrlf", "Hardware CRLF"),
                ("ignorecom12", "Ignore COM1 / COM2"),
                ("multiplayerverbosedebug", "Multiplayer Verbose Debug"),
            ]
            for idx, (key, text) in enumerate(right_checks, start=2):
                tk.Checkbutton(
                    right,
                    text=text,
                    variable=self.cfg_vars[key],
                    bg=CARD,
                    fg=FG,
                    selectcolor=BG,
                    activebackground=CARD,
                    activeforeground=FG,
                    highlightthickness=0,
                ).grid(row=idx, column=0, columnspan=2, sticky="w", pady=2)

            bar = ttk.Frame(parent)
            bar.pack(fill="x", pady=(10, 0))
            RoundedButton(bar, text="Reload", command=self._load_game_settings, bg_parent=BG, height=30).pack(side="left", padx=(0, 8))
            RoundedButton(bar, text="Save Settings", command=self._save_game_settings, primary=True, bg_parent=BG, height=30).pack(side="left", padx=(0, 8))
            if not self.from_game:
                RoundedButton(bar, text="Save & Launch Game", command=self._save_and_launch, bg_parent=BG, height=30).pack(side="left", padx=(0, 8))
            ttk.Label(bar, textvariable=self.cfg_status_var, foreground=MUTED).pack(side="right")

        def _build_launcher_settings_tab(self, parent: ttk.Frame) -> None:
            upd_card = tk.Frame(parent, bg=CARD, highlightbackground=CARD_BORDER, highlightthickness=1, padx=16, pady=14)
            upd_card.pack(fill="x")
            ttk.Label(upd_card, text="Update Source & Fork", style="Card.TLabel", font=("TkDefaultFont", 11, "bold")).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 6))
            detected_label = f"{self.detected_repo or 'unknown'} (branch: {self.detected_branch})"
            ttk.Label(upd_card, text=f"Detected git remote: {detected_label}", style="Muted.TLabel").grid(row=1, column=0, columnspan=2, sticky="w", pady=(0, 10))

            ttk.Label(upd_card, text="Check updates from fork (owner/repo or GitHub URL):", style="Muted.TLabel").grid(row=2, column=0, sticky="w", padx=(0, 12), pady=4)
            fork_values = list(LAUNCHER_FORK_PRESETS)
            if self.detected_repo and self.detected_repo not in fork_values:
                fork_values.append(self.detected_repo)
            fork_box = ttk.Combobox(upd_card, textvariable=self.fork_var, values=fork_values, width=36)
            fork_box.grid(row=2, column=1, sticky="w", pady=4)

            tk.Checkbutton(
                upd_card,
                text="Include pre-releases when checking for updates",
                variable=self.include_prerelease_var,
                bg=CARD,
                fg=FG,
                selectcolor=BG,
                activebackground=CARD,
                activeforeground=FG,
                highlightthickness=0,
            ).grid(row=3, column=0, columnspan=2, sticky="w", pady=(8, 4))

            cfg_file = launcher_settings_path()
            ttk.Label(upd_card, text=f"Preferences file: {cfg_file}", style="Muted.TLabel").grid(row=4, column=0, columnspan=2, sticky="w", pady=(10, 0))

            bar = ttk.Frame(parent)
            bar.pack(fill="x", pady=(12, 0))
            RoundedButton(bar, text="Save & Check for Updates", command=self._save_update_settings, primary=True, bg_parent=BG, height=32).pack(side="left")

        def _save_update_settings(self) -> None:
            selected = self.fork_var.get().strip() or FORK_AUTO_LABEL
            include_pre = bool(self.include_prerelease_var.get())
            settings: dict[str, object] = {
                "fork": selected,
                "include_prereleases": include_pre,
            }
            self.launcher_settings = settings
            path = save_launcher_settings(settings)
            self.repo_slug = resolve_effective_repo(selected, self.detected_repo)
            self.release_url = f"https://github.com/{self.repo_slug}/releases"
            self._append_log(f"[update source] Saved {path} -> {self.repo_slug} (pre-releases={'on' if include_pre else 'off'})\n")
            self.check_updates_async()

        def _load_game_settings(self) -> None:
            raw = self.game_dir_var.get().strip()
            if not raw:
                return
            cfg_path = resolve_cfg_path(Path(raw))
            if not cfg_path.is_file():
                self.cfg_status_var.set("objectsinspace.cfg not found yet (Save will create it)")
                return
            _, vals = read_game_config(cfg_path)
            for key, var in self.cfg_vars.items():
                if key not in vals:
                    continue
                if isinstance(var, tk.BooleanVar):
                    var.set(vals[key].lower() == "true")
                else:
                    var.set(vals[key])
            self.cfg_status_var.set(f"Loaded {cfg_path.name}")

        def _save_game_settings(self) -> bool:
            raw = self.game_dir_var.get().strip()
            if not raw:
                messagebox.showerror("Missing Folder", "Please select your Objects in Space folder first.")
                return False
            res = str(self.cfg_vars["resolution"].get()).strip().lower()
            parts = res.split("x")
            if len(parts) != 2 or not all(p.isdigit() and int(p) > 0 for p in parts):
                messagebox.showerror("Invalid Resolution", "Resolution must look like WxH (for example 1920x1080).")
                return False
            scr_w = self.root.winfo_screenwidth()
            scr_h = self.root.winfo_screenheight()
            if resolution_exceeds_screen(res, scr_w, scr_h):
                if not messagebox.askyesno(
                    "Resolution Larger Than Screen",
                    f"{res} is larger than your detected screen ({scr_w}x{scr_h}).\n\n"
                    "Objects in Space rejects unsupported resolutions and falls back to its default mode.\n"
                    "Save it anyway?",
                ):
                    return False
            updates: dict[str, str] = {}
            for key, var in self.cfg_vars.items():
                if isinstance(var, tk.BooleanVar):
                    updates[key] = "true" if var.get() else "false"
                elif key == "resolution":
                    updates[key] = res
                else:
                    updates[key] = str(var.get()).strip()
            # Keep dead telemetry disabled
            updates["sendanalytics"] = "false"
            cfg_path = write_game_config(resolve_cfg_path(Path(raw)), updates)
            self.cfg_status_var.set(f"Saved {cfg_path.name}")
            self._append_log(f"[settings] Saved {cfg_path}\n")
            return True

        def _save_and_launch(self) -> None:
            if self._save_game_settings():
                self._launch_game()

        def check_updates_async(self) -> None:
            include_pre = bool(self.include_prerelease_var.get())
            self.repo_slug = resolve_effective_repo(self.fork_var.get(), self.detected_repo)
            self.release_url = f"https://github.com/{self.repo_slug}/releases"
            self.latest_var.set(f"Checking {self.repo_slug}...")
            self.latest_label.configure(foreground=MUTED)

            def worker() -> None:
                try:
                    rel = fetch_latest_release(self.repo_slug, include_prereleases=include_pre)
                except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
                    self.root.after(0, lambda e=exc: self._on_update_error(str(e)))
                    return
                self.root.after(0, lambda r=rel: self._on_update_result(r))

            threading.Thread(target=worker, daemon=True).start()

        def _on_update_error(self, msg: str) -> None:
            self.latest_var.set(f"Update check offline/unavailable")
            self.latest_label.configure(foreground=WARN)
            self._append_log(f"[update check] Could not reach GitHub: {msg}\n")

        def _on_update_result(self, rel: dict[str, str]) -> None:
            tag = rel["tag_name"] or rel["name"] or "unknown"
            pre_suffix = " (pre-release)" if rel.get("prerelease") == "true" else ""
            self.release_url = rel["html_url"] or self.release_url
            cmp = compare_versions(ois_patcher.PATCHER_VERSION, tag)
            if cmp is not None and cmp < 0:
                self.latest_var.set(f"Update available: {tag}{pre_suffix}")
                self.latest_label.configure(foreground=WARN)
                self._append_log(f"[update check] Newer release {tag}{pre_suffix} available at {self.release_url}\n")
                if rel["body"]:
                    combined = (
                        f"# Latest GitHub Release: {tag}{pre_suffix}\n\n{rel['body']}\n\n---\n\n"
                        f"{load_changelog_text()}"
                    )
                    render_markdown_to_text(self.notes_text, combined)
            elif cmp == 0:
                self.latest_var.set(f"Up to date ({tag}{pre_suffix})")
                self.latest_label.configure(foreground=OK)
            else:
                self.latest_var.set(f"Latest on {self.repo_slug}: {tag}{pre_suffix}")
                self.latest_label.configure(foreground=ACCENT)

        def _open_release_page(self) -> None:
            webbrowser.open(self.release_url)

        def _set_busy(self, busy: bool) -> None:
            self.busy = busy
            state = "disabled" if busy else "normal"
            for btn in (self.launch_btn, self.patch_btn, self.restore_btn):
                btn.configure(state=state)

        def _run_patcher_action(self, args: list[str], title: str) -> None:
            if self.busy:
                return
            raw = self.game_dir_var.get().strip()
            if not raw:
                messagebox.showerror("Missing Folder", "Please select your Objects in Space folder first.")
                return
            cmd = [sys.executable, str(HERE / "ois_patcher.py"), "--game-dir", raw, *args]
            self._set_busy(True)
            self._append_log(f"\n=== {title} ===\n> {' '.join(cmd)}\n")

            def worker() -> None:
                try:
                    proc = subprocess.Popen(
                        cmd,
                        cwd=str(HERE),
                        stdout=subprocess.PIPE,
                        stderr=subprocess.STDOUT,
                        text=True,
                        bufsize=1,
                    )
                    assert proc.stdout is not None
                    for line in proc.stdout:
                        self.root.after(0, lambda l=line: self._append_log(l))
                    rc = proc.wait()
                except OSError as exc:
                    self.root.after(0, lambda e=exc: self._append_log(f"Error: {e}\n"))
                    rc = 1
                self.root.after(0, lambda code=rc: self._on_action_done(title, code))

            threading.Thread(target=worker, daemon=True).start()

        def _on_action_done(self, title: str, rc: int) -> None:
            self._set_busy(False)
            self._append_log(f"=== {title} finished (exit code {rc}) ===\n")
            self.refresh_status()

        def _apply_patch(self) -> None:
            args = ["--yes"]
            if (HERE / "OIS-Update").is_dir():
                args.append("--dll-update")
            else:
                want_dll = messagebox.askyesno(
                    "Game DLLs (OIS-Update)",
                    "Also check/download updated game DLLs (OIS-Update)?\n\n"
                    "Choose No to skip DLL updates and patch immediately.",
                )
                args.append("--dll-update" if want_dll else "--no-dll-update")
            self._run_patcher_action(args, "Apply / Update Patch")

        def _restore_vanilla(self) -> None:
            if not messagebox.askyesno(
                "Restore Vanilla",
                "Restore vanilla ois.exe, data files, and remove the oisbugfix mod?",
            ):
                return
            self._run_patcher_action(["--uninstall", "--yes"], "Restore Vanilla")

        def _launch_game(self) -> None:
            raw = self.game_dir_var.get().strip()
            if not raw:
                messagebox.showerror("Missing Folder", "Please select your Objects in Space folder first.")
                return
            game_dir = Path(raw)
            cmd, cwd = launch_game_command(game_dir, steam_cmd=self.steam_cmd)
            self._append_log(f"\n[launch] Running: {' '.join(cmd)}\n")
            try:
                subprocess.Popen(cmd, cwd=str(cwd))
            except OSError as exc:
                messagebox.showerror("Launch Failed", f"Could not start game:\n{exc}")
                return
            self._start_log_watcher(game_dir)

        def _copy_steam_option(self) -> None:
            opt = format_steam_launch_option(HERE)
            self.root.clipboard_clear()
            self.root.clipboard_append(opt)
            self._append_log(f"\n[steam] Copied Steam Launch Option:\n  {opt}\n")
            messagebox.showinfo(
                "Steam Launch Option Copied",
                "Copied to clipboard:\n\n"
                f"{opt}\n\n"
                "Paste this into Steam -> Objects in Space -> Properties -> Launch Options "
                "to open this launcher when clicking Play in Steam.",
            )

        def _open_save_editor(self) -> None:
            editor = HERE / "ois_save_editor.py"
            if not editor.is_file():
                self._append_log("[save editor] ois_save_editor.py not found.\n")
                return
            subprocess.Popen([sys.executable, str(editor)])

        def _create_shortcut(self) -> None:
            try:
                path = create_desktop_shortcut()
            except OSError as exc:
                messagebox.showerror("Shortcut Failed", f"Could not create desktop shortcut:\n{exc}")
                return
            self._append_log(f"\n[shortcut] Created {path}\n")
            messagebox.showinfo("Desktop Shortcut Created", f"Created desktop shortcut:\n{path}")

        def _start_log_watcher(self, game_dir: Path) -> None:
            log_path = game_dir / "ObjectsInSpace" / "log" / "DebugLog_Game.txt"
            token = getattr(self, "_log_watch_token", 0) + 1
            self._log_watch_token = token
            launch_ts = time.time()

            def worker() -> None:
                # Wait up to 45s for the game to create/truncate DebugLog_Game.txt for this session.
                deadline = launch_ts + 45.0
                offset = 0
                started = False
                crash_prompted = False
                recent_lines: list[str] = []

                while getattr(self, "_log_watch_token", 0) == token:
                    if not started:
                        if log_path.is_file() and log_path.stat().st_mtime >= launch_ts - 2.0:
                            started = True
                            offset = 0
                            self.root.after(0, lambda: self._append_log(f"[game] Streaming {log_path}\n"))
                        elif time.time() > deadline:
                            self.root.after(0, lambda: self._append_log("[game] Timed out waiting for DebugLog_Game.txt\n"))
                            return
                        else:
                            time.sleep(0.5)
                            continue

                    try:
                        size = log_path.stat().st_size
                        if size < offset:
                            offset = 0
                        if size > offset:
                            with log_path.open("r", encoding="utf-8", errors="replace") as fh:
                                fh.seek(offset)
                                chunk = fh.read()
                                offset = fh.tell()
                            if chunk:
                                for ln in chunk.splitlines():
                                    recent_lines.append(ln)
                                if len(recent_lines) > 80:
                                    recent_lines = recent_lines[-80:]
                                self.root.after(0, lambda text=chunk: self._append_log(text))
                                if not crash_prompted and detect_crash_in_log(chunk):
                                    crash_prompted = True
                                    excerpt = "\n".join(recent_lines[-60:])
                                    self.root.after(0, lambda ex=excerpt: self._prompt_crash_report(ex))
                    except OSError:
                        pass
                    time.sleep(0.6)

            threading.Thread(target=worker, daemon=True).start()

        def _prompt_crash_report(self, excerpt: str) -> None:
            if messagebox.askyesno(
                "Game Crash Detected",
                "Objects in Space appears to have crashed (detected in DebugLog_Game.txt).\n\n"
                "Open a pre-filled GitHub issue to report this crash?",
            ):
                url = build_crash_issue_url(self.repo_slug, excerpt, ois_patcher.PATCHER_VERSION)
                webbrowser.open(url)

    root = tk.Tk()
    LauncherApp(root, from_game=from_game, steam_cmd=steam_cmd)
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    from_game, steam_cmd = parse_cli_args(argv)
    return run_gui(from_game=from_game, steam_cmd=steam_cmd)


if __name__ == "__main__":
    raise SystemExit(main())
