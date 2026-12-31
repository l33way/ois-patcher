# Objects in Space — Unofficial Bugfix Patch

**Credit:** Leeway ([steamcommunity.com/id/l33way](https://steamcommunity.com/id/l33way/))  
**Major Contributor & QA:** [Voidless7125](https://github.com/Voidless7125)

An unofficial bugfix patch for *Objects in Space*, an incredible (but sadly abandoned) space-stealth game by Flat Earth Games. It fixes numerous crashes (including the Pirate Hunt crash and the station-to-ship transition crash), broken modules, autopilot bugs, power-drain math, UI glitches, and over 450 text/dialogue typos, while staying strictly faithful to the developers' original vision.

> **Safe by default:** Before anything is modified, the patcher automatically backs up your original `ois.exe` and `ois_server.exe` as `.original-backup` files, and you can uninstall with a single command at any time.

---

## Why I built this

*Objects in Space* is a genuine work of art. It just never got finished. This patch is my attempt to change that - fixing what's broken, so it can be closer to what it was meant to be.

## Goal: restoring original intent, not adding new features

Every fix in this patch exists because something the developers clearly intended to work is broken, unreachable, or crashes. The scope is deliberately narrow: **restore the game to the state it evidently was meant to ship in—not redesign it, rebalance it, or extend it.**

- **Unambiguous bugs are in scope:** Typos, missing bounds-checks, leaked resource handles, use-after-free bugs, and identifiers one character too long for fixed-size network buffers.
- **Deliberate design choices are left alone:** Even if a mechanic feels restrictive, if it is enforced by an intentional developer filter (such as LADAR modules being deliberately excluded from shop purchase lists), this patch does not alter it.
- **No guesswork disguised as restoration:** Nothing here touches economy, difficulty, or content balance.

## Why a Python script instead of a pre-patched `ois.exe`?

Mostly so you can see what it does, and so nobody has to share the game itself:

1. **You can read it.** `ois_patcher.py` and `apply_data_fixes.py` list every byte and every text line they change. No mystery
   binary from the internet.
2. **No game files are shared.** Both the binary patches and the data fixes are built on the spot from your own copy of the game.
3. **It works on any copy of the same game version.** Each fix is matched byte for byte against what it expects and skipped if
   it does not recognise the code.

See [SECURITY.md](SECURITY.md) for what it touches on your computer (short version: the game folder, nothing else).

---

## GUI Launcher & Steam Integration

Run `ois_launcher.py` (or `launch_patcher_linux.sh` on Linux / `launch_patcher_windows.bat` on Windows) for a cross-platform GUI that checks GitHub for updates, edits `ObjectsInSpace/objectsinspace.cfg` before launch, streams `DebugLog_Game.txt` with automatic crash-report prompts, and previews [CHANGELOG.md](CHANGELOG.md).

- **Installation Video Guide:** [Watch / download `docs/ois_patcher_install_guide.mp4`](docs/ois_patcher_install_guide.mp4) (1m 20s walkthrough covering Python setup, patching, Steam launch integration, and live logs).
- **Launch from Steam automatically:** In Steam → **Objects in Space** → **Properties** → **Launch Options**, paste (or click **Copy Steam Launch Option** in the launcher):
  - **Linux:** `"/path/to/ois-patcher/launch_patcher_linux.sh" %command%`
  - **Windows:** `"C:\path\to\ois-patcher\launch_patcher_windows.bat" %command%`
- **Desktop shortcut (GOG / standalone):** Click **Create Desktop Shortcut** inside the launcher.

---

## Quick Start (Step-by-Step for Beginners)

### Step 1: Install Python (via Python Install Manager)

Python on Windows is installed using the official **Python Install Manager (`.msix`)** from [python.org/downloads](https://www.python.org/downloads/) ([official Python Windows docs](https://docs.python.org/3/using/windows.html)):

1. **Download and Run the Installer:**
   - Go to [python.org/downloads](https://www.python.org/downloads/) and click the yellow **Download Python Install Manager** button to download the `.msix` file.
   - Double-click the downloaded `.msix` file and click **Install**.
2. **Finish the Automatic Terminal Setup & Enable `PATH`:**
   - As soon as the `.msix` installation finishes, a terminal window will **launch automatically** to install the default Python runtime.
   - When prompted in that terminal window to **add the global commands directory (`%LocalAppData%\Python\bin`) to your `PATH`**, press **`y`** (Yes) so `python`, `py`, and `pip` work everywhere.
   - *(Note: If you didn't get the prompt or closed the window early, open PowerShell or Command Prompt and run `py install default --configure`. If you need to add the directory to `PATH` manually later, click Start, search for **"Edit environment variables for your account"**, and add `%LocalAppData%\Python\bin` to your user `Path`.)*
3. **The `pefile` Package:**
   - The patcher needs the `pefile` package to read and patch the game files. If it isn't installed yet, **`ois_patcher.py` will automatically ask if you want to install it** right when you run it and will handle it for you. To install dependencies from the repository, run `py -m pip install -r requirements.txt` (or install just this package with `py -m pip install pefile`).

### Step 2: Download and Extract the Patcher

**Choose your preferred installation method below:**

#### Method A: Download the ZIP (Recommended for most players)

1. Download the latest release `.zip` from the [Releases page](https://github.com/l33way/ois-patcher/releases) (or click the green **Code → Download ZIP** button on GitHub).
2. **Right-click** the downloaded `.zip` file in File Explorer and click **Extract All...**.
   - **Important:** Do not double-click `ois_patcher.py` from *inside* the unextracted `.zip` preview! Extract the entire folder first and keep all files (`ois_patcher.py`, `apply_data_fixes.py`, `text_fixes.py`, and the `mod/` folder) together inside the same folder.

#### Method B: Use Git Clone (Advanced — best for seamless auto-updates)

If you are comfortable using Git, cloning the repository directly enables the patcher's built-in self-update feature so you can pull new fixes instantly:

1. Open a terminal where you want to keep your patcher files and clone the repo:

   ```powershell
   git clone https://github.com/l33way/ois-patcher.git
   cd ois-patcher
   ```

   *(Note: If you are using a personal fork such as Voidless7125's repository, clone your fork's URL instead so auto-update fetches from your fork).*
2. The patcher will automatically verify your remote URL and check for updates on future runs.

### Step 3: Run `ois_patcher.py`

- **Easiest way (ZIP install):** Open your extracted folder in File Explorer and **double-click `ois_patcher.py`**.
  - A window will open, automatically find your Steam (or GOG) *Objects in Space* installation, back up your original files, apply all binary and mod fixes, and wait for you to **press any key to close** when finished.
- **From a Terminal:** You can also open a terminal in the patcher folder and run:

  ```powershell
  py ois_patcher.py
  ```

### Step 4: Verify the Output

At the end of the run, you should see a summary right above `Press any key to close this window...`:

```text
Applied 27 exe fix(es), skipped 0.
ois_server.exe: applied 5 fix(es), skipped 0.
Bugfix mod: installed
```

That's it! Launch *Objects in Space* through Steam as normal.

---

## Updating, Checking Status, & Uninstalling

### Updating to a Newer Release

- **If you used the ZIP:** Download and extract the new release over your existing folder (or re-run `ois_patcher.py`). It detects the older patch version, restores your clean `.original-backup` files automatically, and applies the newest fixes cleanly on top.
- **If you used `git clone`:** Simply run `py ois_patcher.py`. The script will automatically check GitHub for upstream updates, show you the commit changelog, and ask if you'd like to pull and re-run automatically.

### Command-Line Options

If you run `ois_patcher.py` from Command Prompt or PowerShell, you can pass these options:

| Command | What it does |
| :--- | :--- |
| `py ois_patcher.py` | Auto-detects your game install and applies/updates the patch. |
| `py ois_patcher.py "C:\Path\To\Objects in Space"` | Patches a specific game folder (use quotes if the path has spaces). |
| `py ois_patcher.py --status` | Shows whether your game is patched, which version is installed, and backup status without changing anything. |
| `py ois_patcher.py --uninstall` | Restores your original `ois.exe`, `ois_server.exe`, and `assets/` files from backups and removes the `oisbugfix` mod. Leaves save games untouched. |
| `py ois_patcher.py --force` | Forces a fresh re-patch from backup even if already on the current version. |
| `py ois_patcher.py --dll-update` | Also updates the game's DLLs (see below) without asking. |
| `py ois_patcher.py --no-dll-update` | Never offers the DLL update. |
| `py ois_patcher.py --yes` | Skips confirmation prompts and exits immediately without waiting for a keypress (for scripts). |

### Optional: Updating the Game's Old DLLs

The game shipped in 2018 with the libraries of that year (cURL, zlib, SQLite, libtiff, OpenAL, ...). [OIS-Update](https://github.com/Voidless7125/OIS-Update) has newer builds of them, and the patcher can apply that for you. It is always optional:

- If an `OIS-Update` folder is next to `ois_patcher.py` (or inside or beside the game folder), the patcher says so and asks whether to use it.
- If there is none, it asks whether to **download** it (about 25 MB from GitHub). Say no and nothing is downloaded.
- Every file is checked against the package's SHA256 manifest, your original DLLs are saved in `oisbugfix_original_dlls/`, and `--uninstall` puts them back. `--status` shows what is installed.
- It does what `Patch_OIS.bat` does for the DLLs, but not the firewall rules, the repair shortcut or the install ping.
- `--yes` on its own does not opt in (it would download and replace libraries unattended); use `--dll-update`.
- Steam's "Verify integrity of game files" puts the old DLLs back; just run the patcher again. See [SECURITY.md](SECURITY.md) for the caveats.

### Manual Uninstall (If Needed)

If you ever want to revert everything by hand without running the script:

1. Copy `ois.exe.original-backup` back over `ois.exe` (and `ois_server.exe.original-backup` over `ois_server.exe`).
2. Delete the `ObjectsInSpace/mods/oisbugfix` folder.
3. Copy the files from `oisbugfix_original_assets/` back into `assets/`, then delete `oisbugfix_original_assets/` (or run Steam's **"Verify integrity of game files"**).

---

## Troubleshooting

- **Double-clicking `ois_patcher.py` asks "How do you want to open this file?"**  
  Python isn't associated with `.py` files yet, or the first-time setup didn't finish. Open PowerShell or Command Prompt and run `py install default --configure` (or `py install --refresh`), or run the patcher from a terminal in the extracted folder with `py ois_patcher.py`.
- **`'py'` or `'python'` is not recognized:**  
  1. Make sure you opened a **new** terminal window after installing Python.
  2. If you had an older version of Python installed previously, uninstall the old **"Python Launcher"** from Windows **Installed Apps** and check **Settings → Apps → Advanced app settings → App execution aliases** to make sure the **`python.exe`** and **`py.exe`** aliases are toggled **On** ([Python Windows Troubleshooting docs](https://docs.python.org/3/using/windows.html#troubleshooting)).
  3. To check your `PATH` manually, click Start, search for **"Edit environment variables for your account"**, and ensure `%LocalAppData%\Python\bin` is listed under your user `Path`.
- **`This script needs 'pefile'`:**  
  Open PowerShell or Command Prompt and run `py -m pip install pefile`.
- **"Could not automatically find the game folder":**  
  When prompted in the window, copy and paste the path to your `Objects in Space` folder (e.g., `C:\Program Files (x86)\Steam\steamapps\common\Objects in Space`) and press Enter.

Still stuck? [Open an issue on GitHub](https://github.com/l33way/ois-patcher/issues) with what you tried and what message appeared.

---

## What Does This Patch Fix?

See **[bugs.md](bugs.md)** for a plain list of every bug fixed, and **[CHANGELOG.md](CHANGELOG.md)** for the full release history, issue links, and detailed technical breakdown of all 33+ binary and data fixes. Highlights include:

- **Crash Fixes:** Fixes the **station-to-ship transition crash**, **Pirate Hunt** scenario crashes on both client and co-op server, **LADAR equip & save-load crashes**, **PDA portrait-render crashes**, **post-hull-destruction monitor crashes**, **older saves with a LADAR no longer failing to open**, **engineering addon drag crashes**, and **terminal `DEL` command crashes**.
- **Gameplay & Ship Systems:** Point-defence lasers now actually shoot down incoming torpedoes, autopilot no longer burns away after overshooting, burns on forever at the last second of an approach, or drains batteries at max cruise speed, power drain UI and actual battery draw now respect component power modifiers, standalone scenarios no longer overwrite campaign Save Slot 1, and Full Stop while docked no longer bypasses undocking fees/airlocks.
- **Modules & Co-op:** Fixes broken GRA 5 and LADAR component slots, prevents NPC-only modules from appearing in shops, restores the 71 unused module-purchase welcome emails, fixes the unloadable *"Escort: Make a Break"* co-op scenario, and fixes *"Quit to Menu / Quit to OS"* freezing LAN clients.
- **Audio, UI & Text:** Fixes the music player handle-leak failure loop, missing station terminal beeps/clicks, hidden *"Decrease Main Drive Power"* keybind, cabin scroll-wheel zoom-out, Enceladus button alignments, console damage displays, and ~450 spelling/grammar mistakes across ~320 game text files (including the broken `$amonut` reward token and dozens of permanently broken dialogue progression flags).

---

## What's in This Folder

Keep all of these files together in the same folder:

- **`ois_patcher.py`** — The main script you run (or double-click).
- **`apply_data_fixes.py`** — Imported automatically by `ois_patcher.py` to generate the `oisbugfix` mod from your local `assets/` files.
- **`dll_update.py`** — The optional DLL refresh described above; only used if you say yes.
- **`bugs.md`** — Plain list of every bug fixed.
- **`gog_port.py`** — Address table for the GOG build of the game (it is the same game compiled separately, so every address differs). Used automatically when `ois.exe` is the GOG one; Steam installs never touch it. All 47 client fixes are available on GOG (the 13 added after the first port were derived with `tools/gog/align.py` from a real GOG `ois.exe`); the personal-variants exe fixes are still Steam-only.
- **`text_fixes.py`** — Spelling, grammar, and quest logic correction snippets loaded automatically by `apply_data_fixes.py`.
- **`mod/oisbugfix/`** — Contains `modinfo.txt`; populated at install time by `apply_data_fixes.py`.

## Developer Setup and Unit Tests

A Python virtual environment is a project-local Python setup. It keeps packages installed for this project separate from other Python projects and from your system Python. Activating it makes `python` and `pip` in that terminal refer to the environment; it does not change the Python installation or affect other terminals. In VS Code, select the environment's interpreter with **Python: Select Interpreter**.

From the repository folder, create and activate one:

### Windows PowerShell

```powershell
py -m venv .venv
.\.venv\Scripts\Activate.ps1
```

### Linux / macOS

```sh
python3 -m venv .venv
source .venv/bin/activate
```

Then install the project's dependencies and run the unit tests:

```sh
python -m pip install -r requirements.txt
python -m unittest discover -s tests -v
```

The current unit tests use Python's built-in `unittest`, so they add no test-only package. The requirements file installs `pefile`, which is used by the patcher. When finished, run `deactivate` to leave the virtual environment. The `.venv/` directory is local to your checkout and should not be committed.

The offline regression checks in `tools/dll/test_dll_step.py` and `tools/gog/test_gog_port.py` are included in this test run. Other `tools/**/test_*.py` scripts exercise patched game executables under emulation; they need an `ois.exe` or `ois_server.exe` path and are run individually with the command shown at the top of each script, so they are not part of automatic test discovery. If VS Code's test list does not update after adding tests, run **Test: Refresh Tests** from the Command Palette or use the refresh button in Test Explorer.

---

## Limitation of liability

This patch is provided "as is," without warranty of any kind. Use at your own risk. While `.original-backup` files are created automatically, you are responsible for keeping backups of your game and save files.

## License

Free to use, share, and adapt for non-commercial purposes with credit to the original author (**Leeway**). See [LICENSE](LICENSE) for full terms.
