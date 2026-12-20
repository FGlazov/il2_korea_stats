# 14 — Ingest Internals (parser, catalog, ingest jobs, persistence)

How iteration 1 actually parses, catalogs, discovers, archives and stores missions. The game rules (fate, outcome, credit) are in
[13_game_rules.md](13_game_rules.md). Written from the iteration 1 implementation decisions the maintainer reviewed on 2026-10-03
(formerly `OQ-I1-*` in doc 11). Everything here is `[DECIDED]` unless tagged otherwise. Code locations are given once per item.

## Contracts between layers

- **Events** are frozen dataclasses in `core/logparse/events.py`, one per AType. Unmapped keys go to `extra`; unused or unknown ATypes become a
  `GenericEvent`. **Replay output** is `core/replay/result.py` (`MissionResult` with `MissionInfo`, `SortieResult`, `KillResult`), with all
  times in ticks; `ingest` turns ticks into UTC datetimes. (Maintainer: keep as a technical decision, revisit if it causes issues.)
- `ReplayRules` (`core/replay/config.py`) holds every rule threshold; the `[replay]` config section sets any field by name.

## Parser (`core.logparse`, TD-20)

**Files and missions** (`files.group_mission_files`)
- Mission UID = the timestamp in `missionReport(YYYY-MM-DD_HH-MM-SS)[N].txt[.zip]`, as a string. Parts sort numerically by N. Other file names
  (`*.weather.json`, ...) are ignored.
- A plain `[0].txt` can be a raw part or a whole-mission archive (same name). The caller decides: production reads raw parts, `ingest --from`
  reads archives. A `[N].txt` with N ≥ 1 always means raw parts. `.txt.zip` is always an archive.
- Several inputs for one mission UID: raw parts beat any archive (newer); a `.txt` archive beats a `.txt.zip` (same content).
- A zip must hold exactly one `.txt`. With zero or several we can't tell which is the mission, so the whole mission is marked failed (a file
  problem, not a line problem).
- Encoding: UTF-8 with `errors="replace"`, leading BOM dropped, line endings normalized. Blank lines are skipped and not counted.

**Lines** (`parser.py`)
- Generic `KEY:value` tokenizer. Free-text values (`NAME`, `TYPE`, `SKIN`, `MFile`) are anchored on the **next known key** of that AType; a nickname
  containing e.g. ` TYPE:` would be cut there (never seen in 18M lines). `KEY: value` (space after the colon) takes the next word unless it is
  itself a key.
- **Bad line** = malformed token, missing required key, unconvertible value, duplicate key, or unbalanced parentheses. Counted in `lines_bad`,
  never fatal.
- **Unknown ATypes never fail**; the unparsed text is kept in `GenericEvent.fields["#raw"]`. ATypes 27/28 are documented and deliberately
  dropped, so they count as **ignored**, not unknown; 17, 22, 23, 29 and anything new count as **unknown** because their appearance is news.
- **Unknown keys** go to `extra` and are counted as `"<atype>:<KEY>"`, except documented trailing keys (`MID` on 12, `ROUNDS`/`POINTS` on 0,
  `TARGETS()`... on 8, `IDS()` on 9).
- **Warnings are limited per kind** (maintainer request, 2026-10-03). Each problem has a kind (`parser.WarningKind`: malformed line or
  token, unbalanced parentheses, duplicate key, missing key, bad value, unknown AType, unknown key, log version change), carried by
  `ParseError.kind`, so no string matching. The first warning of a kind, and of each new unknown `"<atype>:<KEY>"` or AType, is always kept;
  after that at most 20 per kind and 200 per mission; at the end one "N more '<kind>' warnings suppressed" line per kind. A flood of one problem
  can't hide a new one. Unknown keys and ATypes warn on first sight (ignored ATypes 27/28 don't). Each warning quotes at most 200 chars.
- `stats.log_version` = the first AType 15 `VER`; a different later `VER` is a warning.
- **Fast path** (2026-10-04, `[PROPOSED]`): one compiled regex per AType matches the whole token part of a line; an exact match skips the Python
  tokenizer, anything else takes the generic tokenizer, which stays the definition of the semantics and the errors. A test compares both routes
  on the fixtures and on mutated lines. Speed: see "Speed" below (before the fast path: 210 sample missions parsed in 155 s, ~8 MB/s).
- **Direct event builders** (2026-10-04, speed round 2, `[PROPOSED]`): for the ATypes that make up 98% of a log (hits, damage, kills, object
  declarations, gun bursts) the fast path's regex groups feed the event constructor directly, without the token dictionary. A value that does not
  convert raises `ValueError` and hands the line to the generic builder, which stays the definition of the exact error. The test that compares the
  routes covers the direct builders too.
- **Explosion bursts** (2026-10-04, speed round 3, `[PROPOSED]`): `AType:1 ... AMMO:explosion` lines are 72% of all lines, and 99.96% have a player-owned
  attacker, so they cannot be dropped. `parse_lines` merges consecutive ones with the same tick and attacker into one
  `ExplosionBurstEvent(tick, attacker_id, target_ids)`, found with plain string operations (`startswith` against the open burst's prefix, no regex,
  one event per burst). Only lines of exactly `T:<tick> AType:1 AMMO:explosion AID:<n> TID:<n>` (single spaces, ASCII digits, nothing around) take part;
  any other line, however close, goes through `_parse` unchanged and ends the burst, so warnings, `lines_total` and `lines_bad` are the same. The open
  burst is flushed before any other event and at the end of the line iterable (a live batch never holds one back; a burst spanning two batches gives two
  bursts, which `Replay` merges because a detonation is keyed by tick). `Replay._on_explosion_burst` checks the attacker once and loops over the
  targets. `parse_line` / `_parse` still return a `HitEvent`. Tests: `tests/unit/logparse/test_explosion_burst.py` (bursts expanded == per-line
  parsing == generic tokenizer, stats and warnings equal, mutated inputs, random batch splits, replay results and detonations equal).
- **Chunked line splitting** (`files._decode_lines`): files are read in 1 MB chunks, decoded incrementally (`errors="replace"`) and split with C-level
  string methods; `\n`, `\r\n` and `\r` end a line, nothing else does (not `str.splitlines`), and a `\r\n` split by a chunk boundary is rejoined.
  The result is the same lines as `TextIOWrapper(newline=None)` gave, with less per-line Python.

## Catalog (`core.catalog`, TD-24)

- Data ships in `core/catalog/data/`: `objects.csv` (log name, display name, class, playable), `payloads.csv`, `payload_aliases.csv`
  (`F-86A-5` → `f-86a`). Duplicate names (case-insensitive) are a load error.
- **Home model** `[PROPOSED]`, not built (post-attack air-to-air, doc 13): two `objects.csv` columns for aircraft, `home_speed_ms` and
  `home_overhead_min`, the effective speed home and the circuit-and-landing minutes of a type's flights home. Blank (a new type, or one without
  enough data) means the propulsion default in code (jet 160 m/s + 2 min, prop 110 + 2; no propulsion: the prop default). Filled from logs by
  `il2ks dev fit-home-model <logs>` `[PROPOSED]`: the median quantile fit of minutes = overhead + km / v on flights home without air contact
  (last ground attack → first landing, km to the airfield landed at), printed per type with its number of flights and the change against the
  CSV; a type gets values once it has about 100 such flights (the Combat Box sample's smallest type had about 190). A change needs
  `il2ks reprocess`. Adding a type: the `update-object-catalog` skill.
- **Name lookup** (`canonical_type_name`) strips static block suffixes `[group,index]` (`GAZ_63[64606,0]` → `GAZ_63`) and parachute suffixes
  (`CParachute_<n>`), ignores case, and keeps the original case as `log_name`. An unknown type's display name is that canonical name.
- **Classes**: `fighter`, `attacker`, `bomber`, `transport`, `gunner`, `tank`, `vehicle`, `aaa`, `ship`, `static`, `ordnance`, **`crew`**
  (crew bots, B-29 crew groups) and **`equipment`** (parachutes, ejection seats, spotters, vehicle turrets and rangefinders). `crew` and
  `equipment` were added 2026-10-03 at the maintainer's request; before that these rows were `unknown` with `is_known = true`.
  `unknown` now means "not in the data" only.
- `Turret_*` / `Multiturret_*` are `gunner`; only `Turret_IL10` is playable. **No bomber is playable** in IL-2 Korea today: bombers (B-29, Tu-2)
  are AI only; a bomber expansion is announced (maintainer, 2026-10-03), so `is_playable` is data, never hard-coded.
- **Static copies** of vehicles and ships (`Parked <aircraft>`, `Box Car A`, `GAZ_63`, ...) are `static`, AI-driven ones (`GAZ-63`) are `vehicle`.
  Both count as ground kills (most server vehicles are static for performance; maintainer, 2026-10-03). Scoring can weight classes later.
- **Propulsion** (2026-10-03, for the Elo pools): `prop` / `jet` for every aircraft row, blank for everything else (a test checks both). Jets:
  F-80C-10, F-84E, F-86A-5, MiG-15bis. Props: F-51D, La-11, Yak-9P, IL-10 and the AI types (B-29, Tu-2, C-47B, Li-2).
- Heavy artillery is `vehicle`, self-propelled guns are `tank`, AA vehicles and AA platform cars are `aaa`: best guesses, admin-editable (TD-24).
- **Payloads**: 99.3% of sample spawns resolve. Missing payloads (new ones arrive with game updates) must never break a page: the sortie shows the
  raw payload ID (OQ-25 tracks extracting the rest). `payload_aliases.csv` becomes admin-overridable together with object names (it2, TD-24).
  **Rules never read the payload name**: the combat role uses the AType 10 ammo counts, which exist for every spawn (doc 13). They also show
  that F-51D payloads 54–58 in `payloads.csv` were shifted by one row: the editor list lacked `M29CLUS-2 + ATAR-6`; fixed 2026-10-03, ids
  0–63 are now contiguous and a test keeps them so.

## Ingest jobs

**Config** (`config.py`, TD-11)
- Sources, later wins: defaults → `il2ks.toml` → `IL2KS_<SECTION>_<KEY>` env vars. File lookup: `--config`, `IL2KS_CONFIG`, `./il2ks.toml`,
  `<data dir>/il2ks.toml`. Relative paths resolve against the file's folder.
- A fully commented `il2ks.toml` template with every key and default ships in the package (for `il2ks setup`); a test keeps it equal to the
  code defaults.
- **Server timezone** (TD-15): `[server] timezone` (optional, default unset) → `TZ` env → Windows' zone (`tzlocal`) → `/etc/localtime` → UTC. A wrong zone is caught from the
  file times (TD-15 "A wrong zone").
- **Server UID** (TD-17): `[server] uid`, else `<data dir>/server_uid.txt` (generated once).
- **Ratings** (FR-WEB-19): `[ratings] start` (1500), `k` (32), `jet_handicap` (150, fitted on the Combat Box sample, doc 13, 2026-12-05;
  it replaced `cross_pool_weight`, which an old file may still carry and is ignored). `start` and `k` are first guesses (maintainer, 2026-10-03); a change takes effect with `il2ks rebuild-aggregates`, no reprocess needed.
  `[PROPOSED]`, not built: `post_attack_extra_min` (3, OQ-160), the extra minutes after which a fighter-type attack sortie plays Elo games
  (doc 13 "Post-attack air-to-air"), also applied with `rebuild-aggregates`; its replay input `[replay] post_attack_pattern_km` (10) needs a reprocess.
- **Other level-2 rule sections**, also applied with `il2ks rebuild-aggregates`: `[score]` (points, `penalty_*_pct`, flat penalties, leaderboard
  minimums; doc 13), `[marks]` (stat highlights), `[killboard] assists`. `[rules]` (`credit_rams`, the ram thresholds, doc 13) changes kills and
  deaths themselves, so it needs `il2ks reprocess --all` (or `--since`). Replaced or removed keys (`[score] penalty_*`, `[rules] parachute_deaths`) are
  ignored with a warning (`Config.warnings`: logged on load and shown by `il2ks doctor`).

**Discovery and completeness** (`discover.py`, FR-ING-2/16/18/19)
- Order: in remote mode every part must be unmodified for `stable_seconds` (60); then complete if a newer mission's `[0]` exists, or no part was
  written for `idle_minutes` (10), or AType 7 was seen (last 3 parts) **and** nothing was written for `settle_seconds`. Whole-mission archives are
  complete at once.
- `settle_seconds` = **300** (maintainer, 2026-10-03: 60 s is too low; il2_stats waited 120 s after the newest part, doc 12). Cleanup lines
  follow AType 7, and since a newer mission's `[0]` completes a mission anyway, this only delays the last mission before a server stop.
  When several reasons apply, `newer_mission` beats `idle` beats `mission_end`.
- Each run records **why** the mission counted as complete (`IngestRun.completion_reason`: `mission_end`, `newer_mission`, `idle`, `import`,
  `reprocess`), so admins see missions completed only by the idle timeout (FR-ING-18). `Mission.completed_cleanly` = AType 7 seen.
- Fingerprint = sha256 over (name, size, mtime) of the mission's files. A changed fingerprint re-ingests the mission.
- Retries (FR-ING-19): attempt 1 fails → retry in 5 min, then 30 min, then 2 h, then stop. A new fingerprint or il2ks version resets the count.
  Skipped decisions are logged, not stored as `IngestRun` rows.

**Archive** (`archive.py`, FR-ING-8)
- `<data dir>/archive/YYYY/MM/missionReport(<uid>)[0].txt.zip`, one entry holding all parts concatenated (the same shape as the sample data, so
  it imports like any archive). Verified (CRC + content sha256) in a temp file, then renamed into place. `IngestRun` stores the relative path and
  the zip's sha256.
- Late parts after the originals were moved: new archive = previous archive + new parts.
- Originals are moved (default) only **after** the DB commit. `ingest --from` never touches its source.
- Reconcile: an ingested mission whose originals are still in the log folder but whose archive is missing is re-ingested from the originals.

**Single writer** (`lock.py`, FR-ING-20): an OS file lock on `<data dir>/writer.lock` (the OS releases it when the holder dies, so no stale locks).
A second writer exits with code 3 naming the holder, or waits with `--wait`. `watch` takes the lock per tick, so `reprocess` can run while
`watch` is up.

**Sorties that are not stored** (2026-11-30, `[PROPOSED]` mechanics for the maintainer's rule in doc 13 "Sorties without anything in them"):
`persist.save_level1` drops the sorties the replay marked `uneventful` before it does anything else, so they get no `PlayerSortie`, create
no `Player`, and are in no count (`Mission.sorties_total`, `players_total`, the level-2 tables). The replay keeps them in its result
(`LiveReplay` shows who is on the server from it), and no kill, damage row or gunner row can point at one: the rule keeps every sortie
another record names. A re-save of a mission deletes sortie rows that are no longer in the result, so `il2ks reprocess --all` removes the
ones an older version stored. A `Player` row that an earlier save created stays, with empty totals, as for every player whose sorties
vanish on a re-ingest (FR-WEB-13: the URL stays; lists need at least one sortie). That also covers a running mission: the provisional save
of a pilot still on the parking creates the player, and the sortie goes when it turns out empty.

**Runner, reprocess, CLI**
- One `IngestRun` per attempt that did work; the OK run commits in the same transaction as the mission. Parse reads the archive, not the originals.
- Every writer command applies pending migrations first (FR-OPS-3).
- Exit codes: 0 ok, 1 some missions failed, 2 usage/config error, 3 lock held.
- **`il2ks reprocess` needs an explicit selection** (2026-10-03): `--all`, `--mission`, or `--since/--until`; bare `reprocess` prints help
  and exits 2, so nobody reprocesses a year of logs by accident. The admin's ingestion status page has a **"Reprocess all missions"**
  button and a **"Reprocess a time span…"** form (dates with optional times to the minute, `web/admin_reprocess.py`; both with confirmation, `add_reprocessrequest` permission): each files a `ReprocessRequest` row (one pending at a time) that the `watch`
  loop (also under `il2ks run`) runs at its next tick under the writer lock, updating progress and the result on the status page; a busy
  lock leaves it pending, a crash marks it failed, a request left running by a dead process is marked failed at the next watch start. New
  missions wait while it runs.
- `il2ks reprocess` takes the missions from their newest archive-writing run plus archives without any run (rebuilding a lost DB). Filters:
  `--mission UID` (repeatable) and **`--since DATE` / `--until DATE`** (inclusive, by the mission UID's server-local date; maintainer use case:
  "scoring changed, reprocess the last 6 months"). Parse and replay run in low-priority worker processes; the main process is the only writer.
  A reprocess failure leaves the previous rows in place and never schedules a retry.
- **Delete a tour or missions** (`ingest/removal.py`, 0.4.0, FR-ADM-8, maintainer 2026-10-31; the mechanics `[PROPOSED]`): the wipe cannot remove anything, it reads the
  same archives back, and moving an archive away makes `check_archives` refuse it. So the admin files a `ReprocessRequest` (`remove_tour_id` or `remove_mission_ids`,
  one queue with the reprocess) and `watch` runs it under the writer lock: a backup (`pre-tour-delete`; a failure deletes nothing), then in one transaction the missions and
  sorties go, each mission gets a `RemovedMission` row, the players left without any sortie go (a reader would otherwise find empty pilots), the tour row goes, manual mode
  and the decisive-tour option redraw through `retour_all`, and level 2 is rebuilt whole (rare, and the one path that cannot drift: the tests compare with a fresh ingest of
  what is left). A mission of a calendar tour left without missions takes the tour with it (`delete_empty_tours`); a manual tour stays, it is the admin's boundary.
  **`RemovedMission`** is what keeps a mission away: the archive stays on disk, `archived_targets` and the ingest loop skip the UID (decision `removed`), and the wipe keeps
  the table (`KEEP_MODELS`). A reprocess that names the UID (`il2ks reprocess --mission`) brings the mission back and drops the row; deleting the row in the admin lets the
  next reprocess of everything bring it back. **Keeping the missions** of a deleted tour exists only for a manual boundary with another boundary to take over
  (`tours.tour_taking_over`: the one before, else the one after): a calendar period is its tour and a `by_win` part is cut by its missions, so missions left behind would bring
  the tour straight back. A running (`is_live`) mission refuses the request, because its final save would bring it back. `[PROPOSED]`: superusers only, as with the wipe.
- **Delete all data and reprocess** (`ingest/wipe.py`, 0.2.0, FR-ADM-4): a second button next to "Reprocess all missions" on the ingestion status
  page, for superusers only, then a confirmation page where the admin types `DELETE` (the word is not translated). The CLI twin is
  `il2ks reprocess --all --wipe`: it asks for the typed words "delete all data" (`--yes` skips the question; without a terminal `--yes` is required;
  `--wipe` needs `--all`). Both go through the same code, `wipe_and_reprocess`, and the web one files a `ReprocessRequest` with `wipe = true`
  that `watch` runs under the writer lock, one hold for everything. Steps, in order (the status page names the first three phases; the reprocess shows its usual progress):
  1. **check**: every stored mission needs a usable archive (the file is there and its hash matches); one without aborts the job and nothing is deleted;
  2. **backup** with the reason `pre-wipe`; a failed backup aborts, nothing deleted;
  3. **wipe**: the admin's settings that live on ingested rows are captured, then every ingested row is deleted (raw deletes in dependency order;
     links from kept rows into wiped ones are set to null);
  4. **reprocess** of every archived mission, as a normal `reprocess --all` (one level-2 rebuild at the end);
  5. **re-apply** the captured settings, also when the reprocess failed half way (what was rebuilt keeps the admin's hiding and tour names).
- **What the wipe keeps** is decided in one place, `KEEP_MODELS` in `ingest/wipe.py`, each model with a reason: `SiteSettings`, `NavLink`, `Page`,
  `PageTranslation`, `DataVersion`, `GameObject` (catalog and name overrides), `Country`, `IngestRun` (the history tells the reprocess which archive
  to use; its mission link is cleared and set again afterwards, by mission UID), `ReprocessRequest`, `LiveMission`, `LivePlayer`, `RemovedMission` (deleted missions stay deleted). **Every other
  `il2ks_db` model is wiped**; other apps (auth, axes) are untouched. A test fails when a model is in neither list, so whoever adds one has to decide.
- **Settings on ingested rows**, captured before the first row is deleted: hidden players (by account UUID), hidden missions (by server UID and mission
  UID), tour renames (only when the new tour has the same start, mode and kind), and the manual tour boundaries, which are recreated before the reprocess when
  the mode is still manual (the stored tours are the periods there).
- **Saved wipe state** (`ingest/wipe_state.py`, review fix 2026-10-07): before deleting, the wipe writes `<data dir>/wipe-state.json` (fsync, atomic
  rename) with those marks, the old primary keys and the old ingest-run links. While it exists, `pre_save` receivers apply it **when a row is created**:
  a `Player` or `Mission` is hidden the moment it is created, a `Tour` gets its saved title (keyed by start, mode and by-win), and `Player` (account UUID),
  `Mission` (server UID + mission UID) and `Tour` (start) get their old keys; `persist` reuses the old `PlayerSortie` keys (mission, account, spawn
  tick). So a hidden player or mission is never public during the run, and `/players/`, `/missions/`, `/sorties/` and `?tour=` links survive (a tour that
  the current settings cut differently gets a new key). Rows that are back are never touched again, so an admin's unhide or rename after an interruption
  is final.
- **Resuming** a wipe that never finished (crash, killed service): `watch` start (retried every tick while the lock is busy), `reprocess` and `ingest`
  activate the saved state, relink the ingest runs and recreate missing manual tour boundaries; they never re-apply hiding or titles. The state is removed
  under the writer lock when the wipe completes, and also after a resumed reprocess of everything even if some mission never came back (the dropped keys
  are logged); a narrowed reprocess keeps it. A process whose file was removed by another drops its in-memory state at the next resume. Two wipes in a row
  merge per key (tours by start, mode and by-win, the newer capture winning; hidden lists only for keys not yet back). `il2ks restore` deletes a pending
  state; `il2ks db copy` refuses while one exists (run `il2ks reprocess` first). The admin's chosen rules, tour option, achievement and flight-time settings are
  adopted as applied before the wipe, since a full rebuild computes with them anyway. `[PROPOSED]` defaults: OQ-137.
- `setup`, `web`, `run`, `doctor`, `createadmin`, `backup` and `restore` are built (doc 16). Tools under `il2ks dev` (`check`, `bench-ingest`, `dump-db`, `bump-templates`, `translations`, `assets`, ...) are for contributors (doc 08).

**Log files** (`logsetup.py`, TD-27): JSON lines with `time` (UTC), `level`, `logger`, `message`, `process`, **`server_uid`**, extras,
exception. One file per process and UTC day, `<process>-YYYY-MM-DD.log`, kept for `log_keep_days` (default 14) instead of 10 MB × 5 (maintainer,
2026-10-03). Files are never renamed, so several processes on Windows can't trip over each other.

**Dead code** (TD-12): `uv run vulture` at confidence 60 over `src/` (Django models, migrations and settings excluded). Intentional leftovers are
listed with a reason in `vulture_whitelist.py`: `parse_line` (public single-line API), `Replay.snapshot` (FR-ING-15), parsed-but-unused event
fields (groups, store and rocket IDs: later squadron and ordnance stats), and framework hooks.

## Persistence (`ingest/persist.py`, `ingest/aggregates.py`, TD-08)

- **Counted sorties = pilot sorties.** Gunner sorties are stored (`role = gunner`) but feed no counters until gunner stats exist (FR-WEB-14).
  `PlayerMission` rows exist only for players who flew a pilot sortie in the mission; `Mission.players_total` still counts everyone.
- **One counter registry** (`ingest/counters.py`): the list of counters is defined once and used by `PlayerMission`, `Player` and
  `PlayerAircraft`; a test checks it matches the model.
- **Tours with the "new tour after a decisive mission" option** (`ingest/tours.py`, TD-26, 2026-10-05, `[PROPOSED]`): `save_level1` first reads the applied option
  (`SiteSettings.tour_on_win_applied`, `effective_rules`), puts the mission in its calendar or manual tour (`ensure_tour`), saves it with `Mission.result` /
  `winning_coalition` (AType 8, doc 12), and when the option is on calls `resegment_around` for the periods of its start, its end and a re-ingest's old end:
  `resegment` recomputes that period's cut instants (`core.tours.win_cuts`: the ends of its decisive missions), creates, retimes and deletes the `by_win` tours of
  the period, and moves the missions by time range. The tours whose missions changed (never a deleted one) join the ids `save_level1` returns, so their level 2
  is refreshed like any moved mission. `retour` runs the same routine for every period (calendar: each non-empty one; manual: between the tours that are not
  `by_win`), after adopting the admin's choice (`tour_on_win` -> applied); `rebuild_aggregates(reassign_tours=True)` is its caller, and so is `watch` through
  `score_apply.rescore_with_wanted` when the two differ (writer lock, one transaction, full level-2 rebuild). Missions without a tour (`assign_missing`) with the
  option on go through `retour`. Upgrade: `Mission.result` is `unknown` for old rows until `il2ks reprocess` (old rows keep their `winning_coalition`, which may credit
  a side for a mutual completion); the option works on whatever winners are stored.
- **Save order** (`persist.save_mission`, one transaction, `[PROPOSED]`): the tour (`ensure_tour`), the `Mission` row, game objects and countries,
  `Player` rows, the sorties (each gets its air and ground score from `ingest.scoring.apply_score` under the `[score]` rules, as it is written),
  `SortieGunHits` (the gun hit lines per sortie and ammo), the PvP `Kill` rows, the `MissionMapEvent` rows (every `kill` credit with a position; not assists, crashes nobody is credited for, fences; deleted and written again on each save) and `Mission.map_areas` / `map_airfields` (the enabled areas and the airfields as at the end of the log, doc 18), `PlayerMission`, the mission's own counters, `MissionAircraftAmmo` and `MissionAircraftAmmoMix` (the ammo and ammo mix of each destroyed aircraft, with that aircraft's own combat role and weapon mods, migration 0057). Then level 2, always after the rows it reads. **Level-2 refresh** (maintainer, 2026-10-05: every level-2 refresh is a full refresh of the touched tours; no per-entity tracking; the order below `[PROPOSED]`, 2026-10-05):
  `save_level1` returns only the ids of the tours it touched (the mission's final tour and, when a re-ingest moved it, the old one; with the decisive-tour option the mission is placed by `resegment`, never written into the calendar base first, so the touched set is the final tour plus the tours `resegment` really moved missions between, plus the tours next to a deleted tour, whose players' Old Hand run and current streaks read the tour order; the `Touched` set is gone), and
  `aggregates.refresh_tours(tour_ids, ratings)` is the one level-2 path for the single-mission save, the batches (their passes, end and repair), the live passes and
  `discard_provisional_mission` (`rebuild_aggregates` calls it with `None`: every tour and everything that has none). It finds what to recompute by queries over the tours'
  level-1 rows and the rows level 2 already holds for them (so an entity that dropped out of a re-ingested mission is corrected too): the players with a sortie,
  `PlayerMission` or `PlayerTour` row in the tours, the types flown in them (counted sorties, `PlayerTourAircraft`, `TourAircraftStats`), the (killer type, victim type)
  pairs of their counted kills (and the tours' `AircraftMatchup` rows), the types with ammo rows in the tours (`MissionAircraftAmmo(Mix)` and the tours' ammo stats rows), the UTC days of their missions and the
  `ActivityDay` rows within the tours' time ranges (a re-ingest that moved a mission's start leaves its old day there, `_recorded_days`). **The order** (Elo, streaks and medals each start over in a tour, so the tours are independent of each other: every step runs over all the
  touched tours at once, and the later steps read what the earlier ones wrote). Two steps, `_recompute_tour_scope` then `_recompute_all_time`; **all time = the roll-up of the tour rows** (`[PROPOSED]`, maintainer 2026-10-05:
  "all time stats can be built on top of the sum of all tour stats"; `ingest/rollup.py`), so the first step reads the touched tours' level 1 and nothing else reads level 1:
  *Tour step* (each row from those tours' level-1 rows only):
  1. `recompute_player_tours` for those players, limited to the tours: `PlayerTour` / `PlayerTourAircraft` / `PlayerTourPool` (`PlayerPool` / `PlayerAircraft` and the `Player` counters are rolled up in step 5), the per-tour
     favourite loadout rows (`PlayerAircraftBuild` with a tour: payload only since OQ-117; `ingest.builds`, from the sorties), the per-tour identity rows (`PlayerTourName`, `ingest.identity`, from the sorties of ALL roles) and the per-tour
     killboard rows (`PlayerTourKillboard`, `ingest.pairs`; the tour rows of `PlayerTypeKillboard`, `ingest.type_board`, which also keep per-tour own-type counts in `kills_with_counts` / `deaths_in_counts`);
  2. the aircraft **tour rows** (`recompute_aircraft_tour_rows`: `TourAircraftStats` per tour, role and modification pattern with the per-side sortie counters, `PlayerAircraftScope`, `AircraftPayload`, `AircraftMods`; the `all` role row
     from `PlayerTourAircraft`; with the `[ratings]` rules also the **type Elo** of those tours, `_store_type_elo`: each tour's duels between types replayed alone from `rating_games.rated_games`, clean slate, written to the unfiltered `all` and `air_superiority` rows), `recompute_matchup_tours` (`AircraftMatchup`: per tour, all kills and intercept kills only, the role / modification scopes of the killer's and of the victim's sortie) and
     `recompute_aircraft_ammo_tours` (`AircraftAmmoStats` / `AircraftAmmoMixStats` from the tours' `MissionAircraftAmmo(Mix)` rows);
  3. `recompute_ratings(rules, tour_ids, all_time=False)`: each touched tour replayed alone from the start rating (a late import into an old tour replays that tour only; a re-ingest that moved a mission, both), writing the tour's
     `PlayerTourPool` / `PlayerTourAircraft` Elo and `PlayerSortie.elo_peak` (the Top Rated medal reads it). Skipped when `ratings` is None (live passes, FR-ING-15; `reprocess`'s per-mission saves, which rebuild at the end);
  4. the tours' streaks (`PlayerStreak` / `PlayerBestStreak` / `PlayerStreakRun`, `refresh_streak_tours`; the rule runs once per **track**, air and ground, on the tour's sorties of that track, doc 13) and medals (`PlayerAchievement`, `refresh_achievement_tours`, doc 17), read from the players' sorties of the tour alone,
     with the peaks of step 3 (`refresh_player_tour_medals`).
  *All-time step* (sums, maxima and minima of the tour rows; no level 1):
  5. `rollup_players` for the players, per chunk of `CHUNK` (2000): `Player` counters = SUM of `PlayerTour` (zero without a row, the identity stays), `PlayerAircraft` = SUM of `PlayerTourAircraft`, `PlayerPool` = SUM of `PlayerTourPool`, the
     all-time `PlayerAircraftBuild` = SUM of `sorties` per (aircraft, loadout) over the tour rows, `PlayerKillboard` = SUM per mirror pair with `last_at` MAX and `last_mission` of the newest row, `PlayerTypeKillboard` kills / deaths = SUM
     (`kills_with` / `deaths_in`, an argmax, come from the per-tour counts, ties: the lowest id), the identity (`Player.first_seen` / `last_seen` = MIN / MAX over `PlayerTourName`, `current_name` = the name with the latest last spawn,
     `PlayerName` = MIN / MAX per name; a player without any such row keeps theirs), then `rollup_streaks` (best streak = max over the tours, the current run), `rollup_achievements` (highest tier over the tours; the cumulative medals are
     replayed with the earlier tours' `PlayerTour` sums carried in) and, with `ratings`, `rollup_ratings` (`Player.elo_*` / `PlayerAircraft.elo*` = the best final rating among the tours with at least `min_elo_games` rated games, else the best tour with any game, games summed, doc 13: reads only these players' rated tour rows). `rollup_achievements` gets the touched tours: a tier crossed (cumulative medals) or a run completed (tours in a row) in a tour older than the oldest touched one cannot change (the crossing depends on that tour and the earlier ones), so its stored all-time row is kept and only the crossings in the touched tours and later ones are replayed, per tour and only for the players crossing in it (`_load_pairs`, one query per tour; never the cross product of players and tours) `[PROPOSED]`; a rebuild passes no tours and replays all;
  6. the aircraft **all-time rows** (`rollup_aircraft_stats`: `AircraftStats` = SUM of the type's `all` / no-pattern tour rows, `pilots` = the count of its `PlayerAircraft` rows, so it comes after step 5; the null-tour role and
     pattern `TourAircraftStats` rows, all-time `PlayerAircraftScope`, `AircraftPayload` / `AircraftMods` = SUM per key, `elo_avg` left to step 7; the type Elo `_rollup_type_elo` = the best tour with at least `type_min_games` games of the types' tour rows, games summed, never read from the kills), `rollup_matchups`, `rollup_aircraft_ammo` (SUM of the tour rows per scope key; only the types with rows
     in the refreshed tours, before or after, are rolled up), then `recompute_days` (`ActivityDay`, the touched days and those recorded within the tours' ranges).
  The **side** of an aircraft row is the argmax of per-side sorties: `TourAircraftStats` stores `sorties_redfor` / `sorties_blufor` (the row's counted sorties for countries of that side; migration 0065) and `side` is the larger,
     ties REDFOR; an all-time row sums the counters and takes the argmax.
  7. `recompute_payload_elo` (the average Elo of the pilots of each loadout and mod set, `elo_avg`; after the aircraft rows exist and the Elo is rolled up; a batch's intermediate passes leave it to its end). It reads every air-superiority
     sortie and every pilot's all-time rating, so it is the one level-1 read left in a refresh (a loadout average is over all pilots, each with the best tour's rating, which a refresh changes in all of their tours; bounding it would need
     stored per-row Elo sums: allowance in `tests/perf/query_plans.py`) `[PROPOSED]`.
  **Invariant: every mission has a tour** (a mission without one is in no tour row, so in no all-time row): `save_mission` assigns it, `rebuild_aggregates` always runs `assign_missing` (the default `[tours]` rules when none are passed),
  so no database holds one. Equal floats: the roll-up helper folds a key's tour rows in tour-id order and rounds a float total at write, so an incremental update and a rebuild
  agree to the last digit. Oracles: `tests/level1_oracle.py` and `tests/legacy_aircraft_alltime.py` (the old whole-history computations) equal the stored rows after every step of a messy three-tour history (late import, moved mission, dropped player,
  dropped type), `tests/integration/test_level2_end_to_end.py` (single == batched == rebuild, Elo, streaks and medals included). What a refresh reads is the players' tour rows (players in the tour x their tours), so the cost no longer
  grows with a player's sortie history, only with the number of tours; an all-time pair row still costs one read of every tour row of the players' pairs.
  **The sortie's tour** (`PlayerSortie.tour`, maintainer 2026-10-05, migration 0076; `[DECIDED]` by the maintainer, the mechanics `[PROPOSED]`): **invariant: a sortie's tour is always its mission's tour.** Every writer of `Mission.tour` keeps it in the
  same transaction: `save_level1` (`_fill_sortie` copies `mission.tour_id` into new and existing rows, so a re-ingest that moves a mission moves its sorties; the sorties are written after the mission is placed, also when
  `resegment_around` placed it) and `ingest/tours.py::move_missions`, the one function that moves missions between tours and their sorties with them (`resegment`: decisive-mission cuts, calendar and manual periods; `assign_missing`;
  `retour`, so `rebuild-aggregates --retour` ; `save_level1`'s fallback placement). Live provisional saves and `reprocess` go through `save_level1`; a discard deletes the mission and its sorties
  (cascade) and `resegment_around` moves the rest through `move_missions`; the admin's tour actions (start a new tour, rename) never move a mission, a settings change that does goes through `retour`. A tour that is deleted has no
  mission and so no sortie (the foreign key is `PROTECT`, like `Mission.tour`). Migration 0076 adds the column, the index `sortie_tour_recent` and backfills with one `UPDATE ... SET tour = (SELECT tour FROM mission)`. Reads: the
  tour-step queries of level 2 (`mission__tour_id` on a sortie query became `tour_id`: the same rows, one join less; kill and ammo queries still read the mission's tour), `/sorties/` and the player's sortie list filter
  `tour_id` on the sortie. Guard: `tests/sortie_tours.py::assert_sortie_tours_consistent`, called by `assert_tour_rows_consistent` (the tour tests) and by `canonical_dump` (every incremental == rebuild test; the column is part of the dump
  like any foreign key), `tests/integration/test_sortie_tour.py` (moved mission, decisive cut, retour, discard, the migration).
  The callers then add, once per call:
  8. `recompute_holders` (`AchievementHolders` per scope, after the medal rows are final; counted in the database with `GROUP BY`);
  9. `recompute_thresholds` (`StatThreshold` and, since 2026-10-05, `SortieThreshold`: one GROUP BY per metric over the touched tours' counted pilot sorties, all time summed from the tours' stored histograms; the touched tours and all time, one population per metric and board minimum, loading only the rows that reach at least one metric's minimum, after the Elo it reads; skipped by `reprocess`, which recomputes once at the end);
  10. `bump_data_version` (TD-28).
- **Provisional sorties of the running mission** (FR-ING-15, built 2026-10-04, `ingest/live.py`; all `[PROPOSED]` except the feature itself): the
  `LiveTracker` that feeds "online now" also keeps a `LiveReplay` of the running mission and, every `[live] sorties_interval_s` (default 120 s),
  saves it as a real `Mission` with `is_live = true` through `persist.save_mission`, upserting by the **same natural keys** as the final save, so
  URLs stay the same until the mission ends. Level 1 is written every pass; level 2 (profiles, boards, aircraft pages) is recomputed for what was
  touched every `[live] aggregates_interval_s` (default 300 s; 0 = only at the final save). **Elo ratings and stat thresholds wait for the final
  save** (they depend on mission order; `ratings._games` skips live kills). The final save is the ordinary ingest of the complete mission: it
  rewrites those rows and clears `is_live`. A sortie still going in such a pass has no `sortie_end` timeline entry and the sortie page shows no end time; a lost one keeps both, its log line may just be late. A mission whose files vanish without being ingested is deleted again, and so is every provisional mission when
  the admin turns `SiteSettings.show_live_sorties` off (`discard_provisional_mission`). A provisional save takes the writer lock **without waiting**
  (a held lock skips that pass), and bumps the data version in its own transaction; the `Live*` tables themselves still take no lock and never bump it.
  `rebuild-aggregates` runs the same functions for everything, after re-scoring the sorties, and also stores `[killboard] assists` in
  `SiteSettings`.
- **Stats delay** (FR-ING-25, 0.5.0, `core/replay/live.py`, `ingest/live.py`): one replay, no second pipeline. `LiveReplay` parses every line at once and follows AType 20/21 and
  spawns (who is online, their names and sides) in real time, but queues the events and gives the `Replay` only those at least `delay_ticks` older than the newest tick read. So every
  snapshot is the mission as it stood that long ago with the current list of players on top, and the provisional sorties, level 2 and online-now details need no rule of their
  own. A player who joined within the delay shows a side (the latest spawn's country: sides are not held back, maintainer 2026-11-03, OQ-143) but no aircraft or kills yet. `[PROPOSED]` choices: the hold follows the **log's clock**, not the wall clock (a restarted `watch` re-reads the mission and lands on the
  same state, nothing has to be persisted; the cost is at most the held minutes of parsed events in memory); tick-0 events always pass (the mission header, so the name shows from
  the start). **AType 7 ends the delay** (FR-ING-25): the queue is emptied, and that tick saves the whole mission provisionally and refreshes level 2, whatever the intervals and the CPU budget say. The final save
  still waits for `settle_seconds` or a newer mission (cleanup lines follow AType 7; the maintainer set 300 s) and then rewrites the rows; until then the mission keeps its Live badge.
  `LiveMission.delayed` and `Mission.live_delayed` tell the pages to show the notice; neither holds the length, which never reaches a page. The web process doesn't read `il2ks.toml`, so the flags are written by `watch`.
- **Level-2 updates = recompute the affected players from level 1** (maintainer, 2026-10-03; replaces "subtract old, add new"). After a
  mission's level-1 rows are written, every player who had or has a sortie in it gets their totals, per-aircraft rows and identity fields
  recomputed from their level-1 rows. `rebuild-aggregates` uses the same code for all players. Why: no delta arithmetic to get wrong, and a
  re-ingest can't drift from a rebuild. Superseded 2026-10-05 by the tour-level refresh below: the per-tour rows are recomputed from level 1, the all-time rows are summed from them.
- **Side balance in the replay** (0.2.0, rules in doc 13 "Side balance"): `core/replay/balance.py` runs in `resolve` over the finished sorties and their end
  ticks, so it needs no extra log reading. It puts `redfor_players` / `blufor_players` on `MissionInfo` and the `underdog` flag on each `SortieResult`;
  `ingest` stores both, and `ingest/counters.py` turns the flag and the sortie's side into `sorties_redfor` / `sorties_blufor` / `sorties_underdog`. The
  counters then travel through the tour-level refresh below like any other counter.
- **Tour-level refresh, all time = sum of the tours** (maintainer, 2026-10-05, restating an earlier requirement that was not recorded
  here): to bound complexity as the history grows, level 2 is refreshed per tour, and the all-time stats are built on top of the sum of
  the tour stats rather than by re-reading a player's whole level-1 history (the goal; known exceptions: the cumulative medals replay the sorties of the tours where a tier is reached, and Old Hand reads the player's `PlayerTour` rows of every tour, rolled up on its own for the players whose run crosses a tour inserted in the past). Batches (20+ missions) track only the tours they touched and
  fully refresh those tours; every other refresh (a single mission, a live pass, a rebuild) works the same way: one path, a full refresh
  of the touched tours, no per-entity tracking (maintainer, 2026-10-05: "not just for batched refreshes, but all of them"). **Built** (`[PROPOSED]`): every all-time row is a roll-up of the tour rows (the order above): Elo (the best tour's), streaks and medals, the `Player` counters, `PlayerAircraft`,
  the pools, loadouts, killboards, identity, and the aircraft rows (`AircraftStats`, the null-tour `TourAircraftStats`, matchups, hits to destroy). What does not sum, and what is left: the average Elo of a loadout (step 7: all pilots,
  all-time ratings), the stat thresholds (a population percentile per tour and all time, `recompute_thresholds`) and the medal holder counts (database `GROUP BY`) are computed over the rows, not rolled up.
  Data model (maintainer, 2026-10-05): the tour is a column at the player level: a pilot gets a new per-tour player row the first time they
  fly in a tour, and every per-player stat hangs off that row. `Player` stays the stable identity and URL; the per-tour rows exist only for
  tours the pilot flew in, so every view must handle a selected tour in which the pilot (or aircraft, or pair) has no row.
- **Elo ratings** are the one level-2 value that isn't per player: they depend on the order of the qualifying kills, so
  `ingest/ratings.py::recompute_ratings(rules, tour_ids)` replays the kills of **each tour alone** (ordered by mission start, kill time, row id; a new
  tour is a clean slate, OQ-128) through the pure `core/ratings/elo.py` and writes only the rows that changed: the tour's `PlayerTourPool` and
  `PlayerTourAircraft` ratings and the tour's `PlayerSortie.elo_peak` (the medals that read them are refreshed right after, step 4 above). The
  all-time ratings (`Player`, `PlayerAircraft`) are derived afterwards by `rollup_ratings` from the tour rows of the refreshed players only: the best final rating among the tours with at least `min_elo_games` rated games (`RatingRules.min_games`; the best tour with any game when none reaches it), games summed (doc 13; `best_of_tours`). `tour_ids=None`
  replays every tour (rebuild, `reprocess`'s end); every other refresh passes the tours it touched (old and new), since a tour's result never depends on another
  tour's games. It runs inside each mission save (same transaction), in every batch pass, and once at the end of `rebuild-aggregates` and `reprocess`. So a mission imported late
  lands in the right place in its tour's order and changes nothing in the other tours. Cost: about 0.02 s per mission at sample scale, bounded by the
  tour's kills when `tour_ids` is passed.
- **The live line of a long run** (`progress.py`, maintainer 2026-11-02): from `LIVE_MIN_MISSIONS` (200) missions in one `ingest` or `reprocess`, on a real terminal, one line updates in place, `Mission 50/210 ETA: 1m 22s`, with the last 8
  warnings and errors under it (older ones are counted; multi-line errors show their first and last line). A shorter run, a pipe, a service and a console without escape codes keep their log lines. `logsetup.live_stdout` hands the console to the display; the log file still gets every record. The estimate is the mean rate of the run so far, so a level-2 pass is part of it (the pass shows on the line while it runs, `extra={"phase": True}`); the rebuild or batch end after the last mission is not, and logs to the console as usual once the line has closed. The admin's reprocess keeps its own counts.
- **Batched level 2 for long runs** (`ingest/batch.py`, roadmap item, 2026-10-05, `[PROPOSED]`). Maintainer, 2026-10-05: batches track only the touched tours and fully refresh them (no per-entity tracking), to bound complexity. A run with `BATCH_MIN = 20` or more missions to do
  (`ingest` after its classify pass, `reprocess` after choosing its targets) saves **level 1 only** per mission (`Pipeline.save_level1` =
  `persist.save_level1` + `bump_data_version`; still one transaction per mission, the `IngestRun` row in it) and does level 2 later. Fewer than 20:
  nothing changes (`Pipeline.save` = `save_mission`: level 2, ratings and thresholds per mission). A pipeline without `save_level1` (test fakes) never batches.
  - **ingest**: a `Level2Batch` tracks **only the ids of the tours** its saves touched (`add(tour_ids)`, called inside the save's transaction so a rolled-back mission adds nothing). After each mission
    (saved or failed: progress counts missions) `mission_done()` applies `persist.apply_level2(pending_tours, ratings, payload_elo=False, holders=False)` (= `refresh_tours` with the Elo replay of those tours) and
    `bump_data_version` in its own transaction whenever `done * 10 // total` crossed the next line (9 passes at most; the last 10% is the end's). At the end,
    in one transaction: the pending tours once more (with the payload Elo), `recompute_holders`, `recompute_thresholds` for every tour the batch touched: what `save_mission` does per mission,
    in the same order (`persist.apply_batch_end`). Each pass replays the Elo of the tours it refreshes (a tour's replay is in mission order, whatever order the missions were saved in,
    and its medals read the peaks), never every tour. Between passes the pages show the new level-1 rows (missions, sorties) with level 2 at most 10% behind;
    the new loadouts' average Elo and the holder counts wait for the end.
  - **reprocess** (`defer_ratings` pipelines, also the admin's request and `watch`): level 1 only per mission and **no 10% passes**: the final
    `rebuild_aggregates` (unchanged: it also re-scores sorties and applies a changed `[score]`, `[tours]` or `[killboard]` config) recomputes every
    level-2 table anyway, so per-mission or 10% passes were pure waste (they used to run per mission and the rebuild redid all of it). End state identical.
  - **Crash safety**: the loop is in a `try/finally`. Ctrl-C, an exception or a failing pass in the middle still applies what is pending (ingest: `Level2Batch.finish`;
    reprocess: the rebuild), so level 2 matches the saved missions. A pass failing inside that `finally` is logged ("run `il2ks rebuild-aggregates`"), not raised over the first error.
    A **hard kill** (power cut, `kill -9`, OOM) loses the in-memory pending tours (the marker keeps them, below): level 1 of the saved missions is committed, level 2 (and the Elo
    ratings) lag by at most the last 10% (reprocess: by every mission so far), and a re-run skips the missions as `unchanged`.
  - **Pending marker** `[PROPOSED]` (2026-10-05, makes the hard kill detectable and self-healing): `SiteSettings.level2_pending` (JSON, empty = none; migration
    0059, on the settings row every page reads anyway) is set to `{"since", "command", "pid"}` when a batch starts, and gets `"tours": [ids]` (every tour the batch's saves touched so far, one small update only when the batch reaches a new tour, in the save's transaction) (`Level2Batch.start()` before the first save; a batched
    `reprocess` sets it too) and cleared in the same transaction as the last level-2 pass (`finish`), by any `rebuild_aggregates` (so the reprocess's final rebuild
    and `il2ks rebuild-aggregates` clear it) and by a batch that saved nothing. The marker is **not** cleared by the 10% passes. At the start of every `ingest`,
    `watch` and `reprocess` run, writer lock held, `batch.repair_pending` finds it still set (a killed process; the lock proves nobody is running). With `tours` in it, it runs `refresh_tours(those)` and then ratings, holders and thresholds
    (`persist.finish_batch`); without (a batched reprocess, an older marker) it runs `rebuild_aggregates` first. It logs a warning with the start time and pid, then clears the marker. `il2ks doctor` (ingestion check) warns "Level 2 ... may be behind" with the fix
    `il2ks rebuild-aggregates` while it is set. An ordinary exception or Ctrl-C leaves no marker (the `finally` finishes the batch). Cost: two one-row updates per batched run
    and one read per run. Tests: `test_a_killed_batch_is_detected_by_doctor_and_repaired_by_the_next_run`, `test_a_killed_batched_reprocess_...`, `test_a_finished_batch_leaves_no_marker`.
    Tests: `test_the_marker_names_the_tours_of_the_batch`, `test_a_marker_without_tours_is_repaired_by_a_full_rebuild`. A killed batched reprocess still repairs by a full rebuild.
    The marker write is part of the save's transaction: `Level2Batch.add` counts a tour as *named* only on `transaction.on_commit`, so a save that rolls back (marker write and all) does not make the next save of the same tour skip the write `[PROPOSED]` (`test_a_rolled_back_save_does_not_make_the_marker_skip_its_tour`). `il2ks doctor` shows "a batch is running" (OK, not a warning) while a live process holds the writer lock; the warning is for a marker with no lock holder, i.e. a killed run (`test_doctor_does_not_warn_while_a_batch_is_running`).
  - **Equality** is tested table by table (`tests/integration/test_batched_level2.py`, `tests/db_canon.py`): batched ingest == per-mission ingest == after a rebuild,
    and batched reprocess == per-mission reprocess; plus a batch that re-ingests missions that moved tours (both tours refreshed) and a batch over several tours.
  - **Measured** (2026-10-05, `bench-ingest` on a copy of every 5th sample, 42 missions, machine loaded by other jobs, so wall clock and CPU swing 2x):
    wall 88.4 s and 84.1 s per-mission path (`BATCH_MIN` forced high) against 65.7 s and 62.6 s batched, about 26% faster (level 2 plus ratings 22-25% of
    the run before, 18-19% after; 11.7-13.6 s of it in the batched passes). First, quiet CPU-time run: 9.6 s before (level 2 2.8 s) against 6.5 s after (1.4 s).
    The saving grows with the batch: a player in many missions is recomputed once per pass instead of once per mission.
  - **Measured with the tour-based refresh** (2026-10-05, same 42 missions, one monthly tour, `bench-ingest`, wall clock on a loaded machine): per-mission path 68.7 s with the previous
    Touched-set version (level 2 18.2 s, median 350 ms per mission) -> 115.3 s with the full-tour refresh (level 2 51.1 s, median 1.0 s per mission; the other phases also ran 1.3-1.5x
    slower in that run, so about 2.8x for level 2 itself); batched 44.2 s -> 44.0 s (batched passes plus ratings 8.1 s -> 11.7 s). Batched stays far ahead of the per-mission path
    (44 s against 115 s). The per-mission cost now grows with the number of players in the tour: `recompute_players` is 80% of the refresh.
  - **Measured after merging per-tour Elo, streaks and medals** (2026-10-05, same 42 missions on a temp copy, one monthly tour, `bench-ingest`, machine loaded by other jobs): wall clock per-mission path 153.3 s
    (level 2 86.7 s, median 3.3 s per mission) against batched 94.6 s (-38%); `--cpu` (steadier): 45.3 s (level 2 31.0 s, median 1.1 s per mission, ratings 0.8 s) against
    18.0 s batched (level 2 8.6 s of it, ratings 0.3 s), 2.5x faster. Every refresh now also computes the tour's streaks and medals and replays only the touched tours' Elo.
  - **Measured after the roll-ups** (2026-10-05, `bench-ingest --cpu` on a temp copy, loaded machine, `[PROPOSED]`). Every 5th sample (42 missions, one monthly tour): per-mission level 2 20.0 s (median 289 ms) against 10.75 s
    (242 ms) with the whole-history code, batched 5.5 s against 6.5 s: with ONE tour the roll-up is pure extra work (tour rows plus the sums), so the per-mission path is up to 1.9x slower there. All 210 samples with `days:3` tours
    (9 tours; first 200 missions batched, last 10 one by one): `refresh_tours` median 2.54 s wall / 0.88 s CPU against 3.57 s / 1.41 s with the whole-history code (-29% / -38%), and the gap grows with the history because the old code reads
    every sortie of the touched players.
  - **Speed-up of the full-tour refresh** (2026-10-05, maintainer: keep the design, make the full refresh fast; "even 5 minutes per mission is alright, target 10 seconds at most"; `[PROPOSED]`, no semantics changed). All 210 samples in ONE monthly tour
    (copied out of `sample_data/`, 200 batched), median of 3 `refresh_tours({tour}, ratings)` on a loaded machine: SQLite 8.6 s -> 5.4 s (a first run under heavier load: 10.9 s -> 6.9 s; process CPU 3.0-4.3 s -> 2.0-2.5 s),
    Postgres 17 8.7 s -> 6.4 s; queries 411 -> 285. A real per-mission ingest of the last 10 samples after the 200 (parse and replay included): 8.0-9.8 s -> 5.0-7.5 s each. Dumps of the database
    after a fresh ingest equal the earlier one row by row (primary keys of the killboard, medal and streak tables differ: the players are chunked differently now). Where the time was (SQLite, before): reading
    the stored rows as model instances only to compare them (125,000 `Model.__init__` per refresh, 2.2 s), `clean_counters` and the counter fold (70 fields per row, tens of thousands of rows, 2-3 s with the
    profiler), and the fixed cost of three 400-player chunks (every grouped query ran three times). Changes: `dbutil.sync_rows` (stored rows read as value tuples, a model is built only for a changed or new
    row; used by the tour rows, the aircraft rows, the player aircraft scopes, the roll-ups, the medals), `clean_counters` / `aircraft_mods._fold` decide per field once, `CHUNK` 400 -> 2000 (fewer, bigger
    queries: the SQLite time of the refresh halves), scores rounded without re-cleaning in `_recompute_player_scopes`. What is left (SQLite, wall): about 60% is the database computing the 70-counter
    grouped sums (twelve scans of the tour's sorties at 80-190 ms, the 18,000-row `PlayerAircraftScope` roll-up read 0.5 s); the sorties of the tour are also read three times by medals and streaks
    (`achievements._load`, its replay `_load_pairs`, `streaks._read` twice) for about 0.7 s; `recompute_payload_elo` reads every air superiority sortie of all history (0.1 s, not tour-bounded). Not done:
    deriving `PlayerTourPool` / `PlayerRole` from one finer grouped query (floating sums would add in another order: not bit-identical), caching the loaded sorties between steps (global state for ~5%).
  - `il2ks dev bench-ingest` times the passes separately ("batched level 2 and ratings" in the header; their phases are added to the table).
- **Identity fields** are recomputed, never summed: `first_seen` = earliest spawn, `last_seen` = latest sortie end, `current_name` = name on the
  latest spawn (so an old mission imported late never overwrites a newer name). `PlayerName` is rebuilt from the sorties.
- **Players are never deleted**; one whose sorties disappear keeps the row and URL with zero counters. Players who only ever flew as gunner
  (12 in the samples) also have a `Player` row with zero counters; their profile should say "gunner only" rather than look empty `[PROPOSED]`.
- **`GameObject`**: created from the catalog; on later runs `cls`, `is_playable` and `is_known` follow the catalog, but `display_name` is only
  replaced while it still equals `log_name` (admin edits survive, TD-24).
- **`Country`** rows are created when missing and never touched afterwards (admin-editable).
- **REDFOR / BLUFOR** come from the country code: 5xx = REDFOR, 6xx = BLUFOR (maintainer, 2026-10-03). Coalition numbers from `CNTRS` still
  decide friend or foe. A mission whose `CNTRS` mixes 5xx and 6xx countries in one coalition gets a warning on its run.
- `Mission.settings` stores the raw `SETTS` string (not parsed yet).
- **Assists are stored split** (2026-10-04): `PlayerSortie.assists_air` / `assists_ground` (`assists` is their sum), summed by `ingest.counters`
  into the same two columns on every counter table (`PlayerMission`, `Player`, `PlayerAircraft`, `PlayerTour*`, the pools, `AircraftStats`); the
  score reads `assists_air` only (doc 13). Migration 0034 adds the columns.
- `Kill` (PvP only) is keyed by **`(victim_sortie, killer_sortie)`**: a sortie is lost once, and a killer sortie gets either the kill or an assist
  on it. `credit`, `tick` and `via` are attributes.
- `PlayerSortie` JSON: `ammo` = `{loaded, left, used, left_after_loss, releases, hits, unattributed, ordnance}` (keys are only ever added; the
  docstring of `ingest/persist.py::_ammo_json` is the schema; rules in doc 13); `damage_breakdown` and `timeline` link counterpart player sorties by
  DB id; positions are `[x, y, z]`; timeline entries carry an ISO UTC `at`. **Timeline keys**: `tick`, `at`, `kind`, `detail`, `pos`,
  `counterpart`, and on the hit rows (`kind` `hit_given` / `hit_taken`, doc 13 "Timeline hits") also `damage` (summed DMG fraction, 4 digits),
  `lines` (damage lines in the burst), `ammo` (log name of the gun ammo, or the ordnance key; absent when no hit lay near) and `ammo_kind`
  (`ordnance` or `other`; absent for a gun). Other rows, and rows written before the hit rows existed, have none of these keys; the page copes.
- Two sorties with the same `(account_uuid, spawn_tick)` in one mission would violate the unique key; the mission then fails. Replay never
  produces them.
- **Empty missions** `[PROPOSED]` (2026-10-03): aborted server starts produce missions with no sorties (4 of 210 samples: three 3-second ones and
  one 46-minute mission with nobody on it). They're stored like any mission (so re-ingest and reprocess stay uniform) but the mission list
  only shows missions with `sorties_total > 0`.
- **`IngestRun` growth** `[PROPOSED]`: every reprocess adds one run per mission. Keep the newest few runs per mission (e.g. 5) and always the
  one that wrote the current archive; prune older ones at the end of `reprocess`.
- **Speed** (measured 2026-10-04, 210 sample missions, 18M lines, one Windows dev machine). **Round 1:** `ingest --from` 344 s (median 1.3 s per
  mission, p95 3.5 s; before the speed-up: 842 s, median 3.4 s). Per mission: parse 31%, replay 18%, level 2 15%, archive 15%, persist level 1 8%,
  commit and other 12%. What changed `[PROPOSED]`: the parser fast path (above); `ingest.dbutil.update_rows` instead of `bulk_update`, whose
  `CASE WHEN` expressions cost about half of the ingest; SQLite `wal_autocheckpoint=10000` (a mission commit is far bigger than the default 4 MB); a
  `closest()` fix in the replay.
  **Round 2** (same day, about **25-40% less CPU per mission**, identical rows: `dump-db` diffs and the equivalence tests): the direct event
  builders and chunked line splitting (parser, above); replay dispatch by event class (`state.feed` handles hit and damage events, 87% of a log,
  before the general `match`, and returns early for AI attackers with no player owner); `closest()` is tightened (no work for empty hit logs, bounds computed once); the archive
  is written at **DEFLATE level 3** (`ingest.archive.COMPRESS_LEVEL`: 18 ms instead of 43 ms for a 4.7 MB log, 349 KB instead of 265 KB, readable
  by any zip tool); and the batched writes below. `[PROPOSED]`
  **Round 3** (explosion bursts, above; `--cpu`, 210 missions, noisy machine, same rows: `dump-db` equal but `server_uid`): parse phase 35-42 s
  before, 30 s after; in-process parse + replay of 30 missions, back to back: 6.1-7.0 s before, 4.3-4.7 s after (parse -35%, replay about -5%).
  **Event construction** (2026-10-04, repos-dd): events are **statically frozen only** (pyright, `@event_class` =
  `dataclass_transform(frozen_default=True)`), at runtime plain `dataclass(slots=True, kw_only=True)`: frozen construction was about 2.5x
  slower. `_oid` is a `cast` instead of the NewType call and `Pos` tuples skip NamedTuple's Python `__new__`. `parse_lines` -19% on 6 logs,
  bench parse phase -10..-12%; `dump-db` identical. Events stay comparable, no longer hashable (nothing hashes them). `[PROPOSED]`
  **Batched writes:** `update_rows(model, rows, fields)` is `bulk_create(update_conflicts=True)`, an `INSERT ... ON CONFLICT (pk) DO UPDATE`
  with many rows per statement (SQLite 3.24+ and Postgres; the rows must be complete, loaded without `only`/`defer`); `update_partial_rows` stays
  one `UPDATE ... WHERE pk` per row for rows that carry only their pk and the changed fields (a rescoring of every sortie, the two link columns of
  new sorties). `PlayerMission` rows and the aircraft sides and payloads of a mission come from batched writes and one grouped query instead of
  `update_or_create` per player. Revisit the per-row updates if Postgres over a network ever becomes a production path.
  **Explosion lines** (measured 2026-10-04): **99.96% of explosion hits have a player-owned attacker** (bombs and rockets never act as attacker, doc 12;
  the owner is the carrier), so a replay **drop-filter** (skip explosion lines of AI attackers early) saves almost nothing and was **not adopted**.
  **Burst coalescing** (merging consecutive same-tick explosion lines of one attacker into one parser event; estimated 25-30% less parse + replay)
  is **built** (round 3, "Explosion bursts" above).
  **Non-std tokenizer libraries** (measured 2026-10-04 against the parser after bursts; 12 sample missions, 1.0M lines, 327K non-burst; best of 3-5, noisy
  machine; maintainer rule: allowed if it gives more than 10% on tokenizing). **Nothing adopted.** The per-AType regex step (head match + `fullmatch`
  + `groups()`) is only about **10% of parse** (0.125 s of 1.3 s); event construction is about 45%, burst detection about 22%. Engines on that step:
  stdlib `re` 0.125 s, `regex` 0.28 s (2x slower), `google-re2` 4.3 s (35x slower, str->bytes copy per call; its win_amd64 and manylinux wheels exist,
  0.5-0.6 MB), `pyre2` (wheels exist, but `import re2` fails on Windows here), `hyperscan` (wheels, 2-2.8 MB, but no capture groups, so no tokenizing).
  Bulk string kernels (`polars` 1.44, wheels for win/linux x86_64+aarch64, **~52 MB** with `polars-runtime-32`; `pyarrow` 28-53 MB): a prototype that
  finds the explosion bursts in bulk (extract groups, run boundaries, group by) took 0.46-0.51 s per 1.0M lines against about 0.5 s for today's string
  operations, so parse went from 2.1-2.2 s to 1.9-2.15 s: 0-10%, inside the noise, for a dependency that doubles the installer. No lexer library fits
  (`lark`/`ply` are pure Python and slower than `re`); our own C/Rust extension would need CI-built wheels for win_amd64 and linux x86_64/aarch64
  (cibuildwheel, three more jobs, a release step per Python bump) and could at most save the 10% regex share. Revisit only if event construction is
  moved out of Python.
  **Speed round 4: measurement, nothing adopted** (2026-10-04, 42 of the 210 sample missions = every 5th, 17 MB zipped, `bench-ingest --cpu`, after bursts).
  Per mission median **250-265 ms** CPU, p95 about 650 ms, 12.3-12.8 s for the 42 (the hundreds-of-milliseconds goal holds for the median).
  Phases (share of CPU): parse 30%, replay 29-30%, level-2 recompute 22-23%, persist level 1 10-11%, archive 5%, Elo ratings 1%, rest 2%.
  Query count: about 240 statements per mission; 64 are the per-sortie `UPDATE` that links the JSON columns (`update_partial_rows`, 1% of the
  time), 18 new-player `INSERT`s, 13 sortie `SELECT`s, the rest one or two statements per level-2 table. cProfile top (inflated by call
  overhead, shares of the profiled run): `ammo._Analysis.closest` 10% (12.7 s of 130 s; `_damage_pass` 12%, the whole ammo analysis 16%),
  `parse_lines` self time 4.7%, SQLite `commit` 6% (wall clock only: 190 ms per mission through the filesystem, not CPU),
  `bulk_create` SQL compilation 7%, zip `open`/`write` 7% (wall clock, antivirus). Tried and **rejected** (each needs >= 5% end to end):
  (1) memoising `closest` per (tick, unit, attacker), the many damage lines of one tick share an answer: replay 2.91 -> 2.70 s (best of 4, in-process A/B),
  7% of replay, about 2% end to end; (2) `orjson` for the JSON columns: all JSON encoding is 0.3 s of the 130 s profiled run (0.2%); (3) GC off or
  thresholds raised during parse + replay: 5.27 / 5.50 s against 5.33 s default (best of 6), 1-3%; (4) bigger `bulk_create` batches: Django caps a
  SQLite batch at 999 bound parameters (15 sortie rows) and the time is the ORM's value preparation, not the statement count (3351 inserts for 42
  missions, 80 per mission); (5) SQLite pragmas: WAL + `synchronous=NORMAL` already, a commit is no fsync. **Not tried, the only lever left of
  size:** parse + replay (60% of CPU, pure Python, no database) in a process pool one mission ahead of the persisting process. It needs
  `MissionResult` pickling, spawn on Windows and frozen builds, and an ordering rule for missions that share players, so it is a design decision,
  not a tweak; it would help `reprocess` and history imports, not the live one-mission-every-few-hours path. Measuring note: with other jobs on
  the machine the same run varied 1.9x in CPU time (23.9 s, 12.8 s, 7.6 s), so compare two variants in one process, alternating, best of N, and
  diff `dump-db` (it differs only by the random `server_uid` of each fresh data dir).
  Tools: `il2ks dev bench-ingest <dir> [--cpu]` (copies its input to a temp dir, times each phase; `--cpu` times process CPU instead of the wall
  clock so antivirus and other jobs do not skew it, but Windows resolves CPU time to about 15 ms, fine for sums and medians) and
  `il2ks dev dump-db` (every table as sorted JSON lines, to diff two runs). `ingest` refuses an `after_archive` move or delete when the logs dir is
  inside `sample_data/` (real player data).
- **Catalog refresh** (`ops/migrate.py`, FR-OPS-3): after `migrate`, and on any later start, the stored rows are brought in line with the shipped catalog. The catalog
  files that are copied into stored rows (`CATALOG_FILES`: `weapon_mods.csv` significant flags, `payloads.csv`, `payload_aliases.csv`, `object_aliases.csv`) are hashed
  (line endings normalised) into `SiteSettings.catalog_fingerprint`; it is empty on a new database. When the hash differs from the stored one,
  `refresh_for_catalog_change` re-reads the loadout names from the stored payload ids, merges alias duplicates of `GameObject` (`Il-10` / `IL-10`, `B 29` / `B-29`; the merge keys its per-mission ammo rows on the full scope
  `(mission, aircraft, combat_role, weapon_mods[, mix], ammo)`) and rebuilds level 2 once through `_rebuild_all`, the one place that passes every config section to `rebuild_aggregates`, then records the hash.
  An empty database only records it. `migrate_if_needed` does this on a writer or `web` start when no migration is pending (under the writer lock, after a backup, because the merge deletes level-1 rows;
  a start that finds the lock busy leaves it to the next writer). When migrations ARE pending, the refresh runs right after them, under the same lock and the same backup, so an upgrade rebuilds at most once.
- **Verified end to end on the 210 sample missions** (2026-10-03, run three times; the last after the score inputs and Elo landed, with
  the same results and Elo stored = Elo recomputed for every player): no failures, zero bad lines and unknown
  keys, re-import skips everything with identical rows, `rebuild-aggregates` and `reprocess` reproduce level 2 **byte for byte** and keep every
  URL PK (PlayerAircraft included), and raw parts (split at their AType 15 headers) give the same result as the whole-mission import, including
  late parts after the originals were moved. Level-2 recompute for one mission's players takes 8–30 ms; a full rebuild 0.25 s.
