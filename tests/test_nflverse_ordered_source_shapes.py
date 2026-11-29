"""Ordered source shapes: zero-gain, muff, compound INT, reviewed primary."""
from dataclasses import replace

import pytest

from paydirt import nflverse_play_by_play as source

MODE = "ordered_ledger_v1"
POLICY = "source_reported_gain_proxy_v1"


def interception_zero_gain() -> dict[str, object]:
    return {
        "season_type": "REG", "two_point_attempt": 0, "game_id": "synthetic-zero",
        "play_id": 1, "posteam": "AAA", "defteam": "BBB", "play_type": "pass",
        "interception": 1, "fumble": 1, "fumble_lost": 1, "return_team": "BBB", "return_yards": 0,
        "air_yards": 12, "pass_length": "short",
        "fumbled_1_team": "BBB", "fumbled_1_player_id": "defender",
        "fumbled_1_player_name": "D.Defender",
        "fumble_recovery_1_team": "AAA", "fumble_recovery_1_player_id": "off",
        "fumble_recovery_1_player_name": "O.Off",
        "desc": "Pass INTERCEPTED by BBB-D.Defender at BBB 5. D.Defender to BBB 5 "
                "for no gain. FUMBLES, RECOVERED by AAA-O.Off at BBB 0. TOUCHDOWN.",
    }


def blocked_field_goal_muff() -> dict[str, object]:
    return {
        "season_type": "REG", "two_point_attempt": 0, "game_id": "synthetic-muff",
        "play_id": 2, "posteam": "AAA", "defteam": "BBB", "play_type": "field_goal",
        "field_goal_result": "blocked", "kick_distance": 48, "fumble": 1,
        "fumble_lost": 1, "fumbled_1_team": "BBB", "fumbled_1_player_id": "defender",
        "fumbled_1_player_name": "D.Defender", "fumble_recovery_1_team": "AAA",
        "fumble_recovery_1_player_id": "kicker", "fumble_recovery_1_player_name": "K.Kicker",
        "desc": "K.Kicker 48 yard field goal is BLOCKED. D.Defender MUFFS catch at BBB 29, "
                "RECOVERED by AAA-K.Kicker at BBB 30.",
    }


def compound_interception_chain(**changes: object) -> dict[str, object]:
    row: dict[str, object] = {
        "season_type": "REG", "two_point_attempt": 0, "game_id": "synthetic-int-chain",
        "play_id": 3, "posteam": "AAA", "defteam": "BBB", "play_type": "pass",
        "interception": 1, "fumble": 1, "fumble_lost": 1, "return_team": "BBB",
        "air_yards": 12, "pass_length": "short",
        "return_yards": 7, "fumbled_1_team": "BBB", "fumbled_1_player_id": "first",
        "fumbled_1_player_name": "D.One", "fumble_recovery_1_team": "AAA",
        "fumble_recovery_1_player_id": "off", "fumble_recovery_1_player_name": "O.Off",
        "fumbled_2_team": "AAA", "fumbled_2_player_id": "off",
        "fumbled_2_player_name": "O.Off", "fumble_recovery_2_team": "BBB",
        "fumble_recovery_2_player_id": "second", "fumble_recovery_2_player_name": "D.Two",
        "desc": "Pass INTERCEPTED by BBB-D.One at BBB 17. D.One to BBB 24 for 7 yards. "
                "FUMBLES, RECOVERED by AAA-O.Off at BBB 32. O.Off to BBB 33 for -1 yards. "
                "FUMBLES, RECOVERED by BBB-D.Two at BBB 43.",
    }
    row.update(changes)
    return row


def seattle_like_sack() -> dict[str, object]:
    return {
        "season_type": "REG", "two_point_attempt": 0, "game_id": "synthetic-sack",
        "play_id": 4, "posteam": "AAA", "defteam": "BBB", "play_type": "pass",
        "sack": 1, "yards_gained": -5, "fumble": 1, "fumble_lost": 1,
        "fumbled_1_team": "AAA", "fumbled_1_player_id": "qb",
        "fumbled_1_player_name": "Q.Qb", "fumble_recovery_1_team": "AAA",
        "fumble_recovery_1_player_id": "qb", "fumble_recovery_1_player_name": "Q.Qb",
        "fumbled_2_team": "BBB", "fumbled_2_player_id": "ret",
        "fumbled_2_player_name": "R.Ret", "fumble_recovery_2_team": "BBB",
        "fumble_recovery_2_player_id": "ret", "fumble_recovery_2_player_name": "R.Ret",
        "desc": "(Shotgun) Q.Qb to AAA 40 for -6 yards. FUMBLES, and recovers at AAA 39. "
                "Q.Qb sacked at AAA 39 for -7 yards (D.Rusher). FUMBLES (D.Rusher), touched "
                "at AAA 41, RECOVERED by BBB-R.Ret at AAA 40. R.Ret to AAA 37 for 3 yards "
                "(Q.Qb). FUMBLES (Q.Qb), recovered by BBB-L.Last at AAA 26.",
    }


def loss_reviews(row: dict[str, object], flags: tuple[bool, ...]):
    ledger = source.build_fumble_ledger(row)
    return tuple(
        source.FumbleLossReview(ledger.raw_play_sha256, event.ordinal, event.fumbling_team,
                                event.fumbling_player_id, lost, "a" * 64, 2)
        for event, lost in zip(ledger.events, flags)
    )


def classify(rows: list[dict[str, object]], **kwargs):
    return source.classify_nflverse_rows(
        rows, fumble_gain_policy=POLICY, fumble_projection_mode=MODE, **kwargs)


def test_zero_yard_scoped_advance_projects_as_zero_gain() -> None:
    row = interception_zero_gain()
    ledger = source.build_fumble_ledger(row)
    assert ledger.segments[0].reported_yards == 0
    projected = source.project_fumble_ledger(ledger, policy=POLICY)
    assert projected.complete
    assert [event.chart_result for event in projected.events] == ["F"]


def test_zero_yard_interception_classifies_without_unsupported_fields() -> None:
    result = classify([interception_zero_gain()])
    assert not result.unsupported_fields
    assert result.interception_return_outcomes["BBB"] == {"synthetic-zero:1:F1": "F"}


def test_blocked_kick_muff_is_not_a_credited_fumble_event() -> None:
    row = blocked_field_goal_muff()
    ledger = source.build_fumble_ledger(row)
    assert ledger.origin == "blocked_field_goal"
    assert ledger.events == () and not ledger.retained
    assert not ledger.unsupported
    result = classify([row])
    assert not result.unsupported_fields
    assert not result.fumbles and not result.shared_return_fumbles
    assert [(a.distance, a.blocked) for a in result.field_goals] == [(48, True)]


def test_compound_interception_chain_projects_each_ordered_event() -> None:
    row = compound_interception_chain()
    reviews = loss_reviews(row, (True, True))
    result = classify([row], fumble_loss_reviews=reviews)
    assert not result.unsupported_fields
    assert [e.source_event_id for e in result.shared_return_fumbles] == [
        "synthetic-int-chain:3:F1", "synthetic-int-chain:3:F2"]
    assert result.interception_return_outcomes["BBB"] == {
        "synthetic-int-chain:3:F1": "F + 7"}
    assert [(p.team, p.chart, p.result) for p in result.plays] == [
        ("BBB", "interception_return", "F + 7"), ("AAA", "medium_pass", "INT 12")]


def test_interception_owner_conflict_is_still_rejected() -> None:
    row = compound_interception_chain(
        fumbled_1_team="AAA", fumble_recovery_1_team="AAA",
        desc="Pass INTERCEPTED by BBB-D.One. O.Off to AAA 34 for 4 yards. FUMBLES, "
             "recovered by AAA-O.Off.",
    )
    result = classify([row])
    assert result.unsupported_fields and not result.shared_return_fumbles


def test_reviewed_primary_and_gain_reorder_sack_events() -> None:
    row = seattle_like_sack()
    ledger = source.build_fumble_ledger(row)
    reviews = (
        source.FumbleEventReview(ledger.raw_play_sha256, 1, "AAA", "qb",
                                 "a" * 64, 3, modeled_gain=-6, primary=False),
        source.FumbleEventReview(ledger.raw_play_sha256, 2, "AAA", "qb",
                                 "a" * 64, 3, modeled_gain=-7, primary=True),
        source.FumbleEventReview(ledger.raw_play_sha256, 3, "BBB", "ret",
                                 "a" * 64, 3, modeled_gain=3, primary=False),
    )
    reviewed = source.apply_fumble_loss_reviews(ledger, [
        source.FumbleLossReview(ledger.raw_play_sha256, 1, "AAA", "qb", False, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 2, "AAA", "qb", True, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 3, "BBB", "ret", False, "a" * 64, 2),
    ])
    reviewed = source.apply_fumble_event_reviews(reviewed, reviews)
    projected = source.project_fumble_ledger(reviewed, policy=POLICY)
    assert projected.complete
    assert [event.exposure for event in projected.events] == [
        "shared_return", "primary", "shared_return"]
    assert [event.chart_result for event in projected.events] == ["F - 6", "F - 7", "F + 3"]


def test_reviewed_primary_event_carries_loss_credit() -> None:
    row = seattle_like_sack()
    ledger = source.build_fumble_ledger(row)
    losses = source.apply_fumble_loss_reviews(ledger, [
        source.FumbleLossReview(ledger.raw_play_sha256, 1, "AAA", "qb", False, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 2, "AAA", "qb", True, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 3, "BBB", "ret", False, "a" * 64, 2),
    ])
    gains = source.apply_fumble_event_reviews(losses, [
        source.FumbleEventReview(ledger.raw_play_sha256, 1, "AAA", "qb", "a" * 64, 3,
                                 modeled_gain=-6, primary=False),
        source.FumbleEventReview(ledger.raw_play_sha256, 2, "AAA", "qb", "a" * 64, 3,
                                 modeled_gain=-7, primary=True),
    ])
    result = classify([row], fumble_loss_reviews=gains.loss_reviews,
                      fumble_event_reviews=gains.event_reviews)
    assert not result.unsupported_fields
    assert [(e.team, e.unit, e.lost) for e in result.fumbles] == [("AAA", "passing", True)]
    assert sum(p.result == "QT" for p in result.plays) == 1
    assert "F - 7" in [p.result for p in result.plays]


def test_event_review_rejects_wrong_binding() -> None:
    ledger = source.build_fumble_ledger(seattle_like_sack())
    review = source.FumbleEventReview(ledger.raw_play_sha256, 2, "AAA", "qb",
                                      "a" * 64, 3, modeled_gain=-7, primary=True)
    for bad in (replace(review, raw_play_sha256="b" * 64), replace(review, ordinal=9),
                replace(review, fumbling_player_id="wrong"), replace(review, evidence_page=0),
                replace(review, modeled_gain=True)):
        try:
            source.apply_fumble_event_reviews(ledger, [bad])
        except ValueError:
            pass
        else:
            raise AssertionError(bad)


def test_ordered_primary_emits_one_reviewed_sample_per_chart() -> None:
    row = seattle_like_sack()
    ledger = source.build_fumble_ledger(row)
    losses = source.apply_fumble_loss_reviews(ledger, [
        source.FumbleLossReview(ledger.raw_play_sha256, 1, "AAA", "qb", False, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 2, "AAA", "qb", True, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 3, "BBB", "ret", False, "a" * 64, 2),
    ])
    gains = source.apply_fumble_event_reviews(losses, [
        source.FumbleEventReview(ledger.raw_play_sha256, 1, "AAA", "qb", "a" * 64, 3,
                                 modeled_gain=-6, primary=False),
        source.FumbleEventReview(ledger.raw_play_sha256, 2, "AAA", "qb", "a" * 64, 3,
                                 modeled_gain=-7, primary=True),
    ])
    result = classify([row], fumble_loss_reviews=gains.loss_reviews,
                      fumble_event_reviews=gains.event_reviews)
    assert not result.unsupported_fields
    assert [(p.chart, p.result) for p in result.plays] == [
        ("short_pass", "QT"), ("qb_time", "F - 7")]


def test_compound_interception_chain_keeps_single_interception_play() -> None:
    row = compound_interception_chain()
    result = classify([row], fumble_loss_reviews=loss_reviews(row, (True, True)))
    assert not result.unsupported_fields
    assert [(p.team, p.chart, p.result) for p in result.plays] == [
        ("BBB", "interception_return", "F + 7"), ("AAA", "medium_pass", "INT 12")]
    assert sum(p.chart == "interception_return" for p in result.plays) == 1


def test_loss_reviews_require_the_ordered_projection_mode() -> None:
    """Reviewed loss facts only enter through the explicit ordered projection."""
    row = seattle_like_sack()
    ledger = source.build_fumble_ledger(row)
    reviews = source.apply_fumble_loss_reviews(ledger, [
        source.FumbleLossReview(ledger.raw_play_sha256, 1, "AAA", "qb", False, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 2, "AAA", "qb", True, "a" * 64, 2),
        source.FumbleLossReview(ledger.raw_play_sha256, 3, "BBB", "ret", False, "a" * 64, 2),
    ])
    with pytest.raises(ValueError, match="projection mode"):
        source.classify_nflverse_rows([row], fumble_loss_reviews=reviews.loss_reviews)
