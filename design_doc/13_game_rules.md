# 13 — Game Rules (replay)

How `core.replay` turns a mission's events into sorties, fates, outcomes, kills and breakdowns. This is the **rulebook**: every rule here
has a scenario test (TD-21). The requirements behind them are in [02](02_functional_requirements.md) (FR-ING-14, 17, 21, 22, 23, 24); the
log facts they rely on are in [12](12_korea_log_format.md). Status `[DECIDED]` (maintainer review, 2026-10-03) unless tagged otherwise.
Thresholds are `ReplayRules` fields (`core/replay/config.py`), settable in `[replay]` of `il2ks.toml`.

## Structure

- **`feed()` only records facts; every rule runs at resolve time.** `snapshot()` (provisional) and `finish()` (final) run the same code, so
  streaming and batch give identical results and lookahead rules simply see the whole history (TD-07). For live sorties (FR-ING-15) the
  running mission is resolved every few minutes and each pass replaces the previous one; pages say the result may still change.
- Code: `state.py` records facts, `resolve.py` assembles the result, `judge.py` gives one verdict per sortie, `fate.py` holds one function per
  rule (TD-16), `credit.py` / `kills.py` do kill credit, `breakdown.py` builds exchanges, hits and the timeline.

## Objects

- **Object identity is the tracked object, not the log ID.** The game recycles IDs a lot (in 7 missions, 15k re-declarations carried a different
  type than the object they reused). AType 12 for a known ID **updates** it (re-link; a pilot with `PID:-1` keeps its parent). It creates a
  **new** object when the type differs, or when the old object was already destroyed and isn't a sortie aircraft. A new sortie never reuses a
  destroyed or differently typed object. IDs seen before any AType 12 get a placeholder object (as il2_stats did).
- **Recycled IDs after a sortie end** (2026-10-03): an AType 12 on an ended sortie's aircraft or bot ID more than
  `post_end_destroy_window_ground_s` (5 s) after the end is a **new object**, even with the same type. The shot-down shape (AType 4, a same-type
  re-declaration within ~0.3 s, then AType 3) stays an update. Without this, a reused ID destroyed minutes later counted as the old sortie's
  loss (in the samples bot IDs were re-declared 507 times after a sortie end, 15 of them then destroyed within 300 s), and a gunner whose turret
  ID was reused got linked to another aircraft.
- Static block suffixes `[g,i]` are stripped from types. Crew bots aren't reported as seen or unknown types.
- **Parked reset** `[PROPOSED]` (2026-10-03): sometimes a player's parked aircraft gets an environment AType 3 (with a same-tick re-declaration)
  and then takes off and flies normally, so the game evidently restored it (7 aircraft in 210 missions). A takeoff (AType 5) of an open
  sortie's own aircraft after such a destruction **undoes it**, together with that tick's environment damage.
- Ignored as in il2_stats: zero-damage AType 2 lines, and damage after an object's AType 3. Explosion hit lines are never counted as hits
  (TD-08); they're kept in memory only to label ordnance (FR-WEB-18, it1.x).

## Sortie scope and mission end

- A sortie runs from AType 10 (spawn) to its AType 4 (end), or to the pilot's removal when there is no AType 4 (a disconnect).
- **The aircraft's destruction counts for the sortie** when its AType 3 comes before the sortie end, or within the post-end window after it,
  or at any time if the pilot left an airborne aircraft (bailout, exit or disconnect: the abandoned aircraft of FR-ING-22). The window exists
  because a shot-down sortie logs AType 4 *before* AType 3. The same window applies to the pilot's own death.
  - **300 s** (`post_end_destroy_window_s`) for a pilot sortie whose aircraft was **airborne** at the sortie end: the maintainer chose 5 minutes
    to be safe against server lag (OQ-30, 2026-10-03).
  - **5 s** (`post_end_destroy_window_ground_s`) for everything else: aircraft on the ground at the end (landed or never took off), and
    **gunner** sorties. This guard is `[PROPOSED]` (Claude): it keeps a pilot who landed, despawned and left from being marked dead when the
    parked aircraft is destroyed minutes later, and keeps a gunner who left a flying aircraft from dying with it later.
  - Measured on 210 missions: every post-end kill line came within 1 s, and with these rules **no pilot sortie changes** against a 5 s window.
    A plain 300 s for everyone would have changed 2 gunner sorties (one of them killed by the server's cleanup after AType 7), hence the
    gunner rule.
- **Mission end.** The server force-ends every running sortie right after AType 7. A sortie is **forced by mission end** when it has a
  *normal* AType 4 (the pilot was still in the aircraft, `PLID` ≠ 0) between the first AType 7 and 5 s after it
  (`mission_end_sortie_window_s`). A `PLID:0` end, or a removal without AType 4, near mission end is a real exit or disconnect, not forced.
  For a forced sortie, destruction or death at or after AType 7 is the server's despawn cleanup, not combat, and is ignored, and so is
  **damage** at or after AType 7 (`damage_taken`, wounded status, damage breakdown, hits received; 2026-10-03: the cleanup writes a 1.0
  environment damage line, which had shown 105 surviving aircraft as fully damaged).
  A landed player sitting on the ground at mission end is forced too. Sorties still open at `finish()`: forced if AType 7 was seen, else
  left open (`in_flight` / `landed`, fate `unknown`).

## Sorties without anything in them (`uneventful.py`, maintainer 2026-11-30, `[DECIDED]`; the list below `[PROPOSED]`, OQ-158)

A player who spawns, changes their mind and leaves is no sortie (a player's suggestion on the Yalu Express server; the maintainer: "make sure
that nothing actually happened in the sortie that's noteworthy", and keep the ones where the aircraft was damaged, strafed or had a mishap
while taxiing). The replay marks such a sortie `SortieResult.uneventful` and **`ingest` does not store it**: no sortie row, no count in any
total, and a player who never did anything else gets no `Player` row from it (doc 14 "Sorties that are not stored"; a row that already
exists stays with empty totals and is in no list). The live view still sees the player.
The rule errs on the side of keeping. A sortie is uneventful when **all** of this holds:
```
it is over (a sortie end, a removal or the mission end; a pilot still sitting on the parking in a live snapshot may yet take off)
outcome not_taken_off (no takeoff, no air start)
the timeline holds nothing but spawn, sortie end and disconnect
no death, no aircraft lost, no capture; aircraft unharmed, pilot healthy; damage_taken = 0 and pilot_damage = 0
no hit or damage exchanged with anybody, in either direction (a strafing that only logs hit lines keeps the sortie)
no taxi accident, strafed or botched-landing flag; no kill, assist, friendly kill, friendly hit or friendly damage
no ammunition used: stores at the sortie end = stores loaded (when the end line has them), no bomb, tank or rocket release, no gun hit
no other record names it: no kill (as killer or victim), no other sortie's damage breakdown or timeline,
    and no kept gunner sortie aboard (the gunner's row points at its pilot's)
```
A gunner sortie follows the same rule on its own, so a gunner who looked around a parked aircraft and left is dropped even when the pilot
flies later. Samples (210 missions): **2,247 of 15,245 pilot sorties** (15%) and 13 of 104 gunner sorties are uneventful, median 67 s long,
90% under 5 minutes; 62 of 1,150 players have nothing else. Of the 3,161 pilot sorties that never took off, 914 stay: 686 with a damaged
aircraft, 228 others (219 fired guns or dropped bombs, tanks or rockets on the ground, the rest hit somebody or are named by another record). Yalu
Express (25 missions): 198 of 1,098. Existing databases: `il2ks reprocess --all` removes the stored ones.

## Fate and outcome

Two separate answers per sortie:
- **Pilot fate** = *where the pilot ended up*: still in the aircraft, bailed out, climbed out on the ground, disconnected, or cut off by mission
  end. It comes from how the sortie ended (AType 4 `PLID`, the pilot's last position, AType 21, AType 18, mission end, the pilot bot's own AType 3).
- **Outcome** = *what happened to the sortie and its aircraft*: landed, ditched, crashed, shot down, still flying, never took off, mission ended.
  It comes from whether the aircraft was lost, who caused it, takeoff and landing.

They're independent: a `disconnected` pilot can have outcome `shot_down`; a `bailed_out` pilot can have outcome `crashed` (an undamaged bailout).
Death, aircraft loss and capture are separate flags (`is_death`, `is_plane_lost`, `is_captured`), derived once here so level 2 only sums them.

**What pages show as the pilot's fate** (`[DECIDED]` maintainer, 2026-10-04, display only; OQ-106: the colours and wording are fine for now, a designer may revisit them): **Dead** if `is_death` (or status dead), else **Captured**
if `is_captured` (or status captured), else **Survived**, whatever the stored `pilot_fate` says (`unknown` reads Survived). The stored fate
(`bailed_out`, `exited_on_ground`, `disconnected`; nothing for `in_aircraft` and `unknown`) is only the detail: a tooltip on the lists, a note on
the sortie page. Nothing here changes how the replay decides (`web/display.py::pilot_fate_key`).

### Pilot fate (`fate.pilot_fate_of`)
Checked top to bottom, the first match wins. Result is `fate / source`.

```
Is it a gunner with an AType 18 (bailout event)?
├─ yes → bailed_out / event
└─ no: Was the pilot bot killed (its own AType 3, in scope)?
   ├─ yes → in_aircraft / event                      (killed in the aircraft, even if the player then disconnected)
   └─ no: Was the sortie forced by mission end?
      ├─ yes, with an AType 4 → in_aircraft / event     (+ ended_by_mission_end)
      ├─ yes, still open      → in_aircraft / inferred  (+ ended_by_mission_end)
      └─ no: How did the sortie end?
         ├─ AType 4 PLID:0 (pilot not in the aircraft)
         │  ├─ bailout rule v2 holds (FR-ING-14) → bailed_out / inferred
         │  ├─ pilot's final position known      → exited_on_ground / inferred
         │  └─ position missing                  → unknown / unknown
         ├─ disconnect: no AType 4 (pilot just removed),
         │  or a normal AType 4 with an AType 21 within ±30 s while airborne
         │                                       → disconnected / inferred   (also when an attacker destroyed the aircraft)
         ├─ normal AType 4 (PLID = the aircraft) → in_aircraft / event
         └─ still open                           → unknown / unknown   (snapshot: in_aircraft / inferred)
```

**Bailout rule v2** (FR-ING-14; re-checked 2026-10-03, doc 12 "Order of AType 4 and AType 16"): the **airborne gate decides almost
everything**; among 1,378 airborne `PLID:0` candidates the 100 m distance test only removes 9 (crash landings and mountain impacts), and any
threshold from 25 to 100 m gives the same result ±9, so 100 m stays. Without the airborne gate, 373 ground exits would look like bailouts
(the aircraft's last known position is stale after taxiing). A pilot position outside the map bounds (|x|, |z| > 1e6, y outside −1,000…20,000)
counts as missing. In a live snapshot, a `PLID:0` end whose AType 16 hasn't arrived yet is pending (fate `in_aircraft / inferred`, like an open sortie, so no
transient false loss); at `finish()` a missing AType 16 falls back to the pilot's AType 12 re-declaration position within
`pilot_pos_fallback_window_s` (5 s) of the sortie end, else the final position is unknown.
Rule: `PLID:0`, and the aircraft was airborne (at its destruction, else at sortie end), and the pilot's final position
is ≥ 100 m from the aircraft's last known position, and the pilot didn't die within 0.5 s of the aircraft. "Last known position" = the AType 3
position if destroyed, else the latest position recorded for the aircraft (spawn, damage, kill, wheels, takeoff, landing, re-declaration).
**Bailout rule v3 candidates (Rufus, 2026-10-03)** `[DECIDED]` (to test against v2 and adopt what improves it; must ship with the first
public release, maintainer 2026-10-03). Rufus, who builds the other IL-2 Korea stats system, shared the two methods his system combines:
1. **Ejection spawn.** On an ejection the log writes an ordinary AType 12 spawn for the pilot body (`TYPE:BotPlanePilot_USAF1950jet` etc.,
   class `aircraft_pilot`) that **reuses the bot's own id** (the `PID:` of the player's AType 10 spawn line). The discriminator is the
   parent: a real ejection announces the bot **detached, `PID:-1`**. The logger also re-announces a still-seated bot whenever it needs to
   reference it (damage to the pilot, etc.); those carry `PID:<aircraft id>`. Gates: the aircraft must be **airborne** (took off, no landing
   since), because the same spawn fires for a pilot climbing out after landing, aborting before take-off or disconnecting on the ground;
   and a **bot id → sortie map from AType 10** is needed, because a jet's crew usually has no spawn line of its own before this moment.
   Detects only about a third of bailouts: not when the pilot was damaged, or the aircraft isn't already destroyed.
2. **Geometry at AType 16** (like v2). A bailout when all hold: the sortie's aircraft is **destroyed**; it **never landed** (a Landing
   strictly *after* the kill tick is the falling wreck hitting the ground and still counts as "never landed"; a crash-landing resolves its
   kill at the landing tick, so a pilot walking away from that wreck is not a bailout); **no disconnect** on the sortie (the AType 21 line
   precedes the teardown, so it's already known); the pilot **isn't already dead**; and either the teardown position is **> 200 m** from the
   aircraft's last logged position, **or > 30 m above ground** (heightmap at that spot). The second arm matters: the wreck's logged position
   freezes at the kill point while the real airframe glides on, so a pilot who bails and quickly clicks "end mission" can be torn down
   within 200 m of the "wreck" while still hanging under the canopy.
Rufus also finds the `AType 4 PLID:0` signal that v2 uses promising and plans to add it to his system. Differences from v2 to evaluate:
v2 doesn't require the aircraft to be destroyed (an undamaged bailout whose aircraft has no AType 3 yet), uses 100 m instead of 200 m, has
no height arm and no ejection-spawn signal. The height arm needs terrain height per map (**OQ-39**). Credit: Rufus (IL-2 Korea stats
developer), shared via the maintainer.

**Bailout rule v3 as built** `[PROPOSED]` (2026-10-03, branch to merge; evaluated with `il2ks dev bailout-eval` on 210 missions, 11,364
pilot sorties that took off). Bailout = `AType 4 PLID:0` and either:
1. **Ejection spawn** (Rufus's method 1): an AType 12 of the player's bot id (from AType 10) with `PID:-1`, between spawn and sortie end
   + 1 tick, the aircraft airborne at that tick by AType 5/6, and the pilot's AType 3 **not** within 0.5 s (`died_with_aircraft_s`) → fate
   `bailed_out / event`; it overrides v2's airborne-flag and distance tests. The gates matter: 49 of 378 raw `PID:-1` hits are pilots killed
   in the seat (announced detached at death), and forced mission-end cleanup also writes `PID:-1` (excluded by requiring `PLID:0`).
2. **Rule v2 unchanged**, plus the pilot is **not already dead** at the sortie end (Rufus's "pilot isn't already dead") → `bailed_out /
   inferred`.
Results: `bailed_out` 1359 → 1360 (326 `event`, 1034 `inferred`); suspected early bailouts 361 → 296 (66 pilots who died in the seat
no longer count). Ejection spawn finds ~1/3 of bailouts (327 of v2's, plus a real one v2 missed because of a stale wheels flag), as Rufus
said. **Rufus's method 2 is not adopted**: v2 finds all but 9 of its bailouts and those 9 are crash-landing ground exits (its AType 5/6
"airborne" is worse than the live wheels flag; "never landed" as worded drops ~17 real bailouts of aircraft that landed earlier and flew
again). The 200 m threshold would lose ~28 real high-altitude bailouts in the 100–200 m band, so 100 m stays. A terrain-free "above
ground" proxy (lowest known ground sample nearby) was too weak (2% false at 500 m but covering 57 of 1,359; 14% false at 2 km), so the
height arm waits for heightmaps (OQ-39). Left: a pilot shot under the canopy after ejecting keeps fate `in_aircraft` (2 cases).

**Suspected early bailout** adds: no hits or damage on aircraft or pilot from any attacker (environment and the sortie's own objects don't
count), no disconnect, the sortie didn't end within 60 s before the first AType 7, and the aircraft was **sound**: at most 5% damage from any source
in its last flight before its AType 3 (`EARLY_BAILOUT_DAMAGE`; maintainer 2026-11-03, `[DECIDED]`: over 5% makes a bailout fair, as a pilot in a death spiral may leave early with little damage; 2026-11-02: the penalty is there to stop pilots leaving a sound aircraft to deny a kill, so a pilot who wrecked or
damaged the aircraft themselves is not early; OQ-154). The ideal test is "left before any damage", but **the log has no event at the moment of leaving**: on 210 missions the
aircraft's AType 3 came first in every bailout, 1.8 to 135 s before the ejection spawn, which is written with the teardown, also after enemy hits. So the damage counts up to the AType 3, without the line on that tick
(273 of 294 suspected bailouts have a full self-damage line there, also 256 of 808 after enemy hits: it says nothing about a crash). Of the 296 suspected bailouts, 134 had no damage at all before
the AType 3 and 105 only tiny lines (at most 0.16, as when the canopy goes); the other 57 had 0.49 or more, with nothing in between, and are no longer suspected. At 5% (2026-11-03, 302 bailouts on the same missions): 219 stay suspected (129 with no damage, 50 under 1%), 20 between 5% and 17% are cleared too, 63 from 49% up. Whether the descent between AType 3 and teardown is a
parachute's does not separate the groups.

`disconnected` (the flag, not the fate) = an AType 21 within ±30 s of the sortie end, or removal without AType 4. A player who lands, despawns
and then leaves has `disconnected = true` but fate `in_aircraft`.

### Loss, death and cause (`judge.judge`)

```
loss          = the aircraft's AType 3, if in scope (see Sortie scope); dropped if forced and at/after AType 7
died          = the pilot bot's AType 3 in scope (gunner: or its turret's, unless it bailed out); same mission-end rule
on the ground at the end (`fate.on_ground_at_end`) = the aircraft was not airborne at the sortie end (AType 5/6 state), or the
              destroyed aircraft touched the ground before it (an AType 31 or AType 6 after its AType 3): landed, crash-landed,
              or a wreck that came down, on an airfield or in a field alike
went down with the aircraft = no pilot AType 3, the aircraft lost with the pilot aboard (fate in_aircraft, or fate disconnected
              with the aircraft destroyed before the exit), and NOT on the ground at the end → died = loss tick.
              On the ground at the end the pilot is alive and only the aircraft is lost (maintainer, 2026-11-30)
disconnect death (FR-ING-21) = fate disconnected, NOT on the ground at the end, and ANY damage (any source) on aircraft or crew
              in the 60 s before the disconnect (`disconnect_damage_window_s`)
fate disconnected without a disconnect death, without an attacker's kill line and without a destruction before the exit
              → no loss, no death (the abandoned aircraft's later crash is ignored)
fate disconnected and an attacker's kill line after the exit → the aircraft is lost and credited (FR-ING-22);
              a death only by the two rules above
ditched loss  = `[DECIDED]` (maintainer 2026-12-19, Yalu sortie 5745: an IL-10 shot up by an F-80 put down in a field, no AType 3,
              no kill): a pilot sortie that nothing above lost and whose outcome is `ditched` (see Outcome: the aircraft came to rest
              away from a friendly airfield; also when the mission end forced the sortie, or the pilot left the server afterwards)
              → the aircraft is lost at that touchdown (`Verdict.ditch_tick`), the pilot lives (or is captured). Kill credit as for
              any loss (Kills and credit), the victim record sits at the touchdown. A field not active in the mission (no AType 9,
              nobody of the own side spawns there) is no friendly airfield: landing there is a ditching (maintainer). In the 235
              sample missions 321 of 324 ditchings became losses: 134 to attackers (72 player kills, 18 assists), 187 of their own
destroyed BEFORE the disconnect (any time; OQ-36, maintainer 2026-10-03: "exit server" instead of "end sortie" is fine to press)
              → a normal loss of the sortie (outcome, cause and credit as usual), and a death by the same rule as a normal end:
                only when the aircraft was not on the ground at the end

is_plane_lost = loss, or died, or bailed out, or disconnect death, or ditched loss
loss_cause    = none      if nothing was lost
              = attacker  if the kill line names an attacker other than the sortie itself,
                          or any attacker hit or damage on the aircraft or crew came before the loss
              = self      otherwise (terrain, overstress, collision with nobody to blame, abandoned aircraft)
is_death      = died or disconnect death
is_captured   = alive, not forced, and the pilot's bailout / ground-exit / last landing position lies in an enabled influence area
                (AType 13/14, 2D polygons) of another non-neutral coalition, and in no enabled area of the own coalition or of
                nobody (neutral, or a country outside CNTRS): an overlap of the two sides is contested ground and a neutral
                area no-man's land, neither is a capture [DECIDED] maintainer 2026-12-07 (Advance to the North and No Guts No
                Glory draw overlaps: 83 of 772 captures in the September 2026 samples, none on Yalu Express; before, an overlap
                was a capture at depth 0). Outside every area (the 6-16 km strip between the sides on the September missions)
                is no capture either, as before.
                On enemy ground the capture is a chance, not certain [DECIDED] maintainer 2026-12-07: `[replay]
                capture_chance_per_km` (default 0.2) per km of depth (below), growing smoothly and capped at 1 (5 m in 0.1%,
                1 km 20%, from 5 km on certain); 0 = always captured (the rule before 0.8.5). The roll is seeded on when
                the mission was played, the mission UID (the log file's real-time stamp, not the in-game date) [DECIDED]
                maintainer 2026-12-07: blake2b(mission UID | account | spawn tick | pilot bot) / 2^64, captured when
                roll < chance [PROPOSED] (the sortie parts make each sortie roll once, identically on every reprocess and in
                live ingest).
enemy_depth_m = on enemy ground: the horizontal distance from that position to the nearest edge of the enabled enemy area(s) it
                lies in, so how far past the enemy's line (2026-12-07; until then it was measured to the own side's nearest
                area, which counted the no-man's strip between the sides). Stored whenever the pilot came down alive on enemy
                ground, captured or not (maintainer 2026-12-09, Yalu sortie 2184: down 90 m inside BLUE and got away; until
                then only for captures, column `captured_depth_m`). The sortie page shows it as "7.2 km inside enemy territory"
                under "Captured", or under "Escaped capture" when the roll let the pilot go (miles for BLUFOR, like altitudes;
                OQ-135; below 1 km in whole metres, below 1 mile in whole yards, "90 m" / "98 yd") [PROPOSED] 2026-12-05/09
                (maintainer asked for the line, and for it on escapes)
pilot_status  = dead > captured > wounded (pilot bot took any damage) > healthy
aircraft_status = destroyed (loss) > damaged (damage_taken > 0) > unharmed;  damage_taken = the aircraft's own damage lines up to the loss, per flight leg (see "Damage per flight leg"), capped at 1; 1 when destroyed
```

A **bailout without any AType 3** for the aircraft still counts as a loss (the aircraft was abandoned in the air), as in il2_stats. So a missing
destruction line can't hide a bailout. A missing *bailout* signal (no `PLID:0`) means the pilot is read as having stayed in the aircraft.

**A pilot is dead when the log says so** (maintainer, 2026-11-30, `[DECIDED]`; the details marked in OQ-159 are `[PROPOSED]`). Until 0.7.7 a
pilot seated in a destroyed aircraft at the sortie end was read as dead ("the conservative reading"). Two reports from stats.yalu.info showed
it wrong: a pilot who crash-landed at the airfield with a missing gear leg, and a wounded pilot whose aircraft was strafed after the landing,
both ended the sortie from the cockpit and were shown as dead. Their logs have an AType 3 for the aircraft only: the game writes the pilot
bot's own AType 3 when the pilot dies, and il2_stats counted a death only then too. The maintainer: a crash landing the pilot made it back
from is no death, on an airfield or in a field; the disconnect rule applies only in the 60 s after a hit, and not when the player landed,
crash-landed or left the aircraft before. So the only deaths without the pilot's own line are the ones where the log cannot say what became
of the pilot: the aircraft was destroyed and **still in the air** when the sortie ended or the player left, or the player left the server
from the air within 60 s of damage. The aircraft loss, its cause and the kill credit do not change: only the death does.
Known gap: a belly landing that logs neither AType 6 nor AType 31 reads as still in the air (no terrain data, OQ-39).
Samples (210 missions, 15,245 pilot sorties): deaths **4,395 → 3,635**: 3,502 by the pilot's own AType 3, 6 normal ends in an aircraft
destroyed in the air, 68 that left the server in one, 59 disconnect deaths (before: 551, 188 and 154); 2,117 lost aircraft have a living
pilot. Yalu Express (25 missions, 1,098 pilot sorties): 252 → 241 (232 by the pilot's own line). Existing databases: `il2ks reprocess --all`.

A pilot killed under the parachute (the pilot bot's AType 3 after a detected bailout) is **always a death** (maintainer, OQ-99, 2026-10-04); the
aircraft was already lost and credited, and the shooter keeps the kill. The old `[rules] parachute_deaths` toggle is gone.

A pilot who crashes into a mountain with no attacker involvement is `crashed`, `loss_cause = self`, and nobody gets credit; the death is still
recorded (a kill entry with no killer).

**Losses on the ground** (`fate.ground_loss`, OQ-32, 2026-10-03). A crash before takeoff **counts as an aircraft lost like any
other** (option a: "we want to encourage players to taxi well"), and as a death only when the log has the pilot's own AType 3 (2026-11-30,
"A pilot is dead when the log says so" above; before that every such crash was a death). Two extra flags: `taxi_accident` feeds the "hall of shame" on the profile; `strafed_on_ground` is a plain total, no shame (maintainer, 2026-11-02):
```
taxi_accident     = plane lost, loss_cause self, and either
                    (a) no takeoff (AType 5) and no air start before the loss, or
                    (b) the aircraft crashed at most takeoff_accident_s (60 s) after a takeoff, any takeoff of the sortie,
                        with the pilot at the controls (no bailout, ejection or disconnect before it): off the ground, then
                        into the trees or a hill (maintainer, 2026-11-03, `[DECIDED]`)
                    (shown as "Taxi/takeoff accident"; the field keeps its name)
strafed_on_ground = plane lost, loss_cause attacker, the aircraft on the ground at the loss, and either
                    (a) it never took off (strafed whatever hit it), or
                    (b) it landed (an AType 6 strictly before the loss) and has not taken off since, and other objects did
                        significant damage after the landing (>= 5% of DMG summed, `[replay] strafed_min_damage`; maintainer, OQ-112,
                        2026-10-04; a threshold of 0 means "any damage", never "none"). Only when the log has **no attacker damage at
                        all**, a kill line naming an attacker or an attacker hit after the landing counts (damage lines can be missing);
                        attacker damage of 2% after the landing plus a kill line is not strafing [PROPOSED].
A damaged aircraft that fails its landing (a crash-landing resolved at the landing tick, or a landed wreck with the attackers' damage all
before the landing) is not strafed and not shot down: it is `crashed`, loss_cause `self` (skipped when another aircraft rammed it). Kill
credit is unchanged: the earlier attacker keeps the air kill. The timeline shows `destroyed`. It is not a failed landing, and stays shot down,
when the pilot was already out of the picture: killed (bot AType 3) more than `died_with_aircraft_s` before the loss (the wreck then lands and
crashes on its own), or bailed out / ejected / removed before the landing (the empty aircraft belly-lands) [PROPOSED]. Known differences
[PROPOSED]: a **gunner** sortie on the same aircraft keeps the plain rule (shot down, `attacker`) while the pilot's is crashed / `self` (gunners
are never flagged and have no strafing evidence of their own); and in **PvE** (no player attacker) a failed landing is an `environment` loss
like any crash.
both false for gunners; derived from the final is_plane_lost / loss_cause, so an aircraft wrecked on the ground before a disconnect can be a taxi accident (no death: there is no disconnect death on the ground since 2026-11-30)
```
Samples (15,245 pilot sorties): **767 taxi accidents** before takeoff (median 207 s after spawn, ~1 km from the spawn point: taxi and takeoff-run crashes,
not parked aircraft); the 60 s after a takeoff add **127** (11,364 sorties took off; 45 in the first 10 s, 35 in the next 10, then 16, 14, 8, 9
per 10 s), 895 in all; and **27 strafed** (10 parked, 17 after landing). The damage after a landing splits cleanly: 33 landed losses had at most 0.13% and 16 had at
least 14.8%, so any threshold from 1% to 14% gives the same result. The OQ-112 rule moved 24 losses from shot down to crashed. The timeline's `destroyed` / `shot_down` entry says which.

**Botched landings** (`fate.botched_landing`, maintainer 2026-11-02, `[DECIDED]`, OQ-144). The third entry of the hall of shame: a pilot wrecked or badly
damaged a sound aircraft at an airfield, by their own doing. The flag only labels the sortie; outcome, death and kill credit stay what the rules above say.
```
botched_landing = pilot sortie, and either
                  (a) a crash: the aircraft was lost, nobody finished it (loss_cause self, or an attacker's old damage without a direct
                      kill or ram), the pilot did not bail out, the loss is within botched_landing_radius_m (2,000 m) of an airfield
                      and at most botched_landing_max_height_m (100 m) above it, and others did less than
                      botched_landing_max_damage (10%) in this flight leg; or
                  (b) a rough landing: a landing (AType 6) within the radius, others did less than 10% in this flight leg, and the
                      aircraft did itself at least botched_landing_min_damage (10%) from 5 s before to 30 s after the touchdown
                  both at a moment (the loss, the touchdown) at least botched_landing_min_flight_s (120 s) after the last takeoff,
                  with the pilot at the controls: nobody else killed the pilot, and the pilot had not bailed out, ejected, been
                  removed or left the server before it. A pilot killed by the crash itself still counts: the log can have the pilot
                  die on the first impact, before the wreck is destroyed.
```
The timeline calls the loss "Crashed landing at an airfield" only for (a): after a rough landing the sortie can fly on and be lost elsewhere.
Reasons, from the 210 samples (15,245 pilot sorties, 11,364 took off, 3,859 landings). The log has airfields (AType 9, one point each), but that point is the **parking spot**:
all 14,923 ground spawns are within 135 m of it. Touchdowns are a median of 743 m from it (p90 1,421 m, p99 2,048 m), so the 600 m first asked for would catch 39% of
landings; 2 km catches 98.7%, and crashes per 500 m ring fall away at 2 km (79, 56, 28, 18, 5, 10). The height test keeps out an aircraft shot up over the field: nearly all
crashes in the radius are within 25 m of the field's height, with stragglers up to 7,000 m. Crashes pile up in the first 30 s after takeoff and are sparse after, so 120 s of flight
since the last takeoff tells a failed landing from a failed takeoff (measured per flight leg: no sample sortie lost to that, so bounces are safe). A landed aircraft's own damage splits at 15% and 45% (171, 15, 4 sorties in the first 5% bins, then none until 76 sorties at 45-70%).
**Result: 292 botched landings** (2.6% of takeoffs): 182 `crashed`, 70 `landed` with a wreck, 40 `shot_down` (a scratch under 10% makes any crash an attacker's loss, which still
credits the kill; the crash was the pilot's own). About 89 crashes under 120 s after takeoff are in neither stat; since 2026-11-03 those in the first 60 s are taxi/takeoff accidents. The height is measured from the field's logged point, not the
terrain under the crash, so no heightmap is needed. Decided (OQ-144): these thresholds; a scratched crash counts as botched and stays shot down; a rough landing is flagged on a
sortie that flies on after repair; those 89 crashes stay out of both stats (later: the first 60 s became taxi/takeoff accidents).

**Structural failure** (FR-ING-17 v2) uses the first `AID:-1` damage line on the aircraft and the first wheels-on / landing after the AType 3
(none = not flagged).

### Outcome (`judge._outcome`)

```
Was the aircraft lost (is_plane_lost)?
├─ yes → ditched if it is a ditched loss, else shot_down if loss_cause = attacker, else crashed
└─ no: Did it ever take off?
   ├─ no  → not_taken_off
   └─ yes: Forced by mission end?            (the state the mission end found it in; flag ended_by_mission_end)
      ├─ yes → airborne if in the air at the first AType 7, else landed / ditched (below)
      └─ no: Is the sortie still open?
         ├─ yes → in_flight if airborne, else landed
         └─ no: Did the pilot disconnect (fate disconnected, no death)?
            ├─ yes → unknown if airborne at the end, else landed / ditched (below)
            └─ no: Airborne at the end (despawned in the air, or a gunner who left a flying aircraft)?
               ├─ yes → unknown          (in_flight is only for sorties still open in a snapshot)
               └─ no  → landed / ditched:
                        landed  if the last landing was within 4 km of a friendly airfield (an AType 9 airfield of the own
                                coalition, or a ground spawn of the own side in this mission, 2026-12-19: the game does not
                                always write the AType 9), or no landing / no friendly AType 9 was logged (can't tell)
                        ditched otherwise
```

## Kills and credit

- **Credit is resolved for every lost player aircraft**, not only after bailouts and disconnects (so an aircraft shot up that later crashes on
  its own is credited to the shooter, consistent with `loss_cause = attacker`): an explicit `AID` on the kill line wins unless it's the sortie
  itself; with `AID:-1` the attacker with the **most damage** wins. Every other damager with ≥ 1% damage (`assist_min_damage`) gets an
  assist (il2_stats gave only the second damager an assist). **Assists are split by victim kind** (2026-10-04): `assists_air` (the victim is an
  aircraft) and `assists_ground`, and `assists` is always their sum. **Only air assists score** (`air_assist` in `[score]`); ground assists score
  nothing and are shown in the profile's air-to-ground part (air assists in the air part); the sortie page lists both. The split is stored per
  sortie and on every counter table. Upgraded databases: `ops/migrate.py::_check_assist_split` (marker `assist_split`) derives it once from the
  stored timelines' `assist` entries with the replay's own rule (a player's aircraft or an air-class object is air; an assist the timeline lost
  counts as ground), then level 2 is rebuilt (rescoring); `il2ks reprocess` gives the same. Damage to the pilot bot and turrets counts as damage to the aircraft. `via` =
  `direct`, `abandoned_aircraft` (bailout or ground exit) or `disconnect`. There is no shared credit. A **ground exit** whose aircraft
  was destroyed before the pilot's AType 4 (a crash landing the pilot climbs out of afterwards) is `direct`, not abandoned: the sortie
  page's note "after the pilot bailed out" would be false (Yalu sortie 2175, 2026-12-05). A bailout always stays `abandoned_aircraft`:
  its AType 4 comes when the player quits, often under the parachute after the aircraft crashed (doc 12), so the order says nothing.
- A disconnect or bailout without an AType 3 for the aircraft still creates the victim record (at sortie end), so damage-based credit applies.
  So does a ditched loss (at the touchdown, `via` `direct`; maintainer 2026-12-19). The victim's timeline shows it as `shot_down` / `destroyed`
  with detail `ditched` ("Came down away from a friendly airfield").
- **Victims**: every destroyed object except crew, equipment (parachutes, ejection seats, spotters, vehicle turrets), gunner turrets and
  ordnance. **Static objects count as
  ground kills** (maintainer: keep everything, score them low later).
- **Ground-kill categories** `[DECIDED]` (OQ-33, 2026-10-03): every ground object in the catalog has a category, shown as a collapsible
  breakdown next to the total: `tank`, `vehicle` (trucks, cars, halftracks, tractors, rocket launchers), `artillery`, `aaa` (incl. flak
  cars), `ship` (incl. static ships and boats), `train` (locomotives, wagons, static wagons), `building` (barracks, hangars, warehouses,
  factories, bridges, towers, radars, depots, storage tanks), `parked_aircraft`, `other` (crate and barrel yards, logs, camo nets,
  small fuel tanks, carts, equipment, decorations). **Static vs. moving is a separate axis**: a static truck is a `vehicle` and static.
  Fences (`ObjectInfo.is_fence`, any `Fence ...` type) have no ground kill at all since 0.5.2: `KillResult.victim_is_fence` leaves them
  out of `kills_ground`, the categories, the assists and the score, and the sortie page shows their stored `kill` rows as "Fence
  destroyed", folded apart from the ground kills, also on old timelines (maintainer 2026-10-31). Unknown ground types count as `other`, not static. The categories always sum to the ground-kill total (tested), and
  `kills_ground_static` counts the static ones. Samples: other 50.8%, building 27.6%, vehicle 13.0%, aaa 3.5%, train 2.8%, parked aircraft
  0.8%, tank 0.6%, ship 0.6%, artillery 0.2%; **91.6% of ground kills are static objects** (the top player: 6,990 ground kills, 6,673
  static). Judgement calls to review: ammo storage is `other`, storage tanks and cisterns are `building`.
- **Coverage**: a kill record exists for every kill with a player on at least one side, PvE included (FR-WEB-21). AI-vs-AI is dropped. Only
  PvP becomes a `Kill` row; the rest feeds sortie counters and timelines.
- **Gunners** `[PROPOSED]` (2026-10-03):
  - **The log credits gunner fire to the parent aircraft** (doc 12): no line ever names a turret or gunner as attacker. So in practice the
    **pilot gets every kill their gunner makes**, and a gunner sortie gets none. The code also has the opposite rule ready (a gunner's own kill
    gives the player pilot an assist) in case a game update starts naming turrets; it never fires on current logs. How to reward gunners: OQ-31.
  - A player gunner can **die**: the gunner sortie records the death and its killer (when the aircraft is shot down, or the gunner bot is
    killed). It is **not** a separate kill for the attacker, who already gets the aircraft. A gunner's flight state comes from the parent
    aircraft.
- **Friendly fire** (FR-ING-23): killer and victim in the same non-zero coalition → `is_friendly`. Not counted as kills or assists; counted as
  friendly kills, apart by what the victim was (`friendly_kills_air`, `friendly_kills_ground`, maintainer 2026-11-02; `friendly_kills` is their sum and the score
  penalty reads it), plus friendly hits and damage per sortie; timeline entry `friendly_fire`. Friendly kills include own-side AI and static
  objects, so expect them to look high until the breakdown by class (FR-WEB-21) is on the page. Fences are left out of the friendly kills,
  hits and damage (since 0.5.3); the sortie page shows their stored `friendly_fire` rows as "Fence destroyed", also on old timelines. Friendly hits and
  damage stop at the shooter's sortie end and exclude the sortie's own aircraft and crew.

## Breakdowns and timeline

- Damage exchanges and hits are grouped **per counterpart** (object type + sortie, if it's a player), folded to the aircraft (crew and turrets
  count as their aircraft). Self damage is left out. Hits per ammo type count every non-explosion hit line given or received.
  The **damage amounts** of the exchanges are the capped aircraft damage of "Damage per flight leg" below (hit counts are unchanged and still
  include hits on the crew).
- **Timeline** = the sortie page's event list. Entry kinds: `spawn`, `takeoff`, `landing`, `kill`, `assist`, `friendly_fire`,
  `shot_down` / `destroyed` (the aircraft), `killed` / `died` (the pilot or gunner died while the aircraft survived), `bailout`, `disconnect`,
  `sortie_end`, and the **hit rows** `hit_given` / `hit_taken` (below); each with time, position and counterpart. The killer is named for
  gunners too.

### Damage per flight leg (maintainer 2026-10-05, `core/replay/damage.py`) `[DECIDED]`
Real data had "damage dealt / taken" up to 300% of a counterpart's aircraft (1,171 of 6,464 player-vs-player rows over 100% on the dealt side, 1,107 on the taken
side, 210 sample missions). Causes, measured on the taken side: **76% were damage to the pilot bot added to the aircraft's share** (the exchange folded
crew and turrets into the aircraft, so a pilot hit on top of a nearly dead aircraft passed 100%), **24% were damage lines of one attacker summing over 1.0 on
one aircraft before its AType 3** (the lines logged on the way to destruction, e.g. 1.0001 plus the pilot's damage); damage logged after AType 3 was already
dropped, and a counterpart's several sorties are separate rows. No row came from a resupply (repairs are rare: 229 of about 8,200 aircraft legs).
- An aircraft's damage **taken** is tracked per **flight leg**: the damage lines on the aircraft (never the pilot, gunner or crew bots, nor AI turrets)
  count in order up to 100% of that leg, whoever fired them (environment included); the part of a line that passes 100% and every later line count nothing.
  Each counterpart's share is what counted of its lines, so the shares on one leg sum to at most 100%.
- **Repair** (maintainer 2026-10-05: the log has no repair event, so a landing is assumed to repair): a landing (AType 6) followed by a later takeoff
  (AType 5) in the same sortie starts a new leg at 0. Only with `replay.resupply_allowed` (the toggle of the ammo rule above, admin Rules page; `false`
  = damage accumulates over the whole sortie, still capped at 100%). A landing with no later takeoff is no repair (damage on the ground after the final
  landing still counts, it is strafing). Damage on the landing tick belongs to the leg that ends there.
- **Dealt** to a counterpart is the same capped damage seen from the shooter: never more than 100% per leg of the victim's aircraft. A victim with several
  legs in the mission can total more than 100% in one row (the row sums over its legs; the column hint says so). The rows stay per sortie (one
  aircraft), no per-leg split `[DECIDED, PRODUCT]`. AI and ground objects: each object is capped at 1.0 (no legs), crew bots excluded, and **AI aircraft turrets too** (only the airframe's own lines count, like a player aircraft, so a row against one AI aircraft never exceeds 100%; 2026-10-05, review #13) [DECIDED, PRODUCT]; the page still
  adds the objects of one type up in health units.
- `damage_taken` of a sortie (list column, status "damaged", achievements) = the damage of the **last** leg at the end, 1 when destroyed; a repaired
  aircraft that flew on undamaged is "unharmed". `pilot_damage` is unchanged (the pilot is not repaired, summed and capped at 1).
- **Landing damage** (maintainer 2026-10-05: "keep the medal in that scenario"): `landing_damage` of a sortie = the most damage the aircraft carried
  **into a landing**: the leg that ends at each repairing landing (counted up to that tick) and, when the sortie ends in a landing (`outcome = landed`),
  the damage it ends with (whatever the outcome otherwise: a repaired landing counts although the sortie is shot down later). A landing made damaged therefore still counts for the damaged-landing medal and the "limped home" / "battered victor"
  quips although a repair and more flying follow and `damage_taken` reads 0. Without `resupply_allowed` there is no repair, so it equals `damage_taken` of a
  landed sortie (0 for the others). It is a fraction (not a bool) because the medal and the quips keep their 50% "badly damaged" threshold.
- Timeline: a `repaired` row ("Repaired after landing") at the landing tick when the leg that ends there had counted damage and a takeoff follows.
  Hit rows are per burst, capped at 100% each, and not cumulative, so they need no reset; they are not capped by the leg's remaining health.
- Stored per sortie (`damage_taken`, `landing_damage`, `damage_breakdown`, `timeline`): existing databases need `il2ks reprocess --all` (pre-release: just run it).

### Timeline hits (2026-10-04, `core/replay/hits.py`) `[DECIDED]` (maintainer, 2026-10-04, OQ-108: 0.2% burst threshold, scenery excluded)
The significant damage a sortie gave and took, as timeline rows (maintainer: a damage % column, significant hits as rows, ammo matched to the nearest
hit). Input: every damage line (AType 2) that touched a player sortie, each already labelled with the ammo of the **closest hit** (the ammo
attribution rule, `ammo_window_s` 1 s).
- **Burst**: the lines of one direction (given or taken), one counterpart sortie and **one damaged object** form a burst while each is within `hit_burst_gap_s` (3 s) of the one
  before, and a burst lasts at most `hit_burst_max_s` (15 s). A burst becomes one row at its first line's time.
- **Significant** = the burst's summed damage is at least `hit_min_damage` (0.002 of an object, **0.2%**; the maintainer suggested "e.g. over
  0.1%"). Static scenery (class `static`: fences, tents, stacks) as a target never gives a row: strafing an airfield makes thousands of tiny lines
  (30,000 rows over 1,200 sorties at 0.5%). At most 150 rows per sortie, the heaviest kept (the busiest of 1,182 measured sorties had 77; re-measured 2026-10-04 after the aircraft / crew split, uncapped, over all 15,349 sorties of the 210 archived missions: the busiest has 88, then 79 and 72, none above 150, so the cap stays).
- **Ammo of a row** = the label with the most damage among its lines (the earlier wins a tie); a line with no hit in the window has none and does not
  vote, a row where no line has one shows no ammo. So the rows agree with the ammo breakdown, which tallies the same labels. Gun ammo, ordnance
  (bombs, rockets) or other named ammo (flares).
- Row fields: `damage` (summed DMG fraction), `lines`, `ammo`, `ammo_kind` (doc 14). The page shows a signed damage % column (+ given, − taken).
  Applies on `il2ks reprocess` (older sorties have no hit rows).
- **Aircraft and crew are separate rows** (2026-10-04, fixing "+200%" rows where the damage to an aircraft and to its pilot were summed):
  every bot (pilot, gunners, AI pilots) counts as crew and its row reads "Pilot / crew"; a row's damage is capped at 100% when built,
  and the page caps old stored rows too. Existing databases need `il2ks reprocess --all` for the new rows. Defaults applied, OQ-115.
- "Took off", takeoffs and flight time all stop at the aircraft's loss, so they can't disagree.
- `takeoff` time of an air start = the spawn time (`takeoffs` counts real AType 5 only). `flight_time_s` = sum of airborne intervals. Both stop at
  the aircraft's loss: logs write a "landing" for a falling wreck.

## Ammo and resupply

- v1 stores per ammo type: loaded (AType 10), left (AType 4), used (loaded − left, or unknown, see below) and hits. The damage-per-ammo attribution of FR-WEB-18 is it1.x.
- **Resupply** (FR-ING-24): a player can land, rearm and take off again in one sortie, so "loaded − left" undercounts what was fired, and
  AType 24 gun bursts carry no round count. The log has **no resupply event** (doc 12), so it's inferred `[PROPOSED]`: with
  `replay.resupply_allowed = true` (default; most servers allow it), a landing followed by another takeoff in the same sortie marks the sortie
  `resupplied`, and "ammo used" is unknown for it, bombs and rockets with no release event aside (below; hits, releases and rocket salvos are still exact). With `false`, "loaded − left" is used.
  "Used" is also unknown for bombs when "left" exceeds "loaded" (IL-10 bomblet payloads count stations when loaded and bomblets when left).
  About 2% of sorties take off more than once. The same toggle decides the **damage repair** at such a landing (see "Damage per flight leg").
- **Ammo left after a loss** `[PROPOSED]` (2026-10-03, extended 2026-10-04): when the sortie ended more than `ammo_left_after_loss_s` (1 s) after its
  aircraft was destroyed (the pilot bailed out, climbed out or disconnected later), AType 4's "left" is unreliable (unfired stores read as zero in
  20-60% of such cases, and in all 107 checked bailouts and ground exits with unreleased stores). The sortie is flagged `left_after_loss`, "left" is
  shown as a dash and "used" is no longer computed as loaded - left (2,807 sample sorties). When the pilot died with the aircraft (AType 4 within
  1 s), "left" is right about 90% of the time and is used.
- **Used where "left" cannot be trusted** (after a loss, resupplied, no AType 4, or bombs with more left than loaded), for **bombs and rockets**
  (`ingest/persist.py::_ammo_used`): AType 25 (store) and AType 26 (rocket salvo) events are release *commands*, not counts (one event can drop a pair
  of bombs, a rocket event is a salvo), so they cannot give the number used. But **no release event in the whole sortie means none was used**: used = 0.
  One or more releases leave "used" unknown but store an estimate, `ammo.used_estimate` (maintainer, OQ-101: bombs and rockets only, the kinds that
  were released; it equals "all loaded" and matched the trusted record in 92% of bomb and 87% of rocket sorties; the page shows it as "~N" with a
  tooltip). **Gun ammo** (bullets, shells) stays unknown in these cases, with no estimate. Where "left" is trusted it is kept even if it disagrees with the releases. The counts are
  stored as `ammo.releases` (`stores`, `rocket_salvos`) and `ammo.left_after_loss`; the sortie page words it "the ammunition left was recorded after
  the aircraft was lost" (the game writes the record when the sortie ends).

## Mission end (as built, 2026-10-03)

The maintainer's rule: a sortie the mission end cut off reports **what state it was in**: outcome `airborne` (1,235 sample sorties),
`landed` (36) or `ditched` (6) by the usual landing rule, or `not_taken_off`; pilot fate `in_aircraft`; flag `ended_by_mission_end`;
the timeline's `sortie_end` says "mission end". A loss before the mission end is still `shot_down` / `crashed`. Forced gunner sorties
take the state of their aircraft. Existing databases: migration 0011 maps the old values conservatively (old outcome `mission_ended`
→ `airborne` when the counts show the aircraft was in the air, else `unknown`); `il2ks reprocess --all` gives the exact values.
Destruction before a disconnect (OQ-36): 10 sample sorties changed (4 shot down, 6 crashed; 10 more deaths and losses), nothing else.
Since 2026-11-30 such a loss is a death only when the aircraft was still in the air at the exit ("Loss, death and cause").

## PvE breakdown (FR-WEB-21, as built 2026-10-03)

- Every lost sortie gets one **loss class**, from the existing verdict (never re-derived): `loss_cause = self` → `environment` (crash,
  terrain, structural failure, own error, an abandoned aircraft nobody hit; pages label it "No attacker"); `attacker` → the class of the
  credited killer (or of the party with the most hits when credit named nobody: 45 of 5,842 losses), checked in this order: `friendly`
  (same non-zero coalition, player or AI), `player`, `ai_aircraft` (AI fighter / attacker), `ai_gunner` (AI bomber / transport: their only
  weapons are defensive guns, and the log credits turret fire to the aircraft, so this goes by aircraft type), `aaa` (incl. flak cars),
  `ground` (tanks, vehicles, ships, statics), else `unknown`.
- Counters `deaths_by_<class>` and `planes_lost_by_<class>` (sum to `deaths` / `planes_lost` by construction), and air kills split into
  `kills_air_pvp` + `kills_air_ai` (= `kills_air`).
- Samples (4,385 deaths): no attacker 54.5%, player 33.6%, AAA 8.9%, ground 1.7%, friendly 1.0%, AI gunners 0.3%, AI fighters 0 (the
  samples have no AI fighters). AAA causes 21% of F-51D and 19% of IL-10 deaths but 5% of MiG-15bis deaths. 93% of air kills are PvP.

## Combat role, time on target and ratings

Inputs for the later air and ground scores (FR-WEB-7, 19, 20), computed at ingest from iteration 1 so the pages need no reprocess. Decided by the
maintainer on 2026-10-03 (OQ-27, 28, 29); thresholds are config values and first guesses.

**Combat role** (`attack.combat_role`), pilot sorties only (gunners: none):
- `attack` if the aircraft spawned with bombs or rockets (AType 10 ammo counts; napalm tanks count as bombs, Tiny Tims as rockets), or its
  catalog class is `attacker` (IL-10). Otherwise `air_superiority`; drop tanks carry no ammo count, so a guns + tanks loadout stays air
  superiority. A sortie that never took off still has a role.
- The ammo counts are used, not the payload name: they exist for every spawn (also a payload missing from the CSV) and agree with the payload
  names on every sample spawn.
- Samples: F-51D 70% attack, F-80C 87%, F-84E 94%, IL-10 100%, F-86A-5 36%, MiG-15bis 19%, La-11 and Yak-9P 0%.

**Time on target** (`attack.time_on_target_s`), attack sorties only (others: none; no qualifying release: 0):
```
release      = AType 25 (store) or AType 26 (rocket salvo) by the sortie's aircraft, from spawn to the sortie end or the aircraft's loss
qualifying   = an enemy ground object lies within tot_target_radius_m (3 km), horizontally (x, z; altitude y ignored)
               enemy:  coalition non-zero and not the sortie's
               ground: class tank, vehicle, aaa, ship or static
               position: its last logged one at or before the release (AType 12 spawn, AType 2/3 lines naming it as the target)
               it must exist and not be destroyed yet at the release
attacks      = qualifying releases sorted by time; a gap > tot_pass_gap_s (300 s) starts a new attack
one attack   = from (first release − tot_lead_in_s (60 s)) to (last release + tot_trail_s (60 s)); the run-in never starts before the
               takeoff of that flight (a resupplied sortie's later takeoff counts) or before the previous attack's last release; the
               trail never runs past the end of that flight (the sortie end, the aircraft's loss or its landing, whichever is first)
               nor past the next attack's start (no double counting)
time on target = sum over attacks
```
- A release far from every enemy ground object (a jettison when intercepted) counts for nothing, as the maintainer asked. A single qualifying
  release is worth 120 s (60 s run-in + 60 s trail). Maintainer, 2026-10-05: one minute after the last release counts too (`tot_trail_s`,
  a replay rule next to `tot_lead_in_s`, so it is in `il2ks.toml` and on the admin Rules page).
- Known noise `[PROPOSED]` (accepted for now): the log can't tell a drop tank from a bomb, so a drop tank released near an enemy object counts;
  the release position is the carrier's, not the impact point (a jet releasing high can hit 1–2 km ahead, so 3 km is generous for jets);
  vehicles that moved without being hit are taken at their last logged position.
- Samples (210 missions, 6195 attack sorties that flew): 37.5% have 0 (shot down or turned back before attacking, or released nowhere near a
  target); the zero share and the 64% of releases that qualify do not change with the trail. Of the nonzero ones, measured 2026-10-05 without
  the trail → with it: median 120 s → 175 s, top 10% ≥ 300 s → ≥ 363 s, max 18 min → 21.5 min, total 165 h → 225 h (+36%), share of the
  flight time 10.7% → 14.6%. Cost: about 2 ms per mission.
- Attack proficiency (ground score per hour on target; the name the UI uses, maintainer 2026-10-05) and tank busting divide by time on target, so their rates go down a little (the same kills and points over about a
  third more hours on target). Stored sorties get the new time after `il2ks reprocess --all`.

**Interception and tank busting** (2026-10-04, maintainer: two skill boards as visible as Elo and ground per hour; definitions `[DECIDED]`,
OQ-102, OQ-103). Both are per-hour rates of stored counters, computed at read time; the counters are sums over a pilot's sorties.
- **Interception** = kills of bombers, attackers and transports **per hour of air superiority flight**. A kill counts when it is a credited air kill (not an
  assist, not friendly; PvP or AI) whose victim is an **interception victim** (`attack.is_interception_victim`): an AI aircraft of catalog class
  `bomber`, `attacker` or `transport` (maintainer, OQ-102: **transports count too**), or a player sortie with the combat role `attack` (a fighter
  carrying bombs or rockets). AI and player victims both count; only credited kills count (no assists, no friendly fire).
  `PlayerSortie.kills_air_intercept` is a part of `kills_air`. The counters `kills_intercept` (the kills made **in air superiority sorties**),
  `flight_time_air_s` and `air_superiority_sorties` sum the pilot's air superiority sorties; an attacker shooting a bomber from an attack sortie does
  not count. Board minimum: `[score] min_air_superiority_sorties` (5) and `min_air_superiority_minutes` (60).
- **Tank busting** = **tanks destroyed in attack sorties per hour on target** (`kills_tank_attack` / `time_on_target_s`). A tank is a ground kill of
  category `tank` (static or moving); only attack sorties count (maintainer, OQ-103, as built). Board minimum: the ground-per-hour minimums (`min_attack_sorties` 5, `min_time_on_target_minutes` 10).

**Air-to-air Elo** (`core/ratings/elo.py`, computed in `ingest/ratings.py` **per tour**, doc 14; "a new tour is a clean slate", maintainer 2026-10-05, OQ-128):
- A **game** = one PvP kill credit (not an assist, not friendly) where killer and victim are both pilot sorties with role `air_superiority`.
  Kills by AI, AA or the environment have no `Kill` row and never count. A player killing their own other sortie is ignored. So a fighter carrying bombs or rockets (an `attack`
  sortie) gives no game for its killer, and a pilot with 5+ air kills can have no Elo. The list column shows Elo from 1 game while the profile tile asks for `min_elo_games`. Both are
  intended (maintainer 2026-11-02, OQ-146). Planned exception: a fighter-type attack sortie that stayed around after its attack (next item).
- **Post-attack air-to-air** `[PROPOSED]`, not built (maintainer's idea and model of the two bomber cases, 2026-12-13; the rule's details
  `[PROPOSED]`; the threshold OQ-160). An `attack` sortie of a **fighter** type that dropped its ordnance and then **stayed around** plays Elo
  games from then on, as if it were an air superiority sortie. Fighter type = catalog class `fighter` (today F-80C, F-84E, F-51D, F-86A,
  MiG-15bis); never the IL-10 (`attacker`), never a type the catalog doesn't know (`unknown`: it could be a dedicated attacker). Why: some pilots
  bomb first and then fight; in the Combat Box sample 76% of the air kills of attack sorties came after their last release. Only the Elo games
  change (pilot, per-type and aircraft type Elo); the sortie's role, its counters, interception and the matchups stay as they are.
  ```
  phase(sortie, kill tick t)          a game needs FIGHTER on both sides
    role air_superiority                             -> FIGHTER
    type not a known fighter                         -> BOMBER
    no bomb or rocket release (drop tanks excluded)  -> BOMBER
    A = the sortie's LAST ground attack: its last release (AType 25/26 with a release_key, i.e. not a drop tank) or its
        last damage line on an enemy ground object (AType 2, the aircraft as attacker); tick and position
    t <= A                                           -> BOMBER   (the fight came before or during the attack)
    E = the sortie's first air contact after A, at or before t: an AType 2 line between it and an enemy aircraft,
        either direction; tick and position
    no E                                             -> BOMBER
    progress = max over friendly airfields f of (dist(A, f) - dist(E, f))     km, toward ANY friendly field
    expected = progress / v(type) + (overhead(type) if E is within post_attack_pattern_km of a friendly airfield)
    extra    = (E - A) - expected                                              minutes
    extra >= post_attack_extra_min                   -> FIGHTER  (stayed around)
    otherwise                                        -> BOMBER   (bounced at the target, or intercepted flying home)
  ```
  - **The two cases it keeps out** (maintainer's model): (1) bounced at the target: the bombs go because enemy fighters (or AA) arrive, or just
    before they do, and the pilot goes down soon and near the drop point, or wins; (2) intercepted on the flight home, won or lost. Both have
    little extra time. The phase is fixed at the engagement's start E, before anyone knows the outcome; neither the outcome nor who hit first
    matters, so a pilot can't keep the wins and drop the losses.
  - **Rejected on the sample**: every sortie after its last release (+1,157 games, 65% of the new victims were bombers flying home that never
    fired); counting it once the pilot lands a hit on an enemy aircraft, or unless the enemy hit first (gameable: take a fighter with bombs, drop
    them when a fight starts, and a loss without a hit still reads as a bomber; maintainer, 2026-12-13); a fixed time after the drop (20 minutes
    keeps 7% of the post-drop kills and still rates bombers flying home in 26% of them; every cut trades one error for the other); the homeward
    direction from the sparse positions alone, measured at the kill (fights and egress look alike: most interceptions happen on the way home).
  - **Positions**: A is the carrier's own position (a release) or its target's, within gun range (ground damage); E is the aircraft's own
    position (damage taken) or its target's, within gun range (damage given). No track is needed (there is none, doc 12): both points are always logged.
  - **Home**: jets land at the airfield nearest their attack only 60–75% of the time, and at the nearest airfield their own type flies from
    63–77% (IL-10 and F-51D: 92%). So the destination is not guessed: progress counts toward whichever friendly airfield (AType 9, or where
    friendly aircraft took off or landed in the mission) the pilot got closer to, the benefit of the doubt.
  - **Home model** (`v`, `overhead`): fitted per type on flights home without air contact (last ground attack → first landing), a median quantile
    fit of minutes = overhead + km / v against the airfield actually landed at. Combat Box sample: F-80C 164 m/s + 2.2 min, F-84E 179 + 1.8,
    F-51D 116 + 1.9, F-86A 246 + 4.0, MiG-15bis 160 + 1.6 (IL-10 108 + 1.2). Time grows linearly with distance above 20 km for every type.
    Shipped in the catalog, blank for a type without data (doc 14 "Catalog"): the propulsion default then (jet 160 m/s + 2 min, prop 110 + 2),
    no propulsion → the prop default. A guess that is too slow errs toward BOMBER (fewer games), never toward rating a pilot flying home.
  - **Threshold**: `post_attack_extra_min` = 3 minutes (OQ-160: 3 or 4), `post_attack_pattern_km` = 10. The IL-10's flights home stay within
    3.5 minutes of its median 9 times in 10, so "3–4 extra minutes" reads as "slower than 9 in 10 real flights home".
  - **Samples** (Combat Box, 210 missions, 812 games today): at 3 minutes +179 games (the fighter-bombers won 31, lost 150), 4% of IL-10
    engagements would pass (the stand-in for bombers that never meant to fight), 25% of the fighter types' post-attack engagements are rated;
    at 4 minutes +149, 3%, 21%.
  - **Expect fighter-bombers to lose rating.** Those that stayed won about 1 PvP air fight in 4 (counting every victim, rated or not). Partly
    matchups (MiG-15bis killing F-80C is 80 of 196 losses). MiG-15bis and F-86A pilots after an attack went 35:49, against 63–64% wins on their
    air superiority sorties. The difference is the jump: they were bounced (the enemy landed the first hit) in 49–65% of their fights against
    30–32% normally, at the same altitude, ammunition and AA damage; bounced or not, they then won as often as on a fighter sortie. Elo scores
    it as it scores a patrolling fighter caught by surprise.
  - **Known gaps**: a drop tank released after the attack (loadouts with tanks and bombs, 19% of attack sorties; the F-80C/F-84E tip tanks) can
    be A, and napalm fire keeps logging damage for a while after the release; both only move A later (toward BOMBER). A pilot can strafe a
    ground target just before a fight to reset A and opt out of that fight, wins included: an opt-out, not a way to keep only the wins.
  - **Where** (TECHNICAL `[PROPOSED]`): `core.replay` measures `extra` per kill and side (all game rules live there); the `Kill` row stores it
    (doc 06; null = not eligible); `ingest.rating_games` takes a kill as a game when each side is air superiority or has `extra` ≥ the threshold.
    So the threshold is a `[ratings]` key that applies with `il2ks rebuild-aggregates`; the pattern radius and the home model are replay inputs
    and need `il2ks reprocess`.
- Each player has a **prop** and a **jet** rating (pool = the propulsion of the aircraft flown in that sortie), starting at `start` (1500).
- Same pool: standard Elo. Expected E = 1 / (1 + 10^((R_loser − R_winner) / 400)); the winner gains K × (1 − E) and the loser loses the same
  (K = `k`, 32).
- **Prop meets jet: the jet handicap** `[DECIDED]` (maintainer, 2026-12-05; the value 150 `[DECIDED]` as the default, the method of fitting
  it `[PROPOSED]`). The jet counts as `[ratings] jet_handicap` (H = 150) points stronger: E_prop = 1 / (1 + 10^((R_jet + H − R_prop) / 400)),
  from the prop pilot's prop rating and the jet pilot's jet rating. Otherwise standard Elo: **both sides always move and both count a game**
  (maintainer: jet Elo rises on prop kills and falls on deaths to props, prop Elo rises on jet kills and falls on deaths to jets).
  - **Prop kills jet** (an upset): the prop rating gains K × (1 − E_prop), the jet rating loses the same. Between equals: ±22.5.
  - **Jet kills prop** (expected): the jet rating gains K × E_prop, the prop rating loses the same. Between equals: ±9.5.
  - Before 2026-12-05: a jet killing a prop changed nothing and counted no game; a prop killing a jet moved both by K × 2 (`cross_pool_weight`)
    × (1 − E) without a handicap. That gave a prop pilot +29 per jet kill on average and nothing to lose against jets.
  - **Fit** (2026-12-04, Combat Box September sample: 210 missions, 814 games, 115 prop-vs-jet kills, props won 36 = 31%): replaying the
    tour with H from 0 to 500, the predicted prop win probability before each prop-vs-jet kill scored against who actually won (mean log
    loss): best at 135 (0.597; 0.660 at H = 0, 0.608 at 200), 155 with Yalu Express's 25 missions added (19 more such kills, too few alone).
    The 95% range of the 31% alone is H ≈ 70..210. The data cannot tell "props are worse aircraft" from "prop pilots are better": both look
    the same, so a maintainer who believes the skilled pilots fly props leans to the upper side; 150 is the default. With 150 the prop
    regulars (≥ 5 games) average 1530 (1545 before, 23 pilots instead of 20), the jet regulars 1526 (1521, 67 pilots instead of 62), the
    largest single change in the sample is 25 points.
  - The per-type pilot ratings and the **aircraft type Elo** follow the same rule (maintainer, 2026-12-05: `cross_pool_weight` is gone).
- Games are replayed in time order (mission start, then kill time), so the result doesn't depend on import order.
- **Per tour, reset at every tour** (maintainer 2026-10-05; the first design replayed all missions in one go): every tour is replayed on its own
  from `start`, nothing is carried over from the tour before and there are no checkpoints. The games of a tour are the kills of its missions
  (`Mission.tour`); a mission without a tour has no games until the next rebuild gives it one. The tour's rating is its **final** rating (not the
  in-tour peak; OQ-128, default, the maintainer may change it): stored per pool on `PlayerTourPool` (`elo`, `elo_games`) and per type on
  `PlayerTourAircraft`. A late import into an old tour changes only that tour (and the all-time maxima).
- **All time = the best tour with enough games** (maintainer; the minimum rule is a PRODUCT default of 2026-10-05, `[PROPOSED]`, the maintainer may change it): `Player.elo_prop` / `elo_jet` and `PlayerAircraft.elo` are the **highest final rating among the tours in which the pilot (in that pool, or in that type) had at least `[score] min_elo_games` rated games** (`RatingRules.min_games`, filled from the board minimum; `best_of_tours`); only when no tour reaches the minimum, the highest of the tours with any game (the pilot then has no standing on the all-time board unless his summed games reach the minimum). Why: a pilot who wins his only game in a new month has 1516 after it, which topped the all-time board over a season of games. Changing `min_elo_games` is a `rescore`-kind admin setting (FR-ADM-7): it is *pending* until the next rebuild (`watch` or `rebuild-aggregates`), which moves the stored all-time Elo, the Elo boards' minimum and the Elo marks together; none of them changes before. A database that stored the old "best of any tour" rating gets one marker-gated recompute (`elo_min_games`) folded into the single upgrade rebuild. Before the rule, all time was the **highest final rating of any tour**;
  their `*_games` are the games **summed over all tours** `[PROPOSED]` (the sample size the minimum-games rules and the "encounters" columns
  read; the rating shown is that of one tour, the encounters those of all, so a pilot with three tours of 3 games each has 9 encounters and no
  rating above the 5-game minimum in any single tour, by design: the tour boards have their own minimum). Tour boards show the tour's rows.
- **`PlayerSortie.elo_peak`** (the "Top Rated" medal, doc 17) is the highest rating held after a win in the sortie, taken from the sortie's own tour
  replay, so the medal's all-time value is the best in-tour peak and never drops `[PROPOSED]`; it is recomputed per tour, with that tour's medals.
- Every game is zero-sum, but points move between the pools: a prop kill of a jet moves points into the prop pool, a jet kill of a prop
  back into the jet pool. With the handicap the two roughly cancel (Combat Box sample: prop players average 1500.5, jet players 1499.7).
  Before it (double K, jet kills of props counted nothing) 36 games moved ~1,050 points into the prop pool (prop players +7, jet −3.5).
- Samples: 807 games (164 prop-prop, 528 jet-jet, 36 prop-kills-jet, 79 jet-kills-prop, which changed nothing before 2026-12-05) out of 2,327 kill credits
  (attack sorties don't play). 150 prop and 298 jet players rated; 5 and 26 with ≥ 10 games. Ratings span 1,377–1,806; the biggest single
  change is 37 points.
- **Per-type Elo** (OQ-49, built 2026-10-04, `[PROPOSED]`): the same games and the same replay also give a rating per (player, aircraft type),
  stored on `PlayerAircraft` (`elo`, `elo_games`). Each starts at `[ratings] start`; the opponent's rating is their rating in the type they flew
  in that game. The pool rules apply, with the jet handicap (2026-12-05). A type's top pilots are ranked by it (FR-WEB-8). Per tour like the pool
  ratings (`PlayerTourAircraft`); all time = the best rating among the tours with at least `min_elo_games` games in the type (any tour when none reaches it), games summed.
- **Aircraft type Elo** (maintainer, 2026-10-05; `[DECIDED]` the idea, `[PROPOSED]` the details): a rating per aircraft TYPE, not per pilot. Every
  game of the pilot Elo (a credited PvP air kill between two air superiority pilot sorties, doc 13 above; attack sorties never play) is also a game
  that the killer's type wins against the victim's type, whoever flew them. **PRODUCT `[PROPOSED]`**: both sorties must be air superiority (the
  intercept filter of the matchups), and the pilots' pool rules apply, the jet handicap included (maintainer, 2026-12-05; before, a jet type beating a
  prop type changed nothing and a prop type's kill of a jet type counted `cross_pool_weight` = 2 times). A kill between two aircraft of one type is no game. Same start rating and K as the pilot Elo (`[ratings]
  start`, `k`; **TECHNICAL**: one set of numbers to tune). Per tour from a clean slate, replayed in the pilot Elo's order (mission start, kill
  time, row id), the tour's final rating stored on that tour's `TourAircraftStats` rows (role `all` and `air_superiority`, no mod pattern: `elo`,
  `elo_games` = the games of both sides). All time (`AircraftStats`, and the null-tour `air_superiority` row) = the best final rating among the tours with at least
  `RatingRules.type_min_games` games, any tour when none reaches it, games summed. **PRODUCT `[PROPOSED]`**: the minimum is `min_elo_games` x 10 (default 50): a
  type collects the games of all its pilots, so the pilots' minimum of 5 would let a few kills set a type's rating. Shown as a sortable "Elo" column
  (a default column) of the aircraft list and a tile of the aircraft page; a type with no game shows a dash. The sortable column is the view: no
  separate board. Code: `core.ratings.elo.compute_type_ratings`, `ingest.aircraft_stats` (`_store_type_elo`, `_rollup_type_elo`), the games from `ingest.rating_games`.
- The loadouts' and weapon-mod sets' **average pilot Elo** (`elo_avg`, aircraft page) exists all time only (their rows have no tour); it uses the
  all-time Elo above (per-type where the pilot has games in the type, else the pool's). `[PROPOSED]` Per-tour rows of those tables would use the
  tour's Elo the same way.

## Score (as built, 2026-10-04)

Pure function `score_sortie` in `core/ratings/score.py`, per pilot sortie (gunners 0); stored as `PlayerSortie.air_points` / `ground_points`
and summed into `score_air` / `score_ground` / `score_ground_attack` (doc 06). Everything comes from stored sortie columns, the `[score]`
section and the admin's flight-time option, so a changed rule applies with `il2ks rebuild-aggregates`, no reprocess. Air and ground score are never combined (OQ-62).
- **Points**: per air kill (PvP aircraft more than an AI one), per assist, and one value per ground-kill category (fences worth very little).
- **Outcome penalties are percentages** (`[score] penalty_*_pct`, in percent, clamped 0..100; the old flat keys `penalty_death` / `penalty_plane_lost` / `penalty_capture` are gone; maintainer, OQ-100): **death 80%,
  capture 50%, aircraft lost without death or capture 20%**. The percentage comes off **both** the air and the ground score, only from a
  positive score (never below 0), and when several apply the **largest** one counts (OQ-67, decided with these defaults).
  Maintainer, 2026-10-05: percentage outcome penalties never improve a negative score: a negative score is left as is. This holds because the
  percentage is taken from the kill points (never negative) **before** the flat penalties come off; regression tests in `tests/unit/ratings/test_score.py`.
- **Flight-time points (optional; maintainer request 2026-10-05)**: so that an intercept sortie where nothing happens (or where the pilot
  deterred bombers by being there) still earns something. **Off by default**; a site admin switches it on and sets the rate on the admin
  page `/admin/score/` (stored in `SiteSettings.score_flight`, not in `[score]`: the other values stay config-file only). Rule: every **pilot**
  sortie gets `rate x hours in the air` (`PlayerSortie.flight_time_s`: airborne time, taxiing excluded) added to its **air score**, whatever its
  combat role `[PROPOSED]` (simple; an attack sortie gets the points in its air score too, a gunner sortie nothing). They are kill-like points:
  the outcome percentage (death 80% ...) comes off them together with the kill points, then the flat penalties are subtracted (so the order
  and the "an outcome penalty never improves a negative score" rule above hold). Defaults `[PROPOSED]`: **1 point per hour**, below one AI air
  kill (2), the allowed range 0..100. Applying a change: the admin's choice is the **wanted** setting, saved at once; the stored sortie scores
  follow the **applied** setting (`score_flight_applied`): `watch` re-scores every sortie and rebuilds level 2 on its next tick under the writer
  lock (`ingest.score_apply.rescore_with_wanted`), or any `il2ks rebuild-aggregates` does it. Missions ingested meanwhile use the applied setting,
  so incremental == rebuild. The air score column hint says "plus flight-time points if the server enables them".
- **Flat penalties** come off afterwards, from the score of the sortie's combat role (attack: ground score; otherwise air score): a suspected
  early bailout (5), each friendly air kill (3) and each friendly ground kill (1; maintainer 2026-11-03, OQ-148), up to 5 friendly kills per sortie, the air kills first. A sortie with a flat penalty and no kills can be negative.
- **Leaderboard minimums** (`[score] min_sorties` 5, `min_elo_games` 5, `min_attack_sorties` 5, `min_time_on_target_minutes` 10,
  `min_air_superiority_sorties` 5, `min_air_superiority_minutes` 60) apply at read time. Old flat penalty keys warn at load (FR-OPS-2).

### Stat marks (FR-WEB-22, `core/stat_marks.py`, as built 2026-10-04)
A mark says where a figure stands among the pilots, by the percentiles stored in `StatThreshold` (strictly above p99 = "Top 1%", above p95 = "Top 5%", above p90 = "Top 10%", above p75 = "Top
25%": the best tier a value reaches, 2026-10-05; low values never marked; no distribution under 20 pilots). Which pilots form a metric's population follows the board the figure sits next to:
the ratios and the air and ground scores need `[marks] min_sorties` (20) sorties; **Elo jet / Elo prop** need `min_elo_games` rated games in that pool
(all time: the best-tour ratings of `Player`; in a tour: that tour's final ratings from `PlayerTourPool`, against that tour's population, OQ-128); **ground score per hour and tanks per hour** need
`min_time_on_target_s` on target; **interception per hour** needs `min_air_superiority_s` of air superiority flight. `StatThreshold.min_sorties`
stores that minimum in the metric's own unit (sorties, games, seconds).

**Sortie marks** (the sortie page, 2026-10-05): the air kills and the ground kills of one sortie against the population of **counted pilot sorties**
(`SortieThreshold`: p10..p99 plus the histogram value -> sorties, one row per tour and metric, and one for all time; a population under 20 sorties has
no row and no marks; such a tiny tour is also left out of the all-time sum, `[PROPOSED]`). Kill counts are small integers with most sorties at 0, so a population is stored as a histogram and the percentiles (the same type-7
interpolation as the pilots', strictly above) are computed from it exactly; **all time is the sum of the tours' histograms**, so no sortie history is
read for it (`[PROPOSED]`, TECHNICAL: it stays exact and incremental == rebuild). A mark needs a pilot sortie with a value above 0; the page shows the better
tier of the sortie's tour and of all time (the tour on a tie) and the tooltip says which. Hidden players' sorties count (FR-ADM-3), like the pilots' own populations.

## Accuracy (as built, 2026-10-04)

- **Accuracy** = gun hits per round fired. **Rounds fired** = AType 10 `BUL`+`SH` loaded − AType 4 left (`SH` is always 0 in Korea logs;
  `BUL` counts every gun round, cannon shells included). Unknown (NULL) when the sortie was **resupplied** (maintainer: only sorties
  without a resupply), has no AType 4, has an AType 4 written after the pilot left the aircraft (`PLID:0`: that line carries zeros, not
  the stores left; 2026-11-30, see below), has "left" recorded after the loss, has more left than loaded, or has more gun hits than rounds;
  always unknown for gunner sorties. AType 24 bursts carry no round count.
- **`PLID:0` end lines** (fixed 2026-11-30, `[PROPOSED]`): every AType 4 written after a bailout or a ground exit says `BUL:0 SH:0 BOMB:0 RCT:0`
  (doc 12). Read as "nothing left", it made those sorties fire their whole load: 980 sample sorties with 1.39 M rounds that were never
  fired, a third of all rounds counted. `ammo_left` is now unknown for such an end, so the sortie is in no accuracy figure, hits and rounds
  alike. Samples: overall gun accuracy 6.30% → 8.46% (10,048 → 9,068 sorties with known rounds); Yalu Express 5.34% → 6.90%.
- **Gun hits** = non-explosion `BULLET_*` / `SHELL_*` hit lines given (AType 1; `AMMO:explosion`, bombs, rockets and napalm excluded), split
  by target: **air** = any aircraft (crew and turrets folded in, AI or player), **ground** = everything else, **static scenery included**
  `[DECIDED]` (maintainer, 2026-10-04: statics are ground targets, as for ground kills). Friendly targets count.
- Fired rounds have no target, so the **air / ground split is by combat role** `[DECIDED]` (maintainer: "two different kinds of
  targets"): **air accuracy** = air hits / rounds fired over air-superiority sorties; **ground accuracy** = ground hits / rounds fired over
  attack sorties; **overall gun accuracy** = all gun hits / all rounds. Every ratio sums hits and rounds **only over sorties with known
  rounds**, so numerator and denominator come from the same sorties; level 2 stores both parts (`accuracy_rounds/hits`,
  `accuracy_air_rounds/hits`, `accuracy_ground_rounds/hits`) and the percentage is computed on read.
- Gunner fire is credited to the pilot's aircraft, so an IL-10 pilot's hits include the gunner's (≈6% of IL-10 sorties; hits > rounds
  makes the sortie unknown).
- Samples (210 missions): 66% of took-off sorties have known rounds (2,299 "left" after a loss, 1,354 no AType 4, 201 resupplied);
  overall 6.3%, air 2.8%, ground 7.0% (2.4% without statics); about half of the sorties that fired hit nothing, so accuracy is meaningful
  aggregated, not per sortie. `il2ks reprocess` gives
  the exact values.

## Rule toggles (`[rules]`, as built 2026-10-04, OQ-61)

The ram toggle (`[DECIDED]`, OQ-89) applies via `il2ks reprocess --all` (it changes kills and deaths, not only aggregates).
- **Rams** `[DECIDED]` (credit on by default, OQ-89; a ram between enemies credits **both**, OQ-90; thresholds OQ-92): the log has no collision event. A ram is two aircraft destroyed while airborne, before the first AType 7, within
  `ram_window_s` (**0.5 s**) and `ram_distance_m` (**15 m**) of each other (maintainer, OQ-92, 2026-10-04: the tighter values; the first values
  2 s / 50 m let 4 looser cases through among the 17 below), where neither has an attacker to blame and neither hit the other with
  guns. With `[rules] credit_rams = true` (default **true**, maintainer, OQ-89) each aircraft of an enemy pair is credited a kill for the other (the victim's
  loss is then `attacker` / `shot_down`, `via direct`; a ram is an ordinary kill in the statistics, OQ-90; the sortie page marks it since 2026-10-05: `Kill.is_ram` and `ram: true` on the kill and the shot-down row of the stored timeline, shown as a Ram badge in those rows and in the header badge row, with a note that detection can be wrong; `il2ks reprocess --all` fills it in for existing data, no backfill, `[DECIDED, PRODUCT]` maintainer). A collision between friends credits nobody and has no friendly-kill penalty.
  Validated on the 210 sample missions (at 2 s / 50 m): 17 rams, 13 between enemies (26 kills), 4 between friends, no false positive identified; about 35
  debris collisions correctly excluded; about 10 to 15 rams with prior third-party damage missed (damage-based credit already gives them to
  someone). Low-altitude ground crashes can't be told apart without terrain height (OQ-39). Code: `core/replay/rams.py`.
- **Parachute deaths: no toggle** (maintainer, OQ-99, 2026-10-04): the toggle `parachute_deaths` was removed; a pilot killed while parachuting is
  always a death. An `il2ks.toml` that still sets it gets a warning at load (the key is ignored).
- **Achievement facts per sortie** (OQ-105, doc 17; changing one needs a reprocess): `rams` = the air kills credited to a ram (`KillResult.ram`);
  `first_blood` = the sortie made the mission's earliest credited, non-friendly PvP air kill of a player's aircraft (`kills.first_blood_sortie`; AI victims,
  assists and gunners do not count); `multi_kill` = the most air kills within `BURST_WINDOW_S` (120 s) in the sortie, `multi_kill_ground` the same for ground kills (no fences, doc 17); `kills_jet_from_prop` = credited air kills of jets, AI jets included, from a propeller aircraft, not the pilot's own aircraft; `elo_peak` is not a replay fact but written by
  `ingest.ratings` (the highest pool Elo held after a win in the sortie).
- Product choices behind them: OQ-89, OQ-90, OQ-92, OQ-99 (all maintainer decisions).

## Side balance (`core/replay/balance.py`, as built 2026-10-07, OQ-134) `[DECIDED]` (time weighting: maintainer), details `[PROPOSED]`

How many pilots flew for each side, and who flew for the side that had fewer. The original `il2_stats` has no time weighting: it
flags a player's coalition preference (`coal_pref`, more than 60% of the sorties on one side) and counts active pilots per side. The time
weighting is the maintainer's refinement; the per-side sortie counters are borrowed from it.

- **Strength** of a side at a tick = the number of **open pilot sorties** of that side (spawn to the sortie's end). Gunners add nobody. The side comes
  from the sortie's country (`side_of_country`: 5xx REDFOR, 6xx BLUFOR); a country that is neither counts for neither side.
- **Per mission** (`Mission.redfor_players` / `blufor_players`): the average strength per side over `[0, mission end]`, rounded to one decimal.
- **Per sortie** (`PlayerSortie.underdog`): the pilot is the underdog when, averaged over **the pilot's own spawn-to-end time**, the pilot's side
  had strictly fewer pilots than the other side. Equal is not underdog. A sortie of zero length compares the two strengths at its spawn tick. A gunner's
  sortie takes its pilot's flag. A pilot who joins the smaller side and stays while it fills up is weighted by how long it was actually smaller.
- All arithmetic is on integer ticks (exact areas under a step function), so two equal averages compare equal.
- **Counters** (doc 06): `sorties_redfor`, `sorties_blufor`, `sorties_underdog` on every level-2 table, rolled up like every counter (all time = sum
  of the tours). Pages: doc 16 "Side balance".
- **Upgrade**: sorties and missions ingested before 0.2.0 need `il2ks reprocess --all` (underdog flags, mission averages); the counters come with the
  rebuild that the reprocess runs.
- **Sanity check** on 14 sample missions: an outnumbered side has nearly all its sorties flagged, balanced missions split both ways, and 33% of all
  sorties are underdog sorties.

## Ironman streaks and the three tracks (`core/streaks.py`, FR-WEB-25, maintainer 2026-10-05)

A **streak** is a run of a pilot's consecutive sorties without a death or capture, applied to the pilot (not gunner) sorties of one tour in
chronological order (spawn time, then id; a streak never crosses a tour boundary, doc 14 "per-tour refresh"):

- a sortie with `is_death` or `is_captured` is **broken**: it ends the run and is not part of any run;
- a sortie that never took off (`outcome = not_taken_off`) and was not broken is **neutral**: it neither extends nor ends a run;
- every other sortie is **survived** and extends the run (a lost aircraft with a living pilot, a disconnect, a mission-end cut-off included).

**Two tracks** (maintainer, 2026-10-05: "losing a ground attacker would not reset your current air ironman life, to encourage air pilots to
ground pound from time to time without worrying about their streaks") `[DECIDED]`: every pilot has an **air** run and a **ground** run. A sortie
belongs to the track of its `combat_role`: an **attack** sortie to the ground track, every other sortie (air superiority) to the air track. The rule above runs on
each track's sorties alone: a death, capture or fatal loss in an attack sortie ends only the ground run, one in an air superiority sortie only
the air run, and a sortie of the other track neither extends nor breaks a run. The air track counts **air kills**, sorties and flight time, the
ground track **ground kills**, sorties and flight time (each stored streak carries both kill counts; the "kills" criterion of a track is its own).

**Third track, "all"** (maintainer, 2026-10-05: "add another one for ironman without a filter. So both attack and interceptor sorties count into
this one") `[DECIDED]`: every counted pilot sortie (air superiority, attack, no combat role) belongs to it, and **any** death or capture ends it. It
counts sorties, air kills, ground kills and flight time, and has the same rows as the other two (per-tour and all-time best, current run, run
history, clean slate per tour, all time = max over the tours, incremental == rebuild). Its "kills" criterion (the best-by-kills streak, kind `kills`)
is **air kills plus ground kills** `[PROPOSED]`. The medals still read the two role tracks (`survivor` the better of air and ground, as before).

- **PRODUCT** A sortie with **no combat role** (unknown role: sorties stored before the role existed) counts for the **air** track, as the whole
  streak did before the split. Gunners are not pilot sorties and count nowhere.
- **PRODUCT** Tanks are not a separate counter in a streak: the ground track's kills are all ground kills (the tank board has the tank figures).
- Best streaks per track: by sorties (ties: more of the track's kills, more flight time, the earlier run), by the track's kills (ties: more
  sorties, more flight time, the earlier) and by flight time (ties: more sorties, more of the track's kills, the earlier). A kills row exists only
  when the best such run has at least one kill of that kind. The current streak of a track is the run after its last broken sortie; the all-time rows
  are rolled up from the tour rows (best = max over the tours, runs = union), the current one is the run in the newest tour.
- The history lists the runs of at least `MIN_LISTED_RUN` (2) survived sorties of one track (`?track=all|air|ground`, default all, OQ-82).
- **Upgrade**: migration `0101_streak_all_track` allows `track = all` and `kind = kills`.
- **Achievements** (doc 17): `life_kills` (Charmed Life) is the **air** life: air kills of the air-track sorties since the last air-track death
  or capture (attack sorties neither add to it nor end it) `[PROPOSED]`; `survivor` (Ironman medal) reads the **better of the two tracks'** survived
  runs `[PROPOSED]`; `landing_streak` stays a landing skill over every sortie (it is not an ironman run).
- Pages: a player's profile block and best-streaks page show all three tracks (all first); the history has a track switch (All / Air / Ground);
  the **ironman boards** of the leaderboards (`/leaderboards/ironman-all/` titled "Ironman", `/leaderboards/ironman-air/` "Ironman (air)" and
  `/leaderboards/ironman-ground/` "Ironman (ground)", in a tab group of their own called Ironman so the switcher keeps wrapping tidily, tour-aware
  like the other boards, the running streaks below them) replace the old `/streaks/` list and the `/leaderboards/ironman/` alias (both redirect to
  the all board). **Fixed columns** (maintainer, 2026-10-05: "Remove extra columns from the ironman leaderboard view ... always show player,
  sorties in a row, air kills, and ground kills"): rank, player, sorties in a row, air kills, ground kills, sortable by those three (default
  sorties), the same four in the running-streaks table; no Extra columns control, no Since / Until / flight time columns on the boards (the history
  and best-streaks pages keep their dates and flight time). The air board's help says that **every sortie that is not an attack sortie** counts (a
  sortie with no combat role is an air sortie);
  the player list's last two default columns are the best air run by air kills and the best ground run by ground kills (`Player.streak_kills_air` /
  `streak_kills_ground`, copied from the all-time best rows by `rollup_streaks`).
