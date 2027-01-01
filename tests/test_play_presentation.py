"""Shared play-call names and compact trace formatting for CLI and web clients."""
from __future__ import annotations

import pytest

from paydirt import interactive_game as cli
from paydirt.game_state import PlayOutcome
from paydirt.play_events import EventType, PlayEvent, PlayTransaction
from paydirt.play_presentation import (
    clean_play_narrative,
    defense_call_name,
    extract_compact_trace,
    format_compact_trace,
    offense_call_line,
    offense_call_name,
)
from paydirt.play_resolver import (
    DefenseType,
    PenaltyChoice,
    PlayResult,
    PlayType,
    ResultType,
)
from tests.game_fixtures import make_sample_game


def _outcome(
    play_type: PlayType,
    result: PlayResult,
    *,
    defense_type: DefenseType = DefenseType.STANDARD,
    description: str | None = None,
    **kwargs,
) -> PlayOutcome:
    return PlayOutcome(
        play_type=play_type,
        defense_type=defense_type,
        result=result,
        description=description if description is not None else result.description,
        **kwargs,
    )


def test_canonical_call_names_match_cli_labels():
    assert offense_call_name(PlayType.TE_SHORT_LONG) == "TE Short/Long"
    assert offense_call_name(PlayType.QB_SNEAK) == "QB Sneak"
    assert offense_call_name(PlayType.HAIL_MARY) == "Hail Mary"
    assert defense_call_name(DefenseType.STANDARD) == "Standard (A)"
    assert defense_call_name(DefenseType.LONG_PASS) == "Long Pass (E)"


def test_offense_call_line_shares_modifier_notation():
    assert offense_call_line(
        PlayType.MEDIUM_PASS,
        out_of_bounds=True,
        in_bounds=True,
        no_huddle=True,
        call_timeout=True,
        call_spike=True,
    ) == (
        "Medium Pass[out of bounds (+), in bounds (-), no-huddle, "
        "timeout (T), spike (S)]"
    )


def test_ordinary_scrimmage_trace_and_narrative_remove_verbose_dice_suffix():
    description = "Incomplete pass [Off: B3+W1+W0=34, Def: R2+G0=2]"
    outcome = _outcome(
        PlayType.TE_SHORT_LONG,
        PlayResult(
            result_type=ResultType.INCOMPLETE,
            raw_result="BLACK",
            dice_roll=34,
            defense_modifier="-3",
            defense_dice="R2+G0=2",
            description=description,
        ),
        description=description,
    )

    assert format_compact_trace(outcome) == '(O:34→"BLACK" | D:2→"-3" | black)'
    assert clean_play_narrative(description) == "Incomplete pass"


def test_breakaway_and_qb_scramble_keep_extended_segments():
    breakaway = _outcome(
        PlayType.OFF_TACKLE,
        PlayResult(
            result_type=ResultType.BREAKAWAY,
            raw_result="B",
            dice_roll=20,
            defense_modifier="0",
            defense_dice="R1+G1=2",
            breakaway_dice=25,
            breakaway_yards=38,
            description='BREAKAWAY! [Off: B2+W0+W0=20, Def: R1+G1=2]',
        ),
    )
    scramble = _outcome(
        PlayType.MEDIUM_PASS,
        PlayResult(
            result_type=ResultType.QB_SCRAMBLE,
            raw_result="7",
            dice_roll=34,
            defense_modifier="QT",
            defense_dice="R1+G1=2",
            qb_scramble_dice=14,
            qb_scramble_yards=7,
            description="QB scrambles for 7 yards [Off: B3+W1+W3=34, Def: R1+G1=2]",
        ),
    )

    assert format_compact_trace(breakaway) == '(O:20→"B" | D:2→"0" | #B | B:25→38)'
    assert format_compact_trace(scramble) == '(O:34→"7" | D:2→"QT" | QT | QT:14→7)'


def test_interception_trace_includes_spot_and_return():
    result = PlayResult(
        result_type=ResultType.INTERCEPTION,
        raw_result="INT 13",
        dice_roll=30,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        int_spot=35,
        int_return_dice=11,
        int_return_yards=8,
        description="INTERCEPTION! 13 yards downfield [Off: B3+W0+W0=30, Def: R1+G1=2]",
    )
    outcome = _outcome(PlayType.MEDIUM_PASS, result, turnover=True)

    assert format_compact_trace(outcome) == (
        '(O:30→"INT 13" | D:2→"0" | INT | INT@35 | R:11→"8")'
    )


def test_fumble_trace_includes_recovery_and_return():
    result = PlayResult(
        result_type=ResultType.FUMBLE,
        raw_result="F + 5",
        dice_roll=20,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        fumble_spot=45,
        fumble_recovery_roll=18,
        fumble_recovered=False,
        fumble_return_dice=12,
        fumble_return_yards=10,
        description="FUMBLE! 5 yards before fumble [Off: B2+W0+W0=20, Def: R1+G1=2]",
    )
    outcome = _outcome(PlayType.LINE_PLUNGE, result, turnover=True)

    assert format_compact_trace(outcome) == (
        '(O:20→"F + 5" | D:2→"0" | F+# | F@45 | R:18→"lost" | Ret:12→10)'
    )


def test_fumble_kept_uses_kept_recovery_label_without_return_segment():
    result = PlayResult(
        result_type=ResultType.FUMBLE,
        raw_result="F",
        dice_roll=18,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        fumble_spot=40,
        fumble_recovery_roll=17,
        fumble_recovered=True,
        description="FUMBLE! [Off: B1+W0+W3=18, Def: R1+G1=2]",
    )
    outcome = _outcome(PlayType.LINE_PLUNGE, result, turnover=False)

    assert format_compact_trace(outcome) == (
        '(O:18→"F" | D:2→"0" | F | F@40 | R:17→"kept")'
    )


def test_transaction_fumble_trace_keeps_method_evidence_chart_note():
    transaction = PlayTransaction(is_complete=True, turnover=False)
    transaction.add_event(PlayEvent(EventType.FUMBLE, "Fumble", spot=45))
    transaction.add_event(PlayEvent(EventType.FUMBLE_RECOVERY, "Kept", dice_roll=17))
    transaction.add_event(PlayEvent(
        EventType.FUMBLE_RETURN, "Advanced", dice_roll=11, yards=4, chart_result="11",
    ))
    result = PlayResult(
        result_type=ResultType.FUMBLE,
        raw_result="F",
        dice_roll=18,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        fumble_spot=45,
        fumble_recovery_roll=17,
        fumble_recovered=True,
        fumble_return_dice=11,
        fumble_return_yards=4,
        rule_explanation="Engine rule explanation",
        description="FUMBLE!",
    )
    outcome = _outcome(PlayType.SHORT_PASS, result, transaction=transaction)

    assert format_compact_trace(outcome) == (
        '(O:18→"F" | D:2→"0" | F | F@45 | R:17→"kept" | Ret:11→4 (chart "11"))'
    )


def test_punt_traces_cover_return_no_return_and_chain_evidence():
    with_return = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="49",
            dice_roll=26,
            punt_return_dice=18,
            punt_return_result="12",
            description="Punt 49 yards, returned 12 yards.",
        ),
    )
    no_return = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="49",
            dice_roll=26,
            description="Punt 49 yards, touchback.",
        ),
    )
    chain_description = (
        "Punt 40 yards, returned 5 yards before a fumble. HOM ball at HOM 45. "
        '(P:26→49 | R:18→F | F@45 | R:19→lost)'
    )
    chain = _outcome(
        PlayType.PUNT,
        PlayResult(result_type=ResultType.FUMBLE, raw_result="49", dice_roll=26),
        description=chain_description,
    )

    assert format_compact_trace(with_return) == (
        '(P:26→"49" | R:18→"12" | return)'
    )
    assert format_compact_trace(no_return) == '(Roll: 26 → "49")'
    assert format_compact_trace(chain) == '(P:26→49 | R:18→F | F@45 | R:19→lost)'
    assert clean_play_narrative(chain_description) == (
        "Punt 40 yards, returned 5 yards before a fumble. HOM ball at HOM 45."
    )
    assert extract_compact_trace(chain_description) == (
        '(P:26→49 | R:18→F | F@45 | R:19→lost)'
    )


def test_kickoff_trace_preserves_engine_trace_and_cleans_narrative():
    description = 'Kickoff 60 yards, returned to HOM 25. (KO:24→"60" | RT:31→"20")'
    outcome = _outcome(
        PlayType.KICKOFF,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="60",
            dice_roll=24,
            kickoff_return_dice=31,
            kickoff_return_result="20",
            description=description,
        ),
        description=description,
    )

    assert format_compact_trace(outcome) == '(KO:24→"60" | RT:31→"20")'
    assert clean_play_narrative(description) == "Kickoff 60 yards, returned to HOM 25."


def test_kickoff_without_return_uses_rt_none():
    outcome = _outcome(
        PlayType.KICKOFF,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="60",
            dice_roll=24,
            description='Kickoff 60 yards into the end zone. Touchback. (KO:24→"60" | RT:none)',
        ),
    )

    assert format_compact_trace(outcome) == '(KO:24→"60" | RT:none)'


def test_kickoff_trace_builds_from_fields_when_description_has_no_embedded_trace():
    returned = _outcome(
        PlayType.KICKOFF,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="60",
            dice_roll=24,
            kickoff_return_dice=31,
            kickoff_return_result="20",
            description="Kickoff 60 yards, returned to HOM 25.",
        ),
    )
    touchback = _outcome(
        PlayType.KICKOFF,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="65",
            dice_roll=25,
            description="Kickoff 65 yards into the end zone. Touchback.",
        ),
    )

    assert format_compact_trace(returned) == '(KO:24→"60" | RT:31→"20")'
    assert format_compact_trace(touchback) == '(KO:25→"65" | RT:none)'


def test_punt_trace_uses_description_return_yards_when_field_is_missing():
    outcome = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="49",
            dice_roll=26,
            punt_return_dice=18,
            description="Punt 49 yards, returned 12 yards.",
        ),
    )

    assert format_compact_trace(outcome) == '(P:26→"49" | R:18→"12" | return)'


def test_extract_compact_trace_ignores_incomplete_or_mid_sentence_parentheses():
    assert extract_compact_trace("Punt 49 yards (P:26→49") == ""
    assert extract_compact_trace("Punt 49 yards (P:26→49) then a return") == ""
    assert clean_play_narrative("Punt 49 yards (P:26→49") == "Punt 49 yards (P:26→49"


def test_field_goal_trace_uses_total_roll_and_chart_cell():
    outcome = _outcome(
        PlayType.FIELD_GOAL,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="NG",
            dice_roll=30,
            description="Field goal NO GOOD",
        ),
    )

    assert format_compact_trace(outcome) == '(Roll: 30 → "NG")'


def test_no_defense_play_omits_blank_defense_segment():
    outcome = _outcome(
        PlayType.QB_SNEAK,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="1",
            dice_roll=14,
            defense_modifier="",
            defense_dice="",
            description="QB sneak for 1 yard [Off: B1+W0+W4=14, Def: ]",
        ),
    )

    trace = format_compact_trace(outcome)
    assert trace == '(O:14→"1" | add)'
    assert "D:" not in trace


@pytest.mark.parametrize(
    "description,expected",
    [
        ("Add: 7 + -3 = 4 [Off: B1+W1+W0=11, Def: R1+G1=2]", "Add: 7 + -3 = 4"),
        ("No rule explanation here", "No rule explanation here"),
        ("", ""),
    ],
)
def test_clean_play_narrative_only_strips_known_evidence_suffix(description, expected):
    assert clean_play_narrative(description) == expected


@pytest.mark.parametrize(
    "play_type,result,description",
    [
        (
            PlayType.MEDIUM_PASS,
            PlayResult(
                result_type=ResultType.YARDS,
                yards=4,
                raw_result="7",
                dice_roll=11,
                defense_modifier="-3",
                defense_dice="R1+G1=2",
                replay_down=True,
                description="Cancelled scrimmage play [Off: B1+W1+W0=11, Def: R1+G1=2]",
            ),
            "Cancelled scrimmage play [Off: B1+W1+W0=11, Def: R1+G1=2]",
        ),
        (
            PlayType.KICKOFF,
            PlayResult(
                result_type=ResultType.YARDS,
                raw_result="60",
                dice_roll=26,
                description="Cancelled kickoff. (KO:26→60 | RT:none)",
            ),
            "Cancelled kickoff. (KO:26→60 | RT:none)",
        ),
        (
            PlayType.PUNT,
            PlayResult(
                result_type=ResultType.YARDS,
                raw_result="49",
                dice_roll=26,
                description="Cancelled punt. (P:26→49)",
            ),
            "Cancelled punt. (P:26→49)",
        ),
        (
            PlayType.FIELD_GOAL,
            PlayResult(
                result_type=ResultType.YARDS,
                raw_result="GD",
                dice_roll=25,
                description="Cancelled field goal. (Roll: 25)",
            ),
            "Cancelled field goal. (Roll: 25)",
        ),
    ],
)
def test_penalty_applied_suppresses_cancelled_play_trace(
    play_type, result, description,
):
    outcome = _outcome(
        play_type,
        result,
        description=description,
        penalty_applied=True,
    )

    assert format_compact_trace(outcome) == ""


def test_penalty_applied_retained_result_keeps_embedded_trace():
    description = (
        "Kick-chart penalty accepted; re-kick. Kickoff 61 yards, returned to HOM 29. "
        '(KO:36→"61" | RT:24→"20")'
    )
    outcome = _outcome(
        PlayType.KICKOFF,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="61",
            dice_roll=36,
            kickoff_return_dice=24,
            kickoff_return_result="20",
            description=description,
        ),
        description=description,
        penalty_applied=True,
        retained_play_trace=True,
    )

    assert format_compact_trace(outcome) == '(KO:36→"61" | RT:24→"20")'
    assert clean_play_narrative(description) == (
        "Kick-chart penalty accepted; re-kick. Kickoff 61 yards, returned to HOM 29."
    )


def test_penalty_applied_retained_punt_keeps_embedded_trace():
    description = (
        "Punt 40 yards, returned 10 yards. Penalty on return. OFF 10 on the return assessed. "
        'HOM ball at HOM 32. (P:10→40 | Ret:12→"OFF 10" | Ret reroll:13→"10")'
    )
    outcome = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="40",
            dice_roll=10,
            punt_return_dice=12,
            punt_return_result="OFF 10",
            description=description,
        ),
        description=description,
        penalty_applied=True,
        retained_play_trace=True,
    )

    assert format_compact_trace(outcome) == (
        '(P:10→40 | Ret:12→"OFF 10" | Ret reroll:13→"10")'
    )
    assert clean_play_narrative(description) == (
        "Punt 40 yards, returned 10 yards. Penalty on return. "
        "OFF 10 on the return assessed. HOM ball at HOM 32."
    )


def test_penalty_applied_retained_no_return_punt_builds_roll_trace():
    description = "Receiving team keeps result + 5 yards to AWAY 9."
    outcome = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="56†",
            dice_roll=11,
            description=description,
        ),
        description=description,
        penalty_applied=True,
        retained_play_trace=True,
    )

    assert format_compact_trace(outcome) == '(Roll: 11 → "56†")'


def test_accepted_scrimmage_penalty_keeps_triggering_compact_trace():
    trigger = PlayResult(
        result_type=ResultType.PENALTY_DEFENSE,
        yards=15,
        raw_result="DEF 15",
        dice_roll=34,
        defense_modifier="DEF 15",
        defense_dice="R1+G0=1",
        description="Off Tackle [Off: B3+W4+W0=34, Def: R1+G0=1]",
    )
    outcome = _outcome(
        PlayType.OFF_TACKLE,
        trigger,
        description="Defensive penalty, 15 yards",
        penalty_choice=PenaltyChoice(play_result=trigger, offended_team="offense"),
        penalty_applied=True,
    )

    assert format_compact_trace(outcome) == '(O:34→"DEF 15" | D:1→"DEF 15" | offense)'


def test_accepted_scrimmage_penalty_omits_discarded_result_extras():
    trigger = PlayResult(
        result_type=ResultType.FUMBLE,
        yards=0,
        raw_result="F + 20",
        dice_roll=20,
        defense_modifier="0",
        defense_dice="R1+G1=2",
        fumble_recovery_roll=35,
        fumble_recovered=True,
        fumble_return_dice=14,
        fumble_return_yards=6,
        qb_scramble_dice=12,
        qb_scramble_yards=8,
        description="Fumble [Off: B2+W0+W0=20, Def: R1+G1=2]",
    )
    choice = PenaltyChoice(play_result=trigger, offended_team="defense")

    retained = _outcome(
        PlayType.SHORT_PASS,
        trigger,
        description="Offensive penalty, 5 yards",
        penalty_choice=choice,
    )
    enforced = _outcome(
        PlayType.SHORT_PASS,
        trigger,
        description="Offensive penalty, 5 yards",
        penalty_choice=choice,
        penalty_applied=True,
    )

    assert format_compact_trace(retained) == (
        '(O:20→"F + 20" | D:2→"0" | F+# | '
        'R:35→"kept" | Ret:14→6 | QT:12→8)'
    )
    assert format_compact_trace(enforced) == '(O:20→"F + 20" | D:2→"0" | F+#)'


def test_offsetting_penalty_suppresses_nullified_play_trace():
    description = "Offsetting penalties - down replayed [Off: B2+W0+W0=20, Def: R1+G1=2]"
    result = PlayResult(
        result_type=ResultType.YARDS,
        yards=0,
        raw_result="7",
        dice_roll=20,
        defense_modifier="-3",
        defense_dice="R1+G1=2",
        description=description,
    )
    choice = PenaltyChoice(play_result=result, offsetting=True)
    outcome = _outcome(
        PlayType.MEDIUM_PASS,
        result,
        description=description,
        penalty_choice=choice,
    )

    assert format_compact_trace(outcome) == ""


def test_try_clock_evidence_is_separated_from_narrative_and_trace():
    extra_point = (
        "Extra point GOOD! (Roll: 25)\n"
        "  Clock: Q1 15:00 (900.000s) -> Q1 15:00 (900.000s); "
        "requested 0.000s; charged 0.000s; untimed PAT"
    )
    two_point = (
        "Two-point conversion GOOD! (1 for 3 yards)\n"
        "  Clock: Q1 15:00 (900.000s) -> Q1 15:00 (900.000s); "
        "requested 0.000s; charged 0.000s; untimed two-point try"
    )

    assert extract_compact_trace(extra_point) == "(Roll: 25)"
    assert clean_play_narrative(extra_point) == "Extra point GOOD!"
    assert extract_compact_trace(two_point) == ""
    assert clean_play_narrative(two_point) == (
        "Two-point conversion GOOD! (1 for 3 yards)"
    )


def test_nullified_punt_outcome_suppresses_its_cancelled_trace():
    game = make_sample_game()
    game.state.down = 4
    game.state.is_home_possession = True
    game.state.ball_position = 30
    outcome = game._punt_offset_outcome(
        "OFF 5",
        14,
        30,
        4,
        "OFFSETTING PENALTIES: OFF 5 and DEF 10. Down replayed.",
        return_roll=12,
        return_result="DEF 10",
    )

    assert outcome.result.replay_down is True
    assert format_compact_trace(outcome) == ""


def test_compact_punt_display_does_not_duplicate_embedded_trace(
    monkeypatch, capsys,
):
    game = make_sample_game()
    description = "Punt 40 yards, returned 5 yards. (P:26→40 | R:18→5 | return)"
    outcome = _outcome(
        PlayType.PUNT,
        PlayResult(
            result_type=ResultType.YARDS,
            raw_result="40",
            dice_roll=26,
            punt_return_dice=18,
            punt_return_result="5",
            description=description,
        ),
        description=description,
    )
    monkeypatch.setattr(cli, "COMPACT_MODE", True)

    cli.display_play_result(
        game, outcome, PlayType.PUNT, DefenseType.STANDARD,
        game.state.home_chart, True,
    )

    output = capsys.readouterr().out
    assert output.count("(P:26→40 | R:18→5 | return)") == 1
