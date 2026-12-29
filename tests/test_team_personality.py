"""Synthetic regressions for team personality layered into CPU coaching."""
from __future__ import annotations

from collections import Counter
from math import exp
from unittest.mock import Mock

import pytest

from paydirt import computer_ai
from paydirt.ai_analysis import EasyModeHelper
from paydirt.chart_loader import OffenseChart
from paydirt.computer_ai import ComputerAI, create_computer_ai
from paydirt.play_resolver import DefenseType, PlayType, is_passing_play
from paydirt.team_tendencies import DefenseTendencies, OffenseTendencies, TeamTendencies
from paydirt.tendency_policy import TendencyPolicy
from tests.game_fixtures import make_sample_game

RUN_COLUMNS = ("line_plunge", "off_tackle", "end_run", "draw")
PASS_COLUMNS = ("screen", "short_pass", "medium_pass", "long_pass", "te_short_long")
EARLY_DOWN_PLAYS = [
    PlayType.LINE_PLUNGE,
    PlayType.OFF_TACKLE,
    PlayType.END_RUN,
    PlayType.SHORT_PASS,
    PlayType.MEDIUM_PASS,
    PlayType.DRAW,
    PlayType.SCREEN,
]
DEFENSE_CHOICES = [
    DefenseType.STANDARD,
    DefenseType.STANDARD,
    DefenseType.SPREAD,
    DefenseType.SHORT_PASS,
    DefenseType.BLITZ,
]


def hard_defense_game(*, blitz_bias: float = 0.0):
    """Return a first-and-10 Hard-defense sample game for the CPU."""
    game = make_sample_game()
    attach_profile(game.state.away_chart, blitz_bias=blitz_bias)
    state = game.state
    state.is_home_possession = True
    state.down, state.yards_to_go = 1, 10
    state.ball_position = 50
    state.quarter, state.time_remaining = 1, 15.0
    state.home_score = state.away_score = 0
    return game


def attach_profile(chart, *, run_bias: float = 0.0, blitz_bias: float = 0.0) -> None:
    """Attach a synthetic identity profile to a sample team chart."""
    chart.tendencies = TeamTendencies(
        season=2026,
        team="Synthetic",
        offense=OffenseTendencies(run_bias=run_bias),
        defense=DefenseTendencies(blitz_bias=blitz_bias),
        offense_identity=(
            "run_first" if run_bias > 0 else "pass_first" if run_bias < 0 else "balanced"
        ),
        defense_identity=(
            "blitz_heavy" if blitz_bias > 0 else "coverage_first"
            if blitz_bias < 0 else "balanced"
        ),
        is_neutral=run_bias == 0 and blitz_bias == 0,
    )


def favor_offense_chart(favored: str) -> OffenseChart:
    """Fill every callable column so one category is clearly stronger."""
    chart = OffenseChart()
    for category, columns in (("run", RUN_COLUMNS), ("pass", PASS_COLUMNS)):
        for column in columns:
            setattr(chart, column, {
                roll: "5" if category == favored else "0" for roll in range(10, 40)
            })
    return chart


class RecordingRng:
    """Capture whether a helper used old choice or weighted choices."""

    def __init__(self) -> None:
        self.choice_calls = 0
        self.choices_calls: list[tuple[list, list[float]]] = []

    def choice(self, population):
        self.choice_calls += 1
        return population[0]

    def choices(self, population, weights=None, k=1):
        self.choices_calls.append((list(population), list(weights or [])))
        return [population[0]]


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_personality_attaches_for_every_difficulty_without_changing_skill(
    difficulty: str,
) -> None:
    game = make_sample_game()
    attach_profile(game.state.home_chart, run_bias=0.8, blitz_bias=-0.5)

    ai = create_computer_ai(difficulty, game, cpu_is_home=True)

    assert ai._tendency_run_bias == pytest.approx(0.8)
    assert ai._tendency_blitz_bias == pytest.approx(-0.5)
    assert ai.use_team_strength is (difficulty == "medium")
    assert ai.use_analysis is (difficulty == "hard")

    ai.set_team(game.state.away_chart)
    assert ai._tendency_run_bias == 0.0
    assert ai._tendency_blitz_bias == 0.0


def test_team_personality_alone_tilts_easy_early_down_calls(monkeypatch) -> None:
    game = make_sample_game()
    attach_profile(game.state.home_chart, run_bias=1.0)
    ai = create_computer_ai("easy", game, cpu_is_home=True)
    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    monkeypatch.setattr(
        computer_ai.random, "choice",
        lambda population: pytest.fail("neutral choice must not be used for a tilted profile"),
    )

    assert ai._choose_early_down(EARLY_DOWN_PLAYS) == EARLY_DOWN_PLAYS[0]
    assert len(captured) == 1
    plays, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(plays, weights) if not is_passing_play(play)
    ) / sum(weights)
    base_run_share = sum(not is_passing_play(play) for play in plays) / len(plays)
    assert run_share == pytest.approx(base_run_share + ComputerAI.TENDENCY_RUN_TILT)


@pytest.mark.parametrize(
    "favored,run_bias",
    [
        ("run", -0.6),
        ("pass", 1.0),
        ("run", 1.0),
    ],
)
def test_medium_profiled_team_uses_identity_instead_of_chart_strength_mix(
    favored: str, run_bias: float, monkeypatch
) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = favor_offense_chart(favored)
    attach_profile(game.state.home_chart, run_bias=run_bias)
    ai = create_computer_ai("medium", game, cpu_is_home=True)
    assert ai._run_bias == 0.0
    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    ai._choose_early_down(EARLY_DOWN_PLAYS)
    plays, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(plays, weights) if not is_passing_play(play)
    ) / sum(weights)
    base_run_share = sum(not is_passing_play(play) for play in plays) / len(plays)
    assert run_share == pytest.approx(
        base_run_share + ComputerAI.TENDENCY_RUN_TILT * run_bias
    )


def test_medium_without_profile_keeps_chart_strength_mix(monkeypatch) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = favor_offense_chart("run")
    ai = create_computer_ai("medium", game, cpu_is_home=True)
    assert ai._run_bias == pytest.approx(0.1)
    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    ai._choose_early_down(EARLY_DOWN_PLAYS)
    plays, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(plays, weights) if not is_passing_play(play)
    ) / sum(weights)
    base_run_share = sum(not is_passing_play(play) for play in plays) / len(plays)
    assert run_share == pytest.approx(base_run_share + ai._run_bias)


def test_medium_with_defense_only_profile_keeps_chart_strength_mix() -> None:
    game = make_sample_game()
    game.state.home_chart.offense = favor_offense_chart("run")
    game.state.home_chart.tendencies = TeamTendencies(
        season=2026,
        team="Synthetic",
        defense=DefenseTendencies(
            blitz_rate=0.44,
            pressure_rate=0.24,
            blitz_bias=0.8,
        ),
        defense_identity="blitz_heavy",
        is_neutral=False,
    )

    ai = create_computer_ai("medium", game, cpu_is_home=True)

    assert ai._run_bias == pytest.approx(0.1)
    assert ai._tendency_run_bias == 0.0
    assert ai._tendency_blitz_bias == pytest.approx(0.8)


def test_medium_profile_identity_is_not_cancelled_by_chart_strength(monkeypatch) -> None:
    game = make_sample_game()
    game.state.home_chart.offense = favor_offense_chart("pass")
    attach_profile(game.state.home_chart, run_bias=1.0)
    ai = create_computer_ai("medium", game, cpu_is_home=True)
    assert ai._run_bias == 0.0
    assert ai._tendency_run_bias == pytest.approx(1.0)
    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    ai._choose_early_down(EARLY_DOWN_PLAYS)
    plays, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(plays, weights) if not is_passing_play(play)
    ) / sum(weights)
    base_run_share = sum(not is_passing_play(play) for play in plays) / len(plays)
    assert run_share == pytest.approx(base_run_share + ComputerAI.TENDENCY_RUN_TILT)


def test_neutral_personality_keeps_legacy_unweighted_early_down_choice(monkeypatch) -> None:
    game = make_sample_game()
    ai = create_computer_ai("easy", game, cpu_is_home=True)
    monkeypatch.setattr(computer_ai.random, "choice", lambda plays: plays[0])
    monkeypatch.setattr(
        computer_ai.random, "choices",
        lambda *args, **kwargs: pytest.fail("neutral profile must keep random.choice"),
    )
    assert ai._choose_early_down(EARLY_DOWN_PLAYS) == EARLY_DOWN_PLAYS[0]


def test_hard_offense_weights_include_bounded_personality_prior() -> None:
    game = make_sample_game()
    game.state.quarter, game.state.time_remaining = 1, 15.0
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 40
    game.state.home_score = game.state.away_score = 0
    game.state.is_home_possession = True

    attach_profile(game.state.home_chart, run_bias=0.0)
    neutral_ai = create_computer_ai("hard", game, cpu_is_home=True)
    neutral = neutral_ai.get_hurry_up_weights(game)

    attach_profile(game.state.home_chart, run_bias=1.0)
    run_ai = create_computer_ai("hard", game, cpu_is_home=True)
    run_first = run_ai.get_hurry_up_weights(game)

    attach_profile(game.state.home_chart, run_bias=-1.0)
    pass_ai = create_computer_ai("hard", game, cpu_is_home=True)
    pass_first = pass_ai.get_hurry_up_weights(game)

    def run_share(weights):
        total = sum(weights.values())
        return sum(w for play, w in weights.items() if not is_passing_play(play)) / total

    assert run_share(run_first) > run_share(neutral) > run_share(pass_first)
    neutral_total = sum(neutral.values())
    neutral_runs = sum(w for play, w in neutral.items() if not is_passing_play(play))
    expected_runs = neutral_runs * exp(ComputerAI.STRATEGY_TENDENCY_SCALE)
    assert run_share(run_first) == pytest.approx(
        expected_runs / (expected_runs + neutral_total - neutral_runs)
    )


def test_easy_hurry_up_uses_small_personality_tilt_on_early_downs() -> None:
    game = make_sample_game()
    game.state.quarter, game.state.time_remaining = 1, 15.0
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 40
    game.state.home_score = game.state.away_score = 0
    game.state.is_home_possession = True
    attach_profile(game.state.home_chart, run_bias=0.0)
    neutral = create_computer_ai("easy", game, cpu_is_home=True).get_hurry_up_weights(game)
    attach_profile(game.state.home_chart, run_bias=1.0)
    tilted = create_computer_ai("easy", game, cpu_is_home=True).get_hurry_up_weights(game)
    neutral_ratio = neutral[PlayType.LINE_PLUNGE] / neutral[PlayType.MEDIUM_PASS]
    tilted_ratio = tilted[PlayType.LINE_PLUNGE] / tilted[PlayType.MEDIUM_PASS]
    assert tilted_ratio / neutral_ratio == pytest.approx(
        exp(ComputerAI.HURRY_TENDENCY_SCALE)
    )


def test_defense_formations_weight_blitz_without_touching_neutral_rng() -> None:
    ai = ComputerAI()
    neutral_rng = RecordingRng()
    ai._choose_defense(DEFENSE_CHOICES, neutral_rng)
    assert neutral_rng.choice_calls == 1
    assert neutral_rng.choices_calls == []

    ai._tendency_blitz_bias = 1.0
    heavy_rng = RecordingRng()
    ai._choose_defense(DEFENSE_CHOICES, heavy_rng)
    plays, weights = heavy_rng.choices_calls[0]
    blitz_index = plays.index(DefenseType.BLITZ)
    assert weights[blitz_index] == pytest.approx(2.0)
    assert all(
        weight == pytest.approx(1.0) for i, weight in enumerate(weights) if i != blitz_index
    )

    ai._tendency_blitz_bias = -1.0
    light_rng = RecordingRng()
    ai._choose_defense(DEFENSE_CHOICES, light_rng)
    plays, weights = light_rng.choices_calls[0]
    assert weights[plays.index(DefenseType.BLITZ)] == pytest.approx(0.5)


def test_bounded_tendency_bias_rejects_invalid_and_clamps() -> None:
    assert ComputerAI._bounded_tendency_bias("bad") == 0.0
    assert ComputerAI._bounded_tendency_bias(float("inf")) == 0.0
    assert ComputerAI._bounded_tendency_bias(2.5) == 1.0
    assert ComputerAI._bounded_tendency_bias(-2.5) == -1.0
    assert ComputerAI._bounded_tendency_bias(0.4) == pytest.approx(0.4)


def test_calibrated_hard_personality_strength() -> None:
    assert ComputerAI.STRATEGY_TENDENCY_SCALE == pytest.approx(0.50)
    assert ComputerAI.HARD_DEFENSE_BLITZ_PRIOR == pytest.approx(0.20)


def test_situational_offense_personality_uses_same_bounded_tilt(monkeypatch) -> None:
    ai = ComputerAI()
    plays = [PlayType.LINE_PLUNGE, PlayType.OFF_TACKLE, PlayType.SHORT_PASS]
    monkeypatch.setattr(computer_ai.random, "choice", lambda population: population[0])
    assert ai._choose_offense_personality(plays) == plays[0]

    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    ai._tendency_run_bias = 1.0
    ai._choose_offense_personality(plays)
    chosen, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(chosen, weights) if not is_passing_play(play)
    ) / sum(weights)
    assert run_share == pytest.approx(2 / 3 + ComputerAI.TENDENCY_RUN_TILT)


def test_hard_defense_personality_edge_cases() -> None:
    ai = ComputerAI(use_analysis=True)
    ai._tendency_blitz_bias = 1.0
    assert ai._apply_defense_personality({"A": 0.0}) == {"A": 0.0}
    assert ai._apply_defense_personality({"F": 1.0}) == {"F": 0.35, "A": 0.65}
    assert ai._apply_defense_personality({"F": 0.35, "A": 0.65}) == {
        "F": 0.35, "A": 0.65,
    }
    assert ai._apply_defense_personality({"A": 1.0}) == {"A": 0.80, "F": 0.20}


def test_late_trailing_defense_blitz_tilt_is_half_strength() -> None:
    game = make_sample_game()
    game.state.quarter, game.state.time_remaining = 4, 3.0
    game.state.ball_position = 50
    game.state.down, game.state.yards_to_go = 3, 10

    def weights_for(blitz_bias: float) -> dict[DefenseType, float]:
        ai = ComputerAI(use_analysis=True)
        ai._tendency_blitz_bias = blitz_bias
        ai._defense_rng = RecordingRng()
        ai._late_trailing_defense(game, -14)
        plays, weights = ai._defense_rng.choices_calls[0]
        return dict(zip(plays, weights))

    neutral = weights_for(0.0)
    heavy = weights_for(1.0)
    assert neutral[DefenseType.BLITZ] == pytest.approx(neutral[DefenseType.STANDARD])
    assert heavy[DefenseType.BLITZ] / heavy[DefenseType.STANDARD] == pytest.approx(2.0 ** 0.5)


def test_situational_defense_helpers_apply_blitz_identity() -> None:
    ai = ComputerAI()
    ai._tendency_blitz_bias = 0.8
    formations = [
        lambda rng: ai._goal_line_defense(1, 2, rng),
        lambda rng: ai._red_zone_defense(3, 5, rng),
        lambda rng: ai._two_minute_defense(1, 10, rng),
        lambda rng: ai._fourth_down_defense(2, 60, rng),
        lambda rng: ai._third_down_defense(7, rng),
        lambda rng: ai._early_down_defense(1, 10, rng),
    ]
    for choose in formations:
        rng = RecordingRng()
        choose(rng)
        assert rng.choices_calls, "formation list with Blitz should use bounded weighting"

    prevent_rng = RecordingRng()
    ai._prevent_defense(1, 10, prevent_rng)
    assert prevent_rng.choice_calls == 1
    assert prevent_rng.choices_calls == []


@pytest.mark.parametrize("difficulty", ["easy", "medium", "hard"])
def test_select_defense_uses_personality_independent_of_difficulty(
    difficulty: str, monkeypatch
) -> None:
    game = make_sample_game()
    attach_profile(game.state.home_chart, blitz_bias=1.0)
    game.state.down, game.state.yards_to_go = 1, 10
    game.state.ball_position = 50
    game.state.quarter, game.state.time_remaining = 1, 15.0
    game.state.home_score = game.state.away_score = 0
    game.state.is_home_possession = True
    ai = create_computer_ai(difficulty, game, cpu_is_home=True)

    if difficulty == "hard":
        captured = {}
        monkeypatch.setattr(
            ai.opponent_model, "predict_defense_weights",
            lambda *args, **kwargs: {"A": 0.92, "B": 0.04, "D": 0.04},
        )
        monkeypatch.setattr(
            ai, "_model_defense",
            lambda weights: captured.update(weights) or DefenseType.STANDARD,
        )
        ai.select_defense(game)
        assert captured["F"] == pytest.approx(ComputerAI.HARD_DEFENSE_BLITZ_PRIOR)
        return

    monkeypatch.setattr(computer_ai.random, "choice", lambda choices: choices[0])
    captured_weights: list[list[float]] = []

    def fake_choices(population, weights=None, k=1):
        captured_weights.append(list(weights or []))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    ai.select_defense(game)
    assert len(captured_weights) == 1
    assert max(captured_weights[0]) == pytest.approx(2.0)


def test_hard_defense_identity_is_a_bounded_prior_not_an_override(monkeypatch) -> None:
    ai = ComputerAI(use_analysis=True)
    base = {"A": 0.92, "B": 0.04, "D": 0.04}

    ai._tendency_blitz_bias = 1.0
    heavy = ai._apply_defense_personality(base)
    assert sum(heavy.values()) == pytest.approx(1.0)
    assert heavy["F"] == pytest.approx(ComputerAI.HARD_DEFENSE_BLITZ_PRIOR)
    assert max(heavy, key=heavy.get) == "A"
    assert base.get("F", 0.0) == 0.0

    ai._tendency_blitz_bias = -1.0
    pass_base = {"D": 0.78, "E": 0.14, "F": 0.08}
    light = ai._apply_defense_personality(pass_base)
    assert sum(light.values()) == pytest.approx(1.0)
    assert light["F"] == pytest.approx(0.0)
    assert max(light, key=light.get) == "D"

    ai._tendency_blitz_bias = 0.0
    assert ai._apply_defense_personality(base) == base


def test_profiled_hard_model_selection_uses_bounded_weight_shares() -> None:
    game = hard_defense_game(blitz_bias=1.0)
    ai = create_computer_ai("hard", game, cpu_is_home=False)
    ai.opponent_model.predict_defense_weights = Mock(
        return_value={"A": 0.8, "B": 0.2}
    )
    ai._formation_rng().seed(20261229)

    calls = Counter(ai.select_defense(game) for _ in range(1500))

    blitz_share = calls[DefenseType.BLITZ] / 1500
    assert blitz_share == pytest.approx(ComputerAI.HARD_DEFENSE_BLITZ_PRIOR, abs=0.035)
    assert calls[DefenseType.STANDARD] > calls[DefenseType.BLITZ]


def test_profiled_hard_model_selects_blitz_beyond_the_second_weight() -> None:
    game = hard_defense_game(blitz_bias=0.25)
    ai = create_computer_ai("hard", game, cpu_is_home=False)
    ai.opponent_model.predict_defense_weights = Mock(
        return_value={"D": 0.72, "E": 0.16}
    )
    ai._formation_rng().seed(20261229)

    calls = Counter(ai.select_defense(game) for _ in range(3000))

    blitz_share = calls[DefenseType.BLITZ] / 3000
    assert blitz_share == pytest.approx(0.05, abs=0.015)
    assert calls[DefenseType.SHORT_PASS] > calls[DefenseType.BLITZ]


def test_coverage_first_hard_model_never_adds_blitz_weight() -> None:
    game = hard_defense_game(blitz_bias=-1.0)
    ai = create_computer_ai("hard", game, cpu_is_home=False)
    ai.opponent_model.predict_defense_weights = Mock(
        return_value={"D": 0.78, "E": 0.14, "F": 0.08}
    )
    ai._formation_rng().seed(20261229)

    calls = Counter(ai.select_defense(game) for _ in range(500))

    assert calls[DefenseType.BLITZ] == 0
    assert ai.last_defense_detail["model_weights"]["F"] == pytest.approx(0.0)


def test_neutral_hard_model_keeps_legacy_second_choice_selection() -> None:
    game = hard_defense_game()
    ai = create_computer_ai("hard", game, cpu_is_home=False)
    ai.opponent_model.predict_defense_weights = Mock(
        return_value={"A": 0.8, "B": 0.2}
    )
    ai._decision_rng = Mock()
    ai._defense_rng = RecordingRng()

    ai._decision_rng.random.return_value = 0.99
    assert ai.select_defense(game) == DefenseType.STANDARD

    ai._decision_rng.random.return_value = 0.0
    assert ai.select_defense(game) == DefenseType.SHORT_YARDAGE
    assert ai._defense_rng.choices_calls == []


def test_zero_blitz_profile_keeps_legacy_model_selection() -> None:
    game = make_sample_game()
    attach_profile(game.state.away_chart, run_bias=0.8, blitz_bias=0.0)
    state = game.state
    state.is_home_possession = True
    state.down, state.yards_to_go = 1, 10
    state.ball_position = 50
    state.quarter, state.time_remaining = 1, 15.0
    state.home_score = state.away_score = 0
    ai = create_computer_ai("hard", game, cpu_is_home=False)
    ai.opponent_model.predict_defense_weights = Mock(
        return_value={"A": 0.8, "B": 0.2}
    )
    ai._decision_rng = Mock()
    ai._defense_rng = RecordingRng()

    assert ai._tendency_blitz_bias == 0.0
    ai._decision_rng.random.return_value = 0.0
    assert ai.select_defense(game) == DefenseType.SHORT_YARDAGE
    assert ai._defense_rng.choices_calls == []


def test_set_team_accepts_charts_without_tendency_data() -> None:
    from types import SimpleNamespace

    ai = ComputerAI(aggression=0.5)
    ai.set_team(SimpleNamespace(offense=OffenseChart()))
    assert ai._tendency_run_bias == 0.0
    assert ai._tendency_blitz_bias == 0.0


def test_cpu_and_coach_assist_use_the_same_tendency_policy_factors() -> None:
    game = make_sample_game()
    attach_profile(game.state.home_chart, run_bias=0.8, blitz_bias=-0.7)
    ai = create_computer_ai("easy", game, cpu_is_home=True)
    helper = EasyModeHelper(game.state.home_chart, game.state.away_chart)
    policy = TendencyPolicy.from_profile(game.state.home_chart.tendencies)

    assert ai._tendency_run_bias == pytest.approx(policy.run_bias)
    assert ai._tendency_blitz_bias == pytest.approx(policy.blitz_bias)
    assert helper.own_policy.run_bias == pytest.approx(policy.run_bias)
    assert helper.own_policy.blitz_bias == pytest.approx(policy.blitz_bias)
    assert helper._offense_run_tendency_factor() == pytest.approx(
        policy.run_weight_factor()
    )

    weighted = ai._apply_offense_personality(
        {PlayType.SHORT_PASS: 1.0, PlayType.DRAW: 1.0}
    )
    assert weighted[PlayType.DRAW] / weighted[PlayType.SHORT_PASS] == pytest.approx(
        policy.run_weight_factor()
    )

    rng = RecordingRng()
    ai._choose_defense(DEFENSE_CHOICES, rng)
    plays, weights = rng.choices_calls[0]
    assert weights[plays.index(DefenseType.BLITZ)] == pytest.approx(
        policy.blitz_weight_factor()
    )


@pytest.mark.parametrize(
    ("invoke", "base_run_count", "total_plays"),
    [
        (lambda ai: ai._third_down_offense(5, 50), 2, 5),
        (lambda ai: ai._clock_killing_offense(3, 8, 2.0, 50), 1, 3),
        (lambda ai: ai._red_zone_offense(3, 2), 2, 3),
        (lambda ai: ai._go_for_it_play(3), 3, 4),
    ],
)
def test_situational_offense_helpers_apply_identity_without_touching_neutral_rng(
    invoke, base_run_count: int, total_plays: int, monkeypatch
) -> None:
    ai = ComputerAI()
    ai._tendency_run_bias = 1.0
    captured: list[tuple[list, list[float]]] = []

    def fake_choices(population, weights=None, k=1):
        captured.append((list(population), list(weights or [])))
        return [population[0]]

    monkeypatch.setattr(computer_ai.random, "choices", fake_choices)
    monkeypatch.setattr(
        computer_ai.random,
        "choice",
        lambda population: pytest.fail("tilted profile must use weighted choices"),
    )

    invoke(ai)
    plays, weights = captured[0]
    run_share = sum(
        weight for play, weight in zip(plays, weights) if not is_passing_play(play)
    ) / sum(weights)
    assert run_share == pytest.approx(base_run_count / total_plays + ComputerAI.TENDENCY_RUN_TILT)


def test_neutral_situational_offense_helpers_keep_legacy_random_choice(monkeypatch) -> None:
    ai = ComputerAI()
    monkeypatch.setattr(computer_ai.random, "choice", lambda plays: plays[0])
    monkeypatch.setattr(
        computer_ai.random,
        "choices",
        lambda *args, **kwargs: pytest.fail("neutral profile must keep random.choice"),
    )

    assert ai._third_down_offense(5, 50) == PlayType.SHORT_PASS
    assert ai._clock_killing_offense(3, 8, 2.0, 50) == PlayType.SHORT_PASS
    assert ai._red_zone_offense(3, 2) == PlayType.SHORT_PASS
    assert ai._go_for_it_play(3)[0] == PlayType.LINE_PLUNGE
