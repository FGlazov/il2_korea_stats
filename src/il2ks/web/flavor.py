"""Flavor text (FR-WEB-23): a few light-hearted one-liners at hand-picked "highlight" spots, never everywhere.

Every spot has several variants (all translatable). The variant is chosen from a stable seed (the object's id plus the
spot name, hashed), so a page never changes on reload, every language shows the same variant, and HTTP caching
(`ETag`/`Last-Modified`) stays valid. Templates use `{% flavor "spot" seed %}` (il2ks template tags).
The sortie page asks `sortie_spots` which notable outcome, if any, deserves a line.

Tone: respectful, light military humour, never harsh about the player, no real-world politics. Add variants freely (a
new string needs `uv run il2ks dev translations update`); add a spot by adding it to `SPOTS` and to the template.
"""

import hashlib
from collections.abc import Iterator, Mapping
from dataclasses import dataclass

from django.utils.translation import gettext_lazy

from il2ks.core import stat_marks
from il2ks.db.models import Counters, PlayerSortie, StatThreshold
from il2ks.web.display import Label

MULTI_KILL_MIN = 3  # air kills in one sortie that earn a line
BADLY_DAMAGED = 0.5  # damage carried into the landing (share of the airframe's health) of a landing worth a remark
# Thresholds of the extreme-event spots, read off the September 2026 archive (15,245 pilot sorties; share of those
# sorties that reach the threshold, before the precedence in `sortie_spots` takes some away):
BOMBER_KILLS_MIN = 2  # bomber / attacker / transport air kills: 0.22% (one such kill is 1.84%, too common for a title)
# Air assists (assists on aircraft) that earn the stolen-kills line, by the sortie's own air kills (maintainer,
# 2026-10-04): 2+ with no air kill, 3+ with one, 6+ with two (three or more air kills is the ace line, which comes
# first). Ground assists have their own line. Of the 15,245 September pilot sorties only 291 have an air assist at all,
# so the line stays rare.
STOLEN_ASSISTS_MIN = {0: 2, 1: 3}
STOLEN_ASSISTS_MIN_MORE_KILLS = 6
# Ground assists: at least 5 and at least as many as the sortie's own ground kills (the pilot did as much damage to
# targets others finished as to those it finished itself): 1.5% of the 8,300 attack sorties (0.8% of all sorties); 5 is
# the p75 and 10 the p90 of the sorties that have any ground assist (1,684 sorties, 11%). Not for 70+ ground kills (the
# ground pounder line, below, fits better).
STOLEN_GROUND_ASSISTS_MIN = 5
QUICK_KILL_S = 420.0  # first air kill within 7 min of takeoff: 1.1%
MARATHON_S = 3600.0  # flight time of 1 h or more: 1.0%
BATTERED_KILLS_MIN = 2  # kills (air + ground) of a landing with BADLY_DAMAGED damage: 1.1%
GROUND_KILLS_MIN = 70  # ground kills in one sortie: 2.0%


@dataclass(frozen=True, slots=True)
class Highlights:
    """What a sortie's spots need beyond its own columns, read from its timeline (`sortie_view.build_highlights`):
    air kills on bomber-type aircraft, seconds from takeoff (or the spawn of an air start) to the first air kill, and
    whether anybody else hit or damaged the aircraft (read from `damage_breakdown`)."""

    bomber_kills: int = 0
    first_kill_s: float | None = None
    damaged_by_others: bool = False


SPOTS: Mapping[str, tuple[Label, ...]] = {
    # Player profile, hall of shame: runway or taxi accidents only.
    "shame_taxi": (
        gettext_lazy("The airfield is also part of the mission. Some pilots just take that very seriously."),
        gettext_lazy("The taxiway keeps a file on these. It is a thin, well-thumbed file."),
        gettext_lazy("The war was waiting. The ramp had other ideas."),
        gettext_lazy("Nobody is judging. The wreckage is merely taking notes."),
        gettext_lazy("Tower to pilot: the war is the other way, but thank you for the thorough survey of the apron."),
        gettext_lazy("Mechanic's note: the aircraft is fine, the fence is not. Please see the fence."),
    ),
    # ... friendly fire only.
    "shame_friendly": (
        gettext_lazy("The markings are small and the sky is crowded. It happens to the best squadrons."),
        gettext_lazy("Wrong target, right enthusiasm. The debrief will be lively."),
        gettext_lazy("Friendly fire: proof that the guns work."),
        gettext_lazy("Everybody gets a wingman mixed up once. Some just have a longer record."),
        gettext_lazy("Radio check: that was a friendly. Yes, the voice on the other end sounded rather upset."),
        gettext_lazy("A tip of the hat to the wingman who forgave it. Most of them do, eventually."),
    ),
    # ... both.
    "shame_both": (
        gettext_lazy("Trouble on the ramp and in the air. At least this pilot is consistent."),
        gettext_lazy("The ground crew and the squadron both have a file on this one. The files have met."),
        gettext_lazy("Every pilot has bad days. These are the ones the server remembers."),
        gettext_lazy("An all-rounder: the taxiway and the formation have both had their moments."),
        gettext_lazy("Two departments, one pilot. The paperwork is going to need a bigger folder."),
        gettext_lazy("Somewhere a quartermaster is sighing, and he is not even sure which incident it was for."),
    ),
    # ... botched landings only.
    "shame_landing": (
        gettext_lazy("Any landing you can walk away from, the saying goes. This one is testing the saying."),
        gettext_lazy("The runway was there the whole time. It would like that noted."),
        gettext_lazy("Three points of contact were planned. The airfield counted rather more."),
        gettext_lazy("Flying is the easy part, as this pilot keeps demonstrating at the very end."),
        gettext_lazy("Tower to pilot: the ground is the flat part. You found it, in a way."),
        gettext_lazy("The crew chief has stopped asking how the flight went and simply inspects the gear."),
    ),
    # ... taxi or takeoff accidents and botched landings.
    "shame_taxi_landing": (
        gettext_lazy("Getting off the ground and getting back onto it: this pilot keeps both exciting."),
        gettext_lazy("The first and last minutes of a sortie are the dangerous ones. This pilot has the receipts."),
        gettext_lazy("The bit in the middle has been mastered. The two ends are still in development."),
        gettext_lazy("Departures, arrivals: the runway knows this pilot from both directions."),
        gettext_lazy("The airfield keeps one form for arrivals and one for departures. This pilot uses both."),
        gettext_lazy("Safely in the air is where this pilot shines. Getting there and back is more of a group effort."),
    ),
    # ... friendly fire and botched landings.
    "shame_friendly_landing": (
        gettext_lazy("Hard on the wingmen, hard on the undercarriage. Nobody is safe, least of all the runway."),
        gettext_lazy("The squadron ducks on the way out and the fire crew runs on the way back."),
        gettext_lazy("Between the debrief about the friendly and the report on the landing, the evenings are full."),
        gettext_lazy("Friend or foe, runway or not: precision is a journey."),
        gettext_lazy("Two letters of apology this month: one to a wingman, one to the landing gear."),
        gettext_lazy("The wingmen fly wide and the ground crew stands well back. Everyone stays on their toes."),
    ),
    # ... all three.
    "shame_all": (
        gettext_lazy("Taxiway, formation, final approach: this pilot has left a mark on every phase of flight."),
        gettext_lazy("The full set. The safety officer has asked for a dedicated filing cabinet."),
        gettext_lazy("From chocks to touchdown, no part of a sortie has been left unexplored."),
        gettext_lazy("On the ramp, in the air, back on the ramp. A career of admirable thoroughness."),
        gettext_lazy("The ground crew, the squadron and the fire brigade all know this callsign by heart."),
        gettext_lazy("Nobody can say this pilot specializes. The incident log is a model of variety."),
    ),
    # New hall-of-shame cases with friendly ground kills (the pilot's own side's tents, trucks, depots).
    "shame_own_ground": (
        gettext_lazy(
            "The quartermaster has stopped ordering tents in bulk. He orders them one at a time, with a sigh."
        ),
        gettext_lazy("Strictly speaking, the camp was on our side. Nobody told the guns."),
        gettext_lazy("The fuel dump has filed a complaint. It has also filed an evacuation plan."),
        gettext_lazy("The supply sergeant counts the trucks every morning, and again after this pilot's sorties."),
        gettext_lazy("The enemy has a supply line to protect. This pilot has apparently adopted ours."),
        gettext_lazy(
            "Base commander to pilot: the ammo dump was a fine shot, and also ours. Please see the paperwork."
        ),
    ),
    "shame_friendly_own_ground": (
        gettext_lazy("The wingmen fly wide and the quartermaster keeps a spare tent handy. A well-organized airfield."),
        gettext_lazy("Aircraft, ammo dumps, as long as they are ours: this pilot is firm about the choice of target."),
        gettext_lazy("The squadron and the supply depot have compared notes. The notes are unflattering, but fond."),
        gettext_lazy("Wingmen in the sky, tents on the ground: nobody on our side is out of range."),
        gettext_lazy("One apology to the wingman, one invoice to the supply sergeant. The mail is busy."),
        gettext_lazy(
            "The base commander has stopped asking whom the shots were meant for and now only asks what it cost."
        ),
    ),
    "shame_taxi_own_ground": (
        gettext_lazy(
            "The ramp, the tents, the fuel tanks: this pilot never strays far from the airfield, nor do the incidents."
        ),
        gettext_lazy("The airfield is this pilot's whole theater of operations. The quartermaster is keeping score."),
        gettext_lazy("Every incident happens on our own ground, which does make the cleanup convenient."),
        gettext_lazy("The ground crew and the supply sergeant share a file on this pilot, and a bench to sigh on."),
        gettext_lazy("Never leaves the base and still makes the evening report. A homebody with flair."),
        gettext_lazy("Base commander's memo: please keep the airfield intact. All of it, including the huts."),
    ),
    "shame_own_ground_landing": (
        gettext_lazy("The runway came up hard and the supply dump went up higher. A busy day for the base commander."),
        gettext_lazy("Out with the quartermaster's stock, back with the runway's patience."),
        gettext_lazy("The camp and the runway both have a damage report with this callsign on it."),
        gettext_lazy(
            "The fire crew is on first-name terms with the supply sergeant, and both have this pilot to thank."
        ),
        gettext_lazy(
            "The supply sergeant counts the tents, the crew chief counts the landing gear. Both are working overtime."
        ),
        gettext_lazy("Trucks on the way out, runway on the way in: the base has seen it all."),
    ),
    "shame_both_own_ground": (
        gettext_lazy(
            "The ramp, the formation and the supply depot: three departments, one pilot, no shortage of paperwork."
        ),
        gettext_lazy(
            "The taxiway, the wingmen and the tents have all had their turn. Nobody on this airfield is out of range."
        ),
        gettext_lazy("Whatever is on our side of the line has had its moment with this pilot."),
        gettext_lazy("The ground crew, the squadron and the quartermaster have a standing meeting about one pilot."),
        gettext_lazy(
            "The safety officer has opened a third folder: ramp, wingmen, supplies. The folders are getting heavy."
        ),
        gettext_lazy("A thorough pilot: the apron, the wingmen and the fuel dump have all had a visit."),
    ),
    "shame_friendly_own_ground_landing": (
        gettext_lazy("The wingmen, the tents and the runway: everybody on our side has had a surprise."),
        gettext_lazy("Wingmen overhead, supplies underneath and the runway at the end. A full tour of the home front."),
        gettext_lazy("The squadron leader, the quartermaster and the crew chief share one coffee pot and one subject."),
        gettext_lazy("Between the formation, the camp and the landing, no day is dull for the safety office."),
        gettext_lazy(
            "The friendly side of the map has seen a lot of this pilot, from the sky to the camp to the runway."
        ),
        gettext_lazy("Everything on our side has had a visit, and the runway has had the last word."),
    ),
    "shame_taxi_own_ground_landing": (
        gettext_lazy("Takeoff, landing and the supply camp on the side: this pilot keeps the whole airfield busy."),
        gettext_lazy(
            "The ground crew, the fire crew and the quartermaster rarely sit at the same table. This pilot manages it."
        ),
        gettext_lazy("The ramp at the start, the runway at the end, and a few tents along the way."),
        gettext_lazy("The airfield is a very busy place, mostly thanks to one callsign."),
        gettext_lazy(
            "The base commander says the enemy has never caused as much trouble at this airfield as this pilot."
        ),
        gettext_lazy("Chocks, tents, touchdown: the incident log stays on the airfield side of the fence."),
    ),
    "shame_taxi_friendly_landing": (
        gettext_lazy("The ramp, the formation and the runway: this pilot keeps three departments on their toes."),
        gettext_lazy("Takeoff trouble, a wingman mix-up and a hard landing: nothing is routine here."),
        gettext_lazy("Tower, squadron and fire crew all know this callsign, and none of them is surprised."),
        gettext_lazy("From the chocks to the touchdown, with a stop at a wingman on the way."),
        gettext_lazy("The safety officer's binder has a tab for this pilot at every phase, wingmen included."),
        gettext_lazy("The ground crew sighs, the wingmen duck and the runway braces, in that order."),
    ),
    # Above the 90th percentile of pilots with enough sorties: gentle ribbing, nobody is shamed.
    "shame_taxi_p90": (
        gettext_lazy("Few pilots know the taxiway as intimately as this one. It could give guided tours."),
        gettext_lazy("The ramp crew has named a bollard after this pilot. Fondly."),
        gettext_lazy("Some chase kills. This one chases the perfect parking spot, and keeps looking."),
        gettext_lazy("Technically the most experienced pilot on the apron. Nobody has spent more time there."),
        gettext_lazy("The ground crew keeps a spare wingtip with this pilot's name on it. Just in case."),
        gettext_lazy(
            "A pilot of rare devotion: the airfield is never far from this one's heart, or from its landing gear."
        ),
    ),
    "shame_friendly_p90": (
        gettext_lazy("A generous soul: this pilot shares the ammunition with everyone, wingmen included."),
        gettext_lazy("The squadron has learned to fly a little wider. Bold of them, and well chosen."),
        gettext_lazy("Equal-opportunity gunnery: this pilot never plays favorites between sides."),
        gettext_lazy("Somebody has to keep the wingmen alert. This pilot volunteers every time."),
        gettext_lazy("The squadron's emergency drills have, thanks to this pilot, never been short of material."),
        gettext_lazy("Brave enough to shoot first and sort out the colors afterwards. The mess salutes the nerve."),
    ),
    "shame_both_p90": (
        gettext_lazy("An ambassador for chaos, on the ground and in the air. The squadron would not swap them."),
        gettext_lazy("Taxiway, formation, it makes no difference: wherever this pilot goes, there is a story."),
        gettext_lazy("Top of the charts where no one aims to be. The mess bar has a tab open in this pilot's honor."),
        gettext_lazy("The record books call it a pattern. The squadron calls it character."),
        gettext_lazy("Legend has it the tower flinches whenever this callsign comes over the radio."),
        gettext_lazy("Rarely does one pilot give the safety officer so much to write about. A true collaborator."),
    ),
    "shame_landing_p90": (
        gettext_lazy("Few pilots have inspected the runway at such close range, so often."),
        gettext_lazy("The fire crew keeps the engine warm whenever this callsign joins the circuit."),
        gettext_lazy("A connoisseur of the arrival. Each one is different, and none of them is gentle."),
        gettext_lazy("The landing gear has requested a transfer. The squadron would miss the stories."),
        gettext_lazy("Legend says the runway has a dent in the shape of this pilot's aircraft. Several, in fact."),
        gettext_lazy("When this pilot calls final, the tower puts down its coffee. Experience is a fine teacher."),
    ),
    "shame_taxi_landing_p90": (
        gettext_lazy("A rare talent: this pilot makes both ends of every flight the exciting part."),
        gettext_lazy("The airfield has never had a more frequent, or more memorable, guest."),
        gettext_lazy("This pilot's name is on the roster, the spare parts bin and one of the bollards."),
        gettext_lazy("Nobody keeps the airfield awake like this one, coming or going."),
        gettext_lazy("Ask the tower who runs this airfield and they will name this pilot, with a sigh."),
        gettext_lazy("If the runway ever writes its memoirs, this pilot gets a chapter at each end."),
    ),
    "shame_friendly_landing_p90": (
        gettext_lazy(
            "An equal-opportunity hazard: wingmen in the air, landing gear on the ground. The mess adores it."
        ),
        gettext_lazy(
            "The squadron flies wide, the fire crew stands by, and the stories at the bar have never been better."
        ),
        gettext_lazy("Generous with the ammunition, and generous with the spare parts budget."),
        gettext_lazy("Somewhere between the wingman's complaint and the landing report, a legend is taking shape."),
        gettext_lazy("Few pilots have shared so much with both their squadron and their undercarriage."),
        gettext_lazy("The medic and the fire chief have both asked for a copy of this pilot's schedule."),
    ),
    "shame_all_p90": (
        gettext_lazy("Top of every list no one wants to top. A rare and complete achievement."),
        gettext_lazy("The safety officer's retirement speech will be mostly about this pilot."),
        gettext_lazy("The ramp, the formation, the runway: each one has a plaque with this pilot's name on it."),
        gettext_lazy("Every department on the airfield has a file on this pilot, and a favorite story."),
        gettext_lazy(
            "A true all-rounder. The squadron would be quieter without this pilot, and far less entertaining."
        ),
        gettext_lazy("They write training manuals about pilots like this one. Mostly the chapters on what to avoid."),
    ),
    "shame_own_ground_p90": (
        gettext_lazy(
            "The motor pool parks out of sight whenever this callsign takes off. Prudent, and also affectionate."
        ),
        gettext_lazy(
            "A loyal customer of the supply office: every requisition for tents has this pilot's name somewhere on it."
        ),
        gettext_lazy(
            "Our own fuel tanks have never been so thoroughly tested. The base commander is grateful, in his way."
        ),
        gettext_lazy("The camp is rebuilt so often that the carpenters have named a hut after this pilot."),
        gettext_lazy(
            "Nobody keeps the quartermaster employed like this pilot. A fine contribution to the local economy."
        ),
        gettext_lazy("Equal-opportunity demolition: the enemy's depots and our own huts get the same enthusiasm."),
    ),
    "shame_friendly_own_ground_p90": (
        gettext_lazy("Equal reach, equal enthusiasm: the wingmen and the supply depot get the same dedication."),
        gettext_lazy("The squadron flies wide and the motor pool parks far away. Everyone has learned something."),
        gettext_lazy(
            "A pilot of broad horizons: our side's aircraft and our side's trucks are both well within range."
        ),
        gettext_lazy(
            "The mess toasts this pilot for keeping the wingmen and the supply sergeant equally on their toes."
        ),
        gettext_lazy("Somewhere a quartermaster and a wingman are sharing a coffee and a very long story."),
        gettext_lazy("The incident log has one section for the sky and one for the camp. Both carry this callsign."),
    ),
    "shame_taxi_own_ground_p90": (
        gettext_lazy("The airfield sees more of this pilot than the enemy does, and shows the marks to prove it."),
        gettext_lazy(
            "The ground crew and the quartermaster named a hut after this pilot. It is the one still standing."
        ),
        gettext_lazy("A home-front specialist: the ramp, the fuel dump and the tents all know this callsign."),
        gettext_lazy("Base defense is excellent. Base demolition is, apparently, this pilot's department."),
        gettext_lazy("The airfield budget has a line item for this pilot. It is not a small line."),
        gettext_lazy("Few pilots give the base so much character, or the carpenters so much work."),
    ),
    "shame_own_ground_landing_p90": (
        gettext_lazy(
            "The quartermaster restocks the huts, the crew chief restocks the landing gear. Thanks to this pilot."
        ),
        gettext_lazy(
            "The fire crew and the supply office hold a joint meeting every week. This callsign is a standing item."
        ),
        gettext_lazy("The runway has a dent, the camp has a gap, and the base commander has a favorite name for both."),
        gettext_lazy("A pilot who gives the base a reason to rebuild and a reason to repave."),
        gettext_lazy(
            "The carpenters and the runway crew compare notes at lunch. The notes are mostly about this pilot."
        ),
        gettext_lazy(
            "Nobody keeps the maintenance budget moving like this one: the huts and the landing gear, week after week."
        ),
    ),
    "shame_both_own_ground_p90": (
        gettext_lazy(
            "A friend to every part of the base, in the sense that every part of it has had a close encounter."
        ),
        gettext_lazy(
            "The ramp, the wingmen and the camp all have a story about this pilot, and the mess has heard them all."
        ),
        gettext_lazy(
            "The quartermaster, the crew chief and the squadron leader formed a committee. This pilot chairs it."
        ),
        gettext_lazy("Top of the charts across the board, and the board is our own airfield."),
        gettext_lazy("Rarely has one pilot given so many departments so much to talk about over coffee."),
        gettext_lazy("The tower, the formation and the motor pool all flinch a little when this callsign comes up."),
    ),
    "shame_friendly_own_ground_landing_p90": (
        gettext_lazy("A pilot of remarkable range: wingmen, camp and runway have all had the full experience."),
        gettext_lazy("The squadron flies wide, the motor pool parks far off and the fire crew keeps the engine warm."),
        gettext_lazy(
            "Wingmen, camp and runway each have a plaque with this pilot's name, and a shelf of repair receipts."
        ),
        gettext_lazy("The base commander has stopped asking which one it was this time."),
        gettext_lazy(
            "The quartermaster, the crew chief and the squadron all ask for a heads-up when this callsign is scheduled."
        ),
        gettext_lazy("A rare all-round performance, in the sense that everything friendly has been involved."),
    ),
    "shame_taxi_own_ground_landing_p90": (
        gettext_lazy("Few pilots give the airfield so much attention, from the ramp to the runway to the supply dump."),
        gettext_lazy(
            "The ground crew, the fire crew and the supply sergeant send this pilot a joint holiday card every year."
        ),
        gettext_lazy(
            "Everything on this base has a story with this pilot in it, and the carpenters have the receipts."
        ),
        gettext_lazy("A faithful visitor to every corner of the airfield: ramp, runway and fuel tank."),
        gettext_lazy("The airfield would be quiet without this pilot, and a good deal cheaper to run."),
        gettext_lazy("If the base ever gets a museum, this pilot gets three rooms."),
    ),
    "shame_taxi_friendly_landing_p90": (
        gettext_lazy("A pilot of rare range: the ramp, the wingmen and the runway have each earned a story."),
        gettext_lazy("The tower puts down its coffee, the wingmen fly wide and the fire crew warms up the engine."),
        gettext_lazy("Nobody has given the ramp, the formation and the runway so much to talk about."),
        gettext_lazy("The mess raises a glass to this pilot every time. The ground crew raises an eyebrow."),
        gettext_lazy("Departures, arrivals and everything with wings in between: all have a tale with this callsign."),
        gettext_lazy("Every phase of the sortie has a plaque, and the wingmen have a standing joke."),
    ),
    # Player profile, hall of shame (nothing on record).
    "shame_clean": (
        gettext_lazy("A clean sheet so far. The runway thanks you."),
        gettext_lazy("Spotless. The ground crew is almost suspicious."),
        gettext_lazy("Not one incident on the ramp. Textbook."),
        gettext_lazy("Nothing to see here, which is the best thing to see."),
        gettext_lazy("Mechanic's logbook, this pilot's page: no entries. We keep it as a reference."),
        gettext_lazy("Zero scrapes, zero misfires at friends. Wingmen sleep well around this one."),
    ),
    # Home page, under the top pilots of the last mission.
    "top_pilot": (
        gettext_lazy("Top of the board. The rest of the sky took notes."),
        gettext_lazy("Best showing of the mission. Well flown."),
        gettext_lazy("Someone had a very good night at the office."),
        gettext_lazy("Fair winds, full magazines and the numbers to prove it."),
        gettext_lazy("Another night, another name at the top. The hangar wall is running out of space for it."),
        gettext_lazy("Chapeau. The rest of the sky is now taking requests on how to do that."),
    ),
    # Home page, a mission where nobody scored.
    "nobody_scored": (
        gettext_lazy("A quiet one. Everybody got home with their ammunition."),
        gettext_lazy("The sky was empty of drama. The tea stayed hot."),
        gettext_lazy("No kills this time. Somebody had to keep the airspace tidy."),
        gettext_lazy("Radio log: nothing to report. The operator has gone through two crosswords."),
        gettext_lazy("Plenty of clouds, plenty of fuel burned, not a shot fired in anger. The weather won."),
        gettext_lazy("Everyone patrolled bravely, and the enemy patrolled somewhere else. Maybe next time."),
    ),
    # A tour with no sorties to show (profile, mission and sortie lists): a fresh start, never a reproach.
    "tour_empty": (
        gettext_lazy("A fresh tour: the log book is still blank. Go and write the first line."),
        gettext_lazy("Quiet skies so far. The airfield is yours."),
        gettext_lazy("Nothing here yet. The ground crew just finished polishing the aircraft."),
        gettext_lazy("Engines are warm and the sky is waiting. Start the first sortie of the tour!"),
        gettext_lazy("Not a single contrail yet. Somebody has to be first."),
        gettext_lazy("Fresh paint, full tanks, an empty chalkboard. The briefing room awaits its first pilot."),
    ),
    # Sortie page, one per notable outcome (see `sortie_spots`).
    "sortie_captured": (
        gettext_lazy("The silk opened, the welcoming committee was less friendly."),
        gettext_lazy("Landed by parachute, collected by the other side. The war goes on without this pilot, for now."),
        gettext_lazy("Out of the fight, but not out of the story."),
        gettext_lazy("Unscheduled landing in unfamiliar territory. The flight plan did not cover this chapter."),
        gettext_lazy("The aircraft is lost, the pilot is still in the story. Sequels have started worse."),
        gettext_lazy("Off the squadron roster for the moment. The empty chair at the mess table stays reserved."),
    ),
    "sortie_ditched": (
        gettext_lazy("Not a landing, not a crash: a firm disagreement with the ground."),
        gettext_lazy("The gear stayed up and so did the pilot's spirits."),
        gettext_lazy("A creative arrival. The airframe will be remembered fondly."),
        gettext_lazy("Controlled flight into a field. The farmer has questions, the pilot has a story."),
        gettext_lazy("Aircraft, meet meadow. Meadow, aircraft. It was short, but the introductions were firm."),
        gettext_lazy("A forced landing is still a landing. The log says so, and the log is never wrong."),
    ),
    # Lost by the pilot's own doing. Shown on one sortie in seven, also to pilots who bailed out or left: about the
    # terrain and the aircraft, never the pilot's fate.
    "sortie_crashed": (
        gettext_lazy("The ground was exactly where the map said it would be."),
        gettext_lazy("No enemy was involved, and the enemy would like that on the record."),
        gettext_lazy("Gravity: undefeated since the dawn of aviation, and still on nobody's kill list."),
        gettext_lazy("Nobody fired a shot. The terrain did not need them to."),
        gettext_lazy("Accident report. Enemy involvement: none. Terrain involvement: total."),
        gettext_lazy("The ground crew asks that the next one come back in one piece. They are not fussy which way up."),
    ),
    # Destroyed on the ground by an attacker: never took off (parked) ...
    "sortie_strafed": (
        gettext_lazy("Destroyed before it ever left the ramp. The ground crew is holding a very short memorial."),
        gettext_lazy("Not even the engine had warmed up yet. Sometimes the war simply comes to you."),
        gettext_lazy("Bad luck, not bad flying: the airframe never got a chance to prove itself."),
        gettext_lazy("The ground crew mourns the airframe, and quietly polishes the next one."),
        gettext_lazy(
            "The engine never got to say a word. The ground crew would like it noted that the aircraft was ready."
        ),
        gettext_lazy("A low pass by the other side, uninvited. The ramp is not a place for opinions."),
    ),
    # ... or landed first and was caught on the ground.
    "sortie_strafed_landed": (
        gettext_lazy("Home at last, and the ramp was not safe either. The ground crew mourns the airframe."),
        gettext_lazy("Wheels down, engine barely cooling, and then the enemy arrived. Rotten luck."),
        gettext_lazy("Survived the sky, caught on the ramp. Nobody should be strafed on their way to the hangar."),
        gettext_lazy("Landing was the easy part. The taxiway had a visitor with other plans."),
        gettext_lazy("Safe on the ground, then a late guest at the party. The tower would have liked a warning too."),
        gettext_lazy("Flew home through the worst of it, parked, and the worst of it followed. Nobody earns that."),
    ),
    "sortie_aa": (
        gettext_lazy("The flak had the final say."),
        gettext_lazy("Those little black clouds were not decorative."),
        gettext_lazy("Ground fire: the one opponent that never needs fuel."),
        gettext_lazy("Fourteen guns on the hill and one aircraft over it. The arithmetic was never on your side."),
        gettext_lazy("Low and slow near the gun line is the oldest mistake in the book. It is a very long book."),
        gettext_lazy("Flak never misses by much, which is the whole trouble with it."),
    ),
    "sortie_friendly_fire": (
        gettext_lazy("Wrong target, right enthusiasm. The sky is crowded, mistakes happen."),
        gettext_lazy("The sky is crowded and the markings are small. It happens."),
        gettext_lazy("Friendly fire happens to the best squadrons. The debrief will be lively."),
        gettext_lazy("Radio chatter, afterwards: “Was that one of ours?” It was. The apologies are in the post."),
        gettext_lazy("In the heat of the moment every enemy looks the same, until it turns out to be a squadron-mate."),
        gettext_lazy("It was a very good shot at the wrong target. The aim is not the problem here."),
    ),
    # Friendly ground kills only: the own side's trucks, tents, guns and depots. ("sortie_friendly_fire" above keeps its
    # key for the aircraft, so stored admin choices still apply.)
    "sortie_friendly_ground": (
        gettext_lazy("Lovely grouping on those trucks. Pity about the stars on their doors."),
        gettext_lazy("The troops asked for close air support. Not quite this close."),
        gettext_lazy("Somewhere below, a supply sergeant is counting the trucks and coming up short."),
        gettext_lazy("Bombs right on target, if the target was our own depot. The supply office has questions."),
        gettext_lazy("Our own lines took a pounding today. The infantry would like a word, from a safe distance."),
        gettext_lazy("The map has two sides for a reason. The tents down there were on ours."),
    ),
    # ... and both: aircraft and ground targets of the own side.
    "sortie_friendly_both": (
        gettext_lazy("A squadron-mate and a supply column in one sortie. The debrief will need a bigger room."),
        gettext_lazy("Air or ground, our own side had the worst of it today. The enemy may send a thank-you note."),
        gettext_lazy("Nothing on our side was safe today, up there or down below."),
        gettext_lazy("Even-handed, in the worst way: friendly aircraft and friendly trucks alike."),
        gettext_lazy("The enemy could hardly have done better, and they were trying all day."),
        gettext_lazy("Something for everyone back home: the squadron and the motor pool both want a word."),
    ),
    "sortie_botched_landing": (
        gettext_lazy("The flying went fine. The arrival will need a word."),
        gettext_lazy("Home, on the airfield, and not quite in one piece. Two out of three is not nothing."),
        gettext_lazy("A landing is a controlled crash, they say. This one skipped the controlled part."),
        gettext_lazy("The runway was right there. That was rather the problem."),
        gettext_lazy("So close to a quiet evening. The fire crew sends its regards."),
        gettext_lazy("Nobody else touched the aircraft. The ground did all the work."),
    ),
    "sortie_taxi": (
        gettext_lazy("The war was waiting. The taxiway had other ideas."),
        gettext_lazy("Never left the ground, still earned a story."),
        gettext_lazy("Most dangerous part of the mission: the first hundred meters."),
        gettext_lazy("Ground speed: modest. Damage: not modest. The wingtip has already filed a complaint."),
        gettext_lazy("Before the Yalu, before the enemy, there was the apron. It won this round."),
        gettext_lazy("The brakes and the pilot had a difference of opinion. Brakes: 1, pilot: 0."),
    ),
    "sortie_ace": (
        gettext_lazy("Busy sortie. The enemy count went down noticeably."),
        gettext_lazy("The gun camera footage on this one would be a good watch."),
        gettext_lazy("Several kills in one sortie. Time to buy the squadron a round."),
        gettext_lazy("Three or more in one go? The MiG Alley regulars would have raised an eyebrow, and then a glass."),
        gettext_lazy("The armorer is already counting the missing rounds, and smiling while he does it."),
        gettext_lazy("A busy hour for the gun camera and a quiet one for the other side's wingmen."),
    ),
    # Extreme events (thresholds above; order in `sortie_spots`).
    "sortie_ai_gunner": (
        gettext_lazy("A bomber's tail gunner had a say in this. Those guns are not decoration."),
        gettext_lazy("Outshot by a gunner who never gets a break. Respect the tail."),
        gettext_lazy("The rear gunner had the last word, and it was a loud one."),
        gettext_lazy("Closing from six o'clock on a bomber is a bold plan. The tail gunner enjoyed it too."),
        gettext_lazy("Tracers going the other way for once. The bomber crew will tell this one for years."),
        gettext_lazy("Bombers are not defenseless, and this one wanted it known."),
    ),
    "sortie_bomber_hunter": (
        gettext_lazy("Several bombers will not be making it home tonight. Fine hunting."),
        gettext_lazy("The big, slow ones had a bad day, and this pilot had a good one."),
        gettext_lazy("Bomber hunting is a craft, and this sortie was a masterclass."),
        gettext_lazy("Somebody's bombing run ended early. Somebody else is buying the next round."),
        gettext_lazy("A big formation, a long chase, and not much left of the formation. Textbook interception."),
        gettext_lazy("The target list said bombers, plural. The pilot read it literally."),
    ),
    "sortie_first_blood": (
        gettext_lazy("First blood of the mission goes to this pilot. Somebody had to open the scoring."),
        gettext_lazy("The first kill of the night, and it was this one. Everybody else is playing catch-up."),
        gettext_lazy("Drew first blood, and the scoreboard has not been the same since."),
        gettext_lazy("The mission was young and the sky was quiet, until this pilot changed that."),
        gettext_lazy("Opening shots matter, and these ones found their mark."),
        gettext_lazy("Somebody had to go first. It was a good choice."),
    ),
    "sortie_stolen_kills": (
        gettext_lazy("Ah, the finishing shots went to somebody else! The wingmen send their thanks, and nothing else."),
        gettext_lazy("So many assists, so few credits. The kill counter is a cruel bookkeeper."),
        gettext_lazy(
            "Softened them up beautifully and the flight collected the trophies. Next time, the last shot is yours."
        ),
        gettext_lazy(
            "The enemy was well and truly damaged. Somebody else just happened to be standing at the finish line."
        ),
        gettext_lazy("Half the credit, all of the effort. The claims officer has been sent a polite note."),
        gettext_lazy("The aircraft took the beating, somebody else took the bow. That is formation flying for you."),
    ),
    "sortie_stolen_ground": (
        gettext_lazy("You wore those targets down and somebody else finished them. Next time, the last shot is yours."),
        gettext_lazy("Plenty of ground targets carry your handiwork and somebody else's name in the log."),
        gettext_lazy(
            "Wore the convoy down beautifully, and the credit went to whoever fired last. A cruel bookkeeper."
        ),
        gettext_lazy("The ground crews on the other side know exactly whose work this was, even if the log does not."),
        gettext_lazy("Half the convoy was already smoking when somebody else arrived to take the credit. Typical."),
        gettext_lazy("The ground below was well tended, and the harvest went to a neighbor's barn."),
    ),
    "sortie_battered_victor": (
        gettext_lazy("Riddled, bruised and still scoring. The crew chief wants a word, then a handshake."),
        gettext_lazy("It came home full of holes and full of results. A fair trade."),
        gettext_lazy("The airframe took a beating and handed one back."),
        gettext_lazy("The airframe came home smelling of cordite and looking like a colander. Mission accomplished."),
        gettext_lazy("Tower: “Say condition.” Pilot: “Mostly air.” And with a good score on the board."),
        gettext_lazy("Every hole in it is a story, and the scoreboard backs up the better ones."),
    ),
    "sortie_ground_pounder": (
        gettext_lazy("Not much was left standing down there. The map needs a fresh coat of paint."),
        gettext_lazy("Everything with a motor, a barrel or a roof took a hit. Thorough work."),
        gettext_lazy("A very busy day for the ground crews on the other side."),
        gettext_lazy("The ground below will remember this one for a while."),
        gettext_lazy("An Il-10 would have been proud of this one. The Shturmovik school of thought lives."),
        gettext_lazy("The target list is shorter and the ammunition list is longer. A sound exchange."),
    ),
    "sortie_quick_kill": (
        gettext_lazy("Barely off the runway and already on the scoreboard. That is a fast start."),
        gettext_lazy("The wheels were still folding when the first kill reached the log."),
        gettext_lazy("No time wasted. The coffee in the tower was still warm."),
        gettext_lazy("A first kill that quick deserves a stopwatch and a small medal."),
        gettext_lazy("Quicker than the kettle in the ready room. The tea is still brewing."),
        gettext_lazy("The enemy had just finished its own takeoff checklist. A pity, really."),
    ),
    "sortie_marathon": (
        gettext_lazy("A long day at the office. The fuel gauge is full of respect."),
        gettext_lazy("Over an hour in the air. The ground crew nearly sent out a search party."),
        gettext_lazy("An endurance flight: the seat cushion deserves a mention in the report."),
        gettext_lazy("Some pilots sprint. This one went the distance."),
        gettext_lazy("Hours aloft and the weather chart is now mostly a diary. Landing was a well-earned one."),
        gettext_lazy(
            "Navigators on three continents would admire the fuel planning. The coffee flask is empty, naturally."
        ),
    ),
    "sortie_limped_home": (
        gettext_lazy("It still flew, mostly out of politeness. Well landed."),
        gettext_lazy("More hole than airplane, and still back on the ground. Hats off."),
        gettext_lazy("The crew chief will have opinions about this one."),
        gettext_lazy("The hydraulics sent their regards, the engine coughed, and the runway came up anyway."),
        gettext_lazy("It brought the pilot home, and that is the only entry the logbook needs to read."),
        gettext_lazy("Held together by good luck and the crew chief's optimism. Both held out."),
    ),
}


# Where each spot shows, for the admin's Quips page (plain words; translatable). Every spot of SPOTS needs one (a test).
SPOT_DESCRIPTIONS: Mapping[str, Label] = {
    "shame_taxi": gettext_lazy("Pilot profile, hall of shame: taxi/takeoff accidents only"),
    "shame_friendly": gettext_lazy("Pilot profile, hall of shame: friendly air kills only"),
    "shame_landing": gettext_lazy("Pilot profile, hall of shame: botched landings only"),
    "shame_both": gettext_lazy("Pilot profile, hall of shame: taxi/takeoff accidents and friendly air kills"),
    "shame_taxi_landing": gettext_lazy("Pilot profile, hall of shame: taxi/takeoff accidents and botched landings"),
    "shame_friendly_landing": gettext_lazy("Pilot profile, hall of shame: friendly air kills and botched landings"),
    "shame_all": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly air and ground kills, botched landings"
    ),
    "shame_own_ground": gettext_lazy("Pilot profile, hall of shame: friendly ground kills only"),
    "shame_friendly_own_ground": gettext_lazy(
        "Pilot profile, hall of shame: friendly air kills and friendly ground kills"
    ),
    "shame_taxi_own_ground": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents and friendly ground kills"
    ),
    "shame_own_ground_landing": gettext_lazy(
        "Pilot profile, hall of shame: friendly ground kills and botched landings"
    ),
    "shame_both_own_ground": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly air kills and friendly ground kills"
    ),
    "shame_friendly_own_ground_landing": gettext_lazy(
        "Pilot profile, hall of shame: friendly air kills, friendly ground kills, botched landings"
    ),
    "shame_taxi_own_ground_landing": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly ground kills, botched landings"
    ),
    "shame_taxi_friendly_landing": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly air kills and botched landings"
    ),
    "shame_taxi_p90": gettext_lazy("Pilot profile, hall of shame: taxi/takeoff accidents among the top 10% of pilots"),
    "shame_friendly_p90": gettext_lazy("Pilot profile, hall of shame: friendly air kills among the top 10% of pilots"),
    "shame_landing_p90": gettext_lazy("Pilot profile, hall of shame: botched landings among the top 10% of pilots"),
    "shame_both_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents and friendly air kills, both in the top 10%"
    ),
    "shame_taxi_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents and botched landings, both in the top 10%"
    ),
    "shame_friendly_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: friendly air kills and botched landings, both in the top 10%"
    ),
    "shame_all_p90": gettext_lazy("Pilot profile, hall of shame: all four, among the top 10% of pilots"),
    "shame_own_ground_p90": gettext_lazy(
        "Pilot profile, hall of shame: friendly ground kills among the top 10% of pilots"
    ),
    "shame_friendly_own_ground_p90": gettext_lazy(
        "Pilot profile, hall of shame: friendly air kills and friendly ground kills, both in the top 10%"
    ),
    "shame_taxi_own_ground_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents and friendly ground kills, both in the top 10%"
    ),
    "shame_own_ground_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: friendly ground kills and botched landings, both in the top 10%"
    ),
    "shame_both_own_ground_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly air and ground kills, in the top 10%"
    ),
    "shame_friendly_own_ground_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: friendly air kills, friendly ground kills and botched landings, in the top 10%"
    ),
    "shame_taxi_own_ground_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly ground kills, botched landings, in the top 10%"
    ),
    "shame_taxi_friendly_landing_p90": gettext_lazy(
        "Pilot profile, hall of shame: taxi/takeoff accidents, friendly air kills and botched landings, in the top 10%"
    ),
    "shame_clean": gettext_lazy("Pilot profile, hall of shame: clean sheet"),
    "top_pilot": gettext_lazy("Home page: under the top pilots of the last mission"),
    "nobody_scored": gettext_lazy("Home page: the last mission had no kills"),
    "tour_empty": gettext_lazy("Lists of a tour without sorties: fresh start"),
    "sortie_captured": gettext_lazy("Sortie: the pilot was captured"),
    "sortie_ditched": gettext_lazy("Sortie: ditched (forced landing)"),
    "sortie_crashed": gettext_lazy("Sortie: crashed by the pilot's own doing, nobody else damaged the aircraft"),
    "sortie_strafed": gettext_lazy("Sortie: destroyed on the ramp before takeoff"),
    "sortie_strafed_landed": gettext_lazy("Sortie: landed, then destroyed on the ground"),
    "sortie_aa": gettext_lazy("Sortie: shot down by flak"),
    "sortie_friendly_fire": gettext_lazy("Sortie: shot down a friendly aircraft"),
    "sortie_friendly_ground": gettext_lazy("Sortie: destroyed friendly ground targets"),
    "sortie_friendly_both": gettext_lazy("Sortie: destroyed friendly aircraft and ground targets"),
    "sortie_taxi": gettext_lazy("Sortie: taxi or takeoff accident"),
    "sortie_botched_landing": gettext_lazy("Sortie: botched landing"),
    "sortie_ace": gettext_lazy("Sortie: three or more air kills"),
    "sortie_ai_gunner": gettext_lazy("Sortie: shot down by a bomber's AI gunner"),
    "sortie_bomber_hunter": gettext_lazy("Sortie: two or more bomber kills"),
    "sortie_first_blood": gettext_lazy("Sortie: the first kill of the mission"),
    "sortie_stolen_kills": gettext_lazy("Sortie: many air assists, few kills"),
    "sortie_stolen_ground": gettext_lazy("Sortie: many ground assists, few ground kills"),
    "sortie_battered_victor": gettext_lazy("Sortie: landed badly damaged, with kills"),
    "sortie_ground_pounder": gettext_lazy("Sortie: 70 or more ground kills"),
    "sortie_quick_kill": gettext_lazy("Sortie: first kill within seven minutes of takeoff"),
    "sortie_marathon": gettext_lazy("Sortie: an hour or more in the air"),
    "sortie_limped_home": gettext_lazy("Sortie: landed badly damaged"),
}


def pick(spot: str, seed: object) -> Label:
    """The variant of `spot` that `seed` selects, always the same for the same pair (SHA-256, not Python's per-process
    `hash`). Raises `KeyError` for an unknown spot, so a typo in a template fails loudly."""
    variants = SPOTS[spot]
    digest = hashlib.sha256(f"{spot}:{seed}".encode()).digest()
    return variants[int.from_bytes(digest[:8], "big") % len(variants)]


def sortie_spots(sortie: PlayerSortie, highlights: Highlights | None = None) -> Iterator[str]:
    """Every spot a sortie qualifies for, most notable first; nothing for the ordinary ones (and for gunner sorties,
    whose numbers the log credits to the pilot). A caller whose first spot has no quip (the admin switched it off or
    left its pool empty, FR-WEB-23) falls through to the next one, so a first-blood sortie with three kills still gets
    its ace line. The order (accidents and losses first, then the rarest achievements, then the broader ones):

    taxi accident, botched landing, friendly fire (aircraft, ground targets or both), captured, shot down by an AI
    gunner, ditched, strafed on the ground (after a landing or before takeoff), flak, crashed, bomber hunter, first
    blood, ace, stolen kills, stolen ground targets, battered victor, limped home, ground pounder, quick first kill,
    marathon.

    `highlights` carries what only the heavy columns know (bomber kills, time to the first kill, damage by others);
    without it those three spots are skipped."""
    if sortie.role == "gunner":
        return
    if sortie.taxi_accident:
        yield "sortie_taxi"
    if sortie.botched_landing:
        yield "sortie_botched_landing"
    if sortie.friendly_kills_air and sortie.friendly_kills_ground:
        yield "sortie_friendly_both"
    elif sortie.friendly_kills_ground:
        yield "sortie_friendly_ground"
    elif sortie.friendly_kills:  # aircraft, or a sortie not reprocessed since the split (no kind known)
        yield "sortie_friendly_fire"
    if sortie.is_captured or sortie.pilot_status == "captured":
        yield "sortie_captured"
    if sortie.outcome == "shot_down" and sortie.loss_class == "ai_gunner":
        yield "sortie_ai_gunner"
    if sortie.outcome == "ditched":
        yield "sortie_ditched"
    if sortie.strafed_on_ground:
        yield "sortie_strafed_landed" if sortie.landings else "sortie_strafed"
    if sortie.outcome == "shot_down" and sortie.loss_class == "aaa":
        yield "sortie_aa"
    # `loss_cause` alone is not enough: a shot-up aircraft that fails its landing is crashed / self too (OQ-112)
    crash = sortie.outcome == "crashed" and sortie.loss_cause == "self" and not sortie.taxi_accident
    if crash and highlights is not None and not highlights.damaged_by_others:
        yield "sortie_crashed"
    if highlights is not None and highlights.bomber_kills >= BOMBER_KILLS_MIN:
        yield "sortie_bomber_hunter"
    if sortie.first_blood:
        yield "sortie_first_blood"
    if sortie.kills_air >= MULTI_KILL_MIN:
        yield "sortie_ace"
    if sortie.assists_air >= STOLEN_ASSISTS_MIN.get(sortie.kills_air, STOLEN_ASSISTS_MIN_MORE_KILLS):
        yield "sortie_stolen_kills"
    if (
        sortie.assists_ground >= STOLEN_GROUND_ASSISTS_MIN
        and sortie.assists_ground >= sortie.kills_ground
        and sortie.kills_ground < GROUND_KILLS_MIN
    ):
        yield "sortie_stolen_ground"
    landed_damaged = sortie.outcome == "landed" and sortie.landing_damage >= BADLY_DAMAGED
    if landed_damaged and sortie.kills_air + sortie.kills_ground >= BATTERED_KILLS_MIN:
        yield "sortie_battered_victor"
    if landed_damaged:
        yield "sortie_limped_home"
    if sortie.kills_ground >= GROUND_KILLS_MIN:
        yield "sortie_ground_pounder"
    if highlights is not None and highlights.first_kill_s is not None and highlights.first_kill_s <= QUICK_KILL_S:
        yield "sortie_quick_kill"
    if sortie.flight_time_s >= MARATHON_S:
        yield "sortie_marathon"


def stat_marks_totals(stats: Counters) -> stat_marks.Totals:
    """The counters the stat-mark metrics are made of, from a `Player` / `PlayerTour` row."""
    return stat_marks.Totals(
        sorties=stats.sorties,
        deaths=stats.deaths,
        captures=stats.captures,
        planes_lost=stats.planes_lost,
        kills_air=stats.kills_air,
        kills_air_pvp=stats.kills_air_pvp,
        kills_ground=stats.kills_ground,
        flight_time_s=stats.flight_time_s,
        taxi_accidents=stats.taxi_accidents,
        botched_landings=stats.botched_landings,
        friendly_kills_air=stats.friendly_kills_air,
        friendly_kills_ground=stats.friendly_kills_ground,
        time_on_target_s=stats.time_on_target_s,
        # Player and PlayerTour rows carry the scores, other Counters rows don't
        score_air=getattr(stats, "score_air", 0.0),
        score_ground=getattr(stats, "score_ground", 0.0),
        score_ground_attack=getattr(stats, "score_ground_attack", 0.0),
        flight_time_air_s=stats.flight_time_air_s,
        kills_intercept=stats.kills_intercept,
        kills_tank_attack=stats.kills_tank_attack,
        attack_sorties=stats.attack_sorties,
        sorties_underdog=stats.sorties_underdog,
    )


def _is_top(metric: stat_marks.Metric, stats: Counters, marks: Mapping[str, StatThreshold]) -> bool:
    """Above the p90 of the pilots with enough sorties (never for a pilot under that minimum, or a scope without
    thresholds)."""
    limits = marks.get(metric)
    if limits is None or stats.sorties < limits.min_sorties:
        return False
    value = stat_marks.metric_value(metric, stat_marks_totals(stats))
    found = stat_marks.Thresholds(
        limits.p10, limits.p25, limits.p50, limits.p75, limits.p90, limits.p95, limits.p99, limits.population
    )
    return stat_marks.band(value, found) in ("top1", "top5", "top10")  # above p90


# The hall-of-shame spot of each set of incident kinds: (taxi, friendly air kills, friendly ground kills, botched
# landing). The older keys without "ground" mean friendly AIR kills only (stored admin choices go by key).
SHAME_SPOTS: Mapping[tuple[bool, bool, bool, bool], str] = {
    (True, False, False, False): "shame_taxi",
    (False, True, False, False): "shame_friendly",
    (False, False, False, True): "shame_landing",
    (True, True, False, False): "shame_both",
    (True, False, False, True): "shame_taxi_landing",
    (False, True, False, True): "shame_friendly_landing",
    (True, True, True, True): "shame_all",
    (False, False, True, False): "shame_own_ground",
    (False, True, True, False): "shame_friendly_own_ground",
    (True, False, True, False): "shame_taxi_own_ground",
    (False, False, True, True): "shame_own_ground_landing",
    (True, True, True, False): "shame_both_own_ground",
    (False, True, True, True): "shame_friendly_own_ground_landing",
    (True, False, True, True): "shame_taxi_own_ground_landing",
    (True, True, False, True): "shame_taxi_friendly_landing",
}


def shame_spot(stats: Counters, marks: Mapping[str, StatThreshold]) -> str:
    """The profile's hall-of-shame spot (doc 13): which incidents the pilot has (taxi accidents, friendly aircraft shot
    down, friendly ground kills, botched landings: 16 cases, `SHAME_SPOTS` and the clean sheet), and a
    separate, gentler `_p90` spot for those whose rate per sortie is above the p90 of the pilots with enough sorties
    (`marks`, the thresholds of the scope `stats` belongs to). Only the incident kinds the pilot is in the top 10% for
    are named in a p90 spot."""
    taxi, air, ground = stats.taxi_accidents > 0, stats.friendly_kills_air > 0, stats.friendly_kills_ground > 0
    botched = stats.botched_landings > 0
    kinds = (taxi, air, ground, botched)
    top = (
        taxi and _is_top("taxi_per_sortie", stats, marks),
        air and _is_top("friendly_air_rate", stats, marks),
        ground and _is_top("friendly_ground_rate", stats, marks),
        botched and _is_top("botched_per_sortie", stats, marks),
    )
    if any(top):
        return f"{SHAME_SPOTS[top]}_p90"
    return SHAME_SPOTS.get(kinds, "shame_clean")
