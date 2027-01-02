#!/usr/bin/env python3
"""
Objects in Space (Flat Earth Games) -- unofficial bugfix patcher for
ois.exe (client) and ois_server.exe, which ships alongside it in every
Windows Steam install (needed for hosting or joining co-op games --
singleplayer never touches it).

A collection of verified fixes for the game, consolidated into one
script anyone can point at their own copy of the game. Also installs a
data-only bugfix mod (a scenario-file typo, 33 dead/unreachable data
tokens across 13 character files, and a one-field typo in a character
cosmetics file) via the game's own mod-loader, since it fixes bugs the
exe patch doesn't touch.

None of Flat Earth Games' own asset files are bundled with this
script -- that content is theirs, not this project's. Instead,
apply_data_fixes.py reads each affected file straight out of your own
game install, verifies the exact line it's about to change matches
byte-for-byte what's expected (same discipline as the exe patches
below), and writes only the corrected result into the mod folder. The
game's own content never leaves your machine.

Usage:
    python ois_patcher.py
    python ois_patcher.py "C:\\path\\to\\Objects in Space"
    python ois_patcher.py "C:\\path\\to\\Objects in Space\\ois.exe"
    python ois_patcher.py --list-installs
    python ois_patcher.py --status
    python ois_patcher.py --uninstall
    python ois_patcher.py --update

With no path given, the install is located the same way Patch_OIS.bat
locates it -- Steam's registry keys and default folders, then every
library in libraryfolders.vdf -- extended to cover GOG installs and to
read the folder name out of Steam's own app manifest rather than
assuming it. An explicit path always wins; OIS_TARGET_DIR is consulted
before falling back to a prompt. A folder is only accepted if ois.exe
is actually in it, and if two installs are found the choice is put to
the user rather than guessed at.

Expects apply_data_fixes.py and a "mod" folder containing "oisbugfix"
(just modinfo.txt) next to this script -- ship all of them together (text_fixes.py carries the text corrections) when
distributing this patcher. Skips mod installation with a warning,
rather than failing, if either is missing.

Updating and uninstalling are both driven by the version marker
embedded in the patched exe itself, so the installed state is read off
the file rather than a receipt that can go stale. Run against an
install patched by an older release, the script restores the original
from its backup and re-applies the current fixes, after asking; an
install already at this version is left alone and only its data-only
mod is refreshed. --uninstall reverses everything: stock exes back from
their backups (each verified stock before use, and byte-verified after
writing), mod folder deleted, saves and settings untouched.

Backs up the original alongside itself as "<name>.original-backup"
(created once, on first run -- never overwritten by later runs) and
writes the patched result back to the same path, in place. The mod
install is a separate, additive step (copies files into the game's own
mods/ folder via its supported mod-loader system) that needs no backup
of its own -- it never touches an existing game file in place.

Applies (all client-only, ois.exe):
  - Pirate Hunt scenario crash: missing bounds-check in the ship
    spawn-selection loop, plus a 3-argument format string with only 2
    args passed to it, both causing the same access-violation crash.
  - Music player permanent failure loop: FMOD Sound handle leak in
    SoundEngine::playNewTrack (never releases the previous track).
  - Ship burn-vector spam (three independent contributors): an
    over-strict bit-exact position comparison, a per-frame recompute
    with no "already handled" gate, and a numerical instability in the
    burn-angle calculation itself near a singularity.
  - Mail/PC terminal DEL crash: typing DEL with a name that has no
    extension (e.g. "DEL NEWS") read past the end of the split-argument
    vector. Now reports the game's own "cannot delete system file"
    message. DEL still never deletes anything, as in the original game.
  - "Unknown room" log spam: cycling past a ship's last room repeatedly
    logs an [ERROR], because the existence check itself always logs on
    a miss even when the caller is only asking "does this room exist"
    and already handles a no answer correctly.
  - Rare PDA-open crash: opening the PDA at the exact moment a
    character's portrait is mid-render can collide inside the game's
    (third-party) rendering engine and crash. Rather than patch that
    engine DLL, this ignores the "open PDA" input for that instant
    instead -- pressing it again immediately after works normally.
  - Full Stop docked-state exploit: triggering Full Stop while docked
    silently undocks the ship in every system's eyes except the game's
    own dock/undock bookkeeping -- no fee, no undocking permission
    check, no airlock requirement, because the real Undock command
    never runs.
  - Save-load crash (or hang) on a module identifier that no longer
    resolves -- e.g. a save or hand-edited ship data still referencing
    a module id this same project's own LADAR rename retired. Two
    independent bugs fixed together: a missing null-check on the
    result of resolving the identifier, and a save-file read-position
    desync in the failure path that otherwise turns the crash into a
    hang instead of actually fixing it.

Applies to ois_server.exe (ships alongside ois.exe in every Windows
Steam install):
  - Both halves of the same Pirate Hunt crash as above -- ois.exe and
    ois_server.exe both compile the same vulnerable function, at
    different addresses. Patched separately (own backup, own .ptch
    section); skipped quietly in the rare case it's genuinely missing
    (e.g. a modified install).

Every patch site's original bytes are verified before being touched; if
they don't match (wrong game version, already patched, modded some
other way), the affected patch is skipped with a warning rather than
guessing -- this script never overwrites bytes it hasn't confirmed it
understands. All absolute addresses used by injected code are computed
at runtime via a CALL $+5 / POP-register trick rather than hardcoded,
since this binary does not reliably load at its preferred base address;
every patch site is also checked against the PE's base-relocation table
and any conflicting entry is neutralized, since a hardcoded relocation
entry pointing into overwritten bytes corrupts them at load time
regardless of what replaced them.
"""
from __future__ import annotations

import argparse
import os
import re
import shutil
import struct
import subprocess
import sys
from pathlib import Path
from typing import Any

def _pause_before_exit():
    """Keep the console window open when launched on Windows (e.g. via
    double-click in File Explorer), unless running unattended (--yes/-y)
    or inside the child process of a self-update restart."""
    if os.environ.get("OIS_PATCHER_NO_PAUSE"):
        return
    if any(a in ("--yes", "-y") for a in sys.argv[1:]):
        return
    if not sys.stdin or not sys.stdin.isatty():
        return
    try:
        if os.name == "nt":
            import msvcrt
            print("\nPress any key to close this window...", end="", flush=True)
            msvcrt.getch()
            print()
        else:
            input("\nPress Enter to close...")
    except Exception:
        pass


pefile: Any
try:
    import pefile
except ImportError:
    print("This script needs the 'pefile' package to parse game executables.", file=sys.stderr)
    
    try:
        ans = input("Would you like to install 'pefile' now using pip? [y/N]: ").strip().lower()
    except (EOFError, KeyboardInterrupt):
        ans = "n"
    if ans in ("y", "yes"):
        print("Installing pefile...", flush=True)
        res = subprocess.run([sys.executable, "-m", "pip", "install", "pefile"], capture_output=True, text=True)
        if res.returncode == 0:
            print("Successfully installed 'pefile'! Continuing...")
            try:
                import pefile
            except ImportError:
                print("[ERROR] pefile was installed but could not be loaded. Please restart the script.", file=sys.stderr)
                _pause_before_exit()
                sys.exit(1)
        else:
            print(f"Failed to install pefile automatically:\n{res.stderr.strip()}\n", file=sys.stderr)
            print("Please open a terminal and run manually:\n  py -m pip install pefile", file=sys.stderr)
            _pause_before_exit()
            sys.exit(1)
    else:
        print("Cannot continue without pefile. Exiting.", file=sys.stderr)
        _pause_before_exit()
        sys.exit(1)

# The docstring promises the mod install degrades to a warning if this is
# missing, so a hard ImportError here would break that promise on the very
# setup it was written for: someone who copied out just ois_patcher.py.
apply_data_fixes: Any
try:
    import apply_data_fixes
except ImportError:
    apply_data_fixes = None

# GOG build support (address table). Optional the same way: without it a GOG ois.exe simply skips the fixes whose bytes
# do not match, as it did before this existed.
gog_port: Any
try:
    import gog_port
except ImportError:
    gog_port = None

IMAGE_BASE = 0x400000
FIXES_APPLIED: list[str] = []
FIXES_SKIPPED: list[str] = []
SERVER_FIXES_APPLIED: list[str] = []
SERVER_FIXES_SKIPPED: list[str] = []

# Bumped on every release that changes what gets patched -- embedded into
# the patched exe itself (see VERSION_MARKER_* below) so a later run of
# this script (possibly a newer version) can tell whether a "this exe is
# already patched" refusal means "you already ran this exact version" or
# "an older version patched this -- restore the backup and re-run to
# upgrade", instead of one generic message either way.
PATCHER_VERSION = "0.4.3-PR0.2"
VERSION_MARKER_PREFIX = b"OISPATCH:"
VERSION_MARKER_SIZE = 64  # reserved bytes at the start of .ptch's raw data
BACKUP_SUFFIX = ".original-backup"


def compute_build_hash(base_dir: Path | None = None) -> str:
    """Return a short SHA-256 fingerprint of the patcher's core source files."""
    import hashlib

    root = base_dir or Path(__file__).resolve().parent
    h = hashlib.sha256()
    for name in ("ois_patcher.py", "apply_data_fixes.py", "text_fixes.py", "gog_port.py"):
        p = root / name
        if not p.is_file():
            continue
        raw = p.read_bytes().replace(b"\r\n", b"\n")
        h.update(name.encode("utf-8") + b"\x00")
        h.update(raw + b"\x00")
    return h.hexdigest()[:8]


PATCHER_BUILD_ID = f"{PATCHER_VERSION}+{compute_build_hash()}"


def load_pe(data):
    return pefile.PE(data=bytes(data), fast_load=True)


def _file_offset(struct_obj) -> int:
    get_off = getattr(struct_obj, "get_file_offset", None)
    if callable(get_off):
        value = get_off()
        return int(value) if isinstance(value, (int, str, bytes)) else 0
    value = getattr(struct_obj, "FileOffset", 0)
    return int(value) if isinstance(value, (int, str, bytes)) else 0


def validate_pe(data, label):
    """Confirms a blob really is the 32-bit PE this tool knows how to
    patch, before anything is written anywhere. Returns (ok, reason).

    pefile raises a whole family of things on malformed input, not just
    PEFormatError -- a truncated file can surface as struct.error or an
    AttributeError from a header that never got parsed -- so this catches
    broadly and turns all of it into one readable sentence."""
    try:
        pe = load_pe(data)
    except Exception as e:
        return False, (f"{label} is not a Windows executable this tool can read ({e}). "
                       f"If this file is truncated or corrupt, use Steam's \"Verify integrity "
                       f"of game files\" to get a good copy.")
    opt = getattr(pe, "OPTIONAL_HEADER", None)
    if opt is None:
        pe.close()
        return False, f"{label}: could not read the PE optional header."
    try:
        image_base = opt.ImageBase
    except Exception as e:
        pe.close()
        return False, f"{label}: could not read the PE optional header ({e})."
    pe.close()
    if image_base != IMAGE_BASE:
        return False, (f"{label}: unexpected ImageBase {hex(image_base)} -- this doesn't look "
                       f"like the expected build.")
    return True, None


def va_to_offset(pe, va) -> int | None:
    rva = va - IMAGE_BASE
    for section in pe.sections:
        start = section.VirtualAddress
        end = start + max(section.Misc_VirtualSize, section.SizeOfRawData)
        if start <= rva < end:
            return rva - start + section.PointerToRawData
    return None


def _checked_offset(pe, va) -> int:
    off = va_to_offset(pe, va)
    if off is None:
        raise RuntimeError(f"VA {hex(va)} is not mapped in this executable")
    return off


def verify_site(data, pe, va, expected, label):
    """Returns the file offset if the bytes at `va` match `expected`, else
    None (printing a warning) -- callers must skip the patch on None."""
    off = va_to_offset(pe, va)
    if off is None:
        print(f"  [SKIP] {label}: VA {hex(va)} not mapped in this file")
        return None
    actual = bytes(data[off:off + len(expected)])
    if actual != expected:
        print(f"  [SKIP] {label}: byte mismatch at VA {hex(va)}")
        print(f"         got:      {actual.hex(' ').upper()}")
        print(f"         expected: {expected.hex(' ').upper()}")
        return None
    return off


def neutralize_relocations(data, pe, va, length, label):
    """Find and neutralize any base-relocation entries pointing into
    [va, va+length) -- overwriting bytes doesn't remove the loader's own
    fixup for them, which corrupts our patch at load time if the module
    doesn't load at its preferred base (confirmed it usually doesn't)."""
    IMAGE_REL_BASED_ABSOLUTE = 0
    rva = va - IMAGE_BASE
    conflicts = []
    if hasattr(pe, "DIRECTORY_ENTRY_BASERELOC"):
        for reloc in pe.DIRECTORY_ENTRY_BASERELOC:
            for entry in reloc.entries:
                if entry.type == 0:
                    continue
                if rva <= entry.rva < rva + length:
                    conflicts.append(entry)
    for entry in conflicts:
        file_off = _file_offset(entry.struct)
        struct.pack_into("<H", data, file_off, IMAGE_REL_BASED_ABSOLUTE)
    if conflicts:
        print(f"    neutralized {len(conflicts)} relocation entr{'y' if len(conflicts)==1 else 'ies'} in {label}'s patch range")


def _rel32_target(data, pe, va, opcode_len):
    """Absolute target of a rel32 call/jump whose opcode is `opcode_len` bytes long."""
    off = _checked_offset(pe, va)
    rel = struct.unpack_from("<i", data, off + opcode_len)[0]
    return va + opcode_len + 4 + rel


def _rel32(cave_va, at, target, opcode_len):
    """rel32 operand for a branch/call whose opcode starts at cave_va + at and is opcode_len bytes long."""
    return struct.pack("<i", target - (cave_va + at + opcode_len + 4))


def _fix_lists(server):
    """(applied, skipped) lists of the exe being patched."""
    return (SERVER_FIXES_APPLIED, SERVER_FIXES_SKIPPED) if server else (FIXES_APPLIED, FIXES_SKIPPED)


def _plugin_call(name, *args, default=None, **kwargs):
    """Calls personal_variants.<name>(...) when that optional plugin file exists and defines <name>;
    otherwise returns `default`. Only a missing personal_variants.py is tolerated: an ImportError
    raised from inside the plugin is a bug in it and is reported, not swallowed."""
    try:
        import personal_variants # pyright: ignore[reportMissingImports] (Due to how this is structured, personal_variants.py is optional and not shipped with this repo.)
    except ModuleNotFoundError as e:
        if e.name != "personal_variants":
            raise
        return default
    fn = getattr(personal_variants, name, None)
    return default if fn is None else fn(*args, **kwargs)


def bail(label, cave_cursor, server=False):
    """Records `label` as skipped and returns the unchanged cave cursor."""
    _fix_lists(server)[1].append(label)
    return cave_cursor


# ============================================================
# .ptch section setup -- adds a new PE section for the cave code below,
# then gives it real file-backed bytes to write into
# ============================================================

def read_version_marker(data, pe, ptch_section):
    """Returns the embedded patcher version string from an existing .ptch
    section's raw data, or None if it's missing/unparseable (e.g. a build
    from before this versioning existed, or an unrelated .ptch section)."""
    off = ptch_section.PointerToRawData
    if not off:
        return None
    marker = bytes(data[off:off + VERSION_MARKER_SIZE])
    if not marker.startswith(VERSION_MARKER_PREFIX):
        return None
    rest = marker[len(VERSION_MARKER_PREFIX):]
    nul = rest.find(b"\x00")
    if nul == -1:
        return None
    version = rest[:nul].decode("ascii", errors="replace")
    return version or None


def add_ptch_section(data) -> tuple[int, int, int]:
    pe = load_pe(data)

    existing_ptch = next((s for s in pe.sections if s.Name.rstrip(b"\x00") == b".ptch"), None)
    if existing_ptch is not None:
        found_version = read_version_marker(data, pe, existing_ptch)
        pe.close()
        if found_version == PATCHER_BUILD_ID:
            raise RuntimeError(
                f"This exe was already patched by this exact build (v{PATCHER_BUILD_ID}) -- nothing to do."
            )
        elif found_version is not None:
            raise RuntimeError(
                f"This exe was patched by an older/different build of this tool (v{found_version}); "
                f"you're running v{PATCHER_BUILD_ID}. Restore from <name>.original-backup and re-run "
                f"this script to upgrade to the current fixes."
            )
        else:
            raise RuntimeError(
                "This exe already has a .ptch section -- it looks like it's already "
                "been patched by this tool (an older release that predates version tracking) "
                "or something else using the same section name. Refusing to patch an "
                "already-patched file; restore from <name>.original-backup first if you "
                "want to re-patch from scratch."
            )

    file_header = getattr(pe, "FILE_HEADER", None)
    opt_header = getattr(pe, "OPTIONAL_HEADER", None)
    if file_header is None or opt_header is None:
        pe.close()
        raise RuntimeError("Missing PE file/optional headers.")

    file_header_off = _file_offset(file_header)
    file_offsets = getattr(file_header, "__field_offsets__", None) or {"NumberOfSections": 2}
    num_sections_off = file_header_off + file_offsets["NumberOfSections"]

    opt_header_off = _file_offset(opt_header)
    opt_offsets = getattr(opt_header, "__field_offsets__", None) or {"SizeOfImage": 56}
    size_of_image_off = opt_header_off + opt_offsets["SizeOfImage"]

    last_section = pe.sections[-1]
    last_header_off = _file_offset(last_section)
    new_header_off = last_header_off + 40
    first_raw_data_off = min(s.PointerToRawData for s in pe.sections if s.PointerToRawData > 0)
    if new_header_off + 40 > first_raw_data_off:
        pe.close()
        raise RuntimeError("Not enough spare room in the section header table to add .ptch")

    sa = int(opt_header.SectionAlignment)
    new_va = ((last_section.VirtualAddress + last_section.Misc_VirtualSize + sa - 1) // sa) * sa
    new_virtual_size = 0x1000
    new_size_of_image = ((new_va + new_virtual_size + sa - 1) // sa) * sa

    IMAGE_SCN_CNT_CODE = 0x00000020
    IMAGE_SCN_MEM_EXECUTE = 0x20000000
    IMAGE_SCN_MEM_READ = 0x40000000
    IMAGE_SCN_MEM_WRITE = 0x80000000
    characteristics = IMAGE_SCN_CNT_CODE | IMAGE_SCN_MEM_EXECUTE | IMAGE_SCN_MEM_READ | IMAGE_SCN_MEM_WRITE

    name_padded = b".ptch".ljust(8, b"\x00")
    new_section_header = struct.pack(
        "<8sIIIIIIHHI", name_padded, new_virtual_size, new_va,
        0, 0, 0, 0, 0, 0, characteristics,
    )
    existing = bytes(data[new_header_off:new_header_off + 40])
    if any(b != 0 for b in existing):
        pe.close()
        raise RuntimeError("Section header slot for .ptch isn't empty -- unexpected file layout")
    data[new_header_off:new_header_off + 40] = new_section_header

    old_num_sections = struct.unpack_from("<H", data, num_sections_off)[0]
    struct.pack_into("<H", data, num_sections_off, old_num_sections + 1)
    struct.pack_into("<I", data, size_of_image_off, new_size_of_image)
    pe.close()

    # Give it real file-backed bytes (it starts pure-virtual, zero-filled at
    # load, which the loader is fine with but we need actual file space to
    # write cave code into).
    pe2 = load_pe(data)
    ptch_section = [s for s in pe2.sections if s.Name.rstrip(b"\x00") == b".ptch"][0]
    opt2 = getattr(pe2, "OPTIONAL_HEADER", None)
    file_align = int(opt2.FileAlignment) if opt2 is not None else 0x200
    sec_hdr_off = _file_offset(ptch_section)
    pe2.close()

    CAVE_FILE_SIZE = 0x1000
    new_raw_data_offset = len(data)
    if new_raw_data_offset % file_align != 0:
        data.extend(b"\x00" * (file_align - (new_raw_data_offset % file_align)))
        new_raw_data_offset = len(data)
    data.extend(b"\x00" * CAVE_FILE_SIZE)

    size_of_raw_off = sec_hdr_off + 8 + 4 + 4
    pointer_to_raw_off = size_of_raw_off + 4
    struct.pack_into("<I", data, size_of_raw_off, CAVE_FILE_SIZE)
    struct.pack_into("<I", data, pointer_to_raw_off, new_raw_data_offset)

    version_marker = VERSION_MARKER_PREFIX + PATCHER_BUILD_ID.encode("ascii") + b"\x00"
    assert len(version_marker) <= VERSION_MARKER_SIZE, "PATCHER_BUILD_ID too long for the reserved marker space"
    data[new_raw_data_offset:new_raw_data_offset + len(version_marker)] = version_marker

    print(f"Added .ptch section: VA {hex(new_va + IMAGE_BASE)}, {CAVE_FILE_SIZE} bytes file-backed at offset {hex(new_raw_data_offset)}")
    print(f"Embedded version marker: v{PATCHER_BUILD_ID}")
    return new_va + IMAGE_BASE, new_raw_data_offset, CAVE_FILE_SIZE


# ============================================================
# Fix 1: Pirate Hunt spawn-selection bounds-check guard
# ============================================================

def fix_pirate_hunt(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Pirate Hunt crash guard"
    PATCH_SITE_VA, RESUME_VA, LOOP_EXIT_VA = 0x00408c17, 0x00408c1d, 0x00408ca3
    ERROR_STR_VA, CATEGORY_VA, LOG_FUNC_VA = 0x5e45f0, 0x5cfcfc, 0x00592da0

    expected = bytes([0x8D, 0x04, 0x76, 0x8B, 0x55, 0xA4])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x83, 0xFE, 0xFF]))
    jnz_pos = len(cave)
    emit(bytes([0x0F, 0x85, 0, 0, 0, 0]))
    call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offset = len(cave)
    emit(bytes([0x5B]))
    lea1_pos = len(cave)
    emit(bytes([0x8D, 0x83, 0, 0, 0, 0]))
    emit(bytes([0x50]))
    lea2_pos = len(cave)
    emit(bytes([0x8D, 0x83, 0, 0, 0, 0]))
    emit(bytes([0x50]))
    call2_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    emit(bytes([0x83, 0xC4, 0x08]))
    jmp1_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    resume_pos = len(cave)
    emit(bytes([0x8D, 0x04, 0x76]))
    emit(bytes([0x8B, 0x55, 0xA4]))
    jmp2_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    next_va = cave_va + next_offset

    struct.pack_into("<i", cave, jnz_pos + 2, (cave_va + resume_pos) - (cave_va + jnz_pos + 6))
    struct.pack_into("<i", cave, lea1_pos + 2, ERROR_STR_VA - next_va)
    struct.pack_into("<i", cave, lea2_pos + 2, CATEGORY_VA - next_va)
    struct.pack_into("<i", cave, call2_pos + 1, LOG_FUNC_VA - (cave_va + call2_pos + 5))
    struct.pack_into("<i", cave, jmp1_pos + 1, LOOP_EXIT_VA - (cave_va + jmp1_pos + 5))
    struct.pack_into("<i", cave, jmp2_pos + 1, RESUME_VA - (cave_va + jmp2_pos + 5))
    struct.pack_into("<i", cave, call_pos + 1, 0)

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0, 0x90])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    data[off:off + 6] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


def fix_pirate_hunt_format_string(data, pe):
    label = "Pirate Hunt crash guard #2 (\"duplicate ship-sets\" log call missing an argument)"
    STRING_VA = 0x5e4620
    ORIGINAL = b"%s duplicate ship-sets that need spawning."
    REPLACEMENT = b"Duplicate ship-sets need spawning."

    off = verify_site(data, pe, STRING_VA, ORIGINAL, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return

    padded = REPLACEMENT + b"\x00" * (len(ORIGINAL) - len(REPLACEMENT))
    data[off:off + len(ORIGINAL)] = padded

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 2: Music-track FMOD Sound leak
# ============================================================

def fix_music_leak(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Music player failure loop (FMOD Sound leak)"
    PATCH_SITE_VA, RESUME_VA, SOUND_RELEASE_VA = 0x00559fb0, 0x00559fb6, 0x005cf2dc

    expected = bytes([0x8B, 0x47, 0x50, 0x8D, 0x5F, 0x4C])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x83, 0x7F, 0x68, 0x00]))
    jz_pos = len(cave)
    emit(bytes([0x0F, 0x84, 0, 0, 0, 0]))
    emit(bytes([0xFF, 0x77, 0x68]))
    call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offset = len(cave)
    emit(bytes([0x58]))
    add_pos = len(cave)
    emit(bytes([0x05, 0, 0, 0, 0]))
    emit(bytes([0xFF, 0x10]))
    skip_pos = len(cave)
    emit(bytes([0x8B, 0x47, 0x50]))
    emit(bytes([0x8D, 0x5F, 0x4C]))
    jmp_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    next_va = cave_va + next_offset

    struct.pack_into("<i", cave, jz_pos + 2, (cave_va + skip_pos) - (cave_va + jz_pos + 6))
    struct.pack_into("<i", cave, add_pos + 1, SOUND_RELEASE_VA - next_va)
    struct.pack_into("<i", cave, call_pos + 1, 0)
    struct.pack_into("<i", cave, jmp_pos + 1, RESUME_VA - (cave_va + jmp_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0, 0x90])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    data[off:off + 6] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 3: correctWaypointsToFlyWith over-strict comparison
# ============================================================

def fix_burnvector_strict_compare(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Burn-vector spam #1 (over-strict waypoint comparison)"
    PATCH_SITE_VA, RESUME_VA, SKIP_VA = 0x00506d2a, 0x00506d44, 0x00506d67
    TARGET_X_OFF, TARGET_Y_OFF = 0xc8, 0xcc
    DIST_SQ_THRESHOLD = 0.25
    RELOC_TARGET_VA = 0x00506d35

    expected = bytes([0x8D, 0x8F, 0xC8, 0x00, 0x00, 0x00, 0x51, 0x8B, 0xC8,
                       0xFF, 0x15, 0xA4, 0xF4, 0x5C, 0x00,
                       0xC7, 0x45, 0xFC, 0xFF, 0xFF, 0xFF, 0xFF,
                       0x84, 0xC0, 0x75, 0x23])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0xF3, 0x0F, 0x10, 0x45, (-0x1c) & 0xFF]))
    emit(bytes([0xF3, 0x0F, 0x5C, 0x87]) + struct.pack("<i", TARGET_X_OFF))
    emit(bytes([0xF3, 0x0F, 0x59, 0xC0]))
    emit(bytes([0xF3, 0x0F, 0x10, 0x4D, (-0x18) & 0xFF]))
    emit(bytes([0xF3, 0x0F, 0x5C, 0x8F]) + struct.pack("<i", TARGET_Y_OFF))
    emit(bytes([0xF3, 0x0F, 0x59, 0xC9]))
    emit(bytes([0xF3, 0x0F, 0x58, 0xC1]))
    call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offset = len(cave)
    emit(bytes([0x5B]))
    comiss_pos = len(cave)
    emit(bytes([0x0F, 0x2F, 0x83, 0, 0, 0, 0]))
    jb_pos = len(cave)
    emit(bytes([0x0F, 0x82, 0, 0, 0, 0]))
    jmp_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    const_pos = len(cave)
    emit(struct.pack("<f", DIST_SQ_THRESHOLD))

    cave_va = ptch_va + cave_cursor
    next_va = cave_va + next_offset
    const_va = cave_va + const_pos

    struct.pack_into("<i", cave, call_pos + 1, 0)
    struct.pack_into("<i", cave, comiss_pos + 3, const_va - next_va)
    struct.pack_into("<i", cave, jb_pos + 2, SKIP_VA - (cave_va + jb_pos + 6))
    struct.pack_into("<i", cave, jmp_pos + 1, RESUME_VA - (cave_va + jmp_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    neutralize_relocations(data, pe, RELOC_TARGET_VA, 4, label)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 4: switchTravelState off-course check with 0/360 angle wrap
#
# Vanilla switchTravelState (0x00517195) checks whether the ship's bearing to
# the next waypoint differs from wp->targetAngle by more than 45 degrees and
# calls resetBurnVector() if so.  Previously this fix skipped the entire check
# to stop log spam, which meant ships that drifted or picked a bad burn angle
# after hitting a waypoint (e.g. Marco Tran turning 326 deg instead of 240 deg)
# flew straight through asteroid belts with zero course corrections.
#
# Instead, leave 0x00517195 intact and replace 0x00517221..0x00517254 with a
# position-independent check that:
#   1) skips recompute when wp->targetAngle < 0 (the -1.0 sentinel),
#   2) computes diff = abs(wp->targetAngle - bearing),
#   3) wraps diff to [0, 180] (if diff > 180: diff = 360 - diff), and
#   4) recomputes only when diff >= 45 degrees.
# ============================================================

def fix_burnvector_travelstate(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Burn-vector spam #2 (switchTravelState 0/360-wrapped off-course check)"
    PATCH_SITE_VA = 0x00517221
    RECOMPUTE_VA = 0x00517254
    EXIT_VA = 0x00517286

    expected = bytes.fromhex(
        "f30f104f10f30f101de41763000f2ecb9ff6c4447b1d660f5ac2"
        "f30f5cc80f57c00f2fc17604f30f59cb0f2f0d281763007232"
    )
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    # xmm1 = wp->targetAngle; if xmm1 < 0.0f -> skip (EXIT_VA)
    s += bytes.fromhex("f30f104f10")        # movss xmm1, [edi+0x10]
    s += bytes.fromhex("0f57c0")            # xorps xmm0, xmm0
    s += bytes.fromhex("0f2fc8")            # comiss xmm1, xmm0
    jb_exit_1 = len(s)
    s += b"\x72\x00"                        # jb .exit

    # xmm0 = (float)xmm2 (bearing_to_wp); xmm1 = abs(xmm1 - xmm0)
    s += bytes.fromhex("660f5ac2")          # cvtpd2ps xmm0, xmm2
    s += bytes.fromhex("f30f5cc8")          # subss xmm1, xmm0
    s += bytes.fromhex("0f57c0")            # xorps xmm0, xmm0
    s += bytes.fromhex("0f2fc1")            # comiss xmm0, xmm1
    jbe_pos = len(s)
    s += b"\x76\x00"                        # jbe .pos
    s += bytes.fromhex("b8000080bf")        # mov eax, -1.0f (0xbf800000)
    s += bytes.fromhex("660f6ed8")          # movd xmm3, eax
    s += bytes.fromhex("f30f59cb")          # mulss xmm1, xmm3
    pos_off = len(s)
    s[jbe_pos + 1] = pos_off - (jbe_pos + 2)

    # if xmm1 > 180.0f: xmm1 = 360.0f - xmm1
    s += bytes.fromhex("b800003443")        # mov eax, 180.0f (0x43340000)
    s += bytes.fromhex("660f6ed8")          # movd xmm3, eax
    s += bytes.fromhex("0f2fcb")            # comiss xmm1, xmm3
    jbe_cmp = len(s)
    s += b"\x76\x00"                        # jbe .cmp45
    s += bytes.fromhex("b80000b443")        # mov eax, 360.0f (0x43b40000)
    s += bytes.fromhex("660f6ec0")          # movd xmm0, eax
    s += bytes.fromhex("f30f5cc1")          # subss xmm0, xmm1
    s += bytes.fromhex("0f28c8")            # movaps xmm1, xmm0
    cmp_off = len(s)
    s[jbe_cmp + 1] = cmp_off - (jbe_cmp + 2)

    # if xmm1 < 45.0f -> .exit; else -> RECOMPUTE_VA
    s += bytes.fromhex("b800003442")        # mov eax, 45.0f (0x42340000)
    s += bytes.fromhex("660f6ed8")          # movd xmm3, eax
    s += bytes.fromhex("0f2fcb")            # comiss xmm1, xmm3
    jb_exit_2 = len(s)
    s += b"\x72\x00"                        # jb .exit
    s += b"\xE9" + struct.pack("<i", RECOMPUTE_VA - (stub_va + len(s) + 5))

    exit_off = len(s)
    s[jb_exit_1 + 1] = exit_off - (jb_exit_1 + 2)
    s[jb_exit_2 + 1] = exit_off - (jb_exit_2 + 2)
    s += b"\xE9" + struct.pack("<i", EXIT_VA - (stub_va + len(s) + 5))

    blob = bytes(s) + b"\x90" * (-len(s) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    redirect = b"\xE9" + struct.pack("<i", stub_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix 5: resetBurnVector numerical instability near singularity
# ============================================================

def fix_burnvector_singularity(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Burn-vector spam #3 (numerical instability / singularity)"
    PATCH_SITE_VA, RESUME_VA = 0x005170b7, 0x005170bf
    DIFF_X_EBP_OFF, DIFF_Y_EBP_OFF = -0x20, -0x1c
    MAG_SQ_THRESHOLD = 0.0001

    expected = bytes([0xF3, 0x0F, 0x11, 0x86, 0xCC, 0x02, 0x00, 0x00])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x53]))
    emit(bytes([0xF3, 0x0F, 0x10, 0x4D]) + struct.pack("<b", DIFF_X_EBP_OFF))
    emit(bytes([0xF3, 0x0F, 0x59, 0xC9]))
    emit(bytes([0xF3, 0x0F, 0x10, 0x55]) + struct.pack("<b", DIFF_Y_EBP_OFF))
    emit(bytes([0xF3, 0x0F, 0x59, 0xD2]))
    emit(bytes([0xF3, 0x0F, 0x58, 0xCA]))
    call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offset = len(cave)
    emit(bytes([0x5B]))
    comiss_pos = len(cave)
    emit(bytes([0x0F, 0x2F, 0x8B, 0, 0, 0, 0]))
    emit(bytes([0x5B]))
    jb_pos = len(cave)
    emit(bytes([0x72, 0]))
    emit(expected)
    skip_store_pos = len(cave)
    jmp_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    const_thresh_pos = len(cave)
    emit(struct.pack("<f", MAG_SQ_THRESHOLD))

    cave_va = ptch_va + cave_cursor
    next_va = cave_va + next_offset

    struct.pack_into("<i", cave, call_pos + 1, 0)
    struct.pack_into("<i", cave, comiss_pos + 3, (cave_va + const_thresh_pos) - next_va)
    jb_rel8 = skip_store_pos - (jb_pos + 2)
    assert -128 <= jb_rel8 <= 127
    cave[jb_pos + 1] = jb_rel8 & 0xFF
    struct.pack_into("<i", cave, jmp_pos + 1, RESUME_VA - (cave_va + jmp_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 6: Structure::getRoom logs an ERROR for a nonexistent room id even
# when a caller is only probing whether one exists (pure control flow,
# no cave)
# ============================================================

def fix_unknown_room_spam(data, pe):
    label = "\"Unknown room\" log spam cycling past a ship's last room"
    PATCH_SITE_VA, EXIT_VA = 0x0055a79d, 0x0055a7b9

    expected = bytes([
        0x83, 0x7E, 0x14, 0x10,
        0x72, 0x02,
        0x8B, 0x36,
        0x56,
        0x57,
        0x68, 0xC8, 0x5F, 0x62, 0x00,
        0x68, 0xFC, 0xFC, 0x5C, 0x00,
        0xE8, 0xEA, 0x85, 0x03, 0x00,
        0x83, 0xC4, 0x10,
    ])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, EXIT_VA - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 7: PDA-open crash guard -- ignore the "open tablet" command while a
# character's head-overlay portrait is mid-render (see BUG-009: the actual
# crash is a missing null-check inside libcocos2d.dll's batch renderer when
# two render-to-texture passes collide in the same frame; rather than patch
# the third-party engine DLL, this closes the only known trigger from the
# ois.exe side -- a one-byte reentrancy flag set for the duration of each
# character's portrait refresh, checked at the top of showTablet)
# ============================================================

def fix_pda_render_guard(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "PDA-open crash guard (ignore Tab while a character portrait is mid-render)"
    SET_SITE_VA, SET_RESUME_VA = 0x00537cb0, 0x00537cb5
    CLEAR_SITE_VA, CLEAR_RESUME_VA = 0x00538658, 0x00538662
    CHECK_SITE_VA, CHECK_RESUME_VA = 0x00530b90, 0x00530b97

    expected_set = bytes([0x55, 0x8B, 0xEC, 0x6A, 0xFF])
    off_set = verify_site(data, pe, SET_SITE_VA, expected_set, label + " (set site)")
    if off_set is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    expected_clear = bytes([0x8B, 0x4D, 0xF4, 0x64, 0x89, 0x0D, 0x00, 0x00, 0x00, 0x00])
    off_clear = verify_site(data, pe, CLEAR_SITE_VA, expected_clear, label + " (clear site)")
    if off_clear is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    expected_check = bytes([0x55, 0x8B, 0xEC, 0x83, 0xE4, 0xF8, 0x51])
    off_check = verify_site(data, pe, CHECK_SITE_VA, expected_check, label + " (check site)")
    if off_check is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    # shared reentrancy flag byte (zero-initialized -- the whole cave starts zeroed)
    flag_pos = len(cave)
    emit(bytes([0x00]))

    # --- block A: set flag=1, replay original 5 bytes, resume ---
    call_posA = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))            # CALL $+5
    next_offA = len(cave)
    emit(bytes([0x58]))                         # POP EAX -> PIC anchor
    movA_pos = len(cave)
    emit(bytes([0xC6, 0x80, 0, 0, 0, 0, 0x01]))  # MOV byte ptr [EAX+disp32],1
    emit(expected_set)
    jmpA_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    # --- block B: clear flag=0, replay original 10 bytes, resume ---
    call_posB = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offB = len(cave)
    emit(bytes([0x58]))
    movB_pos = len(cave)
    emit(bytes([0xC6, 0x80, 0, 0, 0, 0, 0x00]))  # MOV byte ptr [EAX+disp32],0
    emit(expected_clear)
    jmpB_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    # --- block C: if flag set, bail out (RET 4) ignoring the open-tablet
    # command entirely; else replay original 7 bytes and resume normally ---
    call_posC = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offC = len(cave)
    emit(bytes([0x58]))
    cmp_pos = len(cave)
    emit(bytes([0x80, 0xB8, 0, 0, 0, 0, 0x00]))  # CMP byte ptr [EAX+disp32],0
    jz_pos = len(cave)
    emit(bytes([0x74, 0]))                       # JZ do_normal
    emit(bytes([0xC2, 0x04, 0x00]))              # RET 0x4 (ignore the command)
    do_normal_pos = len(cave)
    emit(expected_check)
    jmpC_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    flag_va = cave_va + flag_pos

    struct.pack_into("<i", cave, call_posA + 1, 0)
    struct.pack_into("<i", cave, movA_pos + 2, flag_va - (cave_va + next_offA))
    struct.pack_into("<i", cave, jmpA_pos + 1, SET_RESUME_VA - (cave_va + jmpA_pos + 5))

    struct.pack_into("<i", cave, call_posB + 1, 0)
    struct.pack_into("<i", cave, movB_pos + 2, flag_va - (cave_va + next_offB))
    struct.pack_into("<i", cave, jmpB_pos + 1, CLEAR_RESUME_VA - (cave_va + jmpB_pos + 5))

    struct.pack_into("<i", cave, call_posC + 1, 0)
    struct.pack_into("<i", cave, cmp_pos + 2, flag_va - (cave_va + next_offC))
    jz_rel8 = do_normal_pos - (jz_pos + 2)
    assert -128 <= jz_rel8 <= 127
    cave[jz_pos + 1] = jz_rel8 & 0xFF
    struct.pack_into("<i", cave, jmpC_pos + 1, CHECK_RESUME_VA - (cave_va + jmpC_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirectA = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirectA, 1, (cave_va + call_posA) - (SET_SITE_VA + 5))
    data[off_set:off_set + len(expected_set)] = redirectA

    redirectB = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirectB, 1, (cave_va + call_posB) - (CLEAR_SITE_VA + 5))
    redirectB += b"\x90" * (len(expected_clear) - len(redirectB))
    data[off_clear:off_clear + len(expected_clear)] = redirectB

    redirectC = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirectC, 1, (cave_va + call_posC) - (CHECK_SITE_VA + 5))
    redirectC += b"\x90" * (len(expected_check) - len(redirectC))
    data[off_check:off_check + len(expected_check)] = redirectC

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 8: mail/PC terminal DEL command crash when the argument has no
# extension (e.g. "DEL NEWS"). The original DEL handler, on a name match,
# unconditionally reads the extension token (token[1]) of the split
# argument -- past the end of a one-element vector when no ".EXT" was
# typed -- and again after the match loop. Both reads crash or read
# garbage. Every command is protected in the shipped game ("cannot delete
# system file" for anything that matches), so DEL never deletes anything;
# this fix only removes the crash and reports the same protected message
# the developers' own code prints for the with-extension case.
#
# History: releases 0.3.0 through 0.3.8 also made DEL able to
# delete COM commands. That was a regression -- the original game never
# deleted anything -- and has been removed.
# ============================================================

def _emit_vector_count_gt1_check(emit, ebp_end=0xD8, ebp_begin=0xD4):
    """Emit: eax = (vec_end - vec_begin) / 24 ; cmp eax, 1 (flags for jbe)."""
    emit(bytes([0x8B, 0x4D, ebp_end]))                 # mov ecx,[ebp-0x28]
    emit(bytes([0x2B, 0x4D, ebp_begin]))               # sub ecx,[ebp-0x2c]
    emit(bytes([0xB8, 0xAB, 0xAA, 0xAA, 0x2A]))        # mov eax,0x2AAAAAAB
    emit(bytes([0xF7, 0xE9]))                          # imul ecx
    emit(bytes([0xC1, 0xFA, 0x02]))                    # sar edx,2
    emit(bytes([0x8B, 0xC2]))                          # mov eax,edx
    emit(bytes([0xC1, 0xE8, 0x1F]))                    # shr eax,31
    emit(bytes([0x03, 0xC2]))                          # add eax,edx
    emit(bytes([0x83, 0xF8, 0x01]))                    # cmp eax,1


def fix_del_command(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Mail terminal DEL crash on a name with no extension (+ DIR listing guard)"

    # --- site A: inside the match loop, on a name match ---
    SITE_A_VA, RESUME_A_VA, PROTECTED_MSG_VA = 0x00548f34, 0x00548f3a, 0x00548ff5
    expected_a = bytes([0x8B, 0x4F, 0x2C, 0x8D, 0x5F, 0x18])
    off_a = verify_site(data, pe, SITE_A_VA, expected_a, label + " (match branch)")
    if off_a is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # --- site B: after the loop, extension upper-casing pass ---
    SITE_B_VA, RESUME_B_VA, SKIP_B_VA = 0x005490ae, 0x005490b4, 0x0054910c
    expected_b = bytes([0x8B, 0x4F, 0x2C, 0x8D, 0x5F, 0x18])
    off_b = verify_site(data, pe, SITE_B_VA, expected_b, label + " (post-loop)")
    if off_b is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # Site A: <=1 token -> print the protected message (the original code's
    # own block at PROTECTED_MSG_VA); otherwise replay the two displaced
    # instructions and continue as the original did.
    cave = bytearray()
    def emit(b): cave.extend(b)
    _emit_vector_count_gt1_check(emit)
    jbe_pos = len(cave)
    emit(bytes([0x76, 0]))                             # jbe -> protected
    emit(expected_a)                                   # replay displaced instrs
    jmp_resume_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    protected_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    jbe_rel8 = protected_pos - (jbe_pos + 2)
    assert -128 <= jbe_rel8 <= 127
    cave[jbe_pos + 1] = jbe_rel8 & 0xFF
    struct.pack_into("<i", cave, jmp_resume_pos + 1, RESUME_A_VA - (cave_va + jmp_resume_pos + 5))
    struct.pack_into("<i", cave, protected_pos + 1, PROTECTED_MSG_VA - (cave_va + protected_pos + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (SITE_A_VA + 5))
    redirect += b"\x90" * (6 - len(redirect))
    data[off_a:off_a + 6] = redirect
    cave_cursor += len(cave)

    # Site B: <=1 token -> skip the extension pass entirely.
    cave2 = bytearray()
    def emit2(b): cave2.extend(b)
    _emit_vector_count_gt1_check(emit2)
    jbe_pos2 = len(cave2)
    emit2(bytes([0x76, 0]))
    emit2(expected_b)
    jmp_resume_pos2 = len(cave2)
    emit2(bytes([0xE9, 0, 0, 0, 0]))
    skip_pos2 = len(cave2)
    emit2(bytes([0x8B, 0x7D, 0xD4]))                   # mov edi,[ebp-0x2c]
    jmp_skip_pos2 = len(cave2)
    emit2(bytes([0xE9, 0, 0, 0, 0]))

    cave_va2 = ptch_va + cave_cursor
    jbe_rel8 = skip_pos2 - (jbe_pos2 + 2)
    assert -128 <= jbe_rel8 <= 127
    cave2[jbe_pos2 + 1] = jbe_rel8 & 0xFF
    struct.pack_into("<i", cave2, jmp_resume_pos2 + 1, RESUME_B_VA - (cave_va2 + jmp_resume_pos2 + 5))
    struct.pack_into("<i", cave2, jmp_skip_pos2 + 1, SKIP_B_VA - (cave_va2 + jmp_skip_pos2 + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave2)] = cave2

    redirect2 = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect2, 1, cave_va2 - (SITE_B_VA + 5))
    redirect2 += b"\x90" * (6 - len(redirect2))
    data[off_b:off_b + 6] = redirect2
    cave_cursor += len(cave2)

    # --- cmd_DIR listing loop skips zero-length (emptied) entries ---
    PATCH_SITE_VA3, RESUME_VA3, EXIT_VA3 = 0x00548530, 0x00548535, 0x0054859a
    expected3 = bytes([0x83, 0x7C, 0x33, 0x14, 0x10])
    off3 = verify_site(data, pe, PATCH_SITE_VA3, expected3, label + " (DIR listing)")
    if off3 is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave3 = bytearray()
    def emit3(b): cave3.extend(b)

    emit3(bytes([0x83, 0x7C, 0x33, 0x10, 0x00]))
    jnz_pos3 = len(cave3)
    emit3(bytes([0x0F, 0x85, 0, 0, 0, 0]))
    emit3(bytes([0x8B, 0x4D, 0xEC]))
    emit3(bytes([0xFF, 0x45, 0xF0]))
    emit3(bytes([0x83, 0xC3, 0x78]))
    emit3(bytes([0x8B, 0x79, 0x48]))
    emit3(bytes([0x8B, 0x71, 0x44]))
    emit3(bytes([0xB8, 0x89, 0x88, 0x88, 0x88]))
    emit3(bytes([0x8B, 0xCF]))
    emit3(bytes([0x2B, 0xCE]))
    emit3(bytes([0xF7, 0xE9]))
    emit3(bytes([0x03, 0xD1]))
    emit3(bytes([0xC1, 0xFA, 0x06]))
    emit3(bytes([0x8B, 0xC2]))
    emit3(bytes([0xC1, 0xE8, 0x1F]))
    emit3(bytes([0x03, 0xC2]))
    emit3(bytes([0x39, 0x45, 0xF0]))
    jc_pos3 = len(cave3)
    emit3(bytes([0x0F, 0x82, 0, 0, 0, 0]))
    jmp_exit_pos3 = len(cave3)
    emit3(bytes([0xE9, 0, 0, 0, 0]))
    replay_pos3 = len(cave3)
    emit3(bytes([0x83, 0x7C, 0x33, 0x14, 0x10]))
    jmp_resume_pos3 = len(cave3)
    emit3(bytes([0xE9, 0, 0, 0, 0]))

    cave_va3 = ptch_va + cave_cursor
    struct.pack_into("<i", cave3, jnz_pos3 + 2, replay_pos3 - (jnz_pos3 + 6))
    struct.pack_into("<i", cave3, jc_pos3 + 2, PATCH_SITE_VA3 - (cave_va3 + jc_pos3 + 6))
    struct.pack_into("<i", cave3, jmp_exit_pos3 + 1, EXIT_VA3 - (cave_va3 + jmp_exit_pos3 + 5))
    struct.pack_into("<i", cave3, jmp_resume_pos3 + 1, RESUME_VA3 - (cave_va3 + jmp_resume_pos3 + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave3)] = cave3

    redirect3 = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect3, 1, cave_va3 - (PATCH_SITE_VA3 + 5))
    data[off3:off3 + 5] = redirect3

    cave_cursor += len(cave3)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 10: Full Stop, while docked, silently undocks the ship in every
# system's eyes except the game's own dock/undock bookkeeping (BUG-022).
# Ship::allStop unconditionally clears the docking-process state field as
# part of "come to a stop" -- every system gated on the general
# ShipData::checkIsDocked/checkNotDocked predicate (reactor start, waypoint
# plotting, plausibly more) immediately starts behaving as if the ship
# weren't docked, with no fee, no undocking permission check, and no
# airlock requirement ever evaluated, because the real Undock command never
# runs. Fix: skip that one write when the ship is still genuinely docked
# (checked via ship+0x178, the real docked-with pointer, confirmed via live
# repro to stay unchanged throughout the exploit) -- every other caller of
# allStop on a genuinely non-docked ship is unaffected.
# ============================================================

def fix_allstop_docked_writeguard(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Full Stop while docked silently undocks the ship (no fee/permission/airlock check)"
    PATCH_SITE_VA, RESUME_VA = 0x00519666, 0x00519670
    DOCKED_WITH_CHECK = bytes([0x83, 0xBE, 0x78, 0x01, 0x00, 0x00, 0x00])  # CMP dword ptr[ESI+0x178],0

    expected = bytes([0xC7, 0x86, 0xD4, 0x00, 0x00, 0x00, 0x01, 0x00, 0x00, 0x00])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(DOCKED_WITH_CHECK)
    jne_pos = len(cave)
    emit(bytes([0x75, 0]))
    emit(expected)
    skip_pos = len(cave)
    jmp_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    jne_rel8 = skip_pos - (jne_pos + 2)
    assert -128 <= jne_rel8 <= 127
    cave[jne_pos + 1] = jne_rel8 & 0xFF
    struct.pack_into("<i", cave, jmp_pos + 1, RESUME_VA - (cave_va + jmp_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 11: a save (or hand-edited ship data) referencing a module identifier
# that no longer resolves -- e.g. the pre-rename LADAR ids this same
# project's own BUG-018 fix renamed -- crashes on load, or (with only half
# this fix applied) hangs instead (BUG-023). Two independent bugs, both
# needed together:
#
#   (a) V12::loadShip dereferences V10::readShipModule's return value with
#       no null check -- an unresolvable identifier is a guaranteed
#       NULL-pointer crash.
#   (b) V10::readShipModule's own failure path (which already correctly
#       detects and logs the bad identifier) returns immediately after
#       just the identifier string, never consuming the 339 bytes of
#       trailing per-module data a resolved module's read would have --
#       permanently desyncing the save file's read position for every
#       remaining module and everything read after it. Fixing only (a)
#       replaces the crash with a hang instead (confirmed live) as the
#       desync cascades into a corrupted downstream loop count.
#
# Fixing both: the ship simply loads with that one module slot left empty,
# everything else -- remaining modules, contracts, gameplay -- unaffected.
# ============================================================

def fix_readshipmodule_unresolvable_identifier(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Save-load crash/hang when a module identifier no longer resolves"

    # --- (a): null-check the resolved module pointer before using it ---
    PATCH_SITE_VA, RESUME_VA, CONTINUE_VA = 0x004bf657, 0x004bf65c, 0x004bf67d
    expected = bytes([0x8B, 0xF0, 0x8A, 0x46, 0x63])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label + " (null-check site)")
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x8B, 0xF0]))
    emit(bytes([0x85, 0xF6]))
    jne_pos = len(cave)
    emit(bytes([0x75, 0]))
    jmp_continue_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    not_null_pos = len(cave)
    emit(bytes([0x8A, 0x46, 0x63]))
    jmp_resume_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    jne_rel8 = not_null_pos - (jne_pos + 2)
    assert -128 <= jne_rel8 <= 127
    cave[jne_pos + 1] = jne_rel8 & 0xFF
    struct.pack_into("<i", cave, jmp_continue_pos + 1, CONTINUE_VA - (cave_va + jmp_continue_pos + 5))
    struct.pack_into("<i", cave, jmp_resume_pos + 1, RESUME_VA - (cave_va + jmp_resume_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    assert len(redirect) == len(expected)
    data[off:off + len(expected)] = redirect

    cave_cursor += len(cave)

    # --- (b): keep the save file's read position in sync on that same
    # failure path, by discard-reading the same 339 bytes a resolved
    # module's read would have consumed ---
    PATCH_SITE_VA2, EXIT_VA2 = 0x004c07ee, 0x004c0a0e
    FREAD_IAT_VA = 0x005cf288  # confirmed via pefile's own import table
    DISCARD_SIZE = 339

    expected2 = bytes([0x33, 0xDB, 0xE9]) + struct.pack("<i", EXIT_VA2 - (PATCH_SITE_VA2 + 2 + 5))
    off2 = verify_site(data, pe, PATCH_SITE_VA2, expected2, label + " (stream-sync site)")
    if off2 is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave2 = bytearray()
    def emit2(b): cave2.extend(b)

    call_pos = len(cave2)
    emit2(bytes([0xE8, 0, 0, 0, 0]))
    emit2(bytes([0x58]))
    add_pos = len(cave2)
    emit2(bytes([0x05, 0, 0, 0, 0]))
    emit2(bytes([0x81, 0xEC]) + struct.pack("<I", DISCARD_SIZE))
    emit2(bytes([0x8B, 0xCC]))
    emit2(bytes([0x53]))
    emit2(bytes([0x6A, 0x01]))
    emit2(bytes([0x68]) + struct.pack("<I", DISCARD_SIZE))
    emit2(bytes([0x51]))
    emit2(bytes([0xFF, 0x10]))
    emit2(bytes([0x83, 0xC4, 0x10]))
    emit2(bytes([0x81, 0xC4]) + struct.pack("<I", DISCARD_SIZE))
    emit2(bytes([0x33, 0xDB]))
    jmp_pos2 = len(cave2)
    emit2(bytes([0xE9, 0, 0, 0, 0]))

    cave_va2 = ptch_va + cave_cursor
    anchor_va = cave_va2 + call_pos + 5
    struct.pack_into("<i", cave2, add_pos + 1, FREAD_IAT_VA - anchor_va)
    struct.pack_into("<i", cave2, jmp_pos2 + 1, EXIT_VA2 - (cave_va2 + jmp_pos2 + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave2)] = cave2

    redirect2 = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect2, 1, cave_va2 - (PATCH_SITE_VA2 + 5))
    redirect2 += b"\x90" * (len(expected2) - len(redirect2))
    data[off2:off2 + len(expected2)] = redirect2

    cave_cursor += len(cave2)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 12: Commodities Trading Terminal shows a garbled "not enough pod
# space" error for a good that needs a special cargo pod (radiation-shielded
# or temperature-controlled) when there isn't enough free space in it.
#
# TradeEngine::currentCommodityPurchaseValid has two call sites for this
# error that use a two-`%s` format string ("%s`^Error: not enough `!%s
# `^space in your hold."). Both push the pod-type-name lookup and the
# market-price-comparison note in the wrong order for cdecl's right-to-left
# argument convention: the pod name lands in the leading `%s` (prepended
# before "Error:") and the price note lands inside "not enough ___ space in
# your hold." where the pod name belongs. A simpler sibling call site in the
# same function (single-`%s` template, used in an earlier pre-price check)
# puts the pod name in the right slot, confirming that's the intended
# position.
#
# Can't just reorder the two existing PUSH instructions in place: the
# pod-name table lookup (PUSH dword ptr [reg*4+0x5dfa98]) embeds an
# absolute address with its own base-relocation entry, and physically
# moving it to a new file offset would leave that entry pointing at the
# wrong bytes. Instead, cave-replace both push sequences with a
# PIC-addressed version (the usual CALL $+5/POP/ADD trick to get the
# table's base into a scratch register, then a register-relative
# [base_reg + index_reg*4] dereference -- no embedded absolute address, so
# no new relocation entry needed) that pushes the two values in the
# corrected order. See BUGS.md BUG-029 and docs/trading-terminal.md.
# ============================================================

def fix_trade_pod_error_args(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Trading terminal garbled error when a shielded/temp-controlled good won't fit"
    TABLE_VA = 0x005dfa98  # pod-type-name string lookup table

    # --- site 1: strUsingArgs call site (builds the error into a member
    # string without an immediate on-screen display) ---
    SITE1_VA, SITE1_RESUME_VA = 0x0048a50f, 0x0048a517
    expected1 = bytes([
        0x50,                                       # PUSH EAX               (price note)
        0xFF, 0x34, 0x8D, 0x98, 0xFA, 0x5D, 0x00,   # PUSH dword ptr [ECX*4+0x5dfa98]  (pod name)
    ])
    off1 = verify_site(data, pe, SITE1_VA, expected1, label + " (site 1)")
    if off1 is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # --- site 2: TextEngine::addLinef call site (displays immediately) ---
    SITE2_VA, SITE2_RESUME_VA = 0x0048a578, 0x0048a583
    expected2 = bytes([
        0x50,                                       # PUSH EAX               (price note)
        0x8B, 0x47, 0x5C,                           # MOV EAX,[EDI+0x5c]     (pod-type index)
        0xFF, 0x34, 0x85, 0x98, 0xFA, 0x5D, 0x00,   # PUSH dword ptr [EAX*4+0x5dfa98]  (pod name)
    ])
    off2 = verify_site(data, pe, SITE2_VA, expected2, label + " (site 2)")
    if off2 is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, SITE1_VA, len(expected1), label + " (site 1)")
    neutralize_relocations(data, pe, SITE2_VA, len(expected2), label + " (site 2)")

    # --- cave 1 ---
    cave1 = bytearray()
    def emit1(b): cave1.extend(b)

    call_pos1 = len(cave1)
    emit1(bytes([0xE8, 0, 0, 0, 0]))            # CALL $+5
    next1_off = len(cave1)
    emit1(bytes([0x5A]))                         # POP EDX -> PIC anchor
    add_pos1 = len(cave1)
    emit1(bytes([0x81, 0xC2, 0, 0, 0, 0]))       # ADD EDX, delta -> EDX = TABLE_VA
    emit1(bytes([0xFF, 0x34, 0x8A]))             # PUSH dword ptr [EDX+ECX*4]  (pod name, pushed first)
    emit1(bytes([0x50]))                         # PUSH EAX                    (price note, pushed second)
    jmp_pos1 = len(cave1)
    emit1(bytes([0xE9, 0, 0, 0, 0]))             # JMP SITE1_RESUME_VA

    cave1_va = ptch_va + cave_cursor
    struct.pack_into("<i", cave1, call_pos1 + 1, 0)
    struct.pack_into("<i", cave1, add_pos1 + 2, TABLE_VA - (cave1_va + next1_off))
    struct.pack_into("<i", cave1, jmp_pos1 + 1, SITE1_RESUME_VA - (cave1_va + jmp_pos1 + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave1)] = cave1
    cave_cursor += len(cave1)

    redirect1 = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect1, 1, cave1_va - (SITE1_VA + 5))
    redirect1 += b"\x90" * (len(expected1) - len(redirect1))
    data[off1:off1 + len(expected1)] = redirect1

    # --- cave 2 ---
    cave2 = bytearray()
    def emit2(b): cave2.extend(b)

    emit2(bytes([0x8B, 0x4F, 0x5C]))             # MOV ECX,[EDI+0x5c]  (pod-type index)
    call_pos2 = len(cave2)
    emit2(bytes([0xE8, 0, 0, 0, 0]))             # CALL $+5
    next2_off = len(cave2)
    emit2(bytes([0x5A]))                          # POP EDX -> PIC anchor
    add_pos2 = len(cave2)
    emit2(bytes([0x81, 0xC2, 0, 0, 0, 0]))        # ADD EDX, delta -> EDX = TABLE_VA
    emit2(bytes([0xFF, 0x34, 0x8A]))              # PUSH dword ptr [EDX+ECX*4]  (pod name, pushed first)
    emit2(bytes([0x50]))                          # PUSH EAX                    (price note, pushed second)
    jmp_pos2 = len(cave2)
    emit2(bytes([0xE9, 0, 0, 0, 0]))              # JMP SITE2_RESUME_VA

    cave2_va = ptch_va + cave_cursor
    struct.pack_into("<i", cave2, call_pos2 + 1, 0)
    struct.pack_into("<i", cave2, add_pos2 + 2, TABLE_VA - (cave2_va + next2_off))
    struct.pack_into("<i", cave2, jmp_pos2 + 1, SITE2_RESUME_VA - (cave2_va + jmp_pos2 + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave2)] = cave2
    cave_cursor += len(cave2)

    redirect2 = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect2, 1, cave2_va - (SITE2_VA + 5))
    redirect2 += b"\x90" * (len(expected2) - len(redirect2))
    data[off2:off2 + len(expected2)] = redirect2

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 13: "Quit to OS"/"Quit to Menu" never actually close/exit the game
# when connected as a LAN client -- the pause-menu click handler
# (Screen_Custom::clickOnObject) routes every command to the server while
# networked, and QUIT_TO_MENU/QUIT_TO_OS were never carved out of that
# routing even though they're purely client-local UI actions. The server
# runs its own local quit handler and shuts down cleanly (hence it looking
# "fixed" from the server side), but the client that actually clicked the
# button never runs its own handler and just sits on the pause menu.
#
# Fix: check the clicked command's id right where the function commits to
# the "networked, send to server" branch. For QUIT_TO_MENU (0xc2) or
# QUIT_TO_OS (0xc3), disconnect from the server first (via
# NetworkClient::disconnectFromServer directly -- the "official"
# doDisconnectFromServer wrapper gates on a UI submenu flag that's
# irrelevant here and silently no-ops from the plain pause menu), then jump
# into the same local-dispatch path the function already uses when not
# networked at all. Every other command id falls through to the original
# send-to-server behavior, byte for byte unchanged. See BUGS.md BUG-012.
# ============================================================

def fix_quit_networked_disconnect(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Quit to OS/Menu never closes the game while connected as a LAN client"
    PATCH_SITE_VA = 0x005461bc
    NOT_NETWORKED_LOCAL_DISPATCH_VA = 0x0054620e
    ORIGINAL_FALLBACK_TAKEN_VA = 0x005461d4
    ORIGINAL_FALLBACK_NOTTAKEN_VA = 0x005461c5
    GET_NETWORKCLIENT_INSTANCE_VA = 0x00402550
    NETWORKCLIENT_DISCONNECT_VA = 0x0041b170
    SINGLETON_CACHE_VA = 0x0065e400
    QUIT_TO_MENU_CMD_ID = 0xc2
    QUIT_TO_OS_CMD_ID = 0xc3

    expected = bytes([0x83, 0x3D, 0x00, 0xE4, 0x65, 0x00, 0x00, 0x75, 0x0F])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # the original CMP embeds SINGLETON_CACHE_VA as an absolute address
    # (within the first 7 of these 9 bytes) -- has its own reloc entry
    neutralize_relocations(data, pe, PATCH_SITE_VA, 7, label)

    cave = bytearray()
    def emit(b): cave.extend(b)

    cave_va = ptch_va + cave_cursor

    anchor_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))            # CALL $+5
    emit(bytes([0x5A]))                         # POP EDX -> PIC anchor
    anchor_va = cave_va + anchor_pos + 5
    delta_sub_pos = len(cave)
    emit(bytes([0x81, 0xEA, 0, 0, 0, 0]))       # SUB EDX, anchor_va -> EDX = runtime delta
    struct.pack_into("<i", cave, delta_sub_pos + 2, anchor_va)

    emit(bytes([0x8B, 0x84, 0x3E, 0x28, 0x01, 0x00, 0x00]))  # MOV EAX,[ESI+EDI*1+0x128] (clicked cmd id)

    do_quit_fixups = []
    emit(bytes([0x3D]) + struct.pack("<I", QUIT_TO_MENU_CMD_ID))  # CMP EAX, 0xc2
    jz1_pos = len(cave)
    emit(bytes([0x0F, 0x84, 0, 0, 0, 0]))       # JZ do_quit
    do_quit_fixups.append(jz1_pos)

    emit(bytes([0x3D]) + struct.pack("<I", QUIT_TO_OS_CMD_ID))    # CMP EAX, 0xc3
    jz2_pos = len(cave)
    emit(bytes([0x0F, 0x84, 0, 0, 0, 0]))       # JZ do_quit
    do_quit_fixups.append(jz2_pos)

    # not a quit command: replay the original two instructions, PIC-corrected
    emit(bytes([0x8D, 0x8A]) + struct.pack("<i", SINGLETON_CACHE_VA))  # LEA ECX,[EDX+SINGLETON_CACHE_VA]
    emit(bytes([0x83, 0x39, 0x00]))             # CMP dword ptr [ECX],0
    jnz_fallback_pos = len(cave)
    emit(bytes([0x0F, 0x85, 0, 0, 0, 0]))       # JNZ ORIGINAL_FALLBACK_TAKEN_VA
    jmp_fallback_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))             # JMP ORIGINAL_FALLBACK_NOTTAKEN_VA

    # do_quit: disconnect from the server, then run the existing local-dispatch path
    do_quit_pos = len(cave)
    getinstance_call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))             # CALL GET_NETWORKCLIENT_INSTANCE_VA
    emit(bytes([0x8B, 0xC8]))                    # MOV ECX, EAX
    disconnect_call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))             # CALL NETWORKCLIENT_DISCONNECT_VA
    jmp_local_dispatch_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))             # JMP NOT_NETWORKED_LOCAL_DISPATCH_VA

    for pos in do_quit_fixups:
        struct.pack_into("<i", cave, pos + 2, (cave_va + do_quit_pos) - (cave_va + pos + 6))
    struct.pack_into("<i", cave, jnz_fallback_pos + 2, ORIGINAL_FALLBACK_TAKEN_VA - (cave_va + jnz_fallback_pos + 6))
    struct.pack_into("<i", cave, jmp_fallback_pos + 1, ORIGINAL_FALLBACK_NOTTAKEN_VA - (cave_va + jmp_fallback_pos + 5))
    struct.pack_into("<i", cave, getinstance_call_pos + 1, GET_NETWORKCLIENT_INSTANCE_VA - (cave_va + getinstance_call_pos + 5))
    struct.pack_into("<i", cave, disconnect_call_pos + 1, NETWORKCLIENT_DISCONNECT_VA - (cave_va + disconnect_call_pos + 5))
    struct.pack_into("<i", cave, jmp_local_dispatch_pos + 1, NOT_NETWORKED_LOCAL_DISPATCH_VA - (cave_va + jmp_local_dispatch_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    data[off:off + 5] = redirect
    data[off + 5:off + 7] = bytes([0x90, 0x90])  # NOP the 2 leftover bytes of the clobbered CMP;
                                                   # the original JNZ at +7 stays but is now dead code

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 14: client crashes intermittently while dragging an installed addon
# from one component's addon slot onto another slot in the engineering
# repair screen. ShipInterface::doEngMoveComponent bounds-checks its
# destination slot index but not its source, which UI_ModuleRepair::
# dragOnto encodes the same way (main_slot_index + 100 for an addon-slot
# icon) -- an addon-sourced drag lets an unchecked index 400+ bytes past
# the module's 20-slot main-component array get read as a component
# pointer and dereferenced, the actual crash.
#
# An addon-to-* move isn't implemented anywhere in this function (it only
# ever touches the main-component array), so the correct, minimal fix
# mirrors what the destination side already does when *it's* addon-encoded:
# reject cleanly, no error message, no sound -- not a feature add, just
# closing the same gap the destination side was already closed on. See
# BUGS.md BUG-027 and docs/module-repair-system.md.
# ============================================================

def fix_addon_move_oob(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Crash dragging an installed addon between module slots (repair screen)"
    PATCH_SITE_VA = 0x004e103b
    RESUME_VA = 0x004e1041   # source < 100: stock code continues exactly as compiled
    SKIP_VA = 0x004e1144     # source >= 100: same shared tail the dest>=100 check already uses

    expected = bytes([
        0x8B, 0x4E, 0x0C,   # MOV ECX,[ESI+0xc]
        0x8D, 0x42, 0x01,   # LEA EAX,[EDX+0x1]
    ])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x83, 0x7D, 0x10, 0x64]))        # CMP dword ptr [EBP+0x10],0x64
    jge_pos = len(cave)
    emit(bytes([0x0F, 0x8D, 0, 0, 0, 0]))        # JGE SKIP_VA
    emit(expected)                                # replay the two overwritten instructions
    jmp_resume_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))              # JMP RESUME_VA

    cave_va = ptch_va + cave_cursor
    struct.pack_into("<i", cave, jge_pos + 2, SKIP_VA - (cave_va + jge_pos + 6))
    struct.pack_into("<i", cave, jmp_resume_pos + 1, RESUME_VA - (cave_va + jmp_resume_pos + 5))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 15: deleting an email in the PC terminal's MAIL app (D, D) then
# quitting (Q) leaves a frozen copy of the email list above the CMD> prompt,
# with the just-deleted email back at the top. TextEngine::showList stashes
# the terminal's display lines into a backup vector before drawing a list,
# and finishShowingList restores them on Q -- but showList did the stash
# unconditionally, so re-showing the list while it was already open (the
# delete path redraws it) overwrote the backup with the pre-delete list,
# which Q then "restored". Fix: skip the stash while the backup still holds
# an unrestored scrollback (non-empty; finishShowingList always empties it).
# See BUGS.md BUG-021.
# ============================================================

def fix_showlist_backup_clobber(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Deleted email reappears in the MAIL terminal after quitting"
    PATCH_SITE_VA = 0x0042cffc
    DO_SAVE_VA = 0x0042d006    # original backup.assign(display) call
    SKIP_SAVE_VA = 0x0042d016  # original "skip the save" target

    expected = bytes([
        0x8B, 0x76, 0x08,   # MOV ESI,[ESI+0x8]    (display vector*)
        0x8D, 0x4F, 0x0C,   # LEA ECX,[EDI+0xc]    (&backup)
        0x3B, 0xCE,         # CMP ECX,ESI
        0x74, 0x10,         # JZ  0x0042d016
    ])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, PATCH_SITE_VA, len(expected), label)

    cave = bytearray()
    fixups = []
    def emit(b): cave.extend(b)
    def emit_rel32(prefix, target):
        emit(prefix + b"\x00\x00\x00\x00"); fixups.append((len(cave) - 4, target))

    emit(expected[:8])                        # replay MOV / LEA / CMP
    emit_rel32(b"\x0F\x84", SKIP_SAVE_VA)     # JZ  skip                 (original)
    emit(bytes([0x50]))                       # PUSH EAX
    emit(bytes([0x8B, 0x41, 0x04]))           # MOV EAX,[ECX+0x4]        backup.end
    emit(bytes([0x3B, 0x01]))                 # CMP EAX,[ECX]            backup.begin
    emit(bytes([0x58]))                       # POP EAX                  (flags untouched)
    emit_rel32(b"\x0F\x85", SKIP_SAVE_VA)     # JNZ skip -- backup holds an unrestored scrollback
    emit_rel32(b"\xE9", DO_SAVE_VA)           # JMP do the original save

    cave_va = ptch_va + cave_cursor
    for pos, target in fixups:
        struct.pack_into("<i", cave, pos, target - (cave_va + pos + 4))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)

    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    redirect += b"\x90" * (len(expected) - len(redirect))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 16: the last row of the Input Configuration key-binding list (PDA and
# main menu -- "Decrease Main Drive Power") can never be scrolled into view.
# UI_Sheet's row count (this+0x440) is height/12 minus the selecttext prompt
# row, but render spends row 0 on the titles header while every scroll check
# treats the count as data rows, so scrolling always stops one short. Fix:
# subtract the header row in the constructor too (in place), and have
# render's row loop run one extra row when there's a header (small cave).
# See BUGS.md BUG-030 (GitHub issue #27).
# ============================================================

def fix_sheet_last_row(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Last key binding hidden in the Input Configuration list"

    # --- site A: UI_Sheet::UI_Sheet row count, rewritten in place ---
    SITEA_VA = 0x0058a6a3
    expectedA = bytes([
        0x80, 0xBF, 0x55, 0x04, 0x00, 0x00, 0x00,   # CMP byte ptr [EDI+0x455],0   (selecttext)
        0x74, 0x09,                                 # JZ  0x0058a6b5
        0x8D, 0x46, 0xFF,                           # LEA EAX,[ESI-1]
        0x89, 0x87, 0x40, 0x04, 0x00, 0x00,         # MOV [EDI+0x440],EAX
    ])
    offA = verify_site(data, pe, SITEA_VA, expectedA, label + " (row count)")
    if offA is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # --- site B: UI_Sheet::render row-loop bound ---
    SITEB_VA = 0x0058b2fc
    LOOP_HEAD_VA = 0x0058ac53
    LOOP_EXIT_VA = 0x0058b308
    expectedB = bytes([
        0x3B, 0xB7, 0x40, 0x04, 0x00, 0x00,         # CMP ESI,[EDI+0x440]
        0x0F, 0x8C, 0x4B, 0xF9, 0xFF, 0xFF,         # JL  0x0058ac53
    ])
    offB = verify_site(data, pe, SITEB_VA, expectedB, label + " (render loop)")
    if offB is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    neutralize_relocations(data, pe, SITEA_VA, len(expectedA), label + " (row count)")
    neutralize_relocations(data, pe, SITEB_VA, len(expectedB), label + " (render loop)")

    # [EDI+0x440] already holds height/12 here; both flag bytes are only
    # ever 0 or 1, adjacent at +0x454 (titles) / +0x455 (selecttext).
    data[offA:offA + len(expectedA)] = bytes([
        0x0F, 0xB7, 0x87, 0x54, 0x04, 0x00, 0x00,   # MOVZX EAX,word ptr [EDI+0x454]
        0x02, 0xC4,                                 # ADD AL,AH           (titles + selecttext)
        0x0F, 0xB6, 0xC0,                           # MOVZX EAX,AL
        0x29, 0x87, 0x40, 0x04, 0x00, 0x00,         # SUB [EDI+0x440],EAX
    ])

    cave = bytearray()
    fixups = []
    def emit(b): cave.extend(b)
    def emit_rel32(prefix, target):
        emit(prefix + b"\x00\x00\x00\x00"); fixups.append((len(cave) - 4, target))

    emit(bytes([0x03, 0x87, 0x40, 0x04, 0x00, 0x00]))  # ADD EAX,[EDI+0x440]  rows = data rows + header
    emit(bytes([0x3B, 0xF0]))                          # CMP ESI,EAX
    emit_rel32(b"\x0F\x8C", LOOP_HEAD_VA)              # JL  loop head
    emit_rel32(b"\xE9", LOOP_EXIT_VA)                  # JMP loop exit

    cave_va = ptch_va + cave_cursor
    for pos, target in fixups:
        struct.pack_into("<i", cave, pos, target - (cave_va + pos + 4))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)

    redirect = bytearray([0x0F, 0xB6, 0x87, 0x54, 0x04, 0x00, 0x00])  # MOVZX EAX,byte ptr [EDI+0x454]
    redirect += bytes([0xE9]) + struct.pack("<i", cave_va - (SITEB_VA + len(redirect) + 5))
    data[offB:offB + len(expectedB)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 17: once Fix 16 makes it visible, the "Decrease Main Drive Power" key
# binding label sits one character right of every other row -- an original
# typo, a stray space after its colour code. Rewritten in place without it
# (pure data, same byte span). Keybinds are saved by key code, not label,
# so existing bindings are unaffected. See BUGS.md BUG-030.
# ============================================================

def fix_decrease_drive_label(data, pe):
    label = "Stray space in the \"Decrease Main Drive Power\" key binding label"
    STR_VA = 0x00620ba4
    expected = b"\x607 Decrease Main Drive Power\x00"    # \x60 = colour-code backtick
    off = verify_site(data, pe, STR_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return
    data[off:off + len(expected)] = b"\x607Decrease Main Drive Power\x00\x00"
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 22: module purchase emails are never sent.
# Every module data file can carry an `email=` text ("Congratulations on
# purchasing your Kruger Interstellar DRAK Grappling Arm! ..."; 71 of them
# ship in the game). DataLoader::createModule stores it in the module class
# (ShipModuleClass+0x68), but nothing in the game ever reads it, so buying
# a module at Mechanixx never delivers it. This hooks
# TradeEngine::performModuleTransaction right after the module is installed
# and queues the email through the game's own EmailManager::addCustomEmail
# (the same call used for passenger and smuggler-reward mail, which arrives
# on the next comms sync), addressed from the module's own manufacturer
# (ShipModuleClass+0x38) with the subject "Your new <module name>"
# (ShipModuleClass+8) and the module's own email text as the body. Modules
# with no email text are skipped. Nothing here references an absolute
# address, so it is ASLR-safe: only relative calls to functions and a
# position-independent format string.
# ============================================================

def fix_module_purchase_email(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Module purchase emails are never sent"
    SITE_VA, RESUME_VA = 0x00495ad8, 0x00495add
    COPY_STR_VA, FORMAT_VA = 0x00402720, 0x00593b30       # std::string copy ctor / strUsingArgs
    GET_EMAIL_MGR_VA, ADD_CUSTOM_EMAIL_VA = 0x004129d0, 0x0043acb0
    expected = bytes([0x8B, 0x03, 0x83, 0xEC, 0x18])      # MOV EAX,[EBX] ; SUB ESP,0x18
    off = verify_site(data, pe, SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    # the functions we call must be the ones we think they are
    for va, sig, what in (
        (COPY_STR_VA, None, "string copy ctor"),
        (FORMAT_VA, bytes([0x55, 0x8B, 0xEC, 0xB8, 0x0C, 0x40, 0x00, 0x00]), "strUsingArgs"),
        (GET_EMAIL_MGR_VA, bytes([0x55, 0x8B, 0xEC, 0x51]), "EmailManager::getInstance"),
        (ADD_CUSTOM_EMAIL_VA, bytes([0x55, 0x8B, 0xEC, 0x6A, 0xFF, 0x68, 0x18, 0x50, 0x5B, 0x00]), "addCustomEmail"),
    ):
        if sig is not None and verify_site(data, pe, va, sig, label + f" ({what})") is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor

    cave = bytearray()
    calls = []                                   # (position of rel32, target VA)
    def emit(b): cave.extend(b)
    def emit_call(target):
        emit(b"\xE8"); calls.append((len(cave), target)); emit(b"\x00\x00\x00\x00")

    emit(bytes([0x8B, 0x03]))                    # MOV EAX,[EBX]            ShipModule*
    emit(bytes([0x8B, 0x40, 0x08]))              # MOV EAX,[EAX+8]          ShipModuleClass*
    emit(bytes([0x83, 0x78, 0x78, 0x00]))        # CMP dword [EAX+0x78],0   email length
    je_pos = len(cave)
    emit(bytes([0x0F, 0x84, 0, 0, 0, 0]))        # JE skip
    emit(bytes([0x56]))                          # PUSH ESI
    emit(bytes([0x89, 0xC6]))                    # MOV ESI,EAX
    emit(bytes([0x83, 0xEC, 0x18]))              # SUB ESP,0x18             body slot (3rd arg)
    emit(bytes([0x8B, 0xCC]))                    # MOV ECX,ESP
    emit(bytes([0x8D, 0x46, 0x68]))              # LEA EAX,[ESI+0x68]
    emit(bytes([0x50]))                          # PUSH EAX
    emit_call(COPY_STR_VA)
    emit(bytes([0x83, 0xEC, 0x18]))              # SUB ESP,0x18             subject slot (2nd arg)
    emit(bytes([0x8D, 0x46, 0x08]))              # LEA EAX,[ESI+8]          module name
    emit(bytes([0x83, 0x78, 0x14, 0x10]))        # CMP dword [EAX+0x14],0x10
    emit(bytes([0x72, 0x02]))                    # JB +2
    emit(bytes([0x8B, 0x00]))                    # MOV EAX,[EAX]            heap buffer
    emit(bytes([0x50]))                          # PUSH EAX                 %s argument
    emit(bytes([0xE8, 0, 0, 0, 0]))              # CALL $+5   pushes the return address ON TOP of the %s arg
    pop_pos = len(cave)
    emit(bytes([0x5A]))                          # POP EDX    takes that return address (the %s arg stays on the stack)
                                                 #            = address of this instruction, the PIC anchor
    fmt_add_pos = len(cave)
    emit(bytes([0x81, 0xC2, 0, 0, 0, 0]))        # ADD EDX,<offset to format string>
    emit(bytes([0x52]))                          # PUSH EDX                 format
    emit(bytes([0x8D, 0x44, 0x24, 0x08]))        # LEA EAX,[ESP+8]          the subject slot
    emit(bytes([0x50]))                          # PUSH EAX                 destination
    emit_call(FORMAT_VA)
    emit(bytes([0x83, 0xC4, 0x0C]))              # ADD ESP,0xC
    emit(bytes([0x83, 0xEC, 0x18]))              # SUB ESP,0x18             from slot (1st arg)
    emit(bytes([0x8B, 0xCC]))                    # MOV ECX,ESP
    emit(bytes([0x8D, 0x46, 0x38]))              # LEA EAX,[ESI+0x38]       manufacturer
    emit(bytes([0x50]))                          # PUSH EAX
    emit_call(COPY_STR_VA)
    emit_call(GET_EMAIL_MGR_VA)                  # EAX = EmailManager*
    emit(bytes([0x8B, 0xC8]))                    # MOV ECX,EAX
    emit_call(ADD_CUSTOM_EMAIL_VA)               # (from, subject, body); callee pops the 3 strings
    emit(bytes([0x5E]))                          # POP ESI
    skip_pos = len(cave)
    emit(bytes([0x8B, 0x03]))                    # MOV EAX,[EBX]            replay displaced instructions
    emit(bytes([0x83, 0xEC, 0x18]))              # SUB ESP,0x18
    jmp_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))              # JMP resume
    fmt_pos = len(cave)
    emit(b"Your new %s\x00")

    cave_va = ptch_va + cave_cursor
    struct.pack_into("<i", cave, je_pos + 2, skip_pos - (je_pos + 6))
    struct.pack_into("<i", cave, fmt_add_pos + 2, fmt_pos - pop_pos)
    for pos, target in calls:
        struct.pack_into("<i", cave, pos, target - (cave_va + pos + 4))
    struct.pack_into("<i", cave, jmp_pos + 1, RESUME_VA - (cave_va + jmp_pos + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    neutralize_relocations(data, pe, SITE_VA, len(expected), label)
    redirect = bytearray([0xE9, 0, 0, 0, 0])
    struct.pack_into("<i", redirect, 1, cave_va - (SITE_VA + 5))
    data[off:off + len(expected)] = redirect

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 18: clicking the posters in the Ceres Mk III cabin (or the desk PC in
# the Enceladus cabin, or the Proxima's equivalent) zooms the camera in, but
# the scroll wheel can't zoom back out. Those are the game's only
# cameraclick=true objects: they move the camera without focusing a screen,
# and PresentationInterface::onMouseScroll only backed out when a screen was
# focused (this+0x350). Fix: also back out when this+0x3b0 (current camera
# position, -1 = default view) != -1 -- the same test the Escape key uses.
# Rewrites a 72-byte block in place (no cave): room comes from replacing a
# 24-byte stack build of the cursor Vec2 argument with two PUSHes. See
# BUGS.md BUG-031 (GitHub issue #24).
# ============================================================

def fix_scroll_back_cameraclick(data, pe):
    label = "Scroll wheel can't zoom back out of cabin close-ups"
    SITE_VA = 0x0053220f
    DO_MOVE_VA = 0x00532257               # moveToCameraPos call site (untouched)
    SKIP_VA = 0x00532266
    GET_OBJECT_CLICKED_ON_VA = 0x00537050

    expected = bytes.fromhex(
        "83BF5003000000" "7539" "84C0" "744A"                                   # focused? / zoom in?
        "F30F1045EC" "83EC08" "8BC4" "F30F1100" "F30F1045F0" "F30F114004"       # Vec2 cursor arg on stack
        "8B8FD4020000" "E8114E0000" "85C0" "7423" "8B8084030000" "83F8FF" "7418" "50" "EB06"
        "84C0" "7511" "6AFF"                                                    # focused: back out
    )
    off = verify_site(data, pe, SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return

    neutralize_relocations(data, pe, SITE_VA, len(expected), label)

    new = bytearray()
    labels, fix8 = {}, []
    def emit(b): new.extend(b)
    def mark(n): labels[n] = SITE_VA + len(new)
    def jcc8(op, target): emit(bytes([op, 0])); fix8.append((len(new) - 1, target))

    emit(b"\x90" * 4)                            # pad: block must end exactly at DO_MOVE_VA
    emit(bytes.fromhex("84C0"))                  # TEST AL,AL                  (AL = zoom in)
    jcc8(0x74, "back")                           # JZ   back
    emit(bytes.fromhex("83BF5003000000"))        # CMP  dword [EDI+0x350],0
    jcc8(0x75, SKIP_VA)                          # JNZ  skip   (zoom in only when unfocused)
    emit(bytes.fromhex("FF75F0"))                # PUSH dword [EBP-0x10]       (cursor y)
    emit(bytes.fromhex("FF75EC"))                # PUSH dword [EBP-0x14]       (cursor x)
    emit(bytes.fromhex("8B8FD4020000"))          # MOV  ECX,[EDI+0x2d4]        (Room*)
    call_pos = len(new)
    emit(bytes([0xE8, 0, 0, 0, 0]))              # CALL Room::getObjectClickedOn
    emit(bytes.fromhex("85C0"))                  # TEST EAX,EAX
    jcc8(0x74, SKIP_VA)                          # JZ   skip
    emit(bytes.fromhex("8B8084030000"))          # MOV  EAX,[EAX+0x384]        (object's camera id)
    emit(bytes.fromhex("83F8FF"))                # CMP  EAX,-1
    jcc8(0x74, SKIP_VA)                          # JZ   skip
    emit(bytes.fromhex("50"))                    # PUSH EAX
    jcc8(0xEB, DO_MOVE_VA)                       # JMP  do_move
    mark("back")
    emit(bytes.fromhex("83BF5003000000"))        # CMP  dword [EDI+0x350],0
    jcc8(0x75, "push_m1")                        # JNZ  push_m1  (focused screen: back out, as before)
    emit(bytes.fromhex("83BFB0030000FF"))        # CMP  dword [EDI+0x3b0],-1
    jcc8(0x74, SKIP_VA)                          # JZ   skip     (already at the default view)
    mark("push_m1")
    emit(bytes.fromhex("6AFF"))                  # PUSH -1 -> falls into do_move

    assert len(new) == len(expected)
    for pos, target in fix8:
        t = labels[target] if isinstance(target, str) else target
        new[pos] = (t - (SITE_VA + pos + 1)) & 0xFF
    struct.pack_into("<i", new, call_pos + 1, GET_OBJECT_CLICKED_ON_VA - (SITE_VA + call_pos + 5))
    data[off:off + len(expected)] = new

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 19: clicking a monitor right after the player ship's Primary Hull is
# destroyed crashes the game. PresentationInterface::moveToCameraPos hands
# the newly focused screen to a LogSystem reached through
# *(g_gameData+0xd0), which is null once the ship is destroyed; two of its
# four hand-off sites never null-checked it (0x00532987 "zoom to camera N",
# the reported crash; 0x00532a45 "back out to a default screen", the same
# crash on right-click/Escape). Fix: JECXZ to the shared continuation at
# both, exactly what the two already-guarded sites do. Both rewritten in
# place; at site 2 a reloc'd g_gameData reload becomes PUSH/POP EDX and its
# reloc entry is neutralized. See BUGS.md BUG-034 (GitHub issue #22).
# ============================================================

def fix_movecamera_null_ship(data, pe):
    label = "Crash clicking a monitor after the ship is destroyed"
    RENDER_WARNING_VA = 0x00528e60
    CONTINUE_VA = 0x00532a7f

    S1 = 0x00532987
    exp1 = bytes.fromhex("8B89D0000000" "8BB124020000" "837E1000" "894658" "7407" "8BCE"
                         "E8BD64FFFF" "C7465800000000" "E9D0000000")
    S2 = 0x00532a45
    S2_END = 0x00532a67
    exp2 = bytes.fromhex("8B8AD0000000" "8BB124020000" "837E1000" "894658" "740D" "8BCE"
                         "E8FF63FFFF" "8B1504D76500")
    off1 = verify_site(data, pe, S1, exp1, label + " (zoom in)")
    off2 = verify_site(data, pe, S2, exp2, label + " (back out)")
    if off1 is None or off2 is None:
        FIXES_SKIPPED.append(label)
        return
    neutralize_relocations(data, pe, S1, len(exp1), label + " (zoom in)")
    neutralize_relocations(data, pe, S2, len(exp2), label + " (back out)")   # the MOV EDX,[g_gameData] reload

    def assemble(site_va, parts):
        out, labels, fix8, fix32 = bytearray(), {}, [], []
        for p in parts:
            if isinstance(p, (bytes, bytearray)):
                out += p
            elif p[0] == "label":
                labels[p[1]] = site_va + len(out)
            elif p[0] == "j8":
                out += bytes([p[1], 0]); fix8.append((len(out) - 1, p[2]))
            elif p[0] in ("call", "jmp"):
                out += (b"\xE8" if p[0] == "call" else b"\xE9") + b"\x00\x00\x00\x00"
                fix32.append((len(out) - 4, p[1]))
        for pos, t in fix8:
            t = labels[t] if isinstance(t, str) else t
            out[pos] = (t - (site_va + pos + 1)) & 0xFF
        for pos, t in fix32:
            struct.pack_into("<i", out, pos, t - (site_va + pos + 4))
        return out

    new1 = assemble(S1, [
        bytes.fromhex("8B89D0000000"),        # MOV ECX,[ECX+0xd0]
        ("j8", 0xE3, "end"),                  # JECXZ end            (ship gone: skip the hand-off)
        bytes.fromhex("8BB124020000"),        # MOV ESI,[ECX+0x224]
        bytes.fromhex("837E1000"),            # CMP dword [ESI+0x10],0
        bytes.fromhex("894658"),              # MOV [ESI+0x58],EAX
        ("j8", 0x74, "clear"),                # JZ  clear
        bytes.fromhex("8BCE"),                # MOV ECX,ESI
        ("call", RENDER_WARNING_VA),          # CALL LogSystem::renderWarning
        ("label", "clear"),
        bytes.fromhex("83665800"),            # AND dword [ESI+0x58],0  (was a 7-byte MOV ...,0)
        ("label", "end"),
        ("jmp", CONTINUE_VA),                 # JMP 0x00532a7f
        b"\x90",                              # pad (unreachable)
    ])
    new2 = assemble(S2, [
        bytes.fromhex("8B8AD0000000"),        # MOV ECX,[EDX+0xd0]
        ("j8", 0xE3, CONTINUE_VA),            # JECXZ 0x00532a7f     (also skips the second use)
        bytes.fromhex("8BB124020000"),        # MOV ESI,[ECX+0x224]
        bytes.fromhex("837E1000"),            # CMP dword [ESI+0x10],0
        bytes.fromhex("894658"),              # MOV [ESI+0x58],EAX
        ("j8", 0x74, S2_END),                 # JZ  0x00532a67
        b"\x52",                              # PUSH EDX             (g_gameData, loaded at 0x00532a39)
        bytes.fromhex("8BCE"),                # MOV ECX,ESI
        ("call", RENDER_WARNING_VA),          # CALL LogSystem::renderWarning
        b"\x5A",                              # POP EDX              (replaces the reloc'd reload)
        b"\x90\x90",                          # pad to 0x00532a67
    ])
    assert len(new1) == len(exp1) and len(new2) == len(exp2)
    data[off1:off1 + len(exp1)] = new1
    data[off2:off2 + len(exp2)] = new2
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 20: while docking, the ship-status monitor draws "docking" and
# "stationary" on top of each other. The Status: line is five mutually
# exclusive labels; ShipData::checkIsStationary (speed == 0) stepped aside
# for docked and in-orbit but not for the docking phase. Fix: rewrite its
# 25-byte dock/orbit test in place so it also steps aside while docking
# (Ship+0xf8 == 1); undocking keeps its old behaviour. See BUGS.md BUG-035
# (GitHub issue #23).
# ============================================================

def fix_stationary_while_docking(data, pe):
    label = "\"Docking\" and \"stationary\" overlap on the ship status screen"
    SITE_VA, FALSE_VA, CONT_VA = 0x004cf671, 0x004cf6a0, 0x004cf68a
    expected = bytes.fromhex("8B81D4000000" "83F803" "7509" "83B9F800000002" "741B" "83F802" "7416")
    off = verify_site(data, pe, SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return
    neutralize_relocations(data, pe, SITE_VA, len(expected), label)
    new = bytearray()
    fix8 = []
    def emit(b): new.extend(b)
    def j8(op, t): emit(bytes([op, 0])); fix8.append((len(new) - 1, t))
    emit(bytes.fromhex("8B81D4000000"))   # MOV EAX,[ECX+0xd4]   travel state
    emit(bytes.fromhex("3C02"))           # CMP AL,2             in orbit
    j8(0x74, FALSE_VA)                    # JZ  false
    emit(bytes.fromhex("3C03"))           # CMP AL,3             at a dock?
    j8(0x75, CONT_VA)                     # JNZ cont             no -> check speed
    emit(bytes.fromhex("8B91F8000000"))   # MOV EDX,[ECX+0xf8]   docking phase
    emit(bytes.fromhex("4A"))             # DEC EDX
    emit(bytes.fromhex("D1EA"))           # SHR EDX,1            ZF iff phase in {1,2}
    j8(0x74, FALSE_VA)                    # JZ  false            docking or docked
    for pos, t in fix8:
        new[pos] = (t - (SITE_VA + pos + 1)) & 0xFF
    assert len(new) == len(expected)
    data[off:off + len(expected)] = new
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 21 (0.3.9; replaces 0.3.8's fix_board_docked_sound +
# fix_changedetails_beep, which silenced station-terminal beeps): on a
# station, some sounds were inaudible depending on whether you'd loaded the
# save there or had visited your own ship (Admin Terminal typing clicks and
# the [change details] beep swapping). SoundEngine::playSound(Ship*) only
# played a ship-attached sound for the engine's single "listening" ship,
# but station-terminal command beeps attach to your own ship while typing
# clicks attach to the vessel you're aboard. Fix: also play the sound when
# the ship is ShipData::currentlyBoardedShip or the player's own ship
# *(g_gameData+0xd0). In flight all three are the same ship; other ships'
# sounds are still filtered; the networked branch is untouched. PIC; no new
# relocs. See BUGS.md BUG-033 (GitHub issue #21).
# ============================================================

def fix_ship_sound_listener(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Station sounds inaudible depending on where you've been (terminal beeps / typing clicks)"
    SITE_VA, PLAY_VA, SKIP_VA = 0x00559d20, 0x00559d28, 0x00559d41
    BOARDED_VA, GAMEDATA_VA = 0x0065d50c, 0x0065d704
    expected = bytes.fromhex("8B4508" "3B4124" "7519")   # MOV EAX,[EBP+8] / CMP EAX,[ECX+0x24] / JNZ skip
    off = verify_site(data, pe, SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE_VA, len(expected), label)

    cave_va = ptch_va + cave_cursor
    c = bytearray()
    labels, j8s, j32s = {}, [], []
    def emit(b): c.extend(b)
    def mark(n): labels[n] = cave_va + len(c)
    def j8(op, t): emit(bytes([op, 0])); j8s.append((len(c) - 1, t))
    def jmp32(t): emit(b"\xE9\x00\x00\x00\x00"); j32s.append((len(c) - 4, t))

    emit(bytes.fromhex("8B4508"))           # MOV EAX,[EBP+8]         ship
    emit(bytes.fromhex("3B4124"))           # CMP EAX,[ECX+0x24]      listening ship (original test)
    j8(0x74, "play")                        # JZ  play
    emit(bytes.fromhex("85C0"))             # TEST EAX,EAX
    j8(0x74, "skip")                        # JZ  skip                null ship: original behaviour
    emit(b"\xE8\x00\x00\x00\x00")           # CALL $+5
    anchor = cave_va + len(c)
    emit(b"\x5A")                           # POP EDX                 PIC anchor
    emit(b"\x3B\x82" + struct.pack("<i", BOARDED_VA - anchor))    # CMP EAX,[currentlyBoardedShip]
    j8(0x74, "play")                        # JZ  play
    emit(b"\x8B\x92" + struct.pack("<i", GAMEDATA_VA - anchor))   # MOV EDX,[g_gameData]
    emit(bytes.fromhex("85D2"))             # TEST EDX,EDX
    j8(0x74, "skip")                        # JZ  skip
    emit(bytes.fromhex("3B82D0000000"))     # CMP EAX,[EDX+0xd0]      player's own ship
    j8(0x74, "play")                        # JZ  play
    mark("skip"); jmp32(SKIP_VA)
    mark("play"); jmp32(PLAY_VA)
    for pos, t in j8s:
        c[pos] = (labels[t] - (cave_va + pos + 1)) & 0xFF
    for pos, t in j32s:
        struct.pack_into("<i", c, pos, t - (cave_va + pos + 4))

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    data[off:off + len(expected)] = b"\xE9" + struct.pack("<i", cave_va - (SITE_VA + 5)) + b"\x90" * (len(expected) - 5)
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 9: Pirate Hunt spawn-selection bounds-check guard -- ois_server.exe
# copy of the same bug as fix_pirate_hunt above. ois.exe and ois_server.exe
# both compile GameLogic::resetShipsInScenario; the missing bounds-check
# exists in both binaries at different absolute addresses. Singleplayer
# never touches ois_server.exe (confirmed live -- only ois.exe runs), so
# this only matters for anyone hosting or joining a co-op game, where
# ois_server.exe runs as its own real process. Patched separately from
# ois.exe's fixes above -- own backup, own .ptch section, own version
# marker -- since it's a completely different binary.


# ============================================================
# Fix 23: docking at a station (or jumping) in any scenario other than the story
# campaign overwrites save slot 1.  SaveHandler::saveGame only checks that a
# game is loaded and that the scenario's mode is "full" (== 2).  Plenty of
# stand-alone scenarios (Convoy Attack, Survival, Stealth, Escape, Defend, the
# quickstart, ...) are also mode=full, and their scenariocat is absent, which
# the loader reads as "single".  The story scenario is the only one whose
# description says "This game auto-saves whenever you dock/undock or use a
# jumpgate" (scenariocat=story, ScenarioCategory 1 at Scenario+0x6C).
# Fix: also require the story category before saving.  Skipping the save also
# skips the Stats::storeStats call that follows it, so statistics from
# non-story scenarios are no longer persisted at those moments.
# ============================================================

def fix_scenario_autosave(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Docking in a non-story scenario overwrites save slot 1"
    SITE_VA = 0x004B8789                       # SaveHandler::saveGame, the scenario-mode guard
    expected = bytes.fromhex("83787002" "0F85")  # CMP [EAX+0x70],2 / JNE <not saving>
    off = verify_site(data, pe, SITE_VA, expected, label)
    if off is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    NOT_SAVING = SITE_VA + 10 + struct.unpack_from("<i", data, off + 6)[0]
    CONTINUE = SITE_VA + 10
    if verify_site(data, pe, CONTINUE, bytes.fromhex("8D4DD8"), label + " (save path)") is None \
            or verify_site(data, pe, NOT_SAVING, bytes.fromhex("68F4196100"), label + " (not-saving path)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE_VA, 10, label)

    cave_va = ptch_va + cave_cursor
    cave = bytearray()
    cave += bytes.fromhex("83787002")                                   # CMP [EAX+0x70],2     (mode full, as before)
    cave += b"\x0F\x85" + struct.pack("<i", NOT_SAVING - (cave_va + len(cave) + 6))
    cave += bytes.fromhex("83786C01")                                   # CMP [EAX+0x6C],1     category == story
    cave += b"\x0F\x85" + struct.pack("<i", NOT_SAVING - (cave_va + len(cave) + 6))
    cave += b"\xE9" + struct.pack("<i", CONTINUE - (cave_va + len(cave) + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)

    data[off:off + 10] = b"\xE9" + struct.pack("<i", cave_va - (SITE_VA + 5)) + b"\x90" * 5
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 24: the power screen's "Drain (Normal)" figure disagrees with the sum of the
# modules' own drain figures (theoretical 1.65 vs actual 2.42).  Two causes:
#   1. SystemManager::totalPowerDrain adds up the modules' base drain without
#      the component power modifier (ComponentInterfaceInstance::getPowerModifier)
#      that ShipModule::getCurrentPowerDrain applies and the module screens show.
#   2. ShipModule::drainPower, what is really taken from the batteries, also
#      ignores that modifier, so the screens and the batteries disagree.
# Fix: totalPowerDrain now sums getCurrentPowerDrain over the module vector, and
# drainPower multiplies the amount it draws by (1 + modifier) before drawPower.
# ois.exe and ois_server.exe both carry the code (different addresses).
# ============================================================

def fix_power_drain_modifier(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Power drain: component power modifiers ignored, active modules counted twice" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)

    if server:
        TOTAL, CURRENT, DRAIN, MODIFIER, DRAW = 0x00522BE0, 0x004AE1B0, 0x004AE120, 0x00438020, 0x00521A50
    else:
        TOTAL, CURRENT, DRAIN, MODIFIER, DRAW = 0x005246B0, 0x004AE2F0, 0x004AE260, 0x00438200, 0x00523520
    # SystemManager::totalPowerDrain, ShipModule::getCurrentPowerDrain, ShipModule::drainPower,
    # ComponentInterfaceInstance::getPowerModifier, SystemManager::drawPower
    for va, head, what in ((TOTAL, "568B714033C0578B793C0F57C92BF7C1FE0285F6", "totalPowerDrain"),
                           (CURRENT, "558BEC83EC08807963007507", "getCurrentPowerDrain"),
                           (DRAIN, "558BEC83E4F851568BF1807E6300", "drainPower"),
                           (MODIFIER, "558BEC83EC0C8B11", "getPowerModifier")):
        if verify_site(data, pe, va, bytes.fromhex(head), f"{label} ({what})") is None:
            return bail(label, cave_cursor, server)
    CALLS = (DRAIN + 0x4A, DRAIN + 0x72)                       # the two `CALL drawPower` in drainPower
    for va in CALLS:
        if verify_site(data, pe, va, b"\xE8", f"{label} (draw call)") is None or _rel32_target(data, pe, va, 1) != DRAW:
            print(f"  [SKIP] {label}: drainPower does not call drawPower where expected")
            return bail(label, cave_cursor, server)
    for site, length in ((TOTAL, 5), (CALLS[0], 5), (CALLS[1], 5)):
        neutralize_relocations(data, pe, site, length, label)

    cave_va = ptch_va + cave_cursor
    # ---- totalPowerDrain: the sum of every module's own current drain (ShipModule::getCurrentPowerDrain:
    #      nothing if switched off, the idle drain if idle, the active drain x setting if active, all
    #      times 1 + the component power modifier) -- exactly the figures the module screens and the
    #      terminal's POWER DRAIN list show.
    t = bytearray(bytes.fromhex("56" "57" "53"                       # PUSH ESI / EDI / EBX
                                "8B793C" "8B7140" "2BF7" "C1FE02"   # EDI = first module, ESI = count
                                "83EC04" "0F57C0" "F30F110424"       # [ESP] = 0.0 (running total)
                                "33DB"))                             # EBX = 0
    loop = len(t)
    t += bytes.fromhex("3BDE") + b"\x73\x00"                         # CMP EBX,ESI / JAE done
    jae = len(t) - 1
    t += bytes.fromhex("8B0C9F")                                     # MOV ECX,[EDI+EBX*4]
    t += b"\xE8" + _rel32(cave_va, len(t), CURRENT, 1)                  # CALL getCurrentPowerDrain
    t += bytes.fromhex("F30F580424" "F30F110424" "43")                # total += XMM0 / INC EBX
    t += b"\xEB" + bytes([(loop - (len(t) + 2)) & 0xFF])             # JMP loop
    t[jae] = len(t) - (jae + 1)
    t += bytes.fromhex("F30F100424" "83C404" "5B" "5F" "5E" "C3")    # XMM0 = total / POP / RET
    total_va = cave_va
    cave_va += len(t)
    # ---- drainPower: what is actually taken from the batteries also gets the (1 + modifier)
    d = bytes.fromhex("83EC08" "F30F110C24" "51"                      # save the amount (XMM1) and ECX
                      "8B4E0C")                                      # ECX = this->components
    d += b"\xE8" + _rel32(cave_va, len(d), MODIFIER, 1)                 # CALL getPowerModifier
    d += bytes.fromhex("59" "B8" "0000803F" "660F6ED0" "F30F58C2"     # POP ECX / XMM0 = 1 + modifier
                       "F30F100C24" "F30F59C8" "83C408")             # XMM1 = amount * (1 + modifier)
    d += b"\xE9" + _rel32(cave_va, len(d), DRAW, 1)                     # JMP drawPower
    draw_va = cave_va
    body = bytes(t + d)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(body)] = body
    cave_cursor += len(body)

    off = _checked_offset(pe, TOTAL)
    data[off:off + 5] = b"\xE9" + struct.pack("<i", total_va - (TOTAL + 5))
    for va in CALLS:
        off = _checked_offset(pe, va)
        data[off:off + 5] = b"\xE8" + struct.pack("<i", draw_va - (va + 5))
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 25: point-defence laser vs torpedoes.  The game's own Infopedia says: "Point Defence
# Lasers ... rapidly shoot laser blasts at nearby torpedoes when they are close enough
# to your ship".  The decompiled code (ShipModule::runLogic, the PDS branch, and
# GameData::getShipWithinDistance) shows why that never happened:
#   1. It "hits" by calling Ship::damage(...).  Ship::damage returns immediately for
#      vessel type 4 (torpedoes/probes/mines), so a locked torpedo is never harmed.
#   2. It takes the FIRST candidate in the sector list, so a torpedo behind any ship with
#      its IFF off is never reached.  Candidates are ships with the IFF off, or any weapon
#      -- including the PDS owner's own torpedoes, which would now be shot down.
# What this does: look for weapons first, never the owner's own and never one already
# destroyed; a locked weapon is destroyed (no blast); ships are chosen by the unchanged
# stock rule (IFF off), and the module's own hit roll still applies.
# Caves generated by tools/pds/asm_pds.py; every external target is a rel32.
# ============================================================

FILTER_CAVE = bytes.fromhex(
    "84db0f84a76ddaff8b815402000085c0742a83b85801000004752180b9cc0300"
    "00000f850f6edaff8b819c0300003b450c0f84006edaffe9736ddaff80fb020f"
    "84f26ddaff8b4140807834000f845d6ddaffe9e06ddaff"
)
FILTER_FIXUPS = [(0x4, "PASS"), (0x24, "SKIP"), (0x33, "SKIP"), (0x38, "PASS"), (0x41, "SKIP"), (0x4e, "PASS"), (0x53, "SKIP")]

SELECT_CAVE = bytes.fromhex(
    "83ec04f30f111424ff742418ff7424186a02ff742418ff742418f30f10542414"
    "e8eb6cdaff85c0751dff742418ff7424186a01ff742418ff742418f30f105424"
    "14e8ca6cdaff83c404c21400"
)
SELECT_FIXUPS = [(0x21, "GSWD"), (0x42, "GSWD")]

DAMAGE_CAVE = bytes.fromhex(
    "89f98b815402000085c0741383b85801000004750ac681cc03000001c210008b"
    "01ff600c"
)
DAMAGE_FIXUPS = []



def fix_pds_torpedoes(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Point-defence laser can never destroy a torpedo" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)

    # Everything is located relative to `call getShipWithinDistance` in the PDS branch.
    SELECT = 0x004AF602 if server else 0x004AF752
    if verify_site(data, pe, SELECT - 0x2B, bytes.fromhex("6A0156FF7620"), label + " (call arguments)") is None:
        return bail(label, cave_cursor, server)
    if verify_site(data, pe, SELECT, bytes([0xE8]), label + " (select call)") is None:
        return bail(label, cave_cursor, server)
    GSWD = _rel32_target(data, pe, SELECT, 1)
    if verify_site(data, pe, GSWD, bytes.fromhex("558BEC6AFF68"), label + " (getShipWithinDistance)") is None:
        return bail(label, cave_cursor, server)
    FILTER_SITE = GSWD + 0x7F
    FILTER_ORIGINAL = bytes.fromhex("84DB741C8B41408078340074138B815402000083B858010000040F8588000000")
    if verify_site(data, pe, FILTER_SITE, FILTER_ORIGINAL, label + " (candidate filter)") is None:
        return bail(label, cave_cursor, server)
    PASS, SKIP = GSWD + 0x9F, GSWD + 0x127
    if (verify_site(data, pe, PASS, bytes.fromhex("F20F104928"), label + " (filter pass)") is None
            or verify_site(data, pe, SKIP, bytes.fromhex("8B86D0000000"), label + " (filter skip)") is None):
        return bail(label, cave_cursor, server)
    DAMAGE_SITE = SELECT + 0x16D
    if verify_site(data, pe, DAMAGE_SITE, bytes.fromhex("8BCF50FF520C"), label + " (damage call)") is None:
        return bail(label, cave_cursor, server)

    symbols = {"GSWD": GSWD, "PASS": PASS, "SKIP": SKIP}
    for site, length in ((FILTER_SITE, 32), (SELECT, 5), (DAMAGE_SITE, 6)):
        neutralize_relocations(data, pe, site, length, label)

    def place(cave, fixups):
        nonlocal cave_cursor
        va = ptch_va + cave_cursor
        body = bytearray(cave)
        for pos, name in fixups:
            struct.pack_into("<i", body, pos, symbols[name] - (va + pos + 4))
        data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(body)] = body
        cave_cursor += len(body)
        return va

    def write(va, payload):
        off = _checked_offset(pe, va)
        data[off:off + len(payload)] = payload

    filter_va = place(FILTER_CAVE, FILTER_FIXUPS)
    select_va = place(SELECT_CAVE, SELECT_FIXUPS)
    damage_va = place(DAMAGE_CAVE, DAMAGE_FIXUPS)
    write(FILTER_SITE, b"\xE9" + struct.pack("<i", filter_va - (FILTER_SITE + 5)) + b"\x90" * 27)
    write(SELECT, b"\xE8" + struct.pack("<i", select_va - (SELECT + 5)))
    write(DAMAGE_SITE, b"\x50\xE8" + struct.pack("<i", damage_va - (DAMAGE_SITE + 6)))
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 26: the ship terminal labels power in "mw" while the power screen and the power
# bar use kW (same numbers).  Also the terminal's STATUS command prints the
# ship's power *generation* on its "Current Power Drain" line: it calls
# SystemManager::totalPowerGeneration-like code at 0x524720 right after computing
# totalPowerDrain (0x5246B0) and discarding it; the ship-text version of the line
# (0x4F087D) calls totalPowerDrain.  Fix: the ten format strings say "kw", and
# the STATUS call goes to totalPowerDrain.
# ============================================================

def fix_terminal_power_units(data, pe):
    label = "Ship terminal power units (mw instead of kw) and STATUS drain line"
    FORMATS = [b"  `%%PWR Gen`2: %.2fmw/%.2fmw\n", b"  `$PWR Store`2: %.2fmw/%.2fmw\n",
               b"  `^PWR Drain`2: `@-%.2fmw\n", b"Current Power Drain: `@-%.2fmw",
               b"Current Power Generation: `$%.2fmw`2/`$%.2fmw", b"Current Power Storage: `!%.2fmw`2/`!%.2fmw",
               b"`%%%s`2: storing `$%.2fmw`2/`$%.2fmw", b"`2Total power: `$%.2fmw`2/`$%.2fmw (%d%%)",
               b"`%%%s`2: generating `$%.2fmw", b"`%%%s`2: draining `@%.2fmw"]
    done = 0
    for text in FORMATS:
        needle = b"\x00" + text + b"\x00"
        at = data.find(needle)
        if at < 0 or data.find(needle, at + 1) >= 0:
            print(f"  [SKIP] {label}: format string {text[:30]!r} not found exactly once")
            FIXES_SKIPPED.append(label)
            return
        data[at + 1: at + 1 + len(text)] = text.replace(b"mw", b"kw")
        done += 1
    CALL = 0x0054B361
    if verify_site(data, pe, CALL - 7, bytes.fromhex("8BCEF20F110424E8"), label + " (status drain call)") is None:
        FIXES_SKIPPED.append(label)
        return
    if _rel32_target(data, pe, CALL, 1) != 0x00524720:
        print(f"  [SKIP] {label}: unexpected call target")
        FIXES_SKIPPED.append(label)
        return
    neutralize_relocations(data, pe, CALL, 5, label)
    off = _checked_offset(pe, CALL)
    data[off:off + 5] = b"\xE8" + struct.pack("<i", 0x005246B0 - (CALL + 5))
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)


# ============================================================
# Fix 27: in a forced/intercom conversation (Asterin Allas) Enter does nothing until an
# arrow key is pressed.  PrivateCommsManager::runLogic starts such a conversation
# with `selected option = 0` even when option 0 is hidden by its requirements
# (her two "Ok?" options); every other start (switchTo, after choosing an option)
# uses firstValidConversationOption().  Fix: do the same here.
# ============================================================

def fix_forced_conversation_first_option(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Intercom/forced conversation: Enter does nothing until you press an arrow key"
    SITE, FIRST_VALID, CONTINUE = 0x00431B40, 0x00430EB0, 0x00431B4A
    if verify_site(data, pe, SITE, bytes.fromhex("C7839400000000000000C7430800000000"), label) is None \
            or verify_site(data, pe, FIRST_VALID, bytes.fromhex("8B818C00000033D256578BB8A0000000"),
                           label + " (firstValidConversationOption)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 10, label)
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("51" "52" "8BCB"))                         # PUSH ECX / EDX ; ECX = this
    cave += b"\xE8" + struct.pack("<i", FIRST_VALID - (cave_va + len(cave) + 5))
    cave += bytes.fromhex("898394000000" "5A" "59")                           # [this+0x94] = EAX ; POP EDX / ECX
    cave += b"\xE9" + struct.pack("<i", CONTINUE - (cave_va + len(cave) + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)
    off = _checked_offset(pe, SITE)
    data[off:off + 10] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90" * 5
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 28: News list: pressing Enter with nothing selected prints "Invalid article number:
# <garbage>".  ComputerSystem::selectedArticle(slot) indexes its slot->article
# table with no range check (selectedEmail at least handles -1).  With slot -1
# it read the heap word in front of the table and reported it as the article
# number.  Fix: an index outside the table (unsigned compare, so -1 too) makes
# the function return without a result.
# ============================================================

def fix_news_enter_without_selection(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "News list: Enter with nothing selected prints 'Invalid article number: <garbage>'"
    SITE, BACK = 0x004B5877, 0x004B587C
    if verify_site(data, pe, SITE - 3, bytes.fromhex("8B550889118B4134FF3490A104D76500"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 5, label)
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("8B4138" "2B4134" "C1F802" "3BD0"))      # EAX = table length ; CMP EDX,EAX
    cave += b"\x73\x00"                                                   # JAE out_of_range (unsigned: also -1)
    jae = len(cave) - 1
    cave += bytes.fromhex("8911" "8B4134")                                  # the two instructions we displaced
    cave += b"\xE9" + struct.pack("<i", BACK - (cave_va + len(cave) + 5))
    cave[jae] = len(cave) - (jae + 1)
    cave += bytes.fromhex("59" "5D" "C20400")                               # POP ECX / POP EBP / RET 4
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    cave_cursor += len(cave)
    off = _checked_offset(pe, SITE)
    data[off:off + 5] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5))
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 35: the mechanic / shop's "Hit Chce" figure for a point-defence laser is wrong.
# Screen_UpgradeTerminal prints ((sides + 1) / 2) * count + constant, times 100, minus 100 -- the *average roll*
# of the module's `hitchance=` dice as a percentage -- so 1d6 and 1d5 show "200%" and 1d4 and 1d3 show "100%"
# (the weakest lasers look best).  The PDS actually hits when its dice come up 1 (ShipModule::runLogic:
# `if (diceRoll(hitchance) == 1)`), i.e. one in N for a 1dN die: 16.7% for a PDL 101, 33% for an SDS 55L.  The
# figure is now that chance, rounded to a whole percent; a dice expression that can never roll 1 (more than one
# die, or a constant added) shows 0%.  In place, no cave: the 52-byte calculation ends with the percentage in EAX
# (`cvttss2si eax,xmm1`) just before `push eax`, and the replacement is 48 bytes padded with NOPs.
# ============================================================

HITCHANCE_ORIGINAL = bytes.fromhex(
    "8b81ec00000040992bc2d1f80faf81e80000000381f0000000660f6ec80f5bc9f30f590d64176300f30f5c0d64176300f30f2cc1")
HITCHANCE_NEW = bytes.fromhex(
    "8b81ec000000"              # MOV EAX,[ECX+0xEC]        sides
    "83b9e800000001" "751f"     # CMP [ECX+0xE8],1          one die?                 JNE zero
    "83b9f000000000" "7516"     # CMP [ECX+0xF0],0          nothing added?           JNE zero
    "85c0" "7e12"               # TEST EAX,EAX              sides > 0?               JLE zero
    "b8c8000000"                # MOV EAX,200
    "31d2"                      # XOR EDX,EDX
    "f7b1ec000000"              # DIV DWORD [ECX+0xEC]      200 / sides
    "40" "d1e8"                 # INC EAX ; SHR EAX,1       (200/sides + 1) / 2 = 100/sides, rounded
    "eb02"                      # JMP done
    "31c0"                      # zero: XOR EAX,EAX
)


def fix_pds_hit_chance_label(data, pe, ptch_va, ptch_off, cave_cursor):
    label = 'Shop: point-defence "Hit Chce" shows the average roll (200%/100%) instead of the real 1-in-N chance'
    SITE = 0x005511E6
    if verify_site(data, pe, SITE, HITCHANCE_ORIGINAL, label) is None \
            or verify_site(data, pe, SITE + len(HITCHANCE_ORIGINAL), bytes.fromhex("5068"), label + " (push eax)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    body = HITCHANCE_NEW + b"\x90" * (len(HITCHANCE_ORIGINAL) - len(HITCHANCE_NEW))
    assert len(body) == len(HITCHANCE_ORIGINAL)
    neutralize_relocations(data, pe, SITE, len(body), label)
    off = _checked_offset(pe, SITE)
    data[off:off + len(body)] = body
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 29: point-defence panel: a long manufacturer + name wraps onto a second line and
# pushes everything below it into the ENABLE/DISABLE button.  ShipTextData formats
# the first line of the PDS info as "`!%s `%%%s\n" (manufacturer, name) and the
# panel is about 16 characters wide ("Pritchard PSL 10X" does not fit).  Fix: when
# the two together are longer than 15 characters print the name alone (the
# Infopedia and the shop still show the full manufacturer + name).
# ============================================================

def fix_pds_panel_name_overflow(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Point-defence panel: long manufacturer + name wraps and overlaps the buttons"
    SITE, AFTER_CALL, FORMAT_CALL = 0x004F630B, 0x004F631E, 0x00593B30
    if verify_site(data, pe, SITE, bytes.fromhex("51508D45C068"), label) is None \
            or verify_site(data, pe, SITE + 0x0A, bytes.fromhex("50E8"), label + " (format call)") is None \
            or _rel32_target(data, pe, SITE + 0x0B, 1) != FORMAT_CALL \
            or verify_site(data, pe, AFTER_CALL, bytes.fromhex("C645FC01"), label + " (after call)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 5, label)
    cave_va = ptch_va + cave_cursor
    c = bytearray()

    c += bytes.fromhex("56" "57" "33D2" "8BF0")                      # PUSH ESI/EDI ; EDX = 0 ; ESI = manufacturer
    c += bytes.fromhex("803E00" "7404" "46" "42" "EBF7")              # count its characters in EDX
    c += bytes.fromhex("8BF1")                                       # ESI = name
    c += bytes.fromhex("803E00" "7404" "46" "42" "EBF7")              # ... and its characters
    c += bytes.fromhex("5F" "5E")                                    # POP EDI/ESI
    c += bytes.fromhex("83FA0F")                                     # CMP EDX,15   (+1 space + newline > 16 columns)
    ja = len(c) + 1; c += b"\x77\x00"                                # JA long
    c += bytes.fromhex("51" "50" "8D45C0")                           # original: PUSH ECX / PUSH EAX / LEA EAX,[EBP-0x40]
    c += b"\xE9" + _rel32(cave_va, len(c), SITE + 5, 1)                                  # JMP back (the original PUSH <format> follows)
    c[ja] = len(c) - (ja + 1)
    c += bytes.fromhex("51" "8D45C0")                                # PUSH name ; LEA EAX,[EBP-0x40]
    c += bytes.fromhex("E800000000" "5A")                            # CALL $+5 ; POP EDX  (position independent)
    fix_pos = len(c) + 2
    c += bytes.fromhex("81C2") + b"\0\0\0\0"                         # ADD EDX,<offset of the format below>
    here = len(c)
    c += bytes.fromhex("52" "50")                                    # PUSH format ; PUSH destination
    c += b"\xE8" + _rel32(cave_va, len(c), FORMAT_CALL, 1)                               # CALL strUsingArgs
    c += bytes.fromhex("83C40C")                                     # ADD ESP,12 (cdecl)
    c += b"\xE9" + _rel32(cave_va, len(c), AFTER_CALL, 1)                                # JMP after the original ADD ESP,16
    fmt_at = len(c)
    c += b"`%%%s\n\x00"
    struct.pack_into("<i", c, fix_pos, fmt_at - (fix_pos - 3))   # EDX = address of the POP
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    off = _checked_offset(pe, SITE)
    data[off:off + 5] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5))
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


AUTOPILOT_CAVE = bytes.fromhex(
    "f30f104df08b030f5a4008f20f106f28660f166f30660f5cc50f5ab718010000"
    "660f59c6660f28f0660f15f6f20f58c6660f57f6660f2fc6721fb80000344366"
    "0f6ef0f30f58ceb80000b443660f6ef00f2fce7204f30f5cce"
)                                                   # assembled by tools/autopilot/asm_ap.py


# ============================================================
# Fix 30: autopilot: after overshooting its destination the ship burns away from it.
# The final-waypoint "decelerate" state (travel state 4) brakes by facing
# (angle to the waypoint + 180) and burning while the stopping distance is >= the
# distance left.  That is only a retro burn while the ship still heads for the
# waypoint.  Once it has flown past it (a fast engine does, e.g. the GX Delta at
# 100%) the angle flips, the same heading points along the velocity and the burn
# accelerates the ship away, draining the batteries.  Fix: use the dot product of
# the velocity with the vector to the waypoint; if the ship is moving away it
# faces the waypoint (a real retro burn), otherwise the heading is the stock one.
# The cave is generated by tools/autopilot/asm_ap.py.
# ============================================================

def fix_autopilot_overshoot(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Autopilot: after overshooting its destination the ship burns away from it" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    SITE = 0x00516E2F if server else 0x0051791F
    BACK = SITE + 0x1E
    expected_a = bytes.fromhex("F30F104DF0F30F580D")
    if verify_site(data, pe, SITE, expected_a, label) is None \
            or verify_site(data, pe, SITE + 0x0D, bytes.fromhex("F30F1005"), label + " (360.0)") is None \
            or verify_site(data, pe, SITE + 0x15, bytes.fromhex("0F2FC87204F30F5CC8A1"), label + " (after)") is None:
        skipped.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 0x1E, label)
    cave_va = ptch_va + cave_cursor
    body = bytearray(AUTOPILOT_CAVE)
    body += b"\xE9" + struct.pack("<i", BACK - (cave_va + len(body) + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(body)] = body
    cave_cursor += len(body)
    off = _checked_offset(pe, SITE)
    data[off:off + 0x1E] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90" * (0x1E - 5)
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 31: nav map: the "Dist." line of the selected sector is blue within jump range and
# red outside it, but compared the distance with the drive class's base range
# ([class+0x104]).  The real range (ShipModule::getCurrentJumpRange, used by the
# Set Dest. button and the jump itself) is that range times the drive's
# efficiency, so a drive above 100% showed sectors it can reach as out of range.
# Fix: compare with getCurrentJumpRange.
# ============================================================

def fix_nav_jump_range_efficiency(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Nav map: sector distance ignores a jump drive above 100% efficiency"
    SITE, OK, TOO_FAR, GET_RANGE = 0x00583012, 0x00583023, 0x00583021, 0x004AE800
    if verify_site(data, pe, SITE, bytes.fromhex("8B40148B40080F2F9804010000" "7602" "32DB"), label) is None \
            or verify_site(data, pe, GET_RANGE, bytes.fromhex("568BF18B46048B4814"), label + " (getCurrentJumpRange)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 15, label)
    cave_va = ptch_va + cave_cursor
    c = bytearray(bytes.fromhex("8B4814"))                       # ECX = jump module ([SystemManager+0x14])
    c += bytes.fromhex("83EC04" "F30F111C24")                    # keep XMM3 (the distance) across the call
    c += b"\xE8" + struct.pack("<i", GET_RANGE - (cave_va + len(c) + 5))
    c += bytes.fromhex("F30F101C24" "83C404")                    # restore XMM3
    c += bytes.fromhex("0F2FD8")                                 # COMISS XMM3,XMM0   (distance vs real range)
    c += b"\x0F\x86" + struct.pack("<i", OK - (cave_va + len(c) + 6))        # JBE in range
    c += b"\xE9" + struct.pack("<i", TOO_FAR - (cave_va + len(c) + 5))        # out of range
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    off = _checked_offset(pe, SITE)
    data[off:off + 13] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90" * 8
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 32: autopilot keeps burning the main drive at top speed.  In the "accelerate to the
# final waypoint" state the drive is switched off once `maxspeed <= speed`, but
# Ship::accelerate caps the speed by rescaling the velocity vector to exactly
# maxspeed, and the rescaled vector's length can be a hair under it (1.2999999
# for 1.3).  The test then fails about every other tick, the drive keeps burning
# at the cap (a GX Delta at 100% draws 14 kW/s) and the batteries run out, so the
# ship cannot brake for its destination.  The other autopilot state that makes
# this test (intermediate waypoints) already allows 1e-5; this one now does too.
# ============================================================

def fix_autopilot_cruise_burn(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Autopilot keeps burning the main drive at top speed" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    SITE = 0x00516D50 if server else 0x00517840
    OFF, ON = SITE + 0x1B, SITE + 0x0E
    if verify_site(data, pe, SITE, bytes.fromhex("F30F1080080100000F2F45EC760D8B4F40E8"), label) is None \
            or verify_site(data, pe, OFF, bytes.fromhex("8B47408B401080786200"), label + " (drive off)") is None:
        skipped.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 14, label)
    cave_va = ptch_va + cave_cursor
    c = bytearray(bytes.fromhex("F30F108008010000"))            # MOVSS XMM0,[EAX+0x108]   top speed
    c += bytes.fromhex("BAACC52737" "660F6ECA" "F30F5CC1")        # EDX = 1e-5f ; XMM1 = EDX ; XMM0 -= XMM1
    c += bytes.fromhex("0F2F45EC")                              # COMISS XMM0,[EBP-0x14]   current speed
    c += b"\x0F\x86" + struct.pack("<i", OFF - (cave_va + len(c) + 6))      # JBE: at top speed -> drive off
    c += b"\xE9" + struct.pack("<i", ON - (cave_va + len(c) + 5))            # otherwise as before
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    off = _checked_offset(pe, SITE)
    data[off:off + 14] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90" * 9
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 36: autopilot: the ship keeps burning at the last second of an approach and never docks.
#
# The final-waypoint "decelerate" state (travel state 4) finishes when the ship is within 0.1 Gm of the waypoint
# and slower than 0.3 Gm/s.  When it gets within 0.1 Gm but is still faster than 0.3 Gm/s (an approach at 1.3 Gm/s
# with a strong drive such as the GX Delta at 100%) it logs "Overshot our mark slightly - too fast. Removing
# waypoint and coming to a complete stop as close as we can." and does that by emptying the waypoint list and
# re-entering state 4 (a no-op: it is already state 4).  The next tick finds no waypoint, logs "Motion complete.",
# switches the autopilot OFF and returns -- without switching the main drive off.  The drive was burning on that
# last tick (state 4 had just set it), and nothing turns it off again, so it burns forever and the ship is never
# stopped or docked.  The comment says what was meant: come to a complete stop.  The branch now calls Ship::allStop
# (the same call as the player's All Stop key): it leaves the single all-stop waypoint, performAllStopLogic turns
# the ship retro and burns until it is stopped, and switches the drive off when it halts.
#
# Second change: performAllStopLogic halts when the speed is <= 0.1 Gm/s.  The drive changes the speed in discrete
# ticks (efficiency * thrust * dt per tick), so a very strong drive can step from just above 0.1 to just above 0.1
# on the other side of zero and never fall inside a window 0.2 wide, burning back and forth forever.  That is why
# turning the drive down to 70% helped.  The halt now uses 0.3 Gm/s, the same speed the arrival test above already
# accepts as "stopped", which a step of up to 0.6 Gm/s per tick cannot skip.
# Client and server.  tools/autopilot/test_overshoot_stop.py runs both under emulation.
# ============================================================

def fix_autopilot_overshoot_stop(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Autopilot: drive keeps burning after the last-second overshoot" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    if server:
        OVER, HALT, ALLSTOP, C01, C03 = 0x00516F94, 0x00517175, 0x00518AF0, 0x0062EFB0, 0x0062EFE0
    else:
        OVER, HALT, ALLSTOP, C01, C03 = 0x00517A84, 0x00517C65, 0x005195E0, 0x006314F8, 0x00631528
    # mov eax,[ebx] ; add esp,8 ; mov ecx,edi ; mov [ebx+4],eax ; push 4 ; call switchTravelState
    if verify_site(data, pe, OVER, bytes.fromhex("8B0383C4088BCF8943046A04E8"), label + " (overshoot branch)") is None:
        return bail(label, cave_cursor, server)
    # movss xmm0,[0.1f] ; fstp [ebp-0x10] ; comiss xmm0,[ebp-0x10]   (the speed <= 0.1 halt test)
    if verify_site(data, pe, HALT, bytes.fromhex("F30F1005") + struct.pack("<I", C01) + bytes.fromhex("D95DF00F2F45F0"),
                   label + " (halt threshold)") is None:
        return bail(label, cave_cursor, server)
    # allStop begins `push ebp ; mov ebp,esp ; sub esp,0x24 ; push esi ; mov esi,ecx ; call clearWaypointFlags`
    if verify_site(data, pe, ALLSTOP, bytes.fromhex("558BEC83EC2456 8BF1E8".replace(" ", "")), label + " (Ship::allStop)") is None:
        return bail(label, cave_cursor, server)
    neutralize_relocations(data, pe, OVER, 17, label)
    off = _checked_offset(pe, OVER)
    code = bytes.fromhex("83C408") + b"\x90" * 7 + bytes.fromhex("8BCF") + b"\xE8"
    code += struct.pack("<i", ALLSTOP - (OVER + len(code) + 4))
    assert len(code) == 17
    data[off:off + 17] = code
    # the 0.3f the arrival test already uses; the operand keeps its base-relocation entry (still an image address)
    off = _checked_offset(pe, HALT + 4)
    data[off:off + 4] = struct.pack("<I", C03)
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 37: saves with a LADAR installed no longer open once the data fix BUG-018 has renamed two module ids
# (mkxladara2 -> mkxladr2 and mkxladarat -> mkxladrt; see apply_data_fixes.py).  A save stores each installed
# module as a length-prefixed identifier string; the loader looks it up with GameData::getModuleClassWithIdentifier,
# which no longer finds the old name.  Fix 11 turns the crash into an empty slot, but the ship loses its LADAR (and
# anything wired to it).  The lookup now treats the two old ids as aliases of the new ones, so old saves load with
# their LADAR in place and nothing needs to be edited by hand.  Saves written afterwards use the new ids.
#
# The identifier is passed by value (a 16-byte inline buffer at [ebp+8], length at [ebp+0x18], capacity at [ebp+0x1c];
# the callee pops it with `ret 0x18`), so a cave at the top of the loop rewrites the caller's own temporary copy in
# place when it is a 10-character inline string equal to one of the old ids -- no allocation, no other state touched.
# Everything else (every other module, every other caller, any other length) goes straight through.  Client and
# server.  tools/save/test_module_alias.py runs the real lookup under emulation.
# ============================================================

def fix_module_id_alias(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Saves with a LADAR load again after the BUG-018 id rename" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    HOOK = 0x004A802A if server else 0x004A815A
    BACK = HOOK + 7
    # mov ebx,[ebp+8] ; push esi ; mov ecx,[eax+0xc]   -- inside GameData::getModuleClassWithIdentifier
    if verify_site(data, pe, HOOK, bytes.fromhex("8B5D08568B480C"), label) is None \
            or verify_site(data, pe, HOOK - 0x0A, bytes.fromhex("558BEC51A1"), label + " (entry)") is None:
        return bail(label, cave_cursor, server)
    c = bytearray()
    jumps = []                                                      # (position of rel8, label name)

    def emit(b):
        c.extend(b)

    def jcc(op, name):
        jumps.append((len(c) + 1, name))
        emit(bytes([op, 0]))

    emit(bytes.fromhex("837D1C0F")); jcc(0x77, "done")              # cmp [ebp+0x1c],0xf ; ja done   (heap string)
    emit(bytes.fromhex("837D180A")); jcc(0x75, "done")              # cmp [ebp+0x18],10 ; jne done
    emit(bytes.fromhex("817D08") + b"mkxl"); jcc(0x75, "done")      # cmp dword [ebp+8],"mkxl"
    emit(bytes.fromhex("817D0C") + b"adar"); jcc(0x75, "done")      # cmp dword [ebp+0xc],"adar"
    emit(bytes.fromhex("0FB74D10"))                                 # movzx ecx,word [ebp+0x10]
    emit(bytes.fromhex("6681F9") + b"a2"); jcc(0x74, "id2")         # cmp cx,"a2" ; je id2
    emit(bytes.fromhex("6681F9") + b"at"); jcc(0x75, "done")        # cmp cx,"at" ; jne done
    emit(bytes.fromhex("C7450C") + b"adrt"); jcc(0xEB, "fix")       # [ebp+0xc]="adrt" ; jmp fix
    labels = {"id2": len(c)}
    emit(bytes.fromhex("C7450C") + b"adr2")                         # id2: [ebp+0xc]="adr2"
    labels["fix"] = len(c)
    emit(bytes.fromhex("C6451000"))                                 # fix: byte [ebp+0x10]=0   -> "mkxladr2"/"mkxladrt"
    emit(bytes.fromhex("C7451808000000"))                           # length = 8
    labels["done"] = len(c)
    emit(bytes.fromhex("8B5D08568B480C"))                           # the displaced instructions
    cave_va = ptch_va + cave_cursor
    emit(b"\xE9" + _rel32(cave_va, len(c), BACK, 1))
    for pos, name in jumps:
        rel = labels[name] - (pos + 1)
        assert 0 <= rel <= 127
        c[pos] = rel
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    neutralize_relocations(data, pe, HOOK, 7, label)
    off = _checked_offset(pe, HOOK)
    data[off:off + 7] = b"\xE9" + struct.pack("<i", cave_va - (HOOK + 5)) + b"\x90\x90"
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor + len(c) + (-len(c) % 4)


# ============================================================
# Fix 38: weapon spin-up time goes the wrong way with efficiency.
#
# A launcher or gun tube's spin-up time is `spinuptime * 0.5 * efficiency/100` seconds (the 0.5 is the game's own
# scale).  Every other timed thing in the game gets *slower* as a module's efficiency drops (reload is
# `reload * (2 - efficiency/100)`), but here a damaged or low-efficiency weapon spun up *faster* and a boosted one
# slower.  The fix makes the figure `spinuptime * 0.5 * (2 - efficiency/100)`, the same rule as reload: at 100% nothing
# changes.  There are seven places that compute it (ShipModule::runLogic where the timer is started, Ship::fireWeapon,
# doSetWeaponTarget, getTubeSpinUpPercent, getTubeSummary, getTubeAdvancedSummary and UI_WeaponTubes::render), each
# a `call ShipModule::getEfficiencyPercent`.  All seven now call one small stub instead: it calls the real function
# and returns 200 - efficiency (so x/100 becomes 2 - x/100), leaving every other register and the stack as the real
# function leaves them.  Client and server.  tools/spinup/test_spinup.py runs all seven sites under emulation.
# ============================================================

SPINUP_SITES = {
    False: (0x4AF43D, 0x510400, 0x4E3D40, 0x4ECC13, 0x4F0F8C, 0x4F1553, 0x590360),
    True: (0x4AF2ED, 0x50FCA0, 0x4E3830, 0x4EC673, 0x4F09FC, 0x4F0FC3, 0x58E630),
}


def fix_weapon_spinup(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Weapon spin-up time grows as efficiency drops, like reload" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    sites = SPINUP_SITES[bool(server)]
    targets = set()
    for va in sites:
        if verify_site(data, pe, va, bytes([0xE8]), label + f" (call at {va:#x})") is None:
            return bail(label, cave_cursor, server)
        targets.add(_rel32_target(data, pe, va, 1))
    if len(targets) != 1:
        print(f"  [SKIP] {label}: the seven sites do not call the same function")
        return bail(label, cave_cursor, server)
    GET_EFF = targets.pop()
    cave_va = ptch_va + cave_cursor
    stub = bytearray(b"\xE8" + _rel32(cave_va, 0, GET_EFF, 1))      # call ShipModule::getEfficiencyPercent
    stub += bytes.fromhex("F7D8" "05C8000000" "C3")                   # neg eax ; add eax,200 ; ret
    stub += b"\x90" * (-len(stub) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(stub)] = stub
    for va in sites:
        off = _checked_offset(pe, va)
        data[off + 1: off + 5] = struct.pack("<i", cave_va - (va + 5))
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor + len(stub)


# ============================================================
# Fix 39: two shop / mechanic stat labels that mislead.
#
#  * Sensor suites list a "Strength" rating.  It is the module's emission sensitivity (how faint an emission it can
#    pick up; the same value the developers called `strength`), not signal strength or power, so players read it as
#    the wrong thing.  Relabelled "Detect Rng" (how far out it picks up emissions).
#  * A grappling arm lists "Speed : N", but N is how long a use takes, so a LOWER number is the quicker arm -- the
#    opposite of how every other "Speed"/"Rot. Speed" line reads.  Relabelled "Use Time".
# Both are same-length replacements of the format strings in .rdata (referenced by one `push` each in the shop text
# builder), so no code changes.  Only the label text changes, not the value or its colour.  Client only.
# tools/ui/test_shop_labels.py checks the strings and their references.
# ============================================================

SHOP_LABELS = (
    # (VA of the format string, original, replacement)
    (0x0060E264, b"`7Strength  : %s\n", b"`7Detect Rng: %s\n"),
    (0x0060E134, b"`7Speed     : `!%.0f\n", b"`7Use Time  : `!%.0f\n"),
)


def fix_shop_stat_labels(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Shop stat labels: sensor 'Strength' -> 'Detect Rng', grappling arm 'Speed' -> 'Use Time'"
    for va, old, new in SHOP_LABELS:
        assert len(old) == len(new)
        if verify_site(data, pe, va, old + b"\x00", label) is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor
    for va, old, new in SHOP_LABELS:
        off = _checked_offset(pe, va)
        data[off:off + len(new)] = new
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 40: the mechanic/shop's jump-drive "Range" rating is useless: every drive reads "V. Bad" or "Bad".
#
# The rating compares the drive's `jumpdistance` (class+0x104) with fixed cut-offs 240 / 280 / 300 / 360 (V. Bad below
# 240, Bad below 280, Medium below 300, Good below 360, otherwise V. Good), but the game's nine jump drives span only
# 160 to 260, so seven are "V. Bad" and two are "Bad".  The cut-offs are now 180 / 205 / 225 / 245, which spreads the
# nine drives 1 / 2 / 3 / 1 / 2 across V. Bad .. V. Good (DVJD-400 V. Bad; DVJD-450 and -500 Bad; DVJD-600, KIJD-140R and
# -140S Medium; KIJD-140 Good; KIJD-10 and -20 V. Good).  The four `comiss xmm0,[constant]` are shared constants (360.0
# is also an angle wrap), so they cannot be edited in place; each one becomes a `call` to a four-instruction stub in
# the cave that compares against its own constant (PIC, so no relocation entry is needed; POP and RET keep the flags
# that the compare set).  Client only.  tools/ui/test_jump_range_rating.py runs the four compares under emulation.
# ============================================================

JUMP_RANGE_SITES = ((0x0049441A, 360.0, 245.0), (0x0049442B, 300.0, 225.0), (0x0049443C, 280.0, 205.0),
                    (0x0049444D, 240.0, 180.0))


def fix_jump_range_rating(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Shop jump-drive Range rating spread across the real drives (160-260)"
    consts = {}
    for va, old, _ in JUMP_RANGE_SITES:
        off = verify_site(data, pe, va, bytes.fromhex("0F2F05"), label)
        if off is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor
        addr = struct.unpack_from("<I", data, off + 3)[0]
        got = struct.unpack("<f", data[_checked_offset(pe, addr):_checked_offset(pe, addr) + 4])[0]
        if got != old:
            print(f"  [SKIP] {label}: constant at {addr:#x} is {got}, expected {old}")
            FIXES_SKIPPED.append(label)
            return cave_cursor
    cave = bytearray()
    for va, old, new in JUMP_RANGE_SITES:
        cave_va = ptch_va + cave_cursor + len(cave)
        stub = bytearray(bytes.fromhex("50" "E800000000" "58"))        # push eax ; call $+5 ; pop eax
        pop_va = cave_va + len(stub) - 1
        const_va = cave_va + len(stub) + 7 + 1 + 1                    # the float follows comiss, pop eax, ret
        stub += bytes.fromhex("0F2F80") + struct.pack("<i", const_va - pop_va)   # comiss xmm0,[eax+delta]
        stub += bytes.fromhex("58" "C3") + struct.pack("<f", new)     # pop eax ; ret ; the constant
        assert len(stub) == 20
        cave += stub
        neutralize_relocations(data, pe, va, 7, label)
        off = _checked_offset(pe, va)
        data[off:off + 7] = b"\xE8" + struct.pack("<i", cave_va - (va + 5)) + b"\x90\x90"
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 41: the shop's solar-wing "Range" rating is "Bad" for every solar wing (and "V. Bad" can never appear).
#
# Cut-offs on the wing's `range` (class+0x104): below 0 V. Bad (never), below 1.4 Bad, below 1.6 Medium, below 1.8 Good,
# otherwise V. Good.  The four solar wings have a range of 1.05 to 1.35, all "Bad".  The cut-offs are now 1.1 / 1.15 /
# 1.28 / 1.4: SLSP AE (1.05) V. Bad, SLSP (1.2) Medium, E SOLAR and E SOLAR MK 2 (1.35) Good.  (Gen. Rate already spreads
# Bad to V. Good over the real wings and is untouched.)  Same technique as Fix 40: three of the compares are `comiss
# xmm0,[shared constant]` and become a call to a cave stub with its own constant; the last is `comiss xmm0,xmm1 ; jb`
# (zero in XMM1), 5 bytes, replaced by a call to a stub that makes the same decision and returns to the same two places.
# Client only.  tools/ui/test_solar_range_rating.py runs all four compares under emulation.
# ============================================================

SOLAR_RANGE_SITES = ((0x00494548, 1.8, 1.4), (0x00494559, 1.6, 1.28), (0x0049456A, 1.4, 1.15))
SOLAR_RANGE_LAST = (0x0049457B, 1.1)               # comiss xmm0,xmm1 ; jb 0x494588   (falls through to 0x494580)


def fix_solar_range_rating(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Shop solar-wing Range rating spread across the real wings (1.05-1.35)"
    for va, old, _ in SOLAR_RANGE_SITES:
        off = verify_site(data, pe, va, bytes.fromhex("0F2F05"), label)
        if off is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor
        addr = struct.unpack_from("<I", data, off + 3)[0]
        got = struct.unpack("<f", data[_checked_offset(pe, addr):_checked_offset(pe, addr) + 4])[0]
        if abs(got - old) > 1e-6:
            print(f"  [SKIP] {label}: constant at {addr:#x} is {got}, expected {old}")
            FIXES_SKIPPED.append(label)
            return cave_cursor
    last_va, last_new = SOLAR_RANGE_LAST
    if verify_site(data, pe, last_va, bytes.fromhex("0F2FC17208FF3590FA5D00"), label + " (zero compare)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave = bytearray()
    for va, _, new in SOLAR_RANGE_SITES:
        cave_va = ptch_va + cave_cursor + len(cave)
        stub = bytearray(bytes.fromhex("50" "E800000000" "58"))        # push eax ; call $+5 ; pop eax
        pop_va = cave_va + len(stub) - 1
        const_va = cave_va + len(stub) + 7 + 1 + 1
        stub += bytes.fromhex("0F2F80") + struct.pack("<i", const_va - pop_va)   # comiss xmm0,[eax+delta]
        stub += bytes.fromhex("58" "C3") + struct.pack("<f", new)     # pop eax ; ret ; the constant
        cave += stub
        neutralize_relocations(data, pe, va, 7, label)
        off = _checked_offset(pe, va)
        data[off:off + 7] = b"\xE8" + struct.pack("<i", cave_va - (va + 5)) + b"\x90\x90"
    cave_va = ptch_va + cave_cursor + len(cave)
    stub = bytearray(bytes.fromhex("50" "E800000000" "58"))
    pop_va = cave_va + len(stub) - 1
    const_va = cave_va + 23
    stub += bytes.fromhex("0F2F80") + struct.pack("<i", const_va - pop_va)       # comiss xmm0,[eax+delta]
    stub += bytes.fromhex("58")                                                  # pop eax (flags kept)
    stub += bytes.fromhex("7201" "C3")                                           # jb below ; ret  -> falls through to +5
    stub += bytes.fromhex("83042408" "C3")                                       # below: add [esp],8 ; ret -> 0x494588
    stub += struct.pack("<f", last_new)
    assert len(stub) == 27 and len(stub) - 4 == 23
    cave += stub
    off = _checked_offset(pe, last_va)
    data[off:off + 5] = b"\xE8" + struct.pack("<i", cave_va - (last_va + 5))
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 42: the sensor-suite page of the shop/mechanic.
#
#  * "Range : 0Gm" is printed from a field sensors never fill in (class+0x108), so every sensor reads 0Gm.  The line is
#    dropped for sensors by pointing its one `push` at an empty string (the same format string is still used, with real
#    values, by the other module types that print a range).
#  * "Detect Rng" (sensorquality, class+0xE4) was rated against 0.8 / 1.0 / 1.2 / 1.4, but the real sensors span 0.4 to
#    1.3, so none ever reached "V. Good" (only the Remora's RM-SNS at 5 did).  Cut-offs are now 0.7 / 0.85 / 1.05 / 1.25,
#    chosen so the eleven shop sensors spread as evenly as their tied values allow (3 / 2 / 3 / 2 / 1 across V. Bad .. V. Good;
#    D2, D4 and T9 / C1 and T0 / M1, M2 and SL / SM and C5 / SQ), and the Remora's RM-SNS (5) is V. Good.
#  * "Sns. Ghsts" is rated from the `ghosttimer` dice (NdM+K as count * ((sides+1)/2) + K; a longer timer means fewer
#    ghosts, rated Low) against 90 / 115 / 135 / 170, but the real sensors work out to 190-385, so every one read "V. Low"
#    while the Probe Sensor (about 72) read "V. High".  Cut-offs are now 215 / 245 / 310 / 375, again the most even spread
#    the tied values allow (2 / 2 / 3 / 1 / 3 over the shop sensors): D2/D4 V. High, C1/C5 High, SL/SM/SQ (and the RM-SNS)
#    Moderate, T0 Low, M1/M2/T9 V. Low; the Probe Sensor (about 72) is V. High.
# The compares are `comiss xmm0,[shared constant]`; as in Fix 40 each becomes a call to a cave stub with its own constant.
# Client only.  tools/ui/test_sensor_ratings.py runs the compares under emulation.
# ============================================================

SENSOR_GHOST_SITES = ((0x00493D34, 170.0, 375.0), (0x00493D45, 135.0, 310.0), (0x00493D56, 115.0, 245.0),
                      (0x00493D67, 90.0, 215.0))
SENSOR_DETECT_SITES = ((0x00493FA2, 1.4, 1.25), (0x00493FB3, 1.2, 1.05), (0x00493FC4, 1.0, 0.85), (0x00493FD5, 0.8, 0.7))
SENSOR_RANGE_PUSH, SENSOR_RANGE_STRING = 0x00493CBC, 0x0060E0F4
# the Range line's argument set-up, replaced by "load softwareversion (class +0xB0) as the %d argument"
SENSOR_RANGE_ARGS = 0x00493CA6
SENSOR_RANGE_ARGS_OLD = bytes.fromhex("F30F108108010000" "8D45D8" "0F5AC0" "83EC08" "F20F110424")   # 22 bytes
SENSOR_VERSION_FMT = b"`7Soft. Ver.: `!%d\n\x00"


def fix_sensor_ratings(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Sensor page: software version instead of the bogus Range line, Detect Rng and Sns. Ghsts ratings spread over the real sensors"
    sites = SENSOR_GHOST_SITES + SENSOR_DETECT_SITES
    for va, old, _ in sites:
        off = verify_site(data, pe, va, bytes.fromhex("0F2F05"), label)
        if off is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor
        addr = struct.unpack_from("<I", data, off + 3)[0]
        got = struct.unpack("<f", data[_checked_offset(pe, addr):_checked_offset(pe, addr) + 4])[0]
        if abs(got - old) > 1e-5:
            print(f"  [SKIP] {label}: constant at {addr:#x} is {got}, expected {old}")
            FIXES_SKIPPED.append(label)
            return cave_cursor
    if verify_site(data, pe, SENSOR_RANGE_PUSH, bytes([0x68]) + struct.pack("<I", SENSOR_RANGE_STRING), label + " (Range push)") is None \
            or verify_site(data, pe, SENSOR_RANGE_ARGS, SENSOR_RANGE_ARGS_OLD, label + " (Range arguments)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave = bytearray()
    for va, _, new in sites:
        cave_va = ptch_va + cave_cursor + len(cave)
        stub = bytearray(bytes.fromhex("50" "E800000000" "58"))        # push eax ; call $+5 ; pop eax
        pop_va = cave_va + len(stub) - 1
        const_va = cave_va + len(stub) + 7 + 1 + 1
        stub += bytes.fromhex("0F2F80") + struct.pack("<i", const_va - pop_va)   # comiss xmm0,[eax+delta]
        stub += bytes.fromhex("58" "C3") + struct.pack("<f", new)     # pop eax ; ret ; the constant
        cave += stub
        neutralize_relocations(data, pe, va, 7, label)
        off = _checked_offset(pe, va)
        data[off:off + 7] = b"\xE8" + struct.pack("<i", cave_va - (va + 5)) + b"\x90\x90"
    # the sensor's Range line becomes "Soft. Ver.: <softwareversion>": the argument is the int at class+0xB0 instead of
    # the float at +0x108 widened to a double (the 8-byte argument slot stays), and the format string is ours.
    # The push operand keeps its base-relocation entry, so pointing it into the cave is fine.
    fmt_va = ptch_va + cave_cursor + len(cave)
    cave += SENSOR_VERSION_FMT
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    neutralize_relocations(data, pe, SENSOR_RANGE_ARGS, len(SENSOR_RANGE_ARGS_OLD), label)
    off = _checked_offset(pe, SENSOR_RANGE_ARGS)
    data[off:off + 22] = bytes.fromhex("8B91B0000000" "8D45D8" "83EC08" "891424") + b"\x90" * 7
    off = _checked_offset(pe, SENSOR_RANGE_PUSH + 1)
    data[off:off + 4] = struct.pack("<I", fmt_va)
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 43: the mail terminal crashes when it is asked to open an email that does not exist.
# ComputerSystem::selectedEmail(int) -- the handler behind selecting an email in the MAIL list -- reads
# `emails[index]` straight from the vector at this+0xc with no bounds check (-1 means "back to the list" and is handled
# above it).  An index past the end reads garbage and RenderEmail dereferences it.  Same remedy as the News list (fix_news_enter_without_selection):
# the instruction pair that starts the indexed path (`mov [ecx],edx ; mov eax,[ecx+0xc]`) is replaced by a jump to a
# cave that compares the index (unsigned, so any negative value other than -1 is out of range too) with the vector's
# element count and, if it is out of range, returns without doing anything (`ret 4`, as the function itself does).
# Client only (the server has no mail terminal).  tools/mail/test_mail_select.py runs the real function under emulation.
# ============================================================

def fix_mail_select_out_of_range(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Mail terminal: opening an email that does not exist crashes"
    SITE, BACK = 0x004B64C4, 0x004B64C9
    if verify_site(data, pe, SITE, bytes.fromhex("8911" "8B410C" "FF3490"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("8B4110" "2B410C" "C1F802" "3BD0"))      # EAX = element count ; CMP EDX,EAX
    cave += b"\x73\x00"                                                   # JAE out_of_range (unsigned)
    jae = len(cave) - 1
    cave += bytes.fromhex("8911" "8B410C")                                  # the two instructions we displaced
    cave += b"\xE9" + struct.pack("<i", BACK - (cave_va + len(cave) + 5))
    cave[jae] = len(cave) - (jae + 1)
    cave += bytes.fromhex("8BE5" "5D" "C20400")                             # MOV ESP,EBP / POP EBP / RET 4
    neutralize_relocations(data, pe, SITE, 5, label)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    off = _checked_offset(pe, SITE)
    data[off:off + 5] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5))
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 44: every launch logs `Unable to parse line '' in config file`.
# The config loader splits the file into lines and splits each line at '='; anything that does not give exactly two
# parts is logged as unparseable.  The file ends with a newline, so the last "line" is empty and is reported every time.
# Harmless but it reads like a fault.  The `else` branch (the line is not key=value) now first checks for an empty line
# and, if so, skips straight to the loop's next iteration without logging.  A real malformed line is still reported.
# (The game also rewrites its config after loading it, on every launch; that is stock behaviour and is left alone.)
# Client only.  tools/config/test_config_blank_line.py runs the branch under emulation.
# ============================================================

def fix_config_blank_line_log(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Config load: no more 'Unable to parse line \'\' in config file' for the trailing empty line"
    SITE, SKIP_TO, MOVE_EDI, PUSH_EDI = 0x004B1849, 0x004B2907, 0x004B184F, 0x004B1851
    if verify_site(data, pe, SITE, bytes.fromhex("837F1410" "7202" "8B3F" "57" "68480C6100"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("837F1000"))                                   # CMP DWORD [EDI+0x10],0   (line is empty?)
    cave += b"\x0F\x84" + struct.pack("<i", SKIP_TO - (cave_va + len(cave) + 6))    # JE  next line, nothing logged
    cave += bytes.fromhex("837F1410")                                             # the displaced CMP [EDI+0x14],0x10
    cave += b"\x0F\x82" + struct.pack("<i", PUSH_EDI - (cave_va + len(cave) + 6))   # JB  (was: JB +2)
    cave += b"\xE9" + struct.pack("<i", MOVE_EDI - (cave_va + len(cave) + 5))        # fall through to MOV EDI,[EDI]
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    off = _checked_offset(pe, SITE)
    data[off:off + 6] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90"
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 45: crash in the engineering repair screen when a component is dropped onto an EMPTY slot of the open module
# (reported from a crash log: ShipInterface::doEngMoveComponent <- UI_ModuleRepair::dragOnto <- onMouseUp, touch screen,
# right after unmounting parts and dragging again).  The move is a swap: it loads the component in the source slot and the
# one in the destination slot, rejects a null source ("Invalid component to be dragged."), then compares the two
# components' socket classes (`class[+0x80]`) -- reading `dest->class` with no null test.  A destination slot that has just
# been emptied (an unmounted or removed part) holds a null pointer, so `mov ecx,[ebx+4]` faults.  There is no slot type to
# compare against for an empty slot, so the move is refused through the function's own "Dragging component to an invalid
# slot." exit (message and sound as for any other refused drop) instead of crashing.  The two instructions that read the
# classes are replaced by a jump to a cave that tests the destination first.  Client only.
# tools/repair/test_eng_move_empty.py runs it under emulation.
# ============================================================

def fix_eng_move_empty_slot(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Crash dropping a component onto an empty slot in the repair screen"
    SITE, BACK, REJECT = 0x004E105E, 0x004E1064, 0x004E1072
    if verify_site(data, pe, SITE, bytes.fromhex("8B4004" "8B4B04"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    if verify_site(data, pe, REJECT, bytes.fromhex("6860676100" "E96DFFFFFF"), label + " (reject exit)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("85DB"))                                          # TEST EBX,EBX   (destination component)
    cave += b"\x0F\x84" + struct.pack("<i", REJECT - (cave_va + len(cave) + 6))       # JZ  "Dragging component to an invalid slot."
    cave += bytes.fromhex("8B4004" "8B4B04")                                          # the two displaced loads
    cave += b"\xE9" + struct.pack("<i", BACK - (cave_va + len(cave) + 5))             # JMP back
    neutralize_relocations(data, pe, SITE, 6, label)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    off = _checked_offset(pe, SITE)
    data[off:off + 6] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90"
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 33: some NPC ships turn up with their IFF off ("Unknown" in red on the nav map) and
# "Turning my reactors off" in the debug log, on some machines and not on others -- Leslie
# Garbut's SS Jolly Rancher in the intro, for one.  ShipBehaviour (0x164 bytes, allocated
# with operator_new, which does not clear memory) has a "stealthy" byte at +0x160 that is
# set to 1 when a ship is a pirate or has `stealthy=true`, but is never set to 0
# otherwise: the constructor initialises everything up to +0x158 and stops.  Its reader
# (ShipBehaviour::general_runLogic) treats any non-zero value as "run dark": IFF off and
# the reactors switched off.  So every other general-mode ship runs dark if the leftover heap
# memory happens to be non-zero, which depends on what the heap held before.  A debug log
# taken with an IFF diagnostic showed two scripted ships (Spioenkop and the Jolly Rancher)
# switching IFF 1 -> 0 inside the AI update the moment their first desire started.
# Fix: the constructor's last store (`mov [edi+0x158],0`) also zeroes +0x15c and +0x160, the
# rest of the object.  Client and server.
# ============================================================

def fix_behaviour_uninitialised_stealth(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "NPC ships run dark (IFF off) from uninitialised memory" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    SITE = 0x00502144 if server else 0x00502864          # last store of ShipBehaviour::ShipBehaviour
    if verify_site(data, pe, SITE - 10, bytes.fromhex("C7875401000000000000" "C7875801000000000000" "8B4F3C8B476C"),
                   label) is None:
        return bail(label, cave_cursor, server)
    neutralize_relocations(data, pe, SITE, 10, label)
    cave_va = ptch_va + cave_cursor
    c = bytearray(bytes.fromhex("C7875801000000000000"))        # MOV DWORD [EDI+0x158],0   (the original store)
    c += bytes.fromhex("C7875C01000000000000")                  # MOV DWORD [EDI+0x15C],0
    c += bytes.fromhex("C7876001000000000000")                  # MOV DWORD [EDI+0x160],0   the stealthy flag
    c += b"\xE9" + _rel32(cave_va, len(c), SITE + 10, 1)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    off = _checked_offset(pe, SITE)
    data[off:off + 10] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90" * 5
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor

# ============================================================
# Fix 33: Crash to desktop when returning from a station to the player
# ship on saves played for some time (GitHub issue #58).
#
# Cocos2d-x's RenderTexture::begin / Node::visit / RenderTexture::end
# (called inside ScreenInterface::update) is deferred: it pushes
# QuadCommands holding raw pointers to each TextField's TextureAtlas
# quads into cocos2d::Renderer's command queue, to be drawn later when
# Director::drawScene runs at the end of the frame.
#
# Two places in ois.exe queued a ScreenInterface::update pass and then
# destroyed that same ScreenInterface (and its TextFields) later in the
# SAME frame before Director::drawScene flushed the queue:
#   1. PresentationInterface::update called Room::runLogic (which calls
#      ScreenInterface::update on all monitors in the current room, such
#      as the station airlock's news/info screens) BEFORE calling
#      runFullFadeLogic. On the frame the 0.3s fade-out timer expired for
#      leaveDockedVessel / boardDockedVessel / boardMooredStructure,
#      runFullFadeLogic called showRoom -> cleanupCurrentRoom, freeing
#      the outgoing room's ScreenInterfaces while their RenderTexture
#      QuadCommands from Room::runLogic were still queued for drawScene.
#   2. Inside Room::runLogic's per-object loop, ScreenInterface::update
#      ran at the top of the loop body BEFORE the three state/visibility
#      checks (+0x514, +0x5c4, +0x4a4) that call RoomObject::render ->
#      cleanupObject, which deletes and recreates the object's
#      ScreenInterfaces whenever its state or visibility changes.
#
# Fix:
#   (a) Run runFullFadeLogic before Room::runLogic in
#       PresentationInterface::update, and skip Room::runLogic while
#       fading out (m_fadeState == 1) or on the frame a fade transition
#       swaps rooms (showRoom -> Room::render already updates the new
#       room's screens).
#   (b) In Room::runLogic, run ScreenInterface::update after the three
#       RoomObject::render state/visibility checks instead of before them.
# ============================================================

def fix_station_to_ship_crash(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Crash returning from a station to the player ship (RenderTexture use-after-free)"

    # --- Site A: PresentationInterface::update before Room::runLogic ---
    UPD_SITE_VA = 0x0052ef66
    UPD_RESUME_VA = 0x0052ef6c
    UPD_SKIP_ROOM_VA = 0x0052ef7a
    FADE_CALL_SITE_VA = 0x0052f193
    RUN_FADE_LOGIC_VA = 0x0052e1f0

    # --- Site B: Room::runLogic ScreenInterface::update ordering ---
    RL_EARLY_JNE_VA = 0x00536bba
    RL_LATE_SITE_VA = 0x00536e5e
    RL_LATE_RESUME_VA = 0x00536e6a
    SCREEN_UPDATE_VA = 0x00557320

    exp_upd = bytes.fromhex("8B8ED4020000")                 # MOV ECX,[ESI+0x2d4]
    exp_fade = bytes.fromhex("E858F0FFFF")                  # CALL 0x0052e1f0 (runFullFadeLogic)
    exp_rl_early = bytes.fromhex("83793C04" "751D")         # CMP dword [ECX+0x3c],4 ; JNE 0x536bdd
    exp_rl_late = bytes.fromhex("8B8690000000" "0F57C9" "8B3C07")  # MOV EAX,[ESI+0x90] ; XORPS XMM1,XMM1 ; MOV EDI,[EDI+EAX]

    off_upd = verify_site(data, pe, UPD_SITE_VA, exp_upd, label + " (update room logic)")
    off_fade = verify_site(data, pe, FADE_CALL_SITE_VA, exp_fade, label + " (late runFullFadeLogic call)")
    off_rl_early = verify_site(data, pe, RL_EARLY_JNE_VA, exp_rl_early, label + " (runLogic early screen update)")
    off_rl_late = verify_site(data, pe, RL_LATE_SITE_VA, exp_rl_late, label + " (runLogic post-render site)")
    if None in (off_upd, off_fade, off_rl_early, off_rl_late):
        return bail(label, cave_cursor)
    assert off_upd is not None
    assert off_fade is not None
    assert off_rl_early is not None
    assert off_rl_late is not None

    for site, length in ((UPD_SITE_VA, 6), (FADE_CALL_SITE_VA, 5), (RL_EARLY_JNE_VA, 6), (RL_LATE_SITE_VA, 12)):
        neutralize_relocations(data, pe, site, length, label)

    # Cave 1: at 0x0052ef66, run runFullFadeLogic(dt) first. If a fade-out is
    # active ([ESI+0x29c] == 1) or a transition action ([ESI+0x2a4]) just fired
    # on this tick, skip Room::runLogic so no outgoing room queues RenderTexture
    # commands before cleanupCurrentRoom and no newly-shown room is updated twice.
    cave1_va = ptch_va + cave_cursor
    c1 = bytearray()
    c1 += bytes.fromhex("FF B6 A4 02 00 00")                # PUSH dword [ESI+0x2a4] (pre-call fade action)
    c1 += bytes.fromhex("F3 0F 10 4D 08")                   # MOVSS XMM1,[EBP+0x8]   (dt)
    c1 += bytes.fromhex("8B CE")                            # MOV ECX,ESI
    c1 += b"\xE8" + _rel32(cave1_va, len(c1), RUN_FADE_LOGIC_VA, 1)  # CALL runFullFadeLogic
    c1 += bytes.fromhex("58")                               # POP EAX                (old fade action)
    c1 += bytes.fromhex("83 BE 9C 02 00 00 01")             # CMP dword [ESI+0x29c],1 (fading out to black?)
    c1 += b"\x0F\x84" + _rel32(cave1_va, len(c1), UPD_SKIP_ROOM_VA, 2)  # JE skip_room_logic
    c1 += bytes.fromhex("85 C0")                            # TEST EAX,EAX           (was a transition pending?)
    jz_normal = len(c1) + 1
    c1 += b"\x74\x00"                                       # JZ normal
    c1 += bytes.fromhex("83 BE A4 02 00 00 00")             # CMP dword [ESI+0x2a4],0 (did it just fire?)
    c1 += b"\x0F\x84" + _rel32(cave1_va, len(c1), UPD_SKIP_ROOM_VA, 2)  # JE skip_room_logic
    c1[jz_normal] = len(c1) - (jz_normal + 1)
    c1 += exp_upd                                           # MOV ECX,[ESI+0x2d4]
    c1 += b"\xE9" + _rel32(cave1_va, len(c1), UPD_RESUME_VA, 1)

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c1)] = c1
    cave_cursor += len(c1)

    # Cave 2: at 0x00536e5e in Room::runLogic, after any RoomObject::render
    # rebuilds for this object have completed, run ScreenInterface::update if
    # this object is a screen ([EDI+0x3c] == 4).
    cave2_va = ptch_va + cave_cursor
    c2 = bytearray()
    c2 += bytes.fromhex("8B 86 90 00 00 00")                # MOV EAX,[ESI+0x90]
    c2 += bytes.fromhex("8B 3C 07")                         # MOV EDI,[EDI+EAX]      (RoomObject*)
    c2 += bytes.fromhex("83 7F 3C 04")                      # CMP dword [EDI+0x3c],4
    jne_skip = len(c2) + 1
    c2 += b"\x75\x00"                                       # JNE done
    c2 += bytes.fromhex("8B 87 88 03 00 00")                # MOV EAX,[EDI+0x388]
    c2 += bytes.fromhex("8B 8C 87 24 06 00 00")             # MOV ECX,[EDI+EAX*4+0x624] (ScreenInterface*)
    c2 += bytes.fromhex("85 C9")                            # TEST ECX,ECX
    je_skip = len(c2) + 1
    c2 += b"\x74\x00"                                       # JE done
    c2 += bytes.fromhex("F3 0F 10 4D EC")                   # MOVSS XMM1,[EBP-0x14]  (dt)
    c2 += bytes.fromhex("51")                               # PUSH ECX               (bool param_2)
    c2 += b"\xE8" + _rel32(cave2_va, len(c2), SCREEN_UPDATE_VA, 1)  # CALL ScreenInterface::update
    c2[jne_skip] = len(c2) - (jne_skip + 1)
    c2[je_skip] = len(c2) - (je_skip + 1)
    c2 += bytes.fromhex("0F 57 C9")                         # XORPS XMM1,XMM1
    c2 += b"\xE9" + _rel32(cave2_va, len(c2), RL_LATE_RESUME_VA, 1)

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c2)] = c2
    cave_cursor += len(c2)

    # Patch Site 1A (0x0052ef66): JMP cave1 + NOP
    data[off_upd:off_upd + 6] = b"\xE9" + struct.pack("<i", cave1_va - (UPD_SITE_VA + 5)) + b"\x90"
    # Patch Site 1B (0x0052f193): NOP out the old late CALL runFullFadeLogic
    data[off_fade:off_fade + 5] = b"\x90" * 5
    # Patch Site 2A (0x00536bbe): change JNE (75 1D) to JMP (EB 1D) to skip early ScreenInterface::update
    data[off_rl_early + 4] = 0xEB
    # Patch Site 2B (0x00536e5e): JMP cave2 + 7 NOPs
    data[off_rl_late:off_rl_late + 12] = b"\xE9" + struct.pack("<i", cave2_va - (RL_LATE_SITE_VA + 5)) + b"\x90" * 7

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix 34: Options > resolution takes several clicks per visible change (Issue #61).
# OISConfiguration::configure() builds `validResolutions` by looping over
# EnumDisplaySettingsW(NULL, i, &devmode) and appending every mode's
# (dmPelsWidth, dmPelsHeight).  Windows returns one mode per refresh rate (and
# per colour depth), so 1920x1080 at 60/75/100/120/144 Hz is five identical list
# entries, and every click on the resolution selector only moves one entry along.
# Fix: before appending a mode, scan the entries added so far and skip it if the
# same width x height is already in the list (the first occurrence is kept).  The
# saved setting is a "WxH" string that load() looks up in the list, so existing
# config files keep working.  Client only (the server has no display list).
# ============================================================

# ============================================================
# Free starbases ask for undocking permission like every other starbase.
#
# A starbase whose sector entry has dockcost=0 (or none) was treated as having no permission system at all: every
# check below returned "yes, you may leave" without looking for a request, so its docking-computer screen showed an
# empty page with both buttons greyed out, unlike every other station.  The checks are the five places that say
# "dockcost == 0 -> skip the permission records":
#   SpaceStation::requestUndockingClearance   (two checks: return true at once / do not look for an existing request)
#   SpaceStation::shipHasUndockingClearance   (return true at once)
#   SpaceStation::getDockingRequest           (return no request at once)
#   Ship::undock                              (do not remove the request when leaving)
# plus the save-game writer (V12), which stored "has permission" as 1 for such a station.
# Each is a conditional jump that is turned into "never taken" (or, for the save, "always taken"), so a free station
# now goes down the same path as one that charges a fee, with the fee being 0.  Jumpgates and depots keep the stock
# fee of 10 from the SpaceStation constructor and are not affected; the type-3 test in shipHasUndockingClearance is
# untouched.  tools/dock/test_free_permission.py runs the two clearance functions under emulation.
# ============================================================

FREE_PERMISSION_SITES = {
    # label: (client VA, server VA, expected bytes, replacement)
    "requestUndockingClearance, return true": (0x0051B9E3, 0x0051AEF3, "0F84BB000000", "909090909090"),
    "requestUndockingClearance, find request": (0x0051BA12, 0x0051AF22, "742A", "9090"),
    "shipHasUndockingClearance": (0x0051C35A, 0x0051B86A, "7427", "9090"),
    "getDockingRequest": (0x0051C39C, 0x0051B8AC, "7426", "9090"),
    "Ship::undock, remove request": (0x00512A80, 0x00512120, "0F8494000000", "909090909090"),
    "save-game permission flag": (0x004BD694, 0x004BD474, "7504", "EB04"),
}


def fix_free_station_undock_permission(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Free starbases ask for (free) undocking permission like the others" + (" (server)" if server else "")
    applied, skipped = _fix_lists(server)
    for name, (client_va, server_va, expected, _new) in FREE_PERMISSION_SITES.items():
        va = server_va if server else client_va
        if verify_site(data, pe, va, bytes.fromhex(expected), f"{label} ({name})") is None:
            skipped.append(label)
            return cave_cursor
    for name, (client_va, server_va, expected, new) in FREE_PERMISSION_SITES.items():
        off = _checked_offset(pe, server_va if server else client_va)
        data[off:off + len(expected) // 2] = bytes.fromhex(new)
    print(f"  [OK] {label}")
    applied.append(label)
    return cave_cursor


# ============================================================
# Fix 48: hailing a depot crashed the game.  PrivateCommsManager::switchTo (0x431140) sends type-1 starbases to the
# station comms screen (docking / undocking requests) but type 0 (ships) and type 3 (depots) down the conversation
# path.  The hail list already builds depot entries with generateSpaceStationComms, like starbases, and a depot has no
# conversation, so the conversation path went on with a null conversation and firstValidConversationOption
# (0x430EB0) read through it: a crash on Enter in the hail list.  Fix: a type-3 target takes the starbase path too, so
# a depot answers like a station.  Client only (the server has no comms screen).
# tools/comms/test_depot_hail.py checks the branch for every ship type.
# ============================================================

DEPOT_HAIL_SITE, DEPOT_HAIL_STATION, DEPOT_HAIL_OTHER = 0x0043116F, 0x00431174, 0x004311B3


def fix_depot_hail(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Hailing a depot no longer crashes (a depot answers like a starbase)"
    if verify_site(data, pe, DEPOT_HAIL_SITE, bytes.fromhex("83F801753F"), label) is None \
            or verify_site(data, pe, DEPOT_HAIL_OTHER, bytes.fromhex("85C07409"), label + " (other types)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    cave_va = ptch_va + cave_cursor
    cave = bytearray(bytes.fromhex("83F803" "7505" "B801000000" "83F801"))        # CMP EAX,3 ; JNE +5 ; MOV EAX,1 ; CMP EAX,1
    cave += b"\x0F\x85" + struct.pack("<i", DEPOT_HAIL_OTHER - (cave_va + len(cave) + 6))   # JNE  other ship types
    cave += b"\xE9" + struct.pack("<i", DEPOT_HAIL_STATION - (cave_va + len(cave) + 5))     # JMP  the starbase path
    cave += b"\x90" * (-len(cave) % 4)
    neutralize_relocations(data, pe, DEPOT_HAIL_SITE, 5, label)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave
    off = _checked_offset(pe, DEPOT_HAIL_SITE)
    data[off:off + 5] = b"\xE9" + struct.pack("<i", cave_va - (DEPOT_HAIL_SITE + 5))
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix 49: a torpedo tube that is spinning up said "idle", exactly like a tube that was not armed at all.  Both weapon
# state texts (the short one on the weapons terminal, ShipTextData 0x4F1170, and the advanced one, 0x4F1740) test
# Weapon::isSpinningUp and then push the same "`0idle" string as the not-armed case.  Fix: the spinning-up branch
# pushes its own text ("spinning" / "spinning up").  The two strings live in the cave; each site is a same-size
# `push len ; push str` edit that keeps the site's base relocation.  Client only.  tools/ui/test_spinup_label.py checks the sites and strings.
# ============================================================

SPINUP_LABEL_SITES = (
    # (VA of `push 6 ; push "`0idle"`, replacement text)
    (0x004F1192, b"`!spinning"),
    (0x004F1758, b"`!spinning up"),
)


def fix_spinup_label(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Torpedo tube state reads 'spinning up' while it spins up (it said 'idle')"
    for va, _text in SPINUP_LABEL_SITES:
        if verify_site(data, pe, va, bytes.fromhex("6A0668F0886100"), f"{label} (site {va:#x})") is None:
            FIXES_SKIPPED.append(label)
            return cave_cursor
    strings, blob = [], bytearray()
    for _va, text in SPINUP_LABEL_SITES:
        strings.append(ptch_va + cave_cursor + len(blob))
        blob += text + b"\0"
        blob += b"\x90" * (-len(blob) % 4)
    for (va, text), str_va in zip(SPINUP_LABEL_SITES, strings):
        # The `push imm32` already carries a base relocation (it pointed at the old string); that entry is KEPT, so the
        # loader rebases our string address under ASLR exactly as it did the original one.
        off = _checked_offset(pe, va)
        data[off:off + 7] = b"\x6A" + bytes([len(text)]) + b"\x68" + struct.pack("<I", str_va)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: rename the "Brand New" module config display string to "Basic" (Issue #73).
#
# Both module config display tables in .rdata (0x5df96c used by TradeEngine::resetModuleFilter /
# getModuleStatus / populateMechanicModules, and 0x5dfb70 used by TradeLocation::addRandomModules)
# point to 0x60c78c (`%Brand New). The armaments string at 0x60e824 (`0Brand New, paired with
# Second Hand in TradeEngine::populateMechanicArmaments) is separate and left untouched.
# ============================================================


def fix_brand_new_config_label(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Module config label: 'Brand New' -> 'Basic'"
    va = 0x0060C78C
    old = b"`%Brand New\x00"
    new = b"`%Basic\x00\x00\x00\x00\x00"
    assert len(old) == len(new)
    if verify_site(data, pe, va, old, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    off = _checked_offset(pe, va)
    data[off:off + len(new)] = new
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


# ============================================================
# Fix: replace Main Menu "News" 1.0.8 build notes with ois-patcher notes.
#
# assets/ui_mainmenu.txt renders VERSION_NOTES, which points to a 1139-byte (+ NUL = 1140)
# string in .rdata (Steam 0x617bd8 / GOG 0x616a68) referenced at 0x4edb04 / 0x4edad4.
# ============================================================

VERSION_NOTES_SLOT_SIZE = 1140
VERSION_NOTES_FMT_SLOT_SIZE = 420


def build_version_notes_text(version: str = PATCHER_VERSION) -> bytes:
    """Format in-game Main Menu News text using OIS color codes (`%, `7)."""
    text = (
        f"`%ois-patcher v{version}\n\n"
        "`%Latest Fixes\n"
        "`7 - EMCON deactivation now restores IFF if active before\n"
        "`7 - Docking with an open disconnected module keeps it off\n"
        "`7 - Connecting an open external module now shows a warning\n"
        "`7 - News highlights the first article on first open\n"
        "`7 - Helm Dock Con buttons appear on first boarding\n"
        "`7 - Module configs, emails and Brand New -> Basic fixes\n\n"
        "`%GUI Launcher and Update Checker\n"
        "`7Run ois_launcher.py (or launch_patcher_linux.sh /\n"
        "`7launch_patcher_windows.bat) for GUI update checks and changelog"
    )
    encoded = text.encode("ascii")
    assert len(encoded) < VERSION_NOTES_SLOT_SIZE, (
        f"VERSION_NOTES text too long ({len(encoded)} >= {VERSION_NOTES_SLOT_SIZE})"
    )
    return encoded.ljust(VERSION_NOTES_SLOT_SIZE, b"\x00")


def build_version_notes_format() -> bytes:
    """Format the outer News welcome/links wrapper (%s = VERSION_NOTES_TEXT)."""
    text = (
        "`7Objects in Space - Unofficial Bugfix Patch\n\n"
        "`7Report bugs, view changelog, or get updates on GitHub:\n"
        "`%%github.com/l33way/ois-patcher`7\n"
        "`%%github.com/Voidless7125/ois-patcher`7\n\n"
        "%s\n\n"
        "`7Thanks for playing - and happy flying!"
    )
    encoded = text.encode("ascii")
    assert len(encoded) < VERSION_NOTES_FMT_SLOT_SIZE, (
        f"VERSION_NOTES format too long ({len(encoded)} >= {VERSION_NOTES_FMT_SLOT_SIZE})"
    )
    return encoded.ljust(VERSION_NOTES_FMT_SLOT_SIZE, b"\x00")


def fix_version_notes(data, pe, ptch_va, ptch_off, cave_cursor):
    label = f"Main menu News notes: 'Version 1.0.8' -> 'ois-patcher v{PATCHER_VERSION}'"
    va = 0x00617BD8
    fmt_va = 0x00618050
    btn_len_va = 0x005299D3
    btn_va = 0x005299E3
    btn_str_va = 0x00620D94
    old_prefix = b"`%Version 1.0.8\n\n`%Linux\n"
    old_fmt_prefix = b"`7Hi and welcome to Objects in Space!\n\n`7For direct support"
    old_btn_bytes = b"\x68" + struct.pack("<I", btn_str_va)
    if (verify_site(data, pe, va, old_prefix, f"{label} (body)") is None
            or verify_site(data, pe, fmt_va, old_fmt_prefix, f"{label} (header)") is None
            or verify_site(data, pe, btn_len_va, b"\x6A\x04", f"{label} (button len)") is None
            or verify_site(data, pe, btn_va, old_btn_bytes, f"{label} (button)") is None):
        FIXES_SKIPPED.append(label)
        return cave_cursor
    new_blob = build_version_notes_text(PATCHER_VERSION)
    new_fmt = build_version_notes_format()
    new_btn_label = b"News [NEW!]\x00"
    off = _checked_offset(pe, va)
    fmt_off = _checked_offset(pe, fmt_va)
    btn_len_off = _checked_offset(pe, btn_len_va)
    btn_off = _checked_offset(pe, btn_va)
    cave_str_va = ptch_va + cave_cursor
    data[off:off + len(new_blob)] = new_blob
    data[fmt_off:fmt_off + len(new_fmt)] = new_fmt
    data[ptch_off + cave_cursor:ptch_off + cave_cursor + len(new_btn_label)] = new_btn_label
    data[btn_len_off:btn_len_off + 2] = b"\x6A" + bytes([len(new_btn_label) - 1])
    data[btn_off:btn_off + 5] = b"\x68" + struct.pack("<I", cave_str_va)
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(new_btn_label)


def fix_options_menu_extras(data, pe, ptch_va, ptch_off, cave_cursor):
    """Rename Main Menu Options to 'Options [NEW!]' and wire up SKIP_INTRO / ALWAYS_SHOW_MENU / ALTERNATE_TEXT."""
    label = "Options menu: 'Options [NEW!]' + Skip Intro / Always Show Menu / Alt Text toggles"
    btn_len_va = 0x00529B47
    btn_va = 0x00529B57
    btn_str_va = 0x00620D78
    str_hook_va = 0x004DCE85
    str_loop_va = 0x004DCE50
    str_ret_va = 0x004DCE8C
    bool_hook_va = 0x004DCEE0
    bool_resume_va = 0x004DCEEA
    bool_default_va = 0x004DD19B
    va_skipintro = 0x0065D509
    va_alwaysshow = 0x0065D505
    va_alttext = 0x0065D508

    old_btn = b"\x68" + struct.pack("<I", btn_str_va)
    old_str_hook = bytes.fromhex("83fe437cc633f6")
    old_bool_hook = b"\x49\x83\xF9\x41\x0F\x87" + struct.pack("<i", bool_default_va - (bool_hook_va + 10))
    if (verify_site(data, pe, btn_len_va, b"\x6A\x07", f"{label} (button len)") is None
            or verify_site(data, pe, btn_va, old_btn, f"{label} (button)") is None
            or verify_site(data, pe, str_hook_va, old_str_hook, f"{label} (str_to_id)") is None
            or verify_site(data, pe, bool_hook_va, old_bool_hook, f"{label} (get_bool_ptr)") is None):
        FIXES_SKIPPED.append(label)
        return cave_cursor

    base_va = ptch_va + cave_cursor
    cave = bytearray()

    def _emit_str(raw: bytes) -> int:
        va = base_va + len(cave)
        cave.extend(raw)
        return va

    btn_label_va = _emit_str(b"Options [NEW!]\x00")
    s_skip_va = _emit_str(b"SKIP_INTRO\x00")
    s_always_va = _emit_str(b"ALWAYS_SHOW_MENU\x00")
    s_alt_va = _emit_str(b"ALTERNATE_TEXT\x00")

    # _cstr_eq(ecx=a, edx=b) -> al=1 if equal else 0; preserves ecx, esi, ebx, edi, ebp
    cstr_eq_va = base_va + len(cave)
    cave.extend(bytes.fromhex(
        "5152"          # push ecx; push edx
        "8a01"          # mov al, [ecx]
        "3a02"          # cmp al, [edx]
        "7508"          # jne +8 (.ne)
        "84c0"          # test al, al
        "7409"          # jz +9 (.eq)
        "4142"          # inc ecx; inc edx
        "ebf2"          # jmp -14 (.loop)
        "32c05a59c3"    # .ne: xor al, al; pop edx; pop ecx; ret
        "b0015a59c3"    # .eq: mov al, 1; pop edx; pop ecx; ret
    ))

    # cave_str_to_id: extends 0x4dce85 loop tail
    cave_str_va = base_va + len(cave)
    cave.extend(b"\x83\xFE\x43")  # cmp esi, 0x43
    cave.extend(b"\x0F\x8C" + struct.pack("<i", str_loop_va - (base_va + len(cave) + 6)))
    cave.extend(bytes.fromhex("8d4d0883fb100f43cf"))  # lea ecx,[ebp+8]; cmp ebx,0x10; cmovae ecx,edi

    for str_va, id_val in ((s_skip_va, 0x43), (s_always_va, 0x44), (s_alt_va, 0x45)):
        # PIC: call $+5; pop edx; add edx, (str_va - .pic)
        cave.extend(b"\xE8\x00\x00\x00\x00")
        pic_va = base_va + len(cave)
        cave.extend(b"\x5A\x81\xC2" + struct.pack("<i", str_va - pic_va))
        cave.extend(b"\xE8" + struct.pack("<i", cstr_eq_va - (base_va + len(cave) + 5)))
        cave.extend(b"\x84\xC0\x74\x0A")  # test al, al; jz +10
        cave.extend(b"\xBE" + struct.pack("<I", id_val))  # mov esi, id_val
        cave.extend(b"\xE9" + struct.pack("<i", str_ret_va - (base_va + len(cave) + 5)))

    cave.extend(b"\x33\xF6")  # xor esi, esi
    cave.extend(b"\xE9" + struct.pack("<i", str_ret_va - (base_va + len(cave) + 5)))

    # cave_get_bool_ptr: extends 0x4dcee0 switch (PIC)
    cave_bool_va = base_va + len(cave)
    for id_val, target_va in ((0x43, va_skipintro), (0x44, va_alwaysshow), (0x45, va_alttext)):
        # cmp ecx, id_val; jne +12 (skips call(5)+pop(1)+add(5)+ret(1) = 12 bytes)
        cave.extend(bytes([0x83, 0xF9, id_val, 0x75, 0x0C]))
        cave.extend(b"\xE8\x00\x00\x00\x00")
        pic_va = base_va + len(cave)
        cave.extend(b"\x58\x05" + struct.pack("<i", target_va - pic_va) + b"\xC3")  # pop eax; add eax, delta; ret

    cave.extend(b"\x49\x83\xF9\x41")  # dec ecx; cmp ecx, 0x41
    cave.extend(b"\x0F\x87" + struct.pack("<i", bool_default_va - (base_va + len(cave) + 6)))
    cave.extend(b"\xE9" + struct.pack("<i", bool_resume_va - (base_va + len(cave) + 5)))

    data[ptch_off + cave_cursor:ptch_off + cave_cursor + len(cave)] = cave

    btn_len_off = _checked_offset(pe, btn_len_va)
    btn_off = _checked_offset(pe, btn_va)
    str_off = _checked_offset(pe, str_hook_va)
    bool_off = _checked_offset(pe, bool_hook_va)
    data[btn_len_off:btn_len_off + 2] = b"\x6A\x0E"
    data[btn_off:btn_off + 5] = b"\x68" + struct.pack("<I", btn_label_va)
    data[str_off:str_off + 7] = b"\xE9" + struct.pack("<i", cave_str_va - (str_hook_va + 5)) + b"\x90\x90"
    data[bool_off:bool_off + 10] = b"\xE9" + struct.pack("<i", cave_bool_va - (bool_hook_va + 5)) + b"\x90" * 5

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


# ============================================================
# Fix: turning off EMCON restores IFF if it was active before EMCON (Issue #39).
#
# ShipInterface::doActiveEMCONMode clears SystemManager::iffActive (byte [esi+0x40]+0x34) without saving
# whether IFF was on, so doDeactivateEMCONMode leaves IFF off.  Save the previous state in a 1-byte
# static in .ptch (addressed PIC via call $+5 / pop) and restore it when deactivating EMCON.  Client only.
# ============================================================


def fix_emcon_restore_iff(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "EMCON deactivation restores IFF if it was active before EMCON"
    ACTIVE_SITE = 0x004E0026      # mov eax,[esi+0x40]; push -1; push 3
    DEACT_SITE = 0x004E015E       # mov ecx,[esi+0x40]; xor edi,edi
    if (verify_site(data, pe, ACTIVE_SITE, bytes.fromhex("8B46406AFF6A03"), f"{label} (activate)") is None
            or verify_site(data, pe, DEACT_SITE, bytes.fromhex("8B4E4033FF"), f"{label} (deactivate)") is None):
        FIXES_SKIPPED.append(label)
        return cave_cursor

    saved_iff_va = ptch_va + cave_cursor
    save_stub_va = saved_iff_va + 4

    save_stub = bytearray()
    save_stub += bytes.fromhex("8B46408A5034E80000000059")
    base_va = save_stub_va + len(save_stub) - 1
    save_stub += b"\x88\x91" + struct.pack("<i", saved_iff_va - base_va)
    save_stub += bytes.fromhex("6AFF6A03")
    save_stub += b"\xE9" + struct.pack("<i", (ACTIVE_SITE + 7) - (save_stub_va + len(save_stub) + 5))

    restore_stub_va = save_stub_va + len(save_stub)
    restore_stub = bytearray()
    restore_stub += bytes.fromhex("8B4E40E80000000058")
    base2_va = restore_stub_va + len(restore_stub) - 1
    disp2 = struct.pack("<i", saved_iff_va - base2_va)
    restore_stub += b"\x8A\x90" + disp2
    restore_stub += bytes.fromhex("84D2740B")
    restore_stub += b"\xC6\x80" + disp2 + b"\x00"
    restore_stub += bytes.fromhex("C6413401")
    restore_stub += bytes.fromhex("33FF")
    restore_stub += b"\xE9" + struct.pack("<i", (DEACT_SITE + 5) - (restore_stub_va + len(restore_stub) + 5))

    blob = bytes(4) + save_stub + restore_stub
    blob += b"\x90" * (-len(blob) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off_act = _checked_offset(pe, ACTIVE_SITE)
    data[off_act:off_act + 7] = b"\xE9" + struct.pack("<i", save_stub_va - (ACTIVE_SITE + 5)) + b"\x90\x90"
    off_deact = _checked_offset(pe, DEACT_SITE)
    data[off_deact:off_deact + 5] = b"\xE9" + struct.pack("<i", restore_stub_va - (DEACT_SITE + 5))

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: docking no longer force-connects disconnected or open modules (Issue #62).
#
# Ship::setDocked unconditionally loops over every ShipModule and calls connectToShip (0x4aeb30 client /
# 0x4ae9f0 server) whenever stayInEmcon is false -- even if the ship was not in EMCON, or if a module
# is open in engineering (shield [ecx+0x63]!=0, panel [ecx+0x1c]!=0, or any bolt [ecx+0x1e..0x21]==0).
# Only run the EMCON-restore loop when the ship was actually in EMCON, and skip open modules.
# ============================================================


def fix_dock_open_module_stay_off(data, pe, ptch_va, ptch_off, cave_cursor, server=False):
    label = "Docking does not force-connect disconnected or open modules"
    if server:
        CHECK_SITE, SKIP_TARGET, CALL_SITE, CONNECT_FN = 0x005119E2, 0x00511A21, 0x00511A0B, 0x004AE9F0
        exp_check = bytes.fromhex("8A5D1084DB7538")
    else:
        CHECK_SITE, SKIP_TARGET, CALL_SITE, CONNECT_FN = 0x00512265, 0x005122A8, 0x00512290, 0x004AEB30
        exp_check = bytes.fromhex("8A5D1084DB753C")
    if (verify_site(data, pe, CHECK_SITE, exp_check, f"{label} (emcon check)") is None
            or verify_site(data, pe, CALL_SITE, b"\xE8" + struct.pack("<i", CONNECT_FN - (CALL_SITE + 5)),
                           f"{label} (connect call)") is None):
        FIXES_SKIPPED.append(label)
        return cave_cursor

    emcon_stub_va = ptch_va + cave_cursor
    emcon_stub = bytearray()
    emcon_stub += bytes.fromhex("8A5D1084DB0F85")
    emcon_stub += struct.pack("<i", SKIP_TARGET - (emcon_stub_va + len(emcon_stub) + 4))
    emcon_stub += bytes.fromhex("80BEE4000000000F84")
    emcon_stub += struct.pack("<i", SKIP_TARGET - (emcon_stub_va + len(emcon_stub) + 4))
    emcon_stub += b"\xE9" + struct.pack("<i", (CHECK_SITE + 7) - (emcon_stub_va + len(emcon_stub) + 5))

    guard_stub_va = emcon_stub_va + len(emcon_stub)
    guard_stub = bytearray()
    guard_stub += bytes.fromhex("80796300751A80791C00751433C0807C011E00740B4083F8047CF3")
    guard_stub += b"\xE9" + struct.pack("<i", CONNECT_FN - (guard_stub_va + len(guard_stub) + 5))
    guard_stub += bytes.fromhex("C20400")

    blob = emcon_stub + guard_stub
    blob += b"\x90" * (-len(blob) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off_chk = _checked_offset(pe, CHECK_SITE)
    data[off_chk:off_chk + 7] = b"\xE9" + struct.pack("<i", emcon_stub_va - (CHECK_SITE + 5)) + b"\x90\x90"
    off_call = _checked_offset(pe, CALL_SITE)
    data[off_call:off_call + 5] = b"\xE8" + struct.pack("<i", guard_stub_va - (CALL_SITE + 5))

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: News list highlights the first article on initial open (Issue #47).
#
# EmailManager::showNews passes `this->currentNewsIndex` (`[esi]`, which starts at -1) as
# TextEngine::showList's `selectedIndex` parameter.  When `selectedIndex == -1`, showList leaves
# `TextEngine::selectedListItem` untouched (-1), so no star marker appears and Enter errors out.
# Clamp negative `selectedIndex` to 0 so the first article is selected on initial open while
# preserving the index when returning from reading a later article.  Client only.
# ============================================================


def fix_news_initial_selection(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "News list selects the first article on initial open"
    SITE = 0x004B5823             # lea eax,[ebp-0x4c]; push dword ptr [esi]
    if verify_site(data, pe, SITE, bytes.fromhex("8D45B4FF36"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    # stub:
    #   mov eax, [esi]          (currentNewsIndex; may be -1 or >= count if uninitialized/stale)
    #   mov ecx, [esi+0x38]
    #   sub ecx, [esi+0x34]
    #   sar ecx, 2              (article count)
    #   cmp eax, ecx            (unsigned: catches both < 0 and >= count)
    #   jb ok
    #   xor eax, eax
    # ok:
    #   pop edx
    #   push eax
    #   lea eax, [ebp-0x4c]
    #   jmp edx
    stub = bytes.fromhex("8B068B4E382B4E34C1F9023BC1720233C05A508D45B4FFE2")
    blob = stub + b"\x90" * (-len(stub) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + 5] = b"\xE8" + struct.pack("<i", stub_va - (SITE + 5))

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: disable/grey out Connect button while a module is open in Engineering (Issue #67).
#
# ShipData::checkPwrCurrentModuleOff (PWR_CURRENT_MODULE_OFF) only checked `[eax+0x63] == 0`
# (disconnected), unlike checkEngModuleCanBeConnected which also requires the front panel
# `[eax+0x1c] == 0` and all 4 bolts `[eax+0x1e..0x21] != 0`.  Checking those same conditions here
# causes ui_generic.txt's existing `greyedbutton` (!PWR_CURRENT_MODULE_OFF) to disable Connect
# whenever the module is open or unbolted.  Client only.
# ============================================================


def fix_pwr_connect_open_module_guard(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Power/Connect button stays greyed out while module is open in Engineering"
    SITE = 0x004D3AD3             # cmp byte [eax+0x63], 0; sete bl; jmp 0x4d3ade
    if verify_site(data, pe, SITE, bytes.fromhex("807863000F94C3EB02"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    # stub (eax = ShipModule*):
    #   cmp byte [eax+0x63], 0 / jne off_fail
    #   cmp byte [eax+0x1c], 0 / jne off_fail
    #   xor ecx, ecx
    # loop:
    #   cmp byte [eax+ecx+0x1e], 0 / je off_fail
    #   inc ecx / cmp ecx, 4 / jl loop
    #   mov bl, 1 / jmp SITE + 9
    # off_fail:
    #   xor bl, bl / jmp SITE + 9
    stub = bytearray()
    stub += bytes.fromhex("80786300751C80781C00751633C9807C081E00740D4183F9047CF3B301")
    stub += b"\xE9" + struct.pack("<i", (SITE + 9) - (stub_va + len(stub) + 5))
    off_fail_off = len(stub)
    stub += bytes.fromhex("32DB")
    stub += b"\xE9" + struct.pack("<i", (SITE + 9) - (stub_va + len(stub) + 5))
    assert stub[5] == off_fail_off - 6 and stub[11] == off_fail_off - 12 and stub[20] == off_fail_off - 21

    blob = bytes(stub) + b"\x90" * (-len(stub) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + 9] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90\x90\x90\x90"

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: rebuild TopBar tabs when tab visibility changes without invalidating the active tab (Issue #48).
#
# RoomObject::recheckTabs updates each tab's `valid` byte ([ebx+ecx+0x4]) and only calls
# resetScreen/resetTopBars if the *active* tab became invalid.  When other tabs (e.g. Helm,
# Weapons, Cargo) become valid while the active tab (e.g. Dock Con) stays valid, recheckTabs
# returns without rebuilding TopBar, leaving the monitor showing only one tab until clicked twice.
# Track a `changed` flag in [ebp-0x5] (unused stack space from `sub esp, 0xc`) and call
# RoomObject::resetTopBars(false) whenever any tab's visibility changed.  Client only.
# ============================================================


def fix_recheck_tabs_rebuild_topbar(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Screen tabs rebuild TopBar when tab visibility changes"
    INIT_SITE = 0x0053DB95        # mov edi,[esi+0x394]; xor ecx,ecx
    CHG_SITE = 0x0053DC0D         # cmp al,[ebx+ecx+0x4]; je +4; mov [ebx+ecx+0x4],al
    CHK_SITE = 0x0053DC4C         # cmp byte [edi+eax*8+0x4],0; jne 0x53dcc6
    NULL_SITE = 0x0053D3D0        # mov eax,[esi]; mov edi,[eax+0x17c] (null-deref if tab screen is NULL)
    NULL_SKIP = 0x0053D493
    DONE_TARGET = 0x0053DCC6
    RESET_TOPBARS = 0x0053D390
    if (verify_site(data, pe, INIT_SITE, bytes.fromhex("8BBE9403000033C9"), f"{label} (init)") is None
            or verify_site(data, pe, CHG_SITE, bytes.fromhex("3A440B04740488440B04"), f"{label} (change)") is None
            or verify_site(data, pe, CHK_SITE, bytes.fromhex("807CC704007573"), f"{label} (check)") is None
            or verify_site(data, pe, NULL_SITE, bytes.fromhex("8B068BB87C010000"), f"{label} (null guard)") is None):
        FIXES_SKIPPED.append(label)
        return cave_cursor

    init_va = ptch_va + cave_cursor
    init_stub = bytearray(bytes.fromhex("C645FB008BBE9403000033C9"))
    init_stub += b"\xE9" + struct.pack("<i", (INIT_SITE + 8) - (init_va + len(init_stub) + 5))

    chg_va = init_va + len(init_stub)
    chg_stub = bytearray(bytes.fromhex("3A440B040F84"))
    chg_stub += struct.pack("<i", (CHG_SITE + 10) - (chg_va + len(chg_stub) + 4))
    chg_stub += bytes.fromhex("88440B04C645FB01")
    chg_stub += b"\xE9" + struct.pack("<i", (CHG_SITE + 10) - (chg_va + len(chg_stub) + 5))

    chk_va = chg_va + len(chg_stub)
    chk_stub = bytearray(bytes.fromhex("807CC704000F84"))
    chk_stub += struct.pack("<i", (CHK_SITE + 7) - (chk_va + len(chk_stub) + 4))
    chk_stub += bytes.fromhex("807DFB000F84")
    chk_stub += struct.pack("<i", DONE_TARGET - (chk_va + len(chk_stub) + 4))
    chk_stub += bytes.fromhex("6A008BCE")
    chk_stub += b"\xE8" + struct.pack("<i", RESET_TOPBARS - (chk_va + len(chk_stub) + 5))
    chk_stub += b"\xE9" + struct.pack("<i", DONE_TARGET - (chk_va + len(chk_stub) + 5))

    null_va = chk_va + len(chk_stub)
    null_stub = bytearray(bytes.fromhex("8B0685C00F84"))
    null_stub += struct.pack("<i", NULL_SKIP - (null_va + len(null_stub) + 4))
    null_stub += bytes.fromhex("8BB87C010000")
    null_stub += b"\xE9" + struct.pack("<i", (NULL_SITE + 8) - (null_va + len(null_stub) + 5))

    blob = init_stub + chg_stub + chk_stub + null_stub
    blob += b"\x90" * (-len(blob) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off_init = _checked_offset(pe, INIT_SITE)
    data[off_init:off_init + 8] = b"\xE9" + struct.pack("<i", init_va - (INIT_SITE + 5)) + b"\x90\x90\x90"
    off_chg = _checked_offset(pe, CHG_SITE)
    data[off_chg:off_chg + 10] = b"\xE9" + struct.pack("<i", chg_va - (CHG_SITE + 5)) + b"\x90" * 5
    off_chk = _checked_offset(pe, CHK_SITE)
    data[off_chk:off_chk + 7] = b"\xE9" + struct.pack("<i", chk_va - (CHK_SITE + 5)) + b"\x90\x90"
    off_null = _checked_offset(pe, NULL_SITE)
    data[off_null:off_null + 8] = b"\xE9" + struct.pack("<i", null_va - (NULL_SITE + 5)) + b"\x90\x90\x90"

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: hide RCTR active/inactive on unidentified (?) Nav Map contacts unless
# sensors have detected reactor activity (so ghosts don't leak via RCTR: unknown).
#
# In the Nav Map info panel (0x4f7c71), RCTR defaults to "`$unknown" and then
# checks realObject->shipData->isModuleActive(REACTOR).  Because sensor ghosts
# have realObject == NULL, they always show "unknown", while real ships leak
# "active"/"inactive" even before identification.  Keep "unknown" while
# analysisTimeRemaining ([entry+0x118]) > 0 unless REAC ([entry+0x10f]) is lit.
# Client only.
# ============================================================


def fix_navmap_rctr_unknown_for_unidentified(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Nav Map: unidentified (?) contacts show RCTR unknown unless sensors detect reactor"
    SITE = 0x004F7C71               # mov eax, [edi+0x130] (6 bytes)
    UNKNOWN_TARGET = 0x004F7CC3
    if verify_site(data, pe, SITE, bytes.fromhex("8B8730010000"), label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    s += bytes.fromhex("F30F108718010000")          # movss xmm0, [edi+0x118]
    s += bytes.fromhex("0F57C9")                    # xorps xmm1, xmm1
    s += bytes.fromhex("0F2FC1")                    # comiss xmm0, xmm1
    jbe_normal = len(s); s += bytes.fromhex("7600") # jbe .normal
    s += bytes.fromhex("80BF0F01000000")            # cmp byte [edi+0x10f], 0
    jne_normal = len(s); s += bytes.fromhex("7500") # jne .normal
    s += b"\xE9" + struct.pack("<i", UNKNOWN_TARGET - (stub_va + len(s) + 5))

    normal_pos = len(s)
    s += bytes.fromhex("8B8730010000")              # mov eax, [edi+0x130]
    s += b"\xE9" + struct.pack("<i", (SITE + 6) - (stub_va + len(s) + 5))

    s[jbe_normal + 1] = normal_pos - (jbe_normal + 2)
    s[jne_normal + 1] = normal_pos - (jne_normal + 2)

    blob = bytes(s) + b"\x90" * (-len(s) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + 6] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90"

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: scale sensor ghost spawn distance to the player's actual sensor range.
#
# Vanilla spawns ghosts at a hardcoded 8d10 + 35 Gm (43..115 Gm, avg 79 Gm),
# which is far closer than typical real-ship detection range (~200..350 Gm) and
# makes ghosts trivially obvious.  Multiply (8d10 + 35) by
# 3.0 * sensorquality * (efficiency / 100.0), floored at 43 Gm so damaged
# sensors never spawn ghosts inside the ship.  Client only.
# ============================================================


def fix_sensor_ghost_range(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Sensor ghosts scale spawn distance to player's sensor range"
    SITE = 0x00515689               # add edi, 0x23; cvtdq2ps xmm1,xmm1; movd xmm2,edi; cvtdq2ps xmm2,xmm2
    GET_EFF_FN = 0x00437E40
    EXPECT = bytes.fromhex("83C7230F5BC9660F6ED70F5BD2")
    if verify_site(data, pe, SITE, EXPECT, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    s += bytes.fromhex("83C723")                    # add edi, 35
    s += bytes.fromhex("505152")                    # push eax, ecx, edx
    s += bytes.fromhex("8B458C")                    # mov eax, [ebp-0x74] (Ship*)
    s += bytes.fromhex("85C0")                      # test eax, eax
    je_done_1 = len(s); s += bytes.fromhex("7400")
    s += bytes.fromhex("8B4040")                    # mov eax, [eax+0x40] (ShipData*)
    s += bytes.fromhex("85C0")                      # test eax, eax
    je_done_2 = len(s); s += bytes.fromhex("7400")
    s += bytes.fromhex("8B08")                      # mov ecx, [eax] (SensorModule*)
    s += bytes.fromhex("85C9")                      # test ecx, ecx
    je_done_3 = len(s); s += bytes.fromhex("7400")
    s += bytes.fromhex("8B490C")                    # mov ecx, [ecx+0x0c] (SensorComponentContainer*)
    s += bytes.fromhex("85C9")                      # test ecx, ecx
    je_done_3b = len(s); s += bytes.fromhex("7400")
    s += b"\xE8" + struct.pack("<i", GET_EFF_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("F30F2AC0")                  # cvtsi2ss xmm0, eax
    s += bytes.fromhex("B80000C842")                # mov eax, 100.0f
    s += bytes.fromhex("660F6ED0")                  # movd xmm2, eax
    s += bytes.fromhex("F30F5EC2")                  # divss xmm0, xmm2
    s += bytes.fromhex("8B458C")                    # mov eax, [ebp-0x74]
    s += bytes.fromhex("8B4040")                    # mov eax, [eax+0x40]
    s += bytes.fromhex("8B00")                      # mov eax, [eax]
    s += bytes.fromhex("8B4008")                    # mov eax, [eax+0x08] (SensorClass*)
    s += bytes.fromhex("85C0")                      # test eax, eax
    je_done_4 = len(s); s += bytes.fromhex("7400")
    s += bytes.fromhex("F30F5980E4000000")          # mulss xmm0, [eax+0xe4] (sensorquality)
    s += bytes.fromhex("B800004040")                # mov eax, 3.0f
    s += bytes.fromhex("660F6ED0")                  # movd xmm2, eax
    s += bytes.fromhex("F30F59C2")                  # mulss xmm0, xmm2
    s += bytes.fromhex("F30F2AD7")                  # cvtsi2ss xmm2, edi
    s += bytes.fromhex("F30F59D0")                  # mulss xmm2, xmm0
    s += bytes.fromhex("F30F2CC2")                  # cvttss2si eax, xmm2
    s += bytes.fromhex("83F82B")                    # cmp eax, 43
    jl_done_5 = len(s); s += bytes.fromhex("7C00")
    s += bytes.fromhex("8BF8")                      # mov edi, eax

    done_pos = len(s)
    s += bytes.fromhex("5A5958")                    # pop edx, ecx, eax
    s += bytes.fromhex("660F6E4DD4")                # movd xmm1, [ebp-0x2c] (reload bearing)
    s += bytes.fromhex("0F5BC9")                    # cvtdq2ps xmm1, xmm1
    s += bytes.fromhex("660F6ED7")                  # movd xmm2, edi
    s += bytes.fromhex("0F5BD2")                    # cvtdq2ps xmm2, xmm2
    s += b"\xE9" + struct.pack("<i", (SITE + len(EXPECT)) - (stub_va + len(s) + 5))

    s[je_done_1 + 1] = done_pos - (je_done_1 + 2)
    s[je_done_2 + 1] = done_pos - (je_done_2 + 2)
    s[je_done_3 + 1] = done_pos - (je_done_3 + 2)
    s[je_done_3b + 1] = done_pos - (je_done_3b + 2)
    s[je_done_4 + 1] = done_pos - (je_done_4 + 2)
    s[jl_done_5 + 1] = done_pos - (jl_done_5 + 2)

    blob = bytes(s) + b"\x90" * (-len(s) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + len(EXPECT)] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90" * (len(EXPECT) - 5)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: scale module boot-screen line progress to effective boottime so all
# boot lines always finish playing before the module comes online.
#
# In the module update loop (0x4af070), vanilla computes bootPct ([ebx+0x28])
# from the *unmodified* boottime ([moduleClass+0x8c]), then computes the real
# effective boottime (xmm2) scaled by getBootMultiplier (0x4ae5a0) for module
# types 3 and 7 (with an extra 0.5x for type 7).  As a result, modules finish
# booting while the boot screen is only ~20-50% through its lines.
# Compute effectiveBoottime first and use it for bootPct without changing how
# long booting actually takes.  Client only.
# ============================================================


def fix_boot_screen_progress_scale(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Module boot screens scale line speed to effective boot time"
    SITE = 0x004AF070               # movd xmm0, [ecx+0x8c] ... up to 0x4af0e5
    CONT_VA = 0x004AF0E5            # movss xmm0, [ebx+0x24]; comiss xmm0, xmm2
    MULT_FN = 0x004AE5A0
    EXPECT = bytes.fromhex("660F6E818C0000000F5BC0F30F5EC8")
    if verify_site(data, pe, SITE, EXPECT, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    s += bytes.fromhex("660F6E918C000000")          # movd xmm2, [ecx+0x8c]
    s += bytes.fromhex("0F5BD2")                    # cvtdq2ps xmm2, xmm2
    s += bytes.fromhex("8B4104")                    # mov eax, [ecx+0x04] (module type)
    s += bytes.fromhex("83F803")                    # cmp eax, 3
    jne_chk7 = len(s); s += bytes.fromhex("7500")   # jne .chk7
    s += bytes.fromhex("8BCB")                      # mov ecx, ebx
    s += b"\xE8" + struct.pack("<i", MULT_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("8B4308")                    # mov eax, [ebx+0x08]
    s += bytes.fromhex("0F28D0")                    # movaps xmm2, xmm0
    s += bytes.fromhex("660F6E888C000000")          # movd xmm1, [eax+0x8c]
    s += bytes.fromhex("0F5BC9")                    # cvtdq2ps xmm1, xmm1
    s += bytes.fromhex("F30F59D1")                  # mulss xmm2, xmm1
    jmp_calc_1 = len(s); s += bytes.fromhex("EB00") # jmp .calc_pct

    chk7_pos = len(s)
    s += bytes.fromhex("83F807")                    # cmp eax, 7
    jne_calc_2 = len(s); s += bytes.fromhex("7500") # jne .calc_pct
    s += bytes.fromhex("8BCB")                      # mov ecx, ebx
    s += b"\xE8" + struct.pack("<i", MULT_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("8B4308")                    # mov eax, [ebx+0x08]
    s += bytes.fromhex("BA0000003F")                # mov edx, 0.5f
    s += bytes.fromhex("660F6ECA")                  # movd xmm1, edx
    s += bytes.fromhex("F30F59C1")                  # mulss xmm0, xmm1
    s += bytes.fromhex("660F6E908C000000")          # movd xmm2, [eax+0x8c]
    s += bytes.fromhex("0F5BD2")                    # cvtdq2ps xmm2, xmm2
    s += bytes.fromhex("F30F59D0")                  # mulss xmm2, xmm0

    calc_pos = len(s)
    s += bytes.fromhex("0F57C0")                    # xorps xmm0, xmm0
    s += bytes.fromhex("0F2FD0")                    # comiss xmm2, xmm0
    jbe_done = len(s); s += bytes.fromhex("7600")   # jbe .done
    s += bytes.fromhex("F30F104B24")                # movss xmm1, [ebx+0x24]
    s += bytes.fromhex("F30F5ECA")                  # divss xmm1, xmm2
    s += bytes.fromhex("B80000C842")                # mov eax, 100.0f
    s += bytes.fromhex("660F6EC0")                  # movd xmm0, eax
    s += bytes.fromhex("F30F59C8")                  # mulss xmm1, xmm0
    s += bytes.fromhex("F30F2CC1")                  # cvttss2si eax, xmm1
    s += bytes.fromhex("894328")                    # mov [ebx+0x28], eax

    done_pos = len(s)
    s += b"\xE9" + struct.pack("<i", CONT_VA - (stub_va + len(s) + 5))

    s[jne_chk7 + 1] = chk7_pos - (jne_chk7 + 2)
    s[jmp_calc_1 + 1] = calc_pos - (jmp_calc_1 + 2)
    s[jne_calc_2 + 1] = calc_pos - (jne_calc_2 + 2)
    s[jbe_done + 1] = done_pos - (jbe_done + 2)

    blob = bytes(s) + b"\x90" * (-len(s) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + len(EXPECT)] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90" * (len(EXPECT) - 5)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: Report detected hack attempts to authorities & aggro the target.
#
# In onHackDetected (0x00508080), only Pirates (role == 2) and reckless
# smugglers (role == 1 with contraband) react to a detected hack.  Every other
# ship -- including Authorities and law-abiding Traders -- falls through to
# 0x00508181, logs "Hack detected by vessel, attempt cancelled", and does
# nothing (often telling the player "Scans are clean. Travel safely!" right
# afterwards).
#
# Hook 0x00508181 (14 bytes) to replay the log call, then:
#   1) Deduplicate on ai->target == attacker so a single failed hack never
#      spams multiple PIRACY FINE emails.
#   2) Check attacker->isIFFOn() (BYTE PTR [[edi+0x40]+0x34]):
#      - IFF ON:  set ai->target = attacker, ai->aggroTimer = 120.0f, log a
#                 warning message to the player, and call
#                 GameLogic::reportBelligerent(attacker->rego, 1) once.
#      - IFF OFF: do NOT report or fine the player (authorities don't know
#                 who you are yet); log a warning that the vessel is alerted.
# ============================================================


def fix_hack_detected_report(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Detected hack reports attacker to authorities & aggros target"
    SITE = 0x00508181
    RESUME = 0x0050818F
    LOG_FN = 0x00529010
    STR_COPY_FN = 0x00402720
    GET_GAMELOGIC_FN = 0x004125A0
    REPORT_BELLIGERENT_FN = 0x004A8B50
    EXPECT = bytes.fromhex("ffb724020000e8840e020083c40c")

    if verify_site(data, pe, SITE, EXPECT, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    # Embed our two short comms warning strings right after the stub (PIC via call/pop or fixed ptch_va).
    msg_iff_on = b"WARNING: Cease hacking immediately! Reported to authorities.\x00"
    msg_iff_off = b"Vessel alerted to hack attempt! (IFF off: identity unknown)\x00"

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    # Replay: push [edi+0x224]; call 0x529010; add esp, 0x0c
    s += bytes.fromhex("ffb724020000")
    s += b"\xE8" + struct.pack("<i", LOG_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("83c40c")

    # Preserve caller-saved registers
    s += bytes.fromhex("505152")  # push eax; push ecx; push edx

    # mov eax, [ebx+0x44]; test eax, eax; je .skip (near jump)
    s += bytes.fromhex("8b434485c0")
    je_skip_1 = len(s)
    s += b"\x0f\x84\x00\x00\x00\x00"

    # Deduplicate: cmp [eax+0x40], edi; je .skip  (near jump)
    s += bytes.fromhex("397840")
    je_skip_2 = len(s)
    s += b"\x0f\x84\x00\x00\x00\x00"

    # Save esi (we'll hold ai = [ebx+0x44] in esi across helper calls)
    s += bytes.fromhex("56")      # push esi
    s += bytes.fromhex("8bf0")    # mov esi, eax

    # Check attacker IFF: mov ecx, [edi+0x40]; test ecx, ecx; je .iff_off; cmp byte ptr [ecx+0x34], 0; je .iff_off
    s += bytes.fromhex("8b4f4085c9")
    je_iff_off_1 = len(s)
    s += b"\x74\x00"
    s += bytes.fromhex("80793400")
    je_iff_off_2 = len(s)
    s += b"\x74\x00"

    # --- IFF ON path ---
    # mov [esi+0x40], edi; mov [esi+0x44], 120.0f
    s += bytes.fromhex("897e40c746440000f042")

    # 1) On-screen warning message (PIC)
    s += bytes.fromhex("e800000000")      # call .next1
    pic_on_base = len(s)
    s += bytes.fromhex("5a81c200000000")  # pop edx; add edx, delta
    fix_msg_on = len(s) - 4
    s += bytes.fromhex("526a03ffb724020000")
    s += b"\xE8" + struct.pack("<i", LOG_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("83c40c")

    # 2) Broadcast on RTCOMMS for all ships to see (0x0051a490)
    BROADCAST_FN = 0x0051A490
    STR_ASSIGN_FN = 0x004028D0
    comms_iff_on = b"SECURITY ALERT! Vessel attempting unauthorized hack! Reporting to authorities."
    comms_iff_off = b"SECURITY ALERT! Unidentified vessel attempting unauthorized hack!"

    s += bytes.fromhex("837e3c00")        # cmp [esi+0x3c], 0
    je_no_bc_on = len(s)
    s += b"\x74\x00"
    s += bytes.fromhex("83ec188bcc")      # sub esp, 0x18; mov ecx, esp
    s += bytes.fromhex("c7411000000000c741140f000000c60100")  # empty SSO std::string
    s += b"\x68" + struct.pack("<I", len(comms_iff_on))
    s += bytes.fromhex("e800000000")      # call .bc_on_pic
    pic_bc_on_base = len(s)
    s += bytes.fromhex("5a81c200000000")  # pop edx; add edx, delta
    fix_bc_on = len(s) - 4
    s += bytes.fromhex("52")              # push edx
    s += b"\xE8" + struct.pack("<i", STR_ASSIGN_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("83ec188bcc")      # sub esp, 0x18; mov ecx, esp
    s += bytes.fromhex("8b566c81c23802000052")  # mov edx, [esi+0x6c]; add edx, 0x238; push edx
    s += b"\xE8" + struct.pack("<i", STR_COPY_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("8b4e3c6a03")      # mov ecx, [esi+0x3c]; push 3
    s += b"\xE8" + struct.pack("<i", BROADCAST_FN - (stub_va + len(s) + 5))
    no_bc_on_pos = len(s)
    s[je_no_bc_on + 1] = no_bc_on_pos - (je_no_bc_on + 2)

    # 3) GameLogic::getInstance()->reportBelligerent(attacker->rego, 1)
    s += bytes.fromhex("83ec18")          # sub esp, 0x18
    s += bytes.fromhex("8bcc")            # mov ecx, esp
    s += bytes.fromhex("8d8738020000")    # lea eax, [edi+0x238]
    s += b"\x50"                          # push eax
    s += b"\xE8" + struct.pack("<i", STR_COPY_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("6a01")            # push 1
    s += b"\xE8" + struct.pack("<i", GET_GAMELOGIC_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("8bc8")            # mov ecx, eax
    s += b"\xE8" + struct.pack("<i", REPORT_BELLIGERENT_FN - (stub_va + len(s) + 5))
    jmp_pop_esi = len(s)
    s += b"\xEB\x00"

    # --- IFF OFF path ---
    iff_off_pos = len(s)
    s[je_iff_off_1 + 1] = iff_off_pos - (je_iff_off_1 + 2)
    s[je_iff_off_2 + 1] = iff_off_pos - (je_iff_off_2 + 2)
    # 1) On-screen warning (no fine, no report, no target lock)
    s += bytes.fromhex("e800000000")      # call .next2
    pic_off_base = len(s)
    s += bytes.fromhex("5a81c200000000")  # pop edx; add edx, delta
    fix_msg_off = len(s) - 4
    s += bytes.fromhex("526a03ffb724020000")
    s += b"\xE8" + struct.pack("<i", LOG_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("83c40c")

    # 2) Broadcast on RTCOMMS without naming the player
    s += bytes.fromhex("837e3c00")        # cmp [esi+0x3c], 0
    je_no_bc_off = len(s)
    s += b"\x74\x00"
    s += bytes.fromhex("83ec188bcc")      # sub esp, 0x18; mov ecx, esp
    s += bytes.fromhex("c7411000000000c741140f000000c60100")
    s += b"\x68" + struct.pack("<I", len(comms_iff_off))
    s += bytes.fromhex("e800000000")      # call .bc_off_pic
    pic_bc_off_base = len(s)
    s += bytes.fromhex("5a81c200000000")  # pop edx; add edx, delta
    fix_bc_off = len(s) - 4
    s += bytes.fromhex("52")
    s += b"\xE8" + struct.pack("<i", STR_ASSIGN_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("83ec188bcc")
    s += bytes.fromhex("8b566c81c23802000052")
    s += b"\xE8" + struct.pack("<i", STR_COPY_FN - (stub_va + len(s) + 5))
    s += bytes.fromhex("8b4e3c6a03")
    s += b"\xE8" + struct.pack("<i", BROADCAST_FN - (stub_va + len(s) + 5))
    no_bc_off_pos = len(s)
    s[je_no_bc_off + 1] = no_bc_off_pos - (je_no_bc_off + 2)

    pop_esi_pos = len(s)
    s[jmp_pop_esi + 1] = pop_esi_pos - (jmp_pop_esi + 2)
    s += bytes.fromhex("5e")  # pop esi

    skip_pos = len(s)
    struct.pack_into("<i", s, je_skip_1 + 2, skip_pos - (je_skip_1 + 6))
    struct.pack_into("<i", s, je_skip_2 + 2, skip_pos - (je_skip_2 + 6))

    s += bytes.fromhex("5a5958")  # pop edx; pop ecx; pop eax
    s += b"\xE9" + struct.pack("<i", RESUME - (stub_va + len(s) + 5))

    # Append strings right after code (aligned to 4 bytes)
    code_pad = b"\x90" * (-len(s) % 4)
    msg_on_off = len(s) + len(code_pad)
    msg_off_off = msg_on_off + len(msg_iff_on)
    bc_on_bytes = comms_iff_on + b"\x00"
    bc_off_bytes = comms_iff_off + b"\x00"
    bc_on_off = msg_off_off + len(msg_iff_off)
    bc_off_off = bc_on_off + len(bc_on_bytes)
    struct.pack_into("<i", s, fix_msg_on, msg_on_off - pic_on_base)
    struct.pack_into("<i", s, fix_msg_off, msg_off_off - pic_off_base)
    struct.pack_into("<i", s, fix_bc_on, bc_on_off - pic_bc_on_base)
    struct.pack_into("<i", s, fix_bc_off, bc_off_off - pic_bc_off_base)

    raw = bytes(s) + code_pad + msg_iff_on + msg_iff_off + bc_on_bytes + bc_off_bytes
    blob = raw + b"\x90" * (-len(raw) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + len(EXPECT)] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90" * (len(EXPECT) - 5)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Fix: Guard 0x005302A7 against null player ship / UI owner pointer.
#
# In 0x00530260 (called from 0x00556BA8), [edx+0xd0] (player Ship*) and
# [ecx+0x224] (UI/screen owner) are dereferenced twice with no null checks,
# crashing at 0x005302AD if the ship/UI state is null during a transition.
# ============================================================


def fix_null_ship_ui_refresh(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Null-ship/UI guard in screen refresh (0x005302AD crash)"
    SITE = 0x005302A7
    RESUME = 0x005302B3
    SKIP = 0x005302E1
    EXPECT = bytes.fromhex("8b8ad00000008bb124020000")

    if verify_site(data, pe, SITE, EXPECT, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    s += bytes.fromhex("8b8ad0000000")    # mov ecx, [edx+0xd0]
    s += bytes.fromhex("85c9")            # test ecx, ecx
    je_skip_1 = len(s)
    s += b"\x74\x00"
    s += bytes.fromhex("8bb124020000")    # mov esi, [ecx+0x224]
    s += bytes.fromhex("85f6")            # test esi, esi
    je_skip_2 = len(s)
    s += b"\x74\x00"
    s += b"\xE9" + struct.pack("<i", RESUME - (stub_va + len(s) + 5))

    skip_pos = len(s)
    s[je_skip_1 + 1] = skip_pos - (je_skip_1 + 2)
    s[je_skip_2 + 1] = skip_pos - (je_skip_2 + 2)
    s += b"\xE9" + struct.pack("<i", SKIP - (stub_va + len(s) + 5))

    blob = bytes(s) + b"\x90" * (-len(s) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + len(EXPECT)] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90" * (len(EXPECT) - 5)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(blob)


# ============================================================
# Feature: Hold Shift to override Time Compression hazard cancellation.
#
# In Ship::canUseTimeCompression (0x0040bc71), being inside any hazard
# unconditionally cancels time compression.  Hook 0x0040bc71 (15 bytes) so
# that if the ship IS inside a hazard, we check GetAsyncKeyState(VK_SHIFT)
# (resolved 100% PIC via GetModuleHandleW + GetProcAddress).  When Shift is
# held, jump to 0x0040bcb7 to allow time compression through the hazard.
# ============================================================


def fix_time_compression_shift_override(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Time compression: hold Shift to override hazard warnings"
    SITE = 0x0040BC71
    ALLOW_VA = 0x0040BCB7
    CANCEL_VA = 0x0040BC80
    IAT_GET_MOD_HANDLE_W = 0x005CF0A0
    IAT_GET_PROC_ADDR = 0x005CF084
    EXPECT = bytes.fromhex("8b868401000085c0743c3858047437")

    if verify_site(data, pe, SITE, EXPECT, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    w_user32 = "user32.dll\x00".encode("utf-16le")
    s_gaks = b"GetAsyncKeyState\x00"

    stub_va = ptch_va + cave_cursor
    s = bytearray()
    # Replay: mov eax, [esi+0x184]; test eax, eax; je ALLOW; cmp [eax+4], bl; je ALLOW
    s += bytes.fromhex("8b868401000085c0")
    je_allow_1 = len(s)
    s += b"\x74\x00"
    s += bytes.fromhex("385804")
    je_allow_2 = len(s)
    s += b"\x74\x00"

    # Inside hazard: save eax/ecx/edx and resolve user32!GetAsyncKeyState PIC
    s += bytes.fromhex("505152")
    s += bytes.fromhex("e800000000")      # call .b1
    b1 = len(s)
    s += bytes.fromhex("58")              # pop eax
    s += bytes.fromhex("8d9000000000")    # lea edx, [eax + user32_delta]
    fix_u32 = len(s) - 4
    s += bytes.fromhex("52")              # push edx (L"user32.dll")
    s += bytes.fromhex("0500000000")      # add eax, iat_gmhw_delta
    fix_gmhw = len(s) - 4
    s += bytes.fromhex("ff10")            # call dword ptr [eax] (GetModuleHandleW)
    s += bytes.fromhex("85c0")            # test eax, eax
    je_cancel_1 = len(s)
    s += b"\x74\x00"

    s += bytes.fromhex("e800000000")      # call .b2
    b2 = len(s)
    s += bytes.fromhex("59")              # pop ecx
    s += bytes.fromhex("8d9100000000")    # lea edx, [ecx + gaks_delta]
    fix_gaks = len(s) - 4
    s += bytes.fromhex("5250")            # push edx ("GetAsyncKeyState"); push eax (hUser32)
    s += bytes.fromhex("81c100000000")    # add ecx, iat_gpa_delta
    fix_gpa = len(s) - 4
    s += bytes.fromhex("ff11")            # call dword ptr [ecx] (GetProcAddress)
    s += bytes.fromhex("85c0")            # test eax, eax
    je_cancel_2 = len(s)
    s += b"\x74\x00"

    # Call GetAsyncKeyState(VK_SHIFT = 0x10)
    s += bytes.fromhex("6a10")            # push 0x10
    s += bytes.fromhex("ffd0")            # call eax
    s += bytes.fromhex("66a90080")        # test ax, 0x8000
    jnz_allow = len(s)
    s += b"\x75\x00"

    cancel_pos = len(s)
    s[je_cancel_1 + 1] = cancel_pos - (je_cancel_1 + 2)
    s[je_cancel_2 + 1] = cancel_pos - (je_cancel_2 + 2)
    s += bytes.fromhex("5a5958")          # pop edx; pop ecx; pop eax
    s += b"\xE9" + struct.pack("<i", CANCEL_VA - (stub_va + len(s) + 5))

    allow_pop_pos = len(s)
    s[jnz_allow + 1] = allow_pop_pos - (jnz_allow + 2)
    s += bytes.fromhex("5a5958")          # pop edx; pop ecx; pop eax

    allow_pos = len(s)
    s[je_allow_1 + 1] = allow_pos - (je_allow_1 + 2)
    s[je_allow_2 + 1] = allow_pos - (je_allow_2 + 2)
    s += b"\xE9" + struct.pack("<i", ALLOW_VA - (stub_va + len(s) + 5))

    pad = b"\x90" * (-len(s) % 4)
    u32_off = len(s) + len(pad)
    gaks_off = u32_off + len(w_user32)

    struct.pack_into("<i", s, fix_u32, u32_off - b1)
    struct.pack_into("<i", s, fix_gmhw, IAT_GET_MOD_HANDLE_W - (stub_va + b1))
    struct.pack_into("<i", s, fix_gaks, gaks_off - b2)
    struct.pack_into("<i", s, fix_gpa, IAT_GET_PROC_ADDR - (stub_va + b2))

    raw = bytes(s) + pad + w_user32 + s_gaks
    blob = raw + b"\x90" * (-len(raw) % 4)
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(blob)] = blob

    off = _checked_offset(pe, SITE)
    data[off:off + len(EXPECT)] = b"\xE9" + struct.pack("<i", stub_va - (SITE + 5)) + b"\x90" * (len(EXPECT) - 5)

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    cave_cursor += len(blob)

    # Second hook: threatening vessel detected nearby (0x0040BEB4, 10 bytes)
    # -> if Shift is held, jump to 0x0040BE9E (return true / allow).
    THREAT_SITE = 0x0040BEB4
    THREAT_ALLOW = 0x0040BE9E
    THREAT_RESUME = 0x0040BEBE
    THREAT_MSG = 0x005E4CA4
    THREAT_EXPECT = bytes.fromhex("8b4d086a3e68a44c5e00")
    if verify_site(data, pe, THREAT_SITE, THREAT_EXPECT, label + " (threat)") is not None:
        neutralize_relocations(data, pe, THREAT_SITE, len(THREAT_EXPECT), label + " (threat)")
        ts_va = ptch_va + cave_cursor
        t = bytearray()
        t += bytes.fromhex("505152")
        t += bytes.fromhex("e800000000")      # call .tb1
        tb1 = len(t)
        t += bytes.fromhex("58")              # pop eax
        t += bytes.fromhex("8d9000000000")    # lea edx, [eax + user32_delta]
        t_u32 = len(t) - 4
        t += bytes.fromhex("52")
        t += bytes.fromhex("0500000000")      # add eax, iat_gmhw_delta
        t_gmhw = len(t) - 4
        t += bytes.fromhex("ff1085c0")        # call [eax]; test eax, eax
        tj_c1 = len(t)
        t += b"\x74\x00"
        t += bytes.fromhex("e800000000")      # call .tb2
        tb2 = len(t)
        t += bytes.fromhex("59")              # pop ecx
        t += bytes.fromhex("8d9100000000")    # lea edx, [ecx + gaks_delta]
        t_gaks = len(t) - 4
        t += bytes.fromhex("5250")
        t += bytes.fromhex("81c100000000")    # add ecx, iat_gpa_delta
        t_gpa = len(t) - 4
        t += bytes.fromhex("ff1185c0")        # call [ecx]; test eax, eax
        tj_c2 = len(t)
        t += b"\x74\x00"
        t += bytes.fromhex("6a10ffd066a90080")
        tj_allow = len(t)
        t += b"\x75\x00"

        tc_pos = len(t)
        t[tj_c1 + 1] = tc_pos - (tj_c1 + 2)
        t[tj_c2 + 1] = tc_pos - (tj_c2 + 2)
        t += bytes.fromhex("5a5958")
        t += bytes.fromhex("8b4d086a3e")
        t += bytes.fromhex("e800000000")      # call .tb3
        tb3 = len(t)
        t += bytes.fromhex("58")              # pop eax
        t += bytes.fromhex("0500000000")      # add eax, THREAT_MSG - (ts_va + tb3)
        t_msg = len(t) - 4
        t += bytes.fromhex("50")              # push eax
        t += b"\xE9" + struct.pack("<i", THREAT_RESUME - (ts_va + len(t) + 5))

        ta_pos = len(t)
        t[tj_allow + 1] = ta_pos - (tj_allow + 2)
        t += bytes.fromhex("5a5958")
        t += b"\xE9" + struct.pack("<i", THREAT_ALLOW - (ts_va + len(t) + 5))

        struct.pack_into("<i", t, t_u32, (stub_va + u32_off) - (ts_va + tb1))
        struct.pack_into("<i", t, t_gmhw, IAT_GET_MOD_HANDLE_W - (ts_va + tb1))
        struct.pack_into("<i", t, t_gaks, (stub_va + gaks_off) - (ts_va + tb2))
        struct.pack_into("<i", t, t_gpa, IAT_GET_PROC_ADDR - (ts_va + tb2))
        struct.pack_into("<i", t, t_msg, THREAT_MSG - (ts_va + tb3))

        tblob = bytes(t) + b"\x90" * (-len(t) % 4)
        data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(tblob)] = tblob
        toff = _checked_offset(pe, THREAT_SITE)
        data[toff:toff + len(THREAT_EXPECT)] = b"\xE9" + struct.pack("<i", ts_va - (THREAT_SITE + 5)) + b"\x90" * (len(THREAT_EXPECT) - 5)
        cave_cursor += len(tblob)

    return cave_cursor


# ============================================================
# Fix: Aug-Dec month lengths in the calendar table (10/30 -> 11/01 bug).
#
# Both ois.exe (0x5e00e4) and ois_server.exe (0x5de00c) ship with:
#   [31, 28, 31, 30, 31, 30, 31, 30, 31, 30, 31, 30]
# alternating 31/30 all the way through December instead of giving August 31
# days, so Aug/Oct/Dec have 30 days and Sep/Nov have 31 days.
# Replace with [31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31].
# Client + server.
# ============================================================


def fix_month_days_table(data, pe, server=False):
    label = "Calendar month lengths (Aug-Dec fixed: 31/30/31/30/31)" + (" (server)" if server else "")
    TABLE_VA = 0x005DE00C if server else 0x005E00E4
    OLD = b"".join(struct.pack("<I", x) for x in (31, 28, 31, 30, 31, 30, 31, 30, 31, 30, 31, 30))
    NEW = b"".join(struct.pack("<I", x) for x in (31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31))
    off = verify_site(data, pe, TABLE_VA, OLD, label)
    if off is None:
        (SERVER_FIXES_SKIPPED if server else FIXES_SKIPPED).append(label)
        return
    data[off:off + len(NEW)] = NEW
    print(f"  [OK] {label}")
    (SERVER_FIXES_APPLIED if server else FIXES_APPLIED).append(label)


def fix_default_resolution_fallback(data, pe, ptch_va, ptch_off, cave_cursor):
    """When config displayRes is invalid, fall back to 1280x720 (or largest mode) instead of 320x200."""
    label = "Invalid resolution fallback: 1280x720 (or largest mode) instead of 320x200"
    hook_va = 0x004B1C71
    ret_va = 0x004B1C86
    vec_begin_va = 0x0065D760
    vec_end_va = 0x0065D764
    disp_idx_va = 0x0065706C

    expected = (
        bytes.fromhex("ff71048d85d8dfffffc705")
        + struct.pack("<I", disp_idx_va)
        + bytes.fromhex("00000000ff31")
    )
    if verify_site(data, pe, hook_va, expected, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave_va = ptch_va + cave_cursor
    # PIC base: call $+5; pop edx -> edx = runtime address of pic_va
    pic_hdr = b"\xE8\x00\x00\x00\x00"
    pic_va = cave_va + len(pic_hdr)
    pic_hdr += b"\x5A"  # pop edx

    # Build loop body with exact computed short-jump displacements (all refs relative to edx).
    cmp_w = bytes.fromhex("813cf100050000")     # 7 bytes: cmp [ecx+esi*8], 1280
    cmp_h = bytes.fromhex("817cf104d0020000")   # 8 bytes
    next_part = bytes.fromhex("463bf0")         # inc esi; cmp esi, eax (3 bytes)
    fallback_part = bytes.fromhex("8d70ff")     # lea esi, [eax-1] (3 bytes)
    jne_to_next = bytes([0x75, len(cmp_h) + 2])
    je_to_found = bytes([0x74, len(next_part) + 2 + len(fallback_part)])
    loop_len_before_jl = len(cmp_w) + len(jne_to_next) + len(cmp_h) + len(je_to_found) + len(next_part)
    jl_rel = -(loop_len_before_jl + 2)
    jl_to_loop = bytes([0x7C, jl_rel & 0xFF])
    store_part = (
        b"\x89\xB2" + struct.pack("<i", disp_idx_va - pic_va)  # mov [edx+delta], esi
        + bytes.fromhex("8d0cf1")                              # lea ecx, [ecx+esi*8]
    )
    body = cmp_w + jne_to_next + cmp_h + je_to_found + next_part + jl_to_loop + fallback_part + store_part
    prefix = (
        pic_hdr
        + b"\x8B\x8A" + struct.pack("<i", vec_begin_va - pic_va)  # mov ecx, [edx+delta_begin]
        + b"\x8B\x82" + struct.pack("<i", vec_end_va - pic_va)    # mov eax, [edx+delta_end]
        + bytes.fromhex("2bc1c1f80385c0")                         # sub eax,ecx; sar eax,3; test eax,eax
    )
    # jle skips xor esi,esi (2) + body
    jle_skip = bytes([0x7E, 2 + len(body)])
    epilog = bytes.fromhex("ff71048d85d8dfffff") + bytes.fromhex("ff31")
    cave = prefix + jle_skip + b"\x33\xF6" + body + epilog
    cave += b"\xE9" + struct.pack("<i", ret_va - (cave_va + len(cave) + 5))
    cave += b"\x90" * (-len(cave) % 4)

    data[ptch_off + cave_cursor:ptch_off + cave_cursor + len(cave)] = cave
    hook_off = _checked_offset(pe, hook_va)
    patch = b"\xE9" + struct.pack("<i", cave_va - (hook_va + 5))
    patch += b"\x90" * (len(expected) - len(patch))
    data[hook_off:hook_off + len(expected)] = patch

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


def fix_fmod_system_create_compat(data, pe, ptch_va, ptch_off, cave_cursor):
    """Support FMOD 2.02+ (2-arg FMOD_System_Create with headerversion) alongside 1.10 / 2.01."""
    label = "FMOD 2.02+ compatibility (auto-detect headerversion in FMOD_System_Create)"
    call_va = 0x004032C0
    iat_va = 0x005CF308

    expected = b"\xFF\x15" + struct.pack("<I", iat_va)
    if verify_site(data, pe, call_va, expected, label) is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor

    cave_va = ptch_va + cave_cursor
    cave = bytearray()
    # PIC base: call $+5; pop ecx
    cave.extend(b"\xE8\x00\x00\x00\x00")
    pic_va = cave_va + len(cave)
    cave.extend(b"\x59")  # pop ecx
    # mov eax, [ecx + (iat_va - pic_va)] (IAT slot -> FMOD_System_Create)
    cave.extend(b"\x8B\x81" + struct.pack("<i", iat_va - pic_va))
    # cmp dword ptr [eax+3], 0x050c458b (mov eax,[ebp+0xc]; add eax,-VER)
    cave.extend(bytes.fromhex("8178038b450c05"))
    cave.extend(bytes.fromhex("7402"))  # je .v202
    cave.extend(bytes.fromhex("ffe0"))  # jmp eax (FMOD 1.10 / 2.01)
    # .v202: extract expected headerversion from -(imm32 at [eax+7]) and pass as arg2
    cave.extend(bytes.fromhex(
        "8b4807"    # mov ecx, [eax+7]
        "f7d9"      # neg ecx
        "5a"        # pop edx (ret addr)
        "870c24"    # xchg ecx, [esp] (ecx=system**, [esp]=headerversion)
        "51"        # push ecx (system**)
        "52"        # push edx (ret addr)
        "ffe0"      # jmp eax
    ))
    cave.extend(b"\x90" * (-len(cave) % 4))
    data[ptch_off + cave_cursor:ptch_off + cave_cursor + len(cave)] = cave

    call_off = _checked_offset(pe, call_va)
    data[call_off:call_off + 6] = b"\xE8" + struct.pack("<i", cave_va - (call_va + 5)) + b"\x90"

    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


def fix_resolution_list_duplicates(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Resolution setting: one click per distinct resolution (duplicate refresh-rate modes removed)"
    SITE, SKIP_APPEND, GO_APPEND = 0x004B0B47, 0x004B0B6A, 0x004B0B4D
    LIST_VA = 0x0065D760                                   # validResolutions: _Myfirst, _Mylast (+4), _Myend (+8)
    # CMP [_Myend],EAX / JE realloc  ...  LEA EAX,[EBP-0xE0] (the loop's next EnumDisplaySettingsW call)
    if verify_site(data, pe, SITE, bytes.fromhex("3905" "68D76500" "740E"), label) is None \
            or verify_site(data, pe, SKIP_APPEND, bytes.fromhex("8D8520FFFFFF"), label + " (loop continue)") is None \
            or verify_site(data, pe, SITE - 0x12, bytes.fromhex("8B4DCC8B55D0"), label + " (width/height loads)") is None:
        FIXES_SKIPPED.append(label)
        return cave_cursor
    neutralize_relocations(data, pe, SITE, 6, label)
    cave_va = ptch_va + cave_cursor
    c = bytearray()
    # On entry (from inside the loop): EAX = _Mylast, ECX = width, EDX = height, ESI = mode index, EDI = EnumDisplaySettingsW
    c += bytes.fromhex("53")                                       # PUSH EBX
    c += bytes.fromhex("E800000000" "5B")                          # CALL $+5 ; POP EBX  (position independent)
    pop_va = cave_va + len(c) - 1                                  # address of the POP, which is what EBX now holds
    c += bytes.fromhex("81C3") + struct.pack("<i", LIST_VA - pop_va)   # ADD EBX,<delta>  -> EBX = &validResolutions
    c += bytes.fromhex("56")                                       # PUSH ESI (it is the loop's mode index)
    c += bytes.fromhex("8B33")                                     # MOV ESI,[EBX]      first entry
    scan = len(c)
    c += bytes.fromhex("3BF0")                                     # scan: CMP ESI,EAX  (reached _Mylast?)
    jae = len(c) + 1; c += b"\x73\x00"                             # JAE not_found
    c += bytes.fromhex("390E")                                     # CMP [ESI],ECX      same width?
    jne = len(c) + 1; c += b"\x75\x00"                             # JNE next
    c += bytes.fromhex("395604")                                   # CMP [ESI+4],EDX    same height?
    je = len(c) + 1; c += b"\x74\x00"                              # JE found
    c[jne] = len(c) - (jne + 1)
    c += bytes.fromhex("83C608")                                   # next: ADD ESI,8
    c += b"\xEB" + bytes([(scan - (len(c) + 2)) & 0xFF])           # JMP scan
    c[jae] = len(c) - (jae + 1)
    c += bytes.fromhex("5E")                                       # not_found: POP ESI
    c += bytes.fromhex("394308")                                   # CMP [EBX+8],EAX   (the displaced "CMP [_Myend],EAX")
    c += bytes.fromhex("5B")                                       # POP EBX           (POP keeps the flags for the JE)
    c += b"\xE9" + _rel32(cave_va, len(c), GO_APPEND, 1)           # JMP back to the original JE realloc
    c[je] = len(c) - (je + 1)
    c += bytes.fromhex("5E" "5B")                                  # found: POP ESI / POP EBX
    c += b"\xE9" + _rel32(cave_va, len(c), SKIP_APPEND, 1)         # JMP past the append: duplicate, not added
    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(c)] = c
    cave_cursor += len(c)
    off = _checked_offset(pe, SITE)
    data[off:off + 6] = b"\xE9" + struct.pack("<i", cave_va - (SITE + 5)) + b"\x90"
    print(f"  [OK] {label}")
    FIXES_APPLIED.append(label)
    return cave_cursor


def fix_pirate_hunt_server(data, pe, ptch_va, ptch_off, cave_cursor):
    label = "Pirate Hunt crash guard (server)"
    PATCH_SITE_VA, RESUME_VA, LOOP_EXIT_VA = 0x00408947, 0x0040894d, 0x004089d3
    ERROR_STR_VA, CATEGORY_VA, LOG_FUNC_VA = 0x5e2478, 0x5cdc34, 0x00591070

    expected = bytes([0x8D, 0x04, 0x76, 0x8B, 0x55, 0xA4])
    off = verify_site(data, pe, PATCH_SITE_VA, expected, label)
    if off is None:
        SERVER_FIXES_SKIPPED.append(label)
        return cave_cursor

    cave = bytearray()
    def emit(b): cave.extend(b)

    emit(bytes([0x83, 0xFE, 0xFF]))
    jnz_pos = len(cave)
    emit(bytes([0x0F, 0x85, 0, 0, 0, 0]))
    call_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    next_offset = len(cave)
    emit(bytes([0x5B]))
    lea1_pos = len(cave)
    emit(bytes([0x8D, 0x83, 0, 0, 0, 0]))
    emit(bytes([0x50]))
    lea2_pos = len(cave)
    emit(bytes([0x8D, 0x83, 0, 0, 0, 0]))
    emit(bytes([0x50]))
    call2_pos = len(cave)
    emit(bytes([0xE8, 0, 0, 0, 0]))
    emit(bytes([0x83, 0xC4, 0x08]))
    jmp1_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))
    resume_pos = len(cave)
    emit(bytes([0x8D, 0x04, 0x76]))
    emit(bytes([0x8B, 0x55, 0xA4]))
    jmp2_pos = len(cave)
    emit(bytes([0xE9, 0, 0, 0, 0]))

    cave_va = ptch_va + cave_cursor
    next_va = cave_va + next_offset

    struct.pack_into("<i", cave, jnz_pos + 2, (cave_va + resume_pos) - (cave_va + jnz_pos + 6))
    struct.pack_into("<i", cave, lea1_pos + 2, ERROR_STR_VA - next_va)
    struct.pack_into("<i", cave, lea2_pos + 2, CATEGORY_VA - next_va)
    struct.pack_into("<i", cave, call2_pos + 1, LOG_FUNC_VA - (cave_va + call2_pos + 5))
    struct.pack_into("<i", cave, jmp1_pos + 1, LOOP_EXIT_VA - (cave_va + jmp1_pos + 5))
    struct.pack_into("<i", cave, jmp2_pos + 1, RESUME_VA - (cave_va + jmp2_pos + 5))
    struct.pack_into("<i", cave, call_pos + 1, 0)

    data[ptch_off + cave_cursor: ptch_off + cave_cursor + len(cave)] = cave

    redirect = bytearray([0xE9, 0, 0, 0, 0, 0x90])
    struct.pack_into("<i", redirect, 1, cave_va - (PATCH_SITE_VA + 5))
    data[off:off + 6] = redirect

    print(f"  [OK] {label}")
    SERVER_FIXES_APPLIED.append(label)
    return cave_cursor + len(cave)


def fix_pirate_hunt_format_string_server(data, pe):
    label = "Pirate Hunt crash guard #2, server (\"duplicate ship-sets\" log call missing an argument)"
    STRING_VA = 0x5e24a8
    ORIGINAL = b"%s duplicate ship-sets that need spawning."
    REPLACEMENT = b"Duplicate ship-sets need spawning."

    off = verify_site(data, pe, STRING_VA, ORIGINAL, label)
    if off is None:
        SERVER_FIXES_SKIPPED.append(label)
        return

    padded = REPLACEMENT + b"\x00" * (len(ORIGINAL) - len(REPLACEMENT))
    data[off:off + len(ORIGINAL)] = padded

    print(f"  [OK] {label}")
    SERVER_FIXES_APPLIED.append(label)


def patch_server_exe(exe_path):
    """Patches ois_server.exe, which ships alongside ois.exe in every
    Windows Steam install -- separate file, separate backup, separate
    .ptch section. Skips quietly (not an error) in the rare case it's
    genuinely missing (e.g. a modified install)."""
    server_path = exe_path.parent / "ois_server.exe"
    if not server_path.is_file():
        print(f"\n[SKIP] ois_server.exe not found next to {exe_path.name} -- skipping server-side fixes "
              f"(only matters for hosting/joining co-op games).")
        return False

    try:
        data = bytearray(server_path.read_bytes())
    except OSError as e:
        print(f"\n[SKIP] Could not read {server_path}: {e}", file=sys.stderr)
        return False

    ok, reason = validate_pe(data, server_path.name)
    if not ok:
        print(f"\n[SKIP] {reason}", file=sys.stderr)
        return False

    backup_path = server_path.with_name(server_path.name + BACKUP_SUFFIX)
    if backup_path.exists():
        print(f"\nServer backup already exists at {backup_path} -- not overwriting it.")
    else:
        try:
            backup_path.write_bytes(data)
        except OSError as e:
            print(f"\n[SKIP] Could not write the server backup to {backup_path}: {e}", file=sys.stderr)
            return False
        print(f"\nBacked up original server exe to {backup_path}")

    print("Adding patch section to ois_server.exe...")
    try:
        ptch_va, ptch_off, ptch_size = add_ptch_section(data)
    except RuntimeError as e:
        print(f"ois_server.exe: {e}", file=sys.stderr)
        return False

    pe = load_pe(data)
    pe.parse_data_directories()

    print("Applying server-side fixes:")
    cave_cursor = VERSION_MARKER_SIZE
    cave_cursor = fix_pirate_hunt_server(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_pirate_hunt_format_string_server(data, pe)
    cave_cursor = fix_power_drain_modifier(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_pds_torpedoes(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_autopilot_overshoot(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_autopilot_cruise_burn(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_autopilot_overshoot_stop(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_module_id_alias(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_weapon_spinup(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_behaviour_uninitialised_stealth(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_free_station_undock_permission(data, pe, ptch_va, ptch_off, cave_cursor, server=True)
    cave_cursor = fix_dock_open_module_stay_off(data, pe, ptch_va, ptch_off, cave_cursor, server=True)

    # --- PLUGIN HOOK (the user already chose variants in begin_run) ---
    fix_month_days_table(data, pe, server=True)
    cave_cursor = _plugin_call("apply_exe_fixes", data, pe, ptch_va, ptch_off, cave_cursor,
                               server=True, default=cave_cursor)
    # -------------------
    pe.close()
    cave_cursor_int = cave_cursor if isinstance(cave_cursor, int) else 0
    ptch_size_int = ptch_size if isinstance(ptch_size, int) else 0
    if cave_cursor_int > ptch_size_int:
            print(
                f"ERROR: cave usage ({cave_cursor_int} bytes) exceeded reserved space "
                f"({ptch_size_int} bytes) -- aborting without writing.",
                file=sys.stderr,
            )
            sys.exit(1)

    server_path.write_bytes(data)
    print(f"Applied {len(SERVER_FIXES_APPLIED)} server fix(es), skipped {len(SERVER_FIXES_SKIPPED)}.")
    print(f"Patched: {server_path}")
    return True


# ============================================================
# Data-only mod install (scenario typo, dead hair tokens, mesh typo --
# see apply_data_fixes.py; generated from the user's own game files
# rather than shipped as full copies, since those are Flat Earth
# Games' own copyrighted content, not this project's)
# ============================================================

def find_bundled_mod_dir():
    """Look for mod/oisbugfix next to this script first (how it's meant to
    ship); also check two levels up, in case this script is nested a
    couple of directories deep inside a larger checkout."""
    here = Path(__file__).resolve().parent
    candidates = [
        here / "mod" / "oisbugfix",
        here.parent.parent / "mod" / "oisbugfix",
    ]
    for c in candidates:
        if c.is_dir() and any(c.iterdir()):
            return c
    return None


def install_mod(exe_path):
    if apply_data_fixes is None:
        print("\n[SKIP] Bugfix mod: apply_data_fixes.py isn't next to this script -- skipping "
              "the data-only fixes. The exe patch is unaffected; ship both files together.")
        return False
    mod_src = find_bundled_mod_dir()
    if mod_src is None:
        print("\n[SKIP] Bugfix mod: couldn't find a bundled 'mod/oisbugfix' folder next to this script -- "
              "skipping mod install. The exe patch above is unaffected; ship this script together with "
              "its 'mod' folder (containing modinfo.txt) to include the data-only fixes too.")
        return False

    # ois.exe's own directory is the game root; mods live at
    # <root>/ObjectsInSpace/mods/<modname>/ per the game's own loader.
    if not (exe_path.parent / "ObjectsInSpace").is_dir():
        print(f"\n[SKIP] Bugfix mod: expected game data folder not found at {exe_path.parent / 'ObjectsInSpace'} -- "
              f"is {exe_path} really ois.exe from the game's install folder? Skipping mod install.")
        return False

    print()
    return apply_data_fixes.install(exe_path.parent, mod_src)


# ============================================================
# Game install discovery
#
# Ported from Patch_OIS.bat's :DetectTarget / :ScanSteamRoot /
# :TryLibrary, with the same search order, plus the things batch made
# awkward and Python doesn't:
#   - libraryfolders.vdf is parsed as key/value pairs rather than
#     whitespace-split, so library paths containing spaces survive, and
#     both the pre-2021 ("1" "D:\\Lib") and current (nested block with
#     a "path" key) formats are understood.
#   - the install folder name is read from Steam's own
#     appmanifest_<appid>.acf when present, instead of assuming the
#     literal string "Objects in Space".
#   - GOG installs are searched too. The game has a DRM-free GOG
#     release, which the Steam-only batch search cannot find at all.
#   - every candidate is collected rather than stopping at the first
#     hit, so two installs produce a question instead of a silent
#     coin-flip about which one gets patched.
# ============================================================

GAME_EXE_NAME = "ois.exe"
STEAM_APP_ID = "824070"
STEAM_DEFAULT_DIR_NAME = "Objects in Space"
TARGET_DIR_ENV = "OIS_TARGET_DIR"

# Matches a "key" "value" pair in Valve's KeyValues text format, keeping
# backslash escapes intact so they can be unescaped deliberately below.
_VDF_PAIR = re.compile(r'"((?:[^"\\]|\\.)*)"[ \t]*"((?:[^"\\]|\\.)*)"')


def _vdf_unescape(value):
    return value.replace("\\\\", "\\").replace('\\"', '"')


def _vdf_pairs(path):
    """Yields (key, value) from a Valve KeyValues file. Missing or
    unreadable files yield nothing -- a library entry that has been
    deleted or is on a disconnected drive is normal, not an error."""
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return
    for key, value in _VDF_PAIR.findall(text):
        yield key, _vdf_unescape(value)


def is_game_dir(path):
    """A folder counts as an install only if ois.exe is in it.

    Deliberately stricter than the batch file's :IsValidGameDir, which
    also accepts an ois_server.exe-only folder. This script's whole
    entry point is patching ois.exe; a folder without it would be
    detected here only to fail two lines into main()."""
    try:
        return (Path(path) / GAME_EXE_NAME).is_file()
    except OSError:
        return False


def normalize_user_path(raw):
    """Accepts what people actually paste: surrounding quotes, stray
    whitespace, a trailing separator, ~, or the path to ois.exe itself
    rather than the folder holding it. Returns a Path or None."""
    if raw is None:
        return None
    text = str(raw).strip().strip('"').strip("'").strip()
    if not text:
        return None
    path = Path(text).expanduser()
    if path.name.lower() == GAME_EXE_NAME:
        path = path.parent
    return path


def _env_path(var):
    value = os.environ.get(var)
    if not value:
        return None
    value = value.strip().rstrip("\\/") or value.strip()
    # SystemDrive is bare "C:", and Path("C:") / "Steam" means "Steam,
    # relative to the current directory on C:" on Windows, not "C:\Steam".
    if len(value) == 2 and value.endswith(":"):
        value += "\\"
    return Path(value)


def _windows_registry_values(hive, subkey, value_names):
    if sys.platform != "win32":
        return
    try:
        import winreg
    except ImportError:
        return
    open_key = getattr(winreg, "OpenKey", None)
    query_val = getattr(winreg, "QueryValueEx", None)
    if not callable(open_key) or not callable(query_val):
        return
    try:
        with open_key(hive, subkey) as key:
            for name in value_names:
                try:
                    value, _ = query_val(key, name)
                except OSError:
                    continue
                if isinstance(value, str) and value.strip():
                    yield value.strip()
    except OSError:
        return


def _steam_roots():
    """Steam client install folders, most likely first."""
    if sys.platform == "win32":
        for var in ("ProgramFiles(x86)", "ProgramFiles", "USERPROFILE", "SystemDrive"):
            base = _env_path(var)
            if base is not None:
                yield base / "Steam"
        try:
            import winreg
        except ImportError:
            return
        for hive, subkey, names in (
            (winreg.HKEY_CURRENT_USER, r"Software\Valve\Steam", ("SteamPath", "InstallPath")),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node\Valve\Steam", ("InstallPath",)),
            (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Valve\Steam", ("InstallPath",)),
        ):
            for value in _windows_registry_values(hive, subkey, names):
                yield Path(value)
    else:
        # Not the intended platform, but the patcher itself is
        # platform-agnostic (it edits a PE file on disk), so a Proton or
        # Crossover install is patchable from the host side.
        home = Path.home()
        for rel in (
            ".steam/steam",
            ".steam/root",
            ".local/share/Steam",
            "Library/Application Support/Steam",
            "snap/steam/common/.local/share/Steam",
            ".var/app/com.valvesoftware.Steam/data/Steam",
        ):
            yield home / rel


def _steam_libraries(steam_root):
    """The root's own steamapps, plus every library listed in
    libraryfolders.vdf (games are frequently on a different drive)."""
    yield steam_root
    for key, value in _vdf_pairs(steam_root / "steamapps" / "libraryfolders.vdf"):
        # Current format keys the path as "path"; the old format keys it
        # by library index ("1", "2", ...). The nested "apps" block is
        # also index-keyed, but its values are byte counts, so anything
        # purely numeric is not a library path.
        if value.isdigit():
            continue
        if key.lower() == "path" or key.isdigit():
            yield Path(value)


def _steam_game_dirs(library):
    """Candidate install folders inside one Steam library."""
    steamapps = Path(library) / "steamapps"
    names = []
    for key, value in _vdf_pairs(steamapps / f"appmanifest_{STEAM_APP_ID}.acf"):
        if key.lower() == "installdir" and value:
            names.append(value)
    names.append(STEAM_DEFAULT_DIR_NAME)  # fallback if the manifest is gone
    for name in names:
        yield steamapps / "common" / name


def _gog_game_dirs():
    """GOG Galaxy records each installed game's folder in the registry.
    Every entry is enumerated and tested for ois.exe rather than looking
    up a hardcoded product ID, so this keeps working if the ID is wrong
    or the game was installed by the standalone offline installer."""
    if sys.platform != "win32":
        return
    try:
        import winreg
    except ImportError:
        return
    for subkey in (r"SOFTWARE\GOG.com\Games", r"SOFTWARE\WOW6432Node\GOG.com\Games"):
        try:
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, subkey) as games:
                index = 0
                while True:
                    try:
                        child = winreg.EnumKey(games, index)
                    except OSError:
                        break
                    index += 1
                    for value in _windows_registry_values(
                        winreg.HKEY_LOCAL_MACHINE, subkey + "\\" + child, ("path", "PATH", "exe")
                    ):
                        yield normalize_user_path(value)
        except OSError:
            continue
    for base_var in ("SystemDrive", "ProgramFiles(x86)", "ProgramFiles"):
        base = _env_path(base_var)
        if base is None:
            continue
        yield base / "GOG Games" / STEAM_DEFAULT_DIR_NAME
        yield base / "GOG Galaxy" / "Games" / STEAM_DEFAULT_DIR_NAME


def _candidate_dirs():
    """Yields (candidate_dir, source_label), unvalidated, in priority
    order. Nothing here touches the disk except to read config files."""
    for root in _steam_roots():
        for library in _steam_libraries(root):
            for game_dir in _steam_game_dirs(library):
                yield game_dir, "Steam"
    for game_dir in _gog_game_dirs():
        if game_dir is not None:
            yield game_dir, "GOG"


def find_game_dirs():
    """Every distinct install that actually contains ois.exe, in
    priority order. Returns a list of (Path, source_label)."""
    found = []
    seen = set()
    for candidate, source in _candidate_dirs():
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        key = str(resolved).lower()
        if key in seen:
            continue
        seen.add(key)
        if is_game_dir(resolved):
            found.append((resolved, source))
    return found


def _prompt_for_dir():
    """Last resort, and only when someone is actually there to answer."""
    if not sys.stdin.isatty():
        return None
    print("\nPlease paste your Objects in Space install folder.")
    print(r"Example: D:\SteamLibrary\steamapps\common\Objects in Space")
    for _ in range(3):
        try:
            raw = input("Game folder path (blank to give up): ")
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        path = normalize_user_path(raw)
        if path is None:
            return None
        if is_game_dir(path):
            return path
        print(f"[ERROR] No {GAME_EXE_NAME} in: {path}", file=sys.stderr)
    return None


def _choose_dir(found):
    """More than one install is not a coin-flip: patching writes to
    disk, so the choice gets made by whoever can actually see the
    machine, not by search order."""
    print(f"\nFound {len(found)} Objects in Space installs:")
    for i, (path, source) in enumerate(found, 1):
        print(f"  [{i}] {path}   ({source})")
    if not sys.stdin.isatty():
        print(
            "\n[ERROR] Multiple installs found and nothing to prompt (not an interactive\n"
            "        session). Re-run with the one you want:\n"
            f"          python ois_patcher.py --game-dir \"{found[0][0]}\"",
            file=sys.stderr,
        )
        return None
    for _ in range(3):
        try:
            raw = input(f"Which one? [1-{len(found)}, or blank to cancel]: ").strip()
        except (EOFError, KeyboardInterrupt):
            print()
            return None
        if not raw:
            return None
        if raw.isdigit() and 1 <= int(raw) <= len(found):
            return found[int(raw) - 1][0]
        print("[ERROR] Not one of the listed numbers.", file=sys.stderr)
    return None


def resolve_game_dir(explicit=None):
    """Search order, mirroring Patch_OIS.bat:
    explicit path (CLI) -> OIS_TARGET_DIR -> auto-detect -> ask.

    An explicit path that turns out to be wrong is a hard error, not a
    reason to start guessing: someone who names a folder means that
    folder. A wrong OIS_TARGET_DIR only warns, since a stale environment
    variable shouldn't block a detectable install. Returns a Path or
    None."""
    path = normalize_user_path(explicit)
    if path is not None:
        if is_game_dir(path):
            return path
        print(f"[ERROR] No {GAME_EXE_NAME} in the folder you gave: {path}", file=sys.stderr)
        return None

    path = normalize_user_path(os.environ.get(TARGET_DIR_ENV))
    if path is not None:
        if is_game_dir(path):
            print(f"Using {TARGET_DIR_ENV}: {path}")
            return path
        print(f"[WARN] {TARGET_DIR_ENV} is set to {path}, which has no {GAME_EXE_NAME} -- ignoring it.")

    print("Looking for your Objects in Space install...")
    found = find_game_dirs()
    if len(found) == 1:
        print(f"Found install ({found[0][1]}): {found[0][0]}")
        return found[0][0]
    if len(found) > 1:
        return _choose_dir(found)

    print("[NOTICE] Could not find the game automatically.")
    return _prompt_for_dir()


# ============================================================
# Install state: inspect, restore, uninstall
#
# The exe already carries an embedded version marker (see
# VERSION_MARKER_* and read_version_marker), so "what is installed
# right now" is a question the file itself can answer -- nothing here
# relies on a sidecar receipt that can drift out of sync with reality.
# ============================================================

PATCHABLE_EXES = ("ois.exe", "ois_server.exe")
MOD_DIR_RELATIVE = ("ObjectsInSpace", "mods", "oisbugfix")
BACKUP_SUFFIX = ".original-backup"
# news_*/info_* corrections cannot go through the mod system (the game only reads
# them from assets/), so they are applied in place; the untouched originals live
# here, outside assets/ (see apply_data_fixes.apply_inplace).
# Defined once, in apply_data_fixes.py.  Without that file (the mod is skipped too) there is nothing to restore.
ORIGINALS_DIRNAME = apply_data_fixes.ORIGINALS_DIRNAME if apply_data_fixes else ""
INPLACE_PREFIXES = apply_data_fixes.INPLACE_PREFIXES if apply_data_fixes else ()

# state values from inspect_exe()
STATE_MISSING = "missing"        # file isn't there
STATE_UNREADABLE = "unreadable"  # there, but not a PE this tool understands
STATE_STOCK = "stock"            # no .ptch section -- never patched by us
STATE_PATCHED = "patched"        # .ptch present, version marker readable
STATE_PATCHED_UNKNOWN = "patched-unknown"  # .ptch present, no readable marker


class ExeStatus:
    __slots__ = ("path", "state", "version")

    def __init__(self, path, state, version=None):
        self.path = path
        self.state = state
        self.version = version

    @property
    def is_patched(self):
        return self.state in (STATE_PATCHED, STATE_PATCHED_UNKNOWN)

    def describe(self):
        return {
            STATE_MISSING: "not present",
            STATE_UNREADABLE: "unreadable (not a PE this tool understands)",
            STATE_STOCK: "stock (unpatched)",
            STATE_PATCHED: f"patched by v{self.version}",
            STATE_PATCHED_UNKNOWN: "patched (by a build with no version marker)",
        }[self.state]


def backup_path_for(exe_path):
    return Path(exe_path).with_name(Path(exe_path).name + BACKUP_SUFFIX)


def inspect_exe(exe_path):
    """Reads a file's patch state without modifying anything."""
    exe_path = Path(exe_path)
    if not exe_path.is_file():
        return ExeStatus(exe_path, STATE_MISSING)
    try:
        data = bytearray(exe_path.read_bytes())
        pe = load_pe(data)
    except Exception:
        # Anything unreadable is reported as such rather than raised: this
        # runs from --status and from uninstall, where a bad file is a
        # thing to report, not a crash.
        return ExeStatus(exe_path, STATE_UNREADABLE)
    try:
        section = next((s for s in pe.sections if s.Name.rstrip(b"\x00") == b".ptch"), None)
        if section is None:
            return ExeStatus(exe_path, STATE_STOCK)
        version = read_version_marker(data, pe, section)
    finally:
        pe.close()
    if version is None:
        return ExeStatus(exe_path, STATE_PATCHED_UNKNOWN)
    return ExeStatus(exe_path, STATE_PATCHED, version)


def parse_version(text: str | None) -> tuple[int, int, int, int, int, int] | None:
    """Parse a release, X.Y.Z_devN, or X.Y.Z-PRM.m version into a sortable tuple.

    Pre-release builds sort before their matching release:
      X.Y.Z_devN < X.Y.Z-PR0.1 < X.Y.Z-PR0.2 < X.Y.Z-PR1.0 < X.Y.Z
    None means the version has an unknown format and must not be ordered.
    """
    if not text:
        return None
    cleaned = text.strip().lstrip("vV").split("+", 1)[0]
    match = re.fullmatch(
        r"(\d+)\.(\d+)\.(\d+)(?:(?:_dev(\d+))|(?:[-_ ]?[Pp][Rr][-_ ]?(\d+)(?:\.(\d+))?))?",
        cleaned,
    )
    if match is None:
        return None
    major, minor, patch = (int(part) for part in match.groups()[:3])
    dev_number, pr_major, pr_minor = match.group(4), match.group(5), match.group(6)
    if dev_number is not None:
        return major, minor, patch, 0, int(dev_number), 0
    if pr_major is not None:
        return major, minor, patch, 1, int(pr_major), int(pr_minor or 0)
    return major, minor, patch, 2, 0, 0


def ensure_writable(paths):
    """A running game holds its own exe against writes on Windows, and
    the same is true of a folder owned by another account. Both fail
    much more clearly here than halfway through a rewrite."""
    blocked = []
    for path in paths:
        path = Path(path)
        if not path.is_file():
            continue
        try:
            with open(path, "r+b"):
                pass
        except OSError:
            blocked.append(path)
    if not blocked:
        return True
    print("\n[ERROR] These files cannot be written to right now:", file=sys.stderr)
    for path in blocked:
        print(f"  {path}", file=sys.stderr)
    print("Close Objects in Space (and its server) if it's running, and make sure this\n"
          "account can write to the game folder, then try again. Nothing has been changed.",
          file=sys.stderr)
    return False


def check_backup_usable(backup):
    """A backup is only worth restoring if it's a stock exe. Someone who
    once copied a patched build over their backup would otherwise
    'restore' to a patched file and then get patched again on top --
    exactly the double-patch this tool refuses to do elsewhere."""
    status = inspect_exe(backup)
    if status.state == STATE_MISSING:
        return False, "no backup file"
    if status.state == STATE_UNREADABLE:
        return False, "backup is not a readable PE file"
    if status.is_patched:
        return False, f"backup is itself {status.describe()} -- it is not a pristine original"
    return True, None


def restore_exe(exe_path, keep_backup=True):
    """Copies <exe>.original-backup back over <exe>, verifies the result
    byte-for-byte, and only then optionally removes the backup."""
    exe_path = Path(exe_path)
    backup = backup_path_for(exe_path)
    usable, reason = check_backup_usable(backup)
    if not usable:
        print(f"  [SKIP] {exe_path.name}: {reason}", file=sys.stderr)
        return False

    original = backup.read_bytes()
    exe_path.write_bytes(original)
    if exe_path.read_bytes() != original:
        print(f"  [ERROR] {exe_path.name}: restored file does not match the backup -- "
              f"leaving the backup in place.", file=sys.stderr)
        return False
    print(f"  [OK] restored {exe_path.name}")

    if not keep_backup:
        try:
            backup.unlink()
            print(f"       removed {backup.name}")
        except OSError as e:
            print(f"       [WARN] could not remove {backup.name}: {e}")
    return True


def remove_mod(game_dir):
    """Deletes the mod folder this tool installs. Refuses if what's there
    doesn't look like it (no modinfo.txt), since this deletes a tree."""
    mod_dir = Path(game_dir).joinpath(*MOD_DIR_RELATIVE)
    if not mod_dir.exists():
        print("  [SKIP] bugfix mod: not installed")
        return False
    if not (mod_dir / "modinfo.txt").is_file():
        print(f"  [SKIP] bugfix mod: {mod_dir} has no modinfo.txt -- this doesn't look like "
              f"the mod this tool installs, so it is being left alone. Delete it by hand "
              f"if you're sure.")
        return False
    try:
        shutil.rmtree(mod_dir)
    except OSError as e:
        print(f"  [ERROR] could not remove {mod_dir}: {e}", file=sys.stderr)
        return False
    print(f"  [OK] removed bugfix mod from {mod_dir}")
    return True


def saved_originals(game_dir):
    """The news_/info_ originals this tool saved before correcting them in place."""
    d = Path(game_dir) / ORIGINALS_DIRNAME
    if not d.is_dir():
        return []
    return sorted(p for p in d.glob("*.txt") if p.name.startswith(INPLACE_PREFIXES))


def restore_news_info(game_dir, keep_backup=False):
    """Copies the saved news_/info_ originals back into assets/. Returns True on success."""
    game_dir = Path(game_dir)
    assets = game_dir / "assets"
    originals = saved_originals(game_dir)
    if not originals:
        print("  [SKIP] news/info articles: no saved originals")
        return True
    restored = 0
    for saved in originals:
        try:
            (assets / saved.name).write_bytes(saved.read_bytes())
            restored += 1
        except OSError as e:
            print(f"  [ERROR] could not restore {saved.name}: {e}", file=sys.stderr)
            return False
    print(f"  [OK] restored {restored} news/info article(s) to their original text")
    if not keep_backup:
        try:
            shutil.rmtree(game_dir / ORIGINALS_DIRNAME)
            print(f"       removed {ORIGINALS_DIRNAME}/")
        except OSError as e:
            print(f"       [WARN] could not remove {ORIGINALS_DIRNAME}/: {e}")
    return True


# ============================================================
# Optional DLL refresh (dll_update.py, a port of OIS-Update's Patch_OIS.bat)
#
# The game ships with 2018-era libraries (OpenAL, curl, zlib, libtiff, ...). The OIS-Update package
# (github.com/Voidless7125/OIS-Update) has newer builds of them. This step is always optional and always asked:
#   - an OIS-Update folder found next to this script, in or beside the game folder, or named by
#     %OIS_UPDATE_DIR%  -> "update the DLLs from it?"
#   - none found          -> "download it and update the DLLs?"  (about 25 MB, every file checked against the
#     package's own SHA256 manifest before it is used)
# --yes alone never opts in (it would otherwise download and replace libraries unattended); --dll-update does,
# --no-dll-update never asks. The copy happens after the exe and data fixes, so a failed exe patch never leaves
# half an update behind. The firewall rules, repair shortcut and install ping of Patch_OIS.bat are left out.
# ============================================================

_DLL: dict[str, Any] = {"pkg": None, "go": False, "result": None}


def _dll_module() -> Any:
    try:
        import dll_update
    except ModuleNotFoundError as e:
        if e.name != "dll_update":
            raise
        return None
    return dll_update


def _dll_current(du, game_dir, pkg):
    return all((game_dir / n).is_file() and du.sha256_file(game_dir / n) == s for n, s in pkg.game)


def dll_begin(game_dir, mode=None):
    """Asks (once, before anything is patched) and, on yes, gets a verified package. `mode` is None to ask,
    True for --dll-update, False for --no-dll-update. Never raises: a problem here only skips the DLL step."""
    _DLL.update(pkg=None, go=False, result=None)
    du = _dll_module()
    if du is None or mode is False:
        return
    game_dir = Path(game_dir)
    try:
        du.add_search_dir(game_dir)
        pkg = du.find_local_package()
        is_cache = (
            pkg is not None
            and pkg.root.resolve() == (du.HERE / du.CACHE_DIRNAME).resolve()
            and not (pkg.root / ".git").exists()
        )
        checked_remote = False
        if pkg is not None:
            missing, bad = du.check_package(pkg)
            if not missing and not bad and _dll_current(du, game_dir, pkg):
                if is_cache:
                    checked_remote = True
                    refreshed = du.obtain_package(log=print, allow_download=True)
                    if refreshed is not None and not any(du.check_package(refreshed)):
                        pkg = refreshed
                if _dll_current(du, game_dir, pkg):
                    print(f"\nGame DLLs: already match OIS-Update {pkg.version}; nothing to do.")
                    return
                print(f"\nGame DLLs: OIS-Update {pkg.version} found at {pkg.root}.")
            elif missing or bad:
                print(f"\nGame DLLs: the OIS-Update folder at {pkg.root} is incomplete or altered "
                      f"({len(missing)} missing, {len(bad)} with the wrong SHA256).")
                pkg = None
            else:
                print(f"\nGame DLLs: OIS-Update {pkg.version} found at {pkg.root}.")
        if pkg is None and not mode and (du.load_state(game_dir) or du.read_installed_manifest(game_dir)):
            return        # already updated earlier and no package on disk: don't nag on every run
        if pkg is None:
            print("\nGame DLLs: the game ships with 2018 libraries; OIS-Update has newer ones.")
            question = ("  Download OIS-Update (about 25 MB, from github.com/Voidless7125/OIS-Update) and update "
                        "the game's DLLs?")
        else:
            question = "  Update the game's DLLs from it?"
        print("  Originals are backed up to oisbugfix_original_dlls/ and put back by --uninstall; "
              "every file is checked against the package's SHA256 manifest.")
        if mode:
            go = True
        elif sys.stdin.isatty():
            try:
                go = input(f"{question} [y/N]: ").strip().lower() in ("y", "yes")
            except (EOFError, KeyboardInterrupt):
                print()
                go = False
        else:
            print("  [SKIP] Not an interactive session; add --dll-update to do this unattended.")
            go = False
        if not go:
            return
        if pkg is None or (is_cache and not checked_remote):
            print("  Getting the package..." if pkg is None else "  Checking for OIS-Update updates...")
            pkg = du.obtain_package()
            if pkg is None:
                print("  [SKIP] No usable package, so the DLLs will not be touched. (The other fixes go ahead.)")
                return
        _DLL.update(pkg=pkg, go=True)
    except Exception as e:                       # network, disk, anything: never take the patch down with it
        print(f"  [SKIP] DLL update unavailable: {e}")
        _DLL.update(pkg=None, go=False)


def dll_apply(game_dir):
    if not _DLL["go"]:
        return
    du = _dll_module()
    print("\nUpdating the game's DLLs...")
    try:
        ok = bool(du.install(Path(game_dir), package=_DLL["pkg"]))
    except Exception as e:
        print(f"      [ERROR] {e}")
        ok = False
    _DLL["result"] = ok
    print(f"  [{'OK' if ok else 'FAILED'}] DLL update"
          + ("" if ok else " (see above; the exe and data fixes are unaffected)"))


def dll_summary_lines():
    if not _DLL["go"]:
        return []
    return [f"DLL update: {'applied' if _DLL['result'] else 'FAILED, see above'}"]


def dll_status_lines(game_dir):
    du = _dll_module()
    if du is None:
        return []
    game_dir = Path(game_dir)
    du.add_search_dir(game_dir)
    lines = list(du.status_lines(game_dir))
    pkg = du.find_local_package()
    if pkg is not None and not any(du.check_package(pkg)) and not _dll_current(du, game_dir, pkg):
        lines.append(f"  {'':<16} OIS-Update {pkg.version} is on disk at {pkg.root}; run the patcher to apply it")
    return lines


def dll_uninstall_plan(game_dir):
    du = _dll_module()
    if du is None:
        return []
    du.add_search_dir(game_dir)
    return du.uninstall_plan(game_dir)


def dll_uninstall(game_dir, keep_backups=False):
    du = _dll_module()
    if du is None:
        return True
    du.add_search_dir(game_dir)
    return bool(du.uninstall(Path(game_dir), keep_backups))


def print_status(game_dir):
    game_dir = Path(game_dir)
    print(f"Install: {game_dir}")
    print(f"This patcher: v{PATCHER_BUILD_ID}")
    for name in PATCHABLE_EXES:
        status = inspect_exe(game_dir / name)
        backup = backup_path_for(game_dir / name)
        backup_note = ""
        if backup.is_file():
            usable, reason = check_backup_usable(backup)
            backup_note = "  [backup: available]" if usable else f"  [backup: unusable -- {reason}]"
        else:
            backup_note = "  [backup: none]"
        print(f"  {name:<16} {status.describe()}{backup_note}")
        if status.state == STATE_PATCHED and status.version != PATCHER_BUILD_ID:
            print(f"  {'':<16} -> run this script with no arguments to update it to v{PATCHER_BUILD_ID}")
    if gog_port is not None:
        try:
            _pe = pefile.PE(str(game_dir / GAME_EXE_NAME), fast_load=True)
            if gog_port.is_gog_client(_pe):
                print(f"  {'game build':<16} GOG (the GOG address table is used; newer fixes are Steam-only for now)")
            _pe.close()
        except (OSError, pefile.PEFormatError):
            pass
    mod_dir = game_dir.joinpath(*MOD_DIR_RELATIVE)
    print(f"  {'bugfix mod':<16} {'installed at ' + str(mod_dir) if mod_dir.is_dir() else 'not installed'}")
    n = len(saved_originals(game_dir))
    print(f"  {'news/info text':<16} {f'{n} article(s) corrected in place; originals in {ORIGINALS_DIRNAME}/' if n else 'not modified'}")
    for line in dll_status_lines(game_dir):
        print(line)
    for line in _plugin_call("status_lines", game_dir, default=[]) or []:
        print(line)


def confirm(question, assume_yes):
    if assume_yes:
        return True
    if not sys.stdin.isatty():
        print("\n[ERROR] This needs a yes/no answer but there's nobody to ask (not an "
              "interactive session). Re-run with --yes to confirm up front.", file=sys.stderr)
        return False
    try:
        return input(f"{question} [y/N]: ").strip().lower() in ("y", "yes")
    except (EOFError, KeyboardInterrupt):
        print()
        return False


def uninstall(game_dir, assume_yes=False, keep_backups=False, extra_exes=()):
    """Puts the folder back the way it was: stock exes from the backups
    this tool made, and the mod folder gone. `extra_exes` covers a
    non-standard exe name the user named explicitly."""
    game_dir = Path(game_dir)
    targets = [game_dir / name for name in PATCHABLE_EXES]
    for extra in extra_exes:
        if Path(extra) not in targets:
            targets.append(Path(extra))
    mod_dir = game_dir.joinpath(*MOD_DIR_RELATIVE)

    print(f"\nCurrent state of {game_dir}:")
    restorable = []
    for exe_path in targets:
        status = inspect_exe(exe_path)
        if status.state == STATE_MISSING:
            continue
        usable, reason = check_backup_usable(backup_path_for(exe_path))
        reason_text = reason or "unknown"
        print(f"  {exe_path.name:<16} {status.describe()}"
              f"{'  [backup available]' if usable else '  [backup: ' + reason_text + ']'}")
        if usable:
            restorable.append(exe_path)
        elif status.is_patched:
            print(f"  {'':<16} -> cannot be reverted by this script. Use Steam's "
                  f"\"Verify integrity of game files\" to get a stock copy.")

    mod_present = mod_dir.is_dir()
    print(f"  {'bugfix mod':<16} {'installed' if mod_present else 'not installed'}")
    news_saved = saved_originals(game_dir)
    print(f"  {'news/info text':<16} "
          f"{str(len(news_saved)) + ' corrected article(s), originals saved' if news_saved else 'not modified'}")

    dll_items = dll_uninstall_plan(game_dir)
    plugin_items = dll_items + (_plugin_call("uninstall_plan", game_dir, default=[]) or [])
    if not restorable and not mod_present and not news_saved and not plugin_items:
        print("\nNothing installed by this script was found -- nothing to undo.")
        return True

    print("\nThis will:")
    for exe_path in restorable:
        print(f"  - restore {exe_path.name} from {backup_path_for(exe_path).name}"
              f"{'' if keep_backups else ', then delete that backup'}")
    if mod_present:
        print(f"  - delete {mod_dir}")
    if news_saved:
        print(f"  - restore {len(news_saved)} news/info article(s) in assets/ from {ORIGINALS_DIRNAME}/"
              f"{'' if keep_backups else ', then delete that folder'}")
    for item in plugin_items:
        print(f"  - {item}")
    print("  - leave save games, settings and every other game file untouched")

    if not confirm("\nProceed?", assume_yes):
        print("Uninstall canceled. Nothing was changed.")
        return False

    if not ensure_writable(restorable):
        return False

    print("\nUninstalling:")
    ok = True
    for exe_path in restorable:
        ok = restore_exe(exe_path, keep_backup=keep_backups) and ok
    if mod_present:
        remove_mod(game_dir)
    if news_saved:
        ok = restore_news_info(game_dir, keep_backup=keep_backups) and ok
    if dll_items:
        ok = dll_uninstall(game_dir, keep_backups) and ok
    if len(plugin_items) > len(dll_items):
        ok = bool(_plugin_call("uninstall", game_dir, keep_backups, default=True)) and ok

    print("\n" + "=" * 60)
    if ok:
        print("Uninstall complete -- the game folder should match its pre-patch state.")
    else:
        print("Uninstall finished with problems (see above). The folder may now be a mix of\n"
              "patched and stock files; verifying the game files through Steam or GOG is the\n"
              "safest way back to a clean state.")
    print("\nNote: this only undoes what ois_patcher.py did. Anything installed by\n"
          "Patch_OIS.bat itself (its own Backup folder, firewall rules) is separate --\n"
          "run that script with -uninstall for those.")
    return ok


def prepare_for_patch(client_exe, force=False, assume_yes=False):
    """Decides what a patch run should actually do, given what's already
    installed. Returns one of:
        "patch"     -- go ahead and patch the exes
        "mod-only"  -- exes are already current; refresh the mod only
        None        -- stop, reason already printed

    Upgrading is a restore-then-patch, never a patch-on-top: the fixes
    are byte-verified against stock code, so the only safe base for a
    new version is the original file."""
    client_exe = Path(client_exe)
    client = inspect_exe(client_exe)
    server = inspect_exe(client_exe.parent / "ois_server.exe")

    if client.state == STATE_UNREADABLE:
        print(f"\n[ERROR] {client_exe.name} is not a Windows executable this tool can read.\n"
              f"        {client_exe}\n"
              f'        Use Steam\'s "Verify integrity of game files" to get a good copy,\n'
              f"        then run this again.", file=sys.stderr)
        return None

    def is_current(status):
        return status.state == STATE_PATCHED and status.version == PATCHER_BUILD_ID

    any_backup = any(backup_path_for(st.path).is_file()
                     for st in (client, server) if st.state != STATE_MISSING)

    # Ordinary first install: nothing here has been touched yet.
    if not client.is_patched and not server.is_patched and not (force and any_backup):
        return "patch"

    # Everything that exists is already at this version. Note the server is
    # checked too: a stale ois_server.exe beside a current ois.exe used to
    # fall through to "already current", quietly leaving co-op unpatched.
    server_ok = server.state == STATE_MISSING or is_current(server)
    if is_current(client) and server_ok and not force:
        print(f"\n{client_exe.name} is already patched by this exact build (v{PATCHER_BUILD_ID}).")
        print("Leaving it alone and refreshing the data-only mod instead "
              "(pass --force to re-patch from the backup anyway).")
        return "mod-only"

    for status in (client, server):
        if status.state == STATE_PATCHED and not is_current(status):
            print(f"\n{status.path.name}: patched by v{status.version}")
        elif status.state == STATE_PATCHED_UNKNOWN:
            print(f"\n{status.path.name}: patched by a build with no version marker")

    if client.state == STATE_PATCHED:
        installed = parse_version(client.version)
        current = parse_version(PATCHER_VERSION)
        if installed and current and installed > current:
            print(f"\n[ERROR] {client_exe.name} is patched by v{client.version}, which is NEWER than this "
                  f"script (v{PATCHER_VERSION}).\n"
                  f"        Continuing would downgrade it. Get the newer patcher, or pass "
                  f"--force if you really mean to go back.", file=sys.stderr)
            if not force:
                return None
        label = f"v{client.version}"
    else:
        label = "an unversioned build"

    # Every exe that is ALREADY patched needs a usable backup before it can
    # be restored and re-patched. --force only changes whether an already-
    # current exe gets re-patched anyway; it never extends restoration to
    # an exe that was never patched in the first place (a stock exe has
    # nothing to restore from, and treating a leftover backup file as
    # license to touch it would be a surprising thing for --force to do).
    to_restore = []
    for status in (client, server):
        if status.state == STATE_MISSING:
            continue
        if not status.is_patched:
            continue
        if status.state == STATE_UNREADABLE:
            print(f"\n[ERROR] {status.path.name} is not readable as a PE file; "
                  f"not touching this install.", file=sys.stderr)
            return None
        usable, reason = check_backup_usable(backup_path_for(status.path))
        if not usable:
            print(f"\n[ERROR] {status.path.name} is {status.describe()}, but its backup can't be "
                  f"used ({reason}).\n"
                  f"        Updating means restoring the original first, so this can't proceed.\n"
                  f"        Use Steam's \"Verify integrity of game files\" to get a stock copy,\n"
                  f"        then run this script again.", file=sys.stderr)
            return None
        to_restore.append(status.path)

    if force and not client.is_patched:
        print(f"\n--force: re-patching (nothing to restore -- {client_exe.name} isn't currently patched).")
    else:
        print(f"\nThis install was patched by {label}; this script is v{PATCHER_BUILD_ID}.")
        print("Updating means restoring the original exe(s) from their backups and applying")
        print("the current fixes to them. Save games and settings are not involved.")

    if not confirm("\nUpdate now?", assume_yes):
        print("Update canceled. Nothing was changed.")
        return None

    if not ensure_writable(to_restore):
        return None

    print("\nRestoring originals before re-patching:")
    for exe_path in to_restore:
        # The backups are kept: patching immediately follows, and main()
        # reuses each one as the pristine original rather than re-making it.
        if not restore_exe(exe_path, keep_backup=True):
            print("[ERROR] Restore failed -- not patching on top of an unknown file.", file=sys.stderr)
            return None
    return "patch"


# ============================================================
# Self-update
#
# Two hard constraints shape this:
#
#   1. A pull replaces the very code that is running, including
#      apply_data_fixes.py, which was imported at startup. Python does
#      not reload either from disk mid-run, so pulling and then
#      continuing would apply the OLD fixes while reporting the NEW
#      version. Every successful pull therefore re-runs the script as a
#      fresh process and exits; nothing continues in-process.
#   2. Pulling is running someone else's new code on the user's
#      machine. That gets asked about, not assumed. --yes deliberately
#      does NOT imply consent here; --update does.
# ============================================================

REPO_URL = "https://github.com/l33way/ois-patcher"  # fallback when git origin remote can't be read
UPDATED_ENV = "OIS_PATCHER_SELF_UPDATED"  # re-exec guard: one update per invocation


def _git(args, cwd, timeout=30):
    """Runs git, returning the CompletedProcess or None if git isn't
    installed / didn't answer in time."""
    try:
        return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True,
                              text=True, timeout=timeout)
    except (OSError, subprocess.SubprocessError):
        return None


def _detect_repo_url(cwd):
    """Detects the GitHub repo URL from git's origin remote so forks
    (e.g. Voidless7125/ois-patcher) automatically use their own URL,
    falling back to REPO_URL when not in a git checkout."""
    res = _git(["remote", "get-url", "origin"], cwd)
    if res is not None and res.returncode == 0:
        raw = res.stdout.strip()
        if raw.startswith("git@github.com:"):
            raw = "https://github.com/" + raw[len("git@github.com:"):]
        if raw.endswith(".git"):
            raw = raw[:-4]
        if raw.startswith("http://") or raw.startswith("https://"):
            return raw
    return REPO_URL


def _manual_update_hint(reason, repo_dir=None):
    """Silent when REPO_URL is unset: most people run this from a
    downloaded zip, and telling them every single run that updates can't
    be checked -- without being able to say where to look -- is noise,
    not help."""
    url = _detect_repo_url(repo_dir) if repo_dir else REPO_URL
    if not url:
        return
    print(f"\n[NOTICE] Can't check for updates automatically ({reason}).")
    print(f"         Check for a newer release at: {url}")



def _warn_about_active_branch():
    """Displays a notice to the user depending on which fork/branch they are running."""
    if os.environ.get(UPDATED_ENV):
        return
    try:
        here = Path(__file__).resolve().parent
    except NameError:
        return
    
    top = _git(["rev-parse", "--show-toplevel"], here)
    if top is None or top.returncode != 0:
        return

    url = _detect_repo_url(here)
    branch_res = _git(["rev-parse", "--abbrev-ref", "HEAD"], here)
    branch = branch_res.stdout.strip() if branch_res and branch_res.returncode == 0 else "unknown"
    
    upstream_res = _git(["rev-parse", "--abbrev-ref", "@{u}"], here)
    upstream = upstream_res.stdout.strip() if upstream_res and upstream_res.returncode == 0 else "unknown"

    print("============================================================")
    if "Voidless7125" in url:
        if branch == "personal-variants":
            print("[NOTICE] You are tracking Voidless7125's 'personal-variants' branch.")
            print("         This version includes experimental/personal gameplay changes")
            print("         that fall outside the scope of the official vanilla bugfix patch.")
        else:
            print(f"[NOTICE] You are tracking Voidless7125's fork (Branch: {branch}).")
    elif "l33way" in url:
        if branch != "master" and branch != "unknown":
            print(f"[NOTICE] You are tracking a non-standard branch ({branch}) on the official l33way repo.")
    else:
        print(f"[NOTICE] You are tracking a third-party fork: {url} (Branch: {branch})")
        
    if upstream != "unknown" and branch != "unknown":
        upstream_branch_name = upstream.split('/')[-1]
        if upstream_branch_name != branch:
            print(f"[WARNING] Local branch '{branch}' is tracking mismatched upstream '{upstream}'.")
            print("          Running --update may pull unexpected changes!")
    print("============================================================\n")

def check_for_updates(assume_update=False):
    """Returns True if the script updated itself and re-ran (caller should
    stop). Any failure here is a notice, never a reason to abort a patch
    run -- being one commit behind is not a safety problem."""
    if os.environ.get(UPDATED_ENV):
        return False  # already re-ran once this invocation

    here = Path(__file__).resolve().parent
    top = _git(["rev-parse", "--show-toplevel"], here)
    if top is None:
        _manual_update_hint("git isn't installed or isn't on PATH")
        return False
    if top.returncode != 0:
        _manual_update_hint("this copy isn't a git checkout -- probably a downloaded zip")
        return False
    repo = Path(top.stdout.strip())

    # -uno: untracked files are ignored on purpose. Running this script
    # writes __pycache__/ into its own directory, so counting untracked
    # files as "local changes" would switch the update check off
    # permanently after the very first run. Tracked edits still block it,
    # and if an untracked file ever does collide with an incoming one,
    # git's own ff-only pull refuses and that failure is handled below.
    dirty = _git(["status", "--porcelain", "-uno"], repo)
    if dirty is not None and dirty.returncode == 0 and dirty.stdout.strip():
        print("\n[NOTICE] Skipping the update check: you have uncommitted local changes.")
        print("         Updating would risk your edits, so this leaves the checkout alone.")
        return False

    upstream = _git(["rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}"], repo)
    if upstream is None or upstream.returncode != 0:
        _manual_update_hint("this branch has no upstream to compare against", repo)
        return False

    print("Checking for patcher updates...")
    fetch = _git(["fetch", "--quiet"], repo, timeout=60)
    if fetch is None or fetch.returncode != 0:
        detail = (fetch.stderr.strip().splitlines() or ["no network, or the remote refused"])[-1] if fetch else "git fetch timed out"
        print(f"[NOTICE] Update check failed ({detail}) -- continuing with the local version.")
        return False

    counts = _git(["rev-list", "--left-right", "--count", "HEAD...@{u}"], repo)
    if counts is None or counts.returncode != 0:
        print("[NOTICE] Could not compare against the remote -- continuing with the local version.")
        return False
    try:
        ahead, behind = (int(n) for n in counts.stdout.split())
    except ValueError:
        print("[NOTICE] Could not read the remote comparison -- continuing with the local version.")
        return False

    if behind == 0:
        print(f"Patcher is up to date (v{PATCHER_VERSION}).")
        return False
    if ahead:
        print(f"\n[NOTICE] {behind} update(s) available, but this checkout also has {ahead} local "
              f"commit(s).\n         A fast-forward isn't possible; merge or rebase by hand.")
        return False

    print(f"\n{behind} patcher update(s) available:")
    log = _git(["log", "--oneline", "--no-decorate", "-10", "HEAD..@{u}"], repo)
    if log is not None and log.returncode == 0:
        for line in log.stdout.strip().splitlines():
            print(f"  {line}")
        if behind > 10:
            print(f"  ... and {behind - 10} more")

    if not confirm("\nUpdate the patcher now (git pull, then re-run)?", assume_update):
        print("Continuing with the local version.")
        return False

    pull = _git(["pull", "--ff-only", "--quiet"], repo, timeout=120)
    if pull is None or pull.returncode != 0:
        detail = (pull.stderr.strip() if pull else "git pull timed out") or "unknown error"
        print(f"\n[NOTICE] Update failed: {detail}\n         Continuing with the local version.")
        return False

    print("Updated. Re-running the patcher with the new version...\n")
    env = dict(os.environ)
    env[UPDATED_ENV] = "1"
    env["OIS_PATCHER_NO_PAUSE"] = "1"
    # A fresh process, not os.execv: this keeps console behaviour sane on
    # Windows and guarantees the new apply_data_fixes.py is the one imported.
    result = subprocess.run([sys.executable, str(Path(__file__).resolve()), *sys.argv[1:]], env=env)
    sys.exit(result.returncode)


# ============================================================
# main
# ============================================================

def main():
    _warn_about_active_branch()
    parser = argparse.ArgumentParser(
        description="Unofficial Objects in Space (ois.exe) bugfix patcher",
        epilog="With no arguments, the game folder is detected automatically, "
               f"falling back to the {TARGET_DIR_ENV} environment "
               "variable and then to asking.",
    )
    parser.add_argument("exe_path", nargs="?",
                        help=f"Path to {GAME_EXE_NAME}, or the folder containing it. "
                             "Optional -- omit it to auto-detect.")
    parser.add_argument("--game-dir", dest="game_dir", metavar="DIR",
                        help="Same as passing the path positionally; provided because "
                             "it reads better in scripts and shortcuts.")
    parser.add_argument("--list-installs", action="store_true",
                        help="List every install found and exit without patching anything.")
    parser.add_argument("--uninstall", action="store_true",
                        help="Restore the original exe(s) from their .original-backup files "
                             "and remove the bugfix mod, then exit.")
    parser.add_argument("--status", action="store_true",
                        help="Report what is currently installed and exit without changing anything.")
    parser.add_argument("--force", action="store_true",
                        help="Re-patch from the backup even when the install is already current.")
    parser.add_argument("--yes", "-y", action="store_true",
                        help="Answer yes to confirmation prompts (for unattended runs).")
    parser.add_argument("--dll-update", action="store_true",
                        help="Also update the game's DLLs from the OIS-Update package (found on disk, "
                             "otherwise downloaded) without asking.")
    parser.add_argument("--no-dll-update", action="store_true",
                        help="Do not offer the optional DLL update.")
    parser.add_argument("--update", action="store_true",
                        help="Check the git checkout for a newer patcher and apply it without "
                             "asking, then re-run.")
    parser.add_argument("--no-update-check", action="store_true",
                        help="Skip the update check entirely.")
    parser.add_argument("--keep-backups", action="store_true",
                        help="With --uninstall, leave the .original-backup files in place "
                             "instead of deleting them after a verified restore.")
    args = parser.parse_args()
    dll_mode = True if args.dll_update else (False if args.no_dll_update else None)

    if args.list_installs:
        found = find_game_dirs()
        if not found:
            print("No Objects in Space install found.")
            sys.exit(1)
        for path, source in found:
            print(f"{path}   ({source})")
        sys.exit(0)

    if args.exe_path and args.game_dir:
        print("[ERROR] Give the path once, either positionally or as --game-dir, not both.",
              file=sys.stderr)
        sys.exit(1)

    explicit = args.exe_path or args.game_dir
    exe_path = None

    # An explicitly named file that isn't ois.exe is taken at face value:
    # before auto-detection existed, pointing this script at a renamed or
    # copied-aside exe worked, and folder-based detection shouldn't
    # quietly redirect such a run to the real ois.exe instead.
    if explicit:
        named = Path(str(explicit).strip().strip('"').strip("'")).expanduser()
        if named.is_file() and named.name.lower() != GAME_EXE_NAME:
            exe_path = named

    if exe_path is None:
        game_dir = resolve_game_dir(explicit)
        if game_dir is None:
            print('\nNo game folder found. Re-run with the path, e.g.:\n'
                  '  python ois_patcher.py "D:\\SteamLibrary\\steamapps\\common\\Objects in Space"',
                  file=sys.stderr)
            sys.exit(1)
        exe_path = game_dir / GAME_EXE_NAME
    else:
        game_dir = exe_path.parent

    # Before anything is written. Skipped for read-only modes below unless
    # asked for, so --status stays instant and offline.
    if args.update or not (args.no_update_check or args.status):
        check_for_updates(assume_update=args.update)

    if args.status:
        print_status(game_dir)
        sys.exit(0)

    if args.uninstall:
        extra = [exe_path] if exe_path.name.lower() != GAME_EXE_NAME else []
        sys.exit(0 if uninstall(game_dir, assume_yes=args.yes,
                                keep_backups=args.keep_backups, extra_exes=extra) else 1)

    action = prepare_for_patch(exe_path, force=args.force, assume_yes=args.yes)
    if action is None:
        sys.exit(1)

    if action == "mod-only":
        # exes are current: variants that live in the exe can't change now, the others can still be chosen
        _plugin_call("begin_run", game_dir, args.yes, exe_patching=False)
        dll_begin(game_dir, dll_mode)
        print("\nRefreshing data-only bugfix mod...")
        mod_installed = install_mod(exe_path)
        print(f"\nBugfix mod: {'installed' if mod_installed else 'skipped, see above'}")
        _plugin_call("post_install", game_dir)
        dll_apply(game_dir)
        for line in dll_summary_lines() + (_plugin_call("summary_lines", default=[]) or []):
            print(line)
        print("Exe fixes: already up to date, nothing changed.")
        sys.exit(0)

    if not ensure_writable([exe_path, game_dir / "ois_server.exe"]):
        sys.exit(1)

    # Optional personal variants (personal_variants.py): asked one at a time, before anything is patched.
    _plugin_call("begin_run", game_dir, args.yes)
    dll_begin(game_dir, dll_mode)

    print(f"\nPatching: {exe_path}")

    # Read and validate first. Writing a backup of a file that turns out
    # not to be patchable leaves confusing litter in the game folder and
    # tells the user nothing useful.
    try:
        data = bytearray(exe_path.read_bytes())
    except OSError as e:
        print(f"\nCould not read {exe_path}: {e}", file=sys.stderr)
        sys.exit(1)

    ok, reason = validate_pe(data, exe_path.name)
    if not ok:
        print(f"\n[ERROR] {reason}", file=sys.stderr)
        sys.exit(1)

    backup_path = exe_path.with_name(exe_path.name + BACKUP_SUFFIX)
    if backup_path.exists():
        print(f"Backup already exists at {backup_path} -- not overwriting it (reusing it as the pristine original).")
    else:
        try:
            backup_path.write_bytes(data)
        except OSError as e:
            print(f"\nCould not write the backup to {backup_path}: {e}\n"
                  f"Refusing to patch without one.", file=sys.stderr)
            sys.exit(1)
        print(f"Backed up original to {backup_path}")

    print("\nAdding patch section...")
    try:
        ptch_va, ptch_off, ptch_size = add_ptch_section(data)
    except RuntimeError as e:
        print(f"\nError: {e}", file=sys.stderr)
        sys.exit(1)

    pe = load_pe(data)
    pe.parse_data_directories()

    gog = gog_port is not None and callable(getattr(gog_port, "is_gog_client", None)) and gog_port.is_gog_client(pe)
    if gog:
        # The GOG build is the same game compiled separately: every address differs. gog_port.py re-runs the fixes it has a
        # table for at the GOG addresses and skips the rest (see that file); the Steam addresses are never used on it.
        install_gog = getattr(gog_port, "install", None)
        if not callable(install_gog):
            gog = False
            print("\nGOG build detected, but the GOG address table has no installer.")
        else:
            install_result = install_gog(sys.modules[__name__])
            if not isinstance(install_result, tuple) or len(install_result) != 2:
                raise TypeError("GOG installer must return (ported, failed).")
            ported, failed = install_result
            print("\nGOG build of ois.exe detected (not the Steam build): using the GOG address table.")
            ported = ported if isinstance(ported, (list, tuple, set)) else ()
            failed = failed if isinstance(failed, (list, tuple, set)) else ()
            unported_value = getattr(gog_port, "UNPORTED", ())
            native_value = getattr(gog_port, "NATIVE", ())
            unported = unported_value if isinstance(unported_value, (list, tuple, set)) else ()
            native = native_value if isinstance(native_value, (list, tuple, set)) else ()
            not_ported = len(unported) + len(failed)
            print(f"  {len(ported) + len(native)} fix(es) are available for it"
                  + (f"; {not_ported} newer one(s) are not ported yet and will be skipped." if not_ported else
                     ": every client fix has a GOG address."))

    print("\nApplying fixes:")
    cave_cursor = VERSION_MARKER_SIZE  # first bytes of the cave are reserved for the version marker
    cave_cursor = fix_pirate_hunt(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_pirate_hunt_format_string(data, pe)
    cave_cursor = fix_music_leak(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_burnvector_strict_compare(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_burnvector_travelstate(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_burnvector_singularity(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_unknown_room_spam(data, pe)
    cave_cursor = fix_pda_render_guard(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_del_command(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_allstop_docked_writeguard(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_readshipmodule_unresolvable_identifier(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_trade_pod_error_args(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_quit_networked_disconnect(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_addon_move_oob(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_showlist_backup_clobber(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_sheet_last_row(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_decrease_drive_label(data, pe)
    fix_scroll_back_cameraclick(data, pe)
    fix_movecamera_null_ship(data, pe)
    fix_stationary_while_docking(data, pe)
    cave_cursor = fix_ship_sound_listener(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_module_purchase_email(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_scenario_autosave(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_power_drain_modifier(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_pds_torpedoes(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_terminal_power_units(data, pe)
    cave_cursor = fix_forced_conversation_first_option(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_news_enter_without_selection(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_pds_panel_name_overflow(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_pds_hit_chance_label(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_autopilot_overshoot(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_autopilot_cruise_burn(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_autopilot_overshoot_stop(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_module_id_alias(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_weapon_spinup(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_shop_stat_labels(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_jump_range_rating(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_solar_range_rating(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_sensor_ratings(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_behaviour_uninitialised_stealth(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_nav_jump_range_efficiency(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_station_to_ship_crash(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_resolution_list_duplicates(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_default_resolution_fallback(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_fmod_system_create_compat(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_mail_select_out_of_range(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_config_blank_line_log(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_eng_move_empty_slot(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_free_station_undock_permission(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_depot_hail(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_spinup_label(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_brand_new_config_label(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_version_notes(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_options_menu_extras(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_emcon_restore_iff(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_dock_open_module_stay_off(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_news_initial_selection(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_pwr_connect_open_module_guard(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_recheck_tabs_rebuild_topbar(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_navmap_rctr_unknown_for_unidentified(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_sensor_ghost_range(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_boot_screen_progress_scale(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_hack_detected_report(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_null_ship_ui_refresh(data, pe, ptch_va, ptch_off, cave_cursor)
    cave_cursor = fix_time_compression_shift_override(data, pe, ptch_va, ptch_off, cave_cursor)
    fix_month_days_table(data, pe, server=False)

    # --- PLUGIN HOOK ---
    if gog:
        print("  [SKIP] personal_variants exe fixes: only written for the Steam build")
    else:
        cave_cursor = _plugin_call("apply_exe_fixes", data, pe, ptch_va, ptch_off, cave_cursor,
                                   server=False, default=cave_cursor)
    # -------------------
    pe.close()

    cave_cursor_int = cave_cursor if isinstance(cave_cursor, int) else 0
    ptch_size_int = ptch_size if isinstance(ptch_size, int) else 0
    if cave_cursor_int > ptch_size_int:
        print(
            f"ERROR: cave usage ({cave_cursor_int} bytes) exceeded reserved space "
            f"({ptch_size_int} bytes) -- aborting without writing.",
            file=sys.stderr,
        )
        sys.exit(1)

    exe_path.write_bytes(data)

    print("\nChecking for ois_server.exe (needed for hosting/joining co-op games)...")
    server_patched = patch_server_exe(exe_path)

    print("\nInstalling data-only bugfix mod...")
    mod_installed = install_mod(exe_path)

    _plugin_call("post_install", game_dir)
    dll_apply(game_dir)

    print(f"\n{'='*60}")
    print(f"Applied {len(FIXES_APPLIED)} exe fix(es), skipped {len(FIXES_SKIPPED)}.")
    if FIXES_SKIPPED:
        print("Skipped (likely a different game version, or already patched some other way):")
        for f in FIXES_SKIPPED:
            print(f"  - {f}")
    if server_patched:
        print(f"ois_server.exe: applied {len(SERVER_FIXES_APPLIED)} fix(es), skipped {len(SERVER_FIXES_SKIPPED)}.")
    else:
        print("ois_server.exe: not patched, see above (only matters for hosting/joining co-op games).")
    print(f"Bugfix mod: {'installed' if mod_installed else 'skipped, see above'}")
    if gog and ((getattr(gog_port, "UNPORTED", ()) if gog_port is not None else ()) or FIXES_SKIPPED):
        print("GOG build: any fixes listed as skipped above are not available for the GOG build yet.")
    for line in dll_summary_lines() + (_plugin_call("summary_lines", default=[]) or []):
        print(line)
    print(f"\nPatched: {exe_path}")
    print(f"Original backed up at: {backup_path}")
    print("To undo everything (exe(s) restored, mod removed):")
    print("  python ois_patcher.py --uninstall")
    print("To see what's installed at any time: python ois_patcher.py --status")
    launcher_script = Path(__file__).resolve().parent / ("launch_patcher_windows.bat" if sys.platform == "win32" else "launch_patcher_linux.sh")
    print("\nTip: Use the GUI launcher for update checks, game settings, and crash reporting:")
    print(f"  {launcher_script}")
    print(f'  Optional Steam Launch Option: "{launcher_script}" %command%')


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except KeyboardInterrupt:
        print("\nCancelled. Changes may not have been applied correctly, best to rerun the patcher.")
        sys.exit(130)
    except Exception:
        import traceback
        traceback.print_exc()
        sys.exit(1)
    finally:
        _pause_before_exit()
