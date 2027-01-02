# Sensors, Waveforms & Sensor Ghosts Guide

How the **Sensors** screen, **0–1600 waveform**, and **sensor ghosts (`?`)** actually work in *Objects in Space* (verified directly from `ois.exe` and `assets/modules_sensors.txt`), plus the fixes included in `ois-patcher`.

---

## 1. Reading the Waveform Graph (`0` – `1600`)

The bottom of the Sensors screen displays a frequency spectrum from **`0` to `1600`**.

- **Spikes** represent detected emissions.
- **Spike height** represents signal strength — taller spikes mean stronger emissions and are more likely to come from a real ship.
- **Multiple spikes** across different frequencies usually indicate a real vessel running multiple systems.
- **Single spike** contacts are often sensor ghosts (false readings), though a heavily running-dark ship could also show very little.

### Left-Hand Module Labels

| Label | Meaning |
|---|---|
| **`HIST`** | Showing the best/strongest **historical** waveform recorded for this contact (not live) |
| **`LIVE`** | Contact is currently visible to your sensors |
| **`IFF`** | Target's IFF transponder is broadcasting (always lit for stations/beacons) |
| **`REAC`** | Reactor is powered on (ghost band: **~1100**) |
| **`RCS`** | Reaction control thrusters are powered on |
| **`DRVE`** | Main drive is powered on (ghost band: **~190**) |
| **`JMPD`** | Jump drive is powered on |
| **`WEAP`** | Weapons are powered on (ghost band: **~1520**) |

### Controls

- **`LINK`** — Keeps the selected contact's waveform displayed on the Sensors screen while you switch screens.
- **`HIST`** — Toggles between the live waveform and the strongest historical waveform recorded.
- **`AUTO`** — Automatically manages sensor tracking.
- **`*` / `VE` / `ST` / `NA`** — Filter the contact list by All, Vehicles, Stations, or Natural objects.

> **Under the hood:** On real ships, the left-hand labels read the target ship's actual module power states (`0x50e609..0x50e710`), not an FFT of the waveform graph.

---

## 2. How Sensor Ghosts Work (`?` / `Possible`)

When your sensors run in space, the game occasionally spawns a **sensor ghost** (false anomaly). Under the hood (`Ship::addSensorGhost`, `0x516020`):

- **No backing ship object** (`realObject == NULL`).
- **Single fake spike** randomly chosen from 5 frequency bands (with `2d4 - 4` jitter, clamped to `[2, 1598]`):
  - `1100` (lights **`REAC`**)
  - `800` (no label)
  - `190` (lights **`DRVE`**)
  - `1520` (lights **`WEAP`**)
  - `76` (no label)
- **Fake strength:** `max(3, 9d6 - 10)` (range `3–44`, average `21.5`).
- **Fake speed:** 50% chance of `0.00 Gm/s`, 50% chance of `0.00–0.99 Gm/s`.
- **Fake heading:** random `0–359°`.

---

## 3. Vanilla Bugs & `ois-patcher` Fixes

### Bug 1: `RCTR:` leaked real ships vs ghosts on the Nav Map
In vanilla (`0x4f7c71`), the Nav Map checks `contact->realObject`:
- Sensor ghosts have `realObject == NULL`, so they **always** showed `RCTR: unknown`.
- Real ships have a backing object, so even as an unidentified `?` (`Sol.: 0%`, `LDT.: 64s ago`), they still leaked **`RCTR: active`** or **`RCTR: inactive`**.

**Fix (`fix_navmap_rctr_unknown_for_unidentified`):** While a contact is still being identified (`analysisTimeRemaining > 0`), the Nav Map now shows **`RCTR: unknown`** unless your sensors have actually detected reactor activity (`REAC`). Once identified, it shows the real state normally.

### Bug 2: Sensor ghosts spawned too close to be believable
In vanilla (`0x515668..0x515696`), ghost distance is hardcoded to **`8d10 + 35` Gm** (`43–115 Gm`, average `79 Gm`) — regardless of what sensor suite you have installed, and much closer than normal ship detection range (~200–350 Gm).

**Fix (`fix_sensor_ghost_range`):** Scales ghost spawn distance to your installed sensor suite:
```
distance = (8d10 + 35) * 3.0 * sensorquality * (efficiency / 100.0)
```
Floored at **`43 Gm`** so badly damaged sensors never spawn ghosts inside your ship.

### Example Ghost Spawn Ranges (at 100% sensor efficiency)

| Sensor | `sensorquality` | Vanilla Range | Patched Range |
|---|---|---|---|
| D2-SNS | `0.4` | 43–115 Gm (avg 79) | 52–138 Gm (avg 95) |
| D4-SNS / T9-SNS | `0.6` | 43–115 Gm (avg 79) | 77–207 Gm (avg 142) |
| C1-SNS / T0-SNS | `0.8` | 43–115 Gm (avg 79) | 103–276 Gm (avg 190) |
| M1-SNS | `0.9` | 43–115 Gm (avg 79) | 116–311 Gm (avg 213) |
| M2-SNS / SL-SNS | `1.0` | 43–115 Gm (avg 79) | 129–345 Gm (avg 237) |
| SM-SNS | `1.1` | 43–115 Gm (avg 79) | 142–380 Gm (avg 261) |
| C5-SNS | `1.2` | 43–115 Gm (avg 79) | 155–414 Gm (avg 284) |
| SQ-SNS | `1.3` | 43–115 Gm (avg 79) | 168–449 Gm (avg 308) |

---

## 4. Sensor Module Reference (`assets/modules_sensors.txt`)

| Sensor | `sensorquality` | `ghosttimer` | `analysistime` | `softwareversion` |
|---|---|---|---|---|
| D2-SNS | `0.4` | `10d32+32` | `12d4+10` | `1` |
| D4-SNS | `0.6` | `10d32+32` | `12d4+10` | `1` |
| T9-SNS | `0.6` | `22d32+32` | `6d4+8` | `1` |
| C1-SNS | `0.8` | `12d43` (`12d32+43`) | `10d4+10` | `2` |
| T0-SNS | `0.8` | `22d32+14` | `6d4+10` | `3` |
| M1-SNS | `0.9` | `22d32+32` | `6d4+8` | `3` |
| M2-SNS | `1.0` | `22d32+32` | `6d4+8` | `3` |
| SL-SNS | `1.0` | `14d32+32` | `9d4+10` | `1` |
| SM-SNS | `1.1` | `14d32+32` | `10d4+10` | `2` |
| C5-SNS | `1.2` | `12d32+43` | `10d4+10` | `2` |
| SQ-SNS | `1.3` | `14d32+32` | `8d4+10` | `3` |
