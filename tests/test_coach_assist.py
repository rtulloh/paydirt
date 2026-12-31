"""Synthetic regressions for independent coach assist and team identity hints."""
from __future__ import annotations

import itertools
import shutil
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import yaml

from paydirt import computer_ai, team_tendencies
from paydirt import interactive_game as cli
from paydirt.ai_analysis import EasyModeHelper
from paydirt.chart_loader import OffenseChart
from paydirt.computer_ai import ComputerAI
from paydirt.game_engine import PaydirtGameEngine
from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import DefenseType, PlayType, parse_result_string
from paydirt.team_tendencies import DefenseTendencies, OffenseTendencies, TeamTendencies
from tests.game_fixtures import make_sample_game


def make_profile(
    *,
    offense_identity: str = "balanced",
    defense_identity: str = "balanced",
    run_bias: float = 0.0,
    blitz_bias: float = 0.0,
    base_front: str | None = None,
) -> TeamTendencies:
    pass_rate = 0.52 if run_bias == 0 else (0.45 if run_bias > 0 else 0.62)
    first_down_run = 0.52 if run_bias == 0 else (0.62 if run_bias > 0 else 0.42)
    blitz_rate = 0.24 if blitz_bias == 0 else (0.44 if blitz_bias > 0 else 0.17)
    pressure_rate = 0.22 if blitz_bias == 0 else 0.28
    return TeamTendencies(
        season=2026,
        team="Synthetic",
        offense=OffenseTendencies(
            neutral_pass_rate=pass_rate,
            first_down_run_rate=first_down_run,
            proe=0.0,
            run_bias=run_bias,
        ),
        defense=DefenseTendencies(
            blitz_rate=blitz_rate,
            pressure_rate=pressure_rate,
            blitz_bias=blitz_bias,
            base_front=base_front,
        ),
        offense_identity=offense_identity,
        defense_identity=defense_identity,
        is_neutral=False,
    )


def profiled_charts():
    game = make_sample_game()
    human = game.state.home_chart
    opponent = game.state.away_chart
    human.tendencies = make_profile(
        offense_identity="run_first",
        defense_identity="blitz_heavy",
        run_bias=0.8,
        blitz_bias=0.8,
    )
    opponent.tendencies = make_profile(
        offense_identity="pass_first",
        defense_identity="four_man_pressure",
        run_bias=-0.8,
        blitz_bias=-0.7,
    )
    return game, human, opponent


def _ranking_chart() -> OffenseChart:
    """Synthetic chart with clear order plus one sparse limited-data play."""
    high_rows = range(22, 40)
    return OffenseChart(
        short_pass={roll: "10" for roll in range(10, 40)},
        te_short_long={roll: "10" if roll in high_rows else "0" for roll in range(10, 40)},
        draw={roll: "10" if roll in range(24, 40) else "0" for roll in range(10, 40)},
        long_pass={15: "99"},
    )


def _ranking_helper(
    run_bias: float = 0.0, *, coach_assist: str = "full"
) -> EasyModeHelper:
    profile = TeamTendencies()
    if run_bias > 0:
        profile = make_profile(offense_identity="run_first", run_bias=run_bias)
    elif run_bias < 0:
        profile = make_profile(offense_identity="pass_first", run_bias=run_bias)
    chart = SimpleNamespace(
        offense=_ranking_chart(), defense=None, tendencies=profile,
    )
    return EasyModeHelper(chart, coach_assist=coach_assist)


_RANKING_HISTORY_VALUES = {
    "Short": PlayType.SHORT_PASS.value,
    "T/E S/L": PlayType.TE_SHORT_LONG.value,
    "Draw": PlayType.DRAW.value,
    "Long": PlayType.LONG_PASS.value,
}


def _gap_chart() -> OffenseChart:
    """Synthetic chart where passes out-rate runs, like the BAL '25 chart gap."""
    return OffenseChart(
        line_plunge={roll: "10" if roll >= 34 else "0" for roll in range(10, 40)},
        off_tackle={roll: "10" if roll >= 33 else "0" for roll in range(10, 40)},
        end_run={roll: "10" if roll >= 33 else "0" for roll in range(10, 40)},
        draw={roll: "10" if roll >= 34 else "0" for roll in range(10, 40)},
        screen={roll: "10" if roll >= 23 else "0" for roll in range(10, 40)},
        short_pass={roll: "10" if roll >= 21 else "0" for roll in range(10, 40)},
        medium_pass={roll: "10" for roll in range(10, 40)},
        te_short_long={roll: "10" if roll >= 20 else "0" for roll in range(10, 40)},
    )


def _gap_helper(run_bias: float = 0.0) -> EasyModeHelper:
    profile = TeamTendencies()
    if run_bias > 0:
        profile = make_profile(offense_identity="run_first", run_bias=run_bias)
    elif run_bias < 0:
        profile = make_profile(offense_identity="pass_first", run_bias=run_bias)
    chart = SimpleNamespace(
        offense=_gap_chart(), defense=None, tendencies=profile,
    )
    return EasyModeHelper(chart, coach_assist="full")


def _long_pass_chart() -> OffenseChart:
    """Synthetic chart where Long Pass is the clear pre-red-zone leader."""
    return OffenseChart(
        draw={roll: "0" for roll in range(10, 40)},
        short_pass={roll: "0" for roll in range(10, 40)},
        long_pass={roll: "20" for roll in range(10, 40)},
    )


def _long_pass_helper() -> EasyModeHelper:
    chart = SimpleNamespace(
        offense=_long_pass_chart(), defense=None, tendencies=TeamTendencies(),
    )
    return EasyModeHelper(chart, coach_assist="full")


def test_helper_scouting_tip_maps_team_and_opponent_identities() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)

    offense_tip = helper.scouting_tip(is_offense=True).lower()
    assert "run-first offense" in offense_tip
    assert "how to coach it" in offense_tip
    assert "four-man pressure defense" in offense_tip
    assert "pressure" in offense_tip

    defense_tip = helper.scouting_tip(is_offense=False).lower()
    assert "blitz-heavy defense" in defense_tip
    assert "pass-first offense" in defense_tip
    assert "early-down passes" in defense_tip


def test_helper_uses_clear_base_front_advice_for_balanced_defenses() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile(
        defense_identity="balanced", blitz_bias=0.0, base_front="4-3",
    )
    opponent.tendencies = make_profile(
        offense_identity="balanced",
        defense_identity="balanced",
        blitz_bias=0.0,
        base_front="3-4",
    )
    helper = EasyModeHelper(human, opponent)

    offense_tip = helper.scouting_tip(is_offense=True)
    defense_tip = helper.scouting_tip(is_offense=False)

    assert "Opponent defense: Base 3-4, balanced defense:" in offense_tip
    assert "four-linebacker front" in offense_tip
    assert "pressure from the second level" in offense_tip
    assert "Your defense: Base 4-3, balanced defense:" in defense_tip
    assert "four-man front" in defense_tip
    assert "nickel" in defense_tip


def test_balanced_defenses_without_base_front_keep_legacy_advice() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile(defense_identity="balanced", blitz_bias=0.0)
    opponent.tendencies = make_profile(defense_identity="balanced", blitz_bias=0.0)
    helper = EasyModeHelper(human, opponent)

    offense_tip = helper.scouting_tip(is_offense=True)
    defense_tip = helper.scouting_tip(is_offense=False)

    assert "No strong defensive tendency; stay situational." in offense_tip
    assert "Balanced defense; match the situation." in defense_tip


def test_base_front_keeps_stronger_rate_identity_advice() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile(
        defense_identity="blitz_heavy", blitz_bias=0.8, base_front="3-4",
    )
    opponent.tendencies = make_profile(
        defense_identity="four_man_pressure", blitz_bias=-0.7, base_front="4-3",
    )
    helper = EasyModeHelper(human, opponent)

    offense_tip = helper.scouting_tip(is_offense=True).lower()
    defense_tip = helper.scouting_tip(is_offense=False).lower()

    assert "opponent defense: base 4-3, four-man pressure defense" in offense_tip
    assert "front generates pressure without extra rushers" in offense_tip
    assert "your defense: base 3-4, blitz-heavy defense" in defense_tip
    assert "blitz-heavy package" in defense_tip


def test_helper_uses_base_front_advice_when_rate_identity_is_unknown() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = TeamTendencies(
        season=2026,
        team="Synthetic",
        defense=DefenseTendencies(base_front="4-3"),
        is_neutral=False,
    )
    helper = EasyModeHelper(human, opponent)

    defense_tip = helper.scouting_tip(is_offense=False)

    assert "Your defense: Base 4-3." in defense_tip
    assert "four-man front" in defense_tip
    assert "Balanced defense; match the situation." not in defense_tip


def test_helper_neutral_profiles_keep_prior_behavior() -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    assert helper.scouting_tip(is_offense=True) == ""
    assert helper.scouting_tip(is_offense=False) == ""
    assert helper.suggest_defense(1, 10) == "A"
    assert helper.warn_danger(1, 10) == ""
    assert helper.observed_blitz_rate() is None


@pytest.mark.parametrize(
    ("down", "distance", "expected"),
    [
        (1, 10, "A"),
        (1, 2, "B"),
        (2, 8, "D"),
        (3, 10, "E"),
    ],
)
def test_neutral_profile_defense_recommendation_keeps_situational_default(
    down: int, distance: int, expected: str
) -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    assert helper.suggest_defense(down, distance) == expected


def test_opponent_identity_keeps_run_first_early_downs_standard() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)
    assert helper.suggest_defense(1, 10) == "A"
    assert helper.suggest_defense(3, 10) == "E"

    opponent.tendencies = make_profile(offense_identity="pass_first", run_bias=-0.8)
    helper = EasyModeHelper(human, opponent)
    assert helper.suggest_defense(1, 10) == "D"
    assert helper.suggest_defense(3, 1) == "B"


def test_suggest_defense_uses_opponent_identity_without_observations() -> None:
    _, human, opponent = profiled_charts()

    opponent.tendencies = make_profile(offense_identity="pass_first", run_bias=-0.8)
    helper = EasyModeHelper(human, opponent)
    assert helper.suggest_defense(1, 10) == "D"

    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)
    assert helper.suggest_defense(1, 10) == "A"


def test_suggest_defense_follows_observed_opponent_calls() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile()
    opponent.tendencies = make_profile(offense_identity="pass_first", run_bias=-0.8)
    helper = EasyModeHelper(human, opponent)
    for _ in range(4):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    assert helper.opponent_tracker.observation_count(1, 10) == 4
    assert helper.suggest_defense(1, 10) == "A"

    helper.record_opponent_offense(1, 10, PlayType.PUNT, 0)
    assert helper.opponent_tracker.observation_count(1, 10) == 4

    for _ in range(4):
        helper.record_opponent_offense(3, 10, PlayType.MEDIUM_PASS, 12)
    assert helper.suggest_defense(3, 10) in {"D", "E"}


@pytest.mark.parametrize(
    ("down", "distance", "observed_down", "observed_distance", "expected"),
    [
        (2, 18, 2, 8, "D"),
        (2, 10, 2, 8, "D"),
        (3, 10, 3, 10, "E"),
    ],
)
def test_suggest_defense_keeps_obvious_long_yardage_default_after_observations(
    down: int,
    distance: int,
    observed_down: int,
    observed_distance: int,
    expected: str,
) -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)
    for _ in range(4):
        helper.record_opponent_offense(
            observed_down, observed_distance, PlayType.OFF_TACKLE, 4
        )

    assert helper.suggest_defense(down, distance) == expected


def test_suggest_defense_uses_stable_share_not_recent_passes_for_run_first() -> None:
    _, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)
    for _ in range(11):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    for _ in range(3):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)

    assert helper.opponent_tracker.get_streak().value == "pass"
    assert helper.opponent_tracker.observation_count(1, 10) == 14
    assert helper.suggest_defense(1, 10) == "A"


def test_suggest_defense_uses_stable_share_not_recent_runs_for_pass_first() -> None:
    _, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="pass_first", run_bias=-0.8)
    helper = EasyModeHelper(human, opponent)
    for _ in range(11):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)
    for _ in range(3):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)

    assert helper.opponent_tracker.get_streak().value == "run"
    assert helper.suggest_defense(1, 10) == "D"


def test_suggest_defense_keeps_standard_for_observed_balanced_mix() -> None:
    _, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)
    for _ in range(4):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)

    assert helper.suggest_defense(1, 10) == "A"


def test_neutral_profile_with_observations_keeps_legacy_defense_read() -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    for _ in range(4):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)

    assert helper.suggest_defense(1, 10) == "D"


def test_unprofiled_observed_share_matches_defense_default() -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    for _ in range(10):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)
    for _ in range(5):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)

    assert "67% pass" in helper.observed_offense_tip(1, 10)
    assert helper.suggest_defense(1, 10) == "D"


def test_three_observations_align_briefing_and_default() -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    for _ in range(3):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)

    assert "100% pass (3 plays)" in helper.observed_offense_tip(1, 10)
    assert helper.suggest_defense(1, 10) == "D"


def test_observed_percentage_and_default_band_agree_at_rounding_boundary() -> None:
    game = make_sample_game()
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    for _ in range(29):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)
    for _ in range(19):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)

    assert "60% pass (48 plays)" in helper.observed_offense_tip(1, 10)
    assert helper.suggest_defense(1, 10) == "A"


def test_suggest_defense_never_uses_short_yardage_on_long_yardage() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    helper = EasyModeHelper(human, opponent)

    assert helper.suggest_defense(2, 18) == "D"
    assert helper.suggest_defense(3, 1) == "B"


def test_suggest_defense_uses_own_blitz_identity_only_on_pressure_downs() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile(
        defense_identity="blitz_heavy", blitz_bias=0.8
    )
    opponent.tendencies = make_profile()
    helper = EasyModeHelper(human, opponent)

    assert helper.suggest_defense(1, 10) == "A"
    assert helper.suggest_defense(3, 10) == "F"
    assert helper.suggest_defense(3, 1) == "B"


def test_suggest_defense_keeps_coverage_identity_out_of_blitz_default() -> None:
    _, human, opponent = profiled_charts()
    human.tendencies = make_profile(
        defense_identity="coverage_first", blitz_bias=-0.8
    )
    opponent.tendencies = make_profile()
    helper = EasyModeHelper(human, opponent)

    assert helper.suggest_defense(3, 10) == "E"


def test_recorded_opponent_blitz_rate_needs_three_samples() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    helper.record_opponent_defense(DefenseType.BLITZ)
    helper.record_opponent_defense(DefenseType.STANDARD)
    assert helper.observed_blitz_rate() is None
    helper.record_opponent_defense(DefenseType.BLITZ)
    assert helper.observed_blitz_rate() == pytest.approx(2 / 3)


def test_scouting_tip_reports_observed_blitz_rate_after_three_calls() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    for call in (DefenseType.BLITZ, DefenseType.STANDARD, DefenseType.BLITZ):
        helper.record_opponent_defense(call)
    helper.record_opponent_defense("F")  # type: ignore[arg-type]

    tip = helper.scouting_tip(is_offense=True).lower()

    assert "observed cpu blitz rate: 67%" in tip
    assert "(2/3 calls)" in tip


def test_observed_offense_tip_needs_three_plays_in_situation() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)
    assert helper.observed_offense_tip(1, 10) == ""

    helper.record_opponent_offense(1, 10, PlayType.SHORT_PASS, 5)
    tip = helper.observed_offense_tip(1, 10)
    assert "67% pass" in tip
    assert "(3 plays)" in tip


def test_observed_offense_tip_names_the_broad_situation_class() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    helper.record_opponent_offense(1, 5, PlayType.SHORT_PASS, 5)
    helper.record_opponent_offense(1, 2, PlayType.MEDIUM_PASS, 8)

    tip = helper.observed_offense_tip(1, 10)

    assert tip.startswith("Observed on first down:")
    assert "67% pass" in tip
    assert "Observed this situation" not in tip


@pytest.mark.parametrize(
    ("down", "distance", "quarter", "time_remaining", "score_diff", "expected"),
    [
        (2, 10, 2, 1.5, 0, "Two-minute warning"),
        (1, 10, 4, 4.0, 3, "Protecting lead"),
        (1, 10, 4, 4.0, -3, "Hurry up"),
        (3, 8, 1, 15.0, 0, "Third & long"),
        (3, 1, 1, 15.0, 0, "Short yardage"),
        (4, 5, 1, 15.0, 0, "Fourth down"),
    ],
)
def test_situation_advice_covers_clock_and_down_hints(
    down: int, distance: int, quarter: int, time_remaining: float,
    score_diff: int, expected: str,
) -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    advice = helper.get_situation_advice(
        down, distance, quarter, time_remaining, score_diff
    )

    assert expected.lower() in advice.lower()


def test_situation_advice_gives_control_aware_clock_guidance() -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    trailing = helper.get_situation_advice(
        1, 10, 4, 3.0, -3, timeouts_remaining=2, is_offense=True
    ).lower()
    assert "hurry up" in trailing
    assert "no-huddle (n)" in trailing
    assert "sideline (+)" in trailing
    assert "spike (s)" in trailing
    assert "timeout (t" in trailing
    assert "2 timeouts left" in trailing

    no_timeouts = helper.get_situation_advice(
        1, 10, 4, 3.0, -3, timeouts_remaining=0, is_offense=True
    ).lower()
    assert "no timeouts left" in no_timeouts
    assert "timeout (t" not in no_timeouts
    assert "no-huddle (n)" in no_timeouts


def test_situation_advice_gives_defensive_clock_guidance() -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    trailing = helper.get_situation_advice(
        1, 10, 4, 3.0, -3, timeouts_remaining=1, is_offense=False
    ).lower()
    assert "need the ball back" in trailing
    assert "defensive timeout (t" in trailing
    assert "1 timeout left" in trailing

    leading = helper.get_situation_advice(
        1, 10, 4, 3.0, 3, timeouts_remaining=1, is_offense=False
    ).lower()
    assert "protecting lead" in leading
    assert "avoid defensive timeouts" in leading


@pytest.mark.parametrize(
    ("quarter", "time_remaining", "score_diff", "timeouts_remaining", "is_offense", "expected"),
    [
        (2, 1.5, 3, 2, True, "protect the lead"),
        (2, 1.5, 0, 0, True, "no timeouts left"),
        (2, 1.5, -3, 2, True, "timeout (t; 2 timeouts left)"),
        (2, 1.5, -3, None, True, "two-minute warning"),
        (2, 1.5, -3, 0, False, "force a quick stop or turnover"),
        (2, 1.5, -3, 2, False, "defensive timeout (t, e.g. at; 2 timeouts left)"),
        (2, 1.5, -3, None, False, "defensive timeout (t, e.g. at)"),
        (2, 1.5, 3, 2, False, "protect the lead"),
        (2, 1.5, 0, 2, False, "tied"),
        (2, 1.5, 0, None, False, "save defensive timeouts (t)"),
        (4, 3.0, 0, 2, True, "tied late"),
        (4, 3.0, 0, None, True, "timeouts (t)"),
        (4, 3.0, -3, None, True, "take a timeout (t)"),
        (4, 3.0, -3, 0, False, "no defensive timeouts left"),
        (4, 3.0, -3, 2, False, "defensive timeout (t, e.g. at; 2 timeouts left)"),
        (4, 3.0, -3, None, False, "defensive timeout (t, e.g. at)"),
        (4, 3.0, 0, 2, False, "tied late"),
        (4, 3.0, 0, None, False, "save defensive timeouts (t)"),
    ],
)
def test_situation_advice_covers_clock_score_and_timeout_combinations(
    quarter: int,
    time_remaining: float,
    score_diff: int,
    timeouts_remaining: int | None,
    is_offense: bool,
    expected: str,
) -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    advice = helper.get_situation_advice(
        1,
        10,
        quarter,
        time_remaining,
        score_diff,
        timeouts_remaining=timeouts_remaining,
        is_offense=is_offense,
    ).lower()

    assert expected in advice


@pytest.mark.parametrize("is_offense", [True, False])
@pytest.mark.parametrize("quarter,time_remaining", [(2, 1.5), (4, 3.0)])
def test_tied_clock_advice_does_not_recommend_timeout_when_none_remain(
    is_offense: bool, quarter: int, time_remaining: float
) -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    advice = helper.get_situation_advice(
        1,
        10,
        quarter,
        time_remaining,
        0,
        timeouts_remaining=0,
        is_offense=is_offense,
    ).lower()

    assert "timeouts left" in advice
    assert "timeout (t" not in advice
    assert "timeouts (t" not in advice


def test_show_helper_hints_vs_full_output(capsys: pytest.CaptureFixture) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent)

    cli._show_easy_mode_helper(helper, game, is_offense=True, level="hints")
    hints = capsys.readouterr().out.lower()
    assert "coach assist" in hints
    assert "run-first offense" in hints
    assert "four-man pressure defense" in hints
    assert "positive gain" not in hints
    assert "coverage" not in hints

    cli._show_easy_mode_helper(helper, game, is_offense=True, level="full")
    full = capsys.readouterr().out.lower()
    assert "run-first offense" in full
    assert "positive gain" in full
    assert "coverage" in full


def test_show_helper_hints_shows_base_front_scouting(capsys: pytest.CaptureFixture) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(
        offense_identity="balanced",
        defense_identity="balanced",
        blitz_bias=0.0,
        base_front="3-4",
    )
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")

    cli._show_easy_mode_helper(helper, game, is_offense=True, level="hints")

    output = capsys.readouterr().out
    assert "Opponent defense: Base 3-4, balanced defense:" in output
    assert "four-linebacker front" in output


@pytest.mark.parametrize("level", ["hints", "full"])
@pytest.mark.parametrize("is_offense", [True, False])
@pytest.mark.parametrize("human_is_home", [True, False])
def test_show_helper_shows_control_aware_clock_advice(
    level: str,
    is_offense: bool,
    human_is_home: bool,
    capsys: pytest.CaptureFixture,
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 4
    game.state.time_remaining = 3.0
    if human_is_home:
        game.state.home_score, game.state.away_score = 17, 20
        game.state.home_timeouts = 2
    else:
        game.state.home_score, game.state.away_score = 20, 17
        game.state.away_timeouts = 2
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = is_offense if human_is_home else not is_offense
    helper = EasyModeHelper(human, opponent, coach_assist=level)

    cli._show_easy_mode_helper(helper, game, is_offense=is_offense, level=level)

    output = capsys.readouterr().out.lower()
    assert "tip:" in output
    assert "2 timeouts left" in output
    if is_offense:
        assert "hurry up" in output
        assert "no-huddle (n)" in output
        assert "sideline (+)" in output
        assert "spike (s)" in output
    else:
        assert "defensive timeout (t" in output
        assert "no-huddle" not in output


def test_compact_defense_clock_tip_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 2
    game.state.time_remaining = 0.87
    game.state.home_score, game.state.away_score = 14, 17
    game.state.home_timeouts = 3
    game.state.down, game.state.yards_to_go = 3, 18
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    first = cli._get_human_defense_play_compact(game, game.state, helper)
    first_output = capsys.readouterr().out
    assert "=== COACH ASSIST" in first_output
    assert first_output.count("defensive timeout (T") == 1
    assert cli.AI_HELPER_ENABLED is False

    second = cli._get_human_defense_play_compact(game, game.state, helper)
    second_output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in second_output
    assert "Tip: Two-minute warning: your defense is trailing" in second_output
    assert "defensive timeout (T, e.g. AT; 3 timeouts left)" in second_output
    assert first == second


def test_compact_offense_clock_tip_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 4
    game.state.time_remaining = 3.0
    game.state.home_score, game.state.away_score = 14, 17
    game.state.home_timeouts = 2
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    first = cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out
    assert "=== COACH ASSIST" in first_output
    assert first_output.count("Hurry up!") == 1
    assert cli.AI_HELPER_ENABLED is False

    second = cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in second_output
    assert "Tip: Hurry up!" in second_output
    assert "2 timeouts left" in second_output
    assert first == second


def test_compact_clock_tip_stays_hidden_outside_window(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 1
    game.state.time_remaining = 10.0
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in output
    assert "Tip:" not in output


def test_compact_z_clock_tip_is_not_duplicated_after_redisplay(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 2
    game.state.time_remaining = 0.87
    game.state.home_score, game.state.away_score = 14, 17
    game.state.home_timeouts = 3
    game.state.down, game.state.yards_to_go = 3, 18
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["Z", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    cli._get_human_defense_play_compact(game, game.state, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST") == 1
    prompt_tail = output.rsplit("DEF: A-F", 1)[-1]
    assert "Tip:" not in prompt_tail


def test_full_defense_clock_tip_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 2
    game.state.time_remaining = 0.87
    game.state.home_score, game.state.away_score = 14, 17
    game.state.home_timeouts = 3
    game.state.down, game.state.yards_to_go = 3, 18
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    cli.get_human_defense_play(game, helper)
    first_output = capsys.readouterr().out
    assert "=== COACH ASSIST" in first_output

    cli.get_human_defense_play(game, helper)
    second_output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in second_output
    assert "Tip: Two-minute warning: your defense is trailing" in second_output
    assert "defensive timeout (T, e.g. AT; 3 timeouts left)" in second_output


def test_full_offense_clock_tip_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 4
    game.state.time_remaining = 3.0
    game.state.home_score, game.state.away_score = 14, 17
    game.state.home_timeouts = 2
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    cli.get_human_offense_play(game, no_huddle=False, easy_helper=helper)
    first_output = capsys.readouterr().out
    assert "=== COACH ASSIST" in first_output

    cli.get_human_offense_play(game, no_huddle=False, easy_helper=helper)
    second_output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in second_output
    assert "Tip: Hurry up!" in second_output
    assert "2 timeouts left" in second_output


def test_compact_z_shows_coach_assist_once_when_hidden(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["Z", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out.lower()
    assert "z" in output
    assert output.count("=== coach assist") == 1
    assert "run-first offense" in output
    assert cli.AI_HELPER_ENABLED is False
    assert result[0] == PlayType.LINE_PLUNGE


def test_compact_coach_assist_auto_shows_once_then_disarms(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["1", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out
    assert first_output.count("=== COACH ASSIST") == 1
    assert cli.AI_HELPER_ENABLED is False

    cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out
    assert "=== COACH ASSIST" not in second_output


def test_coach_assist_rearms_on_possession_change(monkeypatch) -> None:
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    helper = object()

    assert cli._arm_coach_assist_for_possession(None, False, None) is False
    assert cli.AI_HELPER_ENABLED is False

    previous = cli._arm_coach_assist_for_possession(helper, True, None)
    assert cli.AI_HELPER_ENABLED is True

    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    previous = cli._arm_coach_assist_for_possession(helper, True, previous)
    assert cli.AI_HELPER_ENABLED is False

    previous = cli._arm_coach_assist_for_possession(helper, False, previous)
    assert cli.AI_HELPER_ENABLED is True


def test_coach_assist_resets_opponent_streak_only_when_possession_changes(monkeypatch) -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    for _ in range(5):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    for _ in range(3):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)
    assert "passing consecutively" in helper.warn_danger(1, 10)

    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    cli._arm_coach_assist_for_possession(helper, True, True)
    assert helper.opponent_tracker.get_streak() is not None

    cli._arm_coach_assist_for_possession(helper, False, True)
    assert helper.opponent_tracker.get_streak() is None
    assert helper.opponent_tracker.observation_count(1, 10) == 8
    assert "passing consecutively" not in helper.warn_danger(1, 10)


def test_coach_assist_rearms_and_resets_for_a_new_drive_after_a_score(monkeypatch) -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent)
    for _ in range(5):
        helper.record_opponent_offense(1, 10, PlayType.OFF_TACKLE, 4)
    for _ in range(3):
        helper.record_opponent_offense(1, 10, PlayType.MEDIUM_PASS, 8)

    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    cli._arm_coach_assist_for_possession(helper, False, None)

    assert cli.AI_HELPER_ENABLED is True
    assert helper.opponent_tracker.get_streak() is None
    assert helper.opponent_tracker.observation_count(1, 10) == 8


def test_situation_tip_keeps_situational_advice_without_recommendation() -> None:
    _, human, _ = profiled_charts()
    helper = EasyModeHelper(human)

    tip = helper.get_situation_tip(1, 10, 1, 10.0, 0)

    assert tip
    assert "Recommended:" not in tip


def test_goal_line_situation_advice_prefers_runs() -> None:
    _, human, opponent = profiled_charts()
    helper = EasyModeHelper(human, opponent, coach_assist="full")

    tip = helper.get_situation_tip(1, 1, 1, 15.0, 0, ball_position=99)

    assert "Goal line" in tip
    assert "QB Sneak (Q)" in tip
    assert "run" in tip.lower()


def test_goal_line_chart_suggestions_rank_runs_before_passes() -> None:
    helper = _ranking_helper()

    normal = helper.suggest_offense_plays(1, 1, 9)
    goal_line = helper.suggest_offense_plays(1, 1, 9, ball_position=99)

    assert normal[0]["is_pass"] is True
    assert goal_line[0]["is_pass"] is False
    first_pass = next(i for i, s in enumerate(goal_line) if s["is_pass"])
    assert all(not s["is_pass"] for s in goal_line[:first_pass])
    assert all(s["is_pass"] for s in goal_line[first_pass:])


def test_suggest_offense_plays_discounts_recent_same_side_call() -> None:
    helper = _ranking_helper()
    base = helper.suggest_offense_plays(1, 10, 4)
    history = [{
        "is_home": True, "down": 1, "distance": 10,
        "play": PlayType.SHORT_PASS.value,
    }]
    rotated = helper.suggest_offense_plays(1, 10, 4, history=history, is_home=True)

    assert base[0]["play"] == "Short"
    assert rotated[0]["play"] == "T/E S/L"
    short = next(s for s in rotated if s["play"] == "Short")
    assert short["target_rate"] == pytest.approx(100.0)
    assert short["success_rate"] == pytest.approx(100.0)
    assert short["coverage"] == pytest.approx(1.0)
    assert short["recently_called"] is True
    assert "recently called" in short["explanation"]
    assert next(s for s in rotated if s["play"] == "T/E S/L")["recently_called"] is False
    assert rotated[-1]["play"] == "Long"
    assert history == [{
        "is_home": True, "down": 1, "distance": 10,
        "play": PlayType.SHORT_PASS.value,
    }]

    other_side = helper.suggest_offense_plays(1, 10, 4, history=history, is_home=False)
    other_down = helper.suggest_offense_plays(2, 10, 4, history=history, is_home=True)
    unsided = helper.suggest_offense_plays(1, 10, 4, history=history)
    assert other_side[0]["play"] == "Short"
    assert other_down[0]["play"] == "T/E S/L"
    other_down_short = next(s for s in other_down if s["play"] == "Short")
    assert other_down_short["recently_called"] is True
    assert "recently called" in other_down_short["explanation"]
    assert "similar situation" not in other_down_short["explanation"]
    assert unsided[0]["play"] == "Short"


def test_suggest_offense_plays_favors_team_identity_prior() -> None:
    neutral = _ranking_helper().suggest_offense_plays(1, 10, 4)
    run_first = _ranking_helper(run_bias=0.8).suggest_offense_plays(1, 10, 4)
    pass_first = _ranking_helper(run_bias=-0.8).suggest_offense_plays(1, 10, 4)

    assert neutral[0]["play"] == "Short"
    assert run_first[0]["play"] == "Draw"
    assert run_first[0]["is_pass"] is False
    assert pass_first[0]["play"] == "Short"
    assert run_first[-1]["play"] == "Long"
    assert pass_first[-1]["play"] == "Long"
    assert all(not s["limited_data"] for s in run_first[:-1])


def test_suggest_offense_plays_mixes_within_identity_after_repeated_calls() -> None:
    helper = _ranking_helper(run_bias=-0.8)
    history: list[dict] = []
    picks: list[str] = []

    for _ in range(6):
        suggestions = helper.suggest_offense_plays(
            1, 10, 4, history=history or None, is_home=True
        )
        pick = suggestions[0]["play"]
        picks.append(pick)
        history.append({
            "is_home": True, "down": 1, "distance": 10,
            "play": _RANKING_HISTORY_VALUES[pick],
        })

    assert len(set(picks[:3])) == 3
    assert all(left != right for left, right in itertools.pairwise(picks))
    assert sum(pick in {"Short", "T/E S/L"} for pick in picks) > picks.count("Draw")


def test_suggest_offense_plays_breaks_cross_situation_two_play_fixation() -> None:
    helper = _ranking_helper(run_bias=-0.8)
    history = [
        {
            "is_home": True,
            "down": 2,
            "distance": 7,
            "play": _RANKING_HISTORY_VALUES[
                "Short" if index % 2 == 0 else "T/E S/L"
            ],
        }
        for index in range(10)
    ]

    suggestions = helper.suggest_offense_plays(
        1, 10, 4, history=history, is_home=True
    )

    assert suggestions[0]["play"] == "Draw"
    assert suggestions[0]["is_pass"] is False


def test_coach_offense_default_rotates_after_overridden_suggestion() -> None:
    helper = _ranking_helper()
    game = SimpleNamespace(offensive_call_history=[])
    state = SimpleNamespace(
        down=1, yards_to_go=10, ball_position=50, is_home_possession=True
    )
    picks: list[str | None] = []

    for _ in range(3):
        first = cli._coach_offense_chart_default(helper, state, game)
        repeat = cli._coach_offense_chart_default(helper, state, game)
        assert repeat == first
        picks.append(first)
        game.offensive_call_history.append({
            "is_home": True,
            "down": 1,
            "distance": 10,
            "play": PlayType.DRAW.value,
        })

    assert picks[0] == "6"
    assert picks[1] != picks[0]
    assert all(left != right for left, right in itertools.pairwise(picks))
    assert len(helper.recommendation_history) == 3


def test_suggest_offense_plays_explains_identity_ranking_adjustment() -> None:
    suggestions = _ranking_helper(run_bias=0.8).suggest_offense_plays(1, 10, 4)

    assert suggestions[0]["play"] == "Draw"
    assert suggestions[0]["target_rate"] < max(s["target_rate"] for s in suggestions)
    assert "identity" in suggestions[0]["explanation"].lower()


def test_suggest_offense_plays_explains_recent_suggestion_discount() -> None:
    helper = _ranking_helper()
    recommendation_history = [{
        "is_home": True,
        "down": 1,
        "distance": 10,
        "play": PlayType.SHORT_PASS.value,
    }]

    suggestions = helper.suggest_offense_plays(
        1,
        10,
        4,
        is_home=True,
        recommendation_history=recommendation_history,
    )

    short = next(s for s in suggestions if s["play"] == "Short")
    assert suggestions[0]["play"] == "T/E S/L"
    assert "recently suggested" in short["explanation"]


def test_suggest_offense_plays_explains_cross_situation_suggestion_discount() -> None:
    helper = _ranking_helper()
    recommendation_history = [{
        "is_home": True,
        "down": 2,
        "distance": 7,
        "play": PlayType.SHORT_PASS.value,
    }]

    suggestions = helper.suggest_offense_plays(
        1,
        10,
        4,
        is_home=True,
        recommendation_history=recommendation_history,
    )

    short = next(s for s in suggestions if s["play"] == "Short")
    assert "recently suggested" in short["explanation"]
    assert "similar situation" not in short["explanation"]


def test_goal_line_run_priority_stays_ahead_of_pass_first_identity() -> None:
    helper = _ranking_helper(run_bias=-0.8)

    goal_line = helper.suggest_offense_plays(1, 1, 9, ball_position=99)
    normal = helper.suggest_offense_plays(1, 1, 9)

    assert goal_line[0]["play"] == "Draw"
    assert goal_line[0]["is_pass"] is False
    assert normal[0]["play"] == "Short"
    assert normal[0]["is_pass"] is True


@pytest.mark.parametrize("ball_position", [80, 85, 95])
def test_red_zone_offense_suggestions_exclude_long_pass(
    ball_position: int,
) -> None:
    helper = _long_pass_helper()

    suggestions = helper.suggest_offense_plays(
        1, 10, 3, ball_position=ball_position
    )

    assert len(suggestions) == 2
    assert {suggestion["play"] for suggestion in suggestions} == {"Draw", "Short"}


def test_long_pass_remains_available_just_outside_red_zone() -> None:
    helper = _long_pass_helper()

    boundary = helper.suggest_offense_plays(1, 10, 3, ball_position=79)
    unknown = helper.suggest_offense_plays(1, 10, 3, ball_position=None)

    assert boundary[0]["play"] == "Long"
    assert unknown[0]["play"] == "Long"
    assert len(boundary) == 3


def test_coach_default_never_uses_long_pass_in_red_zone() -> None:
    game = SimpleNamespace(offensive_call_history=[])

    def state(ball_position: int) -> SimpleNamespace:
        return SimpleNamespace(
            down=1,
            yards_to_go=10,
            ball_position=ball_position,
            is_home_possession=True,
        )

    assert cli._coach_offense_chart_default(
        _long_pass_helper(), state(79), game
    ) == "8"
    assert cli._coach_offense_chart_default(
        _long_pass_helper(), state(80), game
    ) in {"4", "6"}


def test_run_first_identity_surfaces_run_despite_chart_rate_gap() -> None:
    neutral = _gap_helper().suggest_offense_plays(1, 10, 3)
    run_first = _gap_helper(run_bias=0.734).suggest_offense_plays(1, 10, 3)

    assert neutral[0]["is_pass"] is True
    assert run_first[0]["is_pass"] is False
    assert run_first[0]["target_rate"] < max(s["target_rate"] for s in run_first)
    assert "identity" in run_first[0]["explanation"].lower()


def test_protect_lead_suggestion_agrees_with_clock_tip() -> None:
    helper = _gap_helper(run_bias=0.734)
    suggestions = helper.suggest_offense_plays(
        1, 10, 3, quarter=4, time_remaining=4.0, score_diff=14,
        timeouts_remaining=2,
    )
    tip = helper.get_clock_advice(
        4, 4.0, 14, timeouts_remaining=2, is_offense=True
    )

    assert "protect" in tip.lower()
    assert "run" in tip.lower()
    assert suggestions[0]["is_pass"] is False
    assert "game script" in suggestions[0]["explanation"].lower()


def test_trailing_late_suggestion_agrees_with_clock_tip() -> None:
    helper = _gap_helper(run_bias=0.734)
    suggestions = helper.suggest_offense_plays(
        1, 10, 3, quarter=4, time_remaining=3.0, score_diff=-7,
        timeouts_remaining=1,
    )
    tip = helper.get_clock_advice(
        4, 3.0, -7, timeouts_remaining=1, is_offense=True
    )

    assert "hurry up" in tip.lower()
    assert suggestions[0]["is_pass"] is True
    assert "game script" in suggestions[0]["explanation"].lower()


@pytest.mark.parametrize(
    ("score_diff", "expected_is_pass", "expected_tip"),
    [(7, False, "runs"), (-7, True, "stop the clock")],
)
def test_two_minute_script_aligns_suggestion_and_clock_tip(
    score_diff: int, expected_is_pass: bool, expected_tip: str,
) -> None:
    helper = _gap_helper(run_bias=0.734)
    suggestions = helper.suggest_offense_plays(
        1, 10, 3, quarter=2, time_remaining=1.25, score_diff=score_diff,
        timeouts_remaining=2,
    )
    tip = helper.get_clock_advice(
        2, 1.25, score_diff, timeouts_remaining=2, is_offense=True
    )

    assert expected_tip in tip.lower()
    assert suggestions[0]["is_pass"] is expected_is_pass
    assert "game script" in suggestions[0]["explanation"].lower()


@pytest.mark.parametrize(
    ("quarter", "time_remaining", "score_diff", "timeouts", "expected_tip"),
    [
        (2, 1.25, 0, 2, "stop the clock"),
        (2, 1.25, -7, 0, "no timeouts left"),
        (4, 3.0, 0, 2, "tied late"),
        (4, 3.0, -7, 0, "no timeouts left"),
    ],
)
def test_clock_script_edge_cases_align_pass_suggestion_and_tip(
    quarter: int, time_remaining: float, score_diff: int, timeouts: int,
    expected_tip: str,
) -> None:
    helper = _gap_helper(run_bias=0.734)
    suggestions = helper.suggest_offense_plays(
        1, 10, 3, quarter=quarter, time_remaining=time_remaining,
        score_diff=score_diff, timeouts_remaining=timeouts,
    )
    tip = helper.get_clock_advice(
        quarter, time_remaining, score_diff,
        timeouts_remaining=timeouts, is_offense=True,
    )

    assert expected_tip in tip.lower()
    assert suggestions[0]["is_pass"] is True
    assert "game script" in suggestions[0]["explanation"].lower()


def test_second_half_big_lead_favors_run_before_final_five_minutes() -> None:
    leading = _gap_helper().suggest_offense_plays(
        1, 10, 3, quarter=3, time_remaining=10.0, score_diff=14
    )
    closer = _gap_helper().suggest_offense_plays(
        1, 10, 3, quarter=3, time_remaining=10.0, score_diff=7
    )

    assert leading[0]["is_pass"] is False
    assert "game script" in leading[0]["explanation"].lower()
    assert closer[0]["is_pass"] is True
    assert "game script" not in closer[0]["explanation"].lower()


def test_neutral_game_script_keeps_existing_chart_ranking() -> None:
    helper = _ranking_helper()
    baseline = helper.suggest_offense_plays(1, 10, 4)
    neutral_context = helper.suggest_offense_plays(
        1, 10, 4, quarter=3, time_remaining=10.0, score_diff=0,
        timeouts_remaining=3,
    )

    assert [s["play"] for s in baseline] == ["Short", "T/E S/L", "Draw", "Long"]
    assert [s["play"] for s in neutral_context] == [s["play"] for s in baseline]
    assert all("game script" not in s["explanation"].lower() for s in neutral_context)


def test_game_script_changes_order_but_not_displayed_chart_estimates() -> None:
    helper = _gap_helper(run_bias=0.734)
    baseline = {s["play"]: s for s in helper.suggest_offense_plays(1, 10, 9)}
    protect = {
        s["play"]: s for s in helper.suggest_offense_plays(
            1, 10, 9, quarter=4, time_remaining=4.0, score_diff=14,
            timeouts_remaining=2,
        )
    }

    assert set(protect) == set(baseline)
    assert "game script" in protect["Med"]["explanation"].lower()
    assert protect["Med"]["explanation"] != baseline["Med"]["explanation"]
    for play, suggestion in protect.items():
        for field_name in (
            "target_yards", "target_rate", "success_rate", "avg_yards",
            "coverage", "limited_data",
        ):
            assert suggestion[field_name] == baseline[play][field_name]


def test_cli_full_helper_applies_game_script_to_default(
    capsys: pytest.CaptureFixture,
) -> None:
    game, human, opponent = profiled_charts()
    game.state.quarter = 4
    game.state.time_remaining = 3.0
    game.state.home_score, game.state.away_score = 24, 17
    game.state.is_home_possession = True
    game.state.down, game.state.yards_to_go = 1, 10
    helper = EasyModeHelper(human, opponent, coach_assist="full")

    default = cli._show_easy_mode_helper(helper, game, is_offense=True, level="full")

    output = capsys.readouterr().out.lower()
    assert "game script favors a run" in output
    assert default in {"1", "2", "3", "4"}


def test_invalid_defense_suggestion_falls_back_to_situational_default(monkeypatch) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(helper, "suggest_defense", lambda *args: "Z")

    default = cli._default_defense_for_prompt(
        game.state, helper, use_recommendation=True
    )

    assert default == "A"


@pytest.mark.parametrize("mode", ["run", "resume"])
def test_cli_rearms_coach_assist_only_on_possession_change(mode: str, monkeypatch) -> None:
    game = make_sample_game()
    ai = SimpleNamespace(
        use_analysis=False,
        select_defense=lambda *args: DefenseType.STANDARD,
        should_call_timeout_on_defense=lambda *args: False,
        should_call_timeout_on_offense=lambda *args: False,
        select_offense_with_clock_management=lambda *args: (
            PlayType.MEDIUM_PASS, False, False, False, 0, False
        ),
    )
    checks: list[bool] = []
    play_calls = 0

    def play(*args, **kwargs):
        nonlocal play_calls
        play_calls += 1
        if play_calls == 2:
            game.state.is_home_possession = False
            game.state.down, game.state.yards_to_go = 1, 10
        return PlayOutcome(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, parse_result_string("0")
        )

    class StopSession(Exception):
        pass

    def offense(*args):
        checks.append(cli.AI_HELPER_ENABLED)
        cli.AI_HELPER_ENABLED = False
        return PlayType.MEDIUM_PASS, False, False, False, False, False

    def defense(*args):
        checks.append(cli.AI_HELPER_ENABLED)
        raise StopSession

    def kickoff(*, kicking_home: bool):
        game.state.is_home_possession = True
        game.state.ball_position, game.state.down, game.state.yards_to_go = 25, 1, 10
        return PlayOutcome(
            PlayType.KICKOFF, DefenseType.STANDARD, parse_result_string("0")
        )

    monkeypatch.setattr(cli, "PaydirtGameEngine", lambda *args: game)
    selections = iter([game.state.home_chart, game.state.away_chart])
    monkeypatch.setattr(cli, "select_team", lambda *args, **kwargs: next(selections))
    monkeypatch.setattr(cli, "load_game", lambda *args: (game, False, True, None))
    monkeypatch.setattr(cli, "get_save_info", lambda *args: {
        "saved_at": "test", "away_team": "AWAY", "home_team": "HOME",
        "away_score": 0, "home_score": 0, "quarter": 1, "time_remaining": 15.0,
    })
    monkeypatch.setattr(cli, "load_ai_data", lambda *args: None)
    monkeypatch.setattr(cli, "create_computer_ai", lambda *args, **kwargs: ai)
    monkeypatch.setattr(cli, "create_easy_mode_helper", lambda *args: SimpleNamespace())
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "display_game_status", lambda *args: None)
    monkeypatch.setattr(cli, "display_play_result", lambda *args: None)
    monkeypatch.setattr(cli, "display_box_score", lambda *args: None)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *args: False)
    monkeypatch.setattr(cli.random, "choice", lambda choices: choices[0])
    monkeypatch.setattr(cli, "get_human_offense_play", offense)
    monkeypatch.setattr(cli, "get_human_defense_play", defense)
    monkeypatch.setattr(game, "kickoff", kickoff)
    monkeypatch.setattr(game, "run_play_with_penalty_procedure", play)
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt="": "H" if prompt == "\nYour choice: " else "",
    )

    if mode == "resume":
        game.state.is_home_possession = True
        game.state.ball_position, game.state.down, game.state.yards_to_go = 25, 1, 10

    with pytest.raises(StopSession):
        if mode == "run":
            cli.run_interactive_game(difficulty="medium", compact=True, coach_assist="hints")
        else:
            cli.resume_game(
                "synthetic.save", difficulty="medium", compact=True, coach_assist="hints"
            )

    assert checks == [True, False, True]


@pytest.mark.parametrize("mode", ["run", "resume"])
@pytest.mark.parametrize("boundary", ["halftime", "overtime"])
def test_cli_rearms_coach_assist_at_period_start(
    mode: str, boundary: str, monkeypatch
) -> None:
    game = make_sample_game()
    game.state.home_score = game.state.away_score = 0
    game.state.quarter = 2 if boundary == "halftime" else 4
    game.state.time_remaining = 15.0
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 25, 1, 10

    ai = SimpleNamespace(
        use_analysis=False,
        select_defense=lambda *args: DefenseType.STANDARD,
        should_call_timeout_on_defense=lambda *args: False,
        should_call_timeout_on_offense=lambda *args: False,
        select_offense_with_clock_management=lambda *args: (
            PlayType.MEDIUM_PASS, False, False, False, 0, False
        ),
    )
    checks: list[bool] = []

    class StopSession(Exception):
        pass

    def offense(*args):
        checks.append(cli.AI_HELPER_ENABLED)
        cli.AI_HELPER_ENABLED = False
        if len(checks) == 2:
            raise StopSession
        return PlayType.MEDIUM_PASS, False, False, False, False, False

    def defense(*args):
        raise AssertionError("Expected the human to remain on offense")

    def play(*args, **kwargs):
        if boundary == "halftime":
            game.state.quarter = 3
            game.state.time_remaining = 15.0
        else:
            game.state.time_remaining = 0.0
        return PlayOutcome(
            PlayType.MEDIUM_PASS, DefenseType.STANDARD, parse_result_string("0")
        )

    def kickoff(*, kicking_home: bool):
        game.state.is_home_possession = True
        game.state.ball_position, game.state.down, game.state.yards_to_go = 25, 1, 10
        return PlayOutcome(
            PlayType.KICKOFF, DefenseType.STANDARD, parse_result_string("0")
        )

    monkeypatch.setattr(cli, "PaydirtGameEngine", lambda *args: game)
    selections = iter([game.state.home_chart, game.state.away_chart])
    monkeypatch.setattr(cli, "select_team", lambda *args, **kwargs: next(selections))
    monkeypatch.setattr(cli, "load_game", lambda *args: (game, False, True, None))
    monkeypatch.setattr(cli, "get_save_info", lambda *args: {
        "saved_at": "test", "away_team": "AWAY", "home_team": "HOME",
        "away_score": 0, "home_score": 0, "quarter": game.state.quarter,
        "time_remaining": game.state.time_remaining,
    })
    monkeypatch.setattr(cli, "load_ai_data", lambda *args: None)
    monkeypatch.setattr(cli, "create_computer_ai", lambda *args, **kwargs: ai)
    monkeypatch.setattr(cli, "create_easy_mode_helper", lambda *args: SimpleNamespace())
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "display_game_status", lambda *args: None)
    monkeypatch.setattr(cli, "display_play_result", lambda *args: None)
    monkeypatch.setattr(cli, "display_box_score", lambda *args: None)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *args: False)
    monkeypatch.setattr(cli.random, "choice", lambda choices: choices[0])
    monkeypatch.setattr(cli, "get_human_offense_play", offense)
    monkeypatch.setattr(cli, "get_human_defense_play", defense)
    monkeypatch.setattr(game, "kickoff", kickoff)
    monkeypatch.setattr(game, "run_play_with_penalty_procedure", play)
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt="": "H" if prompt == "\nYour choice: " else "",
    )

    with pytest.raises(StopSession):
        if mode == "run":
            cli.run_interactive_game(difficulty="medium", compact=True, coach_assist="hints")
        else:
            cli.resume_game(
                "synthetic.save", difficulty="medium", compact=True, coach_assist="hints"
            )

    assert checks == [True, True]


def test_compact_offense_help_lists_coach_assist_toggle(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["?", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "[Z] Coach Assist" in output
    assert result[0] == PlayType.LINE_PLUNGE


def test_compact_defense_help_lists_coach_assist_toggle(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["?", "A"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_defense_play_compact(game, game.state, helper)

    output = capsys.readouterr().out
    assert "[Z] Coach Assist" in output
    assert result == (DefenseType.STANDARD, False)


def test_compact_defense_default_matches_recommendation_with_assist(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_defense_play_compact(game, game.state, helper)

    output = capsys.readouterr().out
    assert "Recommended:" not in output
    assert "Default=A" in output
    assert result == (DefenseType.STANDARD, False)
    assert cli.AI_HELPER_ENABLED is False


def test_compact_defense_recommendation_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    responses = iter(["", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    first = cli._get_human_defense_play_compact(game, game.state, helper)
    first_output = capsys.readouterr().out
    assert "COACH ASSIST" in first_output
    assert "Recommended:" not in first_output
    assert "Default=A" in first_output
    assert first == (DefenseType.STANDARD, False)

    second = cli._get_human_defense_play_compact(game, game.state, helper)
    second_output = capsys.readouterr().out
    assert "COACH ASSIST" not in second_output
    assert "Default=A" in second_output
    assert second == (DefenseType.STANDARD, False)


def test_compact_defense_z_uses_recommendation_as_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["Z", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_defense_play_compact(game, game.state, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST") == 1
    assert "Recommended:" not in output
    assert "Default=A" in output
    assert result == (DefenseType.STANDARD, False)


def test_compact_defense_default_aligns_with_neutral_situational_recommendation(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game = make_sample_game()
    game.state.down, game.state.yards_to_go = 3, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_defense_play_compact(game, game.state, helper)

    output = capsys.readouterr().out
    assert "Recommended:" not in output
    assert "Default=E" in output
    assert result == (DefenseType.LONG_PASS, False)


def test_compact_defense_default_keeps_legacy_behavior_without_assist_helper(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, _human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_defense_play_compact(game, game.state, None)

    output = capsys.readouterr().out
    assert "Recommended:" not in output
    assert "Default=A" in output
    assert result == (DefenseType.STANDARD, False)


def test_full_defense_default_matches_recommendation_with_assist(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli.get_human_defense_play(game, helper)

    output = capsys.readouterr().out
    assert "Recommended:" not in output
    assert "[Enter] = Standard (A) (default)" in output
    assert result == (DefenseType.STANDARD, False)
    assert cli.AI_HELPER_ENABLED is False


def test_full_defense_z_shows_panel_once_and_sets_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    opponent.tendencies = make_profile(offense_identity="run_first", run_bias=0.8)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = False
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    responses = iter(["Z", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli.get_human_defense_play(game, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST") == 1
    assert "Recommended:" not in output
    assert "[Enter] = Standard (A) (default)" in output
    assert result == (DefenseType.STANDARD, False)


def test_full_offense_z_shows_panel_once(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    responses = iter(["Z", "1"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli.get_human_offense_play(game, False, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST") == 1
    assert result[0] == PlayType.LINE_PLUNGE


def _chart_suggestion(play: str) -> dict:
    return {
        "play": play,
        "target_yards": 5,
        "target_rate": 86.0,
        "success_rate": 100.0,
        "avg_yards": 12.8,
        "coverage": 0.55,
        "limited_data": False,
        "is_pass": True,
        "explanation": "86% of evaluated chart outcomes reach target 5 yd",
    }


@pytest.mark.parametrize(
    ("column", "expected_key", "expected_name"),
    [
        ("Line Plunge", "1", "Line Plunge"),
        ("Off Tackle", "2", "Off Tackle"),
        ("End Run", "3", "End Run"),
        ("Draw", "4", "Draw"),
        ("Screen", "5", "Screen"),
        ("Short", "6", "Short Pass"),
        ("Med", "7", "Medium Pass"),
        ("Long", "8", "Long Pass"),
        ("T/E S/L", "9", "TE Short/Long"),
    ],
)
def test_compact_full_offense_default_matches_top_chart_suggestion(
    monkeypatch,
    capsys: pytest.CaptureFixture,
    column: str,
    expected_key: str,
    expected_name: str,
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion(column)]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "Recommended:" not in output
    assert f"Default={expected_key}/{expected_name}" in output
    assert result[0] == cli.OFFENSE_PLAYS[expected_key][0]
    assert cli.AI_HELPER_ENABLED is False


def test_compact_full_offense_default_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    first = cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out
    second = cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out

    assert "Default=9/TE Short/Long" in first_output
    assert first[0] == PlayType.TE_SHORT_LONG
    assert "COACH ASSIST" not in second_output
    assert "Default=9/TE Short/Long" in second_output
    assert second[0] == PlayType.TE_SHORT_LONG


def test_compact_full_offense_default_rotates_after_recorded_call(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = _ranking_chart()
    game.state.home_chart.tendencies = TeamTendencies()
    game.state.away_chart.tendencies = TeamTendencies()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 40
    game.state.is_home_possession = True
    helper = EasyModeHelper(
        game.state.home_chart, game.state.away_chart, coach_assist="full"
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    first = cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out

    assert first[0] == PlayType.SHORT_PASS
    assert "Default=6/Short Pass" in first_output
    assert "=== COACH ASSIST (Play Suggestions) ===" in first_output
    assert "team identity" in first_output.lower()
    assert "recent" in first_output.lower()

    game.offensive_call_history.append({
        "is_home": True, "down": 1, "distance": 10,
        "play": PlayType.SHORT_PASS.value,
    })
    second = cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out

    assert second[0] == PlayType.TE_SHORT_LONG
    assert "Default=9/TE Short/Long" in second_output
    assert "COACH ASSIST" not in second_output


def test_compact_hints_offense_default_rotates_after_recorded_call(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = _ranking_chart()
    game.state.home_chart.tendencies = TeamTendencies()
    game.state.away_chart.tendencies = TeamTendencies()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 40
    game.state.is_home_possession = True
    helper = EasyModeHelper(
        game.state.home_chart, game.state.away_chart, coach_assist="hints"
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    first = cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out

    assert first[0] == PlayType.SHORT_PASS
    assert "Default=6/Short Pass" in first_output
    assert "Play Suggestions" not in first_output

    game.offensive_call_history.append({
        "is_home": True, "down": 1, "distance": 10,
        "play": PlayType.SHORT_PASS.value,
    })
    second = cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out

    assert second[0] == PlayType.TE_SHORT_LONG
    assert "Default=9/TE Short/Long" in second_output
    assert "COACH ASSIST" not in second_output


def test_compact_full_offense_default_follows_team_identity(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = _ranking_chart()
    game.state.home_chart.tendencies = make_profile(
        offense_identity="run_first", run_bias=0.8,
    )
    game.state.away_chart.tendencies = TeamTendencies()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 40
    game.state.is_home_possession = True
    helper = EasyModeHelper(
        game.state.home_chart, game.state.away_chart, coach_assist="full"
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert result[0] == PlayType.DRAW
    assert "Default=4/Draw" in output


@pytest.mark.parametrize("coach_assist", ["hints", "full"])
def test_compact_offense_goal_line_one_yard_defaults_to_qb_sneak(
    monkeypatch, capsys: pytest.CaptureFixture, coach_assist: str
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 1
    game.state.ball_position = 99
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist=coach_assist)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    first = cli._get_human_offense_play_compact(game, game.state, False, helper)
    first_output = capsys.readouterr().out
    second = cli._get_human_offense_play_compact(game, game.state, False, helper)
    second_output = capsys.readouterr().out

    assert first[0] == PlayType.QB_SNEAK
    assert second[0] == PlayType.QB_SNEAK
    assert "Goal line" in first_output
    assert "Default=Q/QB Sneak" in first_output
    assert "Default=9" not in first_output
    assert "COACH ASSIST" not in second_output
    assert "Default=Q/QB Sneak" in second_output
    assert "Default=9" not in second_output


def test_compact_full_offense_goal_line_beyond_one_yard_defaults_to_run(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 4
    game.state.ball_position = 96
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    run_plays = {
        PlayType.LINE_PLUNGE,
        PlayType.OFF_TACKLE,
        PlayType.END_RUN,
        PlayType.DRAW,
    }
    assert result[0] in run_plays
    assert "Default=Q" not in output
    assert "Default=9" not in output


def test_compact_hints_offense_goal_line_default_is_run(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 4
    game.state.ball_position = 96
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    run_plays = {
        PlayType.LINE_PLUNGE,
        PlayType.OFF_TACKLE,
        PlayType.END_RUN,
        PlayType.DRAW,
    }
    assert result[0] in run_plays
    assert "Default=Q" not in output
    assert "Default=9" not in output


def test_compact_full_offense_z_uses_chart_recommendation_as_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["Z", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST (Play Suggestions) ===") == 1
    assert "Recommended:" not in output
    assert "Default=9/TE Short/Long" in output
    assert result[0] == PlayType.TE_SHORT_LONG


def test_compact_full_offense_stats_preserves_chart_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr(cli, "display_box_score", lambda *args: None)
    responses = iter(["/", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert output.count("Default=9/TE Short/Long") == 2
    assert result[0] == PlayType.TE_SHORT_LONG


def test_compact_hints_offense_default_uses_ordered_suggestion_without_estimates(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="hints")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "Play Suggestions" not in output
    assert "positive gain" not in output
    assert "Recommended:" not in output
    assert "Default=9/TE Short/Long" in output
    assert result[0] == PlayType.TE_SHORT_LONG


@pytest.mark.parametrize("coach_assist", ["hints", "full"])
def test_compact_offense_fourth_down_defaults_to_punt(
    monkeypatch, capsys: pytest.CaptureFixture, coach_assist: str
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 4, 23
    game.state.ball_position = 9
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist=coach_assist)
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "Default=P/Punt" in output
    assert "Default=9" not in output
    assert result[0] == PlayType.PUNT


def test_compact_offense_fourth_down_defaults_to_field_goal_in_range(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 4, 5
    game.state.ball_position = 75
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "Default=F/Field Goal" in output
    assert "Default=9" not in output
    assert result[0] == PlayType.FIELD_GOAL


def test_compact_offense_fourth_down_without_helper_keeps_legacy_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, _human, _opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 4, 23
    game.state.ball_position = 9
    game.state.is_home_possession = True
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, None)

    output = capsys.readouterr().out
    assert "Default=7/Med Pass" in output
    assert result[0] == PlayType.MEDIUM_PASS


def test_full_fourth_down_menu_defaults_to_punt_at_own_goal_line(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, _human, _opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 4, 23
    game.state.ball_position = 9
    game.state.is_home_possession = True
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli.get_human_offense_play(game, False, None)

    output = capsys.readouterr().out
    assert "[Enter] = Punt (default)" in output
    assert result[0] == PlayType.PUNT


def test_full_offense_default_matches_top_chart_suggestion(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli.get_human_offense_play(game, False, helper)

    output = capsys.readouterr().out
    assert "[Enter] = TE Short/Long (default)" in output
    assert result[0] == PlayType.TE_SHORT_LONG


def test_full_offense_default_persists_after_one_shot_panel(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", True)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    first = cli.get_human_offense_play(game, False, helper)
    first_output = capsys.readouterr().out
    second = cli.get_human_offense_play(game, False, helper)
    second_output = capsys.readouterr().out

    assert first_output.count("=== COACH ASSIST") == 2
    assert "[Enter] = TE Short/Long (default)" in first_output
    assert first[0] == PlayType.TE_SHORT_LONG
    assert "=== COACH ASSIST" not in second_output
    assert "[Enter] = TE Short/Long (default)" in second_output
    assert second[0] == PlayType.TE_SHORT_LONG


def test_full_offense_z_uses_chart_recommendation_as_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, human, opponent = profiled_charts()
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.is_home_possession = True
    helper = EasyModeHelper(human, opponent, coach_assist="full")
    monkeypatch.setattr(
        helper, "suggest_offense_plays", lambda *args, **kwargs: [_chart_suggestion("T/E S/L")]
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    responses = iter(["Z", ""])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli.get_human_offense_play(game, False, helper)

    output = capsys.readouterr().out
    assert output.count("=== COACH ASSIST (Play Suggestions) ===") == 1
    assert "[Enter] = TE Short/Long (default)" in output
    assert result[0] == PlayType.TE_SHORT_LONG


@pytest.mark.parametrize(
    ("difficulty", "coach_assist", "expected_level", "expected_enabled"),
    [
        ("hard", "hints", "hints", True),
        ("medium", "full", "full", True),
        ("easy", "off", "off", False),
        ("easy", None, "full", True),
        ("medium", None, "off", False),
    ],
)
def test_cli_helper_wiring_uses_coach_assist_not_difficulty(
    difficulty: str, coach_assist, expected_level: str, expected_enabled: bool,
    monkeypatch,
) -> None:
    game = make_sample_game()
    human_chart = game.state.home_chart
    cpu_chart = game.state.away_chart
    created: list[tuple] = []

    def create_helper(*args):
        created.append(args)
        return SimpleNamespace()

    monkeypatch.setattr(cli, "PaydirtGameEngine", lambda *args: game)
    selections = iter([human_chart, cpu_chart])
    monkeypatch.setattr(cli, "select_team", lambda *args, **kwargs: next(selections))
    monkeypatch.setattr(
        cli, "load_game", lambda *args: (game, False, True, None)
    )
    monkeypatch.setattr(cli, "get_save_info", lambda *args: {
        "saved_at": "test", "away_team": "AWAY", "home_team": "HOME", "away_score": 0,
        "home_score": 0, "quarter": 1, "time_remaining": 15.0,
    })
    monkeypatch.setattr(cli, "load_ai_data", lambda *args: None)
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "display_play_result", lambda *args: None)
    monkeypatch.setattr(cli, "create_easy_mode_helper", create_helper)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *args: False)
    monkeypatch.setattr(cli.random, "choice", lambda choices: choices[0])
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(
        "builtins.input",
        lambda prompt="": "H" if prompt == "\nYour choice: " else "",
    )
    monkeypatch.setattr(game, "kickoff", lambda **kwargs: PlayOutcome(
        PlayType.KICKOFF, DefenseType.STANDARD, parse_result_string("0")))

    class StopSession(Exception):
        pass

    monkeypatch.setattr(
        cli, "display_game_status",
        lambda *args: (_ for _ in ()).throw(StopSession()),
    )

    with pytest.raises(StopSession):
        cli.run_interactive_game(difficulty=difficulty, coach_assist=coach_assist)

    if expected_enabled:
        assert len(created) == 1
        assert created[0][2] == expected_level
        assert created[0][3] == difficulty
    else:
        assert created == []
    assert cli.AI_HELPER_ENABLED is expected_enabled


@pytest.mark.parametrize(
    ("difficulty", "coach_assist", "expected_level"),
    [("hard", "hints", "hints"), ("medium", None, "off"), ("easy", "off", "off")],
)
def test_resume_wiring_uses_same_coach_assist(
    difficulty: str, coach_assist, expected_level: str, monkeypatch
) -> None:
    game = make_sample_game()
    created: list[tuple] = []

    def create_helper(*args):
        created.append(args)
        return SimpleNamespace()

    monkeypatch.setattr(cli, "PaydirtGameEngine", lambda *args: game)
    monkeypatch.setattr(
        cli, "load_game", lambda *args: (game, False, True, None)
    )
    monkeypatch.setattr(cli, "get_save_info", lambda *args: {
        "saved_at": "test", "away_team": "AWAY", "home_team": "HOME", "away_score": 0,
        "home_score": 0, "quarter": 1, "time_remaining": 15.0,
    })
    monkeypatch.setattr(cli, "load_ai_data", lambda *args: None)
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "display_play_result", lambda *args: None)
    monkeypatch.setattr(cli, "create_easy_mode_helper", create_helper)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *args: False)
    monkeypatch.setattr(cli.random, "choice", lambda choices: choices[0])
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    class StopSession(Exception):
        pass

    monkeypatch.setattr(
        cli, "display_game_status",
        lambda *args: (_ for _ in ()).throw(StopSession()),
    )

    with pytest.raises(StopSession):
        cli.resume_game("unused-save.json", difficulty=difficulty, coach_assist=coach_assist)

    if expected_level == "off":
        assert created == []
    else:
        assert created and created[0][2] == expected_level
        assert created[0][3] == difficulty


def _write_mixed_season_cli_roots(tmp_path: Path, monkeypatch) -> Path:
    """Copy public sample teams into two seasons and profile only 2030 Ironclads."""
    source = Path(__file__).resolve().parents[1] / "seasons" / "2026"
    for season in ("2030", "2031"):
        destination = tmp_path / season
        shutil.copytree(source, destination)
        rules = destination / "2026.yaml"
        rules.write_text(rules.read_text().replace("2026", season), encoding="utf-8")
        rules.rename(destination / f"{season}.yaml")
    config_dir = tmp_path / "team-tendencies"
    config_dir.mkdir()
    (config_dir / "2030.yaml").write_text(yaml.safe_dump({
        "schema_version": 1,
        "season": 2030,
        "source": {"offense": "synthetic PBP", "defense": "synthetic charting"},
        "baselines": {
            "neutral_pass_rate": 0.55,
            "first_down_run_rate": 0.50,
            "blitz_rate": 0.25,
            "pressure_rate": 0.22,
        },
        "teams": {
            "Ironclads": {
                "offense": {
                    "neutral_pass_rate": 0.612,
                    "first_down_run_rate": 0.416,
                    "proe": 3.0,
                },
                "defense": {
                    "base_front": "3-4",
                    "blitz_rate": 0.40,
                    "pressure_rate": 0.30,
                },
            },
        },
    }), encoding="utf-8")
    monkeypatch.setattr(team_tendencies, "DEFAULT_CONFIG_DIR", config_dir)
    return tmp_path


@pytest.mark.parametrize("profiled_home", [True, False])
def test_cli_mixed_season_coach_assist_uses_only_the_profiled_side(
    profiled_home: bool, tmp_path: Path, monkeypatch, capsys: pytest.CaptureFixture,
) -> None:
    roots = _write_mixed_season_cli_roots(tmp_path, monkeypatch)
    home = roots / ("2030" if profiled_home else "2031") / (
        "Ironclads" if profiled_home else "Thunderhawks"
    )
    away = roots / ("2031" if profiled_home else "2030") / (
        "Thunderhawks" if profiled_home else "Ironclads"
    )
    captured = {}

    class StopSession(Exception):
        pass

    def capture_first_offense(game, no_huddle, helper):
        captured["helper"] = helper
        captured["home_season"] = game.season_rules.season
        cli._show_coach_assist_panel(helper, game, is_offense=True, force=True)
        raise StopSession

    original_choice = cli.random.choice
    coin = {}

    def capture_coin(sequence):
        value = original_choice(sequence)
        if sequence == ["HEADS", "TAILS"]:
            coin["result"] = value
        return value

    def fake_input(prompt: str = "") -> str:
        if prompt == "  Your call: ":
            return "H" if coin.get("result") == "HEADS" else "T"
        if prompt == "  Your choice: ":
            return "R"
        return ""

    monkeypatch.setattr(cli.random, "choice", capture_coin)
    monkeypatch.setattr("builtins.input", fake_input)
    monkeypatch.setattr(cli, "clear_screen", lambda: None)
    monkeypatch.setattr(cli, "get_kickoff_choice", lambda *args: False)
    monkeypatch.setattr(cli, "display_game_status", lambda *args: None)
    monkeypatch.setattr(cli, "get_human_offense_play", capture_first_offense)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)

    with pytest.raises(StopSession):
        cli.run_interactive_game(
            difficulty="medium",
            compact=True,
            home_team=str(home),
            away_team=str(away),
            human_is_home=True,
            coach_assist="hints",
        )

    output = capsys.readouterr().out
    helper = captured["helper"]
    assert captured["home_season"] == (2030 if profiled_home else 2031)
    if profiled_home:
        assert any("Pass-first offense" in line for line in helper.own_coaching_lines(True))
        assert helper.opponent_coaching_lines(True) == []
        assert "Pass-first offense" in output
    else:
        assert helper.own_coaching_lines(True) == []
        assert any("Blitz-heavy defense" in line for line in helper.opponent_coaching_lines(True))
        assert "blitz-heavy defense" in output


def test_resolve_coach_assist_level() -> None:
    assert cli.resolve_coach_assist_level("easy", None) == "full"
    assert cli.resolve_coach_assist_level("medium", None) == "off"
    assert cli.resolve_coach_assist_level("medium", "hints") == "hints"
    assert cli.resolve_coach_assist_level("hard", "full") == "full"
    assert cli.resolve_coach_assist_level("hard", "off") == "off"
    assert cli.resolve_coach_assist_level("easy", "auto") == "full"
    with pytest.raises(ValueError):
        cli.resolve_coach_assist_level("medium", "loud")


def test_play_cli_passes_coach_assist(monkeypatch) -> None:
    from paydirt.__main__ import main

    captured = {}
    monkeypatch.setattr(
        cli, "run_interactive_game",
        lambda **kwargs: captured.update(kwargs),
    )
    monkeypatch.setattr(sys, "argv", ["paydirt", "--play", "--coach-assist", "hints"])
    main()
    assert captured["coach_assist"] == "hints"


def test_load_cli_passes_coach_assist(monkeypatch) -> None:
    from paydirt.__main__ import main

    captured = {}
    monkeypatch.setattr(
        cli, "resume_game",
        lambda **kwargs: captured.update(kwargs),
    )
    monkeypatch.setattr(
        sys, "argv", ["paydirt", "--load", "--coach-assist", "full"]
    )
    main()
    assert captured["coach_assist"] == "full"


def test_cli_rejects_invalid_coach_assist(monkeypatch, capsys) -> None:
    from paydirt.__main__ import main

    called = []
    monkeypatch.setattr(cli, "run_interactive_game", lambda **kwargs: called.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["paydirt", "--play", "--coach-assist", "loud"])
    main()
    assert called == []
    assert "coach-assist" in capsys.readouterr().out.lower()


def test_help_mentions_coach_assist(monkeypatch, capsys) -> None:
    from paydirt.__main__ import main

    monkeypatch.setattr(sys, "argv", ["paydirt", "--help"])
    main()
    assert "--coach-assist" in capsys.readouterr().out


def _field_goal_scenario(distance_to_goal: int, *, coach_assist: str = "hints", difficulty: str = "medium"):
    game, human, opponent = profiled_charts()
    game.state.down = 4
    game.state.yards_to_go = 5
    game.state.ball_position = 100 - distance_to_goal
    game.state.is_home_possession = True
    helper = EasyModeHelper(
        human, opponent, coach_assist=coach_assist, difficulty=difficulty
    )
    return game, helper


@pytest.mark.parametrize(
    ("distance_to_goal", "expected_key", "expected_play"),
    [(30, "F", PlayType.FIELD_GOAL), (35, "P", PlayType.PUNT)],
)
def test_compact_fourth_down_default_uses_chart_probability(
    monkeypatch, capsys: pytest.CaptureFixture, distance_to_goal: int,
    expected_key: str, expected_play: PlayType,
) -> None:
    game, helper = _field_goal_scenario(distance_to_goal)
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert f"Default={expected_key}/" in output
    assert result[0] == expected_play


@pytest.mark.parametrize(
    ("distance_to_goal", "difficulty", "coach_assist", "expected_snippet", "hidden_snippet"),
    [
        (25, "easy", "hints", "42yd, 83%", None),
        (25, "medium", "hints", None, "83%"),
        (30, "medium", "hints", "47yd, 37%", None),
        (30, "hard", "hints", None, "37%"),
        (30, "hard", "full", "47yd, 37%", None),
    ],
)
def test_compact_fourth_down_percentage_matches_difficulty_and_coach_mode(
    monkeypatch, capsys: pytest.CaptureFixture, distance_to_goal: int,
    difficulty: str, coach_assist: str, expected_snippet: str | None,
    hidden_snippet: str | None,
) -> None:
    game, helper = _field_goal_scenario(
        distance_to_goal, coach_assist=coach_assist, difficulty=difficulty
    )
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "P")

    cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    if expected_snippet:
        assert expected_snippet in output
    if hidden_snippet:
        assert hidden_snippet not in output


def test_compact_explicit_long_shot_field_goal_warns_and_can_be_cancelled(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, helper = _field_goal_scenario(37, coach_assist="hints", difficulty="hard")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["F", "n", "P"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert (
        "Long shot: only 6% chart make. Your chart barely supports this kick. "
        "Try anyway? (y/N)"
    ) in output
    assert result[0] == PlayType.PUNT


def test_compact_explicit_zero_percent_field_goal_warns_impossible(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, helper = _field_goal_scenario(40, coach_assist="off", difficulty="hard")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    responses = iter(["F", "y"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert (
        "No chance on your chart (0% make) — this kick cannot succeed. "
        "Try anyway? (y/N)"
    ) in output
    assert result[0] == PlayType.FIELD_GOAL


def test_explicit_field_goal_at_fifteen_percent_does_not_warn(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, helper = _field_goal_scenario(35, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "F")

    result = cli._get_human_offense_play_compact(game, game.state, False, helper)

    output = capsys.readouterr().out
    assert "Try anyway?" not in output
    assert result[0] == PlayType.FIELD_GOAL


def test_full_fourth_down_menu_uses_chart_probability_default(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, helper = _field_goal_scenario(30, coach_assist="hints")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    monkeypatch.setattr("builtins.input", lambda prompt="": "")

    result = cli.get_human_offense_play(game, False, helper)

    output = capsys.readouterr().out
    assert "[Enter] = Field Goal (default)" in output
    assert "37% chart make" in output
    assert result[0] == PlayType.FIELD_GOAL


def test_full_fourth_down_menu_warns_on_low_probability_field_goal(
    monkeypatch, capsys: pytest.CaptureFixture
) -> None:
    game, helper = _field_goal_scenario(37, coach_assist="off", difficulty="hard")
    monkeypatch.setattr(cli, "AI_HELPER_ENABLED", False)
    monkeypatch.setattr(cli, "COMPACT_MODE", False)
    responses = iter(["F", "n", "P"])
    monkeypatch.setattr("builtins.input", lambda prompt="": next(responses))

    result = cli.get_human_offense_play(game, False, helper)

    output = capsys.readouterr().out
    assert "Long shot: only 6% chart make." in output
    assert result[0] == PlayType.PUNT
