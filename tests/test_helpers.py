import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import apply_data_fixes
import dll_update
import ois_patcher


ROOT = Path(__file__).resolve().parents[1]


class ManifestTests(unittest.TestCase):
    def test_parse_manifest_keeps_safe_valid_entries(self):
        digest = "a" * 64
        text = f"""# Version=1.2
game {digest.upper()} library.dll
tool {digest} Original/stock.dll
game {digest} nested/library.dll
game nope bad.dll
tool {digest} ../outside.dll
"""

        self.assertEqual(
            dll_update.parse_manifest(text),
            [
                ("game", digest, "library.dll"),
                ("tool", digest, "Original/stock.dll"),
            ],
        )

    def test_package_hash_checks_and_original_verification(self):
        game_bytes = b"updated library"
        original_bytes = b"stock library"
        game_hash = hashlib.sha256(game_bytes).hexdigest()
        original_hash = hashlib.sha256(original_bytes).hexdigest()

        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "library.dll").write_bytes(game_bytes)
            (root / "Original").mkdir()
            original_path = root / "Original" / "library.dll"
            original_path.write_bytes(original_bytes)
            (root / "manifest.txt").write_text(
                f"# Version=1.2\ngame {game_hash} library.dll\n"
                f"tool {original_hash} Original/library.dll\n",
                encoding="utf-8",
            )

            package = dll_update.load_package(root)
            self.assertIsNotNone(package)
            if package is None:
                self.fail("expected a package with a valid manifest")
            self.assertEqual(dll_update.check_package(package), ([], []))
            self.assertEqual(package.original("library.dll"), original_path)

            game_path = root / "library.dll"
            game_path.write_bytes(b"tampered")
            self.assertEqual(
                dll_update.check_package(package),
                ([], ["library.dll"]),
            )
            game_path.unlink()
            self.assertEqual(
                dll_update.check_package(package),
                (["library.dll"], []),
            )

            original_path.write_bytes(b"tampered")
            self.assertIsNone(package.original("library.dll"))

    def test_load_package_requires_a_valid_game_entry(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            root = Path(temp_dir)
            (root / "manifest.txt").write_text(
                f"tool {'a' * 64} helper.dll\n",
                encoding="utf-8",
            )

            self.assertIsNone(dll_update.load_package(root))


class DataFixTests(unittest.TestCase):
    def test_line_fixes_apply_only_when_occurrence_count_matches(self):
        fixes = [(2, "old line", "new line")]

        self.assertEqual(
            apply_data_fixes._apply_line_fixes(
                "old line\nold line\n", fixes
            ),
            "new line\nnew line\n",
        )
        self.assertIsNone(
            apply_data_fixes._apply_line_fixes("old line\n", fixes)
        )
        self.assertIsNone(
            apply_data_fixes._apply_line_fixes(
                "old line\nold line\n",
                [(1, "old line", "new line")],
            )
        )

    def test_power_supply_modules_drop_lowpoweruse_config(self):
        for filename in ("modules_batteries.txt", "modules_solar.txt", "modules_generators.txt"):
            entries = [e for e in apply_data_fixes.FIXES[filename] if "configuration=lowpoweruse," in e[1]]
            self.assertTrue(entries)
            for count, _old_line, new_line in entries:
                self.assertEqual(count, 1)
                self.assertEqual(new_line, "")

    def test_navcom_boost_configs_use_ak_xta_40(self):
        entries = apply_data_fixes.FIXES["modules_navcom.txt"]
        self.assertTrue(entries)
        for _count, old_line, new_line in entries:
            self.assertTrue(old_line.startswith("configuration=boost,"))
            self.assertTrue(new_line.startswith("configuration=boost,"))
            self.assertNotIn(",60,", new_line)
            self.assertNotIn(",61,", new_line)
            self.assertNotIn(",62,", new_line)
            self.assertIn(",63", new_line)

    def test_kijd10_boost_and_defence_configs_are_populated(self):
        entries = apply_data_fixes.FIXES["modules_jumpdrive.txt"]
        self.assertEqual(len(entries), 2)
        _c1, old_boost, new_boost = entries[0]
        self.assertIn(",-1,13,-1,", old_boost)
        self.assertEqual(new_boost, "configuration=boost,91,13,13,13,13,52,52,52,52,-1\n")
        _c2, old_def, new_def = entries[1]
        self.assertIn(",-1,", old_def)
        self.assertNotIn("-1", new_def)
        self.assertTrue(new_def.endswith(",73\n"))

    def test_two_sisters_moved_clear_of_sector_box(self):
        entries = apply_data_fixes.FIXES["galaxy.txt"]
        self.assertEqual(entries, [(1, "    locationx=+320\n    locationy=+100\n", "    locationx=+320\n    locationy=+130\n")])

    def test_add_missing_module_emails_populates_purchasable_modules(self):
        assets_dir = ROOT.parent / "assets"
        if not assets_dir.is_dir():
            self.skipTest("game assets/ folder not present")
        import re
        with tempfile.TemporaryDirectory() as tmp:
            mod_dir = Path(tmp)
            added = apply_data_fixes.add_missing_module_emails(assets_dir, mod_dir)
            self.assertEqual(added, 70)
            for src in sorted(assets_dir.glob("modules_*.txt")):
                if src.name == "modules_npc.txt":
                    continue
                dst = mod_dir / src.name
                text = (dst if dst.is_file() else src).read_text(encoding="utf-8")
                for block in text.split("begin module")[1:]:
                    bv = re.search(r"basevalue=(\d+)", block)
                    if bv and int(bv.group(1)) > 0:
                        self.assertRegex(block, r"(?m)^email=.+", f"{src.name} missing email")

    def test_real_assets_module_configs_when_available(self):
        assets_dir = ROOT.parent / "assets"
        if not assets_dir.is_dir():
            self.skipTest("game assets/ folder not present")
        import re

        comps = {}
        for block in (assets_dir / "components.txt").read_text(encoding="utf-8").split("begin component")[1:]:
            cid = re.search(r"id=(\S+)", block)
            ct = re.search(r"classtype=(\S+)", block)
            if cid and ct:
                comps[int(cid.group(1))] = ct.group(1)

        ifaces_text = (assets_dir / "compinterfaces.txt").read_text(encoding="utf-8")
        ifaces_text = apply_data_fixes._apply_line_fixes(ifaces_text, apply_data_fixes.FIXES["compinterfaces.txt"])
        self.assertIsNotNone(ifaces_text)
        assert ifaces_text is not None
        ifaces = {}
        for block in ifaces_text.split("begin componentinterface")[1:]:
            mid = re.search(r"id=(\S+)", block)
            slots = re.findall(r"componentslot=([^,\r\n]+)", block)
            if mid:
                ifaces[mid.group(1)] = slots

        # Issue #76: power-supplying modules must not have lowpoweruse configs.
        for fn in ("modules_batteries.txt", "modules_solar.txt", "modules_generators.txt"):
            fixed = apply_data_fixes._apply_line_fixes(
                (assets_dir / fn).read_text(encoding="utf-8"),
                apply_data_fixes.FIXES[fn],
            )
            self.assertIsNotNone(fixed, fn)
            assert fixed is not None
            self.assertNotIn("configuration=lowpoweruse,", fixed, fn)

        # Issue #77: check all purchasable module files for slot-count, part-type, and boost microcomp (63).
        for path in sorted(assets_dir.glob("modules_*.txt")):
            fn = path.name
            if fn == "modules_npc.txt":
                continue
            text = path.read_text(encoding="utf-8")
            if fn in apply_data_fixes.FIXES:
                text = apply_data_fixes._apply_line_fixes(text, apply_data_fixes.FIXES[fn])
                self.assertIsNotNone(text, fn)
                assert text is not None
            for block in text.split("begin module")[1:]:
                mid = re.search(r"id=(\S+)", block)
                if not mid:
                    continue
                m = mid.group(1)
                slots = ifaces[m]
                for cname, cvals in re.findall(r"^configuration=([^,\r\n]+),([^\r\n]+)", block, re.M):
                    vals = [int(x) for x in cvals.split(",")]
                    self.assertEqual(len(vals), len(slots), f"{fn} {m} {cname}")
                    for idx, (slot_type, comp_id) in enumerate(zip(slots, vals)):
                        if comp_id != -1:
                            self.assertEqual(comps.get(comp_id), slot_type, f"{fn} {m} {cname}[{idx}]")
                        if cname == "boost" and slot_type == "microcomp" and comp_id != -1:
                            self.assertEqual(comp_id, 63, f"{fn} {m} boost microcomp[{idx}]")
                        if m == "kijd10" and cname == "defence":
                            self.assertNotEqual(comp_id, -1, f"kijd10 defence[{idx}]")
                        if m == "kijd10" and cname == "boost" and slot_type in ("hapnode", "tasconverter"):
                            self.assertNotEqual(comp_id, -1, f"kijd10 boost[{idx}]")


class ExePatchTests(unittest.TestCase):
    def test_fix_brand_new_config_label_replaces_and_skips_on_mismatch(self):
        class FakeSection:
            VirtualAddress = 0x200000
            Misc_VirtualSize = 0x20000
            SizeOfRawData = 0x20000
            PointerToRawData = 0x200000

        class FakePE:
            sections = [FakeSection()]

        ois_patcher.FIXES_APPLIED.clear()
        ois_patcher.FIXES_SKIPPED.clear()
        buf = bytearray(0x220000)
        off = 0x60C78C - 0x400000
        buf[off:off + 12] = b"`%Brand New\x00"

        cursor = ois_patcher.fix_brand_new_config_label(buf, FakePE(), 0, 0, 0)
        self.assertEqual(cursor, 0)
        self.assertEqual(buf[off:off + 12], b"`%Basic\x00\x00\x00\x00\x00")
        self.assertEqual(len(ois_patcher.FIXES_APPLIED), 1)
        self.assertEqual(len(ois_patcher.FIXES_SKIPPED), 0)

        # Re-running on already-patched buffer skips cleanly.
        cursor = ois_patcher.fix_brand_new_config_label(buf, FakePE(), 0, 0, 0)
        self.assertEqual(cursor, 0)
        self.assertEqual(len(ois_patcher.FIXES_SKIPPED), 1)

    def test_fix_version_notes_replaces_and_skips_on_mismatch(self):
        class FakeSection:
            def __init__(self, va, size):
                self.VirtualAddress = va
                self.Misc_VirtualSize = size
                self.SizeOfRawData = size
                self.PointerToRawData = va

        class FakePE:
            sections = [FakeSection(0x100000, 0x100000), FakeSection(0x200000, 0x40000)]

        ois_patcher.FIXES_APPLIED.clear()
        ois_patcher.FIXES_SKIPPED.clear()
        buf = bytearray(0x240000)
        off = 0x617BD8 - 0x400000
        fmt_off = 0x618050 - 0x400000
        btn_len_off = 0x5299D3 - 0x400000
        btn_off = 0x5299E3 - 0x400000
        cave_off = 0x235000
        cave_va = 0x400000 + cave_off
        prefix = b"`%Version 1.0.8\n\n`%Linux\n"
        fmt_prefix = b"`7Hi and welcome to Objects in Space!\n\n`7For direct support"
        buf[off:off + len(prefix)] = prefix
        buf[fmt_off:fmt_off + len(fmt_prefix)] = fmt_prefix
        buf[btn_len_off:btn_len_off + 2] = b"\x6A\x04"
        buf[btn_off:btn_off + 5] = b"\x68\x94\x0D\x62\x00"

        cursor = ois_patcher.fix_version_notes(buf, FakePE(), cave_va, cave_off, 0)
        self.assertEqual(cursor, len(b"News [NEW!]\x00"))
        self.assertEqual(len(ois_patcher.FIXES_APPLIED), 1)
        self.assertEqual(len(ois_patcher.FIXES_SKIPPED), 0)
        slot = buf[off:off + ois_patcher.VERSION_NOTES_SLOT_SIZE]
        self.assertTrue(slot.startswith(f"`%ois-patcher v{ois_patcher.PATCHER_VERSION}".encode("ascii")))
        self.assertIn(b"GUI Launcher and Update Checker", slot)
        self.assertTrue(slot.endswith(b"\x00"))
        fmt_slot = buf[fmt_off:fmt_off + ois_patcher.VERSION_NOTES_FMT_SLOT_SIZE]
        self.assertIn(b"github.com/l33way/ois-patcher", fmt_slot)
        self.assertNotIn(b"flatearthgames", fmt_slot)
        self.assertNotIn(b"objectsgame.com", fmt_slot)
        self.assertTrue(fmt_slot.endswith(b"\x00"))
        self.assertEqual(buf[cave_off:cave_off + cursor], b"News [NEW!]\x00")
        self.assertEqual(buf[btn_off:btn_off + 5], b"\x68" + int.to_bytes(cave_va, 4, "little"))

        cursor2 = ois_patcher.fix_version_notes(buf, FakePE(), cave_va, cave_off, cursor)
        self.assertEqual(cursor2, cursor)
        self.assertEqual(len(ois_patcher.FIXES_SKIPPED), 1)


class VersionTests(unittest.TestCase):
    def test_dev_versions_sort_before_their_release(self):
        dev_one = ois_patcher.parse_version("0.4.3_dev1")
        dev_two = ois_patcher.parse_version("0.4.3_dev2")
        release = ois_patcher.parse_version("0.4.3")
        self.assertIsNotNone(dev_one)
        self.assertIsNotNone(dev_two)
        self.assertIsNotNone(release)
        if dev_one is None or dev_two is None or release is None:
            self.fail("expected valid semantic versions")
        self.assertLess(dev_one, dev_two)
        self.assertLess(dev_two, release)

    def test_dev_version_parser_rejects_unknown_formats(self):
        self.assertIsNone(ois_patcher.parse_version("0.4.3_dev"))
        self.assertIsNone(ois_patcher.parse_version("0.4"))


class LauncherTests(unittest.TestCase):
    def test_spotify_url_uses_hostname_not_substring(self):
        import ois_launcher

        spotify_urls = [
            "https://spotify.com/track/123",
            "https://open.spotify.com/track/123",
            "HTTP://OPEN.SPOTIFY.COM:8080/track/123",
            "open.spotify.com/track/123",
            "//open.spotify.com/track/123",
        ]
        for url in spotify_urls:
            with self.subTest(url=url):
                self.assertTrue(ois_launcher.is_spotify_url(url))

        non_spotify_urls = [
            "https://evil-spotify.com/track/123",
            "https://spotify.com.evil.test/track/123",
            "https://evil.test/spotify.com/track/123",
            "https://spotify.com@evil.test/track/123",
            "https://[invalid",
        ]
        for url in non_spotify_urls:
            with self.subTest(url=url):
                self.assertFalse(ois_launcher.is_spotify_url(url))

    def test_parse_github_repo_variants(self):
        import ois_launcher
        self.assertEqual(
            ois_launcher.parse_github_repo("https://github.com/Voidless7125/ois-patcher.git"),
            "Voidless7125/ois-patcher",
        )
        self.assertEqual(
            ois_launcher.parse_github_repo("git@github.com:l33way/ois-patcher.git"),
            "l33way/ois-patcher",
        )
        self.assertIsNone(ois_launcher.parse_github_repo(""))

    def test_compare_versions_and_launch_command(self):
        import ois_launcher
        self.assertEqual(ois_launcher.compare_versions("0.4.3", "v0.4.4"), -1)
        self.assertEqual(ois_launcher.compare_versions("0.4.3", "v0.4.3"), 0)
        self.assertEqual(ois_launcher.compare_versions("0.4.4", "0.4.3"), 1)

        steam_linux = Path("/home/user/.local/share/Steam/steamapps/common/Objects in Space")
        cmd_lin, _ = ois_launcher.launch_game_command(steam_linux, system="Linux")
        self.assertEqual(cmd_lin, ["xdg-open", "steam://rungameid/824070"])

        gog_linux = Path("/home/user/Games/Objects in Space")
        cmd_gog, _ = ois_launcher.launch_game_command(gog_linux, system="Linux")
        self.assertEqual(cmd_gog, ["wine", str(gog_linux / "ois.exe")])

        win_dir = Path("C:/Games/Objects in Space")
        cmd_win, _ = ois_launcher.launch_game_command(win_dir, system="Windows")
        self.assertEqual(cmd_win, [str(win_dir / "ois.exe")])

    def test_parse_inline_markdown(self):
        import ois_launcher
        tokens = ois_launcher.parse_inline_markdown(
            "**Bold** `code` and [Issue #39](https://github.com/l33way/ois-patcher/issues/39)!"
        )
        self.assertEqual(
            tokens,
            [
                ("bold", "Bold", None),
                ("text", " ", None),
                ("code", "code", None),
                ("text", " and ", None),
                ("link", "Issue #39", "https://github.com/l33way/ois-patcher/issues/39"),
                ("text", "!", None),
            ],
        )

    def test_read_write_game_config(self):
        import tempfile
        import ois_launcher

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "ObjectsInSpace" / "objectsinspace.cfg"
            cfg.parent.mkdir(parents=True)
            cfg.write_bytes(b"resolution=1920x1080\r\nname=cerespilot\r\nskipintro=false\r\n")
            ois_launcher.write_game_config(cfg, {"resolution": "2560x1600", "name": "ace", "sendanalytics": "false"})
            _, vals = ois_launcher.read_game_config(cfg)
            self.assertEqual(vals["resolution"], "2560x1600")
            self.assertEqual(vals["name"], "ace")
            self.assertEqual(vals["skipintro"], "false")
            self.assertEqual(vals["sendanalytics"], "false")

    def test_mainmenu_removes_send_analytics(self):
        src = (
            "    checkbox=24,127,96,12,SEND_ANALYTICS,`7Send Analytics,SUBMENU_OPTIONS\n"
            "    checkbox=24,141,96,12,KEY_SOUNDS,`7Keyboard Sounds,SUBMENU_OPTIONS\n"
            "    checkbox=24,155,96,12,NO_CAMERA_MOTION,`7Turn off camera motion,SUBMENU_OPTIONS\n"
            "    checkbox=24,169,96,12,USE_SCROLL_WHEEL,`7Use scroll wheel to zoom out of monitors,SUBMENU_OPTIONS\n"
            "    checkbox=24,183,96,12,TOOLTIPS,`7Show tooltips,SUBMENU_OPTIONS\n"
        )
        out = apply_data_fixes._apply_line_fixes(src, apply_data_fixes.FIXES["ui_mainmenu.txt"])
        self.assertIsNotNone(out)
        assert out is not None
        self.assertNotIn("SEND_ANALYTICS", out)
        self.assertIn("checkbox=24,127,96,12,KEY_SOUNDS", out)
        self.assertIn("checkbox=24,169,96,12,TOOLTIPS", out)
        self.assertIn("checkbox=188,127,112,12,SKIP_INTRO", out)
        self.assertIn("checkbox=188,141,112,12,ALWAYS_SHOW_MENU", out)
        self.assertIn("checkbox=188,169,112,12,ALTERNATE_TEXT", out)
        self.assertIn("textbox=64,183,96,MULTI_NAME,12,SUBMENU_OPTIONS", out)

    def test_crash_detection_and_issue_url(self):
        import ois_launcher

        self.assertTrue(ois_launcher.detect_crash_in_log("ERROR: Game crashed!"))
        self.assertTrue(ois_launcher.detect_crash_in_log("SymGetSymFromAddr64 failed"))
        self.assertFalse(ois_launcher.detect_crash_in_log("Loading sector Leo..."))
        url = ois_launcher.build_crash_issue_url("Voidless7125/ois-patcher", "Game crashed at 00465ABD", "0.4.3")
        self.assertTrue(url.startswith("https://github.com/Voidless7125/ois-patcher/issues/new?"))
        self.assertIn("00465ABD", url)

    def test_steam_wrapper_and_desktop_shortcut(self):
        import tempfile
        import ois_launcher

        from_game, steam_cmd = ois_launcher.parse_cli_args(["--from-game"])
        self.assertTrue(from_game)
        self.assertIsNone(steam_cmd)

        from_game2, steam_cmd2 = ois_launcher.parse_cli_args(["--steam-cmd", "/usr/bin/proton", "run", "ois.exe"])
        self.assertFalse(from_game2)
        self.assertEqual(steam_cmd2, ["/usr/bin/proton", "run", "ois.exe"])

        cmd, _ = ois_launcher.launch_game_command(Path("/tmp/game"), steam_cmd=steam_cmd2)
        self.assertEqual(cmd, ["/usr/bin/proton", "run", "ois.exe"])

        opt_lin = ois_launcher.format_steam_launch_option(Path("/tmp/ois-patcher"), system="Linux")
        self.assertEqual(opt_lin, '"/tmp/ois-patcher/launch_patcher_linux.sh" %command%')
        opt_win = ois_launcher.format_steam_launch_option(Path("C:/ois-patcher"), system="Windows")
        self.assertTrue(opt_win.endswith('launch_patcher_windows.bat" %command%'))

        with tempfile.TemporaryDirectory() as tmp:
            desk = ois_launcher.create_desktop_shortcut(Path(tmp), system="Linux")
            self.assertTrue(desk.is_file())
            self.assertIn("Exec=", desk.read_text(encoding="utf-8"))

    def test_fork_settings_and_prerelease_versioning(self):
        import tempfile
        import ois_launcher

        self.assertEqual(
            ois_launcher.resolve_effective_repo(ois_launcher.FORK_AUTO_LABEL, "l33way/ois-patcher"),
            "l33way/ois-patcher",
        )
        self.assertEqual(
            ois_launcher.resolve_effective_repo("https://github.com/alice/ois-patcher.git", "l33way/ois-patcher"),
            "alice/ois-patcher",
        )
        self.assertEqual(
            ois_launcher.resolve_effective_repo("bob/ois-patcher", "l33way/ois-patcher"),
            "bob/ois-patcher",
        )

        with tempfile.TemporaryDirectory() as tmp:
            cfg = Path(tmp) / "launcher.json"
            ois_launcher.save_launcher_settings({"fork": "l33way/ois-patcher", "include_prereleases": False}, cfg)
            loaded = ois_launcher.load_launcher_settings(cfg)
            self.assertEqual(loaded["fork"], "l33way/ois-patcher")
            self.assertFalse(loaded["include_prereleases"])

        v_dev = ois_patcher.parse_version("0.4.3_dev1")
        v_pr01 = ois_patcher.parse_version("0.4.3-PR_0.1")
        v_pr01_sp = ois_patcher.parse_version("0.4.3 PR_0.1")
        v_pr02 = ois_patcher.parse_version("0.4.3-PR_0.2")
        v_pr10 = ois_patcher.parse_version("0.4.3-PR_1.0")
        v_rel = ois_patcher.parse_version("0.4.3")
        assert v_dev and v_pr01 and v_pr01_sp and v_pr02 and v_pr10 and v_rel
        self.assertEqual(v_pr01, v_pr01_sp)
        self.assertLess(v_dev, v_pr01)
        self.assertLess(v_pr01, v_pr02)
        self.assertLess(v_pr02, v_pr10)
        self.assertLess(v_pr10, v_rel)
        self.assertEqual(ois_launcher.compare_versions("0.4.2", "0.4.3-PR_0.1"), -1)
        self.assertEqual(ois_launcher.compare_versions("0.4.3-PR_0.1", "0.4.3-PR_0.2"), -1)
        self.assertEqual(ois_launcher.compare_versions("0.4.3-PR_0.1+deadbeef", "0.4.3-PR_0.1"), 0)
        self.assertEqual(ois_launcher.compare_versions("0.4.3-PR_0.1+deadbeef", "0.4.3-PR_1.0"), -1)
        self.assertEqual(len(ois_patcher.compute_build_hash()), 8)
        self.assertTrue(ois_patcher.PATCHER_BUILD_ID.startswith(f"{ois_patcher.PATCHER_VERSION}+"))

    def test_resolution_exceeds_screen(self):
        import ois_launcher

        self.assertTrue(ois_launcher.resolution_exceeds_screen("3840x2160", 2560, 1600))
        self.assertFalse(ois_launcher.resolution_exceeds_screen("2560x1600", 2560, 1600))
        self.assertFalse(ois_launcher.resolution_exceeds_screen("1920x1080", 2560, 1600))
        self.assertFalse(ois_launcher.resolution_exceeds_screen("bad", 2560, 1600))


class ToolScriptTests(unittest.TestCase):
    def _assert_script_succeeds(self, relative_path):
        script = ROOT / relative_path
        result = subprocess.run(
            [sys.executable, str(script)],
            cwd=ROOT,
            capture_output=True,
            text=True,
            timeout=120,
            check=False,
        )
        self.assertEqual(
            result.returncode,
            0,
            msg=f"{relative_path} failed:\n{result.stdout}\n{result.stderr}",
        )

    def test_offline_dll_update_tool(self):
        self._assert_script_succeeds("tools/dll/test_dll_step.py")

    def test_offline_gog_port_tool(self):
        self._assert_script_succeeds("tools/gog/test_gog_port.py")


if __name__ == "__main__":
    unittest.main()
