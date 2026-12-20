# 11 — Open Questions

Only **unanswered** questions live here, ordered by how much each one blocks or shapes the design.
When a question is answered, write the answer into the relevant doc (requirement, decision, or format doc) and
**delete it from this file**. If it's partly answered, cut it down to the part that's still open.
IDs are never reused or renumbered, so gaps are expected. **Answer by ID.**
Answered IDs are not kept here: grep the ID in the spec docs (OQ-38..66 are summarised in [02](02_functional_requirements.md) "Maintainer decisions", OQ-68..78, OQ-79..113, OQ-114..123, OQ-124..132, OQ-133..135, OQ-144..146 and OQ-142..155 right after it, each with the doc that holds the rule).


## Needs outside input

**OQ-39 Terrain height for the bailout "> 30 m above ground" test** (owner: maintainer, will try to get heightmaps)
Rufus's rule checks the pilot's teardown height against a heightmap; il2ks has no terrain data for the Korea maps. When heightmaps arrive
(and their licence allows shipping them), add the height arm to bailout rule v3 (doc 13). Until then rule v3 stays as built.

## Needs the maintainer's review

**OQ-161 Maps: defaults applied** (doc 18, FR-WEB-30..34, 2026-12-20)
Applied until you say otherwise: (1) without a map pack the pages show **no map at all** (no plain fallback); (2) the home map sits right
under the hero, full width, about 60% of the screen high, showing areas and airfields only (no kills); (3) the sortie map sits under the quip, before the summary
(decided 2026-12-20), the mission's hot spot map after its tiles; (4) the line joining a sortie's events is dashed and labelled "joined between events,
not the flight path"; (5) hot spots count kill credits involving a player, AI victims included; assists, crashes nobody is credited for and fences not; (6) the hot spots page
(its entry is in the History menu: decided 2026-12-20): ranges Yesterday / Last 7 days (default) / Last 30 days / This tour; (7) no layer switches in the first
version (contours and the elevation readout stay unused); (8) scroll-zoom needs Ctrl or a click on the map first.

**OQ-160 Post-attack air-to-air: the threshold and two defaults** (doc 13 "Post-attack air-to-air", FR-WEB-19, 2026-12-13)
A fighter-type attack sortie plays Elo games once it spent `post_attack_extra_min` past a direct flight home between its last ground attack and
a fight. (1) **3 or 4 minutes?** On the Combat Box sample 3 adds 179 games and wrongly rates 4% of IL-10 engagements (the stand-in for bombers that never meant to fight); 4 adds
149 and wrongly rates 3%. Default 3. (2) A type the catalog doesn't know **never switches** (it could be a dedicated attacker), until someone adds it. (3) Only
the Elo games change; the sortie's role, interception and the matchups stay as they are.

**OQ-156 `il2ks service systemd` and root** (doc 16 "Operations", security audit 2026-11-14)
Applied in 0.7.5: without `--user` the unit runs as the account that called `sudo`; when that is root (logged in as root, no sudo) the command stops and
asks for `--user NAME`; `--user root` typed out still works, with a warning. Should root be refused outright, or is the explicit escape right for
owners whose VPS only has a root account? Existing units with `User=root` are not changed by an upgrade: doctor warns and the docs say how to re-install.

**OQ-157 A nickname or skin name that looks like log keys drops the sortie** (doc 12 "Known problems", security audit 2026-11-14)
Applied in 0.7.5: a player spawn whose nickname, aircraft type or skin name contains a key of its own log line (` TYPE:`, ` COUNTRY:`, ` SKIN:` ...) is a
bad line, so that sortie does not appear in the stats (it shows as a parse warning on the ingestion page). The alternative is to keep the sortie and
guess the reading, which is what let a nickname choose its own aircraft and side. Is dropping right, and do you know what DServer allows in a nickname?

**OQ-158 Which never-took-off sorties are worth keeping** (doc 13 "Sorties without anything in them", 2026-11-30)
Applied: a sortie that never took off is dropped only when nothing at all is logged for it. Kept, besides damage and losses: **guns fired or
bombs, drop tanks or rockets released on the ground** without hitting anything (215 of 15,245 sample sorties: test bursts, stores jettisoned
on the parking), and a sortie with a hit line but no damage. Should those go too? Also applied: **no setting** to keep empty sorties, the
same rule for **gunners**, and a player whose only sorties were empty is in **no list** and not in `players_total` (62 of 1,150 sample
players). A fresh ingest creates no profile for them; where a profile already exists (after `reprocess`, or made while they sat on the
parking of a running mission) it **stays, empty**, reachable by its address and the name search, as for every player whose sorties vanish
on a re-ingest (FR-WEB-13). Delete those profiles instead? They still appear in "online now".

**OQ-159 Deaths without the pilot's own death line: the details** (doc 13 "Loss, death and cause", FR-ING-21, 2026-11-30)
You decided: no death after a landing or crash landing, a 60 s window after a hit for disconnects. Applied on top, yours to overrule:
(1) **ending the sortie normally** in a destroyed aircraft that is still in the air stays a death (6 sample sorties: "end sortie" pressed in a
falling wreck); the alternative is to count the pilot's own death line only. (2) The 60 s window counts **damage from any source**, as before
(self-damage, a collision), not only enemy hits. (3) A disconnect has **no ejection test**: the log shows no ejection for a player who left
the server, and the aircraft's position is stale then, so a player who ejects and disconnects in the same moment is read as still aboard.
(4) An aircraft **destroyed by an attacker after the player left** from the air is lost and credited (FR-ING-22), but a death only when the
damage came in the last 60 s. (5) A crash before takeoff the pilot survives still counts for the **taxi accident** hall of shame and as an
aircraft lost. (6) A belly landing in a field that logs no landing line reads as "in the air" (OQ-39).

**OQ-137 "Delete all data and reprocess": defaults applied** (doc 14 "Delete all data and reprocess", FR-ADM-4)
Applied until you decide: (1) only **superusers** may start it (staff with the reprocess permission may not); (2) while it runs the public pages are empty or partial and
show **no notice** (use the notice banner by hand if you want one); (3) a hidden player or hidden mission whose archive is gone is **dropped** from the hidden lists after
the wipe; (4) a **tour rename survives only when the new
tour has the same start, mode and kind** (a part cut by a decisive mission or not); a tour that moved gets its automatic name. Should any of these change?

**OQ-138 Side balance: wording, placement and the underdog mark** (doc 13 "Side balance", doc 16 "Pages")
Applied: the "Sorties per side" share line is on **every** leaderboard, the Elo boards too, and on the home page under the activity chart (maintainer 2026-10-27: not under the last mission, where it read as that mission's split); the list columns are called "REDFOR pilots" /
"BLUFOR pilots"; the profile line is "Underdog sorties"; the stat mark `underdog_share` **rewards a high share** (a loyal underdog stands out as good). Alternatives: leave the
line off the Elo boards, call the flag something other than "underdog", or show the share neutrally without a good/bad mark.

**OQ-139 Markdown pages: small product choices** (doc 16 "Markdown pages", FR-ADM-2)
Applied: a page link opens in the **same tab** (external links keep the new tab); a navigation link has **either** an address **or** a page; the language of the base text is
the admin's choice (default English); the page title is the `h1` and headings in the text are **not demoted**; tables and strikethrough are on; the footer lists the page
links too. Should any of these differ (for example a page link in a new tab, or only some pages in the footer)?

**OQ-141 Template versions: should added blocks and added CSS/JS selectors be cosmetic?** (doc 05 TD-25, doc 16 "Customization")
Applied: an **added** include, context variable, URL name or static path is cosmetic (M), because an override without it still renders. But an **added `{% block %}`** and an
**added CSS or JS selector** (a class, id, data attribute or custom property) still count as breaking (N): an override of `base.html` that lacks a new block silently loses
what the block carries, and a copied stylesheet lacks the style a new template needs. Should those be M as well, so that fewer owners see the red banner, at the price of
overrides that quietly miss new things? The alternative keeps N for them and relies on `--major` only for what the fingerprint cannot see.

## Lower impact (owner: maintainer, outside input)

**OQ-140 Notice banner, footer and altitude: wording** (doc 16 "Notice banner and footer", "Pages")
Applied: the notice sits right under the header with the notice component's words "Note" / "Warning" and one text for every language; the footer reads "Powered by il2ks <version>"
with the link inside the translated string, worded per language by a draft translation; the altitude column hint says "above sea level, no terrain data"; the Russian draft
translates "Angels" (BLUFOR altitude), the other languages keep it. Is that fine, or should "Angels" stay untranslated everywhere?

**OQ-26 Live telemetry for positions (Tacview-style)**
Does the IL-2 Korea DServer (or the client) offer a live telemetry feed or recording, such as Tacview real-time telemetry or ACMI export? Is it
reachable from the server machine, and can its object IDs be mapped to log object IDs? This only matters for a future flight-path map (TD-08).

**OQ-25 Payload data: weapon mods and gaps** (owner: maintainer, will extract the remaining payloads)
Progress (2026-10-04): the maintainer supplied the mod names (`weapon_mods.csv`; WM bit 0 always set, mod k = bit k, verified on
30.7k spawns) and a newer payload table (it replaces the old one for all sorties). Still open: unknown payloads after game updates.
Is there a source for `WM` weapon-modification names, like the payload file? Unknown payloads still occur after game updates. (The F-51D 54–58 row shift is fixed.) Pages must keep working with unknown payloads (they show the raw ID). (Redistribution is settled: the payload file
ships in the repo, doc 12.)

**OQ-1 Config keys that enable text logs in Korea's DServer `startup.cfg`** (owner: maintainer, will ask server operators)
`il2ks doctor` needs them to detect and explain a missing setting. In BoS it was `mission_text_log = 1` and `text_log_folder`.
