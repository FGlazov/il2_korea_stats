"""Stat marks (FR-WEB-22): percentiles, bands and the `{% stat_mark %}` tag, without a database."""

from dataclasses import replace

import pytest
from django.template import Context, Template

from il2ks.core.stat_marks import (
    METRICS,
    MIN_POPULATION,
    MarkRules,
    Thresholds,
    Totals,
    amount,
    band,
    histogram_thresholds,
    merge_histograms,
    metric_value,
    percentile,
    thresholds,
)
from il2ks.db.models import Player, PlayerSortie, PlayerTour, SortieThreshold, StatThreshold
from il2ks.queries.players import EloShown
from il2ks.web.sortie_view import sortie_marks

LIMITS = Thresholds(p10=0.1, p25=0.2, p50=0.5, p75=0.7, p90=0.9, p95=0.95, p99=0.99, population=100)


# --- percentiles ---------------------------------------------------------------------------------------------------
def test_percentile_interpolates_between_neighbours() -> None:
    values = [1.0, 2.0, 3.0, 4.0, 5.0]
    assert percentile(values, 0) == 1.0
    assert percentile(values, 50) == 3.0
    assert percentile(values, 100) == 5.0
    assert percentile(values, 25) == 2.0
    assert percentile([1.0, 2.0], 90) == pytest.approx(1.9)


def test_percentile_of_one_value_and_of_nothing() -> None:
    assert percentile([7.0], 90) == 7.0
    with pytest.raises(ValueError, match="nothing"):
        percentile([], 50)


def test_all_equal_values_give_equal_thresholds() -> None:
    found = thresholds([0.5] * MIN_POPULATION)
    assert found == Thresholds(0.5, 0.5, 0.5, 0.5, 0.5, 0.5, 0.5, MIN_POPULATION)


def test_ties_and_undefined_values() -> None:
    values: list[float | None] = [0.0] * 15 + [1.0] * 10 + [None] * 5
    found = thresholds(values)
    assert found is not None
    assert found.population == 25  # undefined values are left out
    assert (found.p10, found.p50, found.p90) == (0.0, 0.0, 1.0)


def test_small_population_has_no_thresholds() -> None:
    assert thresholds([float(i) for i in range(MIN_POPULATION - 1)]) is None
    assert thresholds([float(i) for i in range(MIN_POPULATION)]) is not None
    assert thresholds([None] * 50) is None


def test_unsorted_input_is_fine() -> None:
    found = thresholds([float(i) for i in reversed(range(MIN_POPULATION))])
    assert found is not None
    assert found.p50 == pytest.approx((MIN_POPULATION - 1) / 2)


# --- metrics -------------------------------------------------------------------------------------------------------
TOTALS = Totals(
    sorties=40, deaths=10, planes_lost=8, kills_air=20, kills_ground=60, flight_time_s=7200.0, kills_air_pvp=20
)


def test_metric_values_follow_the_page_ratios() -> None:
    assert metric_value("survival", TOTALS) == 0.75
    assert metric_value("kd", TOTALS) == 2.0
    assert metric_value("kl", TOTALS) == 2.5
    assert metric_value("air_per_sortie", TOTALS) == 0.5
    assert metric_value("air_per_hour", TOTALS) == 10.0
    assert metric_value("ground_per_sortie", TOTALS) == 1.5


def test_underdog_share_is_per_counted_sortie() -> None:
    """Side balance (OQ-134): the share of the counted sorties flown for the side with fewer pilots."""
    assert metric_value("underdog_share", replace(TOTALS, sorties=20, sorties_underdog=5)) == 0.25
    assert metric_value("underdog_share", Totals(0, 0, 0, 0, 0, 0.0)) is None
    assert amount("underdog_share", replace(TOTALS, sorties=20)) == 20


def test_incident_rates_are_per_sortie() -> None:
    assert metric_value("taxi_per_sortie", TOTALS) == 0.0
    busy = Totals(40, 0, 0, 0, 0, 0.0, taxi_accidents=4, friendly_kills_air=2, friendly_kills_ground=1)
    assert metric_value("taxi_per_sortie", busy) == 0.1
    assert metric_value("friendly_air_rate", busy) == 0.05
    assert metric_value("friendly_ground_rate", busy) == 0.025
    for metric in ("friendly_air_rate", "friendly_ground_rate"):
        assert metric_value(metric, Totals(0, 0, 0, 0, 0, 0.0)) is None


def test_undefined_where_the_page_shows_a_dash() -> None:
    flawless = Totals(sorties=30, deaths=0, planes_lost=0, kills_air=5, kills_ground=0, flight_time_s=0.0)
    assert metric_value("kd", flawless) is None
    assert metric_value("kl", flawless) is None
    assert metric_value("air_per_hour", flawless) is None
    assert metric_value("survival", flawless) == 1.0


# --- bands ---------------------------------------------------------------------------------------------------------
@pytest.mark.parametrize(
    ("value", "expected"),
    [
        (0.995, "top1"),
        (0.99, "top5"),
        (0.96, "top5"),
        (0.95, "top10"),
        (0.92, "top10"),
        (0.9, "top25"),
        (0.8, "top25"),
        (0.7, None),
        (0.5, None),
        (0.0, None),
        (None, None),
    ],
)
def test_band_is_strictly_above_the_threshold(value: float | None, expected: str | None) -> None:
    """At the threshold itself nobody is marked: the claim "better than 9 in 10" must stay true with ties."""
    assert band(value, LIMITS) == expected


def test_low_values_are_never_marked() -> None:
    assert band(0.0, LIMITS) is None
    assert band(LIMITS.p10 - 0.05, LIMITS) is None


# --- the template tag ----------------------------------------------------------------------------------------------
def _threshold(metric: str, **overrides: float) -> StatThreshold:
    values = {"p10": 0.1, "p25": 0.2, "p50": 0.5, "p75": 0.7, "p90": 0.9, "p95": 0.95, "p99": 0.99, **overrides}
    return StatThreshold(metric=metric, min_sorties=20, population=100, **values)


def _render(source: str, player: Player, marks: dict[str, StatThreshold]) -> str:
    return Template("{% load il2ks %}" + source).render(Context({"stats": player, "marks": marks})).strip()


def _player(sorties: int, deaths: int) -> Player:
    return Player(sorties=sorties, deaths=deaths)


MARKS = {"survival": _threshold("survival")}


@pytest.mark.parametrize(
    ("deaths", "tier", "text", "claim"),
    [
        (0, "top1", "Top 1%", "Better than 99 in 100."),  # 100% survival: above p99
        (4, "top5", "Top 5%", "Better than 19 in 20."),  # 96%
        (8, "top10", "Top 10%", "Better than 9 in 10."),  # 92%
        (20, "top25", "Top 25%", "Better than 3 in 4."),  # 80%
    ],
)
def test_each_tier_renders_its_own_badge_with_text_and_tooltip(deaths: int, tier: str, text: str, claim: str) -> None:
    html = _render('{% stat_mark "survival" %}', _player(sorties=100, deaths=deaths), MARKS)
    assert f"stat-mark--{tier}" in html
    assert f">{text}<" in html
    assert claim in html
    assert "Compared with pilots who have at least 20 sorties." in html


def test_middle_and_low_values_render_nothing() -> None:
    assert _render('{% stat_mark "survival" %}', _player(sorties=100, deaths=50), MARKS) == ""  # 50%
    assert _render('{% stat_mark "survival" %}', _player(sorties=100, deaths=95), MARKS) == ""  # 5%: never shamed


def test_under_the_minimum_gets_no_mark_but_a_note() -> None:
    player = _player(sorties=5, deaths=0)
    assert _render('{% stat_mark "survival" %}', player, MARKS) == ""
    note = _render("{% stat_mark_note %}", player, MARKS)
    assert "from 20 sorties on" in note
    assert _render("{% stat_mark_note %}", _player(sorties=50, deaths=0), MARKS) == ""


def test_no_thresholds_no_marks_no_note() -> None:
    player = _player(sorties=100, deaths=0)
    assert _render('{% stat_mark "survival" %}', player, {}) == ""
    assert _render("{% stat_mark_note %}", player, {}) == ""
    assert _render('{% stat_mark "kd" %}', player, MARKS) == ""  # this metric has no row


def test_no_stats_renders_nothing() -> None:
    html = Template('{% load il2ks %}{% stat_mark "survival" %}{% stat_mark_note %}').render(
        Context({"stats": None, "marks": MARKS})
    )
    assert html.strip() == ""


# --- score and Elo marks (2026-10-04) --------------------------------------------------------------------------------
def test_score_and_elo_metric_values() -> None:
    totals = Totals(
        sorties=10,
        deaths=0,
        planes_lost=0,
        kills_air=0,
        kills_ground=0,
        flight_time_s=0,
        score_air=120.0,
        score_ground=80.0,
        score_ground_attack=60.0,
        time_on_target_s=1800.0,
        elo_prop=1620.0,
        elo_prop_games=7,
    )
    assert metric_value("air_score", totals) == 120.0
    assert metric_value("ground_score", totals) == 80.0
    assert metric_value("ground_score_hour", totals) == 120.0
    assert metric_value("elo_prop", totals) == 1620.0
    assert metric_value("elo_jet", totals) is None  # no rated jet games: the dash
    assert metric_value("ground_score_hour", replace(totals, time_on_target_s=0.0)) is None


def test_every_metric_key_fits_the_column() -> None:
    assert all(len(metric) <= 24 for metric in METRICS)


def test_each_metric_has_its_own_minimum() -> None:
    rules = MarkRules(min_sorties=20, min_elo_games=5, min_time_on_target_s=600.0)
    assert rules.minimum("air_score") == 20
    assert (rules.minimum("elo_jet"), rules.minimum("elo_prop")) == (5, 5)
    assert rules.minimum("ground_score_hour") == 600
    assert MarkRules(min_elo_games=0).minimum("elo_jet") == 1  # like the boards: at least one rated game
    totals = Totals(0, 0, 0, 0, 0, 0.0, time_on_target_s=599.0, elo_jet_games=5)
    assert amount("ground_score_hour", totals) < rules.minimum("ground_score_hour")
    assert amount("elo_jet", totals) >= rules.minimum("elo_jet")
    assert amount("elo_prop", totals) < rules.minimum("elo_prop")


def test_elo_mark_uses_the_elo_of_the_scope_also_when_stats_is_a_tour_row() -> None:
    marks = {
        "elo_jet": _threshold(
            "elo_jet", p10=1400.0, p25=1450.0, p50=1500.0, p75=1550.0, p90=1600.0, p95=1750.0, p99=1800.0
        )
    }
    marks["elo_jet"].min_sorties = 5  # encounters for an Elo row
    elo = EloShown(elo_jet=1700.0, elo_jet_games=6)
    source = '{% load il2ks %}{% stat_mark "elo_jet" %}'
    html = Template(source).render(Context({"stats": PlayerTour(sorties=1), "elo": elo, "marks": marks}))
    assert "Top 10%" in html
    assert "at least 5 encounters" in html
    few = EloShown(elo_jet=1700.0, elo_jet_games=4)
    stats = Player(sorties=1)
    assert Template(source).render(Context({"stats": stats, "elo": few, "marks": marks})).strip() == ""


def test_ground_score_hour_mark_needs_the_time_on_target() -> None:
    marks = {"ground_score_hour": _threshold("ground_score_hour", p10=10.0, p25=20.0, p50=30.0, p75=40.0, p90=50.0)}
    marks["ground_score_hour"].min_sorties = 600  # seconds on target
    source = '{% load il2ks %}{% stat_mark "ground_score_hour" %}'
    good = Player(sorties=1, score_ground_attack=100.0, time_on_target_s=1800.0)  # 200 per hour
    assert "at least 10 minutes on target" in Template(source).render(Context({"stats": good, "marks": marks}))
    brief = Player(sorties=1, score_ground_attack=100.0, time_on_target_s=300.0)
    assert Template(source).render(Context({"stats": brief, "marks": marks})).strip() == ""


def test_note_ignores_elo_and_time_rows() -> None:
    elo = _threshold("elo_jet")
    elo.min_sorties = 5
    marks = {"elo_jet": elo, "air_score": _threshold("air_score")}
    assert "from 20 sorties on" in _render("{% stat_mark_note %}", _player(sorties=3, deaths=0), marks)


# --- the Top 5% and Top 1% tiers (2026-10-05) ---------------------------------------------------------------------
def test_four_tiers_sit_at_the_25_10_5_and_1_percent_cuts() -> None:
    """Values 1..101: the type-7 percentile of q is 1 + 100 * q / 100, so the cuts are exactly 76, 91, 96 and 100."""
    found = thresholds([float(i) for i in range(1, 102)])
    assert found is not None
    assert (found.p75, found.p90, found.p95, found.p99) == (76.0, 91.0, 96.0, 100.0)
    assert [band(v, found) for v in (76.0, 77.0, 91.0, 92.0, 96.0, 97.0, 100.0, 101.0)] == [
        None,
        "top25",
        "top25",
        "top10",
        "top10",
        "top5",
        "top5",
        "top1",
    ]


def test_ties_at_a_cut_never_share_the_tier() -> None:
    """Half the field on the maximum: the value equals every cut, so nobody gets a mark they would share with half the
    pilots (strictly above, like the 10% and 25% tiers)."""
    found = thresholds([0.0] * 10 + [5.0] * 10)
    assert found is not None
    assert (found.p75, found.p90, found.p95, found.p99) == (5.0, 5.0, 5.0, 5.0)
    assert band(5.0, found) is None
    assert band(6.0, found) == "top1"


def test_histogram_thresholds_equal_the_sorted_value_thresholds() -> None:
    values = [0.0] * 60 + [1.0] * 25 + [2.0] * 9 + [3.0] * 4 + [7.0] * 2
    histogram: dict[int, int] = {}
    for value in values:
        histogram[int(value)] = histogram.get(int(value), 0) + 1
    assert histogram_thresholds(histogram) == thresholds(values)
    assert histogram_thresholds({0: MIN_POPULATION - 1}) is None
    assert histogram_thresholds({}) is None


def test_histograms_add_up_to_the_union_population() -> None:
    tour_a, tour_b = {0: 30, 1: 5}, {0: 10, 2: 4}
    merged = merge_histograms([tour_a, tour_b])
    assert merged == {0: 40, 1: 5, 2: 4}
    assert histogram_thresholds(merged) == thresholds([0.0] * 40 + [1.0] * 5 + [2.0] * 4)


def _population(all_time: bool, metric: str, p75: float, p90: float, p95: float, p99: float) -> SortieThreshold:
    return SortieThreshold(
        tour_id=None if all_time else 1, metric=metric, population=500, p75=p75, p90=p90, p95=p95, p99=p99
    )


def test_sortie_marks_pick_the_better_tier_of_tour_and_all_time() -> None:
    populations = {
        ("air_kills", False): _population(False, "air_kills", 0, 0, 1, 3),
        ("air_kills", True): _population(True, "air_kills", 0, 1, 2, 4),
    }
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=2), populations) == {"air_kills": ("top5", False)}
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=4), populations) == {"air_kills": ("top1", False)}
    # a tie between the scopes goes to the tour; a better all-time tier wins
    populations["air_kills", False] = _population(False, "air_kills", 0, 1, 2, 5)
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=5), populations) == {"air_kills": ("top1", True)}
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=3), populations) == {"air_kills": ("top5", False)}
    populations["air_kills", False] = _population(False, "air_kills", 9, 9, 9, 9)
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=3), populations) == {"air_kills": ("top5", True)}


def test_sortie_marks_need_a_pilot_a_value_above_zero_and_a_population() -> None:
    populations = {("air_kills", False): SortieThreshold(tour_id=1, metric="air_kills", population=500)}  # cuts 0
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=0), populations) == {}
    assert sortie_marks(PlayerSortie(role="gunner", kills_air=3), populations) == {}
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=3), {}) == {}
    assert sortie_marks(PlayerSortie(role="pilot", kills_air=1, kills_ground=9), populations) == {
        "air_kills": ("top1", False)
    }


def test_sortie_mark_tag_names_the_tier_and_the_population() -> None:
    source = '{% load il2ks %}{% sortie_mark marks "air_kills" %}'
    tour = Template(source).render(Context({"marks": {"air_kills": ("top5", False)}}))
    assert "stat-mark--top5" in tour
    assert ">Top 5%<" in tour
    assert "Better than 19 in 20. Compared with all counted pilot sorties of this tour." in tour
    forever = Template(source).render(Context({"marks": {"air_kills": ("top1", True)}}))
    assert "stat-mark--top1" in forever
    assert "Compared with all counted pilot sorties of all time." in forever
    assert Template(source).render(Context({"marks": {}})).strip() == ""
    assert Template(source).render(Context({})).strip() == ""


def test_kd_counts_captures_as_lost_lives() -> None:
    """Maintainer 2026-12-06: K/D = air kills / (deaths + captures), as in il2_stats; a pilot only ever captured has a
    K/D, not a dash."""
    captured = Totals(
        sorties=40,
        deaths=2,
        planes_lost=8,
        kills_air=12,
        kills_ground=0,
        flight_time_s=0.0,
        captures=4,
        kills_air_pvp=12,
    )
    assert metric_value("kd", captured) == 2.0
    only_captured = Totals(
        sorties=5, deaths=0, planes_lost=1, kills_air=3, kills_ground=0, flight_time_s=0.0, captures=1, kills_air_pvp=3
    )
    assert metric_value("kd", only_captured) == 3.0


def test_survival_counts_captures_as_lost_lives() -> None:
    """Maintainer 2026-12-07: survival = sorties without a death or a capture, like K/D (a captured pilot is out of
    the fight like a dead one)."""
    captured = Totals(sorties=40, deaths=6, planes_lost=10, kills_air=0, kills_ground=0, flight_time_s=0.0, captures=4)
    assert metric_value("survival", captured) == 0.75


def test_kill_ratios_count_pvp_kills_and_the_twins_count_ai_kills_too() -> None:
    """OQ-38 (maintainer 2026-10-03, applied 2026-12-07): K/D, K/L and air kills per sortie and per hour count PvP air
    kills only; each has an "incl. AI" twin with every air kill. Both divide by the same deaths, losses and time: a
    death to an AI or to flak still counts in the PvP K/D."""
    mixed = Totals(
        sorties=40,
        deaths=8,
        planes_lost=10,
        kills_air=30,
        kills_ground=0,
        flight_time_s=7200.0,
        captures=2,
        kills_air_pvp=10,
    )
    assert metric_value("kd", mixed) == 1.0
    assert metric_value("kd_all", mixed) == 3.0
    assert metric_value("kl", mixed) == 1.0
    assert metric_value("kl_all", mixed) == 3.0
    assert metric_value("air_per_sortie", mixed) == 0.25
    assert metric_value("air_per_sortie_all", mixed) == 0.75
    assert metric_value("air_per_hour", mixed) == 5.0
    assert metric_value("air_per_hour_all", mixed) == 15.0
    assert {"kd_all", "kl_all", "air_per_sortie_all", "air_per_hour_all"} <= set(METRICS)
