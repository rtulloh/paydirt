"""Scrimmage fumbles resolve recovery before the penalty choice is offered."""

import random
from contextlib import ExitStack
from copy import deepcopy
from unittest.mock import patch

import pytest

from paydirt.computer_ai import cpu_should_accept_penalty
from paydirt.game_engine import PaydirtGameEngine
from paydirt.game_state import PenaltySituation
from paydirt.interactive_game import handle_penalty_decision
from paydirt.play_presentation import format_compact_trace
from paydirt.play_resolver import (
    ColumnResult,
    DefenseType,
    PenaltyChoice,
    PenaltyOption,
    PlayResult,
    PlayType,
    ResultType,
)
from paydirt.utils import format_field_position_with_team
from tests.game_fixtures import make_sample_game

RECOVERY_RANGE = (10, 31)


def pending_scrimmage_foul(
    foul: str,
    recovery: int,
    *,
    ball_position: int = 50,
    down: int = 3,
    yards_to_go: int = 8,
    return_roll: int | None = None,
    return_cells: dict[int, str] | None = None,
    engine_return_rolls: list[tuple[int, str]] | None = None,
    out_of_bounds_designation: bool = False,
    fumble_result: str = "F + 20",
    quarter: int = 2,
    time_remaining: float = 10,
    home_score: int = 0,
    away_score: int = 0,
    away_timeouts: int = 3,
) -> tuple[PaydirtGameEngine, object, object | None]:
    """Return a pending scrimmage fumble with synthetic penalty and chart rolls."""
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = ball_position, down, yards_to_go
    state.quarter, state.time_remaining = quarter, time_remaining
    state.home_score, state.away_score = home_score, away_score
    state.away_timeouts = away_timeouts
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
        if return_cells is not None:
            chart.special_teams.interception_return = dict(return_cells)
        elif return_roll is not None:
            chart.special_teams.interception_return = {return_roll: "12"}

    with ExitStack() as stack:
        stack.enter_context(
            patch("paydirt.play_resolver.roll_defense_dice", return_value=(1, 1, 2))
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_defense_modifier", return_value="0")
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.get_offense_result",
                side_effect=[foul, fumble_result],
            )
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.roll_chart_dice",
                side_effect=[(10, "Penalty"), (20, "Fumble")],
            )
        )
        engine_dice = [(recovery, "Recovery")]
        if engine_return_rolls is not None:
            engine_dice.extend(engine_return_rolls)
        elif return_roll is not None:
            engine_dice.append((return_roll, f"Return {return_roll}"))
        engine_rolls = stack.enter_context(
            patch("paydirt.game_engine.roll_chart_dice", side_effect=engine_dice)
        )
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS,
            DefenseType.STANDARD,
            out_of_bounds_designation=out_of_bounds_designation,
        )
    return game, pending, engine_rolls


@pytest.mark.parametrize(
    ("foul", "offended_team"),
    [("OFF 5", "defense"), ("DEF 5", "offense")],
    ids=["defense-chooses", "offense-chooses"],
)
@pytest.mark.parametrize(
    ("recovery", "recovering_home", "offense_recovers"),
    [(20, True, True), (35, False, False)],
    ids=["offense-recovers", "defense-recovers"],
)
def test_pending_scrimmage_fumble_names_recovering_team_and_situation(
    foul: str,
    offended_team: str,
    recovery: int,
    recovering_home: bool,
    offense_recovers: bool,
) -> None:
    game, pending, _ = pending_scrimmage_foul(foul, recovery)
    assert pending.pending_penalty_decision
    assert pending.penalty_choice.offended_team == offended_team

    facts = pending.pending_fumble_facts
    assert facts is not None, "a pending scrimmage fumble must carry recovery facts"
    assert facts.recovery_roll == recovery
    assert facts.offense_recovers is offense_recovers
    assert facts.possession_home is recovering_home
    assert pending.turnover is (not offense_recovers)
    assert (facts.ball_position, facts.down, facts.yards_to_go) == (
        70 if offense_recovers else 30,
        1,
        10,
    )

    preview = pending.penalty_choice.play_result_preview
    assert preview is not None
    recovering_team = "HOME" if recovering_home else "AWAY"
    assert preview.startswith("Fumble (F + 20): ")
    assert f"{recovering_team} recovers" in preview
    assert "1st & 10 at " in preview
    assert "AWAY 30" in preview

    assert game.state.is_home_possession is True
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (50, 3, 8)
    assert game.state.home_score == game.state.away_score == 0
    assert game.state.home_stats.turnovers == game.state.away_stats.turnovers == 0
    assert game.state.home_stats.fumbles_lost == game.state.away_stats.fumbles_lost == 0
    assert not game.play_log
    assert game.state.time_remaining == 10

    preview_choice = game.get_penalty_choice_preview(pending)
    assert preview_choice is not None
    assert preview_choice.play_result_preview == preview
    assert pending.pending_fumble_facts is facts


@pytest.mark.parametrize("foul", ["OFF 5", "DEF 5"], ids=["offense-foul", "defense-foul"])
@pytest.mark.parametrize("recovery", [20, 35], ids=["offense-recovers", "defense-recovers"])
@pytest.mark.parametrize(
    "accept_play",
    [True, False],
    ids=["decline-keep-fumble", "accept-penalty"],
)
def test_scrimmage_fumble_decision_matches_preview_without_reroll(
    foul: str, recovery: int, accept_play: bool,
) -> None:
    game, pending, _ = pending_scrimmage_foul(foul, recovery)
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert pending.penalty_choice.play_result_preview is not None

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=accept_play)
    rerolled.assert_not_called()
    assert not final.pending_penalty_decision

    if accept_play:
        assert game.state.is_home_possession is facts.possession_home
        assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
            facts.ball_position,
            facts.down,
            facts.yards_to_go,
        )
        assert (game.state.home_score, game.state.away_score) == (
            facts.home_score,
            facts.away_score,
        )
        assert final.turnover is (not facts.offense_recovers)
        assert game.state.home_stats.fumbles_lost == (0 if facts.offense_recovers else 1)
        assert final.result.result_type == ResultType.FUMBLE
    else:
        if foul == "OFF 5":
            assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
                45, 3, 13,
            )
            assert game.state.home_stats.penalties == 1
        else:
            assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
                55, 3, 3,
            )
            assert game.state.away_stats.penalties == 1
        assert game.state.is_home_possession is True
        assert game.state.home_stats.fumbles_lost == 0
        assert game.state.home_stats.turnovers == 0
        assert final.penalty_applied is True


@pytest.mark.parametrize(
    "recovery", [20, 35], ids=["offense-recovers", "defense-recovers"],
)
def test_accepted_penalty_trace_omits_discarded_fumble_recovery_rolls(
    recovery: int,
) -> None:
    game, pending, _ = pending_scrimmage_foul("OFF 5", recovery, return_roll=12)
    pending_trace = format_compact_trace(pending)
    assert f'R:{recovery}→' in pending_trace

    final = game.apply_penalty_decision(pending, accept_play=False, penalty_index=0)

    trace = format_compact_trace(final)
    assert trace == '(O:20→"F + 20" | D:2→"0" | F+#)'
    assert "R:" not in trace
    assert "Ret:" not in trace


@pytest.mark.parametrize(
    ("recovery", "recovering_home"),
    [(17, True), (37, False)],
    ids=["offense-fumble-return", "defense-fumble-return"],
)
def test_pending_chained_fumble_return_is_previewed_and_replayed_once(
    recovery: int, recovering_home: bool,
) -> None:
    game, pending, engine_rolls = pending_scrimmage_foul(
        "OFF 5", recovery, return_roll=17,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert engine_rolls is not None
    assert engine_rolls.call_count == 2
    assert pending.result.fumble_return_chain is not None

    preview = pending.penalty_choice.play_result_preview
    assert preview is not None
    recovering_team = "HOME" if recovering_home else "AWAY"
    defending_team = "AWAY" if recovering_home else "HOME"
    expected_spot = format_field_position_with_team(
        facts.ball_position, recovering_team, defending_team,
    )
    assert f"{recovering_team} recovers" in preview
    assert expected_spot in preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert game.state.is_home_possession is facts.possession_home
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
        facts.ball_position,
        facts.down,
        facts.yards_to_go,
    )
    assert final.turnover is (not recovering_home)


def test_pending_nested_fumble_return_flips_possession_and_preview() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        17,
        down=3,
        return_cells={14: "F + 8"},
        engine_return_rolls=[(14, "Ret 14"), (35, "Recovery 35")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.offense_recovers is False
    assert facts.possession_home is False
    assert (facts.ball_position, facts.down, facts.yards_to_go) == (22, 1, 10)
    assert facts.turnover_on_downs is False

    preview = pending.penalty_choice.play_result_preview
    assert preview is not None
    assert "AWAY recovers" in preview
    assert "on downs" not in preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert final.result.fumble_recovered is False
    assert final.turnover is True
    assert final.turnover_on_downs is False
    assert "offense keeps possession" not in final.description
    assert game.state.is_home_possession is False
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (22, 1, 10)
    assert game.state.home_stats.fumbles_lost == 1


def test_pending_nested_fumble_return_restores_original_offense() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        37,
        down=3,
        return_cells={14: "F + 8"},
        engine_return_rolls=[(14, "Ret 14"), (35, "Recovery 35")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.offense_recovers is True
    assert facts.possession_home is True
    assert (facts.ball_position, facts.down, facts.yards_to_go) == (62, 1, 10)
    assert facts.turnover_on_downs is False

    preview = pending.penalty_choice.play_result_preview
    assert preview is not None
    assert "HOME recovers" in preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert final.result.fumble_recovered is True
    assert final.turnover is False
    assert final.turnover_on_downs is False
    assert game.state.is_home_possession is True
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (62, 1, 10)


@pytest.mark.parametrize(
    ("recovery", "expected_preview"),
    [
        (20, "HOME recovers for a TOUCHDOWN!"),
        (35, "AWAY recovers"),
    ],
    ids=["offense-end-zone-touchdown", "defense-end-zone-touchback"],
)
def test_pending_end_zone_fumble_preview_does_not_score_before_choice(
    recovery: int, expected_preview: str,
) -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5", recovery, ball_position=90, down=2, yards_to_go=10,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert expected_preview in pending.penalty_choice.play_result_preview
    assert game.state.home_score == game.state.away_score == 0
    assert not game.state.scoring_plays
    assert facts.touchdown is (recovery == 20)


@pytest.mark.parametrize(
    ("recovery", "expected_recovering", "expected_scoring", "kind"),
    [
        (20, "HOME", "AWAY", "safety"),
        (35, "AWAY", "HOME", "touchdown"),
    ],
    ids=["offense-own-end-zone-safety", "defense-own-end-zone-touchdown"],
)
def test_pending_own_end_zone_fumble_preview_names_the_recoverer(
    recovery: int,
    expected_recovering: str,
    expected_scoring: str,
    kind: str,
) -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        recovery,
        ball_position=4,
        down=2,
        yards_to_go=10,
        fumble_result="F - 10",
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    preview = pending.penalty_choice.play_result_preview
    assert preview is not None
    if kind == "safety":
        assert facts.safety and not facts.touchdown
        assert f"{expected_recovering} recovers in its own end zone - SAFETY" in preview
        assert f"{expected_scoring} scores 2" in preview
    else:
        assert facts.touchdown and not facts.safety
        assert f"{expected_recovering} recovers for a TOUCHDOWN!" in preview
    assert game.state.home_score == game.state.away_score == 0


def test_return_derived_safety_preview_distinguishes_the_recovery_spot() -> None:
    """A return that reaches the end zone is not a recovery in the end zone."""
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        17,
        ball_position=50,
        down=2,
        yards_to_go=8,
        return_cells={14: "-80"},
        engine_return_rolls=[(14, "Ret 14")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.safety
    preview = pending.penalty_choice.play_result_preview
    assert "recovers in its own end zone" not in preview
    assert "HOME recovers, return ends in its own end zone - SAFETY - AWAY scores 2" in preview
    assert game.state.home_score == game.state.away_score == 0


def test_pending_fumble_preview_includes_clock_designation_cost() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5", 20, out_of_bounds_designation=True,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert (facts.ball_position, facts.down, facts.yards_to_go) == (65, 1, 10)
    assert "AWAY 35" in pending.penalty_choice.play_result_preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
        65, 1, 10,
    )
    assert final.result.result_type == ResultType.FUMBLE


def test_unresolved_qt_fumble_resolves_recovery_once_before_choice() -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE

    with ExitStack() as stack:
        stack.enter_context(
            patch("paydirt.play_resolver.roll_defense_dice", return_value=(1, 1, 2))
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_defense_modifier", return_value="0")
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_offense_result", side_effect=["OFF 5", "QT"])
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.resolve_qb_scramble",
                return_value=ColumnResult(yards=-5, is_fumble=True),
            )
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.roll_chart_dice",
                side_effect=[(10, "Penalty"), (20, "QT"), (23, "QT 23")],
            )
        )
        engine_rolls = stack.enter_context(
            patch("paydirt.game_engine.roll_chart_dice", return_value=(20, "Recovery"))
        )
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )

    facts = pending.pending_fumble_facts
    assert facts is not None
    assert engine_rolls.call_count == 1
    assert facts.recovery_roll == 20
    assert facts.offense_recovers is True
    assert pending.result.result_type == ResultType.FUMBLE
    assert pending.result.fumble_resolved is True
    assert pending.result.fumble_recovery_roll == 20
    assert "HOME recovers" in pending.penalty_choice.play_result_preview
    assert "HOME 45" in pending.penalty_choice.play_result_preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert game.state.is_home_possession
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
        45, 4, 13,
    )
    assert final.result.result_type == ResultType.FUMBLE


def test_unresolved_end_line_fumble_reuses_end_zone_depth_on_decline() -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 90, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE

    with ExitStack() as stack:
        stack.enter_context(
            patch("paydirt.play_resolver.roll_defense_dice", return_value=(1, 1, 2))
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_defense_modifier", return_value="0")
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_offense_result", side_effect=["OFF 5", "QT"])
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.resolve_qb_scramble",
                return_value=ColumnResult(yards=20, is_fumble=True),
            )
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.roll_chart_dice",
                side_effect=[(10, "Penalty"), (20, "QT"), (23, "QT 23")],
            )
        )
        stack.enter_context(
            patch("paydirt.game_engine.roll_chart_dice", return_value=(20, "Recovery"))
        )
        white = stack.enter_context(
            patch(
                "paydirt.game_engine.roll_white_dice",
                side_effect=[(7, "W3+W4=7"), (2, "W1+W1=2")],
            )
        )
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )

    facts = pending.pending_fumble_facts
    assert facts is not None and facts.touchdown
    assert white.call_count == 1
    assert (facts.ball_position, facts.away_score) == (97, 0)

    with (
        patch("paydirt.game_engine.roll_chart_dice") as rerolled,
        patch("paydirt.game_engine.roll_white_dice") as white_again,
    ):
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    white_again.assert_not_called()
    assert final.result.fumble_end_zone_depth == 7
    assert final.result.fumble_end_zone_roll == "W3+W4=7"
    assert "W3+W4=7" in final.description
    assert game.state.home_score == 6


def test_pending_fumble_preview_leaves_dice_stream_untouched() -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
        chart.special_teams.interception_return = {roll: "0" for roll in range(10, 40)}
    choice = PenaltyChoice(
        PlayResult(
            ResultType.FUMBLE,
            yards=20,
            description="FUMBLE! 20 yards before fumble",
            raw_result="F + 20",
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )

    random.seed(8306)
    before = random.getstate()
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )

    assert random.getstate() == before
    facts = pending.pending_fumble_facts
    assert facts is not None
    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert game.state.is_home_possession is facts.possession_home
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (
        facts.ball_position,
        facts.down,
        facts.yards_to_go,
    )
    assert final.result.result_type == ResultType.FUMBLE


@pytest.mark.parametrize("accept_play", [True, False], ids=["keep-fumble", "accept-penalty"])
def test_fumble_decision_commits_preview_rolls_only_when_kept(accept_play: bool) -> None:
    """Keeping the play consumes the resolved recovery draw; enforcing rewinds it."""
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
        chart.special_teams.interception_return = {roll: "0" for roll in range(10, 40)}
    choice = PenaltyChoice(
        PlayResult(
            ResultType.FUMBLE,
            yards=20,
            description="FUMBLE! 20 yards before fumble",
            raw_result="F + 20",
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )
    random.seed(8306)
    before = random.getstate()
    random.random()
    after_recovery = random.getstate()

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return (20, "Recovery")

    random.seed(8306)
    with (
        patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice),
        patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll),
    ):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )
    assert random.getstate() == before, "the pending preview must not disturb live dice"
    assert pending.pending_fumble_facts is not None

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        game.apply_penalty_decision(pending, accept_play=accept_play)
    rerolled.assert_not_called()
    assert random.getstate() == (after_recovery if accept_play else before)


@pytest.mark.parametrize("accept_play", [True, False], ids=["keep-fumble", "accept-penalty"])
def test_restored_fumble_decision_uses_saved_preview_rng(accept_play: bool) -> None:
    """A restored pending fumble restores the saved stream for either choice."""
    random.seed(8306)
    game, pending, _ = pending_scrimmage_foul("OFF 5", 20)
    facts = pending.pending_fumble_facts
    assert facts is not None
    random.seed(999)
    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        game.apply_penalty_decision(pending, accept_play=accept_play)
    rerolled.assert_not_called()
    assert random.getstate() == (
        facts.post_random_state if accept_play else facts.random_state
    )


def test_fumble_decision_without_saved_post_state_derives_consumed_draws() -> None:
    """A legacy pending fumble derives the post-recovery stream from its preview."""
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
        chart.special_teams.interception_return = {roll: "0" for roll in range(10, 40)}
    choice = PenaltyChoice(
        PlayResult(
            ResultType.FUMBLE,
            yards=20,
            description="FUMBLE! 20 yards before fumble",
            raw_result="F + 20",
        ),
        [PenaltyOption("OFF", "OFF 5", 5, "Offensive penalty, 5 yards")],
        offended_team="defense",
    )
    random.seed(8306)
    random.random()
    after_recovery = random.getstate()

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return (20, "Recovery")

    random.seed(8306)
    with (
        patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice),
        patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll),
    ):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )
    facts = pending.pending_fumble_facts
    assert facts is not None
    facts.post_random_state = None

    def decision_roll() -> tuple[int, str]:
        random.random()
        return (20, "Recovery")

    random.seed(999)
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=decision_roll):
        game.apply_penalty_decision(pending, accept_play=True)
    assert random.getstate() == after_recovery


@pytest.mark.parametrize("accept_play", [True, False], ids=["keep-fumble", "accept-penalty"])
def test_real_resolver_preview_rewinds_only_recovery_draw_when_penalty_enforced(
    accept_play: bool,
) -> None:
    """A real penalized fumble leaves the recovery draw unused when enforced."""
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    for chart in (state.home_chart, state.away_chart):
        chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
        chart.special_teams.interception_return = {roll: "0" for roll in range(10, 40)}
    scripted = iter([(10, "Penalty"), (20, "Fumble"), (20, "Recovery")])

    def consuming_roll() -> tuple[int, str]:
        random.random()
        return next(scripted)

    random.seed(8306)
    for _ in range(2):
        random.random()
    after_rerolls = random.getstate()
    random.random()
    after_recovery = random.getstate()
    random.seed(8306)
    with ExitStack() as stack:
        stack.enter_context(
            patch("paydirt.play_resolver.roll_defense_dice", return_value=(1, 1, 2))
        )
        stack.enter_context(
            patch("paydirt.play_resolver.get_defense_modifier", return_value="0")
        )
        stack.enter_context(
            patch(
                "paydirt.play_resolver.get_offense_result",
                side_effect=["OFF 5", "F + 20"],
            )
        )
        stack.enter_context(
            patch("paydirt.play_resolver.roll_chart_dice", side_effect=consuming_roll)
        )
        stack.enter_context(
            patch("paydirt.game_engine.roll_chart_dice", side_effect=consuming_roll)
        )
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )
    assert pending.pending_penalty_decision
    assert pending.pending_fumble_facts is not None
    assert random.getstate() == after_rerolls

    with (
        patch("paydirt.game_engine.roll_chart_dice") as rerolled,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        game.apply_penalty_decision(pending, accept_play=accept_play)
    rerolled.assert_not_called()
    assert random.getstate() == (after_recovery if accept_play else after_rerolls)


def test_late_game_fumble_guard_projects_the_resolved_return_chain() -> None:
    """Both real choices allow a kneel-out; the guard must not keep the play."""
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        17,
        ball_position=50,
        down=3,
        yards_to_go=10,
        fumble_result="F + 5",
        return_cells={14: "10"},
        engine_return_rolls=[(14, "Ret 14")],
        quarter=4,
        time_remaining=35 / 60,
        home_score=7,
        away_score=0,
        away_timeouts=0,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert (facts.possession_home, facts.down, facts.yards_to_go) == (True, 1, 10)
    assert pending.retained_play_situation is not None
    assert pending.retained_play_situation.quarter == 4
    assert pending.retained_play_situation.time_remaining == pytest.approx(24 / 60)
    assert pending.penalty_situations[0].quarter == 4
    assert pending.penalty_situations[0].time_remaining == pytest.approx(28 / 60)

    clone = deepcopy(game)
    clone.apply_penalty_decision(deepcopy(pending), accept_play=True)
    projected = game._project_scrimmage_penalty_situation(pending, True)
    assert projected is not None
    assert (projected.ball_position, projected.down, projected.yards_to_go) == (
        clone.state.ball_position, clone.state.down, clone.state.yards_to_go,
    )
    assert projected.quarter == clone.state.quarter
    assert projected.time_remaining == pytest.approx(clone.state.time_remaining)

    assert cpu_should_accept_penalty(
        pending, is_human_offense=True, human_is_home=True, game=game,
    ) == (False, 0)


@pytest.mark.parametrize("recovery", [17, 37], ids=["offense-recovery", "defense-recovery"])
def test_pending_offsetting_return_fouls_replay_the_down_on_decline(recovery: int) -> None:
    game, pending, engine_rolls = pending_scrimmage_foul(
        "OFF 5",
        recovery,
        return_cells={14: "DEF 15", 15: "OFF 15"},
        engine_return_rolls=[(14, "Ret 14"), (15, "Ret 15")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.replay_down
    assert engine_rolls is not None and engine_rolls.call_count == 3
    assert "offsetting penalties on the return nullify the play - replay the down" in (
        pending.penalty_choice.play_result_preview
    )
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (50, 3, 8)
    assert game.state.home_stats.fumbles_lost == game.state.away_stats.fumbles_lost == 0

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert final.result.replay_down and not final.turnover
    assert game.state.is_home_possession
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (50, 3, 8)
    assert game.state.home_stats.fumbles_lost == game.state.away_stats.fumbles_lost == 0


@pytest.mark.parametrize(
    ("foul", "fumble_result", "expected_position", "expected_ytg"),
    [
        ("OFF 5", "F - 5", 45, 13),
        ("DEF 5", "F + 8", 55, 3),
    ],
    ids=["defense-enforces-offensive-foul", "offense-enforces-defensive-foul"],
)
@pytest.mark.parametrize("recovery", [17, 37], ids=["offense-recovers", "defense-recovers"])
def test_offsetting_return_replay_compares_enforced_foul_situation(
    foul: str,
    fumble_result: str,
    expected_position: int,
    expected_ytg: int,
    recovery: int,
) -> None:
    game, pending, _ = pending_scrimmage_foul(
        foul,
        recovery,
        fumble_result=fumble_result,
        return_cells={14: "DEF 15", 15: "OFF 15"},
        engine_return_rolls=[(14, "Ret 14"), (15, "Ret 15")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.replay_down
    assert pending.retained_play_situation == PenaltySituation(50, 3, 8, False)
    assert pending.penalty_situations == {
        0: PenaltySituation(expected_position, 3, expected_ytg, False)
    }
    assert cpu_should_accept_penalty(
        pending, is_human_offense=True, human_is_home=True, game=game,
    ) == (False, 0)


def test_fourth_down_own_recovery_previews_turnover_on_downs() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5", 20, ball_position=50, down=4, yards_to_go=30,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.offense_recovers and facts.turnover_on_downs
    assert "HOME recovers; AWAY takes over on downs" in (
        pending.penalty_choice.play_result_preview
    )
    assert "takes over on downs" in pending.penalty_choice.play_result_preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert final.turnover is True
    assert not game.state.is_home_possession
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (30, 1, 10)
    assert game.state.home_stats.fumbles_lost == 0


def test_fourth_down_return_chain_previews_turnover_on_downs_and_credits_yards() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "OFF 5",
        17,
        ball_position=50,
        down=4,
        yards_to_go=30,
        return_cells={14: "5"},
        engine_return_rolls=[(14, "Ret 14")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert facts.turnover_on_downs
    assert facts.possession_home is False
    assert (facts.ball_position, facts.down, facts.yards_to_go) == (25, 1, 10)
    assert "HOME recovers; AWAY takes over on downs at AWAY 25" in (
        pending.penalty_choice.play_result_preview
    )
    assert "AWAY takes over on downs at AWAY 25" in pending.penalty_choice.play_result_preview

    with patch("paydirt.game_engine.roll_chart_dice") as rerolled:
        final = game.apply_penalty_decision(pending, accept_play=True)
    rerolled.assert_not_called()
    assert final.yards_gained == 25
    assert final.turnover and final.turnover_on_downs
    assert final.result.fumble_recovered is True
    assert game.state.is_home_possession is False
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (25, 1, 10)


def test_pending_fumble_touchdown_drives_cpu_choice() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "DEF 30", 20, ball_position=90,
    )
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.touchdown
    assert pending.projected_touchdown is True
    assert cpu_should_accept_penalty(
        pending, is_human_offense=True, human_is_home=True, game=game,
    )[0] is True


def test_pending_fumble_return_spot_drives_cpu_choice() -> None:
    game, pending, _ = pending_scrimmage_foul(
        "DEF 30",
        17,
        ball_position=50,
        yards_to_go=8,
        return_cells={14: "20"},
        engine_return_rolls=[(14, "Ret 14")],
    )
    facts = pending.pending_fumble_facts
    assert facts is not None
    assert (facts.possession_home, facts.ball_position, facts.down) == (True, 90, 1)
    retained = pending.retained_play_situation
    assert retained is not None and retained.first_down and retained.ball_position == 90
    assert cpu_should_accept_penalty(
        pending, is_human_offense=True, human_is_home=True, game=game,
    )[0] is True


def test_terminal_uses_pending_scrimmage_fumble_preview(monkeypatch, capsys) -> None:
    game, pending, _ = pending_scrimmage_foul("OFF 5", 20, return_roll=17)
    facts = pending.pending_fumble_facts
    assert facts is not None
    preview = facts.preview
    assert "HOME recovers" in preview

    monkeypatch.setattr("builtins.input", lambda _: "1")
    handle_penalty_decision(game, pending, is_human_offense=False, human_is_home=True)
    output = capsys.readouterr().out
    assert output.count(preview) >= 2
    assert "FUMBLE - Offense recovers" not in output


def test_defensive_penalty_retained_fumble_keeps_its_type_and_recovery() -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 50, 3, 8
    state.quarter, state.time_remaining = 2, 10
    choice = PenaltyChoice(
        PlayResult(
            ResultType.FUMBLE,
            yards=5,
            offense_yards=20,
            defense_modifier="DEF 5",
            description="FUMBLE! 20 yards before fumble",
            raw_result="F + 20",
            fumble_recovered=True,
            fumble_recovery_roll=20,
            fumble_resolved=True,
        ),
        [PenaltyOption("DEF", "DEF 5", 5, "Defensive penalty, 5 yards")],
        offended_team="offense",
    )
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )
    assert "HOME recovers" in pending.penalty_choice.play_result_preview
    preview_choice = game.get_penalty_choice_preview(pending)
    assert preview_choice is not None
    assert "Fumble (F + 20): HOME recovers" in preview_choice.play_result_preview
    assert "+20 yards" not in preview_choice.play_result_preview

    final = game.apply_penalty_decision(pending, accept_play=True)
    assert final.result.result_type == ResultType.FUMBLE
    assert final.result.fumble_recovery_roll == 20
    assert game.state.is_home_possession
    assert (game.state.ball_position, game.state.down, game.state.yards_to_go) == (70, 1, 10)
    assert game.state.home_stats.fumbles_lost == 0


def test_defensive_penalty_fumble_safety_uses_resolved_recovery_preview(
    monkeypatch, capsys,
) -> None:
    game = make_sample_game()
    state = game.state
    state.is_home_possession = True
    state.ball_position, state.down, state.yards_to_go = 4, 2, 10
    state.quarter, state.time_remaining = 2, 10
    state.home_chart.peripheral.fumble_recovered_range = RECOVERY_RANGE
    choice = PenaltyChoice(
        PlayResult(
            ResultType.FUMBLE,
            yards=5,
            offense_yards=-10,
            defense_modifier="DEF 5",
            description="FUMBLE! 10 yards before fumble",
            raw_result="F - 10",
            fumble_recovered=True,
            fumble_recovery_roll=20,
            fumble_resolved=True,
        ),
        [PenaltyOption("DEF", "DEF 5", 5, "Defensive penalty, 5 yards")],
        offended_team="offense",
    )
    with patch("paydirt.game_engine.resolve_play_with_penalties", return_value=choice):
        pending = game.run_play_with_penalty_procedure(
            PlayType.SHORT_PASS, DefenseType.STANDARD,
        )
    facts = pending.pending_fumble_facts
    assert facts is not None and facts.safety
    assert game.get_penalty_safety_preview(pending) is None
    assert pending.penalty_choice.play_result_preview == facts.preview

    monkeypatch.setattr("builtins.input", lambda _: "1")
    handle_penalty_decision(game, pending, is_human_offense=True, human_is_home=True)
    output = capsys.readouterr().out
    assert output.count(facts.preview) >= 2
    assert "concedes 2 points" not in output
