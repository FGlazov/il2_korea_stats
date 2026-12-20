# 10 — Roadmap

Status: `[PROPOSED]` (ordering) with `[DECIDED]` items marked in the requirement docs. Iterations are ordered by dependency, not by date.

## Iteration 0: Foundations and log discovery
- ✅ Get real IL-2 Korea DServer logs: 210 missions in `sample_data/` (gitignored), 2026-10-02.
- ✅ First version of [12_korea_log_format.md](12_korea_log_format.md).
- ✅ Validated a bailout rule against `sample_data/` (rule v2, FR-ING-14). Accepted for now and to be iterated later. The maintainer will compare notes with the other developer.
- ✅ Repo skeleton (2026-10-02): `pyproject.toml` (uv, Python 3.13, Django 5.2, granian, WhiteNoise), Django project with the first model
  (`GameObject`) and migration, `il2ks` CLI (`manage`, `db copy`, `dev anonymize`; the rest are stubs), ruff, pyright strict,
  import-linter contract, pytest (SQLite default, Postgres opt-in), pre-commit, GitHub Actions (lint, SQLite on Ubuntu and Windows,
  Postgres on Ubuntu), `docker/compose.dev.yaml`, `CLAUDE.md`, Claude Code hooks (ruff on edit, unit tests on stop).
- ✅ Test harnesses: DB portability (missing migrations, constraints, no Postgres-only features, SQLite → Postgres copy), simple reads
  (`tests/simple_reads.py`), and i18n template wrapping.
- ✅ Anonymizer (`il2ks dev anonymize`) plus 4 anonymized fixture missions in `tests/fixtures/logs/` (typical, most bailouts, two mission
  ends, no mission end), checked by a test.

## Iteration 1: PoC / MVP (single server, English)

### Part 1: ingestion ✅ (2026-10-03)
Done and verified end to end on all 210 sample missions (NFR-PERF-5): no failures, idempotent re-runs, `rebuild-aggregates` and `reprocess`
reproduce the same rows with stable IDs. Rules in [13_game_rules.md](13_game_rules.md), internals in [14_ingest_internals.md](14_ingest_internals.md).
- ✅ `core.logparse`: all known Korea event types, a generic fallback for unknown ones (TD-20), warnings capped per kind.
- ✅ `core.replay`: sorties, fates and outcomes (decision trees in doc 13), kills and assists (PvP and PvE), gunners, friendly fire, damage and
  hit breakdowns, timeline, bailout rule v2, suspected early bailouts, disconnects, resupply, parked resets, mission-ended sorties.
  Scenario and golden tests.
- ✅ Score inputs, computed now so later pages need no reprocess: combat role per sortie (air superiority / attack, by loadout), time on
  target, taxi accidents and strafed-on-the-ground losses, air-to-air Elo with prop and jet pools (FR-WEB-19/20).
- ✅ `core.catalog`: Korea object catalog (classes incl. crew and equipment, prop/jet), payloads, auto-registered unknowns, REDFOR/BLUFOR by
  country code.
- ✅ Ingester: discover → parse → replay → persist (level 1) → recompute level 2 per affected player → archive (kept forever). `ingest`,
  `watch`, `reprocess` (all, or `--since/--until`), `rebuild-aggregates`. `IngestRun` with completion reason. Remote log mode (FR-ING-16).
- ✅ Config file with a commented template (`il2ks.example.toml`), daily rotating structured log files (TD-27), vulture dead-code check.

### Part 2: frontend and operations (2026-10-03)
Status legend: ✅ merged, 🔧 in progress (an agent is on it), ⏳ queued. As-built details in [16_web_and_operations.md](16_web_and_operations.md).
- ✅ Web foundation: Pico CSS theme (military palette, light/dark), components, template tags, placeholder assets, style guide, 404/500.
- ✅ Pages: home, mission list/detail, player search, profile (ground-kill breakdown, hall of shame, per-aircraft table), player sorties,
  **sortie detail with timeline** (Open Graph tags for Discord).
- ✅ Page caching keyed on a data version (TD-28).
- ✅ Admin: branding (`SiteSettings`, safe logo upload, coalition emblems), hide player or mission, ingestion status page, object and
  country names.
- ✅ `custom/` template and static overrides (`il2ks custom copy/list/accept`, drift check in doctor).
- ✅ **HTTPS only**: bundled Caddy (domain, IP certificates, internal CA for testing), or bring your own proxy (nginx/IIS/Apache samples).
- ✅ `il2ks setup`, `doctor`, `web`, `run`, `createadmin`, `backup` / `restore` (automatic before migrations and daily), `service`
  (systemd / scheduled task). Install docs (`docs/install.md`), wheel packaging and a PyPI release workflow (⏳ first publish needs the
  maintainer's one-time PyPI/GitHub setup, doc 16).
- ✅ Ground-kill breakdown by category (OQ-33), replay fixes from the end-to-end run, bailout hardening (doc 13).
- ✅ Mission-end rules: outcome `airborne` / landed for sorties the mission end cut off, pilot fate `in_aircraft` + an "ended by mission end"
  flag (maintainer feedback, 2026-10-03); **reprocess all** as an explicit CLI option and an admin button (queued for `watch`).
- ✅ **Versioned templates** for `custom/` overrides: outdated overrides get a big warning in the admin (maintainer, 2026-10-03; TD-25).
- ✅ OQ-36: destruction before a disconnect is a normal loss (maintainer, 2026-10-03).
- ✅ Playwright harness and smoke tests (the key flows are listed under "Before the public release").
- ✅ Fixes from the Opus review (2026-10-03): Windows child processes orphaned by `schtasks /End`, a stale `run.json` blocking restarts,
  half-swapped restores, restore while running (refused unless `--force`, OQ-71), restore config path; SQLite WAL mode, the "data
  updated" time, admin password validators, Caddyfile validation, ETag details, logo deletion on Windows; Opus review #1 findings
  (installer, setup page, Docker; merged 2026-10-04).
- ✅ Fixes from the Opus review of 2026-10-04 (everything merged since ac9bada): chart axes in non-English languages, score backfill
  ignoring `[marks]`, migration 0011 atomic again (✅), deprecated `utc_date`/`utc_short` aliases, huge `?tour=` values, hidden-player
  sort order on the killboard, heavy JSON columns in list queries, tour-aware scores on the profile.

## Iteration 1.x: Easy install and polish
The maintainer asked (2026-10-03) to build everything up to the end of iteration 2 except the visual assets, which move to right after
the release gate.
- ✅ **Windows installer (option B)**, the top item: one service, Caddy, firewall rules, setup page. Unsigned (no code signing). Merged
  2026-10-04 with the review fixes: service account `NT SERVICE\il2ks` (OQ-41, OQ-68), password via a locked temp file and
  `/ADMINPASSWORDFILE=` (OQ-69), argument quoting, `python -P`; on upgrade it warns in a message box about outdated customized
  templates (log only when silent). ✅ CI-verified on 2026-10-04: silent install, doctor, site, upgrade check, uninstall and the
  real service test (`windows-installer.yml`, workflow_dispatch).
- ✅ First-run **web setup page** for the installer (game folder, domain, admin account): config written write-validate-replace, token not
  in logs, restart after the response.
- ✅ Docker Compose distribution (option A) for Linux/Wine hosts; no setup page in a container (OQ-70). ✅ Docker https smoke on Windows (2026-10-04): Caddy could not start under the compose hardening (file capability + `cap_drop: ALL`); fixed in the image, the smoke test now runs with the same hardening and ingests a fixture.
- ✅ **Ammo breakdown** (FR-WEB-18): per-sortie hits per ammo type, average hits-to-destroy per aircraft type, `/aircraft/` pages; per-ammo
  damage columns hidden (OQ-52). Real caliber names required before the release (maintainer, 2026-10-04).
- ✅ **PvE breakdown** (FR-WEB-21): kills and deaths by counterpart class ("how often does AA get me?").
- ✅ **`web` alongside `ingest`/`watch`** (maintainer, 2026-10-03): `web` takes the writer lock only when migrations are pending.
- ✅ **Whole-row links** in tables (FR-WEB-24, maintainer, 2026-10-03).
- ✅ **Flavor text** (FR-WEB-23): a few tasteful highlight spots, several variants each (two lines replaced, OQ-75).
- ✅ OQ-37 leftovers: the remaining placeholder icons from Tabler + NOTICE.
- ✅ **Regression guards for agent work** (maintainer, 2026-10-04): `il2ks dev check` (fast / quick / `--full`) is the one pre-commit gate
  for agents, hooks, pre-commit and CI; released migrations can't be edited; template compile test; Claude Code hooks (doc 08).
- ✅ **Ingest speed, round 1** (maintainer, 2026-10-04): compiled-regex tokenizer fast path (the generic tokenizer stays the fallback
  and reference), per-row UPDATEs instead of `bulk_update`, fewer WAL checkpoints: the 210 samples went from 842 s to 344 s (median
  3.4 s → 1.3 s per mission), identical rows. `il2ks dev bench-ingest` / `dump-db`. ✅ Round 2: about 25–40% less CPU per mission;
  ✅ explosion bursts in one event (about 35% less parse time).
- ✅ **Performance tests for the pages** (maintainer, 2026-10-04): server-side timing budgets next to the query budgets, a Locust load
  test (manual), front-end budgets (page weight, requests, LCP/CLS) in the Playwright job.

## Maintainer requests (2026-10-04)
- ✅ **Real ammo names** (FR-WEB-18): `ammo.csv` maps the game's names to plain ones (".50 BMG API", ".50 BMG INC", ".50 BMG API-T",
  "23×115 mm HEI-T", "HVAR 5 in"), with the real designation (M8 API) as a tooltip; not translated. Two Soviet sub-types are inferred
  (OQ-76).
- ✅ **Idiomatic translations**: flavor text is translated for meaning and tone, not word for word (TD-24 drafts). All 1,000 strings drafted in five languages (2026-10-04), UI strings by context, address forms per language; human
  review by native speakers is still open.
- ✅ **Hall of shame**: "Strafed on the ground" moved to "Other totals" (OQ-73); the second tile is **friendly-fire incidents** (OQ-72).
  The quip depends on the kinds of incidents (taxi only, friendly fire only, both, none), with a warmer variant above the 90th percentile
  (OQ-74).

## Decisions to apply (maintainer answers, 2026-10-03; doc 02 "Maintainer decisions")
Do these while merging the finished branches, before the release where they touch release items:
- ✅ Local time: locale-native formats; zone only in the footer; show when the next tour starts.
- ✅ Tours: current tour by default with an all-time toggle; "Sorties in <tour>" framing; flavor text for an empty tour.
- ✅ Ammo: hide the per-ammo damage columns (keep hits).
- ✅ Killboard: `assists` config toggle, off by default. Streaks: a per-player "best streaks" tab. Per-tour killboard and streaks.
- ✅ Score: percentage penalties by outcome (death 80%, capture 50%, plane lost 20%, configurable; OQ-67), flat friendly-fire and early-bailout penalties.
- ✅ Leaderboards: Elo (jet, prop) and ground proficiency on the home page; the rest on the leaderboards page.
- ✅ Aircraft: rank a type's top pilots by skill (per-type Elo / ground proficiency); per-type Elo.
- ✅ Doc 15: list every icon file in the designer brief (generated by `il2ks dev assets`; a test fails on drift).
- ✅ Rams: tested on the samples (17 rams, 13 between enemies, no false positive found); `credit_rams` defaults to on
  (maintainer, OQ-89: rams count for both pilots).
- ✅ Windows installer: virtual service account `NT SERVICE\il2ks` (OQ-41).
- ✅ **Run the tests in parallel** (maintainer, 2026-10-03): pytest-xdist in `il2ks dev check`; the full suite went from ~11 min to ~2 min.

## Before the public release (maintainer, 2026-10-03)
- ✅ **Playwright end-to-end tests on the key flows** (30 tests): (1) a player opens their latest sortie and follows the link to an enemy's
  sortie; (2) someone browses several missions and opens a couple of sorties; plus search → profile → sortie and mission → find yourself →
  sortie.
- ✅ **Times in the viewer's local timezone** (FR-WEB-17; TD-15 as built; OQ-42..44).
- ✅ **Bailout rule v3** (FR-ING-14, doc 13 "as built"): ejection spawn (Rufus's method 1) and the pilot-not-dead gate. Servers need
  `il2ks reprocess --all`. The height arm waits for heightmaps (OQ-39).
- ✅ Stretch, before the release: **stat highlights** (FR-WEB-22): Top 10% / 25% badges against every player with enough sorties.

## Iteration 2: Live data, languages, richer stats
Pulled into the current run (maintainer, 2026-10-03); the release doesn't wait for any of it.
- ✅ **Tours** with configurable length (monthly by default) (TD-26), on the profile, sortie and mission lists; localised titles.
- ✅ **Online now**: current player counts and the list of players, plus in-progress missions (FR-ING-12, FR-WEB-15).
  ✅ `{% online_now %}` on the home page.
- ✅ **Translations** pipeline and LLM drafts for Russian, German, Spanish, French, Brazilian Portuguese (TD-24); ✅ consistency pass
  (2026-10-04: one term per concept, du/vous/вы/tú/você); ⏳ update after the English copy pass, then human review.
- ✅ **Game object names**: admin overrides and translated defaults (TD-24, FR-ADM-5).
- Features from the maintainer's mods, through proper extension points (TD-16):
  - ✅ Score concept (separate air and ground scores), leaderboards and rankings; pages for the air-to-air Elo (prop/jet pools) and ground
    score per hour on target (FR-WEB-19/20); percentage penalties; per-type Elo.
  - ✅ Stats by aircraft (FR-WEB-8). ✅ Split rankings by prop/jet (filter) and fighter/attack (grouped boards).
  - ✅ Killboards (FR-WEB-9), per tour, and ironman streaks with best streaks. ✅ Rams as a `[rules]` toggle (0.5 s / 15 m); a death in the parachute always counts
    (OQ-61).
- ✅ Light charts (FR-WEB-16).

## Public release gate
**Target: roughly 3 weeks from 2026-10-02, around 2026-10-23** (maintainer). These items are **required before it** (the list grows as
decisions are made):
- ✅ Game object names: project-set English defaults plus admin overrides (TD-24, FR-ADM-5).
- ✅ Windows installer (option B), unsigned (doc 07); CI installs, upgrades and runs doctor on a Windows runner.
- ✅ Playwright tests on the key flows, times in the viewer's local timezone, and bailout rule v3 (section above).
- ✅ **Accuracy** (maintainer, 2026-10-04; rounds fired = loaded − left on sorties without a resupply, 66% of samples; overall 6.3%, air 2.8%, ground 7.0%): hit percentage for air-to-air and for ground fire (per sortie, per player, per aircraft
  type). Needs research first: which log fields give the rounds fired (ammo counts at spawn/landing/end, resupply) next to the hits
  we already count (doc 12), how to split air from ground fire, and how gunners and rockets/bombs fit in.
- ✅ **Profile rework** (maintainer, 2026-10-04): split the player page into an **air-to-air** part and an **air-to-ground** part;
  the hall of shame near the top; the **latest 5 sorties** near the top with a "View all sorties" button to the full list.
- ✅ **Two new skill boards, as visible as Elo and ground score per hour** (maintainer, 2026-10-04): **interception** (an air
  superiority pilot's proficiency at shooting down bombers and attackers) and **tank busting** (tanks destroyed per hour on
  target). On the leaderboards next to Elo and ground per hour, and in the home page's top boards. Queued after the leaderboard
  rework lands.
- ✅ **Achievements / medals** (maintainer, 2026-10-04): tiered achievements beyond quips (e.g. 5/10/20/50 air kills in one life,
  X weeks in a row played), computed at ingest, shown prominently on the player page, "earned in this sortie" on the sortie page, an
  overview page. The implemented list and further ideas go to [17_achievements.md](17_achievements.md) for the maintainer's review.
- ✅ **Language selector with flags** (maintainer, 2026-10-04): country flags next to the languages (US for English, Russia,
  Germany, Spain, France, Brazil) so the selector reads as clickable; default to the visitor's OS/browser language when shipped
  (Portuguese variants → Brazilian Portuguese), else English; an explicit choice wins.
- ✅ **Pilot fate shown as Dead / Captured / Survived** (maintainer, 2026-10-04): Dead and Captured override every other fate,
  "unknown" reads as Survived; fate next to the outcome on the sortie previews; Mission is no longer a default column there.
- ✅ **Sortie timeline: damage and hits** (maintainer, 2026-10-04): a column for percent damage taken / given (empty unless the
  event carries it); significant hits (e.g. over 0.1% damage) as timeline rows; ammo used matched to the nearest significant damage
  event. Starts after the ammo-after-loss work lands (same attribution code).
- ✅ **More sortie flavor text** (maintainer, 2026-10-04): quips for more extreme events on the sortie page, e.g. several bombers
  or attackers shot down, lots of assists but no kills ("the kills went to the rest of the flight", in the usual warm tone), and
  other standouts (a very quick first kill, a very long sortie, heavy damage brought home with kills, many ground targets, shot down
  by an AI gunner, a ram). Most notable event wins, several variants each, idiomatic translations.
- ✅ **Ammo used after a loss** (maintainer question, 2026-10-04; release events are commands, not counts: no release = 0 used, else unknown, OQ-101): when the end-of-sortie ammo record comes after the aircraft was
  lost (bailout, climb-out, disconnect), take bombs and rockets used from the release events (exact) instead of showing "unknown"
  for everything; only gun ammo stays unknown. Clearer notice wording ("the game writes it when the sortie ends, after the loss").
- ✅ **Strafed after landing** (maintainer, 2026-10-04): an aircraft that landed and is then destroyed by an attacker on the ground counts as
  strafed even if it was damaged in the air before the landing (today only when every hit came after the landing); crash-landings stay
  "shot down". Plus quips for being strafed on the sortie page. Starts after the assist split (same files).
- ✅ **Explosion bursts in one event** (2026-10-04): consecutive same-tick explosion lines of one attacker are one parser event, about 35% less parse time. Non-std tokenizer libraries evaluated: none is more than 10% faster (regex is about 10% of parse), so none is used.
- ✅ **Sortable sorties with optional columns on the mission page** (maintainer, 2026-10-04): the mission detail page's sortie table sortable by its
  columns (pilot, aircraft, outcome, fate, kills, damage, flight time, …) and with the same optional "Columns" control as the other lists.
- ✅ **Optional columns** on the player, mission and aircraft lists (maintainer, 2026-10-04): the default view stays as it is;
  visitors can add sortable columns (Elo, K/D, scores, …) from a small "Columns" control, kept in the URL.
- ✅ **Stat marks for Elo and scores** (maintainer, 2026-10-04): Top 10% / 25% next to Elo jet/prop, air score, ground score and
  ground score per hour, like the existing ratio marks.
- ✅ **Killboards by aircraft type** (maintainer, 2026-10-04): on the player killboard (and the profile), the enemy types a pilot
  shot down most and the types that killed them most, above the player-vs-player table (more important than it). On the aircraft
  page, a killboard by enemy type with the exchange rate ("how do I counter this plane, what should I fly?"), with a filter for
  intercept flights only (air superiority vs air superiority).
- ✅ **Assists received as a killboard detail (OQ-81) and a page with all of a player's streaks, linked from their sortie page (OQ-82)** (maintainer, 2026-10-04).
- ✅ **More fitting icons** for the gaps in doc 15, other icon sets allowed (OQ-95).
- ✅ **Interception counts transports; strafing needs significant damage by another object after landing (a failed landing of a damaged plane = crashed)** (OQ-102, OQ-112, maintainer 2026-10-04).
- ✅ **Pagination** (OQ-96): 10 missions, 20 rows per page. Exception (maintainer, 2026-10-04): the sortie page's timeline is not paginated (a detail page; a higher
  time and query budget is fine). 🔧 ✅ SVG icon sprite (one cached `/sprite.svg`; real-log mission page 87 → 55 KB).
- ✅ **Home page** tour-aware with six boards (3×2, incl. play time) (OQ-79, OQ-104); Elo "encounters".
- ✅ **Flip `FIRST_RELEASE_DONE`** (template versions start counting from v1; TD-25), together with the squash below (0.1.0, 2026-10-05).
- ✅ **Squash the migrations into one initial migration** (maintainer, 2026-10-04), as the last step before the **first** release
  only (later releases ship their migrations as they are): a new
  database is created in one step instead of replaying the development history (faster installs). Done once, with the
  released-migration guard's maintainer override (`IL2KS_ALLOW_RELEASED_MIGRATION_EDIT=1`); development databases are recreated
  afterwards (or marked applied with `migrate --fake-initial` after checking the schema matches). Backfills in `ops/migrate.py`
  that only exist for pre-release databases can go at the same time. The list (2026-10-05 docs pass): `ops/migrate.py` `BACKFILL_*` and
  `_run_backfills` with `SiteSettings.backfills_done` (keep the catalog fingerprint), the data migrations that only trigger backfills
  (0029, 0045, 0048, 0049, 0055) disappear in the squash; `config.py` `RENAMED_SCORE_KEYS` / `_renamed_key_warnings` and their doctor
  output and tests; `ops/checks.py` `ammo_mix_check` (points to a docs section that no longer exists); the `parachute_deaths` comment
  in `core/replay/toggles.py`; the "upgrade backfill" docstring in `ingest/achievements.py`.
  Compat code removed (2026-10-05): all `BACKFILL_*` steps and `_run_backfills`, `RENAMED_SCORE_KEYS` and the config warnings, `ammo_mix_check`, with their tests; `SiteSettings.backfills_done` became `catalog_fingerprint` (migration 0077, squashed away with the rest).
  Squashed (2026-10-05, for 0.1.0): 0001..0077 became one `0001_initial`; a fresh SQLite database from it has exactly the
  schema (tables, columns, defaults, foreign keys, indexes incl. partial ones) and seed rows of the old history; the tests
  that migrated to old migration names are gone.
- ✅ **More branding for server admins** (maintainer, 2026-10-04; incl. `.woff2` font upload): extra links in the top navigation row (up to 30) after the built-in
  ones (Discord, forum, Patreon…), with a recommended maximum measured on real widths (the maintainer guesses 3); custom color schemes
  where nearly every color is a token admins can change, for light and dark; fonts if feasible (self-hosted, no third-party CDN).

- ✅ **Achievements v2** (maintainer review of doc 17, 2026-10-04, OQ-105): per-tour achievements (reset at tour start, "All time"
  shows all), new achievements (Elo and ground-score milestones, ram, first blood, double/triple/quad kills, aircraft types, landing
  streak, Ace in a Day, hall-of-shame medals), rarity percentage on hover, rarer medals stand out, a recently-earned feed on the home
  page, ribbons for the simpler achievements.
- ✅ **Column descriptions** (maintainer, 2026-10-04): every column whose meaning is not obvious explains itself on hover (and on
  focus / tap).

- ✅ **Stats delay** (FR-ING-25, 0.5.0; maintainer, 2026-10-31): `[live] delay_minutes`, default 10; who is online stays current, the site says there is a delay without the
  length, and a mission that ended is published at once.
- ✅ **Live sorties** (FR-ING-15; maintainer, 2026-10-04: "killer feature", before the release, well tested): one live pipeline feeds the
  online-now list and provisional sorties of a running mission; sortie and mission pages say the stats may still change; an admin toggle,
  on by default. Defaults (provisional rows count in boards right away, Elo at the final pass, about 2 min between passes) are OQs.
- ✅ **Front-page image** (maintainer, 2026-10-04, "definitely for the first release"): an admin option, off by default, to show a large
  image (e.g. a map of the current situation) dominating the home page, read from a server file path and picked up within ~10 s; the
  file is validated and re-encoded like the logo, never served directly. An embed (iframe) mode later.
- ✅ **Weapon mods** ✅ foundation (payload table, `weapon_mods.csv`, WM bit k = mod k verified on 30.7k spawns, Modifications row); ✅ **the "significant modifications" filter** (maintainer, 2026-10-04; was after the release): the new payload table
  (one row per vehicle and payload id, the newest version for all sorties) and `weapon_mods.csv`; mod names on
  the sortie page; an aircraft-page filter by the mods that change performance a lot: MiG-15bis Anti-G suit (5), NR-23 cannons (1),
  improved air brakes and wing (2), all combinations; F-51D 150-grade fuel (4); a mods table with effectiveness.
- ✅ **Aircraft page role toggle and loadout effectiveness** (maintainer, 2026-10-04): all / air superiority / attack scope for the type's
  stats; average Elo of a loadout's pilots, kills per sortie and K/D for air-superiority loadouts, ground score per hour for attack ones.

- ✅ **More e2e user flows** (maintainer, 2026-10-04): aircraft weaknesses from a shot-down-by-type row, leaderboard comparison, aircraft
  filters, achievements to the earned-in sortie, columns + sort + reload, deep links and OG tags, admin hide removes a player everywhere,
  past tours, rivalry to killboard, streak history, phone viewport, no-JS sorting and filtering, keyboard-only row open.

- ✅ **Admin-configurable quips** (maintainer, 2026-10-04, first release): a global switch (on by default); per quip spot: defaults,
  defaults + own, own only, or off; hide single default quips; own quips per language or for all; plain escaped text.

- ✅ **Pilot health and aircraft damage on the sortie page** (maintainer, 2026-10-04, OQ-115 follow-up): remaining pilot health and
  aircraft damage, 0% health when the pilot died, 100% damage when the aircraft was destroyed.
- ✅ **Favourite loadout only** on the profile's per-aircraft rows (OQ-117, changed 2026-10-04): the mod-set and hits-by-ammo detail goes.

- ✅ **Admin-configurable achievements** (maintainer, 2026-10-04, before the release): like the admin quips, an admin page to switch
  each achievement and shame medal on or off, rename it and edit its description per language (blank = the built-in default), and change
  tier thresholds; defaults unchanged; changed thresholds apply through the level-2 recompute (`rebuild-aggregates`, or an admin
  "recompute achievements" button queued for `watch`), with a note that holders and rarity change. Custom conditions belong with the
  post-release scripting item.

- ✅ **Batched level 2 for long runs** (built 2026-10-05 on a worktree branch, how it works: doc 14 "Batched level 2"; maintainer, 2026-10-04; ingest speed, not a gate): for batches of 20+ missions (a backlog
  `ingest`, `reprocess`) collect one `Touched` set and apply level 2 at every 10% and at the end; ratings and thresholds once at the end in
  mission order. Today `reprocess` recomputes level 2 per mission and then rebuilds everything. Final state must equal a rebuild; small
  batches unchanged. Estimated 15-25% faster big batches. **Changed (maintainer, 2026-10-05):** no per-entity `Touched` tracking: a
  batch tracks only the touched tours and fully refreshes them; the same tour refresh replaces every other level-2 refresh too
  (single missions, live passes, rebuilds; maintainer, 2026-10-05).
- ✅ **All-time stats = sum of the tour stats** (maintainer, 2026-10-05; doc 14): level 2 refreshed per tour, all-time rows built from
  the tour rows, so a recompute no longer grows with a player's whole history. Inventory and plan first (what sums, what can't).
  **Merged 2026-10-05:** one level-2 path `refresh_tours(tour_ids, ratings)` with the per-tour order in doc 14 (rows from level 1, the tour's Elo,
  its streaks and medals, then the all-time roll-ups of Elo, streaks and medals; Elo, streaks and medals start over in a tour); the
  counters, killboards and aircraft rows are still recomputed from level 1 for the all-time scope.

- ✅ **Aircraft page: every section follows every filter** (maintainer, OQ-122, 2026-10-04): tiles, Loadouts, Modifications, matchups,
  top pilots, hits to destroy and ammo mixes follow the tour (all time included), the role toggle and the significant-mods filter (for
  hits to destroy and ammo mixes: the destroyed aircraft's sortie); the "not filtered" notes go.

- ✅ **Maintainer answers of 2026-10-05** (doc 02): career medals with all-time thresholds 5x the per-tour ones and a new "tours in a
  row" medal (OQ-128); translated weapon-mod names; outcome penalties never improve a negative score.

- ✅ **Flight-time score** (maintainer, 2026-10-05, before the release): an admin toggle, off by default, that gives air-score points
  per hour in the air at a configurable rate, so a quiet intercept patrol (or one that deterred the bombers) still counts.
- ✅ **New tour on a decisive mission** (maintainer, 2026-10-05, before the release): an admin toggle, off by default, that starts a new
  tour after a mission won by one side (dynamic campaigns that run for weeks); research first which log events carry the result.

- ✅ **Game rules in the admin** (maintainer, 2026-10-05, before the release): the game-rule settings of il2ks.toml (score values,
  tours, rule toggles, leaderboard minimums, live intervals) editable in the web admin, applied by `watch` like the other rule pages;
  machine settings (paths, domain, ports, database, backups) stay in il2ks.toml.
- ✅ **Docs describe only the released software** (maintainer, 2026-10-05): no "older versions" in docs/ (nothing was released yet);
  pre-release compatibility code goes with the migration squash.

## Maintainer's view pass (2026-10-05, before the release)
- ✅ **Names and help texts**: "ground score per hour on target" is called **attack proficiency** everywhere; help texts for
  self-explanatory things go (the maintainer's list plus any other where the context is enough); mission list intro text goes.
- ✅ **Extra columns**: the optional-columns control is called "Extra columns", a collapsible block with the choices as checkboxes on
  the page (no dropdown scrolling); toggling keeps the table's horizontal scroll; the row's name column stays visible when scrolling right.
- ✅ **Layout**: home page: the longest ironman streak block moves to the leaderboards, "Recently earned" below the last mission,
  "Online now" above it; the tour selector sits in the banner right of the player search on the home page and right-aligned on the
  title line of every other page (the player page's selector was far too big).
- ✅ **Lists**: aircraft list defaults Aircraft, Sorties, K/L, Survival, Attack proficiency, Elo (the rest optional); player list
  defaults Player, Flight time, Elo, Attack proficiency, K/L, longest kill streak, longest ground kill streak; ironman streaks become a
  leaderboard with extra columns and ground kills by default.
- ✅ **Aircraft page**: hits to destroy and ammo mixes in one table, a mix shown as average hits per ammo type in its stored order
  (e.g. 5.4 + 2.7); mixes, modifications and loadouts need at least 10 events; those three tables paginated; loadouts get an air
  superiority / attack tab under "All" with only the columns of that mode; the maintainer's list of help texts removed, the loadout
  text shortened per mode.
- ✅ **Player page**: all / air superiority / attack toggle; air-to-air and air-to-ground sections can be reordered; "Other totals"
  condensed into about 4 columns.
- ✅ **Separate air and ground ironman**: losing an attack sortie doesn't end the air ironman life and the other way round (so air
  pilots can ground-pound without fearing for their streak); on the player page and the leaderboards.
- ✅ **Bug report** (not a bug: the career medals had 5x all-time tiers; their tour variants now have their own names): a pilot who is a tank buster in the current tour but not all time, after a full ingest: check the all-time
  refresh at the end of a batch (or explain it: career medals have 5x all-time thresholds).

## Maintainer's second view pass (2026-10-05, before the release)
- ✅ **Extra columns stand out**: the collapsible looks clickable (chevron, button styling, hover/focus colors).
- ✅ **Top 5% and Top 1% marks** next to Top 10% / 25% everywhere, and marks on the sortie page for the sortie's own numbers.
- ✅ **Ironman boards**: fixed columns Player, Sorties in a row, Air kills, Ground kills (no extra columns, no since/until); a third
  ironman without a role filter (any loss ends it), on the boards and the player page.
- ✅ **Sortie page**: the damage section collapsed, below the timeline.

## Maintainer's third round (2026-10-05, before the release)
- ✅ **Branding**: admin background images for the home banner and the header (focal point, darkening overlay), the uploaded logo as
  the browser tab icon, the navigation-links help text next to its fields.
- ✅ **Damaged-landing medal** counts a damaged landing even when a repair and more flying follow.
- ✅ **Minified JavaScript and CSS** in the production static pipeline.
- ✅ **Extra columns** inline with the other filters, with a live "chosen/available" count.
- ✅ **All sorties page** (`/sorties/`), and a navigation dropdown after Players, Aircraft and Leaderboards with Missions and Sorties.

**Not gates** (ship when ready, before or after the release): human review of the translations (LLM drafts are in, TD-24), README
screenshots. Everything else the maintainer listed on 2026-10-04 (ammo names, stat marks, iteration 2 items) is required and built.

**Released** as the public beta **0.1.0** on 2026-10-05 (maintainer): migrations squashed, template versions counting, PyPI
through trusted publishing.

## Version 0.2.0 Road map
Status legend as above. All items started 2026-10-07 (one Sonnet agent per group, orchestrated); ✅ = merged to main, with the as-built pointer under each item.
- ✅ **Doctor: are pages compressed?** (maintainer, 2026-10-05): with an own reverse proxy (nginx, IIS, Apache) the pages are
  only compressed when the proxy does it (`docs/reverse-proxy.md`, requirement 6; the bundled Caddy always does). A
  `doctor` check fetches a page through the public address and warns when it comes back without `Content-Encoding`. (Not
  Django's GZipMiddleware: it would compress in the single Python process on every hit and replace Caddy's zstd.)
  - *As built*: the doctor check `pages_compressed`: doc 16 "Operations", doc 07.
- ✅ **"Delete all data and reprocess" in the admin** (maintainer, 2026-10-05): a second button next to *Reprocess all*
  that deletes every ingested row (missions, sorties, players, tours and everything derived from them) but keeps the admin
  settings, then reprocesses every archived mission, so the tours are cut again from the current tour settings. Open
  before building: which rows count as admin settings besides `SiteSettings` and the game rules (hidden players and
  missions, object name overrides, manual tour names / periods, achievement settings); a backup first; a typed
  confirmation like other destructive actions.
  - *As built*: doc 14 "Delete all data and reprocess", doc 16 "Admin", FR-ADM-4. Review fixes (2026-10-07): the marks are saved before the wipe (`wipe-state.json`) and applied as rows come back, so hidden players and missions are never public, also after a crash; player, mission, sortie and tour keys are kept, so links survive. Defaults: OQ-137.
- ✅ **Markdown pages in the navigation** (maintainer, 2026-10-06): besides an external URL, a navigation link can open an
  internal page rendered from Markdown (server intro, flavour text, rules), several pages each with its own link. Design
  `[PROPOSED]`: a `Page` model (slug, title, Markdown source, rendered HTML), served at `/p/<slug>/` in the site layout; `NavLink`
  points at either a URL or a page. Rendering with `markdown-it-py` (CommonMark, pure Python) and the HTML sanitized with `nh3`
  (allowlist of tags and attributes, only http/https/relative links), done once on save, never per request; a new render bumps the
  data version (TD-28). **Scope for 0.2.0 (maintainer, OQ-133, 2026-10-07): Markdown typed in the admin** (with a preview), nothing
  polled and no file on the server. **Images may be hotlinked**: `![](https://...)` stays a link to the remote host (the page's
  content security policy allows https images). **Languages**: a page has one base text, shown in English by default, plus optional
  translations for the site's other languages; a viewer whose language has no translation gets the base text; no language is forced.
  Later, if asked: a source URL that `watch` polls (through the SSRF guard below; interval, timeout, size cap, last good copy kept, the
  error shown in the admin) and admin-uploaded pictures through the background-picture pipeline.
  - *As built*: doc 16 "Markdown pages", doc 06 (`Page`, `PageTranslation`, `NavLink.page`), FR-ADM-2. Review fixes (2026-10-07): a renderer version with a re-render after upgrades, `script-src 'self'` on `/p/`, a warning for `http` images. Defaults: OQ-139.
- ✅ **"Powered by il2ks" links to GitHub** (maintainer, 2026-10-06, next version): the footer line (`base.html`) links "il2ks" to
  https://github.com/FGlazov/il2_korea_stats; the link text stays inside the translated string.
  - *As built*: doc 16 "Notice banner and footer".
- ✅ **Small ops items** (maintainer, 2026-10-06): a **health endpoint** (`/healthz`: 200 with a one-row database read, no auth, never
  cached, for uptime monitors), **sitemap and robots** (`sitemap.xml` of visible players, aircraft and missions, `robots.txt`; so pilots who
  search for their nickname find the server) and **`[backup] copy_to`**: a second folder (another drive or a share) that each backup is
  copied to, with an option to mirror the mission archive there too (the archive is the source of truth and the backups leave it out).
  - *As built*: doc 16 "Serving" (`/healthz`, sitemap, robots) and "Operations" (`copy_to`), doc 07. Review fixes (2026-10-07): the sitemap lists the `/p/` pages and caches only with a public address; the backup copy runs in a background thread into `copy_to/<server_uid>/`.
- ✅ **Admin login protection** (maintainer, 2026-10-06; from the design review: the admin is a public HTTPS login with no lockout, and one
  password gives uploads, custom quips and rule changes). `[PROPOSED]`: **django-axes** with its database handler (no cache service to run,
  NFR-INS): lock an account **and** a client address after 5 failed attempts for 15 minutes (`[web] login_attempts` / `login_lockout_minutes`),
  reset on success, a plain "try again in N minutes" page; the client address taken from the proxy header only in production behind
  Caddy or an own proxy (the same trust rule as `SECURE_PROXY_SSL_HEADER`, so an attacker cannot spoof it); failed attempts and lockouts in the
  structured log (TD-27); locked accounts listed in `il2ks doctor` and unlockable in the admin. Optional TOTP second factor later, if admins ask.
  - *As built*: NFR-SEC-8, doc 16 "Serving". **Differs from the item**: locked accounts are listed in `il2ks doctor`, unlocking is `il2ks admin unlock` on the command line (an admin page cannot help while the admin is locked out); the lock is per account and address pair plus a looser per-address lock (review fix 2026-10-07; the first build locked "account or address"); a port in `X-Forwarded-For` (IIS) is stripped.
- ✅ **Dependency updates and audit** (maintainer, 2026-10-06; NFR-SEC-5 was still only proposed). `.github/dependabot.yml` for the **uv lock
  file** (`pip` ecosystem, weekly, minor and patch updates grouped into one PR, majors separate) and for **GitHub Actions**; a `pip-audit` step
  over `uv.lock` (`uv export` then `pip-audit -r`) in CI on every push and on a weekly schedule, **blocking** (a known vulnerability fails the
  job; a false positive gets an ignore with a dated reason in the workflow). The release checklist (`docs/releasing.md`) gets "audit clean".
  - *As built*: NFR-SEC-5. **Differs from the item**: the Dependabot ecosystem is `uv` (not `pip`); the audit is its own workflow, `.github/workflows/audit.yml`.
- ✅ **SSRF guard for outbound fetches** (maintainer, 2026-10-06; needed by a later polled Markdown source, and by any later webhook or
  update check; built now so the first outbound fetch has it). One helper, `serving/outbound.py` `[PROPOSED]`, that every outbound request goes through: http and https only;
  the host is resolved first and every resolved address must be public (refuse loopback, private 10/8, 172.16/12, 192.168/16, link-local
  169.254/16 incl. cloud metadata, multicast, `::1`, `fc00::/7`, `fe80::/10`, and IPv4-mapped IPv6 forms of those); the connection is made to
  the checked address with the host name only in the TLS SNI and `Host` header (no second lookup, so DNS rebinding cannot swap the target);
  redirects are followed at most 3 times, each target re-checked; a response size cap and a timeout; an allow-list in `il2ks.toml`
  (`[outbound] allow_private = [...]`) for admins who really want a LAN source, off by default. Unit-tested with fake resolvers.
  - *As built*: NFR-SEC-9, doc 05 TD-13, `serving/outbound.py`. Nothing calls it yet. Review fixes (2026-10-07): one deadline for the whole call including the headers, `fec0::/10` refused.
- ✅ **Template versioning that tells breaking from cosmetic** (maintainer, 2026-10-06; since 0.1.0 every CSS or template edit raises a version
  and shows every customizing owner a red banner, so the warning will be ignored). `[PROPOSED]` (TD-25): a two-part version `vN.M` in the header
  line: **N** changes only when the override contract changes (a `{% block %}` added, removed or renamed; a context variable or an include that
  the template reads; an element id or class that the built-in CSS or JS targets; a filter or tag removed), **M** for everything else (wording,
  layout, colours, markup inside a block). An override on an older **N** is `outdated` (red banner, installer message box, doctor warning, as
  today); an older **M** is `behind` (shown in `il2ks custom list` and on the admin's custom-overrides page, no banner, no pop-up).
  `il2ks dev bump-templates` infers the part: it diffs the old and new template for block names, `{% include %}` targets, variables used and
  ids / classes referenced from `site.css` and the scripts, and bumps N when any of them changed, else M; `--major` forces N for a change the
  diff cannot see. The hash check stays as it is, so an edited file still needs a bump. Release notes list only the N bumps.
  - *As built*: doc 05 TD-25, doc 16 "Customization". **Differs from the item**: there is no admin page for custom overrides (the "behind" state is CLI-only); includes and variables count only when removed, and the contract also covers URL names and static paths. Whether added blocks and selectors should be M: OQ-141.
- ✅ **Side balance**, per mission and per player (maintainer, 2026-10-06).
  - *Per mission*: the pilots per side (`Mission.redfor_players` / `blufor_players`, next to the sortie counts that exist) on the mission page
    and as optional columns of the mission list; per tour and all time, the share of sorties flown per side (from the aircraft tour rows'
    `sorties_redfor` / `sorties_blufor`, no new table) as one line on the home page's last-mission block and on the leaderboards.
  - *Per player*: "how often do you fly each coalition" (`sorties_redfor` / `sorties_blufor` as counters, summed per tour and all time; the
    profile's "Other totals" shows the split) and "how often do you fly for the side with fewer players" (`sorties_underdog`, shown as a share
    of the counted sorties, with a stat mark like the ratios so a loyal underdog stands out; no quip).
  - *Counting the sides* (maintainer, OQ-134, 2026-10-07: "see the original IL-2 stats for inspiration; count the players per side spawned
    in at any time and weight it by time"): a side's strength is the **time-weighted number of pilots spawned in** (open pilot sorties, from
    spawn to the sortie's end; gunners count with their pilot's aircraft). Per mission: the average over the mission's time per side
    (`Mission.redfor_players` / `blufor_players` become these averages, one decimal, next to the plain sortie counts). Per sortie
    `[PROPOSED]`: the pilot is the underdog when, averaged over **the pilot's own sortie time** (spawn to end), the pilot's side had strictly fewer
    pilots spawned in than the other side (equal = not underdog), so a pilot who joins the smaller side and stays while it fills up is
    weighted by how long it was actually smaller. Computed in the replay, stored on `PlayerSortie`; old sorties need `il2ks reprocess --all`.
  - *As built*: doc 13 "Side balance", doc 14, doc 06, doc 16 "Pages". Review fix (2026-10-07): the profile hides an empty side split. Defaults: OQ-138.
- ✅ **Notice banner** (maintainer, 2026-10-06): a site-wide one-line notice under the header on every public page (event tonight, maintenance,
  rules change). `SiteSettings`: text (plain, escaped, at most 300 characters), level (`info` / `warning`, the notice component's styles),
  optional expiry (hidden once past, like the next-tour line); a save bumps the data version (TD-28); empty = nothing shown. One text for every
  language, written in the server's language `[PROPOSED]`; per-language texts can follow the custom-quip pattern if someone asks.
  - *As built*: doc 16 "Notice banner and footer", doc 06 (`SiteSettings`). Defaults: OQ-140.
- ✅ **Altitude in the sortie timeline** (maintainer, 2026-10-06): every timeline row with a position shows its altitude (the game's `y`, which
  is **above sea level**: il2ks has no terrain data, OQ-39; the column hint says so). Units follow the sortie's side `[PROPOSED]`: BLUFOR in
  feet, written "Angels 15" (thousands of feet, rounded; the exact feet in the tooltip) as US fighter controllers did; REDFOR in **metres**
  ("4 500 m"), because Soviet altimeters and procedures were metric (kilometres appear only in casual speech, so km is not the unit to
  show). Units confirmed by the maintainer (OQ-135, 2026-10-07). The sortie's positions are stored already, so no reprocess is needed for the column.
  - *As built*: doc 16 "Pages" (sortie page). Wording of "Angels" in the Russian draft: OQ-140.
- ⏸️ **Opening range** (research "engagement distance"; maintainer, 2026-10-06/07). **On hold: research only. Do not implement until
  the maintainer gives an explicit go** (maintainer, 2026-10-07: "we're still figuring out if it's correct"). Wanted: the first distance
  between you and the enemy ("one of the most informative numbers in a dogfight or interception"; was OQ-136).
  - *What the log gives* (doc 12 "Position data"): a gun burst (AType 24) is logged at most once per ~20 s per aircraft, so it marks the
    **start of an attack**, not each trigger press; the hit tick is the **impact** time.
  - *Plausibility check so far* (2026-10-07, 53 missions, ~2,150 first hits after a burst, plots in `sample_data/plots/`, local only):
    on **ground** targets (static, exact position) the time-based range (burst-to-first-hit ticks through a drag model) and the geometric
    one (burst position to target) agree within 20% for 81% of .50 hits with a gap of at most 1 s, and the burst-to-hit time never drops
    below the round's flight time (pre-firing only adds to it). Air: implied flight time median 0.77 s, opening distance median ~550 m.
    By pilot skill (air K/D terciles): fewer head-on hits (8% -> 1%), slightly more deflection hits (30% -> 39%), shorter opening distance
    (580 -> 447 m), more attacks with a hit; the maintainer finds these plausible (skilled pilots avoid head-ons, get into position and
    hold fire until they will hit).
  - *Maintainer's rules for the figure*: shots beyond ~1000 m are mostly luck and low energy, so they are dropped; the 20 s burst throttle
    is a known limit.
  - *Still open before a go*: does the skill trend survive per aircraft type (23 mm MiGs open closer than .50 anyway; jets close faster);
    drag constants fitted from ground hits per shooter aircraft instead of guessed (23 / 37 mm implied closing speeds look too high).
  - *Drag and skill, all 210 missions* (2026-10-07, research only): with published masses, calibres and muzzle velocities and G7 drag (shape factors estimated),
    a .50 round keeps 56-63% of its velocity at 1000 m at sea level (about 51% at 500 m altitude with a 130 m/s shooter), 23 mm 47-64%, 37 mm 62-74%. The assumed
    60 / 70 / 75% is close (23 and 37 mm a bit high); the drag fitted from the logs (37 / 53 / 55%) soaks up aim delay and is dropped. Real firing tables (DTIC FT
    0.50-AA-T-1, Soviet tables) were not retrievable. In the subset with a gap of at most 1 s and at most 1000 m, 93% of static-ground hits have an aim delay of at
    most 0.3 s. Skill shows as more attacks with a hit within 1 s (K/D terciles within an aircraft type: 16% to 28%; Elo agrees); the opening distance is flat within an
    aircraft type (the earlier pooled trend was the aircraft mix); the head-on share falls with skill (small n). The chase effect for jets on static ground targets is
    about -110 m against an aim delay of +20..+40 m. Full report: `sample_data/report/drag-and-opening-range.md` (local only).
  - *Sketch* `[PROPOSED]`, only after a go: per pilot (tour and all time), the median time-based range of the first PvP gun hit within
    1 s of a burst, at most 1000 m, with a minimum number of hits, plus the share of attacks with a hit within 1 s (so a pilot who opens
    fire far out and only hits later is not flattered); no per-sortie figure (too few pairs). Ordnance out of scope.

- ✅ **Botched landings, plain figures** (maintainer, 2026-11-02; unreleased, the maintainer tests it first): a third hall-of-shame stat, 2^3 quip cases with the p90 variants, a
  sortie quip and badge; "Taxi/takeoff accidents" as the display name; mission counters; plain sections on the aircraft and mission pages holding every optional list column, the
  vulched count on all three levels; the profile gained total assists and gun accuracy (OQ-144, OQ-145).
- ✅ **No lone items, header on a first visit** (maintainer, 2026-11-02; unreleased): `text-wrap` for text and link rows, the heading font preloaded (doc 16 "No lone items", "Font loading").
- ✅ **Reprocess a time span, list and filter additions** (maintainer, 2026-11-02; unreleased): the admin form with dates and optional times (doc 14), two decimals and per-language percent signs,
  incident columns and the incident filter with its partial indexes (OQ-147), friendly fire split into air and ground, four hall-of-shame tiles and 2^4 quip cases (OQ-148), the all-time Jet Hunter (OQ-149), Firestorm (OQ-150), Surgical Strike (OQ-151), Flak Dodger (OQ-152), a platinum Limping Home (OQ-153), ribbons in their own section.

## After the release: reminders
- Revisit the charts (which charts help; maintainer, OQ-59).
- Interactive sortie map, after asking the dev community what data is available (OQ-54/55).
- Yearly or quarterly aggregates next to tours (OQ-45).
- **Scripted custom quip events** (maintainer, 2026-10-04): admin-written conditions over a sortie's fields, evaluated by a small
  whitelisted expression parser (never Python `eval`) and validated on save.
- Bailout height arm once heightmaps arrive (OQ-39).
- **Accessibility by hand** (NFR-UI-3; the automated part shipped in 0.7.0): one pass with a screen reader (NVDA) over home, a board,
  a profile, a sortie and the branding editor; text-only zoom to 200 %; the WCAG text-spacing check (doc 16 "Accessibility").

## Next version: maintainer picks from the feature brainstorm (2026-10-06)
The maintainer chose these from a brainstorm over the design docs. The features are `[DECIDED]`; the details are `[PROPOSED]` unless marked.

- **Trend against the previous tour on the profile** (maintainer, 2026-10-06): the star tiles (Elo jet, Elo prop, attack proficiency) and the
  K/D and survival ratios show an arrow with the change since **the previous tour the pilot flew in** (the newest earlier `PlayerTour` row with
  a counted sortie, not the previous calendar tour; maintainer: "compare to the last tour(s) the player played"), the previous value in the
  tooltip. Only on a tour view (all time has no "previous"); no arrow when either tour is below the board minimum. One extra read.
- **Iteration 3 (maintainer, 2026-10-06: "probably also a good idea, maybe for iteration 3")**: outbound integrations and more APIs, see
  the iteration 3 section below.
- ⏳ **Post-attack air-to-air in Elo** (maintainer, 2026-12-13; doc 13 "Post-attack air-to-air", OQ-160): a fighter-type attack sortie that
  stayed around after its last ground attack plays Elo games. Replay measures `extra` per kill and side, stored on `Kill` (migration);
  `rating_games` reads it with `[ratings] post_attack_extra_min`; the `objects.csv` home-model columns with the propulsion defaults; the
  `il2ks dev fit-home-model` command; a CHANGELOG note asking owners to run `il2ks reprocess --all`. Tests: the two bomber cases, the
  stayed case, an unknown type, a drop-tank-only loadout.

## Right after the release: visual assets
**Visual assets** ([15_visual_assets.md](15_visual_assets.md)): replace the placeholder icons, aircraft silhouettes, logo, link-preview
image and illustrations with finished ones. Moved here (maintainer, 2026-10-03): the maintainer will work with a designer on a mostly
finished site and wants to release quickly. The site ships with placeholders under the final file names, so this is a drop-in change.


## Maps (maintainer, 2026-12-20; doc 18)
- 🔧 Map pack: format, `il2ks map install|status|remove`, serving (FR-OPS-8, TD-29); the pack zip itself is built outside the repo.
- 🔧 Home page front map (FR-WEB-30), sortie map (FR-WEB-31), mission hot spots (FR-WEB-32), hot spots page (FR-WEB-34), credit line (FR-WEB-33).
- ⏳ Later: layer switches, contours, the elevation readout and the bailout height test from the pack's elevation (OQ-39), vector tiles.

## Later / stretch
- Mobile-friendly layout.
- Player accounts, if people ask for them.
- `il2ks ship` helper for remote log mode.
- Optional self-hosted monitoring and error tracking (TD-27).
- Continuous flight tracks from a separate live telemetry source, if the game offers one (TD-08, OQ-26).
- Sortie map: superseded by the maps section above (2026-12-20).
- Stretch: **gunner stats** with the gunner credit rule (FR-WEB-14; needs telling a gunner's fire apart, likely by ammo type).

## Iteration 3: Global stats (multi-server)
- A central instance that receives data from many servers. Each server gets an opt-in exporter (push, or pull through a
  read-only export endpoint), and identities merge through game account UUIDs and `server_uid` (TD-17).
- This is the first time anything leaves the server machine, so it needs a privacy and consent design first.
- **Read API and outbound integrations** (maintainer, 2026-10-06, from the feature brainstorm): a small **versioned read-only JSON API**
  (players, sorties, missions, boards; the same simple reads as the pages, cached by the data version) and **CSV export** of a player's
  or a mission's sorties, so the community can build Discord bots and stream overlays, and so the global-stats exporter above has a
  proven base. **Opt-in outbound integrations**: Discord webhooks (mission results, new tours, rare medals), an "update available" check.
  These conflict with NFR-OFF-1 / TD-13 as written; the polled Markdown source (OQ-133) already opens that door, so the decision to make
  first is an explicit **opt-in outbound policy** (off by default, every destination configured by the admin, nothing automatic).
