# 05 — Technical Decisions (decision log)

Each entry lists its status, the decision, the reasoning, and the alternatives considered. Numbers are stable and never reused.
Version numbers were checked against what was current as of 2026-10. Re-check them when starting implementation.

---

### TD-01 Language: Python, modern version — `[DECIDED]` (Python) / `[PROPOSED]` (version)
- **Decision:** Python **3.13 or 3.14** (both have years of security support left). Pin it in `.python-version`;
  uv installs it automatically.
- **Why:** The maintainer works in Python, and Django is Python. The old system was stuck on 3.5 (P3).
- **Policy:** Support the two newest CPython minor versions. Bump them about once a year.

### TD-02 Dev environment and dependencies: uv — `[DECIDED]`
- **Decision:** `pyproject.toml` plus a committed `uv.lock`. Common commands: `uv sync`, `uv run pytest`, `uv run il2ks ...`.
- **Bonus:** uv can also download Python itself, which the Windows installer could use (see TD-14).

### TD-03 Web framework: Django — `[DECIDED]` (Django) / `[PROPOSED]` (version)
- **Decision:** Start on **Django 5.2 LTS** (supported until April 2028). Move to the next LTS (6.2, expected around April 2027) once it's out.
  Confirmed by the maintainer 2026-11-14: Dependabot's 6.1 pull request (#10) was closed again, and `.github/dependabot.yml` now ignores Django 6.0 and 6.1.
- **Why Django:** The ORM and migrations, a free admin for the server owner (FR-ADM), mature templates and i18n,
  template overriding (TD-25), and continuity with the old system.
- **Alternatives:** FastAPI + Jinja. It's lighter, but has no admin, no migrations story, and needs more glue. Rejected.

### TD-04 Database: SQLite for users; PostgreSQL kept working on the dev side only — `[DECIDED]` (2026-10-02)
- **Decision (maintainer, 2026-10-02):** **SQLite is the only database shipped to and supported for server admins**: in the Windows
  installer, the manual install, and Docker. **PostgreSQL is not a user-facing option.** It's maintained **on the dev side only**: dev
  environments and CI run the full test suite on both backends, and `il2ks db copy` exists, so a future switch (for example for the
  global-stats server) stays cheap and proven (TD-19). Admin docs and installer don't mention Postgres.
- **History:** The original plan was Postgres only. Claude raised SQLite to simplify installation. The maintainer's answer: "SQLite is also fine.
  Keep the dev environment on both, and write tests that prove switching later wouldn't be hard."
- **Versions:** PostgreSQL 17 or 18 via **psycopg 3**. SQLite ≥ 3.45 (whatever the bundled Python ships), in WAL mode.
- **No Postgres extensions** (the old system needed `hstore` and `citext`, which meant a manual SQL step). Portability rules are in TD-19.

### TD-05 Front end: server-side rendering with Django templates + HTMX + Pico CSS — `[DECIDED]` (2026-10-02)
- **Decision:** Django templates for every page. HTMX for partial updates (search-as-you-type, pagination,
  expandable sections). No JS build step. htmx is vendored (NFR-OFF-1).
- **CSS:** **Pico CSS** (minimal, classless-friendly, one file, styles tables well). It's a stats site: mostly tables of data.
  Every color is a `--il2-*` token layered over Pico's variables; admins retheme through the tokens (TD-25).
- **Charts:** only light diagrams (FR-WEB-16). `[PROPOSED]` (2026-10-03): server-rendered inline SVG from a small pure layout module, no chart library and no JS (doc 16).
- **Mobile:** not required. Mobile-friendly layout is a stretch goal (Pico is responsive by default; wide tables scroll horizontally).
- **Alternatives considered:** React/Vue SPA (rejected: too complex for the maintainer and the goals), Bootstrap (heavier than needed),
  Alpine.js (allowed later for tiny client-side bits), Streamlit/Dash (rejected: not a public website framework).

### TD-06 Ingester: idempotent one-shot command plus a watch loop — `[PROPOSED]`
- **Decision:** `il2ks ingest` processes every complete mission that isn't in the DB yet, then exits. `il2ks watch` runs it in a loop.
- **Why:** The maintainer asked for a "separate scheduled job". A one-shot idempotent command works with *any*
  scheduler (Task Scheduler, cron, the Docker restart policy, the `run` supervisor) and is easy to test.
  The old system was a `while True` loop with state kept in memory.
- **Future live mode** (FR-ING-12 in it2, FR-ING-15 later): the replay is an event-stream state machine, so it can be fed
  incrementally from the in-progress mission. Don't build anything that assumes "the whole mission is in memory before processing starts".

### TD-07 A pure-Python core for parsing and replay — `[PROPOSED]`
- **Decision:** `core.logparse` and `core.replay` don't import Django. Events are frozen dataclasses (or `msgspec`
  structs if profiling shows a need). Replay gives back a plain `MissionResult`.
- **Why:** Fast, isolated tests. Rules are easy to reason about. The future global-stats system can reuse it. An
  `import-linter` contract enforces the boundary.
- **Streaming-ready interface** `[DECIDED]` (2026-10-02): replay is built as an incremental state machine from day one, not one big function:
  ```python
  r = Replay(catalog, rules)
  r.feed(event)      # update state with one event
  r.snapshot()       # provisional view: active sorties, running counts (for "online now" / live sorties)
  r.finish()         # resolve pending rules, return the final MissionResult
  run(events)        # batch mode = feed every event, then finish(); v1 only uses this
  ```
  - Rules that need **lookahead** (bailout: `PLID:0` end plus the pilot's final position; structural failure: did the wreck keep falling;
    "mission ended": AType 7) keep pending state and resolve when their trigger event arrives, or on `finish()`. `snapshot()` marks
    unresolved fields as provisional.
  - **No persisted replay state.** After a restart, the watcher re-reads the in-progress mission from its first file (a full mission is
    about 6 MB, which takes a second or two to parse).
  - **Only `finish()` writes final level-1 rows.** Provisional snapshots go to a small live table or stay in memory. Final stats are therefore
    computed the same way whether a mission was streamed or batch-processed, so golden tests and `reprocess` stay valid.
  - Test: feeding events one at a time and calling `finish()` must give exactly the same `MissionResult` as `run()`.

### TD-08 Archived logs are the source of truth; the DB holds pre-aggregated read models — `[DECIDED]` (2026-10-02)
- **Decision (maintainer):** "Pre-aggregate for whatever a view on the website requires, drop most of the rest. Store positions when you can."
  The DB isn't a normalized event store. It holds tables shaped for the pages: `Mission`, `Player`, `PlayerSortie`,
  `PlayerMission`, `PlayerAircraft`, and in it2 `Tour` and `PlayerTour` (see [06_data_model.md](06_data_model.md)).
- **Source of truth = the raw log archive**, kept forever (TD-09). Anything dropped can be recomputed by `il2ks reprocess` (backfill)
  when stats logic changes.
- **Levels of tables** (at least two to start; more get added if pages need them, under the same rule: every level rebuilds from the one below):
  1. **Mission-level** (written when one mission is ingested, depends only on that mission): `Mission`, `PlayerSortie` (with its
     timeline, damage breakdown, ammo, and key-event positions), `Kill`, `PlayerMission`. Can be rebuilt per mission, in parallel.
  2. **Cross-mission** (`PlayerAircraft`, all-time totals on `Player`, and in it2 `PlayerTour`): updated at ingest by **recomputing the
     mission's players from level 1** (2026-10-03; was "add the new mission's rows"), and always **rebuildable from level 1** (`il2ks rebuild-aggregates`: plain sums, maxes, and ordered passes for
     streaks). Incremental updates are safe *because* a rebuild exists. That's exactly what the old system lacked (its `fix_*` jobs and migrations).
- **Positions:** stored on the key events we keep (spawn, takeoff, landing, kills, death, bailout, sortie end). There's **no flight track**:
  the logs have no periodic position updates (AType 17 never appears), so positions during cruise are unknown
  ([12](12_korea_log_format.md#position-data)). That's enough for a future map of key events (FR-WEB-12).
- **Future position source** `[PROPOSED]` (2026-10-02): continuous positions may come from a **different source** later, for example a
  Tacview-style live telemetry feed if the game offers one (not verified for Korea, OQ-26). Design rule: it's a **separate input with separate
  storage**, not part of the log pipeline.
  - A separate collector (an `il2ks track` process supervised by `run`) connects or polls during the mission and writes downsampled points to
    their own table (`PositionSample`: mission, object or sortie, time, x/y/z, maybe speed and heading), or to compressed per-mission track files.
  - It joins to sorties by mission time and object ID mapping. The mapping between telemetry IDs and log IDs is the main risk, so verify it first.
  - `core.replay` and the stats don't depend on it. If the feed is missing or broken, stats stay correct and only the map loses detail.
  - Volume is fine downsampled (for example one point per 5 s: ~73 sorties × ~20 min ≈ 17k rows per mission).
- **Dropped:** `AMMO:explosion` hits (97% of AType 1) are never **stored** or shown, but replay still uses them in memory to link bomb and
  rocket damage to the released ordnance, which is the name shown (FR-WEB-18). Other hit and damage lines become per-sortie and per-pair aggregates.

### TD-09 Archive raw logs forever — `[DECIDED]` (2026-10-02)
- **Decision:** Compressed archive per mission (zip or zstd), **kept forever by default** (retention stays configurable). Logs
  compress roughly 15×, so a busy server's year is about 1–2 GB. `il2ks reprocess` rebuilds from the archive (backfill after stats changes).

### TD-10 Production web server: hypercorn — `[DECIDED]` (maintainer, 2026-11-02; was granian from 2026-10-02)
- **Decision (maintainer):** **hypercorn** serves Django, so that a server can run several worker processes on every platform,
  Windows included. The default stays one worker. **a2wsgi** (`il2ks.asgi`) keeps the app plain WSGI on a thread pool sized by
  `[web] threads`. **WhiteNoise** serves static files from the same process. It listens on **localhost only**, behind the HTTPS
  proxy (TD-23).
- **Not granian** (the server until 2026-11-02): it runs one worker on Windows and has no plan to change that.
- **Not uvicorn**, which was built first and passed the load test: on Windows it stops a worker with a Ctrl+Break that reaches
  every process on the console (Caddy, `watch`, `il2ks run`).
- **Not Django's ASGI handler:** the views are synchronous, and it reads a whole static file into memory per request.
- **Not gunicorn**, because it doesn't run on Windows. **Not waitress** (used by the old system): one process only.
- Numbers and the behaviour of a dead worker: `docs/performance-testing.md`, Serving capacity.

### TD-11 Configuration — `[PROPOSED]`
- **Decision:** One `il2ks.toml` (commented, created by `il2ks setup`), with environment variable overrides (`IL2KS_*`)
  for Docker. Secrets (Django secret key, DB password) are generated at setup.
- Settings are loaded once at startup and passed in explicitly. Modules don't read globals at import time (the old system
  read `settings.X` at import time).

### TD-12 Quality tooling — `[DECIDED]` (ruff, mandatory tight typing), `[PROPOSED]` (type checker setup)
- pytest, pytest-django, and coverage. **ruff** for lint and format `[DECIDED]` (2026-10-02). import-linter. pre-commit. GitHub Actions CI on Windows and Linux.
- **Type hints are mandatory and kept as tight as possible** `[DECIDED]` (maintainer, 2026-10-02):
  - ruff `ANN` rules fail on any missing parameter or return annotation, and `ANN401` bans `Any` in annotations.
  - Prefer precise types: frozen dataclasses for events and results, `Literal`/`Enum` for closed value sets (`pilot_fate`, `loss_cause`),
    `NewType` for IDs (`AircraftId`, `PilotId`, `AccountUuid`) so they can't be mixed up, and no bare `dict`s across layer boundaries.
- **Type checker: pyright in `strict` mode** for the whole project `[PROPOSED]`. It's the same engine as Pylance in VS Code, so editor and CI
  agree, and it's fast enough for the Claude Code hooks.
  - `core/` (parser, replay, catalog): strict with **zero** ignores.
  - Django layers (`db`, `queries`, `web`, `ingest`): strict, with `django-types` stubs. Only targeted, commented `# pyright: ignore[rule]`
    where the dynamic ORM can't be typed. Unnecessary ignores are errors (`reportUnnecessaryTypeIgnoreComment`).
  - Alternative considered: mypy `--strict` + `django-stubs` (deeper Django plugin, but slower and doesn't match the editor). Astral's `ty`:
    watch it, but don't adopt it yet.
- **Dead-code check: `vulture`** `[DECIDED]` (maintainer request, 2026-10-03), in pre-commit and CI. Code kept on purpose for a later
  feature (streaming, PoC pages, public API used by tests) is listed in a whitelist file, each entry with the feature or requirement that
  will use it, so "unused for now" is a visible decision instead of an accident.
- **Data checks without extra frameworks** `[DECIDED]` (2026-10-02): invariants are **database constraints** (`CheckConstraint` /
  `UniqueConstraint`, for example `kills >= 0`, `0 <= damage_taken <= 1`, allowed `pilot_fate` values, one `PlayerMission` per player and mission),
  so they hold in production too. Logic and query tests are plain pytest on fixture missions. **No dbt** (the core logic is stateful Python, and
  it would be a second toolchain for admins; maybe reconsider for the iteration-3 warehouse) and **no pandera** for now.
- Details in [08_development_workflow.md](08_development_workflow.md).

### TD-13 No cloud dependency — `[DECIDED]`
- Everything runs on the server machine. No external calls at runtime.
- **The one exception:** certificate issuance and renewal for HTTPS (ACME, TD-23). It's a certificate authority, and none of our data leaves the machine.
- **Outbound requests, guarded** (0.2.0, NFR-SEC-9; `serving/outbound.py` `fetch()`): any later fetch of an admin-supplied URL (a polled Markdown source, a webhook, an
  update check) goes through this one helper, so there is a single place that is safe. It accepts only `http` and `https` without user info in the URL, resolves the
  name first and requires **public** addresses (loopback, private, link-local incl. the cloud metadata address, multicast and the IPv4-mapped, NAT64 and 6to4 forms
  of those are refused), connects to the checked address with the name only as SNI and `Host` (no second lookup, so DNS rebinding cannot swap the target), follows at
  most 3 redirects and checks each, and caps the size and the time. GET only, `User-Agent: il2ks`. `[outbound] allow_private = [...]` in `il2ks.toml` lets an
  admin allow a LAN source; it is empty by default. **Nothing calls it yet**; the doctor's compression check fetches the admin's own address and is the one
  deliberate exception (doc 16). The deadline covers the whole call (a watchdog timer closes the sockets; body reads use `read1` with the remaining time), connect, TLS, headers and body included; only the system resolver cannot be interrupted. `fec0::/10` is refused too.
  The general opt-in outbound policy (roadmap iteration 3) is still to be decided.

### TD-14 Packaging and distribution: Windows-native first — `[DECIDED]` (target), `[PROPOSED]` (mechanism)
- Target hosts run **Windows**, and admins **have admin rights**, so installing Windows services and opening firewall ports are allowed
  (maintainer, 2026-10-02; Discord confirmation is a formality).
- One install per game server (FR-OPS-5). Details and options in [07_deployment_and_installation.md](07_deployment_and_installation.md).

### TD-15 Time handling — `[PROPOSED]`
- Store every timestamp in UTC (`USE_TZ=True`). Log file names contain the server's *local* time, so take the
  server timezone from config, defaulting to the OS timezone. Game-world date and time (the in-mission date) is a separate field.
- Tick-based timings inside a mission get converted in `core.replay`. **Verified for Korea: 50 ticks = 1 s.**
- **DST edge cases** `[PROPOSED]` (2026-10-02): converting the local-time file name to UTC is ambiguous in the fall-back hour and invalid in
  the spring-forward gap. Rules:
  - `mission_uid` stays the raw file name timestamp. It's an identifier, not a time, and two missions can't start in the same second of the
    same server.
  - `started_at` (UTC) resolves ambiguity using the file's modification time, which the OS stores in UTC: of the two candidate UTC times, pick the
    one consistent with the `[0]` part's mtime (it's written seconds after the start). If the mtime isn't available (imported archive),
    use the zip entry's timestamp, then fall back to the earlier candidate (`fold=0`) and log a warning.
  - Nonexistent times (spring-forward gap) shift forward by the gap, with a warning.
  - Recommend (don't require) running DServer machines on UTC in the install docs, which avoids all of this.
- **A wrong zone** `[PROPOSED]` (2026-10-31, stats.yalu.info: every sortie an hour in the future, the file names ran at UTC+1 and were read as UTC): the zone is detected on Windows too
  (`tzlocal`), and a `[0]` part's mtime a whole number of quarter hours from what its name says warns at ingest (`IngestRun.warnings`), in the watch log and in doctor, which also flags
  missions that start in the future. It warns and doesn't correct: archived missions have no mtime, so a reprocess could not repeat the correction. A container can't see its host's zone, so Docker stays on `IL2KS_SERVER_TIMEZONE`.
- **Display in the viewer's local time** (FR-WEB-17, moved before the public release by the maintainer, 2026-10-03). `[PROPOSED]` mechanism for later: templates render every real-world timestamp as
  `<time datetime="2026-09-19T20:34:13Z">2026-09-19 20:34 UTC</time>`, and a few lines of vendored JS convert all `<time>` elements to the
  browser's timezone with `Intl.DateTimeFormat` (also after HTMX swaps). Why this way: no cookie, no account, nothing for the server to know,
  and pages stay identical for every viewer (cache-friendly). Without JS, the page still shows correct UTC times. Optional extras: a "UTC/local"
  toggle in the footer, and relative times ("2 h ago") on lists.
  **As built** (2026-10-03, before the public release): `local_time` / `local_short` / `local_date` / `local_hm` / `local_clock` filters emit
  `<time datetime="…Z" data-il2-time="datetime|date|time|clock">` with UTC text; `static/il2ks/localtime.js` (deferred, a versioned built-in,
  re-runs on `htmx:load`/`htmx:afterSwap`) rewrites them as `yyyy-mm-dd hh:mm` in the browser zone, puts the UTC time in a `title`, and
  rewrites the footer note to name the zone. The plain `utc` filter stays for tooltips and Open Graph text. A test checks that the HTML is
  byte-identical whatever the viewer's zone (TD-28). Not built: relative times, the UTC/local toggle; admin times stay UTC. Display format
  and labels: OQ-42..44.
  **Update 2026-10-04:** the script now formats with `Intl.DateTimeFormat` (`dateStyle: medium`, `timeStyle: short`; date-only values `medium`)
  in the page language and the browser's zone (maintainer, OQ-42: locale-native, not ISO-like); the zone is named only in the footer, UTC stays in
  the tooltip. The removed `utc_date` / `utc_short` filters stay as deprecated aliases of `local_date` / `local_short` so old `custom/` overrides
  still compile. The `utc` filter remains for tooltips and Open Graph text.
- **Not converted:** game-world date and time (the mission's in-game clock, which is part of the scenario), and durations or flight times.

### TD-16 Extensibility through explicit extension points, never monkeypatching — `[PROPOSED]`
- **Context:** The maintainer's own `mod_rating_by_type` and `mod_stats_by_aircraft` for `il2_stats` added
  valuable features, but they did it by **monkeypatching** core views, URLs, report methods, loader functions,
  and model methods at `AppConfig.ready()`. That breaks silently whenever the core changes. See
  [09_legacy_system_notes.md](09_legacy_system_notes.md).
- **Decision:** Optional features are first-class and toggled in config. Each one plugs in through a small number
  of defined seams:
  - **Replay rules**: rules are separate functions or strategy objects that `replay` calls (for example kill-credit policy,
    the suspected early bailout heuristic, rams). They're configured, not patched. (The "parachute deaths" toggle was removed on 2026-10-04: a pilot
    killed under the parachute is always a death, OQ-99.)
  - **Aggregators**: a registry of functions that build level-2 tables from level-1 tables (TD-08). Adding
    one (aircraft stats, split rankings by aircraft class, gunner stats) doesn't touch the others.
  - **Web**: features add their own URLs, views, and template blocks or nav entries, through a registry or template
    `{% block %}`s. They never replace core views.
- Don't build a general plugin system until a second feature actually needs it. Keep the seams simple.

### TD-17 One install per server, but ready for multi-server later — `[DECIDED]` (one install per server), `[PROPOSED]` (IDs)
- Each install serves exactly one game server (maintainer, 2026-10-02). Running several DServers on one machine is the exception, and gets handled by
  several installs side by side (FR-OPS-5).
- Every mission row still carries a `server_uid` (a UUID generated at setup), and player identity uses the game's account UUIDs. That's
  enough to merge data from several servers in a future global system (iteration 3) without migrating the core schema.

### TD-18 Credit and reuse of `il2_stats` — `[DECIDED]` (credit and MIT attribution), `[PROPOSED]` (reuse)
- **MIT attribution is in place** (2026-10-02): the root `NOTICE` file credits =FB=Vaal and =FB=Isay (the "IL2 stats team",
  https://github.com/vaal-/il2_stats) and reproduces their copyright line ("Copyright (c) 2015 IL2 stats team") and MIT permission notice.
  This satisfies the MIT condition for any portions derived from `il2_stats`. Keep `NOTICE` in every distribution (installer, Docker image, sdist/wheel).
- The project README (when written) also states the project is **inspired by `il2_stats`**. The maintainer will talk to the authors directly.
- Any regex patterns or replay rules we port get a short source comment (`# Derived from il2_stats (MIT), see NOTICE`). Port them into
  the new structure. Don't copy whole modules.

### TD-19 Database portability rules — `[PROPOSED]`
To keep "switch SQLite ↔ Postgres" cheap and *proven*:
- **Allowed:** standard ORM fields, `JSONField` (works on both), `db_index`, `UniqueConstraint`, `Q`/`F` expressions, simple joins.
  Aggregation functions are allowed only in **ingest and rebuild code**, never in views (TD-22).
- **Not allowed:** `ArrayField`, `HStoreField`, `CIText*`, `DISTINCT ON` (`.distinct(*fields)`), `SearchVector` and other
  `django.contrib.postgres` features, raw SQL. **One exception** `[PROPOSED]` (2026-10-04): migrations 0011 and 0027 run `SET CONSTRAINTS ALL
  IMMEDIATE` on Postgres after their data step to fire deferred FK checks before the schema step (the only raw SQL; SQLite skips it). A test or import-linter rule fails CI if `django.contrib.postgres` is imported anywhere.
- **Case-insensitive search:** store a normalized `name_lower` column with an index.
- **Timezones:** store UTC and let Django handle conversion. Don't rely on DB timezone functions.
- **Tests:**
  1. **SQLite is the default test database** everywhere: plain `uv run pytest`, the Claude Code hooks, pre-commit, and the main CI jobs
     (maintainer, 2026-10-02). Postgres is **opt-in** with `IL2KS_TEST_DB=postgres`, and runs in one separate CI job. Postgres-only tests
     (like the transfer test below) skip automatically when no Postgres is configured.
  2. A **migration round-trip test**: apply all migrations from zero on both backends, then `makemigrations --check`
     (no missing migrations).
  3. A **data transfer test**: ingest the fixture missions into SQLite, copy everything to Postgres with the
     copy tool (below), and assert identical page data (row counts per table plus key query outputs such as player totals
     and sortie details).
- **Tool:** `il2ks db copy --from <url> --to <url>` copies all tables in dependency order, in batches, then resets
  sequences on Postgres. That one command is the whole migration path, and the transfer test above covers it.

### TD-20 Parsing robustness: the log format will change, the parser must not crash — `[DECIDED]` (2026-10-02)
- **Context (maintainer):** new information shows up in the logs only occasionally, maybe every couple of years with a game update, but it
  *will* happen. Adding support for a new event type or field must be a **local change**: one event dataclass, its key mapping,
  an optional replay handler, and tests. Nothing else should need touching.
- Parse `KEY:value` tokens **generically**, then map them to typed events, instead of one strict regex per type. Unknown trailing
  keys (like `MID:` on AType 12 and `TARGETS()` on AType 8) get kept in an `extra` dict, not rejected.
- Event types we don't use yet (AType 27, 28) and ones never seen (22, 23, 29) parse into a generic event, get counted, and are
  otherwise ignored (maintainer: "ignore them for now"). The same goes for any future unknown AType.
- Values that can contain spaces or commas (object `TYPE`, player `NAME`, `SKIN`) are parsed by anchoring on the
  *next known key*, never with `[^,]` style patterns.
- Unknown object types get auto-registered (FR-ING-7). The replay never indexes a catalog dict directly.
- Re-declaring a known object ID (AType 12) updates it. It doesn't replace it.
- Format drift shows up in `IngestRun` (log `VER`, counts of unknown keys and types), so admins and maintainers notice.

### TD-21 Game rules baseline: port the `il2_stats` rules — `[DECIDED]` (2026-10-02)
- Kill credit, assists, sortie outcomes, capture on enemy territory, and so on start as a port of the `il2_stats` `MissionReport`
  logic (see [09_legacy_system_notes.md](09_legacy_system_notes.md)). Korea-specific adaptations: pilot fate without AType 18,
  the suspected early bailout heuristic (FR-ING-14), AType 12 re-declaration, and 2D area polygons.
- **Abandoned aircraft and disconnects** `[DECIDED]` (2026-10-02): an aircraft destroyed by the environment after its pilot bailed out or
  disconnected is credited to the attacker who damaged it, using the same damage-based credit (FR-ING-22). Disconnecting while still in the
  aircraft counts as a death only from the air and with damage (any source, including self) in the last 60 s (FR-ING-21, revised 2026-11-30). In the samples, 1,038 of 1,456 bailouts came after being attacked, so this affects many kills.
- Every ported rule gets a scenario test that documents it (an executable rulebook).

### TD-22 Views only do simple reads — `[DECIDED]` (2026-10-02)
- **Decision (maintainer):** At request time, Django only runs `SELECT … FROM … WHERE … ORDER BY … LIMIT` queries, with at most
  simple joins (FK lookups, `select_related`). No `GROUP BY`, no aggregation, no subqueries, no window functions in views. Counters
  live in pre-aggregated tables (TD-08). Paginator `COUNT(*)` is allowed.
- **Simple arithmetic on columns at read time is fine, and preferred over storing derived values.** Ratios like K/D (`kills / deaths`),
  K/L, kills per hour and survival rate are computed from the stored counters, as a model property, a template filter, or an `F()`
  expression. **Don't store ratios as columns** (maintainer, 2026-10-02), without exception: the one exception made on 2026-10-04 (`AircraftStats`
  stored `kd`, `kl`, `survival` and `attack_share`) was withdrawn the same day by the maintainer (OQ-98, migration 0032). Lists that sort by a ratio
  order by an expression of the stored counters, `queries.sorting.Ratio` (`numerator * scale / denominator`, NULL while the denominator is 0, NULLs
  last in both directions on SQLite and Postgres), and the page shows a dash. What's ruled out is business logic at serving time: rules,
  classification, multi-step computations. Those belong in ingest.
- **Why:** pages stay fast on SQLite, queries are trivially portable, and the code is easy to vibe-code and review.
- **Enforcement:** every view gets a test with `django_assert_max_num_queries`, plus a test that inspects captured SQL for
  `GROUP BY` and aggregate functions in view tests. The `queries/` layer stays thin. **As built** (2026-10-04): `tests/simple_reads.py` holds the
  harness (`assert_simple_reads`: query budget, no `GROUP BY` / `HAVING` / aggregates / window functions, no subquery) and the shared budgets;
  `tests/perf/` adds a per-page budget over a larger seeded world as an N+1 guard (doc 08, NFR-PERF-2). The shared budgets are constants in
  `tests/simple_reads.py` (`PROFILE_READS_ALL_TIME`, `PROFILE_READS_TOUR`, `HOME_READS`, `HOME_READS_EMPTY`; doc 16 lists the numbers).

### TD-23 HTTPS only, through bundled Caddy or the admin's own proxy — `[DECIDED]` (2026-10-02)
- **Decision (maintainer):** The site is served over HTTPS only. Plain HTTP only redirects. Django runs with `SECURE_SSL_REDIRECT`,
  HSTS, secure cookies, and `SECURE_PROXY_SSL_HEADER`.
- **Mechanism (the maintainer deferred to Claude's judgment):** bundle **Caddy** (a single static exe, Windows-native, automatic certificates via ACME, automatic
  HTTP→HTTPS redirect) as the reverse proxy in front of the WSGI server. `il2ks run` supervises it. The WSGI server listens on localhost only.
- **Why Caddy:** it's the least work for a non-expert. One binary, a few config lines, and it obtains and renews certificates by itself, with no certbot
  or scheduled task. Downsides: one more process to supervise, and it needs ports 80 and 443 (also true for any other HTTPS setup).
- **Certificate fallback order** (`il2ks setup` asks for a domain and picks the first that works):
  1. **Domain name** pointing at the server: a normal publicly trusted certificate. This is the recommended setup. Free dynamic-DNS names work.
  2. **No domain, public IP:** a short-lived Let's Encrypt certificate for the IP address (verify Caddy and ACME support at implementation time).
  3. **Last resort:** Caddy's internal CA (self-signed), with browser warnings. Documented as "for testing only".
- **Bring your own proxy (supported):** admins who already run **nginx or IIS** set `https.mode = "external"`. The bundled Caddy stays off, and
  the docs ship sample nginx and IIS (URL Rewrite / ARR) configs that forward to `127.0.0.1:8000` with the right `X-Forwarded-Proto` header.
- **Several installs on one machine** (FR-OPS-5) can't all own port 443. Document using different ports, or one shared Caddy.

### TD-24 Internationalization — `[DECIDED]` (2026-10-02)
- **v1:** English only, but every UI string is wrapped for translation from day one (`{% translate %}`, `gettext_lazy`), so adding
  languages later doesn't mean touching every template.
- **Iteration 2:** Russian, German, Spanish, French, and Brazilian Portuguese. First drafts get machine-translated by an LLM, then reviewed by
  human translators. Korean isn't planned.
- **Game object names** (aircraft, vehicles, ships, …) `[DECIDED]` (2026-10-02), **iteration 2**. Admin overrides are required for the public
  release; translations aren't a release gate (v1 shows the English default names from the shipped catalog): **we set the defaults, including translations**. The catalog
  data shipped with the package (`core/catalog/data/`) holds each object's display name in English, plus the it2 languages as they're added.
  Admins **may** edit names in the admin. Their edits are stored as overrides on top of the shipped defaults, so upgrades refresh the defaults
  without wiping admin edits, and an override can be reset to the default. Names fall back from the viewer's language to English to the raw log name.
- **As built** (2026-10-04): the site speaks English, Russian, German, Spanish, French and Brazilian Portuguese (LLM drafts, `# llm-draft` marks the
  unreviewed ones; guide for reviewers: `docs/translating.md`). **Choosing the language**: with no choice made, `LocaleMiddleware` picks the
  browser's `Accept-Language` (a regional variant maps to the shipped language: Portuguese variants become Brazilian Portuguese; no match means
  English); the footer menu (`web.views.language.set_language`, works without JavaScript) sets a one-year cookie, which wins over the browser. The
  menu shows each language by its own name with a country flag (flag-icons 7.5.0, MIT, self-hosted SVGs in `img/flag/`, licence in `NOTICE`; the US
  flag stands for English, Brazil's for Portuguese, which reads plain "Português"). The switch is a `GET /language/?language=&next=` that only stores a display preference (Django's own view needs a POST and a CSRF cookie, which would take every public page out of the shared cache); pages `Vary` on the cookie and the ETag includes the language (TD-28). **How the site addresses
  the reader** (maintainer): German *du*, French *vous*, Russian *вы*, Spanish *tú*, Brazilian Portuguese *você*, consistently within a language
  (`docs/translating.md`). Every template string is wrapped (a test enforces it) and `il2ks dev translations update` is part of the commit gate (doc 08).
- **Which game data is translated** `[DECIDED]` (maintainer, 2026-10-05): *object names* (`object_names_<language>.csv`) and *weapon-mod names*
  (`weapon_mod_names_<language>.csv`, keyed by the English name in `weapon_mods.csv`, same CSV format, `llm-draft` marks and fallback as object
  names: a mod without a row shows in English, an unlisted id as its raw id) are translated, because they are dimensions players filter and compare
  by. **Mission names are not translated**: they are facts (what the server called the mission). Technical choice (CSV beside the object names rather
  than gettext): the names are catalog data in the pure-Python catalog, and reviewers use one CSV workflow for all game data; `translations
  update/check` are unaffected (a test requires a row per catalog mod name in every language). See `docs/translating.md`.

### TD-25 Customization: branding in the admin, plus a `custom/` override folder — `[DECIDED]` (2026-10-02)
- **Layer 1, no files touched:** `SiteSettings` in the admin holds the title, server name, logo upload, description, a color theme (overrides of
  the `--il2-*` tokens per light and dark mode, with presets), heading and body fonts, and an ordered list of navigation links
  (`NavLink`). Most owners only need this. **As built** (2026-10-04): doc 16 "Branding"; every branding save bumps the data version (TD-28). Uploaded logos are raster-only, re-encoded, and served by a Django view, not
  WhiteNoise (FR-ADM-2).
- **Layer 2, `custom/` overrides** ("very important for some server owners"): `custom/templates/` and `custom/static/` live in the
  **data directory** (so upgrades never overwrite them) and come first in `TEMPLATES['DIRS']` / `STATICFILES_DIRS`. Any built-in template
  or static file can be overridden by putting a file with the same path there.
- **Consequence:** template names, `{% block %}`s, and context variables become a **semi-public API**. Keep templates small, with named
  blocks, and document their context. Mention breaking template changes in release notes. `il2ks doctor` warns when an overridden
  template's original has changed since the override was made (hash comparison).
- **Versioned templates** `[DECIDED]` (maintainer, 2026-10-03; as built in 0.2.0: doc 16 "Customization", `docs/customizing.md`, `docs/releasing.md`): every
  built-in template, stylesheet and script carries a **two-part version `vN.M`** in a header line (`{# il2ks-template: <path> vN.M #}`), bumped whenever the
  file changes (a test enforces it; `il2ks dev bump-templates` does the bump). The header travels with a copied override, so il2ks can tell an override based on
  an **old** version even when it was copied by hand. Since 0.1.0 every change raises the version; the two parts keep the warning meaningful.
  - **N changes when the override contract changes** (breaking): `extends` or `{% block %}` names (any change); the removal or rename of an `{% include %}`
    target, a context variable (root name), a `{% url %}` name, a `{% static %}` path, or an il2ks tag or filter; any change of an id, class or `data-` attribute that
    the built-in CSS or JS targets (old and new compared); in a stylesheet, a defined selector or `--custom-property` added or removed; in a script, a selector it
    looks up. **M is everything else**: wording, layout, colours, markup inside a block, and **added** includes, variables, URL names and static paths (an override
    that lacks them still renders). Whether added blocks and added CSS/JS selectors should count as M too is OQ-141.
  - `bump-templates` infers the part from the **contract fingerprint** stored in `template_versions.json` (`serving/templatecontract.py`; format 2, format 1 is still
    read), so it works in a shallow clone, an sdist and an uncommitted branch. `--major [PATH...]` forces N for what a lexical fingerprint cannot see: a changed
    signature of a custom tag or filter, an attribute renamed on a context object, `{% url var %}`, classes built in a script, a changed meaning of a variable.
    Old `vN` headers read as `vN.0`.
  - **Override states**: `outdated` (older N) gives the big warning: a red banner on every admin page, a log warning at start-up, an `il2ks doctor` warning and the
    installer's message box; `behind` (older M only) is quiet: `il2ks custom list` (and `--json`) and one doctor OK line ("k behind by small changes"); `newer`
    and the rest as before. Never on public pages. `il2ks custom diff <path>` shows what changed. There is no admin page for overrides; "behind" is CLI-only.
  - **Release notes** list only the N bumps and the removed files (`il2ks dev template-changes <tag>`; `--all` lists everything). `FIRST_RELEASE_DONE` in
    `serving/templateversions.py` stays only because `release.yml` reads it.

### TD-26 Tours with configurable length, in iteration 2 — `[DECIDED]` (tours, it2), `[PROPOSED]` (modes)
- **As built** (2026-10-03, pulled forward by the maintainer): `[tours] mode` (`monthly` / `days:<N>` with `start` / `manual`), `timezone`
  (defaults to `[server] timezone`). Boundaries are local midnights, half-open `[start, end)`, DST-aware; monthly titles "October 2026",
  `days:N` titles "Tour N" counted from `start` (gaps possible). Manual mode: the stored tours are the boundaries; "start a new tour now"
  in the admin closes the open one. `PlayerTour`, `PlayerTourAircraft`, `PlayerTourPool`, `PlayerTourKillboard` and the per-tour best streaks are
  recomputed from level 1 like all-time totals, limited to the touched tours; `rebuild-aggregates --retour` reassigns all missions after a
  mode or timezone change (doctor warns when needed). Elo is per tour (a clean slate: each tour is replayed alone from the start rating; all time = the best tour's final rating). Missions without a tour are assigned automatically after
  migrations. Query helpers `il2ks.queries.tours` and a `{% tour_select %}` component serve the pages, which open on the current tour
  (doc 16, OQ-78..80). **Current tour** `[DECIDED]` (maintainer, 2026-10-04, OQ-79, OQ-80): the current tour is the default on every tour-aware page,
  **the home page included** (`/?tour=`; online-now stays live); a tour starts with its **first ingested mission**: the current tour is the newest
  `Tour` row, which exists only once a mission of the new tour is ingested, so the first day of a month still shows the previous tour (no empty page).
  **Selector** `[DECIDED]` (maintainer, 2026-10-04, OQ-78): one dropdown whose top two entries are "All time" and "Current
  tour"; no segmented toggle.
- **The `?tour=` convention and the all-time link rule** (2026-10-04): no `?tour` (or an unknown or stale one) means the **current tour**,
  `?tour=<id>` that tour, `?tour=all` all time (`queries.tours.TOUR_ALL`). Because a bare link means the current tour, **a link from an
  all-time context must say `?tour=all`**, or it silently changes scope: the profile's links to its killboard and sortie list, the home page's
  top-board links (player names, the skill boards' titles) and the leaderboard rows carry the page's scope through `queries.tours.tour_query(selected)`
  (`?tour=<id>` or `?tour=all`). Elo boards are all-time only and take no `?tour`. Gut calls `[PROPOSED]`: a renamed tour keeps its title only while its
  boundaries don't change; monthly titles are stored in English (to be computed per language at display time once translations land).
- Missions belong to exactly one `Tour`, assigned by mission start time. Per-tour totals (`PlayerTour`) are the main stats unit, with all-time
  totals alongside.
- Config `tours.mode`: `"monthly"` (calendar month, **default**), `"days:<N>"` (a rolling period of N days from a configurable start date), or `"manual"`
  (the admin starts a new tour, FR-ADM-8).
- Changing the mode later means reassigning missions to tours and rebuilding the level-2 aggregates (cheap, TD-08).
- **Which timezone draws tour boundaries** `[PROPOSED]` (2026-10-02): config `tours.timezone`, defaulting to the **server's configured
  timezone** (where the community usually plays), not UTC and not the viewer's. A mission belongs to the tour containing its `started_at`
  in that timezone. Viewer-local display (FR-WEB-17) never changes tour membership.
- **New tour after a decisive mission** (maintainer request 2026-10-05: "missions can end in a draw? a toggle that starts a new tour whenever a mission
  ends in a win for one side, for dynamic campaign servers"; **admin option, off by default**; built 2026-10-05). Which side won a mission is
  in the log (doc 12 "Mission result": 131 of 210 sample missions have a winner, 74 are draws, 5 unknown); `Mission.result` / `winning_coalition`.
  `[PROPOSED]` rule: **the option adds boundaries on top of the mode** (PRODUCT: simplest to explain, and the manual mode gives "only wins start
  tours"). Every decisive mission ends its tour **at its own end** (`Mission.ended_at`); the next mission starts a new tour, a `by_win` part of the
  period the mode draws ("October 2026", "October 2026 (2)", "(3)"; "Tour 4 (2)"; titles localised by `queries.tours.tour_title`, an admin rename
  sticks). A part with no mission has no row (a tour starts with its first ingested mission, OQ-79). Draws and unknown results change nothing.
  `[PROPOSED]` (TECHNICAL): membership is a pure function of the missions (`core.tours.win_cuts`: the ends of the decisive missions inside a period),
  evaluated by one routine (`ingest.tours.resegment`) that both `save_level1` (the periods of the saved mission's start and end, and of a re-ingest's old end)
  and `retour` (every period) call, so incremental ingest in any order, re-ingest and `rebuild-aggregates --retour` end in the same tours (a test shuffles
  the ingest order). A late mission lands in the right part; a late decisive mission, or a reprocess that turns a win into a draw, moves or merges the later
  parts (the touched tours get their level-2 refresh as for any moved mission). In manual mode the boundaries are the tours with `by_win` false.
  Wanted vs applied like the achievements: `SiteSettings.tour_on_win` (the admin page, Tour options) and `tour_on_win_applied` (what the stored tours
  were assigned with, which ingest follows); `watch` notices a difference on its next tick and runs `rebuild_all(reassign_tours=True)` under the writer
  lock (retour + full level-2 rebuild), or `il2ks rebuild-aggregates --retour` does. Multi-server databases: the cuts use every mission of the database
  (one campaign); a per-server rule is not built.
- **Scheduled for it2** (maintainer, 2026-10-02). v1 shows all-time stats only. Adding tours later is a new level-2 table plus a rebuild,
  so v1 needs no special preparation beyond keeping `started_at` on `Mission`.

### TD-27 Observability: log files now, self-hosted monitoring later — `[DECIDED]` (2026-10-02)
- **v1:** each process (`web`, `watch`, Caddy) writes **rotating log files** in the data directory, plus stdout. The level is configurable.
  Files rotate **daily and are kept for a configurable number of days** (default 14), not by size (maintainer, 2026-10-03). Every JSON line
  carries the `server_uid`, so logs from several servers can be told apart once they're collected centrally.
  Ingestion history is visible in the admin (`IngestRun`). `il2ks doctor` checks the processes are healthy. Nothing else.
  **A 404 is not a warning** (2026-12-01, `[PROPOSED]`, after a server owner's report): Django logs every request for a page that does not
  exist as a WARNING on `django.request`, and crawlers ask a public site for thousands of addresses it never had, which buried the real
  warnings. `logsetup.NotFoundIsRoutine` turns those records into DEBUG ones (gone at the default level, there with `log_level = "DEBUG"`);
  other 4xx and every 5xx are logged as before. Caddy's access log still has every request.
- **Later:** optional metrics and error tracking. Datadog works but is a paid cloud service. Self-hostable open-source alternatives the
  maintainer could run: **Grafana + Loki + Prometheus** (logs + metrics), **SigNoz** or **OpenObserve** (all-in-one, OpenTelemetry-based),
  and **GlitchTip** (Sentry-compatible error tracking). The cheapest path is structured (JSON) logs from day one, plus OpenTelemetry later,
  so any of these can be plugged in. Opt-in only, because it sends data off the machine (TD-13).

### TD-28 Page caching: keyed on a data version — `[PROPOSED]` (2026-10-03)
- **Context:** the maintainer asked for a front-end caching strategy. Page data only changes when the ingester commits a mission or an admin edits
  something shown on pages (hidden players or missions, names, branding). Between those moments every page is static.
- **Decision:** keep one **data version** (a counter in the DB, bumped in the same transaction as each mission save, `reprocess` /
  `rebuild-aggregates`, and admin saves of page-visible models).
  1. **HTTP revalidation first:** views send an `ETag` built from the data version, the language and the il2ks version (Django's `condition()`
     decorator). Browsers and Discord link previews revalidate with a cheap `304 Not Modified`. `Cache-Control: max-age=0, must-revalidate` (every view revalidates; a `304` is cheap), plus `Vary: Cookie` when a language cookie is in play (review fix, 2026-10-03; it was `public, max-age=60`).
  2. **Server-side cache only if measured slow:** Django's per-view cache with the data version in the key, on the local-memory or file backend.
     No Redis or memcached (one more service for admins, NFR-INS). Old entries just expire; nothing is invalidated by hand.
  3. **Static files:** WhiteNoise with hashed file names, cached for a year.
  - **As built** (2026-10-03): a middleware (`web/caching.py`) answers a matching `If-None-Match` with 304 **before the view runs** (one
    query), for public GET/HEAD pages only (not admin, media, static). The ETag hashes data version, language, il2ks version, a per-process
    start ID (so a restart after editing `custom/` templates invalidates too), full path with query and `HX-Request`. Responses that set
    cookies or their own `Cache-Control` are left alone. Bumps: inside each mission save, at the end of rebuilds, and on every admin save or
    action on a page-visible model.
  - **Step 2 as built** `[DECIDED]` (2026-11-06, maintainer adopted it after the measurements in
    `docs/performance-testing.md`, "Page cache"; shipped in 0.7.2): `web/page_cache.py`. Cached: the front page, the mission, player and sortie lists,
    the aircraft list and each aircraft page, the leaderboards, in every variant asked for (query, language, HTMX). Not cached:
    mission, player and sortie detail pages (a first step bounded by the number of list variants; recent details may follow), name
    searches (`?q=`), requests with a session cookie. Key: the ETag of step 1 plus the Host, so anything that makes a 304 right makes
    the copy right; admin edits show on the next request (maintainer, 2026-11-06: everything an admin changes must be immediate).
    TTL `[web] page_cache_minutes` (10). Backends through Django's cache framework, `[web] page_cache`: `auto` (memory with one
    worker, tiered with more: maintainer, 2026-11-06, after tiered measured at least as fast as files), `memory` (LocMem, per worker), `files` (FileBased in `<data dir>/cache/pages`, shared, emptied at each
    web start), `tiered` (both: the worker's memory in front of the shared files, a files hit is copied into memory; keys never
    change meaning, so the tiers cannot disagree; each entry carries its expiry, so a copy keeps the remaining lifetime), `off`;
    never under DEBUG. Database and Redis/memcached backends stay out (the writer lock; one more service).
    **Warming** (`[web] page_cache_warm`): a thread per worker polls the data version (2 s), waits until it has held 5 s (a
    `reprocess` bumps it every mission), then renders the default variant of every cached page (default sort only, maintainer
    2026-11-06) through the WSGI app for the public host in the default language and the last visitors' host and language; it
    warms again before the TTL runs out (its requests always render, so that refreshes the entries). With shared files, one
    worker per start claims each warm-up (the start ID is in the claim: a leftover process of an earlier start must not take it).
- **Why:** correct by construction (a new version can't show stale data, and hiding a cheater takes effect at once), zero setup for admins,
  and pages are already simple reads (TD-22), so step 2 may never be needed.
- **Live data later** (online now, FR-ING-12; live sorties, FR-ING-15): those fragments change every few seconds or minutes. They're HTMX
  partials with their own short `max-age`, outside the data-version scheme.

### TD-29 Maps: MapLibre GL JS and an owner-installed map pack — `[PROPOSED]` (2026-12-20)
- **Context:** three maps (doc 18, FR-WEB-30..34) need a zoomable Korea map. The only good data (Combat Box's, decoded from the game) may
  be used but not redistributed with il2ks.
- **Decision:** MapLibre GL JS, vendored (NFR-OFF-1), loaded lazily only where a map is shown; the base layers come from a **map pack zip**
  the owner installs with `il2ks map install` and il2ks serves with immutable caching; overlays are GeoJSON endpoints converted from log
  x/z to lon/lat on the server (`core.mapgeo`, a fitted calibration in the pack).
- **Alternatives:** Leaflet (smaller, but the styled vector layers and relief need pre-rendered raster tiles); vector tiles (PMTiles,
  smaller first load, but needs tippecanoe to build; later if the GeoJSON proves too heavy); shipping open data (OpenStreetMap, SRTM)
  instead of the game's map (no permission question, but today's coastline and roads, not 1950's).
- **Why:** no map data in the project, owners opt in, pages without a map pay nothing.
