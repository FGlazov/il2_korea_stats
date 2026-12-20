# IL-2 Korea Stats — Design Docs

This folder holds the living design spec for **il2_korea_stats**, an open source, self-hosted
statistics website for IL-2 Sturmovik: Korea dedicated servers. It succeeds `il2_stats`
(the stats system for IL-2 Battle of Stalingrad and its expansions), which no longer works with the new game.

These docs serve two readers:
1. **Future Claude Code instances** working in this repo. They should read this folder before
   making architectural changes, and keep it in sync after.
2. **The maintainer** (and later contributors), who use it to reason about the design.

## Status tags

Every requirement and decision carries one of these tags (they're easy to grep):

| Tag | Meaning |
|---|---|
| `[DECIDED]` | The maintainer has confirmed it. Don't change it without asking. |
| `[PROPOSED]` | Claude recommended it and the maintainer hasn't confirmed or rejected it yet. Treat it as the default but call it out when it matters. |
| `[OPEN]` | Not decided yet. Tracked in [11_open_questions.md](11_open_questions.md). |
| `[DEFERRED]` | Deliberately out of scope for now. See [10_roadmap.md](10_roadmap.md). |

## Index

| File | Contents |
|---|---|
| [01_context_and_goals.md](01_context_and_goals.md) | Background, goals, non-goals, users, pain points |
| [02_functional_requirements.md](02_functional_requirements.md) | What the system must do (ingestion, website, admin) |
| [03_non_functional_requirements.md](03_non_functional_requirements.md) | Install, security, performance, reliability, maintainability |
| [04_architecture.md](04_architecture.md) | Components, layers, data flow, proposed repo layout |
| [05_technical_decisions.md](05_technical_decisions.md) | Decision log (stack, versions, patterns) with rationale and alternatives |
| [06_data_model.md](06_data_model.md) | Preliminary entities and identity rules |
| [07_deployment_and_installation.md](07_deployment_and_installation.md) | Packaging options and recommendation |
| [08_development_workflow.md](08_development_workflow.md) | uv, testing strategy, CI, working with Claude Code |
| [09_legacy_system_notes.md](09_legacy_system_notes.md) | Analysis of `il2_stats`: what to reuse and what to avoid |
| [10_roadmap.md](10_roadmap.md) | Iterations: MVP, follow-ups, global stats |
| [11_open_questions.md](11_open_questions.md) | Unresolved questions, in priority order |
| [12_korea_log_format.md](12_korea_log_format.md) | **IL-2 Korea log format as observed in real logs**: event types, changes from BoS, known game bugs, why il2_stats fails |
| [13_game_rules.md](13_game_rules.md) | **Replay rulebook**: objects, sortie scope, pilot fate and outcome decision trees, loss and death, kill credit, gunners, friendly fire, resupply |
| [14_ingest_internals.md](14_ingest_internals.md) | Parser, catalog, ingest jobs (config, discovery, archive, lock, CLI) and persistence as implemented |
| [15_visual_assets.md](15_visual_assets.md) | **Designer brief**: icons, images and textures the site uses (placeholders until a designer makes them), with file names, sizes and priorities |
| [16_web_and_operations.md](16_web_and_operations.md) | Web foundation, admin, caching, serving (settings, `web`/`run`, Caddy), `custom/` overrides, setup/doctor/backup, packaging: **as built** |
| [18_maps.md](18_maps.md) | **Maps** (FR-WEB-30..34, FR-OPS-8): the front, sortie and hot spot maps, the map pack format, its install and calibration |
| [17_achievements.md](17_achievements.md) | **Achievements / medals** (FR-WEB-26): how they are computed and shown, the first set of 12 with tiers and sample counts, edge cases, ideas; for the maintainer's review |

Real sample logs live in `../sample_data/`. They're gitignored and contain player data: **never commit them**.

## Rules for keeping these docs useful

- When a decision changes, update its entry in place, set its status, and add a dated one-line note.
  Don't leave stale text behind.
- When an open question is answered, write the answer into the relevant doc and **delete the question** from
  [11_open_questions.md](11_open_questions.md) (or cut it down to what's still open). Never reuse or renumber OQ IDs.
- Prefer short, concrete statements over prose. Link to code once it exists.
- Revisions: 2026-10-02 (initial requirements session). 2026-10-02 (sample-log analysis, SQLite + Postgres,
  Windows research, v1 player stats, rules baseline).
  2026-10-02 (maintainer answered most open questions: tours, HTTPS only, pre-aggregated read models, customization,
  i18n plan, Windows, one install per server).
  2026-10-02 (bailout rule v2 validated on sample data, tours moved to it2, ratios computed at read time, observability,
  Caddy + nginx/IIS, no flight track, mission-end sortie handling).
  2026-10-02 (bailout rule v2 accepted, F-86 structural-failure finding, FR-ING-17 self-destruction definition v2 tested,
  `design-doc-sync` Claude Code skill added).
  2026-10-02 (player profile links to the player's sortie list; FR-WEB-5 decided).
  2026-10-02 (streaming-ready replay interface: feed/snapshot/finish, TD-07).
  2026-10-02 (SQLite is the only user-facing database; Postgres is kept working on the dev side only, TD-04).
  2026-10-02 (granian chosen as the web server, TD-10).
  2026-10-02 (times in the viewer's local timezone, FR-WEB-17: a stretch goal, not in the PoC).
  2026-10-02 (NOTICE file with MIT attribution to the il2_stats authors, TD-18).
  2026-10-02 (game object names: project-set defaults incl. translations, admin overrides, TD-24).
  2026-10-02 (object-name overrides and translations moved to it2 and required for public release; public release gate added; installer ships unsigned).
  2026-10-02 (public release target: ~3 weeks, around 2026-10-23; schedule risk noted in roadmap).
  2026-10-02 (tests default to SQLite everywhere; Postgres opt-in, one CI job, TD-19).
  2026-10-02 (payload names from korea_payloads.csv: 99.3% coverage, F-86 alias needed; OQ-25 on source and license).
  2026-10-02 (data checks: DB constraints + pytest + opt-in sample-data distribution checks; no dbt, no pandera, TD-12).
  2026-10-02 (Playwright end-to-end tests deferred to a later iteration).
  2026-10-02 (repo going public within days; CI on GitHub-hosted runners is free).
  2026-10-02 (ruff confirmed; mandatory tight type hints; pyright strict proposed, TD-12).
  2026-10-02 (Linux admins use the pip/uv path from v1: PyPI package, systemd unit, Wine log paths).
  2026-10-02 (performance not a priority: ≤ ~5 min per mission is fine; no year-of-data targets, NFR-PERF).
  2026-10-02 (ammo breakdown in iteration 1.x with closest-hit damage attribution, FR-WEB-18; not a release gate; explosion attribution checked on samples).
  2026-10-02 (translations other than English are not a release gate; release gate trimmed to object-name overrides + installer).
  2026-10-02 (future position source: separate live telemetry collector and storage, OQ-26).
  2026-10-02 (countries display as plain REDFOR/BLUFOR, no country codes in the UI).
  2026-10-02 (review fixes: stable URLs via natural-key upserts, archive-first + reconcile, late-part re-ingest, retry backoff,
  single-writer lock, move originals after archive by default, admin-state backups; all proposed).
  2026-10-02 (disconnect mid-flight = death; abandoned-aircraft kill credit; Kill table PvP only; safe logo uploads; DST and tour-timezone rules).
  2026-10-02 (iteration 0 done: repo skeleton, harnesses, anonymized fixtures; work happens on main).
  2026-10-03 (disconnect = death only with damage in the last 2 min, any source; "explosion" never shown, ordnance name instead).
  2026-10-03 (explosion lines checked: 95% have no named ordnance line nearby, 99% come from ordnance carriers; labelling rule proposed).
  2026-10-03 (explosion lines never counted as hits; ordnance counted as damaged targets per detonation).
  2026-10-03 (hits-to-destroy per aircraft type counts gun hits only; revisit if air-to-air missiles arrive).
  2026-10-03 (payload file may be redistributed: shipped as core/catalog/data/payloads.csv; OQ-25 reduced to WM names and gaps).
  2026-10-03 (iteration 1 review: OQ-I1 batch resolved into new docs 13 (game rules, fate/outcome trees) and 14 (ingest internals);
  level 2 recomputed per player; friendly fire, resupply, PvE breakdown, reprocess by date range; score split air/ground, Elo and
  time-on-target ideas; page caching TD-28; sample research on resupply, ordnance, gunners, post-end kills; new OQ-27..31).
  2026-10-03 (OQ-27..32 answered: combat role by loadout, time on target from releases near enemy ground objects, prop/jet Elo computed at
  ingest, 300 s post-end window with a ground and gunner guard, taxi accidents and strafed-on-ground counters, gunner credit rule deferred;
  roadmap: ingestion part of iteration 1 done, frontend next).
  2026-10-03 (frontend/ops round: doc 16 as built; OQ-33..35 answered (ground-kill categories, neutral emblems + optional insignia, hiding is
  presentation only); AType 16 research; ground-kill categories and replay fixes in doc 13; new OQ-36, OQ-37; roadmap with status markers).
  2026-10-04 (doc sync after the second merge wave: data model (doc 06) brought up to the models, ingest speed and save order (14), score, rule toggles
  and per-type Elo (13), branding, query budgets and new pages (16), regression guards and perf tests (08, 03), installer upgrade check (07); new OQ-78..98;
  OQ-67 decided with defaults applied).
  2026-10-04 (doc sync after the third merge wave: leaderboards reworked (board order, no kills board, icon switcher, `?tour=all` link rule), interception and tank-busting
  boards, stat marks for Elo and scores, killboards by aircraft type and matchups per tour, profile layout, pilot fate display, optional list columns, achievements,
  timeline hits, ammo after a loss, sortie quips, language menu and browser default, custom font upload, ingest speed rounds 1-2, perf tests in their own CI job,
  upgrade backfills, installer CI-verified; OQ-84, 92, 97, 98, 99 answered by the maintainer and tidied; new OQ-102..110 for the product choices agents made).
  2026-10-04 (doc sync 2: assists split into air and ground, stolen-kills and stolen-targets quips, strafed after landing and its quips, sortable mission
  sortie tables, hit-row tints, one-rebuild upgrade backfills, CI test-DB notes, explosion filter measured; OQ-107 resolved, new OQ-111..113).
  2026-10-04 (open-question cleanup: every answered OQ removed from doc 11, its decision placed in the spec docs; OQ-68..78 now in docs 02, 05, 07, 16).
  2026-10-04 (open-question cleanup 2: OQ-79..113 answered by the maintainer removed from doc 11 except OQ-105; decisions folded into docs 02, 05, 07, 13, 15, 16, 17 and 03).
  2026-10-05 (doc sync 3: doc 06 brought up to the models (scoped aircraft rows, AircraftMods, loadout-only builds, SortieGunHits dropped, site settings, live fields, indexes), doc 17 admin configuration, aircraft page scope rules, sortie quip order with first blood, fall-through and per-language picks).
  2026-10-06 (roadmap: Markdown pages in the navigation, typed or polled from a URL, with images; new OQ-133).
  2026-10-06 (roadmap "Next version" from the feature brainstorm: side balance per mission and player, notice banner, trend vs the previous
  tour flown, altitude on the timeline, engagement-distance research, small ops items; read API and opt-in outbound integrations in iteration 3;
  new OQ-134, OQ-135).
  2026-10-06 (from the design review, next version: admin login lockout (NFR-SEC-8), Dependabot and a blocking pip-audit (NFR-SEC-5 decided),
  an SSRF guard for outbound fetches (NFR-SEC-9), template versions that tell breaking from cosmetic changes (TD-25)).
  2026-10-06 (CI flake fixed: the no-JS Apply buttons are hidden before first paint and the "Next tour starts" line keeps a width that does not
  depend on its text, doc 16 "Web foundation"; regression e2e test that stalls the deferred scripts).
  2026-10-07 (roadmap "Version 0.2.0" set by the maintainer; OQ-133..135 answered: Markdown pages typed in the admin with hotlinked
  images and optional per-language texts, side balance weighted by time, altitude units confirmed; folded into docs 02 and 10).
  2026-10-07 (doc sync for 0.2.0: wipe and reprocess (14), side balance (13, 14, 06), Markdown pages, notice banner, footer link, altitude column, healthz, sitemap and robots,
  login lockout, outbound helper, backup copy, template versions vN.M (05, 16), doctor checks, security (03), roadmap statuses; new OQ-137..141).
  2026-10-31 (0.4.0: delete tours and missions, `RemovedMission` (02, 06, 14, 16); resume a tour: new OQ-142).
  2026-10-31 (0.5.0: stats delay FR-ING-25 (02, 06, 10, 14); new OQ-143; a wrong server zone is detected and warned about (05, 14); timeline names link to the sortie).
  2026-10-31 (0.5.1: a sortie still going has no end in a running mission (14); online now list collapsed (16)).
  2026-11-02 (0.6.0, released 2026-11-03; 2026-11-03 also hypercorn as the web server, TD-10 (04, 07, 16), taxi/takeoff accidents include crashes in the first minute after a takeoff (13, 17, 06, 15), the sortie's friendly-fire quip split into aircraft, ground targets and both (02, 16, 11): botched landings (13, 06, 02, 16), plain figures on aircraft and mission pages (16, 02), OQ-144..146 answered (02, 13); no lone items, heading font preloaded (16); reprocess a time span (14, 02, 06), incident filter and columns, friendly fire split, 2^4 quips (16, 13, 06, 02), new and changed medals (17, 11)).
  2026-11-03 (0.6.1: OQ-142, 143, 147..155 answered (02, 11, 13, 14, 17): no tour resume, sides current during the stats delay, a friendly ground kill costs 1, Surgical Strike platinum 2000, early bailout at most 5% damage).
  2026-11-03 (0.7.0: accessibility target WCAG 2.1 AA decided, NFR-UI-3 in 03; doc 16 "Accessibility": axe also on the error and admin
  pages and at 320 px, focus-ring contrast in the theme check, admin labels).
  2026-11-05 (0.7.1: kept database connections, `CONN_MAX_AGE` 10 minutes, decided (16, Serving)).
  2026-11-06 (0.7.2: server-side page cache with warming, TD-28 step 2 as built, decided (05, 16); HTML budget 13 KB
  compressed, the first round trip).
  2026-11-07 (0.7.3: page cache `auto` = tiered with more than one worker (05); Django 5.2.19, security only).
  2026-11-07 (0.7.4: doctor checks Caddy's version; the web server runs doctor hourly, alerts as a red admin banner (16, Operations)).
  2026-10-31 (0.5.2: Jet Hunter; AI aircraft count for Bomber Hunter; no negative medals, no ram medal (17); fences are no ground kills (02, 13)); 2026-11-01 (0.5.3: nor friendly kills (02, 13)); 2026-11-01 (0.5.4: medals in "Recently earned" keep their tier colour again, no decision changed).
  2026-11-14 (0.7.5, security audit: systemd unit never root by default, hardened (16, OQ-156); `[web] trusted_proxies` and the shared-address warning (03, 16); spawn lines with keys in the nickname are bad lines (12, OQ-157); Django stays on 5.2 LTS, Dependabot ignores 6.0/6.1 (05); release gate on the `pypi` environment (03 NFR-SEC-5)).
  2026-11-17 (0.7.6: Windows installer Start menu: "Settings and data folder", "Restart / Stop / Start il2ks service" with a sticky stop [PROPOSED], "View logs" renamed "il2ks site logs" (07); doctor check `https_certificate` [PROPOSED] (16, Operations)).
  2026-11-30 (a pilot is dead only when the log says so, or the aircraft was destroyed or freshly damaged and still in the air; FR-ING-21 is 60 s and only from the air (02, 05, 13); sorties in which nothing happened are not stored (13, 14, 06); `PLID:0` end lines carry no ammunition, accuracy fixed (12, 13); new OQ-158, OQ-159).
  2026-12-01 (0.7.8: the above, and a request for a missing page is logged at DEBUG, not as a warning (05 TD-27)).
  2026-12-01 (sortie page: the ordnance count is headed "Release events" with a tooltip, a release event is a command and not a count of bombs (02)).
  2026-12-04 (the online-now "Updated" / "Last seen" times are in the viewer's zone like every other time (FR-WEB-17, no decision changed); small-server stat marks considered and dropped: the 20-sortie minimum stays, revisit when Yalu Express has more pilots).
  2026-12-05 (pilot Elo: the jet handicap `[ratings] jet_handicap` = 150 replaces the double K between prop and jet; every prop-vs-jet kill now moves both ratings as standard Elo with the handicap (a jet gains a little for a prop kill, a prop loses a little to a jet); fitted on the Combat Box logs (02 FR-WEB-19, 13, 14); the aircraft type Elo uses the same rule and `cross_pool_weight` is removed).
  2026-12-05 (Yalu sortie 2175: a crash landing the pilot climbs out of afterwards is a plain kill, not an abandoned aircraft (13); a captured sortie stores and shows how far inside enemy territory it came down, `captured_depth_m` [PROPOSED] (06, 13)).
  2026-12-05 (0.8.0: the jet handicap in Elo, the capture distance, crash landings as plain kills, online-now times in the viewer's zone, "Release events"; no decision changed).
  2026-12-05 (0.8.1: Django 5.2.20 security release, minimum raised; search landmarks labelled (NFR-UI-3); Dependabot updates; no decision changed).
  2026-12-05 (Windows installer: first-install tasks "Start il2ks now" and "Move the game's log files", `/NOSTART`, `/KEEPLOGS`, `il2ks setup --after-archive` (07)).
  2026-12-05 (0.8.2: the installer tasks above, released; no decision changed).
  2026-12-06 (K/D counts captures as well as deaths, like il2_stats [DECIDED] maintainer (02 OQ-38, 06, 16); `captures` on the loadout and mod rows, migration 0014; 0.8.3).
  2026-12-07 (survival counts captures as well [DECIDED] maintainer; Captures column next to Deaths wherever a K/D is shown (02 OQ-38, 06); 0.8.4).
  2026-12-07 (OQ-38 applied: K/D, K/L, air kills per sortie and per hour count PvP air kills, denominators unchanged; "incl. AI" twins as ratio lines, optional columns and stat marks [DECIDED] maintainer (02, 06, 16); 0.8.5).
  2026-12-07 (no capture where the two sides' areas overlap or inside an area of nobody; the gap between the sides stays no capture [DECIDED] maintainer (13); 0.8.5).
  2026-12-07 (capture on enemy ground is a seeded chance, `[replay] capture_chance_per_km` 0.2 per km past the enemy area's edge, seeded on when the mission was played (the mission UID) [DECIDED] maintainer; seed details and depth measure [PROPOSED] (13); 0.8.5).
  2026-12-09 (Yalu sortie 2184: the sortie page also shows how far inside enemy territory a pilot came down who escaped capture, "Escaped capture: 90 m inside enemy territory"; `captured_depth_m` renamed `enemy_depth_m`, migration 0015; short distances in metres / yards [PROPOSED] (06, 13)).
  2026-12-13 (post-attack air-to-air in Elo [PROPOSED], not built: a fighter-type attack sortie that stayed around after its last ground attack, measured as extra minutes past a direct flight home, plays Elo games; rejected alternatives and the Combat Box numbers in 13; `Kill` extra columns (06); `[ratings] post_attack_extra_min`, home-model catalog columns, `il2ks dev fit-home-model` (14); FR-WEB-19 (02); roadmap item (10); new OQ-160; the `update-object-catalog` skill exists now (08)).
  2026-12-19 (Yalu sortie 5745: a ditching is a lost aircraft and a kill for whoever damaged it, FR-ING-26 (02, 13); a ground spawn of the own side counts as a friendly airfield for landed/ditched, an inactive field is a ditching (13)).
  2026-12-19 (Yalu sortie 5744: a mission's parts are read in header-tick order, and an archive rebuilt for late parts is written in part order (12, 02 FR-ING-18)).
  2026-12-19 (0.9.0 released: ditching = loss + kill (FR-ING-26), parts in header-tick order, escaped-capture depth on the sortie page).
  2026-12-19 (0.9.1: a pilot out of his aircraft ends the timeline at his AType 16 position, not at the zero position of AType 4 `PLID:0` (12, 13); Windows Python build 20261215).
  2026-12-20 (maps: doc 18, FR-WEB-30..34, FR-OPS-8, TD-29, OQ-161; `Mission.map_areas`/`map_airfields`, the `MissionMapEvent` table; map data from Combat Box, never shipped; the "Hot spots" entry moved into the History menu; sortie replay FR-WEB-35).
