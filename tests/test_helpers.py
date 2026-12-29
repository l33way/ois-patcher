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
