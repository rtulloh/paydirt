"""Season-specific kickoff, touchback, and onside eligibility rules."""

from pathlib import Path
from unittest.mock import patch

import pytest

from paydirt.computer_ai import cpu_should_onside_kick
from paydirt.game_engine import PaydirtGameEngine
from paydirt.interactive_game import get_kickoff_choice
from paydirt.season_rules import (
    KickoffConfig,
    default_kickoff_config,
    load_season_rules,
    parse_kickoff_snapshot,
    scaffold_season_rules,
)
from tests.game_fixtures import make_sample_game

PUBLIC_2026 = Path(__file__).resolve().parents[1] / "seasons" / "2026"


def kick_game(year: int | None = None):
    game = make_sample_game()
    game.season_rules.kickoff = (
        KickoffConfig()
        if year is None
        else default_kickoff_config(year)
    )
    kicker = game.state.home_chart.special_teams
    receiver = game.state.away_chart.special_teams
    kicker.kickoff.clear()
    receiver.kickoff_return.clear()
    return game, kicker, receiver


def rolls(*values):
    return [(value, f"Roll{value}") for value in values]


def kick(game, kicker, receiver, *, distance: str, return_cell: str | None = None,
         kickoff_spot: int | None = None, dice=(24, 31)):
    kicker.kickoff[24] = distance
    if return_cell is not None:
        receiver.kickoff_return[31] = return_cell
    kwargs = {"kicking_home": True}
    if kickoff_spot is not None:
        kwargs["kickoff_spot"] = kickoff_spot
    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(*dice)),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        return game.kickoff(**kwargs)


def test_public_2026_season_exposes_kickoff_rules():
    rules = load_season_rules(PUBLIC_2026)

    assert rules.kickoff == default_kickoff_config(2026)
    assert rules.kickoff.direct_end_zone_touchback_spot == 35
    assert rules.kickoff.onside_eligibility == "any"
    assert rules.to_dict()["kickoff"]["direct_end_zone_touchback_spot"] == 35


def test_2024_rules_without_kickoff_block_use_year_defaults(tmp_path):
    season_dir = tmp_path / "2024"
    season_dir.mkdir()
    (season_dir / "2024.yaml").write_text(
        "season: 2024\n"
        "two_point_conversion: true\n"
        "overtime:\n"
        "  enabled: true\n"
        "  format: modified_sudden_death\n"
        "  period_length_minutes: 10.0\n"
        "  max_periods_regular: 1\n"
        "  max_periods_playoff: 0\n"
        "  can_end_in_tie_regular: true\n"
        "  can_end_in_tie_playoff: false\n"
        "  coin_toss_winner_receives: true\n",
        encoding="utf-8",
    )

    rules = load_season_rules(season_dir)

    assert rules.kickoff == default_kickoff_config(2024)
    assert rules.kickoff.direct_end_zone_touchback_spot == 30
    assert rules.kickoff.onside_eligibility == "q4_trailing"


def test_pre_2024_defaults_keep_legacy_kickoffs():
    rules = default_kickoff_config(2024)
    legacy = KickoffConfig()
    scaffold = scaffold_season_rules(2023)

    assert rules.dynamic is True  # 2024 is the first dynamic season.
    assert legacy.dynamic is False
    assert legacy.direct_end_zone_touchback_spot == 20
    assert legacy.onside_eligibility == "legacy"
    assert "kickoff:" in scaffold
    assert "dynamic: false" in scaffold


@pytest.mark.parametrize(
    ("year", "direct_touchback", "onside"),
    [
        (2024, 30, "q4_trailing"),
        (2025, 35, "trailing"),
        (2026, 35, "any"),
    ],
)
def test_scaffold_yaml_round_trips_era_kickoff_rules(
    tmp_path, year, direct_touchback, onside,
):
    season_dir = tmp_path / str(year)
    season_dir.mkdir()
    (season_dir / f"{year}.yaml").write_text(
        scaffold_season_rules(year), encoding="utf-8",
    )

    rules = load_season_rules(season_dir)

    assert rules.kickoff == default_kickoff_config(year)
    assert rules.kickoff.direct_end_zone_touchback_spot == direct_touchback
    assert rules.kickoff.onside_eligibility == onside


@pytest.mark.parametrize(
    ("year", "direct_touchback"),
    [(2024, 30), (2025, 35), (2026, 35)],
)
def test_scaffold_emits_era_kickoff_defaults(year, direct_touchback):
    scaffold = scaffold_season_rules(year)

    assert f"direct_end_zone_touchback_spot: {direct_touchback}" in scaffold
    assert "onside_eligibility:" in scaffold


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("dynamic: true", "dynamic: sometimes", "kickoff.dynamic"),
        ("onside_eligibility: any", "onside_eligibility: sometimes", "onside_eligibility"),
        ("kickoff_spot: 35", "kickoff_spot: 101", "kickoff.kickoff_spot"),
    ],
)
def test_invalid_kickoff_config_is_rejected(tmp_path, old, new, message):
    season_dir = tmp_path / "2026"
    season_dir.mkdir()
    (season_dir / "2026.yaml").write_text(
        scaffold_season_rules(2026).replace(old, new), encoding="utf-8",
    )

    with pytest.raises(ValueError, match=message):
        load_season_rules(season_dir)


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(None, 20), (2024, 30), (2025, 35), (2026, 35)],
)
def test_direct_end_zone_kick_is_live_then_downed_at_season_touchback(
    year, expected_spot,
):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="70", return_cell="0")

    assert game.state.ball_position == expected_spot
    assert "Touchback" in outcome.description
    assert outcome.result.kickoff_return_dice == 31


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_landing_zone_then_end_zone_downed_uses_landing_zone_touchback(year):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="60", return_cell="TB")

    assert game.state.ball_position == 20
    assert "Touchback" in outcome.description
    assert outcome.result.kickoff_return_result == "TB"


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(2024, 30), (2025, 35), (2026, 35)],
)
def test_direct_end_zone_downed_marker_uses_direct_touchback(year, expected_spot):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="70", return_cell="TB")

    assert game.state.ball_position == expected_spot
    assert "Touchback" in outcome.description


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(2024, 30), (2025, 35), (2026, 35)],
)
def test_goal_line_landing_uses_direct_end_zone_touchback(year, expected_spot):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="65", return_cell="0")

    assert game.state.ball_position == expected_spot
    assert "Touchback" in outcome.description


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(None, 20), (2024, 30), (2025, 35), (2026, 35)],
)
def test_kick_reaching_end_line_is_an_automatic_touchback(year, expected_spot):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="75", dice=(24,))

    assert game.state.ball_position == expected_spot
    assert outcome.result.kickoff_return_dice == 0
    assert "Touchback" in outcome.description


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_direct_end_zone_kick_remains_returnable(year):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="70", return_cell="15")

    assert game.state.ball_position == 10
    assert "Touchback" not in outcome.description


def test_2026_touchback_from_the_50_is_always_20():
    game, kicker, receiver = kick_game(2026)
    outcome = kick(game, kicker, receiver, distance="55", return_cell="0", kickoff_spot=50)

    assert game.state.ball_position == 20
    assert "Touchback" in outcome.description


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_short_or_out_of_bounds_kicks_are_dead_at_receiving_40(year):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="40", dice=(24,))

    assert game.state.ball_position == 40
    assert game.state.is_home_possession is False
    assert outcome.result.kickoff_return_dice == 0
    assert "short" in outcome.description.lower()

    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="OB", dice=(24,))
    assert game.state.ball_position == 40
    assert outcome.result.kickoff_return_dice == 0
    assert "out of bounds" in outcome.description.lower()


def test_pre_2024_short_kick_remains_returnable():
    game, kicker, receiver = kick_game(None)
    kick(game, kicker, receiver, distance="40", return_cell="5")

    assert game.state.ball_position == 30
    assert game.state.is_home_possession is False


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_generic_tb_marker_uses_landing_zone_touchback_not_direct_spot(year):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="TB", dice=(24,))

    assert game.state.ball_position == 20
    assert outcome.result.kickoff_return_dice == 0
    assert "Touchback" in outcome.description


@pytest.mark.parametrize(
    ("year", "kicking_home", "quarter", "home_score", "away_score", "expected"),
    [
        (2024, True, 4, 0, 7, True),
        (2024, True, 3, 0, 7, False),
        (2024, True, 4, 7, 7, False),
        (2024, True, 4, 7, 0, False),
        (2025, True, 1, 0, 7, True),
        (2025, True, 1, 7, 7, False),
        (2026, True, 1, 7, 7, True),
        (2026, False, 1, 0, 7, True),
    ],
)
def test_onside_eligibility_by_season(
    year, kicking_home, quarter, home_score, away_score, expected,
):
    game, _, _ = kick_game(year)
    game.state.quarter = quarter
    game.state.home_score = home_score
    game.state.away_score = away_score
    game.state.is_home_possession = kicking_home

    assert game.can_attempt_onside_kick(kicking_home) is expected


def test_onside_eligibility_reason_uses_2025_trailing_rule():
    game, _, _ = kick_game(2025)
    game.state.quarter = 1
    game.state.home_score = 7
    game.state.away_score = 0
    game.state.is_home_possession = True

    assert game.can_attempt_onside_kick() is False
    assert game.onside_kick_eligibility_reason() == (
        "Onside kick is only eligible while trailing in this season"
    )

    game.state.home_score = 0
    game.state.away_score = 7
    assert game.onside_kick_eligibility_reason() is None


def test_ineligible_onside_kick_is_rejected_without_consuming_a_play():
    game, _, _ = kick_game(2024)
    game.state.quarter = 1
    game.state.home_score = 0
    game.state.away_score = 7
    before = game.state.time_remaining

    with pytest.raises(ValueError, match="Onside kick"):
        game.onside_kick(kicking_home=True)

    assert game.state.time_remaining == before


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(2024, 30), (2025, 35), (2026, 35)],
)
def test_kickoff_preview_uses_season_touchback_spot(year, expected_spot):
    game, _, _ = kick_game(year)

    preview = game._kickoff_play_preview({
        "kicking_home": True,
        "kickoff_spot": 35,
        "ko_yards": 70,
        "ko_result": "70",
        "ret_result": "0",
    })

    assert f"AWAY {expected_spot}" in preview


def test_kickoff_preview_reports_dynamic_landing_zone_safety():
    game, kicker, receiver = kick_game(2026)
    kicker.kickoff.update({10: "OFF 5", 11: "60"})
    receiver.kickoff_return[31] = "-10"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=rolls(10, 11, 31),
    ):
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)

    assert pending.pending_penalty_decision is True
    assert "SAFETY" in pending.penalty_choice.play_result_preview.upper()


def test_kickoff_preview_landing_zone_then_end_zone_downed_uses_20():
    game, _, _ = kick_game(2026)

    preview = game._kickoff_play_preview({
        "kicking_home": True,
        "kickoff_spot": 35,
        "ko_yards": 60,
        "ko_result": "60",
        "ret_result": "TB",
    })

    assert "AWAY 20" in preview


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_declined_kickoff_penalty_landing_zone_downed_uses_landing_zone_touchback(year):
    game, kicker, receiver = kick_game(year)
    kicker.kickoff.update({10: "OFF 5", 11: "60"})
    receiver.kickoff_return[31] = "TB"

    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(10, 11, 31)),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        assert pending.pending_penalty_decision is True
        assert "Touchback" in pending.penalty_choice.play_result_preview
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=False)

    assert game.state.ball_position == 20
    assert "Touchback" in outcome.description


@pytest.mark.parametrize(
    ("year", "expected_spot"),
    [(2024, 30), (2025, 35), (2026, 35)],
)
def test_declined_kickoff_penalty_uses_season_touchback_spot(year, expected_spot):
    game, kicker, receiver = kick_game(year)
    kicker.kickoff.update({10: "OFF 5", 11: "70"})
    receiver.kickoff_return[31] = "0"

    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(10, 11, 31)),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=False)

    assert pending.pending_penalty_decision is True
    assert game.state.ball_position == expected_spot
    assert "Touchback" in outcome.description


def test_accepted_kickoff_penalty_rekick_uses_season_touchback_spot():
    game, kicker, receiver = kick_game(2024)
    kicker.kickoff.update({10: "OFF 5", 11: "70"})
    receiver.kickoff_return[31] = "0"

    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(10, 11, 31, 11)),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert game.state.ball_position == 30
    assert "Touchback" in outcome.description


def test_2026_accepted_kickoff_penalty_rekick_from_50_uses_20_touchback():
    game, kicker, receiver = kick_game(2026)
    kicker.kickoff.update({10: "OFF 15", 11: "70"})
    receiver.kickoff_return[31] = "0"

    with (patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(10, 11, 31, 11)),
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert game.last_kickoff_context["spot"] == 50
    assert game.state.ball_position == 20
    assert "Touchback" in outcome.description


def test_kick_chart_penalty_reroll_to_tb_is_terminal_for_preview_and_decline():
    game, kicker, receiver = kick_game(2026)
    kicker.kickoff.update({10: "OFF 5", 11: "TB", 12: "65"})
    receiver.kickoff_return[13] = "0"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=rolls(10, 11, 12, 13),
    ) as dice:
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        assert pending.pending_penalty_decision is True
        assert dice.call_count == 2
        assert "Touchback" in pending.penalty_choice.play_result_preview
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=False)

    assert dice.call_count == 2
    assert game.state.ball_position == 20
    assert "Touchback" in outcome.description


def test_kick_chart_penalty_reroll_to_tb_can_still_accept_penalty_and_rekick():
    game, kicker, receiver = kick_game(2026)
    kicker.kickoff.update({10: "OFF 5", 11: "TB", 12: "65"})
    receiver.kickoff_return[13] = "0"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=rolls(10, 11, 12, 13),
    ) as dice:
        pending = game.kickoff(kicking_home=True, kickoff_spot=35)
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert dice.call_count == 4
    assert game.last_kickoff_context["spot"] == 40
    assert game.state.ball_position == 35
    assert "Touchback" in outcome.description


@pytest.mark.parametrize("kicking_home", [True, False])
def test_cpu_onside_uses_kicking_side_for_score_direction(kicking_home):
    game, _, _ = kick_game(2026)
    game.state.quarter = 4
    game.state.time_remaining = 1.0
    game.state.home_score = 7 if kicking_home else 0
    game.state.away_score = 0 if kicking_home else 7
    game.state.is_home_possession = not kicking_home

    assert cpu_should_onside_kick(game, kicking_home=kicking_home) is False


def test_human_kickoff_choice_rejects_ineligible_onside_and_reprompts(
    monkeypatch, capsys,
):
    game, _, _ = kick_game(2024)
    game.state.quarter = 1
    game.state.home_score = 0
    game.state.away_score = 7
    game.state.is_home_possession = True
    answers = iter(["O", ""])
    monkeypatch.setattr("builtins.input", lambda *args: next(answers))

    assert get_kickoff_choice(game, is_human_kicking=True, kicking_home=True) is False

    output = capsys.readouterr().out
    assert "Onside kick unavailable" in output
    assert "Onside kick is only eligible in the fourth quarter" in output


def test_human_kickoff_choice_accepts_eligible_onside(monkeypatch):
    game, _, _ = kick_game(2026)
    game.state.quarter = 1
    game.state.home_score = 7
    game.state.away_score = 0
    game.state.is_home_possession = True
    monkeypatch.setattr("builtins.input", lambda *args: "O")

    assert get_kickoff_choice(game, is_human_kicking=True, kicking_home=True) is True


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_kickoff_return_touchback_uses_configured_direct_end_zone_spot(year):
    game, kicker, receiver = kick_game(year)
    kicker.kickoff[24] = "74"  # Nine yards deep in the end zone.
    receiver.kickoff_return[13] = "F + 3"

    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=rolls(24, 13, 20),
    ), patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.kickoff(kicking_home=True)

    assert game.state.ball_position == default_kickoff_config(year).direct_end_zone_touchback_spot
    assert "touchback" in outcome.description.lower()


@pytest.mark.parametrize("year", [2024, 2025, 2026])
def test_dynamic_landing_zone_return_into_own_end_zone_is_safety(year):
    game, kicker, receiver = kick_game(year)
    outcome = kick(game, kicker, receiver, distance="60", return_cell="-10")

    assert outcome.safety is True
    assert game.state.ball_position == 20
    assert game.state.home_score == 2
    assert "SAFETY" in outcome.description


def test_legacy_landing_zone_negative_return_remains_clamped_to_own_one():
    game, kicker, receiver = kick_game(None)
    outcome = kick(game, kicker, receiver, distance="60", return_cell="-10")

    assert game.state.ball_position == 1
    assert game.state.is_home_possession is False
    assert outcome.safety is False
    assert "touchback" not in outcome.description.lower()


def test_legacy_75_yard_safety_free_kick_remains_an_automatic_touchback():
    game, kicker, receiver = kick_game(None)
    game.state.is_home_possession = True
    kicker.kickoff[24] = "75"
    receiver.kickoff_return[24] = "100"

    with patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls(24)) as dice, \
            patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.safety_free_kick(use_punt=False)

    assert dice.call_count == 1
    assert game.state.ball_position == 20
    assert outcome.result.kickoff_return_dice == 0
    assert "Touchback" in outcome.description


@pytest.mark.parametrize(("dice", "expected_spot", "expected_home_possession"), [
    (15, 32, True),
    (8, 68, False),
])
def test_safety_free_kick_can_attempt_an_onside_kick_from_the_20(
    dice, expected_spot, expected_home_possession,
):
    game = make_sample_game()
    game.season_rules.kickoff = default_kickoff_config(2026)
    game.state.is_home_possession = True
    game.state.home_score = 7
    game.state.away_score = 0

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(dice, f"Roll {dice}")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        outcome = game.safety_free_kick(use_punt=False, onside=True)

    assert game.state.ball_position == expected_spot
    assert game.state.is_home_possession is expected_home_possession
    assert ("own 32" in outcome.description) if dice == 15 else ("HOME 32" in outcome.description)


def test_safety_free_kick_onside_obeys_season_eligibility():
    game = make_sample_game()
    game.season_rules.kickoff = default_kickoff_config(2024)
    game.state.quarter = 1
    game.state.home_score = 0
    game.state.away_score = 7
    game.state.is_home_possession = True

    with pytest.raises(ValueError, match="Onside kick"):
        game.safety_free_kick(use_punt=False, onside=True)


def test_onside_kick_accepts_a_kickoff_spot_and_marks_kicking_team_recovery_as_turnover():
    game = make_sample_game()
    game.season_rules.kickoff = default_kickoff_config(2026)
    game.state.is_home_possession = True

    with patch("paydirt.game_engine.roll_chart_dice", return_value=(15, "Roll 15")), \
            patch("paydirt.game_engine.random.uniform", return_value=5):
        outcome = game.onside_kick(kicking_home=True, kickoff_spot=20)

    assert game.state.ball_position == 32
    assert outcome.turnover is True


def test_fallback_engine_rules_use_year_kickoff_defaults(tmp_path, monkeypatch):
    game = make_sample_game()
    chart = game.state.home_chart
    chart.team_dir = ""
    chart.peripheral.year = 2030
    monkeypatch.setattr("paydirt.game_engine.get_seasons_path", lambda: tmp_path)

    engine = PaydirtGameEngine(chart, chart)

    assert engine.season_rules.kickoff == default_kickoff_config(2030)


def test_setup_for_kickoff_and_overtime_use_configured_kickoff_spot():
    game = make_sample_game()
    game.season_rules.kickoff = KickoffConfig(kickoff_spot=40)

    game.setup_for_kickoff()
    assert game.state.ball_position == 40

    game.start_overtime(defer_coin_toss=True)
    assert game.state.ball_position == 40


def test_parse_kickoff_snapshot_defaults_legacy_and_validates_snapshots():
    assert parse_kickoff_snapshot(None, 2026) == KickoffConfig()

    snapshot = default_kickoff_config(2026).to_dict()
    assert parse_kickoff_snapshot(snapshot, 2026) == default_kickoff_config(2026)

    with pytest.raises(ValueError, match="Invalid kickoff rules"):
        parse_kickoff_snapshot({"kickoff_spot": 35}, 2026)
