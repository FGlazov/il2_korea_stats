"""Sorties in which nothing happened are not stored (doc 13, "Sorties without anything in them"; maintainer
2026-11-30): no sortie row, no count anywhere, and no player for somebody who only ever spawned and left."""

from dataclasses import replace

import pytest

from il2ks.core.replay.result import MissionResult, SortieResult
from il2ks.db.models import Mission, Player, PlayerMission, PlayerSortie, PlayerTour
from tests.factories import account, meta, mission, save, sortie

pytestmark = pytest.mark.django_db


def _result(*, second_is_uneventful: bool) -> MissionResult:
    """Player 1 flies twice; the second sortie, and player 2's only one, never leave the ground."""
    quiet = _parked(1, 1, spawn_tick=60_000, end_tick=61_000)
    spectator = _parked(2, 2, coalition=2, aircraft_type="F-86A-5")
    return mission(
        (
            sortie(0, 1, kills_ground=2),
            replace(quiet, uneventful=second_is_uneventful),
            replace(spectator, uneventful=True),
        )
    )


def _parked(
    index: int,
    player: int,
    *,
    coalition: int = 1,
    aircraft_type: str = "F-51D",
    spawn_tick: int = 0,
    end_tick: int = 1_000,
) -> SortieResult:
    return sortie(
        index,
        player,
        coalition=coalition,
        aircraft_type=aircraft_type,
        spawn_tick=spawn_tick,
        end_tick=end_tick,
        outcome="not_taken_off",
        flight_time_s=0.0,
        rounds_fired=0,
    )


def test_an_uneventful_sortie_is_not_stored_and_not_counted() -> None:
    m = save(_result(second_is_uneventful=True))
    stored = PlayerSortie.objects.filter(mission=m)
    assert [(s.account_uuid, s.outcome) for s in stored] == [(account(1), "landed")]
    assert (m.sorties_total, m.players_total) == (1, 1)
    assert PlayerMission.objects.get(mission=m).sorties == 1
    assert [t.sorties for t in PlayerTour.objects.all()] == [1]


def test_a_player_who_only_spawned_and_left_gets_no_profile() -> None:
    save(_result(second_is_uneventful=True))
    assert list(Player.objects.values_list("account_uuid", flat=True)) == [account(1)]


def test_a_reingest_removes_the_rows_an_older_version_stored() -> None:
    """The same mission saved before the rule existed (every sortie stored), then again."""
    before = mission(tuple(replace(s, uneventful=False) for s in _result(second_is_uneventful=True).sorties))
    m = save(before)
    assert (PlayerSortie.objects.filter(mission=m).count(), m.sorties_total) == (3, 3)
    kept = PlayerSortie.objects.get(mission=m, outcome="landed").pk

    m = save(_result(second_is_uneventful=True))
    assert list(PlayerSortie.objects.filter(mission=m).values_list("pk", flat=True)) == [kept]
    assert Mission.objects.get(pk=m.pk).sorties_total == 1
    assert list(PlayerMission.objects.filter(mission=m).values_list("player__account_uuid", "sorties")) == [
        (account(1), 1)
    ]
    # The player whose only sortie went keeps the row with empty totals, like every player whose sorties vanish on a
    # re-ingest (FR-WEB-13: the URL stays): no sortie count means no place in any list.
    left = Player.objects.get(account_uuid=account(2))
    assert (left.sorties, left.flight_time_s) == (0, 0.0)
    assert not PlayerTour.objects.filter(player=left, sorties__gt=0).exists()


def test_a_player_with_sorties_in_another_mission_keeps_those() -> None:
    save(mission((sortie(0, 2, coalition=2),)), meta("2026-09-20_10-00-00"))
    save(mission(tuple(replace(s, uneventful=False) for s in _result(second_is_uneventful=True).sorties)))
    save(_result(second_is_uneventful=True))
    assert Player.objects.get(account_uuid=account(2)).sorties == 1


def test_a_parked_sortie_with_something_in_it_stays() -> None:
    m = save(_result(second_is_uneventful=False))
    assert PlayerSortie.objects.filter(mission=m, player__account_uuid=account(1)).count() == 2
    assert m.sorties_total == 2
