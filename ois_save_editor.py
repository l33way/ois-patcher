#!/usr/bin/env python3
"""Objects in Space Save Editor (version 12 / 1.0.x objectsNN.sav).

Features:
- Lossless binary parser & writer (preserves the trailing world/NPC/contract bytes
  untouched and writes a `.bak` backup before overwriting).
- Edit pilot name, ship name, hull class (Remora / Ceres / Enceladus or any hull
  in ois-fitting-lab), credits, in-game date, docked station, difficulty, sector,
  and hull damage (with one-click Repair All).
- Edit installed modules and their 20 component (part) slots & health %, using
  names/metadata from Voidless7125/ois-fitting-lab (live cache or local data.json).
- Inspect, search, add, and remove save flags (with quick filters for modules,
  components, contracts/missions, and hacking/belligerent flags).
- One-click launch of https://Voidless7125.github.io/ois-fitting-lab/.
"""

from __future__ import annotations

import json
import os
import platform
import re
import shutil
import struct
import threading
import urllib.request
import webbrowser
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

SAVE_MAGIC = 0x5F6AE9
SAVE_VERSION = 12

FITTING_LAB_URL = "https://Voidless7125.github.io/ois-fitting-lab/"
FITTING_LAB_DATA_URL = (
    "https://raw.githubusercontent.com/Voidless7125/ois-fitting-lab/main/data/data.json"
)

STARTER_HULLS = [
    ("remora", "Utopia Engineering Remora UTL"),
    ("ceres", "Ceres MkIII FRT"),
    ("enceladus", "Enceladus-class CRV"),
]

HULL_SECTION_NAMES = ["Bow", "Stern", "Port", "Starboard", "Primary"]

_FLAG_DEF_RE = re.compile(
    r"(?im)^\s*(?:req|setflag|unsetflag|flag|attackflag|despawnflag|cancelattackflag)\s*=\s*!?([a-zA-Z0-9_\-]+)"
)
_CONV_DONE_RE = re.compile(r"^(.+?conv)(\d+)done$", re.I)
_DYNAMIC_FLAG_PREFIXES = (
    "has_module_",
    "has_component_",
    "has_destroyed_",
    "has_disabled_",
    "failed_hacking_",
    "visited_sector_",
    "in_sector_",
    "aboard_",
    "earthgate_",
    "has_enceladus",
    "has_grappler",
    "has_hacking_module",
    "has_jump_drive",
)


def scan_game_flags(assets_dir: Path) -> list[str]:
    """Scan assets/*.txt for every unique flag referenced by the game."""
    if not assets_dir.is_dir():
        return []
    flags: set[str] = set()
    for fn in assets_dir.glob("*.txt"):
        try:
            text = fn.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for m in _FLAG_DEF_RE.finditer(text):
            flags.add(m.group(1).lower())
    return sorted(flags)


def find_broken_flags(save_flags: list[str], known_flags: set[str]) -> tuple[list[tuple[str, str]], list[str]]:
    """Return (missing_prereqs, unknown_flags) for a save's flag list.

    missing_prereqs: list of (flag_present, missing_prereq_flag) where
        `<prefix>conv<N>done` is set without `<prefix>conv<N-1>done` (only when
        the prerequisite flag actually exists in known_flags).
    unknown_flags: flags not matching any known game flag (excluding dynamic
        engine prefixes).
    """
    present = {f.lower() for f in save_flags}
    missing: list[tuple[str, str]] = []
    unknown: list[str] = []
    for f in save_flags:
        fl = f.lower()
        m = _CONV_DONE_RE.match(fl)
        if m:
            prefix, num = m.group(1), int(m.group(2))
            if num > 1:
                prev_done = f"{prefix}{num - 1}done"
                if prev_done in known_flags and prev_done not in present:
                    missing.append((f, prev_done))
                prev_start = f"{prefix}{num}"
                if prev_start in known_flags and prev_start not in present:
                    missing.append((f, prev_start))
        if known_flags and fl not in known_flags and not fl.startswith(_DYNAMIC_FLAG_PREFIXES):
            unknown.append(f)
    return missing, unknown


# ---------------------------------------------------------------------------
# Fitting Lab data integration
# ---------------------------------------------------------------------------

def fitting_lab_cache_path() -> Path:
    if platform.system() == "Windows":
        base = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
    else:
        base = Path(os.environ.get("XDG_CONFIG_HOME", Path.home() / ".config"))
    return base / "ois-patcher" / "ois_fitting_lab_data.json"


def load_fitting_lab_data(local_candidates: list[Path] | None = None) -> dict[str, Any]:
    """Load ois-fitting-lab data.json from local paths or cached download."""
    candidates = list(local_candidates or [])
    here = Path(__file__).resolve().parent
    candidates += [
        here / "ois-fitting-lab" / "data" / "data.json",
        here.parent / "ois-fitting-lab" / "data" / "data.json",
        fitting_lab_cache_path(),
    ]
    for path in candidates:
        if path.is_file():
            try:
                return json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                pass
    return {}


def fetch_fitting_lab_data(timeout: float = 10.0) -> dict[str, Any]:
    """Download data.json from Voidless7125/ois-fitting-lab and cache it locally."""
    req = urllib.request.Request(
        FITTING_LAB_DATA_URL,
        headers={"User-Agent": "ois-patcher-save-editor"},
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8")
    data = json.loads(raw)
    cache = fitting_lab_cache_path()
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(raw, encoding="utf-8")
    return data


def build_lab_lookups(lab: dict[str, Any]) -> tuple[dict[str, str], dict[int, str], list[tuple[str, str]]]:
    """Return (mod_names, comp_names, hull_choices) from ois-fitting-lab data.json.

    Handles the actual list-based schema for mods/ships and tuple-based schema
    for comps (plus dict fallbacks).
    """
    mod_names: dict[str, str] = {}
    comp_names: dict[int, str] = {}
    hull_choices: list[tuple[str, str]] = list(STARTER_HULLS)
    seen_hulls = {h[0] for h in hull_choices}

    raw_mods = lab.get("mods") or []
    mod_iter = raw_mods if isinstance(raw_mods, list) else [
        dict(v, id=k) if isinstance(v, dict) else {} for k, v in raw_mods.items()
    ]
    for info in mod_iter:
        if isinstance(info, dict) and info.get("id"):
            mid = str(info["id"]).lower()
            mfr = f" [{info['mfr']}]" if info.get("mfr") else ""
            tp = f" ({info.get('t', '?')})" if info.get("t") else ""
            mod_names[mid] = f"{info.get('name', mid)}{mfr}{tp}"

    raw_comps = lab.get("comps") or {}
    if isinstance(raw_comps, dict):
        for cid_str, info in raw_comps.items():
            try:
                cid = int(cid_str)
            except ValueError:
                continue
            if isinstance(info, list) and len(info) >= 3:
                comp_names[cid] = f"{info[0]} [{info[2]}] ({info[1]})"
            elif isinstance(info, dict):
                mfr = info.get("mfr", "")
                comp_names[cid] = f"{info.get('name', cid_str)}" + (f" [{mfr}]" if mfr else "")

    raw_ships = lab.get("ships") or []
    ship_iter = raw_ships if isinstance(raw_ships, list) else [
        dict(v, id=k) if isinstance(v, dict) else {} for k, v in raw_ships.items()
    ]
    for info in ship_iter:
        if isinstance(info, dict) and info.get("id"):
            hid = str(info["id"])
            if hid not in seen_hulls:
                hull_choices.append((hid, info.get("name", hid)))
                seen_hulls.add(hid)

    return mod_names, comp_names, hull_choices


def load_game_catalog(
    assets_dir: Path,
    mod_dir: Path | None = None,
) -> tuple[
    dict[str, str],
    dict[str, list[str]],
    dict[int, str],
    dict[int, str],
    dict[str, dict[str, list[int]]],
    dict[int, dict[str, float]],
]:
    """Parse real module/component info straight from the game's assets/ folder.

    Returns (mod_names, mod_slots, comp_names, comp_types, mod_configs, comp_stats).
    If mod_dir (e.g. ObjectsInSpace/mods/oisbugfix) exists, its modules_*.txt
    override vanilla files so renamed IDs like mkxladrt/mkxladr2 resolve too.
    """
    mod_names: dict[str, str] = {}
    mod_slots: dict[str, list[str]] = {}
    comp_names: dict[int, str] = {}
    comp_types: dict[int, str] = {}
    mod_configs: dict[str, dict[str, list[int]]] = {}
    comp_stats: dict[int, dict[str, float]] = {}
    if not assets_dir.is_dir():
        return mod_names, mod_slots, comp_names, comp_types, mod_configs, comp_stats

    def _fval(blk: str, key: str, default: float) -> float:
        m = re.search(rf"(?im)^\s*{key}\s*=\s*(-?\d+(?:\.\d+)?)", blk)
        return float(m.group(1)) if m else default

    # 1) Components
    comp_file = assets_dir / "components.txt"
    if comp_file.is_file():
        text = comp_file.read_text(encoding="utf-8", errors="replace")
        for blk in re.findall(r"(?is)begin\s+component\s*(.*?)end\s+component", text):
            mi = re.search(r"(?im)^\s*id\s*=\s*(\d+)", blk)
            mn = re.search(r"(?im)^\s*name\s*=\s*(.+?)\s*$", blk)
            mm = re.search(r"(?im)^\s*manufacturer\s*=\s*(.+?)\s*$", blk)
            mc = re.search(r"(?im)^\s*classtype\s*=\s*(\S+)", blk)
            if not mi:
                continue
            cid = int(mi.group(1))
            nm = mn.group(1) if mn else f"Part {cid}"
            mfr = f" [{mm.group(1)}]" if mm else ""
            ct = mc.group(1).lower() if mc else ""
            comp_types[cid] = ct
            comp_names[cid] = f"{nm}{mfr}" + (f" ({ct})" if ct else "")
            comp_stats[cid] = {
                "eff": _fval(blk, "efficiencymodifier", 0.0),
                "em": _fval(blk, "emissionsmodifier", 0.0),
                "pwr": _fval(blk, "powermodifier", 0.0),
                "sturd": _fval(blk, "sturdiness", 0.0),
            }

    # 2) Component interfaces (slot counts + slot types per module id)
    if_slots: dict[str, list[str]] = {}
    if_file = assets_dir / "compinterfaces.txt"
    if if_file.is_file():
        text = if_file.read_text(encoding="utf-8", errors="replace")
        for blk in re.findall(r"(?is)begin\s+componentinterface\s*(.*?)end\s+componentinterface", text):
            mi = re.search(r"(?im)^\s*id\s*=\s*(\S+)", blk)
            if not mi:
                continue
            slots = [m.group(1).lower() for m in re.finditer(r"(?im)^\s*componentslot\s*=\s*([a-zA-Z0-9_]+)", blk)]
            if_slots[mi.group(1).lower()] = slots

    # 3) Modules (prefer mod_dir override if present)
    mod_files: dict[str, Path] = {p.name: p for p in sorted(assets_dir.glob("modules_*.txt"))}
    if mod_dir and mod_dir.is_dir():
        for p in sorted(mod_dir.glob("modules_*.txt")):
            mod_files[p.name] = p

    for mf in sorted(mod_files.values(), key=lambda p: p.name):
        text = mf.read_text(encoding="utf-8", errors="replace")
        for blk in re.findall(r"(?is)begin\s+module\s*(.*?)end\s+module", text):
            mi = re.search(r"(?im)^\s*id\s*=\s*(\S+)", blk)
            if not mi:
                continue
            mid = mi.group(1).lower()
            mn = re.search(r"(?im)^\s*name\s*=\s*(.+?)\s*$", blk)
            mm = re.search(r"(?im)^\s*manufacturer\s*=\s*(.+?)\s*$", blk)
            mt = re.search(r"(?im)^\s*type\s*=\s*(\S+)", blk)
            nm = mn.group(1) if mn else mid
            mfr = f" [{mm.group(1)}]" if mm else ""
            tp = f" ({mt.group(1)})" if mt else ""
            mod_names[mid] = f"{nm}{mfr}{tp}"

            cfgs: dict[str, list[int]] = {}
            for cm in re.finditer(r"(?im)^\s*configuration\s*=\s*([^,\s]+)\s*,(.+)$", blk):
                cname = cm.group(1).strip().lower()
                ids: list[int] = []
                for tok in cm.group(2).split(","):
                    tok = tok.strip()
                    if not tok:
                        continue
                    try:
                        ids.append(int(tok))
                    except ValueError:
                        ids.append(-1)
                if ids:
                    cfgs[cname] = ids
            if cfgs:
                mod_configs[mid] = cfgs

            if mid in if_slots:
                mod_slots[mid] = if_slots[mid]
            elif "new" in cfgs:
                mod_slots[mid] = [""] * len(cfgs["new"])
            elif cfgs:
                mod_slots[mid] = [""] * len(next(iter(cfgs.values())))

    # Friendly aliases for ois-patcher renamed LADAR IDs (always copy real slot types!)
    for alias, orig in (("mkxladrt", "mkxladarat"), ("mkxladr2", "mkxladara2")):
        if alias not in mod_names and orig in mod_names:
            mod_names[alias] = mod_names[orig]
        if (alias not in mod_slots or not any(mod_slots[alias])) and orig in if_slots:
            mod_slots[alias] = list(if_slots[orig])
        elif (alias not in mod_slots or not any(mod_slots[alias])) and orig in mod_slots:
            mod_slots[alias] = list(mod_slots[orig])
        if alias not in mod_configs and orig in mod_configs:
            mod_configs[alias] = mod_configs[orig]

    return mod_names, mod_slots, comp_names, comp_types, mod_configs, comp_stats


def pick_best_part_for_slot(
    slot_type: str,
    preset: str,
    comp_types: dict[int, str],
    comp_stats: dict[int, dict[str, float]],
) -> int:
    """Pick the best component ID for `slot_type` under `preset`."""
    candidates = [cid for cid, ct in comp_types.items() if ct == slot_type and cid in comp_stats]
    if not candidates:
        return -1
    if preset == "efficiency":
        return max(candidates, key=lambda c: (comp_stats[c]["eff"], comp_stats[c]["sturd"], -comp_stats[c]["em"], -comp_stats[c]["pwr"]))
    if preset == "stealth":
        return min(candidates, key=lambda c: (comp_stats[c]["em"], comp_stats[c]["pwr"], -comp_stats[c]["eff"]))
    if preset == "lowpower":
        return min(candidates, key=lambda c: (comp_stats[c]["pwr"], comp_stats[c]["em"], -comp_stats[c]["eff"]))
    if preset == "durability":
        return max(candidates, key=lambda c: (comp_stats[c]["sturd"], comp_stats[c]["eff"]))
    return candidates[0]


# ---------------------------------------------------------------------------
# Binary save parser & lossless writer (version 12 / 1.0.x)
# ---------------------------------------------------------------------------

class _Reader:
    def __init__(self, buf: bytes) -> None:
        self.buf = buf
        self.pos = 0

    def _need(self, n: int) -> None:
        if self.pos + n > len(self.buf):
            raise ValueError(f"Save file ended early at offset {self.pos} (needed {n} bytes).")

    def u8(self) -> int:
        self._need(1)
        v = self.buf[self.pos]
        self.pos += 1
        return v

    def u32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<I", self.buf, self.pos)[0]
        self.pos += 4
        return v

    def i32(self) -> int:
        self._need(4)
        v = struct.unpack_from("<i", self.buf, self.pos)[0]
        self.pos += 4
        return v

    def f32(self) -> float:
        self._need(4)
        v = struct.unpack_from("<f", self.buf, self.pos)[0]
        self.pos += 4
        return v

    def f64(self) -> float:
        self._need(8)
        v = struct.unpack_from("<d", self.buf, self.pos)[0]
        self.pos += 8
        return v

    def raw(self, n: int) -> bytes:
        self._need(n)
        b = self.buf[self.pos:self.pos + n]
        self.pos += n
        return b

    def cstr(self) -> str:
        n = self.u32()
        if n > 65536:
            raise ValueError(f"Unexpected string length {n} at offset {self.pos - 4}.")
        return self.raw(n).decode("utf-8", errors="replace")


class _Writer:
    def __init__(self) -> None:
        self.parts: list[bytes] = []

    def u8(self, v: int) -> None:
        self.parts.append(bytes([v & 0xFF]))

    def u32(self, v: int) -> None:
        self.parts.append(struct.pack("<I", v & 0xFFFFFFFF))

    def i32(self, v: int) -> None:
        self.parts.append(struct.pack("<i", v))

    def f32(self, v: float) -> None:
        self.parts.append(struct.pack("<f", float(v)))

    def f64(self, v: float) -> None:
        self.parts.append(struct.pack("<d", float(v)))

    def raw(self, b: bytes) -> None:
        self.parts.append(b)

    def cstr(self, s: str) -> None:
        b = s.encode("utf-8", errors="replace")
        self.u32(len(b))
        self.raw(b)

    def finish(self) -> bytes:
        return b"".join(self.parts)


@dataclass
class ModuleState:
    mod_id: str
    comps: list[list[Any]]  # 20 x [comp_id (int, -1=empty), health (float)]
    addons_raw: bytes       # 160 bytes preserved verbatim
    on: int
    count: int
    unk_i32_1: int
    unk_u8_1: int
    unk_u8_2: int
    setting: int
    tail_4: bytes


@dataclass
class SaveData:
    version: int
    game: str
    title: str
    meta: list[tuple[int, int, Any]]  # [(tag, type(0=u32,1=str), val), ...]
    end_header_val: int
    difficulty: int
    post_diff_u32: int
    post_diff_pad: bytes              # 3 bytes
    flags: list[str]
    classval: int
    ship_strings: list[str]           # 5 strings: [hull_id, ship_name, rego, ?, ?]
    ship_behav: int
    ship_x: float
    ship_y: float
    ship_sector: int
    ship_unk_u8: int
    ship_unk_u32: int
    ship_player: int
    hull: list[list[Any]]             # [[index, damage_float], ...]
    cargo_raw: list[tuple[str, int, int, int, int]] = field(default_factory=list)
    modules: list[ModuleState] = field(default_factory=list)
    tail: bytes = b""

    def get_meta(self, tag: int, default: Any = None) -> Any:
        for t, _typ, v in self.meta:
            if t == tag:
                return v
        return default

    def set_meta(self, tag: int, typ: int, val: Any) -> None:
        for i, (t, _old_typ, _v) in enumerate(self.meta):
            if t == tag:
                self.meta[i] = (tag, typ, val)
                return
        self.meta.append((tag, typ, val))


def parse_save(data: bytes) -> SaveData:
    r = _Reader(data)
    magic = r.u32()
    if magic != SAVE_MAGIC:
        raise ValueError(f"Not an Objects in Space save (magic {hex(magic)}, expected {hex(SAVE_MAGIC)}).")
    version = r.u32()
    if version != SAVE_VERSION:
        raise ValueError(f"Save version {version} is unsupported (only version 12 / 1.0.x).")
    game = r.cstr()
    title = r.cstr()

    meta: list[tuple[int, int, Any]] = []
    end_header_val = 0
    while True:
        tag = r.i32()
        typ = r.u8()
        val = r.u32() if typ == 0 else r.cstr()
        if tag == -9999:
            if not isinstance(val, int):
                raise ValueError("Save header terminator value must be an integer.")
            end_header_val = val
            break
        meta.append((tag, typ, val))

    difficulty = r.u32()
    post_diff_u32 = r.u32()
    post_diff_pad = r.raw(3)

    nf = r.u32()
    flags = [r.cstr() for _ in range(nf)]
    classval = r.u32()
    ship_strings = [r.cstr() for _ in range(5)]
    ship_behav = r.u32()
    ship_x = r.f64()
    ship_y = r.f64()
    ship_sector = r.u32()
    ship_unk_u8 = r.u8()
    ship_unk_u32 = r.u32()
    ship_player = r.u8()

    nh = r.u32()
    hull = [[r.u32(), r.f32()] for _ in range(nh)]

    nc = r.u32()
    cargo = [(r.cstr(), r.u32(), r.u32(), r.u32(), r.u32()) for _ in range(nc)]

    nm = r.u32()
    modules: list[ModuleState] = []
    for _ in range(nm):
        mod_id = r.cstr()
        comps: list[list[Any]] = []
        for _ in range(20):
            cid = r.u32()
            hp = r.f32()
            comps.append([-1 if cid == 0xFFFFFFFF else cid, hp])
        addons_raw = r.raw(160)
        on = r.u8()
        count = r.i32()
        unk_i32_1 = r.i32()
        unk_u8_1 = r.u8()
        unk_u8_2 = r.u8()
        setting = r.i32()
        tail_4 = r.raw(4)
        modules.append(ModuleState(mod_id, comps, addons_raw, on, count, unk_i32_1, unk_u8_1, unk_u8_2, setting, tail_4))

    tail = data[r.pos:]
    return SaveData(
        version=version,
        game=game,
        title=title,
        meta=meta,
        end_header_val=end_header_val,
        difficulty=difficulty,
        post_diff_u32=post_diff_u32,
        post_diff_pad=post_diff_pad,
        flags=flags,
        classval=classval,
        ship_strings=ship_strings,
        ship_behav=ship_behav,
        ship_x=ship_x,
        ship_y=ship_y,
        ship_sector=ship_sector,
        ship_unk_u8=ship_unk_u8,
        ship_unk_u32=ship_unk_u32,
        ship_player=ship_player,
        hull=hull,
        cargo_raw=cargo,
        modules=modules,
        tail=tail,
    )


def write_save(sv: SaveData) -> bytes:
    w = _Writer()
    w.u32(SAVE_MAGIC)
    w.u32(sv.version)
    w.cstr(sv.game)
    w.cstr(sv.title)
    for tag, typ, val in sv.meta:
        w.i32(tag)
        w.u8(typ)
        if typ == 0:
            w.u32(int(val))
        else:
            w.cstr(str(val))
    w.i32(-9999)
    w.u8(0)
    w.u32(sv.end_header_val)

    w.u32(sv.difficulty)
    w.u32(sv.post_diff_u32)
    w.raw(sv.post_diff_pad)

    w.u32(len(sv.flags))
    for f in sv.flags:
        w.cstr(f)

    w.u32(sv.classval)
    for s in sv.ship_strings:
        w.cstr(s)
    w.u32(sv.ship_behav)
    w.f64(sv.ship_x)
    w.f64(sv.ship_y)
    w.u32(sv.ship_sector)
    w.u8(sv.ship_unk_u8)
    w.u32(sv.ship_unk_u32)
    w.u8(sv.ship_player)

    w.u32(len(sv.hull))
    for idx, dmg in sv.hull:
        w.u32(int(idx))
        w.f32(float(dmg))

    w.u32(len(sv.cargo_raw))
    for cname, a, b, c, d in sv.cargo_raw:
        w.cstr(cname)
        w.u32(a)
        w.u32(b)
        w.u32(c)
        w.u32(d)

    w.u32(len(sv.modules))
    for m in sv.modules:
        w.cstr(m.mod_id)
        for cid, hp in m.comps:
            w.u32(0xFFFFFFFF if int(cid) < 0 else int(cid))
            w.f32(float(hp))
        w.raw(m.addons_raw)
        w.u8(m.on)
        w.i32(m.count)
        w.i32(m.unk_i32_1)
        w.u8(m.unk_u8_1)
        w.u8(m.unk_u8_2)
        w.i32(m.setting)
        w.raw(m.tail_4)

    w.raw(sv.tail)
    return w.finish()


# ---------------------------------------------------------------------------
# Tkinter GUI
# ---------------------------------------------------------------------------

def default_save_dir() -> Path:
    here = Path(__file__).resolve().parent
    candidates = [
        here.parent / "ObjectsInSpace" / "saves",
        Path.home() / ".local" / "share" / "Steam" / "steamapps" / "common" / "Objects in Space" / "ObjectsInSpace" / "saves",
        Path.home() / ".steam" / "steam" / "steamapps" / "common" / "Objects in Space" / "ObjectsInSpace" / "saves",
        Path(r"C:\Program Files (x86)\Steam\steamapps\common\Objects in Space\ObjectsInSpace\saves"),
        Path.home() / "Documents" / "Objects in Space" / "saves",
    ]
    for c in candidates:
        if c.is_dir():
            return c
    return Path.home()


def run_gui(initial_file: Path | None = None) -> int:
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk

    BG = "#0f141b"
    CARD = "#161d27"
    BORDER = "#2a3544"
    FG = "#e6edf3"
    MUTED = "#8b98a8"
    ACCENT = "#3fb6ff"

    class SaveEditorApp:
        def __init__(self, root: tk.Tk) -> None:
            self.root = root
            self.root.title("Objects in Space — Save Editor")
            self.root.geometry("1220x800")
            self.root.minsize(1020, 680)
            self.root.configure(bg=BG)

            self.save_path: Path | None = None
            self.sv: SaveData | None = None
            self.lab: dict[str, Any] = load_fitting_lab_data()
            self.mod_names, self.comp_names, self.hull_choices = build_lab_lookups(self.lab)
            self.mod_slots: dict[str, list[str]] = {}
            self.comp_types: dict[int, str] = {}
            self.mod_configs: dict[str, dict[str, list[int]]] = {}
            self.comp_stats: dict[int, dict[str, float]] = {}
            self._selected_mod_idx: int | None = None
            self._slot_widgets: list[tuple[tk.StringVar, tk.StringVar]] = []
            self._slot_labels: list[Any] = []
            self._slot_combos: list[Any] = []
            self._slot_row_widgets: list[tuple[Any, ...]] = []
            self._filtered_flags: list[str] = []
            self._all_game_flags: list[str] = []
            self._filtered_game_flags: list[str] = []

            self._style()
            self._build_ui()

            if initial_file and initial_file.is_file():
                self._load_path(initial_file)

        def _style(self) -> None:
            st = ttk.Style()
            try:
                st.theme_use("clam")
            except tk.TclError:
                pass
            st.configure(".", background=BG)
            st.configure("TFrame", background=BG)
            st.configure("Card.TFrame", background=CARD)
            st.configure("TLabel", background=BG, foreground=FG)
            st.configure("Card.TLabel", background=CARD, foreground=FG)
            st.configure("Muted.TLabel", background=CARD, foreground=MUTED)
            st.configure("Title.TLabel", background=BG, foreground=FG, font=("TkDefaultFont", 14, "bold"))
            st.configure("Sec.TLabel", background=CARD, foreground=ACCENT, font=("TkDefaultFont", 10, "bold"))
            st.configure("TButton", background="#1f2937", foreground=FG, bordercolor=BORDER, padding=(10, 4))
            st.map(
                "TButton",
                background=[("active", "#2b384a"), ("pressed", "#15202b"), ("disabled", "#141a22")],
                foreground=[("active", FG), ("pressed", FG), ("disabled", MUTED)],
            )
            st.configure("TEntry", fieldbackground="#0d1117", foreground=FG, insertcolor=FG, bordercolor=BORDER)
            st.configure("TNotebook", background=BG, borderwidth=0)
            st.configure("TNotebook.Tab", background=CARD, foreground=MUTED, padding=(14, 6))
            st.map("TNotebook.Tab", background=[("selected", ACCENT)], foreground=[("selected", "#000000")])
            st.configure(
                "TCombobox",
                fieldbackground="#0d1117",
                background="#1c2430",
                foreground=FG,
                arrowcolor=FG,
                bordercolor=BORDER,
                lightcolor=BORDER,
                darkcolor=BORDER,
            )
            st.map(
                "TCombobox",
                fieldbackground=[("readonly", "#0d1117"), ("active", "#0d1117")],
                foreground=[("readonly", FG), ("active", FG)],
                selectbackground=[("readonly", ACCENT)],
                selectforeground=[("readonly", "#000000")],
            )
            self.root.option_add("*TCombobox*Listbox.background", "#0d1117")
            self.root.option_add("*TCombobox*Listbox.foreground", FG)
            self.root.option_add("*TCombobox*Listbox.selectBackground", ACCENT)
            self.root.option_add("*TCombobox*Listbox.selectForeground", "#000000")

        def _build_ui(self) -> None:
            top = ttk.Frame(self.root, padding=(12, 10))
            top.pack(fill="x")
            ttk.Label(top, text="Save Editor", style="Title.TLabel").pack(side="left")
            ttk.Button(top, text="Open Fitting Lab", command=lambda: webbrowser.open(FITTING_LAB_URL)).pack(side="right", padx=3)
            ttk.Button(top, text="Sync Lab Data", command=self._sync_lab_data).pack(side="right", padx=3)
            ttk.Button(top, text="Save As…", command=self._save_as).pack(side="right", padx=3)
            ttk.Button(top, text="Save", command=self._save).pack(side="right", padx=3)
            ttk.Button(top, text="Open Save…", command=self._open_dialog).pack(side="right", padx=3)
            self.path_var = tk.StringVar(value="No save loaded")
            ttk.Label(top, textvariable=self.path_var, foreground=MUTED).pack(side="left", padx=14)

            nb = ttk.Notebook(self.root)
            nb.pack(fill="both", expand=True, padx=12, pady=(0, 8))

            self.tab_general = ttk.Frame(nb, padding=10)
            self.tab_modules = ttk.Frame(nb, padding=10)
            self.tab_flags = ttk.Frame(nb, padding=10)
            nb.add(self.tab_general, text="Ship, Money & Date")
            nb.add(self.tab_modules, text="Modules & Parts")
            nb.add(self.tab_flags, text="Flags, Contracts & Alerts")

            self._build_general_tab()
            self._build_modules_tab()
            self._build_flags_tab()

            self.status_var = tk.StringVar(
                value="Fitting Lab data: loaded" if self.lab else "Fitting Lab data: not cached yet (click Sync Lab Data)"
            )
            bar = ttk.Frame(self.root, padding=(12, 4))
            bar.pack(fill="x")
            ttk.Label(bar, textvariable=self.status_var, foreground=MUTED).pack(side="left")

        def _entry(self, parent: Any, var: tk.Variable, width: int = 28) -> tk.Entry:
            return tk.Entry(
                parent,
                textvariable=var,
                width=width,
                bg="#0d1117",
                fg=FG,
                insertbackground=FG,
                relief="flat",
                highlightthickness=1,
                highlightbackground=BORDER,
            )

        def _build_general_tab(self) -> None:
            card = ttk.Frame(self.tab_general, style="Card.TFrame", padding=16)
            card.pack(fill="x")

            self.v_pilot = tk.StringVar()
            self.v_ship_name = tk.StringVar()
            self.v_hull = tk.StringVar()
            self.v_credits = tk.StringVar()
            self.v_date = tk.StringVar()
            self.v_station = tk.StringVar()
            self.v_diff = tk.StringVar()
            self.v_sector = tk.StringVar()

            rows = [
                ("Pilot Name:", self.v_pilot),
                ("Ship Name:", self.v_ship_name),
                ("Credits (Cr):", self.v_credits),
                ("In-Game Date (YY-MM-DD H:MM):", self.v_date),
                ("Docked Station Rego:", self.v_station),
                ("Difficulty (0-2):", self.v_diff),
                ("Sector ID:", self.v_sector),
            ]
            for r, (label, var) in enumerate(rows):
                ttk.Label(card, text=label, style="Card.TLabel").grid(row=r, column=0, sticky="w", pady=5, padx=(0, 12))
                self._entry(card, var, 34).grid(row=r, column=1, sticky="w", ipady=3, pady=5)

            # Hull selector (3 starter hulls + any from ois-fitting-lab)
            ttk.Label(card, text="Ship Hull:", style="Card.TLabel").grid(row=len(rows), column=0, sticky="w", pady=5, padx=(0, 12))
            self.hull_combo = ttk.Combobox(
                card,
                textvariable=self.v_hull,
                values=[f"{hid} — {hname}" for hid, hname in self.hull_choices],
                width=42,
            )
            self.hull_combo.grid(row=len(rows), column=1, sticky="w", pady=5)

            # Hull damage readout + quick repair
            dmg_card = ttk.Frame(self.tab_general, style="Card.TFrame", padding=16)
            dmg_card.pack(fill="x", pady=(10, 0))
            ttk.Label(dmg_card, text="Hull Integrity & Quick Actions", style="Sec.TLabel").pack(anchor="w", pady=(0, 6))
            self.hull_dmg_var = tk.StringVar(value="Load a save to inspect hull damage.")
            ttk.Label(dmg_card, textvariable=self.hull_dmg_var, style="Card.TLabel").pack(anchor="w", pady=(0, 8))
            btn_row = tk.Frame(dmg_card, bg=CARD)
            btn_row.pack(anchor="w")
            ttk.Button(btn_row, text="Repair All Hull Sections", command=self._repair_hull).pack(side="left", padx=(0, 8))
            ttk.Button(btn_row, text="Repair All Parts (100%)", command=self._repair_all_parts).pack(side="left", padx=(0, 8))
            ttk.Button(btn_row, text="Set Credits = 1,000,000", command=lambda: self.v_credits.set("1000000")).pack(side="left")

        def _build_modules_tab(self) -> None:
            wrap = ttk.Frame(self.tab_modules)
            wrap.pack(fill="both", expand=True)
            wrap.columnconfigure(0, weight=1)
            wrap.columnconfigure(1, weight=2)
            wrap.rowconfigure(0, weight=1)

            left = ttk.Frame(wrap, style="Card.TFrame", padding=10)
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            ttk.Label(left, text="Installed Modules", style="Sec.TLabel").pack(anchor="w", pady=(0, 6))
            self.mod_list = tk.Listbox(
                left, bg="#0d1117", fg=FG, selectbackground=ACCENT, selectforeground="#000000",
                relief="flat", highlightthickness=1, highlightbackground=BORDER,
            )
            self.mod_list.pack(fill="both", expand=True)
            self.mod_list.bind("<<ListboxSelect>>", lambda _e: self._on_mod_select())

            right = ttk.Frame(wrap, style="Card.TFrame", padding=10)
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            hdr = tk.Frame(right, bg=CARD)
            hdr.pack(fill="x", pady=(0, 6))
            self.mod_hdr_var = tk.StringVar(value="Select a module on the left")
            ttk.Label(hdr, textvariable=self.mod_hdr_var, style="Sec.TLabel").pack(side="left")
            ttk.Button(hdr, text="Repair Module Parts", command=self._repair_selected_mod).pack(side="right")
            ttk.Button(hdr, text="Apply Slot Edits", command=self._apply_slot_edits).pack(side="right", padx=6)

            preset_bar = tk.Frame(right, bg=CARD)
            preset_bar.pack(fill="x", pady=(0, 4))
            ttk.Label(preset_bar, text="Auto-Fit:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
            for lbl, key in (
                ("Max Efficiency", "efficiency"),
                ("Quiet / Stealth", "stealth"),
                ("Low Power", "lowpower"),
                ("Max Durability", "durability"),
                ("Stock (New)", "new"),
            ):
                ttk.Button(
                    preset_bar,
                    text=lbl,
                    command=lambda k=key: self._apply_preset(k),
                ).pack(side="left", padx=2)
            scope_bar = tk.Frame(right, bg=CARD)
            scope_bar.pack(fill="x", pady=(0, 6))
            self.preset_all_var = tk.BooleanVar(value=False)
            tk.Checkbutton(
                scope_bar,
                text="Apply Auto-Fit to all modules",
                variable=self.preset_all_var,
                bg=CARD,
                fg=FG,
                selectcolor="#0d1117",
                activebackground=CARD,
                activeforeground=FG,
                highlightthickness=0,
            ).pack(side="left")

            canvas = tk.Canvas(right, bg=CARD, highlightthickness=0)
            sb = ttk.Scrollbar(right, orient="vertical", command=canvas.yview)
            self.slots_frame = tk.Frame(canvas, bg=CARD)
            self.slots_frame.bind("<Configure>", lambda _e: canvas.configure(scrollregion=canvas.bbox("all")))
            canvas.create_window((0, 0), window=self.slots_frame, anchor="nw")
            canvas.configure(yscrollcommand=sb.set)
            canvas.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")

            comp_values = ["-1 — (empty)"] + [f"{cid} — {self.comp_names.get(cid, f'Part {cid}')}" for cid in sorted(self.comp_names)]
            if len(comp_values) == 1:
                comp_values += [f"{cid} — Part {cid}" for cid in range(0, 120)]
            self._comp_values = comp_values

            for i in range(20):
                lbl = ttk.Label(self.slots_frame, text=f"Slot {i:02d}:", style="Muted.TLabel", width=22)
                lbl.grid(row=i, column=0, sticky="w", padx=(0, 6), pady=2)
                cvar = tk.StringVar(value="-1 — (empty)")
                hvar = tk.StringVar(value="100.0")
                cb = ttk.Combobox(self.slots_frame, textvariable=cvar, values=comp_values, width=42)
                cb.grid(row=i, column=1, sticky="w", padx=(0, 8), pady=2)
                ent = self._entry(self.slots_frame, hvar, 7)
                ent.grid(row=i, column=2, sticky="w", pady=2)
                pct = ttk.Label(self.slots_frame, text="%", style="Muted.TLabel")
                pct.grid(row=i, column=3, sticky="w", padx=(2, 0))
                self._slot_labels.append(lbl)
                self._slot_combos.append(cb)
                self._slot_row_widgets.append((lbl, cb, ent, pct))
                self._slot_widgets.append((cvar, hvar))

        def _build_flags_tab(self) -> None:
            top = ttk.Frame(self.tab_flags, style="Card.TFrame", padding=10)
            top.pack(fill="x", pady=(0, 8))
            ttk.Label(top, text="Filter:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
            self.flag_filter_var = tk.StringVar(value="")
            fe = self._entry(top, self.flag_filter_var, 26)
            fe.pack(side="left", ipady=2, padx=(0, 8))
            self.flag_filter_var.trace_add("write", lambda *_a: self._refresh_flags())
            for lbl, pat in (
                ("All", ""),
                ("Modules", "has_module_"),
                ("Parts", "has_component_"),
                ("Hacking", "failed_hacking_"),
            ):
                ttk.Button(top, text=lbl, command=lambda p=pat: self.flag_filter_var.set(p)).pack(side="left", padx=2)
            ttk.Button(top, text="Clear failed_hacking_*", command=self._clear_hack_flags).pack(side="right", padx=(4, 0))
            ttk.Button(top, text="Check Broken Flags", command=self._check_broken_flags).pack(side="right", padx=4)
            ttk.Button(top, text="Scan Game Flags", command=self._scan_game_flags_clicked).pack(side="right", padx=4)

            split = ttk.Frame(self.tab_flags)
            split.pack(fill="both", expand=True)
            split.columnconfigure(0, weight=1)
            split.columnconfigure(1, weight=1)
            split.rowconfigure(0, weight=1)

            left = ttk.Frame(split, style="Card.TFrame", padding=10)
            left.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
            ttk.Label(left, text="Flags in Save", style="Sec.TLabel").pack(anchor="w", pady=(0, 6))
            lf_inner = tk.Frame(left, bg=CARD)
            lf_inner.pack(fill="both", expand=True)
            self.flag_list = tk.Listbox(
                lf_inner, bg="#0d1117", fg=FG, selectbackground=ACCENT, selectforeground="#000000",
                relief="flat", highlightthickness=1, highlightbackground=BORDER,
            )
            self.flag_list.pack(side="left", fill="both", expand=True)
            fsb = ttk.Scrollbar(lf_inner, orient="vertical", command=self.flag_list.yview)
            fsb.pack(side="right", fill="y")
            self.flag_list.configure(yscrollcommand=fsb.set)
            left_btns = tk.Frame(left, bg=CARD)
            left_btns.pack(fill="x", pady=(8, 0))
            self.new_flag_var = tk.StringVar()
            self._entry(left_btns, self.new_flag_var, 26).pack(side="left", ipady=3, padx=(0, 6))
            ttk.Button(left_btns, text="Add", command=self._add_flag).pack(side="left", padx=2)
            ttk.Button(left_btns, text="Remove", command=self._remove_flag).pack(side="left", padx=2)

            right = ttk.Frame(split, style="Card.TFrame", padding=10)
            right.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
            self.game_flags_hdr = tk.StringVar(value="All Game Flags (click Scan Game Flags)")
            ttk.Label(right, textvariable=self.game_flags_hdr, style="Sec.TLabel").pack(anchor="w", pady=(0, 6))
            gf_filter_row = tk.Frame(right, bg=CARD)
            gf_filter_row.pack(fill="x", pady=(0, 6))
            ttk.Label(gf_filter_row, text="Search:", style="Muted.TLabel").pack(side="left", padx=(0, 6))
            self.game_flag_filter_var = tk.StringVar(value="")
            self._entry(gf_filter_row, self.game_flag_filter_var, 28).pack(side="left", fill="x", expand=True, ipady=2)
            self.game_flag_filter_var.trace_add("write", lambda *_a: self._refresh_game_flags())

            rf_inner = tk.Frame(right, bg=CARD)
            rf_inner.pack(fill="both", expand=True)
            self.game_flag_list = tk.Listbox(
                rf_inner, bg="#0d1117", fg=FG, selectbackground=ACCENT, selectforeground="#000000",
                relief="flat", highlightthickness=1, highlightbackground=BORDER,
            )
            self.game_flag_list.pack(side="left", fill="both", expand=True)
            self.game_flag_list.bind("<Double-Button-1>", lambda _e: self._add_selected_game_flag())
            gfsb = ttk.Scrollbar(rf_inner, orient="vertical", command=self.game_flag_list.yview)
            gfsb.pack(side="right", fill="y")
            self.game_flag_list.configure(yscrollcommand=gfsb.set)
            right_btns = tk.Frame(right, bg=CARD)
            right_btns.pack(fill="x", pady=(8, 0))
            ttk.Button(right_btns, text="Set Selected Flag in Save", command=self._add_selected_game_flag).pack(side="left")
            ttk.Label(right_btns, text="Double-click a flag to add", style="Muted.TLabel").pack(side="right")

            note_bar = ttk.Frame(self.tab_flags, style="Card.TFrame", padding=(10, 6))
            note_bar.pack(fill="x", pady=(8, 0))
            ttk.Label(
                note_bar,
                text="Live world/contract/belligerent binary records sit in the trailing section (preserved verbatim for safety).",
                style="Muted.TLabel",
            ).pack(anchor="w")

        # --- Actions ---

        def _sync_lab_data(self) -> None:
            self.status_var.set("Downloading data.json from Voidless7125/ois-fitting-lab…")

            def worker() -> None:
                try:
                    data = fetch_fitting_lab_data()
                except Exception as exc:
                    msg = str(exc)
                    self.root.after(0, lambda m=msg: self.status_var.set(f"Sync failed: {m}"))
                    return
                self.root.after(0, lambda d=data: self._on_lab_synced(d))

            threading.Thread(target=worker, daemon=True).start()

        def _on_lab_synced(self, data: dict[str, Any]) -> None:
            self.lab = data
            self.mod_names, self.comp_names, self.hull_choices = build_lab_lookups(data)
            self.hull_combo.configure(values=[f"{hid} — {hname}" for hid, hname in self.hull_choices])
            self._comp_values = ["-1 — (empty)"] + [
                f"{cid} — {self.comp_names[cid]}" for cid in sorted(self.comp_names)
            ]
            for cb in self._slot_combos:
                cb.configure(values=self._comp_values)
            self._refresh_modules()
            self.status_var.set(
                f"Synced Fitting Lab data: {len(self.mod_names)} modules, {len(self.comp_names)} parts."
            )

        def _open_dialog(self) -> None:
            p = filedialog.askopenfilename(
                title="Open Objects in Space save",
                initialdir=str(default_save_dir()),
                filetypes=[("OiS Save Files", "*.sav"), ("All files", "*.*")],
            )
            if p:
                self._load_path(Path(p))

        def _load_path(self, path: Path) -> None:
            try:
                sv = parse_save(path.read_bytes())
            except Exception as exc:
                messagebox.showerror("Could not open save", str(exc))
                return
            self.save_path = path
            self.sv = sv
            self.path_var.set(path.name)
            self.v_pilot.set(str(sv.get_meta(1001, "")))
            self.v_ship_name.set(str(sv.get_meta(1003, sv.ship_strings[1])))
            self.v_credits.set(str(sv.classval))
            self.v_date.set(str(sv.get_meta(1007, "")))
            self.v_station.set(str(sv.get_meta(1009, "")))
            self.v_diff.set(str(sv.difficulty))
            self.v_sector.set(str(sv.ship_sector))
            hull_id = str(sv.get_meta(1004, sv.ship_strings[0]))
            match = next((f"{h} — {n}" for h, n in self.hull_choices if h == hull_id), hull_id)
            self.v_hull.set(match)
            self._refresh_hull_label()
            self._load_game_catalog()
            self._refresh_modules()
            self._refresh_flags()
            if not self._all_game_flags:
                self._auto_scan_game_flags()
            self.status_var.set(f"Loaded {path.name} ({len(sv.modules)} modules, {len(sv.flags)} flags, {len(self.comp_names)} parts).")

        def _collect_general(self) -> None:
            if not self.sv:
                return
            sv = self.sv
            sv.set_meta(1001, 1, self.v_pilot.get().strip())
            sv.title = self.v_pilot.get().strip() or sv.title
            sname = self.v_ship_name.get().strip()
            sv.set_meta(1003, 1, sname)
            sv.ship_strings[1] = sname
            hull_id = self.v_hull.get().split(" — ", 1)[0].strip()
            if hull_id:
                sv.set_meta(1004, 1, hull_id)
                sv.ship_strings[0] = hull_id
            credits = max(0, int(self.v_credits.get().strip() or "0"))
            sv.set_meta(1002, 0, credits)   # load-menu preview
            sv.classval = credits           # actual live credits loaded into memory
            sv.set_meta(1007, 1, self.v_date.get().strip())
            sv.set_meta(1009, 1, self.v_station.get().strip())
            sv.difficulty = max(0, int(self.v_diff.get().strip() or "0"))
            sv.ship_sector = max(0, int(self.v_sector.get().strip() or "0"))

        def _refresh_hull_label(self) -> None:
            if not self.sv:
                return
            parts = []
            for idx, dmg in self.sv.hull:
                nm = HULL_SECTION_NAMES[idx] if idx < len(HULL_SECTION_NAMES) else f"#{idx}"
                parts.append(f"{nm}: {dmg:.1f} dmg")
            self.hull_dmg_var.set("  |  ".join(parts) if parts else "No hull damage recorded.")

        def _repair_hull(self) -> None:
            if not self.sv:
                return
            for entry in self.sv.hull:
                entry[1] = 0.0
            self._refresh_hull_label()
            self.status_var.set("All hull sections repaired.")

        def _repair_all_parts(self) -> None:
            if not self.sv:
                return
            for m in self.sv.modules:
                for pair in m.comps:
                    if pair[0] >= 0:
                        pair[1] = 100.0
            self._on_mod_select()
            self.status_var.set("All installed components repaired to 100%.")

        def _load_game_catalog(self) -> None:
            assets = self._guess_assets_dir()
            if not assets:
                return
            mod_dir = assets.parent / "ObjectsInSpace" / "mods" / "oisbugfix"
            mnames, mslots, cnames, ctypes, mcfgs, cstats = load_game_catalog(assets, mod_dir if mod_dir.is_dir() else None)
            if mnames:
                self.mod_names.update(mnames)
            if mslots:
                self.mod_slots = mslots
            if cnames:
                self.comp_names.update(cnames)
            if ctypes:
                self.comp_types = ctypes
            if mcfgs:
                self.mod_configs = mcfgs
            if cstats:
                self.comp_stats = cstats
            self._comp_values = ["-1 — (empty)"] + [
                f"{cid} — {self.comp_names[cid]}" for cid in sorted(self.comp_names)
            ]

        def _apply_preset(self, preset: str) -> None:
            if not self.sv:
                return
            if self.preset_all_var.get():
                targets = list(range(len(self.sv.modules)))
            elif self._selected_mod_idx is not None:
                targets = [self._selected_mod_idx]
            else:
                self.status_var.set("Select a module first (or check 'All modules').")
                return

            updated = 0
            for idx in targets:
                m = self.sv.modules[idx]
                mid = m.mod_id.lower()
                slots = self.mod_slots.get(mid, [])
                if preset == "new":
                    cfg = self.mod_configs.get(mid, {}).get("new")
                    if not cfg:
                        continue
                    for i in range(20):
                        cid = cfg[i] if i < len(cfg) else -1
                        m.comps[i] = [cid, 100.0 if cid >= 0 else 0.0]
                    updated += 1
                else:
                    if not slots or not self.comp_stats:
                        continue
                    for i in range(20):
                        if i < len(slots) and slots[i]:
                            cid = pick_best_part_for_slot(slots[i], preset, self.comp_types, self.comp_stats)
                            m.comps[i] = [cid, 100.0 if cid >= 0 else 0.0]
                        else:
                            m.comps[i] = [-1, 0.0]
                    updated += 1

            self._on_mod_select()
            nice = {
                "efficiency": "Max Efficiency",
                "stealth": "Quiet / Stealth",
                "lowpower": "Low Power",
                "durability": "Max Durability",
                "new": "Stock (New)",
            }.get(preset, preset)
            self.status_var.set(f"Applied '{nice}' preset to {updated} module(s) (click Save to write).")

        def _refresh_modules(self) -> None:
            self.mod_list.delete(0, "end")
            if not self.sv:
                return
            for m in self.sv.modules:
                label = self.mod_names.get(m.mod_id.lower(), m.mod_id)
                slot_n = len(self.mod_slots.get(m.mod_id.lower(), []))
                slot_tag = f" ({slot_n} slots)" if slot_n else ""
                self.mod_list.insert("end", f"{label}{slot_tag}  [{'ON' if m.on else 'OFF'}]")

        def _on_mod_select(self) -> None:
            if not self.sv:
                return
            sel = self.mod_list.curselection()
            if not sel:
                return
            idx = sel[0]
            self._selected_mod_idx = idx
            m = self.sv.modules[idx]
            mid = m.mod_id.lower()
            slot_types = self.mod_slots.get(mid, [])
            # Show exact slot count if known; otherwise show up to last populated slot (min 1)
            if slot_types:
                visible_count = len(slot_types)
            else:
                last_used = max((i for i, (cid, _hp) in enumerate(m.comps) if cid >= 0), default=0)
                visible_count = min(20, max(last_used + 1, 1))

            hdr_name = self.mod_names.get(mid, m.mod_id)
            self.mod_hdr_var.set(f"{hdr_name} — {visible_count} slot(s)")
            for i, (cvar, hvar) in enumerate(self._slot_widgets):
                lbl, cb, ent, pct = self._slot_row_widgets[i]
                if i < visible_count:
                    stype = slot_types[i] if i < len(slot_types) else ""
                    lbl.configure(text=f"Slot {i:02d} ({stype}):" if stype else f"Slot {i:02d}:")
                    if stype and self.comp_types:
                        opts = ["-1 — (empty)"] + [
                            f"{cid} — {self.comp_names[cid]}"
                            for cid in sorted(self.comp_names)
                            if self.comp_types.get(cid) == stype
                        ]
                        cur_cid = m.comps[i][0]
                        if cur_cid >= 0 and self.comp_types.get(cur_cid) != stype:
                            opts.append(f"{cur_cid} — {self.comp_names.get(cur_cid, f'Part {cur_cid}')}")
                        cb.configure(values=opts)
                    else:
                        cb.configure(values=self._comp_values)
                    cid, hp = m.comps[i]
                    if cid < 0:
                        cvar.set("-1 — (empty)")
                        hvar.set("0.0")
                    else:
                        cvar.set(f"{cid} — {self.comp_names.get(cid, f'Part {cid}')}")
                        hvar.set(f"{hp:.1f}")
                    lbl.grid()
                    cb.grid()
                    ent.grid()
                    pct.grid()
                else:
                    lbl.grid_remove()
                    cb.grid_remove()
                    ent.grid_remove()
                    pct.grid_remove()

        def _apply_slot_edits(self) -> None:
            if not self.sv or self._selected_mod_idx is None:
                return
            m = self.sv.modules[self._selected_mod_idx]
            for i, (cvar, hvar) in enumerate(self._slot_widgets):
                cid_str = cvar.get().split(" — ", 1)[0].strip()
                try:
                    cid = int(cid_str)
                except ValueError:
                    cid = -1
                try:
                    hp = max(0.0, min(100.0, float(hvar.get().strip() or "0")))
                except ValueError:
                    hp = 100.0
                m.comps[i] = [cid, hp]
            self.status_var.set(f"Updated slots on {m.mod_id}.")

        def _repair_selected_mod(self) -> None:
            if not self.sv or self._selected_mod_idx is None:
                return
            m = self.sv.modules[self._selected_mod_idx]
            for pair in m.comps:
                if pair[0] >= 0:
                    pair[1] = 100.0
            self._on_mod_select()
            self.status_var.set(f"Repaired all parts on {m.mod_id}.")

        def _refresh_flags(self) -> None:
            self.flag_list.delete(0, "end")
            if not self.sv:
                self._filtered_flags = []
                return
            q = self.flag_filter_var.get().strip().lower()
            self._filtered_flags = [f for f in self.sv.flags if not q or q in f.lower()]
            for f in self._filtered_flags:
                self.flag_list.insert("end", f)

        def _add_flag(self) -> None:
            if not self.sv:
                return
            name = self.new_flag_var.get().strip()
            if not name:
                return
            if name not in self.sv.flags:
                self.sv.flags.append(name)
                self._refresh_flags()
                self.status_var.set(f"Added flag '{name}'.")
            self.new_flag_var.set("")

        def _remove_flag(self) -> None:
            if not self.sv:
                return
            sel = self.flag_list.curselection()
            if not sel:
                return
            name = self._filtered_flags[sel[0]]
            self.sv.flags = [f for f in self.sv.flags if f != name]
            self._refresh_flags()
            self.status_var.set(f"Removed flag '{name}'.")

        def _clear_hack_flags(self) -> None:
            if not self.sv:
                return
            before = len(self.sv.flags)
            self.sv.flags = [f for f in self.sv.flags if not f.startswith("failed_hacking_")]
            removed = before - len(self.sv.flags)
            self._refresh_flags()
            self.status_var.set(f"Cleared {removed} failed_hacking_* flag(s).")

        def _guess_assets_dir(self) -> Path | None:
            here = Path(__file__).resolve().parent
            candidates = [here.parent / "assets"]
            if self.save_path:
                candidates += [
                    self.save_path.parent.parent / "assets",
                    self.save_path.parent.parent.parent / "assets",
                ]
            for c in candidates:
                if c.is_dir():
                    return c
            return None

        def _auto_scan_game_flags(self) -> None:
            assets = self._guess_assets_dir()
            if not assets:
                return
            self._all_game_flags = scan_game_flags(assets)
            self.game_flags_hdr.set(f"All Game Flags ({len(self._all_game_flags)})")
            self._refresh_game_flags()

        def _scan_game_flags_clicked(self) -> None:
            assets = self._guess_assets_dir()
            if not assets:
                picked = filedialog.askdirectory(title="Select game assets/ folder")
                if not picked:
                    return
                assets = Path(picked)
            self._all_game_flags = scan_game_flags(assets)
            self.game_flags_hdr.set(f"All Game Flags ({len(self._all_game_flags)})")
            self._refresh_game_flags()
            self.status_var.set(f"Scanned {len(self._all_game_flags)} unique flags from {assets}.")

        def _refresh_game_flags(self) -> None:
            if not hasattr(self, "game_flag_list"):
                return
            self.game_flag_list.delete(0, "end")
            q = self.game_flag_filter_var.get().strip().lower()
            self._filtered_game_flags = [f for f in self._all_game_flags if not q or q in f]
            for f in self._filtered_game_flags[:500]:
                self.game_flag_list.insert("end", f)

        def _add_selected_game_flag(self) -> None:
            if not self.sv:
                return
            sel = self.game_flag_list.curselection()
            if not sel:
                return
            name = self._filtered_game_flags[sel[0]]
            if name not in self.sv.flags:
                self.sv.flags.append(name)
                self._refresh_flags()
                self.status_var.set(f"Set flag '{name}'.")
            else:
                self.status_var.set(f"Flag '{name}' is already in save.")

        def _check_broken_flags(self) -> None:
            if not self.sv:
                return
            if not self._all_game_flags:
                self._auto_scan_game_flags()
            known = set(self._all_game_flags)
            missing, unknown = find_broken_flags(self.sv.flags, known)
            if not missing and not unknown:
                messagebox.showinfo("Flag Check", "No broken or out-of-order mission flags found!")
                return

            lines: list[str] = []
            if missing:
                lines.append("Missing prerequisite flags:")
                for cur, need in missing[:30]:
                    lines.append(f"  • '{cur}' is set without '{need}'")
            if unknown:
                if lines:
                    lines.append("")
                lines.append("Flags not found in game assets:")
                for u in unknown[:30]:
                    lines.append(f"  • {u}")

            if missing:
                msg = "\n".join(lines) + "\n\nAdd the missing prerequisite flags now?"
                if messagebox.askyesno("Broken / Out-of-Order Flags", msg):
                    added = 0
                    for _cur, need in missing:
                        if need not in self.sv.flags:
                            self.sv.flags.append(need)
                            added += 1
                    self._refresh_flags()
                    self.status_var.set(f"Added {added} missing prerequisite flag(s).")
            else:
                messagebox.showinfo("Flag Check", "\n".join(lines))

        def _save_to(self, target: Path) -> None:
            if not self.sv:
                return
            try:
                self._collect_general()
                self._apply_slot_edits()
                out = write_save(self.sv)
            except Exception as exc:
                messagebox.showerror("Save failed", str(exc))
                return
            if target.is_file():
                bak = target.with_suffix(target.suffix + ".bak")
                if not bak.is_file():
                    shutil.copy2(target, bak)
            target.write_bytes(out)
            self.save_path = target
            self.path_var.set(target.name)
            self.status_var.set(f"Saved {target.name} ({len(out)} bytes).")

        def _save(self) -> None:
            if not self.sv:
                return
            if not self.save_path:
                self._save_as()
                return
            self._save_to(self.save_path)

        def _save_as(self) -> None:
            if not self.sv:
                return
            p = filedialog.asksaveasfilename(
                title="Save Objects in Space file",
                initialdir=str(self.save_path.parent if self.save_path else default_save_dir()),
                defaultextension=".sav",
                filetypes=[("OiS Save Files", "*.sav"), ("All files", "*.*")],
            )
            if p:
                self._save_to(Path(p))

    root = tk.Tk()
    SaveEditorApp(root)
    root.mainloop()
    return 0


if __name__ == "__main__":
    import sys
    arg = Path(sys.argv[1]) if len(sys.argv) > 1 else None
    raise SystemExit(run_gui(arg))
