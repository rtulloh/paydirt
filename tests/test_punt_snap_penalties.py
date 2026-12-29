"""A punt-foul reroll keeps the fumbled-snap option without applying it early."""
import random
from copy import deepcopy
from unittest.mock import patch

import pytest

from paydirt.chart_calibration import EngineCalibrationObserver
from paydirt.game_engine import PaydirtGameEngine
from paydirt.game_state import PlayOutcome
from paydirt.play_resolver import DefenseType, PlayType, ResultType
from tests.game_fixtures import make_sample_game


def pending_snap(
    foul: str, down: int, position: int = 40, procedure: bool = False, cell: str = "F - 10",
) -> tuple[PaydirtGameEngine, PlayOutcome, EngineCalibrationObserver]:
    game = make_sample_game()
    game.state.is_home_possession = True
    distance = min(8, 100 - position)
    game.state.ball_position, game.state.down, game.state.yards_to_go = position, down, distance
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: foul, 11: cell, 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
    observer = EngineCalibrationObserver()
    observer.on_decision(game, None, PlayType.PUNT, DefenseType.STANDARD)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=[(n, f"Roll {n}") for n in [10, 11, 12, 20]]) as rolls:
        method = game.run_play_with_penalty_procedure if procedure else game.run_play
        outcome = method(PlayType.PUNT, DefenseType.STANDARD)
    # RULE-034: the foul, the yardage reroll and the recovery roll are all
    # consumed before the choice is presented.
    assert rolls.call_count == 3
    assert outcome.pending_penalty_decision
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (position, down, distance)
    assert game.state.is_home_possession
    assert game.state.home_stats.turnovers == game.state.away_stats.turnovers == 0
    assert game.state.home_score == game.state.away_score == 0
    assert not game.play_log
    assert game.state.time_remaining == 10
    assert outcome.result.raw_result == cell
    # The recovery is known before the choice; nothing is applied to live state.
    assert outcome.result.fumble_recovery_roll == 12
    assert outcome.result.fumble_resolved
    assert outcome.pending_fumble_facts is not None
    assert not outcome.touchdown and not outcome.safety and not outcome.turnover
    return game, outcome, observer


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"])
@pytest.mark.parametrize("procedure", [False, True])
@pytest.mark.parametrize("down", [2, 4])
@pytest.mark.parametrize("recovery", [20, 35])
def test_declining_punt_foul_resolves_the_saved_snap_fumble(
    foul: str, procedure: bool, down: int, recovery: int,
) -> None:
    game, pending, observer = pending_snap(foul, down, procedure=procedure)
    # RULE-034: the pending outcome already resolved recovery with roll 12.
    # Declining replays that resolved play; it must not roll recovery again.
    with (patch("paydirt.game_engine.roll_chart_dice") as rolls,
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=False)
    observer.on_result(game, outcome)
    observer.finalize_game(game)
    recovery = 12
    keeps = down < 4
    assert game.state.is_home_possession is keeps
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == ((30, 3, 18) if keeps else (70, 1, 10))
    assert outcome.result.result_type == ResultType.FUMBLE
    assert outcome.result.punt_snap_fumble
    assert outcome.result.fumble_recovery_roll == recovery
    assert outcome.result.dice_roll == 11
    assert outcome.result.punt_return_dice == 0
    assert not outcome.pending_penalty_decision and not outcome.penalty_applied
    assert outcome.turnover_on_downs is (down == 4 and outcome.result.fumble_recovered)
    assert game.state.home_stats.fumbles_lost == int(recovery == 35)
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0
    assert observer.report()["teams"]["HOME"]["rushing_attempts"] == 1
    assert game.play_log == [outcome]
    assert game.state.time_remaining == pytest.approx(10 - 8 / 60)
    rolls.assert_not_called()
    assert not hasattr(game, "_pending_punt_state")


@pytest.mark.parametrize("down", [2, 4])
@pytest.mark.parametrize("foul,position,final,remaining,automatic", [
    ("OFF 5", 40, 35, 13, False), ("OFF 5", 4, 2, 10, False),
    ("DEF 5", 40, 45, 3, False), ("DEF 5", 97, 98, 2, False),
    ("DEF 5X", 40, 45, 10, True),
])
def test_accepting_punt_foul_erases_snap_without_recovery_or_attempt(
    down: int, foul: str, position: int, final: int, remaining: int, automatic: bool,
) -> None:
    game, pending, observer = pending_snap(foul, down, position)
    with (patch("paydirt.game_engine.roll_chart_dice") as rolls,
          patch("paydirt.game_engine.random.uniform", return_value=8)):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=True)
    observer.on_result(game, outcome)
    observer.finalize_game(game)
    assert game.state.is_home_possession
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (final, 1 if automatic else down, remaining)
    stats = game.state.home_stats if foul.startswith("OFF") else game.state.away_stats
    assert (stats.penalties, stats.penalty_yards) == (1, abs(final - position))
    assert game.state.home_stats.fumbles_lost == game.state.away_stats.fumbles_lost == 0
    assert observer.report()["teams"]["HOME"]["offensive_plays"] == 0
    assert outcome.first_down is automatic
    assert not outcome.pending_penalty_decision and outcome.penalty_applied
    assert not outcome.turnover and not outcome.touchdown and not outcome.safety
    assert game.play_log == [outcome]
    assert not hasattr(game, "_pending_punt_state")
    rolls.assert_not_called()


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"])
def test_accepting_punt_foul_never_applies_a_projected_end_zone_fumble(foul: str) -> None:
    game, pending, _ = pending_snap(foul, 4, 4)
    before = deepcopy(game.state.scoring_plays)
    with patch("paydirt.game_engine.roll_chart_dice") as rolls:
        game.apply_punt_penalty_decision(pending, accept_penalty=True)
    assert game.state.scoring_plays == before
    assert game.state.home_score == game.state.away_score == 0
    rolls.assert_not_called()


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"])
def test_accepted_foul_after_snap_reroll_uses_core_half_expiration(foul: str) -> None:
    game, pending, _ = pending_snap(foul, 4)
    game.state.time_remaining = 3 / 60
    with patch("paydirt.game_engine.random.uniform", return_value=8):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=True)
    assert game.has_untimed_down() is foul.startswith("DEF")
    assert game.state.quarter == (2 if foul.startswith("DEF") else 3)
    assert not outcome.touchdown and not outcome.safety
    assert game.state.home_score == game.state.away_score == 0


def test_pending_snap_choice_describes_the_completed_recovery() -> None:
    """RULE-034: the keep-the-play option names the recovered spot, not a gamble.

    The previous expectation here asserted a "recovery pending" label. That
    label was the defect: the recovery roll is required by the procedure, so
    the offended team must be told its result before choosing.
    """
    _, pending, _ = pending_snap("OFF 5", 2)
    preview = pending.penalty_choice.play_result_preview
    assert preview
    assert "recovery pending" not in preview.lower()
    assert "HOME recovers" in preview
    assert "3rd & 18 at HOME 30" in preview


def test_pending_snap_resolves_recovery_without_applying_the_play() -> None:
    """Recovery facts are known, but live possession, score and log are not.

    The previous expectation asserted ``not pending.result.fumble_resolved``,
    which encoded the deferred roll. The recovery is now resolved before the
    choice; what must still hold is that no state was applied.
    """
    game, pending, _ = pending_snap("OFF 5", 2)
    assert pending.result.fumble_resolved
    assert not pending.result.turnover, "recovery is resolved but the play is not applied"
    assert game.state.is_home_possession
    assert (game.state.ball_position, game.state.down) == (40, 2)
    assert game.state.home_score == game.state.away_score == 0
    assert not game.play_log


@pytest.mark.parametrize("accept_penalty", [False, True], ids=["decline-keep", "accept-penalty"])
def test_punt_foul_decision_commits_preview_recovery_roll_only_when_kept(
    accept_penalty: bool,
) -> None:
    """Declining keeps the consumed recovery draw; enforcing leaves the stream rewound."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 40, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F - 10", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
    scripted = iter([(10, "Foul"), (11, "Snap"), (20, "Recovery")])

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(2):
        random.random()
    after_reroll = random.getstate()
    random.random()
    after_recovery = random.getstate()
    random.seed(8306)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    assert random.getstate() == after_reroll, "the pending preview must not disturb live dice"
    with (
        patch("paydirt.game_engine.roll_chart_dice") as rerolled,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        game.apply_punt_penalty_decision(pending, accept_penalty=accept_penalty)
    rerolled.assert_not_called()
    assert random.getstate() == (after_reroll if accept_penalty else after_recovery)


@pytest.mark.parametrize(
    ("recovery", "return_roll"),
    [(20, None), (18, 20)],
    ids=["plain-recovery", "chained-return"],
)
def test_legacy_punt_fumble_keeps_previewed_recovery_draws(
    recovery: int, return_roll: int | None,
) -> None:
    """A restored save without post_random_state still consumes the preview draws."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 40, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F - 10", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
        chart.special_teams.interception_return = {20: "12"}
    rolls = [(10, "Foul"), (11, "Snap"), (recovery, "Recovery")]
    if return_roll is not None:
        rolls.append((return_roll, "Return"))
    scripted = iter(rolls)

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(2):
        random.random()
    random.random()
    if return_roll is not None:
        random.random()
    after_recovery = random.getstate()
    random.seed(8306)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    facts = pending.pending_fumble_facts
    assert facts is not None
    facts.post_random_state = None
    decision_rolls = iter(
        [(recovery, "Recovery")]
        + ([(return_roll, "Return")] if return_roll is not None else [])
    )

    def decision_roll() -> tuple[int, str]:
        random.random()
        return next(decision_rolls)

    random.seed(999)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=decision_roll),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        game.apply_punt_penalty_decision(pending, accept_penalty=False)
    assert random.getstate() == after_recovery


def test_restored_punt_fumble_enforcement_restores_pre_recovery_stream() -> None:
    """Enforcing a restored pending fumble returns to the saved pre-recovery stream."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 40, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F - 10", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
    scripted = iter([(10, "Foul"), (11, "Snap"), (20, "Recovery")])

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(2):
        random.random()
    after_reroll = random.getstate()
    random.seed(8306)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    random.seed(999)
    with (
        patch("paydirt.game_engine.roll_chart_dice") as rerolled,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        game.apply_punt_penalty_decision(pending, accept_penalty=True)
    rerolled.assert_not_called()
    assert random.getstate() == after_reroll


def test_legacy_end_line_punt_fumble_reuses_previewed_depth() -> None:
    """A legacy checkpoint replays end-zone depth without rolling white dice twice."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 25, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F + 90", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
    scripted = iter([(10, "Foul"), (11, "Snap"), (20, "Recovery")])
    white_rolls = 0

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    def consuming_white() -> tuple[int, str]:
        nonlocal white_rolls
        random.random()
        white_rolls += 1
        return (4, "W4")

    random.seed(8306)
    for _ in range(4):
        random.random()
    after_preview = random.getstate()
    random.seed(8306)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll),
        patch("paydirt.game_engine.roll_white_dice", side_effect=consuming_white),
    ):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.touchdown
    assert pending.result.fumble_end_zone_depth == 4
    assert pending.result.fumble_end_zone_roll == "W4"
    facts.post_random_state = None
    pending.result.fumble_end_zone_depth = 0
    pending.result.fumble_end_zone_roll = ""
    white_rolls = 0
    decision_scripted = iter([(20, "Recovery")])

    def decision_roll() -> tuple[int, str]:
        random.random()
        return next(decision_scripted)

    random.seed(999)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=decision_roll),
        patch("paydirt.game_engine.roll_white_dice", side_effect=consuming_white),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=False)
    assert white_rolls == 1, "the decline path must reuse the reconstructed depth"
    assert random.getstate() == after_preview
    assert outcome.touchdown and game.state.home_score == 6
    assert pending.result.fumble_end_zone_depth == 4
    assert pending.result.fumble_end_zone_roll == "W4"


def test_legacy_nested_punt_fumble_accepts_initial_recovery_facts() -> None:
    """A legacy chained save stores the initial recoverer while replay reports final possession."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 40, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F - 10", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
        chart.special_teams.interception_return = {14: "F + 8"}
    rolls = [(10, "Foul"), (11, "Snap"), (17, "Recovery"), (14, "Ret 14"), (35, "Recovery 35")]
    scripted = iter(rolls)

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(len(rolls)):
        random.random()
    after_preview = random.getstate()
    random.seed(8306)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.offense_recovers is False and facts.possession_home is False
    facts.offense_recovers = True
    facts.post_random_state = None
    pending.result.fumble_recovered = True
    decision_rolls = iter(rolls[2:])

    def decision_roll() -> tuple[int, str]:
        random.random()
        return next(decision_rolls)

    random.seed(999)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=decision_roll),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=False)
    assert random.getstate() == after_preview
    assert outcome.turnover is True
    assert game.state.is_home_possession is False
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
        facts.ball_position, facts.down, facts.yards_to_go,
    )


def test_legacy_offsetting_punt_fumble_still_commits_preview_rolls() -> None:
    """A legacy nullified return still consumes its previewed recovery and return dice."""
    game = make_sample_game()
    game.state.is_home_possession = True
    game.state.ball_position, game.state.down, game.state.yards_to_go = 40, 2, 8
    game.state.quarter, game.state.time_remaining = 2, 10
    game.state.home_chart.special_teams.punt = {10: "OFF 5", 11: "F - 10", 12: "40*"}
    for chart in (game.state.home_chart, game.state.away_chart):
        chart.peripheral.fumble_recovered_range = (10, 31)
        chart.special_teams.punt_return = {20: "0"}
        chart.special_teams.interception_return = {14: "DEF 15", 15: "OFF 15"}
    rolls = [(10, "Foul"), (11, "Snap"), (17, "Recovery"), (14, "Ret 14"), (15, "Reroll 15")]
    scripted = iter(rolls)

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(len(rolls)):
        random.random()
    after_preview = random.getstate()
    random.seed(8306)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll):
        pending = game.run_play(PlayType.PUNT, DefenseType.STANDARD)
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.replay_down
    facts.recovery_roll = 0
    facts.offense_recovers = False
    facts.post_random_state = None
    pending.result.fumble_return_chain = None
    pending.result.fumble_recovery_roll = 0
    pending.result.fumble_recovered = False
    pending.result.fumble_resolved = False
    decision_rolls = iter(rolls[2:])

    def decision_roll() -> tuple[int, str]:
        random.random()
        return next(decision_rolls)

    random.seed(999)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=decision_roll),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_punt_penalty_decision(pending, accept_penalty=False)
    assert random.getstate() == after_preview
    assert outcome.result.replay_down is True
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (40, 2, 8)


def test_pending_snap_penalty_has_a_core_owned_enforcement_preview() -> None:
    _, pending, _ = pending_snap("OFF 5", 2)
    preview = pending.penalty_choice.penalty_options[0].result_preview
    assert preview == "2nd & 13 at HOME 35"


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"])
def test_accepted_snap_reroll_reports_the_applied_penalty(foul: str) -> None:
    game, pending, _ = pending_snap(foul, 2)
    outcome = game.apply_punt_penalty_decision(pending, accept_penalty=True)
    expected = ResultType.PENALTY_OFFENSE if foul.startswith("OFF") else ResultType.PENALTY_DEFENSE
    assert outcome.result.result_type == expected
    assert not outcome.result.punt_snap_fumble
    assert outcome.penalty_choice.play_result.result_type == ResultType.FUMBLE


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"])
def test_cli_displays_core_snap_preview_instead_of_fabricated_punt(
    foul: str, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture,
) -> None:
    from paydirt import interactive_game as cli

    game, pending, _ = pending_snap(foul, 2)
    preview = "Synthetic engine snap fumble preview; recovery pending"
    pending.penalty_choice.play_result_preview = preview
    monkeypatch.setattr("builtins.input", lambda *args: "1")
    human_home = foul.startswith("DEF")
    with patch("paydirt.game_engine.roll_chart_dice", return_value=(20, "recovery")):
        cli.handle_penalty_decision(game, pending, human_home, human_home)
    output = capsys.readouterr().out
    choice = next(line for line in output.splitlines() if "[1] Accept PLAY result:" in line)
    assert preview in choice
    assert "Punt stands as called" not in choice
