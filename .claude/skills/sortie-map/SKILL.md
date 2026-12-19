---
name: sortie-map
description: Draw one il2_korea_stats sortie in its map context (the front and influence areas, airfields, the escape band past the front, the aircraft's track and events - takeoff, landing, gun bursts, releases, hits taken and given, air and ground kills, assists, loss, bailout, disconnect - where it came down, and the capture depth, chance and roll) with the one standard script, so every map looks the same. Use it whenever the maintainer asks to "draw", "plot" or "map" a sortie, to show where a pilot landed, ditched, bailed out or was captured, or to check a capture, ditching or front-line question on stats.yalu.info or local data.
---

# Sortie map

One script draws every sortie map: `.claude/skills/sortie-map/scripts/sortie_map.py`. Don't write a new plotting
script for a sortie map, and don't restyle one by hand: change the house style constants at the top of that script
(colours, sizes, markers), so every later map follows. Everything on the map comes from il2ks's own replay of the log:
the areas and airfields, the timeline positions, outcome, fate, loss, killer, and the capture depth, chance and roll
(`capture.py`). A map therefore shows what il2ks decides with the code as it is now, which may differ from what a
deployed site shows on an older version.

## 1. Find the log

- **Local data**: `.il2ks-data/archive/YYYY/MM/` (our ingested archives) or the folders under `sample_data/`.
  `sample_data/` holds real player data and was wiped once: **copy the file to the session's scratchpad first** and
  point the script at the copy. Never write into `sample_data/` or the repo.
- **A stats.yalu.info sortie** (`/sorties/<id>/`): the site's ids are its own database's, not in the log. Read the
  sortie page for the pilot, aircraft and spawn time, and the mission page for its start (UTC) and the sortie's
  "Time" column (mission time of the spawn). Log file names carry the **server's local start time**: Yalu Express runs
  on UTC-5 (mission 215 started 22:27 UTC, file `missionReport(2026-12-18_17-27-01)[0].txt.zip`). Without the log,
  ask the maintainer for it; there is nothing to draw from the site's pages.
- A mission can also be a folder of `[N].txt` parts: pass the folder.

## 2. Draw

From the il2_korea_stats repo root (matplotlib and shapely are not project dependencies, `--with` adds them):

```bash
uv run --with matplotlib --with shapely python .claude/skills/sortie-map/scripts/sortie_map.py \
  --log "<scratchpad>/missionReport(2026-12-18_17-27-01)[0].txt.zip" \
  --pilot Kemnilov --at 23:17 \
  --title "Sortie 5745: Kemnilov's IL-10, mission 215 (2026-12-18)" \
  --out "<scratchpad>/sortie_5745_map.png"
```

- `--pilot`: the name as in the log (`NAME:`). A wrong name lists the mission's pilots.
- `--at`: the spawn as mission time (`h:mm:ss` or `m:ss`); the nearest spawn of that pilot wins. Or `--nth N` for the
  pilot's n-th sortie of the mission. With several sorties and neither, the script lists their spawn times.
- `--title`: name the site's sortie id when there is one.
- `--out`: a PNG in the scratchpad, never in the repo.
- `--hide a,b` / `--only a,b`: leave layers out, or draw only these (the areas always show). Draw everything first;
  thin it when a spot gets crowded or the question is narrower (`--hide guns,wheels,hits_given`,
  `--only track,downed,end,band`). The layers are listed below and in `LAYERS` at the top of the script.

It prints the path, the summary (also drawn under the map) and how many marks each layer got. Draw only the sortie asked about; add
others only when asked.

## 3. Look at it, then hand it over

Open the PNG (Read) and check it before showing it: labels that collide, a zoom that cuts something off, a band or area
that looks wrong, a track that stops before the end ring (the aircraft's ID was taken for reused too early). The log has
no continuous track (TD-08): the line joins every logged position of the aircraft (its spawn, damage taken, gun bursts,
releases, rockets, wheels, takeoffs, landings, its sortie end; its pilot bot's bailout and removal), straight between
them. Kill, assist and hit-given marks sit at the **target's** position, which can be far from the aircraft and, for a
late assist, long after the sortie; they're never part of the track, and the zoom ignores what comes after the sortie.

Give the maintainer the PNG's full path and two or three lines on what it shows (where it came down, own or enemy
ground, how far past the front, captured or not and why).

## What the map shows

- **Left, "Front"**: both sides' enabled influence areas (AType 13/14) at the end of the log, every airfield (AType 9)
  in its side's colour, the track, the loss and where it ended.
- **Right**: the zoom on the sortie (square, around everything up to a minute after its end) with every layer, and
  mission-time labels on the big events (one label per spot, "33:30 17 ground kills").
- **Under the map**: the summary (spawn and end, outcome, pilot, flight time, loss and cause, damage taken, kills,
  rounds and releases, who got the kill and how, the capture line) and the legend of the layers that have marks.
- **Hatched band**: the enemy's ground within `1 / capture_chance_per_km` km of the pilot's own area (5 km at the
  default 0.2 per km). There a capture is a roll against the chance (20% per km past the line); beyond it, certain. The
  band is drawn from the pilot's own area outward, which matches il2ks's depth (distance to the enemy area's edge)
  along the front.
- The capture line: the depth, chance and seeded roll il2ks used, or "not down on enemy ground" (own, contested or
  nobody's ground is never a capture).

### Layers

| Layer | Source | Mark |
|---|---|---|
| `band`, `airfields` | areas, AType 9 | hatched enemy ground, side-coloured triangles |
| `track` | the aircraft's raw lines (see above) | thin line |
| `guns`, `stores`, `rockets` | AType 24, 25, 26 of the aircraft and its turrets | small dots, squares, arrows |
| `wheels` | AType 30/31 | small hollow circles |
| `spawn`, `takeoff`, `landing`, `repaired` | timeline | square, triangles, plus |
| `hits_taken` | timeline hit rows (bursts over `hit_min_damage`), placed on the track at their tick | filled circle in the attacker's side colour, area ~ damage |
| `hits_given` | timeline hit rows, placed at the damaged target (that tick's AType 2) | hollow circle in the target's side colour |
| `kills_air`, `kills_ground`, `assists`, `friendly_fire` | the mission's kill list (credits of this sortie) | star, plus, thin plus, star; target's side colour |
| `downed`, `pilot`, `bailout`, `disconnect` | timeline (loss incl. ditching, crew death, bailout, left the server) | X, hexagon, diamond, x |
| `end` | timeline `sortie_end` | hollow ring |
| `times` | the events above | mission-time labels |

A new kind of mark goes into `LAYERS` (and `marks()`), never into a one-off script.
