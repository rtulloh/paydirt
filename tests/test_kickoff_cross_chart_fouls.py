"""Kick/return fouls identify teams before offsetting or enforcing a foul."""

from unittest.mock import patch

import pytest

from paydirt.game_engine import PaydirtGameEngine
from paydirt.play_presentation import clean_play_narrative, format_compact_trace
from tests.game_fixtures import make_sample_game


def kickoff_game(kicking_home: bool, kick_foul: str, return_foul: str) -> PaydirtGameEngine:
    game = make_sample_game()
    kicker = game.state.home_chart if kicking_home else game.state.away_chart
    receiver = game.state.away_chart if kicking_home else game.state.home_chart
    kicker.special_teams.kickoff.update({10: kick_foul, 11: "60", 24: "60"})
    receiver.special_teams.kickoff_return.update({12: return_foul, 13: "20", 25: "20"})
    game.state.time_remaining = 8
    return game


@pytest.mark.parametrize("kicking_home", [False, True])
@pytest.mark.parametrize("kind", ["OFF", "DEF"])
@pytest.mark.parametrize("accept", [False, True])
def test_same_team_fouls_offer_rekick_or_resolved_return(
    kicking_home: bool, kind: str, accept: bool,
) -> None:
    game = kickoff_game(kicking_home, f"{kind} 10", f"{kind} 15")
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")]) as dice:
        pending = game.kickoff(kicking_home=kicking_home)
    assert dice.call_count == 3
    assert pending.pending_penalty_decision
    # Kickoff consumers consistently treat the receiving team as offense.
    assert pending.penalty_choice.offended_team == ("defense" if kind == "OFF" else "offense")
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0
    assert game.state.time_remaining == 8
    rolls = [(24, "Rekick"), (25, "Fresh return")] if accept else [(13, "Return reroll")]
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_kickoff_penalty_decision(pending, accept)
    assert dice.call_count == len(rolls)
    assert not outcome.pending_penalty_decision
    assert game.state.is_home_possession is (not kicking_home)
    expected_spot = (15 if kind == "OFF" else 35) if accept else (13 if kind == "OFF" else 40)
    assert game.state.ball_position == expected_spot
    fouling_home = not kicking_home if kind == "OFF" else kicking_home
    stats = game.state.home_stats if fouling_home else game.state.away_stats
    other = game.state.away_stats if fouling_home else game.state.home_stats
    expected_yards = 10 if accept else 12 if kind == "OFF" else 15
    assert (stats.penalties, stats.penalty_yards) == (1, expected_yards)
    assert other.penalties == 0
    assert len(game.play_log) == 1
    assert not hasattr(game, "_pending_kickoff_penalty_state")
    if accept:
        # An accepted kick-chart penalty re-kicks: present only the enforced
        # kick/return trace, never the nullified pre-reroll dice (#353).
        assert 'KO:24→"60"' in outcome.description
        assert 'RT:25→"20"' in outcome.description
        assert 'KO:10→"' not in outcome.description
        assert 'KO reroll:11→"60"' not in outcome.description
        assert 'RT:12→"' not in outcome.description
    else:
        # A declined kick-chart penalty is played as rolled, so the original
        # kick and rerolled return remain the enforced trace.
        assert 'KO:10→"' in outcome.description
        assert 'KO reroll:11→"60"' in outcome.description
        assert 'RT:12→"' in outcome.description
    assert "P:" not in outcome.description
    assert "R:" not in outcome.description


def test_accepted_kick_chart_penalty_rekick_presents_only_enforced_trace() -> None:
    """An accepted kick-chart penalty re-kick keeps only the enforced dice (#353)."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.update({11: "DEF 5", 19: "58", 36: "61"})
    receiver.special_teams.kickoff_return.update({34: "31", 24: "20"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(11, "Kick"), (19, "Reroll"), (34, "Return"), (36, "Rekick"), (24, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
        pending_trace = format_compact_trace(pending)
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert pending_trace == '(KO:11→"DEF 5" | KO reroll:19→"58" | RT:34→"31")'
    assert outcome.penalty_applied is True
    assert outcome.description.endswith('(KO:36→"61" | RT:24→"20")')
    assert "KO reroll" not in outcome.description
    assert 'KO:11→"DEF 5"' not in outcome.description
    assert 'RT:34→"31"' not in outcome.description
    assert outcome.result.dice_roll == 36
    assert outcome.result.kickoff_return_dice == 24
    narrative = clean_play_narrative(outcome.description)
    assert narrative == (
        "Kick-chart penalty accepted; re-kick. Kickoff 61 yards, returned to AWAY 29."
    )
    assert format_compact_trace(outcome) == '(KO:36→"61" | RT:24→"20")'


def test_accepted_kick_chart_penalty_nested_five_vs_fifteen_keeps_trace_suppressed() -> None:
    """A re-kick that resolves as a penalty-only five-versus-fifteen keeps suppression."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update({10: "DEF 5", 11: "60", 24: "OFF 15", 25: "60"})
    receiver.special_teams.kickoff_return.update({12: "DEF 15", 26: "DEF 5"})
    game.state.time_remaining = 8
    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")],
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(24, "Rekick foul"), (25, "Distance"), (26, "Return foul")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert outcome.penalty_applied is True
    assert outcome.retained_play_trace is False
    assert format_compact_trace(outcome) == ""
    narrative = clean_play_narrative(outcome.description)
    assert "Kick-chart penalty accepted; re-kick." in narrative
    assert "NFL Rule 14-5-1" in narrative
    assert "(KO:" not in narrative
    assert "KO reroll" not in narrative


def test_accepted_kick_chart_penalty_nested_offsetting_omits_discarded_trace() -> None:
    """A nested offsetting re-kick keeps its narrative free of discarded dice."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update(
        {10: "DEF 5", 11: "60", 20: "DEF 5", 21: "60", 23: "60"}
    )
    receiver.special_teams.kickoff_return.update({12: "DEF 15", 22: "OFF 10", 24: "20"})
    game.state.time_remaining = 8
    with patch(
        "paydirt.game_engine.roll_chart_dice",
        side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")],
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[
                (20, "Rekick foul"), (21, "Distance"), (22, "Offsetting return"),
                (23, "Enforced kick"), (24, "Enforced return"),
            ],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert outcome.description.endswith('(KO:23→"60" | RT:24→"20")')
    assert "KO reroll:21" not in outcome.description
    assert 'RT:22→"OFF 10"' not in outcome.description
    narrative = clean_play_narrative(outcome.description)
    assert narrative == (
        "Kick-chart penalty accepted; re-kick. OFFSETTING PENALTIES on kickoff; re-kick. "
        "Kickoff 60 yards, returned to AWAY 30."
    )
    assert "(KO:" not in narrative
    assert format_compact_trace(outcome) == '(KO:23→"60" | RT:24→"20")'


def test_accepted_kick_chart_penalty_nested_pending_exposes_next_choice() -> None:
    """A re-kick that draws another kick-chart foul returns the new pending choice (#353)."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update(
        {10: "DEF 5", 11: "60", 12: "DEF 5", 13: "60", 14: "61"}
    )
    receiver.special_teams.kickoff_return.update({20: "20", 21: "21", 22: "22"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Distance"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(12, "Rekick foul"), (13, "Distance"), (21, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        intermediate = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert intermediate.pending_penalty_decision is True
    assert intermediate.penalty_choice is not None
    assert intermediate.penalty_choice.kick_phase == "kick"
    assert intermediate.penalty_applied is True
    assert intermediate.retained_play_trace is False
    assert format_compact_trace(intermediate) == ""
    assert hasattr(game, "_pending_kickoff_penalty_state")
    narrative = clean_play_narrative(intermediate.description)
    assert narrative.startswith(
        "Kick-chart penalty accepted; re-kick. PENALTY on kickoff: DEF 5"
    )
    assert "re-kick from 25" in narrative
    assert "(KO:" not in narrative

    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(14, "Rekick"), (22, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        final = game.apply_kickoff_penalty_decision(intermediate, accept_penalty=True)

    assert final.pending_penalty_decision is False
    assert final.penalty_applied is True
    assert final.retained_play_trace is True
    assert format_compact_trace(final) == '(KO:14→"61" | RT:22→"22")'
    narrative = clean_play_narrative(final.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick. Kickoff 61 yards")
    assert "KO reroll" not in narrative
    assert (game.state.home_stats.penalties, game.state.home_stats.penalty_yards) == (2, 10)
    assert not hasattr(game, "_pending_kickoff_penalty_state")
    assert len(game.play_log) == 1


def test_accepted_kick_chart_penalty_nested_return_fumble_exposes_choice() -> None:
    """A re-kick return-fumble choice survives the accepted kick-chart foul (#353)."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    receiver.peripheral.fumble_recovered_range = (10, 27)
    kicker.special_teams.kickoff.update({10: "OFF 5", 11: "60", 24: "60"})
    receiver.special_teams.kickoff_return.update({20: "20", 31: "OFF 15", 13: "F + 17"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Distance"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[
                (24, "Rekick"), (31, "Return foul"), (13, "Return fumble"), (30, "Recovery"),
            ],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        intermediate = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert intermediate.pending_penalty_decision is True
    assert intermediate.penalty_choice is not None
    assert intermediate.penalty_choice.kick_phase == "return_fumble"
    assert intermediate.retained_play_trace is False
    assert format_compact_trace(intermediate) == ""
    narrative = clean_play_narrative(intermediate.description)
    assert narrative.startswith(
        "Kick-chart penalty accepted; re-kick. FUMBLE on the kickoff return"
    )
    assert "(KO:" not in narrative

    with patch("paydirt.game_engine.random.uniform", return_value=8):
        final = game.apply_kickoff_penalty_decision(intermediate, accept_penalty=False)

    assert final.pending_penalty_decision is False
    assert final.turnover is True
    assert game.state.is_home_possession is True
    assert game.state.away_stats.fumbles_lost == 1
    # The accepted kick-chart OFF 5 belongs to the receiving team; the
    # returner's OFF 15 is declined when the kicking team keeps the recovery.
    assert (game.state.away_stats.penalties, game.state.away_stats.penalty_yards) == (1, 5)
    assert game.state.home_stats.penalties == 0
    trace = format_compact_trace(final)
    assert 'KO:24→"60"' in trace
    assert 'KO:10→"' not in trace
    narrative = clean_play_narrative(final.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick.")
    assert narrative.count("Kick-chart penalty accepted; re-kick.") == 1


def test_accepted_kick_chart_penalty_rekick_retains_trace_on_return_foul() -> None:
    """A re-kick whose retained return draws a foul still reports the enforced trace (#353)."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.update({10: "DEF 5", 11: "60", 36: "61"})
    receiver.special_teams.kickoff_return.update({20: "20", 24: "OFF 15", 26: "18"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Reroll"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(36, "Rekick"), (24, "Return foul"), (26, "Return reroll")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert outcome.pending_penalty_decision is False
    assert outcome.penalty_applied is True
    assert outcome.retained_play_trace is True
    assert format_compact_trace(outcome) == (
        '(KO:36→"61" | RT:24→"OFF 15" | RT reroll:26→"18")'
    )
    narrative = clean_play_narrative(outcome.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick. Kickoff 61 yards")
    assert 'KO:10→"DEF 5"' not in outcome.description


def test_accepted_kick_chart_penalty_nested_decline_keeps_accepted_prefix() -> None:
    """Declining a nested re-kick foul keeps the earlier accepted foul in the final narrative."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update({10: "DEF 5", 11: "60", 12: "DEF 5", 13: "60"})
    receiver.special_teams.kickoff_return.update({20: "20", 21: "21"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Distance"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(12, "Rekick foul"), (13, "Distance"), (21, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        intermediate = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)

    assert intermediate.pending_penalty_decision is True
    with patch("paydirt.game_engine.random.uniform", return_value=8):
        final = game.apply_kickoff_penalty_decision(intermediate, accept_penalty=False)

    assert final.pending_penalty_decision is False
    assert final.penalty_applied is True
    narrative = clean_play_narrative(final.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick.")
    assert "(kick-chart penalty declined)" in narrative
    assert narrative.count("Kick-chart penalty accepted; re-kick.") == 1
    assert "(KO:" not in narrative
    trace = format_compact_trace(final)
    assert 'KO:12→"DEF 5"' in trace
    assert 'KO reroll:13→"60"' in trace
    assert 'KO:10→"' not in trace
    assert (game.state.home_stats.penalties, game.state.home_stats.penalty_yards) == (1, 5)


def test_strip_prior_kickoff_traces_keeps_description_without_trace() -> None:
    """A description without a kickoff trace is returned unchanged."""
    description = "Kickoff 60 yards."
    assert PaydirtGameEngine._strip_prior_kickoff_traces(description) == description


def test_accepted_kick_chart_penalty_nested_decline_return_fumble_keeps_prefix() -> None:
    """A declined nested re-kick that reaches a return-fumble choice keeps the accepted prefix."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    receiver.peripheral.fumble_recovered_range = (10, 27)
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update({10: "OFF 5", 11: "60", 12: "OFF 5", 13: "60"})
    receiver.special_teams.kickoff_return.update({20: "20", 21: "OFF 15", 13: "F + 17"})
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Distance"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(12, "Rekick foul"), (13, "Distance"), (21, "Return foul")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        intermediate = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)
    assert intermediate.pending_penalty_decision is True
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(13, "Return fumble"), (30, "Recovery")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        declined = game.apply_kickoff_penalty_decision(intermediate, accept_penalty=False)

    assert declined.pending_penalty_decision is True
    assert declined.penalty_choice is not None
    assert declined.penalty_choice.kick_phase == "return_fumble"
    declined_narrative = clean_play_narrative(declined.description)
    assert declined_narrative.startswith("Kick-chart penalty accepted; re-kick.")
    assert declined_narrative.count("Kick-chart penalty accepted; re-kick.") == 1

    with patch("paydirt.game_engine.random.uniform", return_value=8):
        final = game.apply_kickoff_penalty_decision(declined, accept_penalty=False)

    assert final.pending_penalty_decision is False
    narrative = clean_play_narrative(final.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick.")
    assert narrative.count("Kick-chart penalty accepted; re-kick.") == 1


def test_accepted_kick_chart_penalty_nested_decline_offsetting_pending_keeps_prefix() -> None:
    """An offsetting re-kick after a nested decline still carries the accepted prefix."""
    game = make_sample_game()
    kicker = game.state.home_chart
    receiver = game.state.away_chart
    kicker.special_teams.kickoff.clear()
    receiver.special_teams.kickoff_return.clear()
    kicker.special_teams.kickoff.update(
        {10: "OFF 5", 11: "60", 12: "OFF 5", 13: "60", 14: "OFF 5", 15: "60"}
    )
    receiver.special_teams.kickoff_return.update(
        {20: "20", 21: "OFF 15", 22: "DEF 5", 23: "20"}
    )
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(10, "Kick"), (11, "Distance"), (20, "Return")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff(kicking_home=True)
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[(12, "Rekick foul"), (13, "Distance"), (21, "Return foul")],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        intermediate = game.apply_kickoff_penalty_decision(pending, accept_penalty=True)
    assert intermediate.pending_penalty_decision is True
    with (
        patch(
            "paydirt.game_engine.roll_chart_dice",
            side_effect=[
                (22, "Offsetting return"), (14, "Rekick foul"), (15, "Distance"), (23, "Return"),
            ],
        ),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        offset_pending = game.apply_kickoff_penalty_decision(intermediate, accept_penalty=False)

    assert offset_pending.pending_penalty_decision is True
    with patch("paydirt.game_engine.random.uniform", return_value=8):
        final = game.apply_kickoff_penalty_decision(offset_pending, accept_penalty=False)

    assert final.pending_penalty_decision is False
    assert final.penalty_applied is True
    narrative = clean_play_narrative(final.description)
    assert narrative.startswith("Kick-chart penalty accepted; re-kick.")
    assert narrative.count("Kick-chart penalty accepted; re-kick.") == 1
    assert "(kick-chart penalty declined)" in narrative


@pytest.mark.parametrize("kicking_home", [False, True])
@pytest.mark.parametrize("kick_kind,return_kind", [("OFF", "DEF"), ("DEF", "OFF")])
def test_opposite_team_cross_chart_fouls_actually_rekick(
    kicking_home: bool, kick_kind: str, return_kind: str,
) -> None:
    game = kickoff_game(kicking_home, f"{kick_kind} 10", f"{return_kind} 15")
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[
            (10, "Kick"), (11, "Distance"), (12, "Return"), (24, "Rekick"), (25, "Fresh return"),
        ]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff(kicking_home=kicking_home)
    assert dice.call_count == 5
    assert not outcome.pending_penalty_decision
    assert game.state.is_home_possession is (not kicking_home)
    assert game.state.ball_position == 25
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0
    assert round((8 - game.state.time_remaining) * 60) == 18
    assert len(game.play_log) == 1
    assert "OFFSETTING" in outcome.description
    for trace in ('KO:10→"', 'KO reroll:11→"60"', 'RT:12→"', 'KO:24→"60"', 'RT:25→"20"'):
        assert trace in outcome.description
    assert "P:" not in outcome.description
    assert "R:" not in outcome.description
    assert outcome.field_position_after != "pending"


@pytest.mark.parametrize("kicking_home", [False, True])
@pytest.mark.parametrize("kick_kind,return_kind,spot", [("DEF", "OFF", 2), ("OFF", "DEF", 20)])
def test_opposite_team_five_vs_fifteen_retains_exception_and_counts_fouler(
    kicking_home: bool, kick_kind: str, return_kind: str, spot: int,
) -> None:
    game = kickoff_game(kicking_home, f"{kick_kind} 5", f"{return_kind} 15")
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff(kicking_home=kicking_home)
    assert dice.call_count == 3
    assert game.state.is_home_possession is (not kicking_home)
    assert game.state.ball_position == spot
    fouling_home = not kicking_home if return_kind == "OFF" else kicking_home
    stats = game.state.home_stats if fouling_home else game.state.away_stats
    other = game.state.away_stats if fouling_home else game.state.home_stats
    assert (stats.penalties, stats.penalty_yards) == (1, 3 if return_kind == "OFF" else 15)
    assert other.penalties == 0
    assert outcome.penalty_applied
    assert "NFL Rule 14-5-1" in outcome.description
    assert 'KO:10→"' in outcome.description
    assert 'KO reroll:11→"60"' in outcome.description
    assert f'RT:12→"{return_kind} 15"' in outcome.description
    assert "P:" not in outcome.description
    assert "R:" not in outcome.description
    assert outcome.result.kickoff_return_dice == 12
    assert format_compact_trace(outcome) == ""


@pytest.mark.parametrize("kind", ["OFF", "DEF"])
def test_same_team_five_vs_fifteen_does_not_trigger_opposite_team_exception(kind: str) -> None:
    game = kickoff_game(True, f"{kind} 5", f"{kind} 15")
    with patch("paydirt.game_engine.roll_chart_dice", side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")]):
        outcome = game.kickoff()
    assert outcome.pending_penalty_decision
    assert "NFL Rule 14-5-1" not in outcome.description


def test_plain_kickoff_control() -> None:
    game = kickoff_game(True, "60", "20")
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[(10, "Kick"), (12, "Return")]),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff()
    assert not outcome.pending_penalty_decision
    assert not game.state.is_home_possession
    assert game.state.ball_position == 25


@pytest.mark.parametrize("cell,spot,td", [("TD", 85, False), ("F + 5", 5, False)])
def test_same_team_foul_decline_preserves_td_or_fumble_reroll(cell: str, spot: int, td: bool) -> None:
    game = kickoff_game(True, "OFF 10", "OFF 15")
    game.state.away_chart.special_teams.kickoff_return[13] = cell
    game.state.away_chart.peripheral.fumble_recovered_range = (10, 27)
    rolls = [(10, "Kick"), (11, "Distance"), (12, "Return"), (13, "Return reroll")]
    if cell.startswith("F"):
        rolls.append((20, "Retained recovery"))
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=rolls) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff()
        outcome = game.apply_kickoff_penalty_decision(pending, False)
    assert dice.call_count == len(rolls)
    assert game.state.ball_position == spot
    assert outcome.touchdown is td
    assert game.state.away_stats.fumbles_lost == 0
    assert game.state.away_stats.penalties == 1
    assert 'RT reroll:13→"' in outcome.description
    if cell.startswith("F"):
        assert 'R:20→"recovered"' in outcome.description


def test_return_offset_after_same_team_kick_foul_retains_original_trace() -> None:
    game = kickoff_game(True, "OFF 10", "OFF 15")
    game.state.away_chart.special_teams.kickoff_return[13] = "DEF 10"
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[
            (10, "Kick"), (11, "Distance"), (12, "Return"), (13, "Offset"), (24, "Rekick"), (25, "Fresh return"),
        ]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        pending = game.kickoff()
        outcome = game.apply_kickoff_penalty_decision(pending, False)
    assert dice.call_count == 6
    assert not game.state.is_home_possession
    assert game.state.ball_position == 25
    assert round((8 - game.state.time_remaining) * 60) == 18
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0
    assert 'KO:10→"OFF 10"' in outcome.description
    assert 'KO reroll:11→"60"' in outcome.description
    assert 'RT:12→"OFF 15"' in outcome.description
    assert 'RT reroll:13→"DEF 10"' in outcome.description
    assert "OFFSETTING" in outcome.description
    assert len(game.play_log) == 1


@pytest.mark.parametrize("kick_foul,return_foul,spot,fouling_home", [
    ("OFF 15", "DEF 5", 2, False), ("DEF 15", "OFF 5", 20, True),
])
def test_five_vs_fifteen_counts_kick_chart_fifteen_yard_foul(
    kick_foul: str, return_foul: str, spot: int, fouling_home: bool,
) -> None:
    game = kickoff_game(True, kick_foul, return_foul)
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[(10, "Kick"), (11, "Distance"), (12, "Return")]),
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff()
    assert game.state.ball_position == spot
    assert not game.state.is_home_possession
    stats = game.state.home_stats if fouling_home else game.state.away_stats
    assert stats.penalties == 1
    assert stats.penalty_yards == abs(spot - 5)
    assert outcome.penalty_applied


def test_auto_first_down_kick_foul_does_not_disregard_opposite_five_yard_foul() -> None:
    game = kickoff_game(True, "DEF 15X", "OFF 5")
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[
            (10, "Kick"), (11, "Distance"), (12, "Return"), (24, "Rekick"), (25, "Fresh return"),
        ]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff()
    assert dice.call_count == 5
    assert "OFFSETTING" in outcome.description
    assert game.state.ball_position == 25
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0


def test_auto_first_down_marker_on_kick_penalty_reroll_is_not_lost() -> None:
    game = kickoff_game(True, "OFF 5", "DEF 5")
    game.state.home_chart.special_teams.kickoff[11] = "OFF 15X"
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[
            (10, "Kick"), (11, "Larger foul"), (24, "Distance"), (12, "Return"),
            (24, "Rekick"), (25, "Fresh return"),
        ]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff()
    assert dice.call_count == 6
    assert "OFFSETTING" in outcome.description
    assert 'KO reroll:11→"OFF 15X"' in outcome.description
    assert game.state.ball_position == 25
    assert game.state.home_stats.penalties == game.state.away_stats.penalties == 0


def test_larger_kick_penalty_reroll_without_x_retains_five_vs_fifteen_exception() -> None:
    game = kickoff_game(True, "OFF 5", "DEF 5")
    game.state.home_chart.special_teams.kickoff[11] = "OFF 15"
    with (
        patch("paydirt.game_engine.roll_chart_dice", side_effect=[
            (10, "Kick"), (11, "Larger foul"), (24, "Distance"), (12, "Return"),
            (24, "Unexpected rekick"), (25, "Unexpected return"),
        ]) as dice,
        patch("paydirt.game_engine.random.uniform", return_value=8),
    ):
        outcome = game.kickoff()
    assert dice.call_count == 4
    assert "NFL Rule 14-5-1" in outcome.description
    assert game.state.ball_position == 2
    assert game.state.away_stats.penalties == 1
    assert game.state.away_stats.penalty_yards == 3
