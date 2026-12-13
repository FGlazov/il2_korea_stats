---
name: update-object-catalog
description: Add new aircraft, vehicles, ordnance, ammo or weapon modifications to the il2ks object catalog after a game patch, or fix a catalog row. Use it whenever new types show up as unknown (the ingest status page, `GameObject.is_known = False`, the admin's object list), when a patch adds a plane, when payloads or mods of a type are missing, or when the maintainer hands over new logs or a new payload export. Covers every catalog file, the tests that list aircraft by name, the post-attack home model, and what existing installs must run afterwards.
---

# Update the object catalog

The catalog (`src/il2ks/core/catalog/data/`, loader docstring in `core/catalog/loader.py`, doc 14 "Catalog") tells the replay
what every logged object is. An object missing from it still ingests (FR-ING-7), but as class `unknown`: it is not air (its
kills count as ground kills), it has no jet/prop pool, it never switches to air-to-air after an attack (doc 13 "Post-attack
air-to-air"), and its payloads show as unknown. So a new plane should get its row soon, with good guesses where data is missing.

**Never ingest from `sample_data/` or link it** (memory: it was wiped once). Copy logs to a temp folder first; reading them
in place with a script is fine.

## 1. Find what's new

- On a running site: the ingest status page lists unknown objects (`GameObject.is_known = False`); the admin's object list filters by it.
- From logs (copied to a temp folder), list spawned types the catalog doesn't know:

```bash
uv run python - <log folder> <<'EOF'
import re, sys, zipfile
from collections import Counter
from pathlib import Path
from il2ks.core.catalog.loader import load_default_catalog
cat = load_default_catalog()
types, payloads = Counter(), Counter()
spawn = re.compile(r"AType:12 ID:-?\d+ TYPE:(.*?) COUNTRY:")
player = re.compile(r"AType:10 .*? TYPE:(.*?) COUNTRY:-?\d+ .*? PAYLOAD:(-?\d+) ")
for p in Path(sys.argv[1]).rglob("*"):
    if p.suffix not in (".txt", ".zip"):
        continue
    texts = ([zipfile.ZipFile(p).read(n).decode("latin-1") for n in zipfile.ZipFile(p).namelist()] if p.suffix == ".zip"
             else [p.read_text(encoding="latin-1")])
    for text in texts:
        for line in text.splitlines():
            if m := spawn.search(line):
                types[m.group(1)] += 1
            if m := player.search(line):
                types[m.group(1)] += 1
                if cat.lookup(m.group(1)).cls != "gunner" and cat.payload(m.group(1), int(m.group(2))) is None:
                    payloads[(m.group(1), int(m.group(2)))] += 1
print("unknown types:", [(t, n) for t, n in types.most_common() if not cat.lookup(t).is_known])
print("unresolved payloads:", payloads.most_common(30))
EOF
```

- New ammo names (gun rounds, bombs, rockets in AType 1 `AMMO:`) show as a cleaned-up log name until `ammo.csv` has them.
- With the maintainer's `sample_data/` present, `uv run pytest tests/unit/catalog/test_sample_coverage.py` reports coverage (read-only).

## 2. `objects.csv`: one row per type

`log_name, display_name, cls, is_playable, propulsion, ground_category`

- **`log_name`** exactly as the log writes it (lookup ignores case and block suffixes). A second spelling goes in `object_aliases.csv`, not a second row.
- **`cls`** decides game rules, so pick it with care:
  - `fighter`: any fighter, also one that carries bombs (F-51D, F-80C, MiG-15bis). Only fighters can switch to air-to-air after an attack.
  - `attacker`: a dedicated ground-attack aircraft (IL-10): always an attack sortie, never switches.
  - `bomber` / `transport`: interception victims (doc 13 "Interception"). No bomber is playable today; a bomber expansion is announced.
  - `gunner` for `Turret_*` / `Multiturret_*`, `static` for `Parked <type>` / `Part of <type>` / `Disassembled <type>` (with
    `ground_category = parked_aircraft`), `equipment` for ejection seats (`ESeat_*`) and parachutes, `ordnance` for drop tanks (`FTANK_*`).
  - Ground classes (`tank`, `vehicle`, `aaa`, `ship`, `static`) need a `ground_category`; nothing else may have one (a test).
- **`is_playable`**: `true` when players spawn in it (AType 10), else `false`. Data, never hard-coded.
- **`propulsion`**: `jet` or `prop` for every aircraft, empty for everything else (a test). It picks the Elo pool and the jet handicap.
- A new aircraft usually brings siblings: its parked static, turrets, ejection seat, drop tanks. Add those rows too.

## 3. Payloads and modifications

- **`payloads.csv`** (`vehicle, payload_id, editor_name, readable_name`) comes from the maintainer's payload export (OQ-25). Don't
  invent rows: a payload id without a row shows as unknown, which is honest. Ask the maintainer for the export if it's missing.
- **`payload_aliases.csv`** maps every log spelling to the payload `vehicle` key (`F-86A-5` → `f-86a-5`).
- **`ordnance.csv`** for each new bomb, rocket, napalm tank or drop tank: `key, kind, display_name, payload_tokens, hit_ammo` (the
  tokens the payload names use, and the named hit-line ammo prefix). `kind = tank` keeps drop tanks out of release counts.
- **`ammo.csv`** for each new ammo name: `log_name, name, calibre, round_type, designation` (proper designations, not translated).
- **`weapon_mods.csv`** (`vehicle, mod_id, name, significant`): `significant = true` only for mods that change performance a lot (the
  aircraft page offers a with/without filter for each).

## 4. Names in other languages

- `object_names_<language>.csv` (de, es, fr, pt-br, ru): a row only where the name differs from English; Soviet aircraft get Cyrillic names in
  Russian (a test checks it). `review = llm-draft` for a machine translation.
- `weapon_mod_names_<language>.csv`: every mod name needs a row in every language (a test), `review = llm-draft`.
- Translate for where the name is shown, understandable over literal (docs/translating.md).

## 5. Post-attack home model (once built)

Doc 13 "Post-attack air-to-air" needs a speed home and a circuit-and-landing allowance per aircraft type: `objects.csv` columns
`home_speed_ms`, `home_overhead_min` (doc 14 "Catalog", roadmap item; skip this step until the columns exist).

- **A new type: leave both blank.** The code then uses the propulsion default (jet 160 m/s + 2 min, prop 110 + 2). Don't guess faster: a
  too-fast guess rates pilots who were flying home; a too-slow one only rates fewer games.
- **Once the type has about 100 flights home without air contact** (attack sorties: last ground attack → first landing), run
  `uv run il2ks dev fit-home-model <copied logs>` and fill in its values. The command prints each type with its number of flights and
  the change against the CSV; only touch the rows of types with enough flights. A change needs `il2ks reprocess` on installs (step 7).

## 6. Tests that list aircraft by name

Update these when the set of aircraft changes (grep `tests/` for an existing type name, e.g. `MiG-15bis`, to find any new ones):
- `tests/unit/catalog/test_data_files.py::test_the_jets_are_the_four_playable_jets` (the jet set; rename it if the count changes).
- `tests/unit/test_catalog_payloads.py::PLAYER_AIRCRAFT` (every playable aircraft needs payload rows).

Then run:

```bash
uv run pytest tests/unit/catalog tests/unit/test_catalog_payloads.py -q
uv run il2ks dev check
```

An aircraft icon is optional: `aircraft/<slug>.svg` under the static image folder (`web/icons.py::slug`); without one the generic
jet or prop icon shows. Adding a file there may need `uv run il2ks dev bump-templates` (the check says so).

## 7. What existing installs need

- `payloads.csv`, `payload_aliases.csv`, `object_aliases.csv` and the `weapon_mods.csv` significant flags reach stored rows by themselves
  at the next start (the catalog fingerprint refresh, doc 14).
- `objects.csv` changes what the replay decided (air or ground victim, pools, roles, the post-attack phase), and so does the home model.
  Missions stored while the type was unknown need **`il2ks reprocess --since <date of the first mission with the type>`** (or `--all`).
  Say so in the `CHANGELOG.md` entry under "Unreleased", in bold, as the earlier entries do.

## 8. Write it back

- Doc 14 "Catalog" when a class, column or rule changes; doc 12 if the patch also changed the log format.
- A one-line revision entry in `design_doc/README.md` when a decision changed (a plain data update doesn't need one).
- Commit on `main` with explicit paths (never `git add -A`, never `sample_data/`), push, and watch CI (`watch-ci`).
