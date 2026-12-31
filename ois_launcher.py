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
import subprocess
import sys
import threading
import urllib.error
import urllib.request
import webbrowser
from pathlib import Path

import ois_patcher

STEAM_APP_ID = "824070"
DEFAULT_REPO_SLUG = "Voidless7125/ois-patcher"
HERE = Path(__file__).resolve().parent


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
    return found[0] if found else None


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


def fetch_latest_release(repo_slug: str = DEFAULT_REPO_SLUG, timeout: float = 6.0) -> dict[str, str]:
    """Fetch latest release metadata from GitHub Releases API."""
    api_url = f"https://api.github.com/repos/{repo_slug}/releases/latest"
    req = urllib.request.Request(
        api_url,
        headers={
            "Accept": "application/vnd.github+json",
            "User-Agent": f"ois-patcher-launcher/{ois_patcher.PATCHER_VERSION}",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    return {
        "tag_name": str(payload.get("tag_name") or ""),
        "name": str(payload.get("name") or payload.get("tag_name") or ""),
        "body": str(payload.get("body") or ""),
        "html_url": str(payload.get("html_url") or f"https://github.com/{repo_slug}/releases"),
        "published_at": str(payload.get("published_at") or ""),
    }


def launch_game_command(game_dir: Path, system: str | None = None) -> tuple[list[str], Path]:
    """Build the OS-appropriate command to launch Objects in Space."""
    os_name = system or platform.system()
    exe = game_dir / "ois.exe"
    if os_name == "Windows":
        return [str(exe)], game_dir

    # On Linux, prefer Steam URI when installed inside a Steam library so Proton handles it cleanly.
    if any(part.lower() == "steamapps" for part in game_dir.parts):
        return ["xdg-open", f"steam://rungameid/{STEAM_APP_ID}"], game_dir
    return ["wine", str(exe)], game_dir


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


def run_gui(from_game: bool = False) -> int:
    """Launch the tkinter GUI."""
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    BG = "#14181f"
    CARD = "#1c2330"
    BORDER = "#2b3547"
    FG = "#e2e8f0"
    MUTED = "#94a3b8"
    ACCENT = "#38bdf8"
    OK = "#4ade80"
    WARN = "#fbbf24"
    ERR = "#f87171"

    class LauncherApp:
        def __init__(self, root: tk.Tk, from_game: bool = False) -> None:
            self.root = root
            self.from_game = from_game
            self.root.title(f"Objects in Space — ois-patcher v{ois_patcher.PATCHER_VERSION}")
            self.root.geometry("820x620")
            self.root.minsize(720, 520)
            self.root.configure(bg=BG)

            repo_url = ois_patcher._detect_repo_url(HERE)
            self.repo_slug = parse_github_repo(repo_url) or DEFAULT_REPO_SLUG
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
            style.configure("TNotebook", background=BG, borderwidth=0)
            style.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(12, 6))
            style.map("TNotebook.Tab", background=[("selected", BORDER)], foreground=[("selected", FG)])
            style.configure("TButton", background=BORDER, foreground=FG, padding=(10, 6), borderwidth=0)
            style.map("TButton", background=[("active", "#3b4963")])
            style.configure("Primary.TButton", background="#0284c7", foreground="#ffffff", padding=(12, 6), borderwidth=0)
            style.map("Primary.TButton", background=[("active", "#0369a1")])

        def _build_ui(self) -> None:
            outer = ttk.Frame(self.root, padding=14)
            outer.pack(fill="both", expand=True)

            # Header
            header = ttk.Frame(outer)
            header.pack(fill="x", pady=(0, 10))
            ttk.Label(header, text="Objects in Space — Patcher Launcher", style="Title.TLabel").pack(side="left")

            badges = ttk.Frame(header)
            badges.pack(side="right")
            ttk.Label(
                badges,
                text=f"Installed: v{ois_patcher.PATCHER_VERSION}",
                foreground=ACCENT,
                font=("TkDefaultFont", 10, "bold"),
            ).pack(anchor="e")
            self.latest_label = ttk.Label(badges, textvariable=self.latest_var, foreground=MUTED)
            self.latest_label.pack(anchor="e")

            # Game directory bar
            dir_card = ttk.Frame(outer, style="Card.TFrame", padding=10)
            dir_card.pack(fill="x", pady=(0, 10))
            ttk.Label(dir_card, text="Game Directory:", style="Card.TLabel").pack(side="left", padx=(0, 8))
            entry = tk.Entry(
                dir_card,
                textvariable=self.game_dir_var,
                bg=BG,
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            )
            entry.pack(side="left", fill="x", expand=True, padx=(0, 8), ipady=4)
            ttk.Button(dir_card, text="Browse...", command=self._browse_dir).pack(side="left", padx=(0, 6))
            ttk.Button(dir_card, text="Refresh", command=self.refresh_status).pack(side="left")

            # Action bar
            actions = ttk.Frame(outer)
            actions.pack(fill="x", pady=(0, 10))
            self.launch_btn = ttk.Button(actions, text="Launch Game", style="Primary.TButton", command=self._launch_game)
            if not self.from_game:
                self.launch_btn.pack(side="left", padx=(0, 8))
            self.patch_btn = ttk.Button(actions, text="Apply / Update Patch", command=self._apply_patch)
            self.patch_btn.pack(side="left", padx=(0, 8))
            self.restore_btn = ttk.Button(actions, text="Restore Vanilla", command=self._restore_vanilla)
            self.restore_btn.pack(side="left", padx=(0, 8))
            self.update_btn = ttk.Button(actions, text="Check for Updates", command=self.check_updates_async)
            self.update_btn.pack(side="right")
            self.release_btn = ttk.Button(actions, text="Open Release Page", command=self._open_release_page)
            self.release_btn.pack(side="right", padx=(0, 8))

            # Notebook tabs
            nb = ttk.Notebook(outer)
            nb.pack(fill="both", expand=True)

            overview_tab = ttk.Frame(nb, padding=(0, 10, 0, 0))
            notes_tab = ttk.Frame(nb, padding=(0, 10, 0, 0))
            nb.add(overview_tab, text="Overview & Log")
            nb.add(notes_tab, text="Release Notes")
            if self.from_game:
                nb.select(notes_tab)

            # Status grid
            status_card = ttk.Frame(overview_tab, style="Card.TFrame", padding=12)
            status_card.pack(fill="x", pady=(0, 10))
            rows = [
                ("Client (ois.exe):", self.client_var),
                ("Server (ois_server.exe):", self.server_var),
                ("Bugfix Mod (oisbugfix):", self.mod_var),
                ("Vanilla Backup:", self.backup_var),
            ]
            for idx, (label, var) in enumerate(rows):
                ttk.Label(status_card, text=label, style="Muted.TLabel").grid(row=idx, column=0, sticky="w", padx=(0, 16), pady=2)
                ttk.Label(status_card, textvariable=var, style="Card.TLabel").grid(row=idx, column=1, sticky="w", pady=2)

            # Live log
            self.log_text = tk.Text(
                overview_tab,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                font=("TkFixedFont", 9),
                wrap="word",
                state="disabled",
            )
            self.log_text.pack(fill="both", expand=True)

            # Release notes view (VS Code-style Markdown preview)
            notes_frame = ttk.Frame(notes_tab)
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
            elif info["client_state"] == ois_patcher.STATE_PATCHED:
                ver = info["client_version"] or "legacy"
                suffix = " (up to date)" if ver == ois_patcher.PATCHER_VERSION else f" (patcher is v{ois_patcher.PATCHER_VERSION})"
                self.client_var.set(f"Patched v{ver}{suffix}")
            elif info["client_state"] == ois_patcher.STATE_UNPATCHED:
                self.client_var.set("Vanilla (unpatched)")
            else:
                self.client_var.set(str(info["client_state"]))

            if info["server_state"] == ois_patcher.STATE_MISSING:
                self.server_var.set("Not present")
            elif info["server_state"] == ois_patcher.STATE_PATCHED:
                self.server_var.set(f"Patched v{info['server_version'] or '?'}")
            else:
                self.server_var.set(str(info["server_state"]))

            self.mod_var.set("Installed" if info["mod_installed"] else "Not installed")
            self.backup_var.set("Present (ois.exe.original-backup)" if info["backup_exists"] else "Not created yet")

        def check_updates_async(self) -> None:
            self.latest_var.set("Checking GitHub releases...")
            self.latest_label.configure(foreground=MUTED)

            def worker() -> None:
                try:
                    rel = fetch_latest_release(self.repo_slug)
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
            self.release_url = rel["html_url"] or self.release_url
            cmp = compare_versions(ois_patcher.PATCHER_VERSION, tag)
            if cmp is not None and cmp < 0:
                self.latest_var.set(f"Update available: {tag}")
                self.latest_label.configure(foreground=WARN)
                self._append_log(f"[update check] Newer release {tag} available at {self.release_url}\n")
                if rel["body"]:
                    combined = (
                        f"# Latest GitHub Release: {tag}\n\n{rel['body']}\n\n---\n\n"
                        f"{load_changelog_text()}"
                    )
                    render_markdown_to_text(self.notes_text, combined)
            elif cmp == 0:
                self.latest_var.set(f"Up to date ({tag})")
                self.latest_label.configure(foreground=OK)
            else:
                self.latest_var.set(f"Latest release: {tag}")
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
            self._run_patcher_action(["--yes"], "Apply / Update Patch")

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
            cmd, cwd = launch_game_command(game_dir)
            self._append_log(f"\n[launch] Running: {' '.join(cmd)}\n")
            try:
                subprocess.Popen(cmd, cwd=str(cwd))
            except OSError as exc:
                messagebox.showerror("Launch Failed", f"Could not start game:\n{exc}")

    root = tk.Tk()
    LauncherApp(root, from_game=from_game)
    root.mainloop()
    return 0


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    from_game = "--from-game" in args
    return run_gui(from_game=from_game)


if __name__ == "__main__":
    raise SystemExit(main())
