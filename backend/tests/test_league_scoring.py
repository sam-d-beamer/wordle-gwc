import unittest
from datetime import date, datetime, timezone

import league_scoring as scoring
import wordle
from league_scoring import PENDING, TIE, HmoMultiplier, StartingWordRule, winner


class GolfPointsTests(unittest.TestCase):
    def test_points_for_each_attempt_count_dnf_and_cheat(self):
        self.assertEqual([scoring.golf_points(n, solved=True) for n in range(1, 7)], [-3, -2, -1, 0, 1, 2])
        self.assertEqual(scoring.golf_points(None, solved=False), 3)
        self.assertEqual(scoring.golf_points(2, solved=True, cheat=True), 4)

    def test_matches_the_solo_game_scale(self):
        for attempts in range(1, 7):
            self.assertEqual(scoring.golf_points(attempts, solved=True), wordle.hole_points(True, attempts))
        self.assertEqual(scoring.golf_points(6, solved=False), wordle.hole_points(False, 6))


class PhaseTests(unittest.TestCase):
    def test_phase_number_and_slot_across_the_round_and_extra_holes(self):
        expected = {1: (1, 1), 2: (1, 2), 3: (1, 3), 16: (6, 1), 17: (6, 2), 18: (6, 3),
                    19: (7, 1), 20: (7, 2), 21: (7, 3), 22: (8, 1), 23: (8, 2), 24: (8, 3)}
        for hole, pair in expected.items():
            self.assertEqual((scoring.phase_number(hole), scoring.phase_slot(hole)), pair, hole)

    def test_starting_word_rule_cycles_every_phase(self):
        rules = [scoring.starting_word_rule(hole) for hole in (1, 2, 3, 19, 20, 21)]
        self.assertEqual(rules, [StartingWordRule.PICK_COMMON, StartingWordRule.LAST_WORD_FIRST,
                                 StartingWordRule.PICK_OWN] * 2)

    def test_selector_rotates_by_phase_for_any_number_of_players(self):
        players = ["ann", "bo", "cy"]
        selectors = [scoring.phase_selector(hole, players) for hole in (1, 3, 4, 7, 10, 13)]
        self.assertEqual(selectors, ["ann", "ann", "bo", "cy", "ann", "bo"])
        self.assertEqual(scoring.phase_selector(4, ["solo"]), "solo")

    def test_invalid_input_is_rejected(self):
        for call in (lambda: scoring.phase_number(0), lambda: scoring.phase_selector(1, [])):
            with self.assertRaises(ValueError):
                call()


class SkinsTests(unittest.TestCase):
    def test_an_immediate_win_pays_the_base_value(self):
        holes = scoring.skins_schedule([winner("ann")])
        self.assertEqual((holes[0].value, holes[0].winner_id, holes[0].final), (-2, "ann", True))
        self.assertEqual(scoring.next_skins_value([winner("ann")]), -2)

    def test_two_ties_then_a_win_pays_minus_four_and_resets(self):
        outcomes = [TIE, TIE, winner("bo"), winner("cy")]
        holes = scoring.skins_schedule(outcomes)
        self.assertEqual([hole.value for hole in holes], [-2, -3, -4, -2])
        self.assertEqual([hole.winner_id for hole in holes], [None, None, "bo", "cy"])
        self.assertEqual(scoring.next_skins_value([TIE, TIE]), -4)
        self.assertEqual(scoring.next_skins_value(outcomes), -2)
        self.assertEqual(scoring.next_skins_value([]), -2)

    def test_a_pending_hole_leaves_later_jackpots_unknown_instead_of_guessing(self):
        holes = scoring.skins_schedule([TIE, PENDING, TIE])
        self.assertEqual([hole.value for hole in holes], [-2, -3, None])
        self.assertEqual([hole.final for hole in holes], [True, False, False])
        self.assertIsNone(scoring.next_skins_value([TIE, PENDING]))

    def test_correcting_a_hole_recalculates_downstream_jackpots_deterministically(self):
        before = scoring.skins_schedule([TIE, TIE, winner("bo"), TIE])
        after = scoring.skins_schedule([TIE, winner("ann"), winner("bo"), TIE])
        self.assertEqual([hole.value for hole in before], [-2, -3, -4, -2])
        self.assertEqual([hole.value for hole in after], [-2, -3, -2, -2])
        self.assertEqual(scoring.skins_schedule([TIE, TIE, winner("bo"), TIE]), before)

    def test_unknown_outcomes_are_rejected(self):
        with self.assertRaises(ValueError):
            scoring.skins_schedule([scoring.HoleOutcome("MAYBE")])


class BonusEligibilityTests(unittest.TestCase):
    def test_speedle_is_odd_holes_before_sixteen_and_every_hole_after(self):
        for hole in (1, 3, 15, 16, 17, 18, 19):
            self.assertTrue(scoring.speedle_eligible(hole), hole)
        for hole in (2, 14):
            self.assertFalse(scoring.speedle_eligible(hole), hole)

    def test_mfc_needs_a_weekend_or_holiday_before_sixteen_but_not_after(self):
        self.assertFalse(scoring.mfc_eligible(5, False))
        self.assertTrue(scoring.mfc_eligible(5, True))
        for hole in (16, 17, 18, 25):
            self.assertTrue(scoring.mfc_eligible(hole, False), hole)

    def test_hmo_only_applies_every_third_hole_from_eighteen(self):
        eligible = [hole for hole in range(1, 28) if scoring.hmo_eligible(hole)]
        self.assertEqual(eligible, [18, 21, 24, 27])
        for hole in (17, 19, 20, 22, 23):
            self.assertFalse(scoring.hmo_eligible(hole), hole)


class HmoTests(unittest.TestCase):
    def test_letter_count_classification(self):
        expected = {"APPLE": HmoMultiplier.HMO_X2, "EERIE": HmoMultiplier.HMO_X3, "SASSY": HmoMultiplier.HMO_X3,
                    "QUEUE": HmoMultiplier.HMO_X2, "MAMMA": HmoMultiplier.HMO_X4, "AAAAZ": HmoMultiplier.HMO_X4,
                    "AAAAA": HmoMultiplier.HMO_X4, "CRANE": HmoMultiplier.HMO_NONE}
        for word, multiplier in expected.items():
            self.assertEqual(scoring.classify_repeated_letters(word), multiplier, word)
            self.assertEqual(scoring.classify_repeated_letters(word.lower()), multiplier, word)

    def test_a_declaration_on_an_eligible_hole_with_a_valid_word_is_required(self):
        valid = wordle.is_valid_guess
        self.assertEqual(scoring.hmo_multiplier(18, "apple", is_valid_word=valid), HmoMultiplier.HMO_X2)
        self.assertEqual(scoring.hmo_multiplier(21, "mamma", is_valid_word=lambda word: True), HmoMultiplier.HMO_X4)
        self.assertEqual(scoring.hmo_multiplier(17, "apple", is_valid_word=valid), HmoMultiplier.HMO_NONE)
        self.assertEqual(scoring.hmo_multiplier(19, "apple", is_valid_word=valid), HmoMultiplier.HMO_NONE)
        self.assertEqual(scoring.hmo_multiplier(18, "", is_valid_word=valid), HmoMultiplier.HMO_NONE)
        self.assertEqual(scoring.hmo_multiplier(18, "aaaaz", is_valid_word=valid), HmoMultiplier.HMO_NONE)

    def test_hmo_multiplies_only_the_skins_prize_including_carried_value(self):
        self.assertEqual(scoring.hmo_skins_award(-2, HmoMultiplier.HMO_X3), -6)
        self.assertEqual(scoring.hmo_skins_award(-4, HmoMultiplier.HMO_X2), -8)
        self.assertEqual(scoring.hmo_skins_award(-3, HmoMultiplier.HMO_NONE), -3)
        # Golf and bonus points are added unmultiplied, and the base jackpot sequence is unchanged.
        self.assertEqual(scoring.hole_total(golf=-2, skins=scoring.hmo_skins_award(-2, HmoMultiplier.HMO_X4),
                                            speedle=-1, mfc=-1), -12)
        self.assertEqual(scoring.next_skins_value([TIE, winner("ann")]), -2)


class TotalsAndStandingsTests(unittest.TestCase):
    def test_combined_score_has_four_independent_components(self):
        self.assertEqual(scoring.hole_total(golf=-1, skins=-2, speedle=-1, mfc=-1), -5)
        self.assertEqual(scoring.hole_total(golf=3), 3)
        self.assertEqual(scoring.round_total([-5, 2, 0]), -3)

    def test_leaders_are_a_provisional_standing_that_keeps_ties(self):
        self.assertEqual(scoring.round_leaders({"ann": -3, "bo": -5, "cy": -5}), ["bo", "cy"])
        self.assertEqual(scoring.round_leaders({}), [])


class RoundAndSeriesTests(unittest.TestCase):
    def test_a_round_cannot_close_before_eighteen_and_a_tie_continues(self):
        self.assertFalse(scoring.round_may_close(17, winner("ann")))
        self.assertTrue(scoring.round_may_close(18, winner("ann")))
        self.assertFalse(scoring.round_may_close(18, TIE))
        self.assertFalse(scoring.round_may_close(19, PENDING))
        self.assertTrue(scoring.round_may_close(19, winner("bo")))
        self.assertEqual(scoring.phase_number(19), 7)
        self.assertTrue(scoring.hmo_eligible(21))

    def test_a_series_ends_at_three_round_wins_not_after_five_rounds(self):
        self.assertIsNone(scoring.series_winner({"ann": 2, "bo": 2}))
        self.assertIsNone(scoring.series_winner({"ann": 2, "bo": 2, "cy": 1}))
        self.assertEqual(scoring.series_winner({"ann": 3, "bo": 1}), "ann")
        self.assertIsNone(scoring.series_winner({}))


class PlayDateTests(unittest.TestCase):
    def test_date_uses_the_league_timezone_not_utc(self):
        # 14:30 UTC on 5 April 2026 is already Monday morning in Sydney, after daylight saving ended.
        moment = datetime(2026, 4, 5, 14, 30, tzinfo=timezone.utc)
        self.assertEqual(scoring.league_play_date(moment, "Australia/Sydney"), date(2026, 4, 6))
        self.assertEqual(scoring.league_play_date(moment, "UTC"), date(2026, 4, 5))

    def test_daylight_saving_shifts_the_local_offset(self):
        summer = datetime(2026, 12, 26, 13, 30, tzinfo=timezone.utc)  # AEDT, UTC+11
        winter = datetime(2026, 6, 26, 13, 30, tzinfo=timezone.utc)  # AEST, UTC+10
        self.assertEqual(scoring.league_play_date(summer, "Australia/Sydney"), date(2026, 12, 27))
        self.assertEqual(scoring.league_play_date(winter, "Australia/Sydney"), date(2026, 6, 26))

    def test_naive_moments_are_rejected(self):
        with self.assertRaises(ValueError):
            scoring.league_play_date(datetime(2026, 4, 5, 12, 0), "UTC")

    def test_weekends_and_listed_holidays_count(self):
        holiday = date(2026, 12, 25)
        self.assertTrue(scoring.is_weekend_or_public_holiday(date(2026, 11, 28)))
        self.assertFalse(scoring.is_weekend_or_public_holiday(date(2026, 11, 27)))
        self.assertTrue(scoring.is_weekend_or_public_holiday(holiday, {holiday}))
        self.assertFalse(scoring.is_weekend_or_public_holiday(holiday))


if __name__ == "__main__":
    unittest.main()
