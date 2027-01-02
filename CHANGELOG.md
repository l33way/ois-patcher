# Changelog & Fix Reference

All notable changes to the **Objects in Space — Unofficial Bugfix Patch** are documented in this file, along with links to the corresponding GitHub issues, pull requests, and community contributors.

**Credits:**

- **Project Author:** [Leeway (`l33way`)](https://github.com/l33way) ([Steam Profile](https://steamcommunity.com/id/l33way/))
- **Major Contributor, Code, QA & Issue Reporting:** [Voidless7125](https://github.com/Voidless7125)
- **Additional Issue Reporting:** [ABadChoice](https://github.com/ABadChoice) ([#58](https://github.com/l33way/ois-patcher/issues/58)), [Olbirion](https://github.com/Olbirion) ([#64](https://github.com/l33way/ois-patcher/issues/64), GOG address table)

---

## Version History

### [0.4.3] - 2026-12-31

#### 0.4.3 — Gameplay & Ship Systems

- **Restore IFF when deactivating EMCON** (`exe, client; Steam + GOG`) ([Issue #39](https://github.com/l33way/ois-patcher/issues/39)): `ShipInterface::doActiveEMCONMode` now saves whether IFF was active before clearing it, and `doDeactivateEMCONMode` restores IFF if it was on before EMCON.
- **Keep disconnected or open modules off when docking** (`exe, client + server; Steam + GOG`) ([Issue #62](https://github.com/l33way/ois-patcher/issues/62)): `Ship::setDocked` now only runs its EMCON-restore loop when the ship was actually in EMCON, and skips any module that is open or unbolted in Engineering.
- **Stop power-supplying modules from rolling as "Low Power Use"** (`mod`) ([Issue #71](https://github.com/l33way/ois-patcher/issues/71)): Removed `configuration=lowpoweruse` from all batteries (`modules_batteries.txt`), solar wings (`modules_solar.txt`), and reactors (`modules_generators.txt`).
- **Standardize `boost` microcomputer and module component configurations** (`mod`) ([Issue #72](https://github.com/l33way/ois-patcher/issues/72), [Issue #77](https://github.com/l33way/ois-patcher/issues/77)):
  - Updated all `boost` configurations in `modules_navcom.txt` (including `nvt1`'s `61, 62`) to use `AK-XTA-40` (`63`) in populated `microcomp` slots.
  - Populated `kijd10` (`Kruger KIJD-10`) `boost` (`91, 13x4, 52x4, -1`) and `defence` (`92, 14x4, 53x4, 73`) configurations in `modules_jumpdrive.txt`.
  - Fixed `pdl101` (`PDL 101`) in `modules_pds.txt` to have 10 configuration entries matching `compinterfaces.txt` (removing 2 extra trailing entries).
  - Fixed component-type mismatches in `scm2` (`modules_cms.txt`), `mkiv` (`modules_generators.txt`), and `mkxladr2` (`modules_ladar.txt`).
- **Add missing module purchase welcome emails** (`mod`) ([Issue #75](https://github.com/l33way/ois-patcher/issues/75)): Added per-type `email=` welcome messages (naming the manufacturer and model) to all 70 purchasable modules that shipped without one.

#### 0.4.3 — UI & Controls

- **Rename the `"Brand New"` module config to `"Basic"`** (`exe, client; Steam + GOG`) ([Issue #73](https://github.com/l33way/ois-patcher/issues/73)): Replaced the module config display string `` `%Brand New `` with `` `%Basic `` (leaving armaments `Second Hand` / `Brand New` untouched).
- **Select the first News article on initial open** (`exe, client; Steam + GOG`) ([Issue #47](https://github.com/l33way/ois-patcher/issues/47)): `EmailManager::showNews` now clamps out-of-range (`< 0` or `>= article_count`) selection indices to `0` so the `*` marker appears immediately and `Enter` opens the article.
- **Rebuild monitor tabs when visibility changes** (`exe, client; Steam + GOG`) ([Issue #48](https://github.com/l33way/ois-patcher/issues/48)): `RoomObject::recheckTabs` now calls `resetTopBars(false)` whenever any tab's visibility changes even if the active tab remains valid, fixing missing Helm/Weapons/Cargo tabs on boarding.
- **Grey out Power/Connect while a module is open in Engineering** (`exe, client; Steam + GOG`) ([Issue #67](https://github.com/l33way/ois-patcher/issues/67)): `ShipData::checkPwrCurrentModuleOff` (`PWR_CURRENT_MODULE_OFF`) now checks that the front panel is closed and all 4 bolts are fastened, disabling the **Connect** button while open.
- **Hide `RCTR:` on unidentified (`?`) Nav Map contacts unless reactor is detected** (`exe, client; Steam`): Keeps `RCTR: unknown` while `analysisTimeRemaining > 0` unless sensors detect reactor activity (`REAC`), so ghosts and real ships don't leak immediately (`fix_navmap_rctr_unknown_for_unidentified`).
- **Scale sensor ghost spawn distance to your sensor range** (`exe, client; Steam`): Replaces the hardcoded `8d10 + 35` Gm (`43–115 Gm`) ghost spawn range with `(8d10 + 35) * 3.0 * sensorquality * (efficiency / 100.0)` (floored at `43 Gm`) so ghosts match your actual detection range (`fix_sensor_ghost_range`).
- **Scale module boot-screen line speed to effective boot time** (`exe, client; Steam`): Fixes `bootPct` (`0x4af070`) using the unmodified `boottime` instead of the computer/efficiency-scaled effective boot time, so every boot-up screen finishes all of its lines without changing how long booting takes (`fix_boot_screen_progress_scale`).
- **Fix Aug–Dec calendar month lengths (`10/30 -> 11/01` rollover bug)** (`exe, client + server; Steam`): Vanilla's month-days table (`0x5e00e4` / `0x5de00c`) alternates `31/30` all the way through December (`[31, 28, 31, 30, 31, 30, 31, 30, 31, 30, 31, 30]`), giving August/October/December 30 days and September/November 31 days. Fixed to `[31, 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]` (`fix_month_days_table`).
- **Fix Capability Milton / Naivid Aziz crash and duplicate timeout email** (`mod; Steam + GOG`): Component `id=94` doesn't exist in `components.txt` (only `92` = Ventarii `V/MN-1` and `93` = Elander `EMN-5`), crashing the game when buying from Naivid Aziz. Updated `cpb_naividaziz.txt`, `cpb_capabilitymilton2.txt`, and `cpb_capabilitymilton3.txt` to use `92`, removed the duplicate timeout email in `cpb_capabilitymiltonemail1.txt`, and guarded it with `req=!cpb_capabilitymiltonemail3`.
- **Fix Heather Price & Yasmin Cheng mission email guards** (`mod; Steam + GOG`): Added `req=!svo_declinedheather` to Heather Price's timeout email (`svo_heatherpriceemail1.txt`) and added `req=!has_destroyed_vh-784` to Yasmin Cheng's disabled-only email (`smj_yasminchengemail2.txt`).
- **Fix null-screen crash in `RoomObject::resetTopBars`** (`exe, client; Steam + GOG`): Guards `0x53d3d0` against null tab-screen pointers before reading `[eax+0x17c]`, fixing the crash entering `enceladus_power` triggered by Issue #48's tab rebuild (`fix_recheck_tabs_rebuild_topbar`).
- **Fix Engine Room crash on `ceres` / variant hulls (`engineeringunderlay=`)** (`mod; Steam + GOG`): Fixed 10 `engineeringunderlay=` entries in `otherships.txt`, `ventarii.txt`, `arakaki.txt`, and `harriswilson.txt` that passed full filenames instead of bare ship names (causing `ois.exe` to look for `EngineOverlay_EngineOverlay_Ceres.png.png` and crash when entering the Engine Room).
- **Save Editor (`ois_save_editor.py`) + Fitting Lab integration**: Lossless version-12 `objectsNN.sav` editor (accessible via **Open Save Editor** in `ois_launcher.py`). Edit pilot/ship name, hull (`Remora` / `Ceres` / `Enceladus` or any hull from `Voidless7125/ois-fitting-lab`), credits, in-game date, docked station, difficulty, sector, hull integrity, all 19+ module component slots & health %, and save flags (with quick filters and one-click `failed_hacking_*` cleanup). Creates a `.bak` backup on save and syncs part/module/hull names from `ois-fitting-lab/data/data.json`.
- **Custom Music tab in `ois_launcher.py`**: Manage `assets/music.txt` directly from the launcher — browse/remove tracks, import local `.mp3` files, or add tracks from YouTube URLs/playlists via `yt-dlp` + `ffmpeg` (auto-guarantees `.mp3` extensions and backs up `assets/music.txt` to `oisbugfix_music.txt.bak`). Spotify links are explained as unsupported due to DRM.
- **Time compression hazard & threat override** (`exe, client; Steam`): Hold `Shift` while triggering/running time compression inside a hazard (`0x0040bc71`) or with a threatening vessel nearby (`0x0040beb4`) to override the automatic cancellation.
- **NPC hazard avoidance: restore `0°/360°`-wrapped off-course check and mark asteroid navpoints as `hazard`** (`exe + mod; Steam + GOG`): Replaced `fix_burnvector_travelstate`'s unconditional skip with a PIC `0°/360°`-wrapped `≥45°` off-course check (`0x00517221..0x00517254`, skipping `-1.0` sentinel spam) so NPCs stay on their plotted path instead of drifting straight through asteroid belts after hitting a waypoint. Also promoted `normal`/`stealth`/`warning` navpoints sitting inside asteroid fields (`r ≤ 30 Gm`) to `meshtype=hazard` across all sectors (`apply_data_fixes.py`) so `Pather` applies the `50.0` hazard cost.
- **Detected hacks now broadcast on `RTCOMMS`, respect IFF, deduplicate `PIRACY FINE` emails, and warn the player on screen** (`exe, client; Steam`): Non-pirate ships (including Authorities and law-abiding Traders) previously logged `"Hack detected by vessel, attempt cancelled"` and did nothing else. The `onHackDetected` fallback (`0x00508181`) now deduplicates on `ai->target == attacker`, broadcasts a `SECURITY ALERT!` on `RTCOMMS` (`0x0051a490`) for all ships to see, shows an on-screen warning message, and checks `attacker->isIFFOn()`: with IFF ON it aggros the target (`120 s`) and calls `GameLogic::reportBelligerent(attacker->rego, 1)` once; with IFF OFF it broadcasts the alert without naming or fining you so authorities have to find you.
- **Fix Amos Klein, `SS Platypus`, and `SS Queen Anne's Revenge` mission bugs** (`mod; Steam + GOG`): Added `req=!scc_rachellechevailierconv1done` to clear the Capricorn delivery task (`scc_notes.txt`), fixed `givelicense=pryamid` → `pyramidlogistics` (`scc_rachellechevailier.txt`), fixed Hillary Temkin / `SS Platypus` (`dup_ships.txt`, `dup_timedflags.txt`, `dup_ulencefederation.txt`) to honor `dup_shipdespawn`, `dup_paramedicconv1done`, and `dup_paramedicconv2done` and set `dup_shipdespawn` on either ending (so jumping directly over Tega no longer leaves Officer Bram Harper spawning and attacking you later), and added `req=!has_destroyed_xc-772` to `SS Queen Anne's Revenge` (`wsc_ships.txt`).
- **Remove dead `Send Analytics` option and expand in-game Options** (`exe + mod; Steam + GOG`): Removed `SEND_ANALYTICS` from `ui_mainmenu.txt` (`ois.exe` has no analytics endpoint), shifted the remaining Options checkboxes up, renamed the Main Menu button to `Options [NEW!]`, and added in-game controls for `Name:` (`MULTI_NAME`), `Skip Intro` (`SKIP_INTRO`), `Always Show Menu` (`ALWAYS_SHOW_MENU`), and `Alt Text Rendering` (`ALTERNATE_TEXT`) via `fix_options_menu_extras`.
- **Update main menu News notes** (`exe, client; Steam + GOG`): Renamed the main menu button to `News [NEW!]` and replaced the vanilla `Version 1.0.8` News text and dead Flat Earth Games links (`objects@flatearthgames.com.au` / `objectsgame.com`) with `ois-patcher` v0.4.3 release highlights, GUI update checker info, and GitHub links (`fix_version_notes`).

#### 0.4.3 — Patcher, Tests & Tooling

- **Add cross-platform GUI launcher (`ois_launcher.py`)** (`launcher`): Added a Python/Tkinter launcher (`launch_patcher_linux.sh` / `launch_patcher_windows.bat`) that checks GitHub for newer `ois-patcher` releases, shows install/mod/backup status, applies or restores patches, edits `ObjectsInSpace/objectsinspace.cfg` in a **Game Settings** tab, launches the game, and renders `CHANGELOG.md` in a Markdown preview tab (with `--from-game` support).
- **Clarify code comments** (`patcher`): Minor changes to code comments.
- **Warn before stopping a patch with Ctrl+C** (`patcher`): Cancellation now warns that changes may not have been applied correctly and recommends rerunning the patcher.
- **Expand unit tests** (`tests`) ([Issue #76](https://github.com/l33way/ois-patcher/issues/76), [Issue #77](https://github.com/l33way/ois-patcher/issues/77)): Added tests for the depot fixes, module config rules (`lowpoweruse` exclusion, slot counts, component types, `boost` `AK-XTA-40`, `kijd10`), missing module emails, engineering tab sizes, `fix_brand_new_config_label`, `fix_version_notes`, and `ois_launcher`.
- **Clean up static type-check errors** (`developer tooling`): Fixed errors across tests and tools, including optional PE metadata guards and optional-tool imports.

### [0.4.2] - 2026-11-18

#### Highlights

- **Bring GOG support up to the current client-fix set** (`exe, client; GOG`) ([Issue #64](https://github.com/l33way/ois-patcher/issues/64)):
  - **Technical details:** The GOG `ois.exe` (PE timestamp 1557139745) is the same game compiled separately. In 0.4.1, 25 of the 34 client fixes refused to apply on GOG due to byte mismatches; the patcher recognized the executable by timestamp, not folder contents, and reran those fixes at addresses from [@Olbirion](https://github.com/Olbirion)'s issue table (a Claude-assisted port run on a GOG install by the reporter, where all 34 applied). Every site remained byte-checked before writing. The nine client fixes added since 0.4.1 were initially skipped on GOG pending addresses; server fixes applied on both stores because the server executable is the same, personal-variants executable fixes were skipped on GOG, and Steam remained unchanged at 43/43. `python3 tools/gog/test_gog_port.py` checks the table against the source and fails if a new fix is added without deciding what it does on GOG. That earlier port had not been tested by the author on a real GOG executable, only by the reporter and under a Steam executable stamped as GOG, where ported fixes skipped cleanly.

    With a real GOG executable in hand, the 13 fixes previously skipped on GOG were ported. `tools/gog/align.py` splits both builds into functions, matches them by instruction shape (4,105 of 4,325 matched exactly, with 178 more matched using a sequence diff), and aligns instructions one-to-one to derive each GOG address from a Steam address. Its results agree with all 105 covered hand-made table entries and disagree with none; new entries are in `DERIVED` in `gog_port.py` with that provenance. The translator now handles site tables in module-level constants and skips a server-only branch of a fix. The real GOG run applied 47 client fixes and skipped none; the 34 older fixes matched byte-for-byte, confirming the original table. Across Steam and GOG, all 86 patched regions had aligned counterparts of the same lengths. Under emulation, the patched GOG executable fixed the repair-screen drop, mail selection, config log line, and free-station permission cases, while the stock GOG executable failed those checks, confirming those crashes also exist on GOG. All 49 client fixes are supported across the builds; the real GOG executable applied 47 client fixes with none skipped. *(Not run in the live game on GOG.)*
- **Add a depot to each populated system** (`mod`):
  - **Technical details:** **Depots (mod):** The game has a finished "DP-9 Depot" station class with hull repair (5 credits per repair point), module repair, countermeasure refill and a torpedo rearm, and the docking-screen buttons for them, but no sector file ever placed one. The patcher now adds one depot, 25 Gm from the first listed station, to each of the eleven populated systems (Cansa, Carruthers, Diwali, Galileo, Leo, Magellan, Maru, Parssus, Sagan, Tega, Two Sisters; `OP-DEPOT00` to `OP-DEPOT10`), and adds the four depot buttons to the Enceladus docking screen (the Ceres and Proxima already had them; the Remora is left as it was). The depot loader does not read the emission setting stations use, so how a depot shows on sensors is the one part I could not check from the data; `python3 ois_patcher.py --uninstall` removes them with the rest of the mod.

#### 0.4.2 — Crash & Save Fixes

- **Stop depot hails from crashing the game** (`exe, client`):
  - **Technical details:** **Crash fix (exe, client):** Hailing a depot no longer crashes the game. `PrivateCommsManager::switchTo` sent starbases to the station comms screen but depots (ship type 3) down the conversation path; a depot has no conversation, so `firstValidConversationOption` read through a null pointer when you pressed Enter in the hail list (the crash log pointed at that function, called from the hail list's key handler). A depot now answers like a starbase (the hail list already built its entries the same way). Verified by emulating the branch for every ship type (`tools/comms/test_depot_hail.py`: fails on the stock exe, passes patched) on both Steam and GOG.
- **Load older saves with the renamed LADAR modules** (`exe, client + server`):
  - **Technical details:** **New fix (exe, client and server):** Saves with a LADAR installed open again after the BUG-018 data fix renamed `mkxladara2` to `mkxladr2` and `mkxladarat` to `mkxladrt`. The module lookup (`GameData::getModuleClassWithIdentifier`) now treats the two old ids as aliases of the new ones, so an older save loads with its LADAR in place instead of failing on an unknown module; saves written afterwards use the new ids. Nothing in the save files has to be edited. `python3 tools/save/test_module_alias.py <ois.exe>` runs the real lookup under emulation.
- **Reject repair-screen drops onto empty component slots** (`exe, client`):
  - **Technical details:** **New fix (exe, client):** Fixed a crash in the engineering repair screen when a part is dropped onto an empty slot of the open module (crash log: `ShipInterface::doEngMoveComponent` <- `UI_ModuleRepair::dragOnto`, reported on a touch screen right after unmounting parts and dragging again). The swap reads the destination part's socket class with no null test, and a slot that has just been emptied holds a null pointer. The drop is now refused through the function's own "Dragging component to an invalid slot." exit. `python3 tools/repair/test_eng_move_empty.py <ois.exe>` reproduces the fault on the stock exe and the refusal on the patched one.
- **Ignore invalid mail-terminal email selections** (`exe, client`):
  - **Technical details:** **New fix (exe, client):** The mail terminal no longer crashes when it is asked to open an email that does not exist. `ComputerSystem::selectedEmail` indexed the email list with no bounds check (only -1, "back to the list", was handled); an out-of-range index (or any negative other than -1) is now ignored, the same remedy as the News list. `python3 tools/mail/test_mail_select.py <ois.exe>` runs the real function under emulation.

#### 0.4.2 — Gameplay & Mechanics

- **Add an AUTO target-selection toggle to sensor screens** (`mod`):
  - **Technical details:** **Sensors AUTO button (mod):** The sensor screens had the commands for an AUTO toggle (`SENSOR_SET_AUTO` / `SENSOR_UNSET_AUTO`, state `SENSORS_AUTO`) in the exe and the button lines in the data, commented out by the developers. While AUTO is on the sensor screen keeps the most dangerous contact selected ("Auto-selected new object" in the debug log). The button now sits right of LADAR at x=101 on the Ceres, Proxima, Enceladus and Remora (the Proxima shares the Ceres screens); the old lines sat on top of the LADAR button or inside the waveform display. Switching AUTO on does not turn LINK off by itself, so with both on, AUTO re-selects whenever the most dangerous contact changes. `python3 tools/ui/check_extras.py <game dir>/ObjectsInSpace/mods/oisbugfix` checks the button overlaps nothing.
- **Allow free starbases to require undocking clearance** (`exe, client + server`):
  - **Technical details:** **New fix (exe, client and server):** Starbases that charge no docking fee (`dockcost=0` or none in the sector file: the co-op research bases and a few independents) now ask for undocking permission like every other starbase, free of charge. The game treated a zero fee as "this station has no permission system", so every check answered "you may leave", the docking computer showed an empty page with both buttons greyed out, and nothing could be requested. Six conditional jumps that said "fee is 0, skip the permission records" now fall through: `SpaceStation::requestUndockingClearance` (two), `shipHasUndockingClearance`, `getDockingRequest`, `Ship::undock` (so the permission is removed again when you leave and has to be requested again next visit) and the save-game writer. Jumpgates and depots keep the stock fee of 10 and are untouched, as is the type-3 test in `shipHasUndockingClearance`. `python3 tools/dock/test_free_permission.py <ois.exe>` runs both clearance functions under emulation (stock exe fails the three free-station cases).
- **Make damaged weapon tubes spin up more slowly** (`exe, client + server`):
  - **Technical details:** **New fix (exe, client and server):** Weapon spin-up time now grows as a tube's efficiency drops, the same way reload does. It was computed as `spinuptime * 0.5 * efficiency/100`, so a damaged or low-efficiency launcher spun up *faster* and a boosted one slower - the reverse of every other timed value in the game (`reload * (2 - efficiency/100)`). It is now `spinuptime * 0.5 * (2 - efficiency/100)`; at 100% efficiency nothing changes. All seven places that compute it (the timer start in `ShipModule::runLogic`, `Ship::fireWeapon`, `doSetWeaponTarget`, `getTubeSpinUpPercent`, the two tube summaries and `UI_WeaponTubes::render`) now go through one small stub. `python3 tools/spinup/test_spinup.py <ois.exe>` runs all seven under emulation.
- **Stop autopilot from burning indefinitely after a fast approach** (`exe, client + server`):
  - **Technical details:** **New fix (exe, client and server):** Autopilot no longer keeps burning at the last second of an approach and never docks. When the final-waypoint "decelerate" state got within 0.1 Gm of the waypoint while still faster than 0.3 Gm/s (an approach at 1.3 Gm/s with a strong drive such as the GX Delta at 100%) it logged *"Overshot our mark slightly - too fast. Removing waypoint and coming to a complete stop..."*, emptied the waypoint list and ended the autopilot on the next tick **without switching the main drive off** - and the drive had been burning on that very tick, so it burned forever. That branch now hands over to `Ship::allStop` (the same call as the All Stop key), which turns the ship retro, burns until it has stopped and switches the drive off when it halts. Also, `performAllStopLogic` now treats a speed of 0.3 Gm/s or less as stopped (it used 0.1; the arrival test already accepted 0.3): a very strong drive changes the speed in steps that could hop over a 0.2-wide window and burn back and forth indefinitely, which is why turning it down to 70% helped. `python3 tools/autopilot/test_overshoot_stop.py <ois.exe>` shows both under emulation. *(Found by reading the code; not yet confirmed in a live game - please report if it still happens.)*
- **Keep the Remora RCS unavailable in shops** (`mod`):
  - **Technical details:** **Regression fix (mod):** The Remora RCS (`AP-RCS1`, `modules_npc.txt`) was buyable in shops again: the `basevalue=0` entry listed under 0.4.0 had been removed by a later clean-up while the changelog still claimed it. Restored ([Issue #50](https://github.com/l33way/ois-patcher/issues/50)). The shop only stocks module classes with a `basevalue` of at least 1 (`TradeLocation::addRandomModules`), so 0 keeps it on the Remora but out of the shops. *(The Remora sensor `RM-SNS` is already `basevalue=0`, and the Probe Sensor is deliberately left alone.)*
- **Show the real point-defence hit chance** (`exe, client`):
  - **Technical details:** **New fix (exe, client):** The mechanic/shop's point-defence "Hit Chce" figure now shows the real chance. It was the *average roll* of the module's `hitchance=` dice as a percentage (`((sides+1)/2)*100-100`), so a PDL 101 (1d6) showed 200% and the strongest lasers (1d3/1d4) showed 100%. The PDS hits when its die rolls 1, so the figure is now 100/N rounded (PDL 101: 17%, 1d5 lasers: 20%, 1d4: 25%, SDS 55L: 33%). `python3 tools/pds/test_hitchance.py <ois.exe>` checks it under emulation.

#### 0.4.2 — UI & Text

- **Show torpedo tubes as spinning up while they arm** (`exe, client`):
  - **Technical details:** **UI fix (exe, client):** A torpedo tube that is spinning up now reads `spinning up` (the short weapons-terminal text reads `spinning`) instead of `idle`. Both weapon-state texts tested `isSpinningUp` and then showed the same `idle` string as a tube that was not armed. `tools/ui/test_spinup_label.py` checks the sites, the strings and that the base relocation is kept.
- **Repair the M-Tech M2-SNS schematic connection** (`mod`):
  - **Technical details:** **UI fix (mod):** The M-Tech M2-SNS sensor's repair schematic had a broken line: the one to the upper right chip started at (200,130), empty space under the relay, instead of at the component at (200,70), so it hung in mid-air. It now matches the M1-SNS it was copied from (`compinterfaces.txt`). Found from a player screenshot.
- **Show the full bottom row in the station weapons terminal** (`mod`):
  - **Technical details:** **UI fix (mod):** The station weapons terminal ("Welcome to `station` Weapons Terminal") had its bottom row, the blue status bar with your balance, cut in half. The terminal always draws a 42x24 text grid 6 units below the middle of its screen, which needs a screen at least 204 units tall, but `x8_corridor.txt` gave it 256x192. It is now 272x204 (still 4:3, so the monitor shape is unchanged). Found from a player screenshot at Research Base Gamma; the same two-line change would apply to the trade and upgrade terminals in `x7_trade.txt` if they show the same cut-off.
- **Keep the Commerce Link monitor in the bazaar camera view** (`mod`):
  - **Technical details:** **UI fix (mod):** In the starbase trading room (`x8_bazaar.txt`) the opening camera was far enough to the right that the Commerce Link (contracts) monitor on the left wall was half out of frame, yet still clickable. The room camera moved from x=647 to x=585, inside the room walls (x 395 to 842).
- **Move the Modules-page Buy/Sell button below status text** (`mod`):
  - **Technical details:** **UI fix (mod):** On the mechanic's Modules page the Buy/Sell Module button no longer sits on top of the status text. The text pane starts at y=57 and the button was at y=209, so a long stat list plus "No free `slot` slot for module." and the two-line "Cannot afford this module." ran underneath it; the button is now at y=221, the row the Pods page and the Repair button already use (`ui_x7.txt`).
- **Rate shop sensors using their real specifications** (`exe, client`):
  - **Technical details:** **UI fix (exe, client):** The sensor page of the shop/mechanic is rebalanced to the real sensors. The "Range : 0Gm" line (it read a field sensors never fill in, so every sensor said 0Gm) now shows the sensor's software version instead, "Soft. Ver.: 2" (the `softwareversion=` value in `modules_sensors.txt`: 1 = D2, D4, SL, T9, Probe; 2 = C1, C5, SM; 3 = M1, M2, SQ, T0, RM). "Detect Rng" (the sensor quality) was rated against 0.8 / 1.0 / 1.2 / 1.4 although the real sensors span 0.4-1.3, so none could ever read "V. Good" except the Remora's RM-SNS (quality 5); the cut-offs are now 0.7 / 0.85 / 1.05 / 1.25, chosen to spread the eleven shop sensors as evenly as their tied values allow (V. Bad: D2, D4, T9; Bad: C1, T0; Medium: M1, M2, SL; Good: SM, C5; V. Good: SQ and the RM-SNS). "Sns. Ghsts" was rated from the `ghosttimer` dice against 90 / 115 / 135 / 170 although every real sensor works out to 190-385, so all read "V. Low" and only the Probe Sensor (about 72) read "V. High"; the cut-offs are now 215 / 245 / 310 / 375, again as even as the ties allow (V. High: D2, D4 and the Probe; High: C1, C5; Moderate: SL, SM, SQ, RM; Low: T0; V. Low: M1, M2, T9). Only the labels change, not the sensors. `python3 tools/ui/test_sensor_ratings.py <ois.exe>` rates the real sensors under emulation.
- **Correct solar-wing range ratings** (`exe, client`):
  - **Technical details:** **UI fix (exe, client):** The shop/mechanic's solar-wing "Range" rating was "Bad" for every wing (and "V. Bad" could never appear: its cut-off was below 0). The cut-offs were 1.4 / 1.6 / 1.8 but the four wings have a `range` of 1.05 to 1.35. They are now 1.1 / 1.15 / 1.28 / 1.4, so SLSP AE (1.05) reads V. Bad, SLSP (1.2) Medium, and E SOLAR / E SOLAR MK 2 (1.35) Good. The Gen. Rate rating already spreads over the real wings and is unchanged. Only the label changes. `python3 tools/ui/test_solar_range_rating.py <ois.exe>` runs all four compares under emulation.
- **Correct jump-drive range ratings** (`exe, client`):
  - **Technical details:** **UI fix (exe, client):** The shop/mechanic's jump-drive "Range" rating no longer reads "V. Bad" or "Bad" for every drive. It compared `jumpdistance` with cut-offs of 240 / 280 / 300 / 360, but the nine jump drives only span 160-260, so seven were "V. Bad" and two "Bad". The cut-offs are now 180 / 205 / 225 / 245, giving 1 / 2 / 3 / 1 / 2 drives across V. Bad to V. Good (DVJD-400 V. Bad; DVJD-450 and -500 Bad; DVJD-600, KIJD-140R and -140S Medium; KIJD-140 Good; KIJD-10 and -20 V. Good). Only the label changes, not the drive's range. `python3 tools/ui/test_jump_range_rating.py <ois.exe>` rates the real drives under emulation.
- **Clarify sensor-strength and grappling-arm labels** (`exe, client`):
  - **Technical details:** **UI fix (exe, client):** Shop/mechanic stat labels that misled: a sensor suite's "Strength" rating is now "Detect Rng" (it is how far out the sensor can pick up emissions, not a signal strength), and a grappling arm's "Speed" is now "Use Time" (the number is how long a use takes, so a *lower* figure is the quicker arm - the opposite of how "Speed" reads). Only the label text changes, not the value. `python3 tools/ui/test_shop_labels.py <ois.exe>` checks them.
- **Show each resolution only once in Options** (`exe, client`):
  - **Technical details:** **New fix (exe, client):** Options > resolution no longer takes several clicks per visible change ([Issue #61](https://github.com/l33way/ois-patcher/issues/61)). Windows reports one display mode per refresh rate, so 1920x1080 at 60/75/100/120/144 Hz were five identical list entries; the list now keeps one entry per distinct width x height. The saved `WxH` setting still resolves, so existing config files keep working. `python3 tools/ui/test_resolution_list.py <ois.exe>` shows the list before and after under emulation.
- **Skip blank config lines without suppressing real errors** (`exe, client`):
  - **Technical details:** **Log fix (exe, client):** `Unable to parse line '' in config file` is no longer logged on every launch. The config file ends with a newline, so the loader's last "line" is empty and was reported as unparseable; empty lines are now skipped silently, and a genuinely malformed line is still reported. (The game also rewrites its config file after loading it on every launch; that is stock behaviour and is left alone.) `python3 tools/config/test_config_blank_line.py <ois.exe>` shows both under emulation.
- **Explain which nav computers show nebula danger colors** (`mod`):
  - **Technical details:** **Dialogue fix (mod):** Aki Hasagawa's stealth tips (the "Piloting geekery" talk, `owi_akihasagawa3.txt`) say to make turns inside "blue nebulae only", but the nav screen you start with cannot tell nebulae apart: the nav computers come in three skins and only one draws the three nebula kinds in different colours. The NM/60 (the Ceres MkIII's stock one) and SNM/50 draw every nebula in the same blue, the NM/80, NM/99, SNM/40 and SNM/66 draw everything green, and only the CNM and NV/T computers show safe nebulae pale blue, charged ones purple and deadly ones red and green. Two new lines in Aki's voice (elements 805 and 806) now say so, right after the "blue nebulae only" line, and his follow-up email (`owi_akihasagawaemail1.txt`) gets the same caveat as one more bullet.

#### 0.4.2 — Patcher & Tooling

- **Expand optional personal-variant plugin hooks** (`patcher`):
  - **Technical details:** **Plugin hooks:** `personal_variants.py` can now also define `begin_run`, `post_install`, `status_lines`, `summary_lines`, `uninstall_plan` and `uninstall`, so an optional plugin can ask questions before patching, change data files after the install, report in `--status`, and be undone by `--uninstall`. `DATA_FIXES` in the plugin is merged into the data fixes. An `ImportError` raised inside a plugin is reported instead of being swallowed.
- **Offer an optional verified DLL update** (`patcher`):
  - **Technical details:** **Optional DLL update (`dll_update.py`, now part of the patcher):** the patcher asks whether to update the game's 2018-era DLLs from the [OIS-Update](https://github.com/Voidless7125/OIS-Update) package: if an `OIS-Update` folder is found (next to the patcher, in or beside the game folder, or `OIS_UPDATE_DIR`) it asks to use it, otherwise it asks to download it (about 25 MB). Every file is checked against the package's SHA256 manifest, originals are backed up to `oisbugfix_original_dlls/`, the copy happens after the exe and data fixes, `--status` reports it and `--uninstall` restores the originals. Same as `Patch_OIS.bat` minus the firewall rules, repair shortcut and install ping. `--dll-update` says yes without asking, `--no-dll-update` never asks; `--yes` alone does not opt in. `python3 tools/dll/test_dll_step.py` tests it offline; the download path was also run once against the real package.

#### Docs & Versioning

- **Clarify patcher scope and DLL-update caveats** (`docs`):
  - **Technical details:** README and SECURITY.md reworded: what the patcher touches, why it is a script, and the DLL update's caveats.
- **Mark development builds so they sort before releases** (`versioning`):
  - **Technical details:** development builds are marked `X.Y.Z_devN`; a dev build sorts before its own release.

---

### [0.4.1] - 2026-10-15

#### 0.4.1 — Patcher & Tooling

- **Load optional personal patch plugins** (`patcher`): Added dynamic loading of `personal_variants.py` (if present) to allow custom executable and data patches without modifying the core files or maintaining hard forks.
- **Warn on non-standard branches** (`patcher`): The patcher now detects if you are on a non-standard or personal fork/branch and displays a warning to prevent accidental updates from mismatched upstreams.
- **Make room for larger community mods** (`exe, patcher`): Increased the `.ptch` section allocation to `0x1000` to comfortably accommodate larger community mods.
- **Improve Windows launch and update notices** (`patcher`): `ois_patcher.py` can now be launched directly by double-clicking it in Windows File Explorer and waits for a keypress before closing the console window, and automatically detects the active fork's `origin` remote URL for update notices.

#### 0.4.1 — Crash & Save Fixes

- **Keep NPC ships' IFF and reactors in their intended state** (`exe, client + server`): Some NPC ships no longer turn up with their IFF off ("Unknown" in red on the nav map) and their reactors switched off, as Leslie Garbut's *SS Jolly Rancher* did in the intro on some machines. `ShipBehaviour`'s "stealthy" byte (+0x160) was set to 1 for pirates and `stealthy=true` ships but never cleared otherwise, and the constructor leaves it as whatever the heap held, so any non-zero leftover made the ship run dark. The constructor now zeroes it (and +0x15C). Found with a debug-log diagnostic that showed the IFF flag changing 1 → 0 inside the AI update (reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Prevent station-return crashes on long-running saves** (`exe, client`): Fixed a crash to desktop when returning from a station to the player ship on saves played for some time ([Issue #58](https://github.com/l33way/ois-patcher/issues/58) — reported by [@ABadChoice](https://github.com/ABadChoice)). `PresentationInterface::update` previously ran `Room::runLogic` (queueing deferred Cocos2d-x `RenderTexture` draw commands for station monitors) *before* `runFullFadeLogic` destroyed the outgoing room's screens on the same frame, and `Room::runLogic` updated screens before `RoomObject::render` state/visibility rebuilds. Both ordering bugs are now fixed so destroyed `ScreenInterface` objects are never drawn after free.

---

### [0.4.0] - 2026-10-03 ([PR #33](https://github.com/l33way/ois-patcher/pull/33) by [@Voidless7125](https://github.com/Voidless7125))

Unless otherwise noted, the fixes below were reported and fixed by [@Voidless7125](https://github.com/Voidless7125) in [PR #33](https://github.com/l33way/ois-patcher/pull/33).

#### 0.4.0 — Gameplay & Mechanics

- **Let point-defence destroy incoming torpedoes** (`exe, client + server`): The point-defence laser (`PDS`) can now destroy incoming torpedoes as stated in the Infopedia, prioritizes weapons (excluding the owner's own or already-destroyed ordnance), and still targets ships only when their IFF is off ([Issue #51](https://github.com/l33way/ois-patcher/issues/51)).
- **Stop stocking NPC-only modules in shops** (`mod`): NPC-only modules (`AP-RCS1` Remora RCS and `Probe Sensor` in `modules_npc.txt`) now have `basevalue=0` so they are no longer stocked in station shops ([Issue #50](https://github.com/l33way/ois-patcher/issues/50)).
- **Apply power modifiers consistently to battery drain** (`exe, client + server`): Power drain shown on the Power Management screen/power bar and the power actually drawn from the batteries now agree: component `powermodifier` percentages are applied to both, and active modules no longer add their idle drain on top of their active drain ([Issue #37](https://github.com/l33way/ois-patcher/issues/37)). *Note: Batteries will drain faster on ships whose components carry a positive power modifier, matching the "Actual" figure already shown on module screens.*
- **Use actual jump range in nav-map distance colors** (`exe, client`): Nav map sector distance color (`Dist.`) now compares against `ShipModule::getCurrentJumpRange` (base range × efficiency) rather than base range alone, so jump drives above 100% efficiency no longer show reachable sectors in red *(no issue opened; found & fixed directly in PR #33)*.
- **Retro-burn after autopilot overshoots** (`exe, client + server`): Autopilot no longer burns *away* from its destination after overshooting it with a fast engine (e.g., GX Delta at 100%); it now checks the dot product of velocity and waypoint vector to orient a proper retro burn *(no issue opened; found & fixed directly in PR #33)*.
- **Stop autopilot from burning at top speed** (`exe, client + server`): Autopilot in the "accelerate to final waypoint" state now uses a `1e-5` float tolerance (matching intermediate waypoints) when comparing current speed to top speed, preventing the main drive from continuously burning at top speed and draining the batteries *(no issue opened; found & fixed directly in PR #33)*.

#### 0.4.0 — Crash & Save Fixes

- **Keep standalone scenarios from overwriting campaign saves** (`exe, client`): Docking or jumping in stand-alone scenarios (Convoy Attack, Survival, Stealth, Escape, Defend, quickstart, etc.) no longer auto-saves over campaign Save Slot 1; auto-save now checks for `scenariocat=story` *(no issue opened; found & fixed directly in PR #33)*.
- **Restore original `.COM` deletion behavior** (`exe, client`): Reverted the 0.3.0–0.3.8 behavior where the mail-terminal `DEL` command could delete `.COM` commands, restoring original game behavior (`"cannot delete system file"`) while keeping the crash fix for extensionless arguments like `DEL DEL`, `DEL DIR`, or `DEL VIEW` ([Issue #32](https://github.com/l33way/ois-patcher/issues/32)).

#### 0.4.0 — UI & Text

- **Prevent News errors from reading invalid memory** (`exe, client`): Pressing Enter on the News list with nothing selected (`slot -1`) no longer reads out-of-bounds heap memory to print `"Invalid article number: 747614849"` ([Issue #47](https://github.com/l33way/ois-patcher/issues/47)). *(Note: The missing first-article selection marker on initial open is not changed.)*
- **Keep long PDS names clear of the ENABLE button** (`exe, client`): Long point-defence manufacturer + model names (e.g., `"Pritchard PSL 10X"`) no longer wrap onto a second line and overlap the `ENABLE` button on the 16-column PDS panel; when combined length exceeds 15 characters, only the model name is printed ([Issue #46](https://github.com/l33way/ois-patcher/issues/46)).
- **Link console Weapons and Cargo tabs to helm status** (`mod`): Console `Weapons` and `Cargo` tabs on the Enceladus, Ceres/Proxima, and Remora now carry `linkto=helm` so they properly show helm damage static and offline states alongside the other console tabs ([Issue #45](https://github.com/l33way/ois-patcher/issues/45)).
- **Show complete bottom rows in the Infopedia** (`mod`): The Infopedia article list and adjacent text pane (4:3 and 16:9 layouts) are trimmed to a whole number of rows (`235` / `259` units) so the bottom row is no longer sliced in half ([Issue #40](https://github.com/l33way/ois-patcher/issues/40)).
- **Correct ship-terminal power units and drain text** (`exe, client`): Ship terminal `STATUS`, `POWER`, and ship-text lines now display units as `kw` instead of `mw` to match the power screen and power bar, and `STATUS` "Current Power Drain" now prints actual power drain instead of power generation ([Issue #38](https://github.com/l33way/ois-patcher/issues/38)).
- **Hide nonfunctional Comms Download / Sync buttons** (`mod`): Cleared `hasmenu=true` on the square (192×192) Comms Download / Sync terminal on the Enceladus and Proxima (matching the Ceres III) so dead `?` (help) and log buttons are no longer shown ([Issue #31](https://github.com/l33way/ois-patcher/issues/31)).
- **Select the first visible intercom conversation option** (`exe, client`): Forced/intercom conversations (such as Asterin Allas) now initialize selection using `firstValidConversationOption()` instead of hardcoded option `0`, so pressing Enter immediately works even when option `0` is hidden by story flags *(no issue opened; found & fixed directly in PR #33)*.
- **Show module welcome emails and manufacturer/model names** (`exe + mod`): Buying a module at Mechanixx now queues its unused `email=` welcome message (present in 71 module files) for your next comms sync, and the 56 shared category emails now include the specific manufacturer and model name in their opening line *(no issue opened; found & fixed directly in PR #33)*.
- **Correct spelling, grammar, and a reward token** (`mod + in-place assets`): Applied ~450 spelling and grammar corrections across ~320 text files (dialogue, emails, news, and info pages), including fixing the broken `$amonut` reward token in `passengers.txt`. Because the game engine ignores mod folders for `news_*` and `info_*` files, those 179 files are patched in place in `assets/` with untouched backups saved in `oisbugfix_original_assets/` and restored by `--uninstall` *(no issue opened; found & fixed directly in PR #33)*.

---

### [0.3.9] - 2026-10-03 ([PR #43](https://github.com/l33way/ois-patcher/pull/43) by [@l33way](https://github.com/l33way))

- **Restore station-terminal clicks and beeps** (`exe, client`): Station terminal beeps (docking computer, wire/commodities, contracts, and other terminals) stopped playing in 0.3.8 because nearly all terminal button beeps attach to the player's own ship while typing clicks attach to the station ([Issue #35](https://github.com/l33way/ois-patcher/issues/35), [Issue #21](https://github.com/l33way/ois-patcher/issues/21) — reported by [@Voidless7125](https://github.com/Voidless7125)). `SoundEngine::playSound(Ship*)` now plays sounds belonging to the active listener ship, `currentlyBoardedShip`, *or* the player's own ship (`*(g_gameData+0xd0)`), so all station clicks and beeps play reliably.

---

### [0.3.8] - 2026-10-01 ([PR #34](https://github.com/l33way/ois-patcher/pull/34) by [@l33way](https://github.com/l33way))

- **Prevent monitor crashes after hull destruction** (`exe, client`): Fixed a crash when clicking or backing out of a monitor in the moments after the player ship's Primary Hull is destroyed ([Issue #22](https://github.com/l33way/ois-patcher/issues/22) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Keep docking and stationary labels separate** (`exe, client`): Fixed `"docking"` and `"stationary"` drawing on top of each other on the ship status screen during the docking phase ([Issue #23](https://github.com/l33way/ois-patcher/issues/23) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Keep Admin Terminal clicks and beeps consistent** (`exe, client`): Fixed station Admin Terminal typing clicks and `[change details]` beep swapping depending on whether you loaded at the station or walked over from your ship ([Issue #21](https://github.com/l33way/ois-patcher/issues/21) — reported by [@Voidless7125](https://github.com/Voidless7125)). *(Refined in 0.3.9 via [#35](https://github.com/l33way/ois-patcher/issues/35)).*
- **Align Enceladus airlock button click targets** (`mod`): Moved the Enceladus Inner and Outer airlock door button click-colliders up by 1–2 units to align with the drawn button plates ([Issue #25](https://github.com/l33way/ois-patcher/issues/25) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Align the Enceladus Dock Con Undock button** (`mod`): Fixed the Enceladus Dock Con screen `"Undock"` button sitting 30px left of alignment (`x=128` -> `x=158`) with the `JUMP` button above it ([Issue #26](https://github.com/l33way/ois-patcher/issues/26) — reported by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.3.7] - 2026-09-26 ([PR #28](https://github.com/l33way/ois-patcher/pull/28) by [@l33way](https://github.com/l33way))

- **Show the final keybinding row** (`exe, client`): Fixed the last keybinding row (`"Decrease Main Drive Power"`) being impossible to scroll into view in the PDA and main-menu Input Configuration lists, and removed a stray leading space in its label ([Issue #27](https://github.com/l33way/ois-patcher/issues/27) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Allow mouse-wheel zooming out of cabin close-ups** (`exe, client`): Enabled scrolling up with the mouse wheel to zoom back out of non-screen cabin close-ups—the Ceres Mk III cabin posters, Enceladus cabin desk PC, and Proxima equivalent ([Issue #24](https://github.com/l33way/ois-patcher/issues/24) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Refresh the mail list after deleting an email** (`exe, client`): Quitting the PC terminal's `MAIL` app right after deleting an email no longer leaves a frozen pre-delete copy of the email list on screen.

---

### [0.3.6] - 2026-09-24 ([PR #19](https://github.com/l33way/ois-patcher/pull/19) by [@l33way](https://github.com/l33way))

- **Clarify the commodities-space error message** (`exe, client`): Fixed a garbled error message on the Commodities Trading Terminal when buying radiation-shielded or temperature-controlled goods without enough free specialized pod space ([Issue #17](https://github.com/l33way/ois-patcher/issues/17) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Reject unsupported engineering component moves** (`exe, client`): Fixed an out-of-bounds read crash when dragging an installed addon component between slots on the engineering repair screen ([Issue #16](https://github.com/l33way/ois-patcher/issues/16) — reported by [@Voidless7125](https://github.com/Voidless7125)). *(Cleanly rejects the unimplemented move without re-enabling disabled shield/adapter content.)*
- **Disconnect LAN clients before quitting** (`exe, client`): Fixed `"Quit to OS"` and `"Quit to Menu"` failing to disconnect and close the game when clicked as a connected LAN client.

---

### [0.3.5] - 2026-09-12 ([PR #15](https://github.com/l33way/ois-patcher/pull/15) by [@l33way](https://github.com/l33way), [PR #12](https://github.com/l33way/ois-patcher/pull/12) by [@Voidless7125](https://github.com/Voidless7125))

- **Preserve docking state during Full Stop** (`exe, client`): Triggering Full Stop while docked no longer clears the ship's docking-process state field, preventing the exploit where ships could start their reactor and fly away without paying undocking fees or closing the airlock ([Issue #11](https://github.com/l33way/ois-patcher/issues/11) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Load saves with retired module IDs** (`exe, client`): Loading a save (or ship file) that references a retired/unresolvable module ID—including saves made prior to v0.3.3's LADAR ID shortening—no longer crashes with a null-pointer dereference or hangs from a 339-byte stream desync; the ship now loads cleanly with that module slot empty ([Issue #13](https://github.com/l33way/ois-patcher/issues/13) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Improve code readability and maintainability** (`developer tooling`): Refactored code structure for readability and maintainability ([PR #12](https://github.com/l33way/ois-patcher/pull/12) by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.3.4] - 2026-09-02 ([PR #10](https://github.com/l33way/ois-patcher/pull/10) by [@l33way](https://github.com/l33way))

- **Improve patcher setup and recovery** (`patcher`) (credit to [@Voidless7125](https://github.com/Voidless7125)):
  - **Auto-detect game installs** (`patcher`): Running `python ois_patcher.py` with no arguments now locates Steam (and best-effort GOG) installs automatically.
  - **Add `--uninstall` and `--status` flags** (`patcher`).
  - **Restore and update older patched installs** (`patcher`): Re-running the patcher against an older patched install automatically restores from `.original-backup` and applies the new version.
  - **Check upstream for updates before patching** (`patcher`): `git clone` checkouts now check upstream for newer commits before patching.
  - **Validate files and isolate install warnings** (`patcher`): Validates PE headers and file writability before touching disk, and isolates `ois_server.exe` and mod-install warnings.

---

### [0.3.3] - 2026-09-01 ([PR #9](https://github.com/l33way/ois-patcher/pull/9) by [@l33way](https://github.com/l33way))

- **Restore missing GRA 5 grappling-arm components** (`mod`): Fixed the `GRA 5` grappling arm missing 8 of 10 components (installing broken and unsellable) when rolled in Stealth or Low Power Use condition ([Issue #7](https://github.com/l33way/ois-patcher/issues/7) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Align the six LADAR repair-screen configurations** (`mod`): Fixed 6 LADAR modules (`MKX-LADAR-A-2`, `MKX-LADAR-A-T`, `MTL-C100`, `MTL-C150`, `MTL-CC`, `TBL-B42`) displaying every component shifted one slot off on the repair screen due to a stray leading burner value in their `configuration=` arrays ([Issue #7](https://github.com/l33way/ois-patcher/issues/7) — reported by [@Voidless7125](https://github.com/Voidless7125)).
- **Prevent LADAR identifier truncation crashes** (`mod`): Fixed `MKX-LADAR-A-2` (`mkxladara2`) and `MKX-LADAR-A-T` (`mkxladarat`) crashing the game on equip due to their 10-character identifiers truncating inside a fixed 10-byte network packet field (reported by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.3.2] - 2026-08-31 ([PR #8](https://github.com/l33way/ois-patcher/pull/8) by [@Voidless7125](https://github.com/Voidless7125))

- **Fix mod versioning and the release workflow** (`patcher`): Fixed mod versioning and updated the GitHub Actions release workflow (authored by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.3.1] - 2026-08-30 ([PR #3](https://github.com/l33way/ois-patcher/pull/3) by [@l33way](https://github.com/l33way))

- **Fix the second Pirate Hunt crash cause** (`exe, client + server`): Fixed a second, independent Pirate Hunt crash cause on both `ois.exe` and `ois_server.exe` where a `"duplicate ship-sets"` log call passed only 2 arguments to a 3-specifier format string ([Issue #2](https://github.com/l33way/ois-patcher/issues/2) — reported by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.3.0] - 2026-08-30 ([PR #1](https://github.com/l33way/ois-patcher/pull/1) by [@l33way](https://github.com/l33way))

- **Patch the co-op server executable for Pirate Hunt** (`exe, server`): Extended patching to `ois_server.exe` (the co-op server binary) to fix the Pirate Hunt spawn-selection bounds-check crash for co-op hosts and clients ([Issue #2](https://github.com/l33way/ois-patcher/issues/2) — reported by [@Voidless7125](https://github.com/Voidless7125)).

---

### [0.2.0] - 2026-08-30

- **Fix the background-NPC unknown-mesh error** (`mod`): Fixed an `"unknown mesh"` error for background NPCs wearing a specific beard style caused by a one-field typo in character-cosmetics data.
- **Silence unknown-room log spam** (`exe, client`): Silenced `"Unknown room"` `[ERROR]` log spam when cycling past a ship's last room.
- **Prevent a PDA crash during portrait rendering** (`exe, client`): Fixed a rare crash when opening the PDA at the exact instant a character's portrait is mid-render inside `libcocos2d.dll`.

---

### [0.1.0] - 2026-08-28

First packaged release.

#### 0.1.0 — Crash & Save Fixes

- **Prevent the Pirate Hunt spawn-selection crash** (`exe, client`): Fixed the scenario ship spawn-selection bounds-check crash.
- **Keep extensionless Mail/PC `DEL` commands from crashing** (`exe, client`): Fixed the terminal crash when the command is invoked without a file extension.

#### 0.1.0 — Gameplay & Mechanics

- **Stop music playback from permanently failing after track changes** (`exe, client`): Fixed the failure loop caused by leaked FMOD sound handles.
- **Fix ship steering and burn-vector updates** (`exe, client`): Fixed steering/burn-vector recompute and log spam (~125 times/sec) across three separate causes.
- **Load the co-op "Escort: Make a Break" scenario** (`mod`): Fixed a one-character include typo that prevented the scenario from loading.

#### 0.1.0 — UI & Text

- **Remove invalid hairstyle tokens from NPC data** (`mod`): Removed dead hairstyle tokens listed after helmets/headgear in 13 NPC files that caused `"CLASH between additions"` log spam on boot.

---

## Investigated & Left Unchanged (`wontfix` / Original Design)

In keeping with the project's scope of only fixing unambiguous bugs rather than altering original design or layout choices without proof of unintended behavior, the following reported issues were investigated and intentionally left unchanged:

- **LADAR modules excluded from station shops:** Confirmed via disassembly to be an intentional hardcoded developer filter in the shop generator rather than a data bug.
- **Text overflowing in module/ship view** ([Issue #14](https://github.com/l33way/ois-patcher/issues/14) — reported by [@Voidless7125](https://github.com/Voidless7125)): Closed as `wontfix` because this is how the original game UI was written and there is no evidence the developers intended different behavior.
- **PDA "Switch tabs for current screen" text/unbound label going off screen** ([Issue #30](https://github.com/l33way/ois-patcher/issues/30) — reported by [@Voidless7125](https://github.com/Voidless7125)): Closed as `wontfix`.
- **Deleting `.COM` commands with `DEL` in the mail terminal** ([Issue #32](https://github.com/l33way/ois-patcher/issues/32) — reported by [@Voidless7125](https://github.com/Voidless7125)): Closed as `wontfix` (and reverted in v0.4.0); the original game only ever responds `"cannot delete system file"`.
