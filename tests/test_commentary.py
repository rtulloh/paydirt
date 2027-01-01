"""
Tests for the commentary system and roster loading.
"""
import json
import os
import tempfile

import pytest

from paydirt.commentary import (
    _NARRATION_RANDOM,
    Commentary,
    TeamRoster,
    clear_roster_cache,
    get_roster,
    load_roster_from_file,
)
from paydirt.play_resolver import PlayType, ResultType


class TestTeamRoster:
    """Tests for the TeamRoster dataclass."""
    
    def test_empty_roster(self):
        """Empty roster should return default player descriptions."""
        roster = TeamRoster()
        assert roster.random_qb() == "The quarterback"
        assert roster.random_rb() == "The running back"
        assert roster.random_wr() == "The receiver"
        assert roster.random_dl() == "The defensive lineman"
        assert roster.random_defender() == "The defender"
    
    def test_roster_with_players(self):
        """Roster with players should return actual player names."""
        roster = TeamRoster(
            qb=["Joe Montana"],
            rb=["Roger Craig", "Wendell Tyler"],
            wr=["Jerry Rice"],
            dl=["Fred Dean"],
            lb=["Keena Turner"],
            db=["Ronnie Lott"]
        )
        assert roster.random_qb() == "Joe Montana"
        assert roster.random_rb() in ["Roger Craig", "Wendell Tyler"]
        assert roster.random_wr() == "Jerry Rice"
        assert roster.random_dl() == "Fred Dean"
        assert roster.random_defender() in ["Fred Dean", "Keena Turner", "Ronnie Lott"]
    
    def test_random_defender_combines_all_defense(self):
        """random_defender should pick from DL, LB, and DB."""
        roster = TeamRoster(
            dl=["DL1", "DL2"],
            lb=["LB1"],
            db=["DB1", "DB2", "DB3"]
        )
        # Run multiple times to verify randomness covers all positions
        defenders = set()
        for _ in range(100):
            defenders.add(roster.random_defender())
        
        assert "DL1" in defenders or "DL2" in defenders
        assert "LB1" in defenders
        assert "DB1" in defenders or "DB2" in defenders or "DB3" in defenders


    def test_usage_weights_favor_productive_players(self):
        """Weighted narration should favor starters over depth players."""
        import random

        roster = TeamRoster(
            rb=["Derrick Henry", "Lucas Scott"],
            usage={"rb": {"Derrick Henry": 0.9, "Lucas Scott": 0.1}},
        )
        rng = random.Random(8306)
        picks = [roster.random_rb(rng) for _ in range(1000)]

        assert picks.count("Derrick Henry") > picks.count("Lucas Scott") * 4
        assert set(picks) == {"Derrick Henry", "Lucas Scott"}

    def test_usage_weights_exclude_zero_usage_players(self):
        """A listed player with zero usage must not receive narration credit."""
        import random

        roster = TeamRoster(
            rb=["Derrick Henry", "Lucas Scott", "Practice Squad"],
            usage={"rb": {"Derrick Henry": 1.0, "Lucas Scott": 0.0}},
        )
        rng = random.Random(8306)
        picks = {roster.random_rb(rng) for _ in range(50)}

        assert picks == {"Derrick Henry"}

    def test_weighted_selection_is_deterministic(self):
        """Seeded weighted selection must replay identically."""
        import random

        roster = TeamRoster(
            wr=["Starter Receiver", "Backup Receiver"],
            usage={"wr": {"Starter Receiver": 3.0, "Backup Receiver": 1.0}},
        )
        first = random.Random(99)
        second = random.Random(99)

        assert [roster.random_wr(first) for _ in range(25)] == [
            roster.random_wr(second) for _ in range(25)
        ]

    def test_unannotated_roster_keeps_uniform_seeded_choice(self):
        """Rosters without usage metadata retain the legacy seeded choice."""
        import random

        roster = TeamRoster(rb=["Runner A", "Runner B", "Runner C"])
        expected = random.Random(8306)
        actual = random.Random(8306)

        assert [roster.random_rb(actual) for _ in range(20)] == [
            expected.choice(roster.rb) for _ in range(20)
        ]

    def test_usage_weights_preserve_seeded_global_rng_draw(self):
        """Weighted scoring names must not change the seeded dice stream."""
        import random

        plain = TeamRoster(rb=["Runner A", "Runner B"])
        weighted = TeamRoster(
            rb=["Runner A", "Runner B"],
            usage={"rb": {"Runner A": 0.9, "Runner B": 0.1}},
        )
        before = random.getstate()
        try:
            random.seed(8306)
            expected = random.Random(8306)
            assert plain.random_rb() == expected.choice(plain.rb)
            assert random.getstate() == expected.getstate()

            random.seed(8306)
            expected = random.Random(8306)
            expected.choice(plain.rb)
            picked = weighted.random_rb()
            assert picked in weighted.rb
            assert random.getstate() == expected.getstate()
        finally:
            random.setstate(before)

    def test_commentary_weighted_narration_does_not_advance_global_random(self, monkeypatch):
        """Weighted narration stays on its dedicated RNG stream."""
        import random

        from paydirt import commentary as commentary_module

        offense = TeamRoster(
            rb=["Starter Runner", "Reserve Runner"],
            usage={"rb": {"Starter Runner": 9.0, "Reserve Runner": 1.0}},
        )
        defense = TeamRoster(dl=["DL"], lb=["LB"], db=["DB"])
        commentary = Commentary(offense, defense, "OFF", "DEF")
        before = random.getstate()
        try:
            monkeypatch.setattr(commentary_module, "_NARRATION_RANDOM", random.Random(8306))
            text = commentary.generate(PlayType.LINE_PLUNGE, ResultType.YARDS, 5)
            assert "Starter Runner" in text or "Reserve Runner" in text
            assert random.getstate() == before
        finally:
            random.setstate(before)

    def test_all_zero_usage_weights_fall_back_to_uniform_choice(self):
        """Degenerate all-zero weights must not break narration."""
        import random

        roster = TeamRoster(
            rb=["Runner A", "Runner B"],
            usage={"rb": {"Runner A": 0.0, "Runner B": 0.0}},
        )
        expected = random.Random(8306)
        actual = random.Random(8306)

        assert [roster.random_rb(actual) for _ in range(20)] == [
            expected.choice(roster.rb) for _ in range(20)
        ]

    def test_random_defender_aggregates_usage_weights(self):
        """Defender narration should weigh all defensive position groups."""
        import random

        roster = TeamRoster(
            dl=["D1", "D2"],
            lb=["L1", "L2"],
            db=["B1", "B2"],
            usage={
                "dl": {"D1": 0.95, "D2": 0.05},
                "lb": {"L1": 0.95, "L2": 0.05},
                "db": {"B1": 0.95, "B2": 0.05},
            },
        )
        rng = random.Random(8306)
        picks = [roster.random_defender(rng) for _ in range(1000)]

        assert picks.count("D1") > picks.count("D2") * 4
        assert picks.count("L1") > picks.count("L2") * 4
        assert picks.count("B1") > picks.count("B2") * 4

class TestRosterLoading:
    """Tests for loading rosters from JSON files."""
    
    def test_load_roster_from_file(self):
        """Should load roster from a valid JSON file."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "qb": ["Dan Marino"],
                "rb": ["Tony Nathan"],
                "wr": ["Mark Duper", "Mark Clayton"],
                "te": ["Bruce Hardy"],
                "ol": ["Dwight Stephenson"],
                "dl": ["Doug Betters"],
                "lb": ["A.J. Duhe"],
                "db": ["Glenn Blackwood"],
                "k": ["Uwe von Schamann"],
                "p": ["Reggie Roby"],
                "kr": ["Tony Nathan"]
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, 'w') as f:
                json.dump(roster_data, f)
            
            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.qb == ["Dan Marino"]
            assert roster.wr == ["Mark Duper", "Mark Clayton"]
            assert roster.dl == ["Doug Betters"]
    
    def test_load_roster_missing_file(self):
        """Should return None if roster.json doesn't exist."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster = load_roster_from_file(tmpdir)
            assert roster is None
    
    def test_load_roster_invalid_json(self):
        """Should return None if roster.json is invalid."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, 'w') as f:
                f.write("not valid json {{{")
            
            roster = load_roster_from_file(tmpdir)
            assert roster is None
    
    def test_load_roster_partial_data(self):
        """Should handle roster with missing fields."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "qb": ["John Elway"],
                "rb": ["Sammy Winder"]
                # Missing other fields
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, 'w') as f:
                json.dump(roster_data, f)
            
            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.qb == ["John Elway"]
            assert roster.rb == ["Sammy Winder"]
            assert roster.wr == []  # Default empty list
            assert roster.dl == []

    def test_load_roster_null_json_returns_none(self):
        """A valid JSON null must not crash roster loading."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                f.write("null")

            assert load_roster_from_file(tmpdir) is None

    def test_load_roster_sanitizes_non_list_fields(self):
        """Non-list roster fields should degrade to empty lists."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "qb": "Joe Montana",
                "rb": None,
                "wr": ["Jerry Rice", 5],
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.qb == []
            assert roster.rb == []
            assert roster.wr == ["Jerry Rice"]

    def test_load_roster_usage_metadata(self):
        """Optional usage metadata loads for weighted narration."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "rb": ["Derrick Henry", "Lucas Scott"],
                "usage": {
                    "rb": {"Derrick Henry": 0.9, "Lucas Scott": 0.1},
                    "wr": {"Invalid": -1},
                },
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.usage == {"rb": {"Derrick Henry": 0.9, "Lucas Scott": 0.1}}

    def test_load_roster_sanitizes_invalid_usage(self):
        """Malformed usage metadata degrades to the uniform fallback."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "rb": ["Runner"],
                "usage": {"rb": "not-a-map", "wr": {"Receiver": "many"}},
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.usage == {}

    def test_load_roster_ignores_non_mapping_usage_and_boolean_weights(self):
        """Usage metadata must reject wrong containers and boolean weights."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "rb": ["Runner"],
                "usage": [],
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.usage == {}

            roster_data["usage"] = {"rb": {"Runner": True}}
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.usage == {}

    def test_load_roster_ignores_unrepresentable_usage_weight(self):
        """A huge integer weight must not crash roster loading."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "rb": ["Runner"],
                "usage": {"rb": {"Runner": 10 ** 400}},
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, "w") as f:
                json.dump(roster_data, f)

            roster = load_roster_from_file(tmpdir)
            assert roster is not None
            assert roster.usage == {}


class TestGetRoster:
    """Tests for the get_roster function."""
    
    def test_get_roster_from_file(self, tmp_path):
        """Should return roster from roster.json file when team_dir provided."""
        (tmp_path / "roster.json").write_text(json.dumps({"rb": ["Fixture Runner"]}))
        roster = get_roster("Synthetic Roster Team", team_dir=str(tmp_path))
        assert roster.rb == ["Fixture Runner"]
    
    def test_get_roster_unknown_team(self):
        """Should return empty roster for unknown team."""
        roster = get_roster("1999 Nonexistent Team")
        assert roster.qb == []
        assert roster.rb == []
    
    def test_get_roster_prefers_file(self):
        """Should prefer roster.json file over hardcoded data."""
        with tempfile.TemporaryDirectory() as tmpdir:
            roster_data = {
                "qb": ["Custom QB"],
                "rb": ["Custom RB"]
            }
            roster_path = os.path.join(tmpdir, "roster.json")
            with open(roster_path, 'w') as f:
                json.dump(roster_data, f)
            
            roster = get_roster("1983 Chicago Bears", team_dir=tmpdir)
            assert roster.qb == ["Custom QB"]  # From file, not hardcoded

    def test_clear_roster_cache_reloads_updated_roster(self, tmp_path):
        """Clearing a cached team directory reloads refreshed roster metadata."""
        team_dir = str(tmp_path)
        (tmp_path / "roster.json").write_text(json.dumps({"rb": ["Old Runner"]}))
        assert get_roster("Synthetic Team", team_dir=team_dir).rb == ["Old Runner"]
        (tmp_path / "roster.json").write_text(json.dumps({"rb": ["New Runner"]}))
        assert get_roster("Synthetic Team", team_dir=team_dir).rb == ["Old Runner"]
        clear_roster_cache(team_dir)
        assert get_roster("Synthetic Team", team_dir=team_dir).rb == ["New Runner"]
        clear_roster_cache()


class TestCommentary:
    """Tests for the Commentary class."""
    
    @pytest.fixture
    def offense_roster(self):
        """Create an offense roster for testing."""
        return TeamRoster(
            qb=["Joe Montana"],
            rb=["Roger Craig"],
            wr=["Jerry Rice"],
            te=["Russ Francis"]
        )
    
    @pytest.fixture
    def defense_roster(self):
        """Create a defense roster for testing."""
        return TeamRoster(
            dl=["Fred Dean"],
            lb=["Keena Turner"],
            db=["Ronnie Lott"]
        )
    
    @pytest.fixture
    def commentary(self, offense_roster, defense_roster):
        """Create a Commentary instance for testing."""
        return Commentary(offense_roster, defense_roster, "SF '83", "DAL '83")
    
    def test_commentary_initialization(self, commentary):
        """Commentary should initialize with rosters and team names."""
        assert commentary.off_name == "SF '83"
        assert commentary.def_name == "DAL '83"
    
    def test_touchdown_commentary(self, commentary):
        """Touchdown commentary should include team name."""
        comment = commentary.generate(
            PlayType.SHORT_PASS, ResultType.TOUCHDOWN, yards=15, is_touchdown=True
        )
        assert comment is not None
        assert len(comment) > 0
    
    def test_sack_commentary(self, commentary):
        """Sack commentary should mention defender."""
        comment = commentary.generate(
            PlayType.MEDIUM_PASS, ResultType.SACK, yards=-7
        )
        assert comment is not None
        # Should mention one of the defenders
        assert any(name in comment for name in ["Fred Dean", "Keena Turner"])

    def test_passing_play_loss_does_not_use_sack_language(self, commentary):
        """A negative pass result classified as yards must not sound like a sack."""
        _NARRATION_RANDOM.seed(8306)
        for _ in range(40):
            comment = commentary.generate(
                PlayType.MEDIUM_PASS, ResultType.YARDS, yards=-4
            )
            assert comment
            lowered = comment.lower()
            for phrase in ("sack", "dropped", "backfield", "blows this one up"):
                assert phrase not in lowered, f"Pass loss said '{phrase}': {comment}"

    def test_passing_breakaway_uses_receiver_not_runner(self, commentary):
        """A passing breakaway must use quarterback/receiver narration."""
        _NARRATION_RANDOM.seed(8306)
        for _ in range(30):
            comment = commentary.generate(
                PlayType.MEDIUM_PASS, ResultType.BREAKAWAY, yards=25
            )
            assert comment
            assert "Roger Craig" not in comment
            assert "Joe Montana" in comment or "Jerry Rice" in comment

    def test_passing_breakaway_touchdown_uses_receiver(self, commentary):
        """A passing breakaway score must credit the receiver, not the runner."""
        _NARRATION_RANDOM.seed(8306)
        for _ in range(10):
            comment = commentary.generate(
                PlayType.LONG_PASS, ResultType.BREAKAWAY,
                yards=40, is_touchdown=True,
            )
            assert comment
            assert "Roger Craig" not in comment
            assert "Jerry Rice" in comment
            assert "TOUCHDOWN" in comment or "SCORE" in comment

    def test_zero_gain_passing_breakaway_uses_pass_language(self, commentary):
        """A zero-yard passing breakaway must not sound like a stuffed run."""
        _NARRATION_RANDOM.seed(8306)
        for _ in range(20):
            comment = commentary.generate(
                PlayType.SHORT_PASS, ResultType.BREAKAWAY, yards=0
            )
            assert comment
            assert "Roger Craig" not in comment
            assert "stuffed at the line" not in comment.lower()
    
    def test_interception_commentary(self, commentary):
        """Interception commentary should mention defender."""
        comment = commentary.generate(
            PlayType.LONG_PASS, ResultType.INTERCEPTION, yards=15
        )
        assert comment is not None
        # Should mention the DB
        assert "Ronnie Lott" in comment
    
    def test_big_play_commentary(self, commentary):
        """Big plays (15+ yards) should get special commentary."""
        comment = commentary.generate(
            PlayType.OFF_TACKLE, ResultType.YARDS, yards=20
        )
        assert comment is not None
        assert "20" in comment  # Should mention the yardage
    
    def test_incomplete_pass_commentary(self, commentary):
        """Incomplete pass should get appropriate commentary."""
        comment = commentary.generate(
            PlayType.MEDIUM_PASS, ResultType.INCOMPLETE, yards=0
        )
        assert comment is not None
        assert "incomplete" in comment.lower() or "dropped" in comment.lower()
    
    def test_first_down_commentary(self, commentary):
        """First down should add first down call."""
        comment = commentary.generate(
            PlayType.OFF_TACKLE, ResultType.YARDS, yards=5, is_first_down=True
        )
        assert comment is not None
        # Should mention first down or team name
        assert "first down" in comment.lower() or "SF '83" in comment
    
    def test_fumble_commentary(self, commentary):
        """Fumble should mention recovering team."""
        comment = commentary.generate(
            PlayType.LINE_PLUNGE, ResultType.FUMBLE, yards=2
        )
        assert comment is not None
        assert "fumble" in comment.lower() or "DAL '83" in comment
    
    def test_fumble_defense_recovers_commentary(self, commentary):
        """When defense recovers fumble, commentary should mention defense team."""
        for _ in range(20):
            comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.FUMBLE, yards=2,
                offense_recovered_fumble=False
            )
            assert comment is not None
            # Should mention defense team (DAL '83) as recovering
            assert "DAL '83" in comment, \
                f"Defense fumble recovery should mention defense team, got: {comment}"
    
    def test_fumble_offense_recovers_commentary(self, commentary):
        """When offense recovers fumble, commentary should mention offense team."""
        for _ in range(20):
            comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.FUMBLE, yards=2,
                offense_recovered_fumble=True
            )
            assert comment is not None
            # Should mention offense team (SF '83) as recovering
            assert "SF '83" in comment, \
                f"Offense fumble recovery should mention offense team, got: {comment}"
    
    def test_fumble_offense_recovered_different_from_defense(self, commentary):
        """Offense vs defense fumble recovery should produce different commentary."""
        offense_comments = set()
        defense_comments = set()
        
        for _ in range(50):
            offense_comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.FUMBLE, yards=2,
                offense_recovered_fumble=True
            )
            defense_comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.FUMBLE, yards=2,
                offense_recovered_fumble=False
            )
            offense_comments.add(offense_comment)
            defense_comments.add(defense_comment)
        
        # Each set should have at least one comment mentioning the correct team
        has_correct_offense_team = any("SF '83" in c for c in offense_comments)
        has_correct_defense_team = any("DAL '83" in c for c in defense_comments)
        
        assert has_correct_offense_team, \
            f"Offense recovery should mention offense team, got: {offense_comments}"
        assert has_correct_defense_team, \
            f"Defense recovery should mention defense team, got: {defense_comments}"
    
    def test_penalty_offense_commentary(self, commentary):
        """Offensive penalty should generate appropriate commentary."""
        comment = commentary.generate(
            PlayType.OFF_TACKLE, ResultType.PENALTY_OFFENSE, yards=-10
        )
        assert comment is not None
        assert "penalty" in comment.lower() or "flag" in comment.lower()
    
    def test_penalty_defense_commentary(self, commentary):
        """Defensive penalty should generate appropriate commentary."""
        comment = commentary.generate(
            PlayType.SHORT_PASS, ResultType.PENALTY_DEFENSE, yards=5
        )
        assert comment is not None
        assert "penalty" in comment.lower() or "flag" in comment.lower()
    
    def test_qb_sneak_uses_qb_name(self):
        """QB Sneak should use QB name as ball carrier, not RB."""
        offense_roster = TeamRoster(
            qb=["Joe Montana"],
            rb=["Roger Craig"]
        )
        defense_roster = TeamRoster(
            dl=["Fred Dean"],
            lb=["Keena Turner"],
            db=["Ronnie Lott"]
        )
        commentary = Commentary(offense_roster, defense_roster, "SF '83", "DAL '83")
        
        # Generate multiple times since some templates don't include player name
        found_qb = False
        found_rb = False
        for _ in range(20):
            comment = commentary.generate(
                PlayType.QB_SNEAK, ResultType.YARDS, yards=1
            )
            if "Joe Montana" in comment:
                found_qb = True
            if "Roger Craig" in comment:
                found_rb = True
        
        # QB Sneak should mention the QB when player name is included, never RB
        assert found_qb is True, "QB name should appear in some QB Sneak commentary"
        assert found_rb is False, "RB name should never appear in QB Sneak commentary"
    
    def test_screen_pass_receiver_not_same_as_qb(self):
        """Screen pass receiver should not be the same person as QB."""
        # Simulate a roster where a player could appear as both QB and RB
        offense_roster = TeamRoster(
            qb=["Joe Theismann"],  # Starting QB
            rb=["John Riggins", "Joe Washington"]  # Different RBs
        )
        defense_roster = TeamRoster(
            dl=["Dexter Manley"],
            lb=["Rich Milot"],
            db=["Darrell Green"]
        )
        commentary = Commentary(offense_roster, defense_roster, "Wash 83", "NYN '83")
        
        # Generate multiple screen pass commentaries
        found_rb = False
        for _ in range(20):
            comment = commentary.generate(
                PlayType.SCREEN, ResultType.YARDS, yards=5
            )
            # Check if an RB name appears (some templates don't include player)
            if "John Riggins" in comment or "Joe Washington" in comment:
                found_rb = True
        
        # At least some commentary should mention an RB
        assert found_rb is True, "RB name should appear in some Screen pass commentary"
    
    def test_short_pass_gain_uses_pass_language(self, commentary):
        """Short pass gains should use pass-appropriate language, not running language."""
        # Generate multiple short pass commentaries
        running_phrases = ["running", "grinds", "fights for"]
        found_running_language = False
        
        for _ in range(50):
            comment = commentary.generate(
                PlayType.MEDIUM_PASS, ResultType.YARDS, yards=8
            )
            for phrase in running_phrases:
                if phrase.lower() in comment.lower():
                    found_running_language = True
                    break
        
        assert found_running_language is False, \
            "Pass play commentary should not use running language"
    
    def test_short_run_gain_uses_run_language(self, commentary):
        """Short run gains should use run-appropriate language."""
        # Generate multiple short run commentaries
        pass_phrases = ["catches", "reception", "grab"]
        found_pass_language = False
        
        for _ in range(50):
            comment = commentary.generate(
                PlayType.OFF_TACKLE, ResultType.YARDS, yards=5
            )
            for phrase in pass_phrases:
                if phrase.lower() in comment.lower():
                    found_pass_language = True
                    break
        
        assert found_pass_language is False, \
            "Run play commentary should not use pass language"

    def test_qb_scramble_commentary(self, commentary):
        """QB scramble should mention the QB and scramble-related language."""
        comment = commentary.generate(
            PlayType.SHORT_PASS, ResultType.QB_SCRAMBLE, yards=16
        )
        assert comment is not None
        # Should mention the QB or scramble-related language
        assert "Joe Montana" in comment or "scramble" in comment.lower() or "escapes" in comment.lower()

    def test_qb_scramble_loss_commentary(self, commentary):
        """QB scramble for a loss should have appropriate commentary."""
        comment = commentary.generate(
            PlayType.MEDIUM_PASS, ResultType.QB_SCRAMBLE, yards=-3
        )
        assert comment is not None
        # Should mention loss or negative outcome
        assert "3" in comment or "loss" in comment.lower()

    def test_qb_scramble_td_commentary(self, commentary):
        """QB scramble touchdown should have TD commentary."""
        comment = commentary.generate(
            PlayType.LONG_PASS, ResultType.QB_SCRAMBLE, yards=25, is_touchdown=True
        )
        assert comment is not None
        # Should mention touchdown
        assert "touchdown" in comment.lower()

    def test_breakaway_positive_yards(self, commentary):
        """A non-scoring breakaway describes the gain without promising a score."""
        for _ in range(20):
            comment = commentary.generate(
                PlayType.OFF_TACKLE, ResultType.BREAKAWAY, yards=25
            )
            assert comment is not None
            assert len(comment) > 0
            assert "25" in comment
            assert "touchdown" not in comment.lower()
            assert "nobody" not in comment.lower()
            assert "all the way" not in comment.lower()

    def test_breakaway_negative_yards_no_daylight(self, commentary):
        """Breakaway with negative yards should NOT use positive breakaway language."""
        # This is the bug fix: -10 yards should not say "has daylight!"
        positive_phrases = [
            "breaks loose", "daylight", "GONE", "HUGE hole", "makes a man miss",
            "ALL THE WAY", "takes off", "room to run"
        ]
        for _ in range(20):
            comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.BREAKAWAY, yards=-10
            )
            assert comment is not None
            assert len(comment) > 0
            for phrase in positive_phrases:
                assert phrase not in comment, \
                    f"Negative breakaway should not say '{phrase}', got: {comment}"

    def test_breakaway_negative_yards_uses_loss_language(self, commentary):
        """Breakaway with negative yards should use loss-appropriate language."""
        for _ in range(20):
            comment = commentary.generate(
                PlayType.DRAW, ResultType.BREAKAWAY, yards=-10
            )
            assert comment is not None
            # Should mention the yardage loss
            assert "10" in comment, \
                f"Negative breakaway should mention yardage, got: {comment}"

    def test_breakaway_zero_yards(self, commentary):
        """Breakaway with zero yards should use no-gain language."""
        positive_phrases = [
            "breaks loose", "daylight", "GONE", "HUGE hole", "makes a man miss"
        ]
        for _ in range(20):
            comment = commentary.generate(
                PlayType.OFF_TACKLE, ResultType.BREAKAWAY, yards=0
            )
            assert comment is not None
            assert len(comment) > 0
            for phrase in positive_phrases:
                assert phrase not in comment, \
                    f"Zero-yard breakaway should not say '{phrase}', got: {comment}"

    def test_breakaway_touchdown(self, commentary):
        """Breakaway with touchdown should include touchdown call."""
        found_td = False
        for _ in range(20):
            comment = commentary.generate(
                PlayType.OFF_TACKLE, ResultType.BREAKAWAY, yards=45,
                is_touchdown=True
            )
            assert comment is not None
            if "touchdown" in comment.lower():
                found_td = True
        assert found_td, "Breakaway TD should include touchdown commentary"

    def test_breakaway_negative_yards_no_touchdown_call(self, commentary):
        """Breakaway with negative yards should never include touchdown language."""
        for _ in range(20):
            comment = commentary.generate(
                PlayType.LINE_PLUNGE, ResultType.BREAKAWAY, yards=-5
            )
            assert "touchdown" not in comment.lower(), \
                f"Negative breakaway should not mention touchdown, got: {comment}"


class TestHailMaryCommentary:
    """Hail Mary results use passing, never rushing, commentary."""

    def test_completed_hail_mary_credits_a_receiver_not_running_back(self) -> None:
        commentary = Commentary(
            TeamRoster(qb=["Test QB"], rb=["Test RB"], wr=["Test WR"], te=["Test TE"]),
            TeamRoster(db=["Test DB"]),
            "Offense", "Defense",
        )

        for _ in range(20):
            text = commentary.generate(PlayType.HAIL_MARY, ResultType.YARDS, yards=26)
            assert "Test WR" in text
            assert "Test RB" not in text
