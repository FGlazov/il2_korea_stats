# 18 Maps

Interactive maps on three pages (maintainer, 2026-12-20): the **front** on the home page, **how a sortie unfolded** on the sortie
page, and **kill hot spots** on the mission page. The background is the real Korea theatre, drawn in the browser from a **map
pack** that the server owner installs. il2ks never ships the map data itself.

## Requirements

| ID | Requirement | Status |
|---|---|---|
| FR-WEB-30 | **Home page front map**: a big map of the latest mission (the running one while live) with its areas coloured by side (the borders between them are the front) and its airfields coloured by owner. A caption names the mission and links to it. | `[DECIDED]` (maintainer 2026-12-20), layout `[PROPOSED]` |
| FR-WEB-31 | **Sortie map**: the sortie's key events from its timeline (spawn, takeoff, hits given and taken, kills, assists, damage, shot down, bailout, landing, end) as markers at their positions, with the time since spawn; a line joins them in order, with arrows pointing the way the sortie went (maintainer 2026-12-20). The line is **not a flight path** (TD-08: positions only on key events) and is drawn dashed; the legend says so. Clicking a marker shows its time and what happened. The mission's areas are drawn faintly behind. | `[DECIDED]` (maintainer 2026-12-20), details `[PROPOSED]` |
| FR-WEB-32 | **Mission hot spots**: where the mission's kills happened, as a heat map that turns into one dot per kill when zoomed in (air and ground kills told apart). Kills = the kill credits that `MissionResult.kills` holds (at least one side a player; AI victims included), without assists, kill lines nobody is credited for (AID -1: a crash) and fences. The mission's areas are drawn faintly behind. | `[DECIDED]` (maintainer 2026-12-20), details `[PROPOSED]` |
| FR-WEB-34 | **Hot spots page** (maintainer 2026-12-20: "Yesterday's hot spots", "Last week's hot spots", "a new tab for hot spots"): `/hotspots/` shows the kill heat map of many missions at once, with a range picker: **Yesterday**, **Last 7 days** (default), **Last 30 days**, **This tour** (calendar days in the site's time zone). The latest mission's front is drawn faintly behind. Its navigation entry "Hot spots" sits in the "History" menu after Leaderboards (maintainer 2026-12-20), shown only when a map pack is installed. | `[DECIDED]` (maintainer 2026-12-20, placement too), ranges and default `[PROPOSED]` (OQ-161) |
| FR-WEB-35 | **Sortie replay** (maintainer 2026-12-20: "a play button, with the plane's position interpolated", "30x, 100x, 500x speed", "allow for custom speeds"): under the sortie map, a play/pause button, a slider to scrub through the sortie and a clock (time since spawn). A plane marker in the side's colour, turned to its heading, moves **in a straight line between the logged events** (TD-08: positions only on key events), and the controls say so. Speeds 30x, 100x (default) and 500x, plus a custom speed (1x to 2000x); the choice is remembered in the browser. A caption names the last event the plane passed. Nothing moves until the visitor presses play. | `[DECIDED]` (maintainer 2026-12-20), details `[PROPOSED]` |
| FR-WEB-33 | **Credit on every map**: a small line in a corner of every map: "This map is based on work done by the Combat Box team." (translated). | `[DECIDED]` (maintainer 2026-12-20) |
| FR-OPS-8 | **Map pack install**: `il2ks map install <pack.zip>` installs a pack straight from the zip the maintainer hands out; `il2ks map status` shows what is installed; `il2ks map remove` takes it out. Without a pack the pages show no map at all and are otherwise unchanged. | `[DECIDED]` (maintainer 2026-12-20: "install the map data directly using the zip"), no-pack behaviour `[PROPOSED]` |

## Where the map data comes from `[DECIDED]` (maintainer, 2026-12-19/20)

- The base layers are Combat Box's Korea map (coastline, rivers, roads, railroads, urban areas, place names, airfields, grid,
  relief and forest tiles), decoded by their team from the game's own files. rufusk (Combat Box) allowed il2ks to reuse the data
  and the logic. It may **not** be redistributed in the open-source project: **no map data in the repo, the PyPI package, the
  Windows installer, the Docker image, CI or test fixtures.** Server owners get the pack zip from the maintainer.
- il2ks's own code (the map script, styles, pack builder, installer) is written from this spec, not copied from Combat Box's
  scripts (maintainer: reuse the data, not their scripts as is).
- Tests use small synthetic packs that tests build themselves.

## Map pack format (format 1) `[PROPOSED]`

A zip with `manifest.json` at its root:

```json
{
  "format": 1,
  "name": "korea",
  "version": "2026.12.20",
  "credit": "combatbox",
  "bounds": [123.995977, 36.829675, 129.208707, 40.83199],
  "vectors": {"coastline": "vectors/coastline.geojson", "rivers_lite": "vectors/rivers_lite.geojson", "...": "..."},
  "rasters": {
    "hillshade": {"tiles": "tiles/hillshade/{z}/{x}/{y}.webp", "tile_size": 512, "minzoom": 5, "maxzoom": 11},
    "forest": {"tiles": "tiles/forest/{z}/{x}/{y}.webp", "tile_size": 512, "minzoom": 5, "maxzoom": 9}
  },
  "elevation": {"file": "extras/elevation.png", "bounds": [...], "encoding": "grey value x 10 = metres, 255 = sea"},  (bounds assumed = the grid's; unverified until OQ-39 uses it)
  "calibration": { ... see below ... }
}
```

- **Vector keys** the frontend knows (each optional; a missing key just isn't drawn): `coastline`, `rivers_lite`, `rivers`,
  `roads`, `railroads`, `urban`, `city_labels`, `airfield_labels`, `airfield_surfaces`, `airfield_areas`, `grid_major`,
  `grid_minor`, `grid_labels`, `grid_minor_labels`, `spot_heights`, `contours`. All GeoJSON in WGS84 lon/lat.
- `elevation` is carried for later (OQ-39, the bailout height test); nothing uses it yet.
- `credit` picks the credit line il2ks shows (FR-WEB-33); `"combatbox"` is the only value so far.
- The installer rejects anything else: an unknown `format`, paths outside the pack (zip slip), absolute paths, symlinks, files
  the manifest doesn't name except under `tiles/`, and a pack bigger than 1 GB unpacked.

### Calibration: log x/z to lon/lat

Fitted 2026-12-20 against 1,154 takeoffs and landings (Yalu, 1-5 Dec) and the game's runway and apron outlines: median 12 m,
754 within 25 m.

1. **Log to grid metres**: `X = x - cx`, `Z = z - cz`; `gx = s(X cos r - Z sin r) + cx + dx`, `gz = s(X sin r + Z cos r) + cz + dz`,
   with `center_m = [cx, cz]`, `shift_m = [dx, dz]`, `scale = s`, `rotation_rad = r` (Korea: centre 220 000 / 220 000,
   shift -29 245.1 / -29 953.7, scale 0.9993741, rotation -0.00097877). Log x points north, z east.
2. **Grid metres to lon/lat**: the pack's 10 km grid as a table of nodes, `nodes[c][i] = [lon, lat]` for column `c` at
   `gz = c * z_step_m` and row `i` at `gx = x_top_m - i * x_step_m` (Korea: 45 columns, 89 rows, `z_step_m` 10 000,
   `x_step_m` 5 000, `x_top_m` 440 000); bilinear between nodes; past the table's edge the nearest cell is extended (extrapolated), so a position just off the grid still lands off it.

```json
"calibration": {"center_m": [220000, 220000], "shift_m": [-29245.1, -29953.7], "scale": 0.9993741, "rotation_rad": -0.00097877,
                "grid": {"x_top_m": 440000, "x_step_m": 5000, "z_step_m": 10000, "nodes": [[[124.0, 40.8], ...], ...]}}
```

The server converts positions (`il2ks.core.mapgeo`); the browser only sees lon/lat.

## Install and serving `[PROPOSED]`

- `il2ks map install <zip>` validates, unpacks into `<data dir>/map/<name>-<version>/` (temp folder, then rename), writes a
  gzipped copy next to every `.geojson`, records the active pack in `<data dir>/map/active.json`, then deletes older packs. It
  runs while the site is up; pages pick the new pack up on the next request (the data version is bumped, TD-28).
- `il2ks map status` prints name, version, size and file counts; `il2ks map remove` deletes the packs and the record.
- Files are served by il2ks at `/map-data/<name>-<version>/<path>` (`web/mappack.py`), `Cache-Control: public, max-age=31536000,
  immutable` (the version is in the URL), `X-Content-Type-Options: nosniff`, the `.gz` copy with `Content-Encoding: gzip` when the
  browser accepts it. Only files inside the active pack; anything else 404.
- Docker: `docker compose exec il2ks il2ks map install /data/<zip>`; Windows installer: the same from the il2ks shell.

## The map in the browser `[PROPOSED]` (TD-29)

- **MapLibre GL JS**, vendored under `static/il2ks/vendor/` (NFR-OFF-1: nothing from a CDN), with the label glyphs for "Open
  Sans Regular", range 0-255 (every name in the pack is ASCII). The map page script is `static/il2ks/map.js`, ours.
- **Lazy**: a page with a map sends only a placeholder `<div>` with data attributes (pack URL, overlay URL, mode). The script,
  MapLibre and the data load when the placeholder scrolls into view. The HTML stays within its budget; the map's own weight is
  accepted (maintainer, 2026-12-19: "fine with breaking our 14 KB size limit just for this map").
- **Overlays** are GeoJSON from il2ks, already in lon/lat:
  - `/missions/<pk>/map.geojson`: the mission's areas, airfields and kill spots (home page and mission page);
  - `/sorties/<pk>/map.geojson`: the sortie's events, the joining line and the mission's areas;
  - `/hotspots/map.geojson?range=...`: the kill spots of the range and the latest mission's areas.
  Same caching as pages (TD-28 ETag on the data version). Empty collections when the mission predates the map columns.
- **Base style**, bottom to top. Colours come from the `--il2-*` theme variables where one fits; light and dark themes both work:
  1. sea background; 2. land (coastline) fill and outline; 3. relief tiles (hillshade); 4. forest tiles, faint; 5. water: river
     polygons by tier (tier 1 always, finer tiers fade in with zoom) and stream lines at high zoom, the lite file first and the
     full file once zoomed in past about 10; 6. urban areas (industrial apart), from zoom 7; 7. roads, railroads (dashed);
     8. airfield surfaces (paved darker than earth), from zoom 10; 9. grid lines (10 km major, minor 3.3 km from zoom 10) and
     the square numbers; 10. place names by size (cities first, towns from zoom 9), airfield names; 11. the page's overlay.
- **Controls**: zoom buttons, scale bar (metric), drag to pan, scroll to zoom only with Ctrl or after a click on the map (so the
  page still scrolls), two fingers on touch. No rotation or tilt. Max bounds = the pack bounds plus a margin.
- **Overlay styles**: areas filled in the side colours at low opacity with a stronger outline (the front); airfields as small
  side-coloured squares. Sortie events: one marker style per kind (colour and shape tell air kill, ground kill, hit taken, hit
  given, takeoff/landing, bailout, shot down / death, end), the dashed line in the pilot's side colour, time labels `mm:ss`.
  Hot spots: MapLibre heatmap of the kill spots, turning into dots (air and ground in two colours) from about zoom 10.
- **Accessibility**: the map has a text alternative: the sortie's timeline table and the mission's kill list already carry the
  same facts. The map container gets `role="region"` and an `aria-label`.

### Sortie replay (FR-WEB-35) `[PROPOSED]`

- The controls are a block right after the sortie map (`.map-replay`, `role="region"`), hidden until the overlay has at least two
  events with `s`: play/pause, a slider in whole seconds of sortie time (its `aria-valuetext` is the clock), the clock
  (`m:ss`, `h:mm:ss` past an hour), the speed row (30x, 100x, 500x and a custom field 1..2000), a caption
  (`aria-live="polite"`, "time · title" of the last event passed) and the line "The plane moves in a straight line between events."
- Before play the plane sits on the first event. Play at the end starts again from 0; scrubbing while paused does not start it.
- Position: linear in lon/lat between consecutive events; heading `atan2(dlon·cos(lat), dlat)`, the previous heading kept on a
  zero-length segment; events at the same second are passed together.
- The speed is stored in `localStorage` (`il2ks.replay.speed`, an integer); a custom value is clamped to 1..2000 when the field
  is left, an empty field keeps the old speed.
- The block mirrors its state in `data-replay-t`, `-lon`, `-lat`, `-bearing`, `-playing` for the e2e tests.

## Data model additions `[PROPOSED]` (doc 06)

Written by the ingest (level 1, like `Kill`), live saves included; old missions get them from `il2ks reprocess --all`.

- `Mission.map_areas` (JSON, default `[]`): `[{"coalition": 1|2|null, "points": [[x, z], ...]}]`, enabled areas only, as at the
  end of the log (areas never change mid-mission in our logs: AType 14 is written once at T:1).
- `Mission.map_airfields` (JSON, default `[]`): `[{"coalition": 1|2|null, "x": ..., "z": ...}]`.
- **`MissionMapEvent`** (new table, the "mission map events", maintainer 2026-12-20): one row per kill credit in
  `MissionResult.kills` that has a position (not: assists, crashes nobody is credited for, fences): `mission` (FK, cascade), `time` (UTC), `tick`, `kind`
  (`air_kill` / `ground_kill`; the column leaves room for other kinds later), `x`, `z` (float, whole metres), `killer_coalition`,
  `victim_coalition` (nullable int), `killer_sortie` (FK to `PlayerSortie`, nullable, `SET_NULL`). Rewritten with the mission's
  other level-1 rows. Index `(time, kind)` for the hot spots ranges; the mission page reads by `mission`. Hidden missions'
  rows are left out of the hot spots page.
- **No sortie map table**: the sortie map reads `PlayerSortie.timeline`, which already holds every key event with its position
  (TD-08). A table would only copy it (maintainer suggested one; declined `[PROPOSED]`).
- The hot spots page reads at most 20 000 events per range (newest first) and says so when it cut.

## Overlay GeoJSON (contract between the views and map.js) `[PROPOSED]`

A `FeatureCollection` in lon/lat. Every feature has `properties.layer`; `side` is `"redfor"` (coalition 1), `"blufor"` (2) or
`"none"`. Text in `title` is already translated by the server; map.js shows it, never builds sentences itself.

| `layer` | Geometry | Properties |
|---|---|---|
| `area` | Polygon | `side` |
| `airfield` | Point | `side` |
| `kill` | Point | `kind` (`air` / `ground`), `side` (the killer's), `title` (optional, for the popup) |
| `event` | Point | `kind` (the timeline kind: `spawn`, `takeoff`, `landing`, `kill`, `assist`, `hit_given`, `hit_taken`, `damaged`, `shot_down`, `killed`, `died`, `bailout`, `sortie_end`, ...), `group` (the marker style: `start`, `land`, `air_kill`, `ground_kill`, `assist`, `hit_given`, `hit_taken`, `loss`, `bailout`, `end`), `t` (`"mm:ss"` since spawn, `"h:mm:ss"` past an hour), `s` (whole seconds since spawn, for the replay, FR-WEB-35), `title`, `side` |
| `track` | LineString | `side` (the pilot's): the events with a position joined in time order; not a flight path |

A top-level foreign member `"il2ks": {"fit": [west, south, east, north] or null, "note": "..." or null}`: the box the map
first shows (null: the pack bounds) and an optional note shown under the map (for example that the hot spots were cut at
20 000 kills).
