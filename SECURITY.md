# Security notes

This is a hobby project by players, for players. It is not a security product and nothing here is audited. This page
says what the patcher touches, what it never touches, and one thing worth knowing about the game itself.

## What the patcher does to your computer

- **Edits files in your game folder only** (plus per-user config for the optional GUI tools):
  - `ois.exe`, `ois_server.exe`, text files under `assets/` and the `oisbugfix` mod folder. Before changing the exes it saves
    `.original-backup` copies, and `--uninstall` puts everything back.
  - The optional launcher (`ois_launcher.py`) stores its preferences in `~/.config/ois-patcher/launcher.json` (Linux) or
    `%APPDATA%\ois-patcher\launcher.json` (Windows), and can edit `<game_dir>/ObjectsInSpace/objectsinspace.cfg` when you click
    **Save Settings** or **Save & Launch Game**.
  - The optional Music tab backs up `assets/music.txt` to `oisbugfix_music.txt.bak` before editing it and copies or converts
    `.mp3` files into `assets/` only when you add a track.
  - The optional Save Editor (`ois_save_editor.py`) only modifies a save file you explicitly open and save, writing a `.bak`
    backup first, and caches `data.json` from `ois-fitting-lab` in the same per-user config folder when you click **Sync Lab Data**.
- **Needs no admin rights** unless your game sits somewhere Windows protects (for example Program Files), in which case it
  tells you the write failed.
- **Only uses the network for explicit actions:**
  - Checking GitHub for patcher updates (and pulling only if you agree).
  - Downloading the optional [OIS-Update](https://github.com/Voidless7125/OIS-Update) DLL package (only when you say yes).
  - **Sync Lab Data** in the Save Editor (only when you click it).
  - **Add from YouTube** in the Music tab (only when you click it, using your own installed `yt-dlp` and `ffmpeg`).
  - The launcher's crash reporter only opens a pre-filled GitHub issue URL in your browser after you confirm — it never uploads
    anything automatically.
- **Does not install firewall rules or scheduled tasks**, and does not phone home. The CLI patcher never creates shortcuts;
  the GUI launcher offers an optional **Create Desktop Shortcut** button.
- **Is plain Python you can read.** It is a script rather than a pre-patched `ois.exe` so you can see every byte it changes,
  and so no copy of the game (which belongs to Flat Earth Games) is ever shared. Each fix is checked against the exact bytes
  it expects, and is skipped, not forced, on a game version it does not recognise.

## Why the optional DLL update exists

Objects in Space 1.0.8 was built in 2018 with the libraries of the day, for example cURL 7.52.1, zlib 1.2.5, SQLite 3.7.15,
libtiff 4.0.3, OpenAL 1.16, and FMOD 1.x. Libraries that old have had many security fixes since. The game cannot be recompiled,
but most of these are separate DLLs that can be swapped for newer builds, which is what the
[OIS-Update](https://github.com/Voidless7125/OIS-Update) package (1.3+) does (including updated **cURL 8.24.0 Schannel**,
**SQLite 3.55.0**, **zlib 1.4**, **mpg123 1.34.1**, **FMOD 2.03.16**, and **libwebsockets v5** via a C ABI shim; see that repo
for the full version table and SHA256 manifest).

The patcher can apply that package for you: if it finds an `OIS-Update` folder it offers to use it, and if not it offers to
download it. It is always your choice, and nothing is downloaded without a yes.

What the patcher does when you say yes:

1. Checks every file against the package's `manifest.txt` (SHA256) and refuses anything that does not match.
2. Backs up each DLL it replaces to `oisbugfix_original_dlls/` (the first backup is kept as the true original).
3. Copies the new DLLs, re-checks them, and removes or restores stock DLLs retired in newer packs (such as the now-unused
   **OpenSSL 1.1.1** DLLs `libssl-1_1.dll` and `libcrypto-1_1.dll`).
4. `--status` shows the installed DLL version, and `--uninstall` puts the originals back.

Things to be honest about:

- **FMOD 2.03.16 requires `ois-patcher`:** the game's original `ois.exe` expects FMOD 1.x's header version; `ois-patcher`
  installs a runtime-detecting compatibility shim in `FMOD_System_Create` so FMOD 2.02+/2.03+ works cleanly. Do not drop the
  new `fmod.dll` onto an unpatched `ois.exe`.
- If audio or any library misbehaves afterwards, run `--uninstall` (or Steam's "Verify integrity of game files") to get the
  stock libraries back.
- Steam's "Verify integrity of game files" puts the old DLLs back. Run the patcher again to reapply.
- The download step trusts the OIS-Update repository on GitHub, as far as a SHA256 manifest served from the same place can
  protect you. If you would rather not, download the package yourself, read it, and put the folder next to the patcher.

## What the patcher does not cover

This project is an unofficial community patch. It does not fix, and makes no promises about, security problems in the base game or
its network protocol. Playing someone else's co-op server is as risky as it was before.

## Reporting a problem

If you find a problem in the patcher itself (for example it writes somewhere it should not), please use GitHub's private
vulnerability reporting on this repository or contact the maintainers directly rather than opening a public issue. Anything
else is a normal issue on [l33way/ois-patcher](https://github.com/l33way/ois-patcher/issues) or
[Voidless7125/ois-patcher](https://github.com/Voidless7125/ois-patcher/issues).
