import unittest
from datetime import date, datetime, timezone

import holiday_calendars
import league_scoring as scoring
from league_scoring import HoleResult, Play, StartingWordRule
from wordle import score_guess


def solved(attempts, ms=60000, words=None, answer="crane", **extra):
    """A solve in this many guesses. Without words, every guess is the answer, which follows clues trivially."""
    words = words or [answer] * attempts
    return Play("solved", attempts, ms, tuple((word, score_guess(word, answer)) for word in words), **extra)


def broke_clues(attempts, ms=60000):
    # "about" shows A yellow, then "ghost" drops it.
    return solved(attempts, ms, ["about", "ghost"] + ["crane"] * (attempts - 2))


UNSOLVED = Play("unsolved", 6, 90000, (("about", "aaaaa"),))
DNF = Play("dnf", 0)


def score(number, plays, skins=-2, mfc=0):
    return scoring.score_hole(number, plays, skins_value=skins, mfc=mfc)


class PhaseTests(unittest.TestCase):
    def test_phases_and_start_words_repeat_every_three_holes(self):
        self.assertEqual([scoring.phase_number(n) for n in (1, 3, 4, 18, 19, 21, 22)], [1, 1, 2, 6, 7, 7, 8])
        self.assertEqual([scoring.starting_word_rule(n) for n in (1, 2, 3, 19, 20, 21)],
                         [StartingWordRule.PICK_COMMON, StartingWordRule.LAST_WORD_FIRST, StartingWordRule.PICK_OWN] * 2)

    def test_the_selector_rotates_each_phase(self):
        self.assertEqual([scoring.phase_selector(n, ["ann", "bo", "cy"]) for n in (1, 3, 4, 7, 10)],
                         ["ann", "ann", "bo", "cy", "ann"])

    def test_invalid_input_is_rejected(self):
        for call in (lambda: scoring.phase_number(0), lambda: scoring.phase_selector(1, [])):
            with self.assertRaises(ValueError):
                call()


class GolfTests(unittest.TestCase):
    def test_points_for_each_result(self):
        self.assertEqual([scoring.golf_points(solved(n)) for n in range(1, 7)], [-3, -2, -1, 0, 1, 2])
        self.assertEqual([scoring.golf_points(play) for play in (UNSOLVED, DNF)], [3, 3])

    def test_the_wrong_start_word_counts_as_not_finished(self):
        result = score(1, {"ann": solved(2, 1000, wrong_start=True), "bo": solved(5, 9000)}, mfc=-1)
        ann, bo = result.scores["ann"], result.scores["bo"]
        self.assertEqual((ann.golf, ann.skins, ann.speedle, ann.mfc), (3, 0, 0, 0))
        self.assertEqual((bo.golf, bo.skins, bo.speedle, bo.mfc), (1, -2, -1, -1))
        self.assertEqual(result.winner, "bo")

    def test_a_wrong_start_word_can_not_be_a_hole_in_one(self):
        self.assertEqual(score(1, {"ann": solved(1, wrong_start=True), "bo": solved(4)}).aces, ())


class SkinsTests(unittest.TestCase):
    def test_the_only_player_with_the_fewest_guesses_takes_the_pot_and_it_resets(self):
        result = score(2, {"ann": solved(3), "bo": solved(4)}, skins=-4)
        self.assertEqual((result.scores["ann"].skins, result.scores["bo"].skins, result.next_skins), (-4, 0, -2))

    def test_ties_and_unsolved_holes_grow_the_pot_by_one(self):
        self.assertEqual(score(2, {"ann": solved(3), "bo": solved(3), "cy": solved(4)}).next_skins, -3)
        self.assertEqual(score(2, {"ann": UNSOLVED, "bo": DNF}, skins=-3).next_skins, -4)


class SpeedleTests(unittest.TestCase):
    def test_odd_holes_then_every_hole_from_sixteen(self):
        self.assertEqual([n for n in range(1, 21) if scoring.speedle_eligible(n)],
                         [1, 3, 5, 7, 9, 11, 13, 15, 16, 17, 18, 19, 20])

    def test_the_fastest_solve_wins_even_with_more_guesses(self):
        scores = score(1, {"ann": solved(2, 9000), "bo": solved(6, 5000), "cy": UNSOLVED}).scores
        self.assertEqual([scores[p].speedle for p in ("ann", "bo", "cy")], [0, -1, 0])
        self.assertEqual(scores["ann"].skins, -2)

    def test_tied_times_each_win_and_nobody_wins_without_a_solve(self):
        scores = score(1, {"ann": solved(2, 5000), "bo": solved(3, 5000), "cy": solved(3, 5001)}).scores
        self.assertEqual([scores[p].speedle for p in ("ann", "bo", "cy")], [-1, -1, 0])
        self.assertEqual(score(1, {"ann": UNSOLVED, "bo": DNF}).scores["ann"].speedle, 0)

    def test_even_holes_have_no_speedle_point(self):
        self.assertEqual(score(2, {"ann": solved(2)}).scores["ann"].speedle, 0)


class FollowingCluesTests(unittest.TestCase):
    def follows(self, answer, *words):
        *earlier, last = words
        return scoring.follows_clues([(word, score_guess(word, answer)) for word in earlier], last)

    def test_greens_stay_yellows_move_and_greys_are_dropped(self):
        self.assertTrue(self.follows("crane", "crate", "crane"))
        self.assertFalse(self.follows("crane", "crate", "prank"))  # green C moved
        self.assertFalse(self.follows("crane", "react", "roast"))  # yellow R in the same place
        self.assertFalse(self.follows("crane", "about", "ghost"))  # yellow A dropped
        self.assertFalse(self.follows("crane", "about", "beach"))  # grey B used again

    def test_a_grey_duplicate_caps_how_many_copies_can_be_used(self):
        self.assertEqual(score_guess("eerie", "crane"), "aapac")
        self.assertFalse(self.follows("crane", "eerie", "crepe"))
        self.assertTrue(self.follows("crane", "eerie", "crane"))

    def test_two_credited_copies_must_both_be_used(self):
        self.assertEqual(score_guess("geese", "steel"), "apcpa")
        self.assertFalse(self.follows("steel", "geese", "shelf"))
        self.assertTrue(self.follows("steel", "geese", "steel"))

    def test_clues_from_every_earlier_guess_count(self):
        guesses = [(word, score_guess(word, "crane")) for word in ("about", "ghost", "crane")]
        self.assertFalse(scoring.followed_clues(guesses))
        self.assertTrue(scoring.followed_clues([guesses[0], guesses[2]]))
        self.assertTrue(scoring.followed_clues(guesses[:1]))


class MayFollowCluesTests(unittest.TestCase):
    def test_the_value_depends_on_the_day_the_phase_and_any_carry(self):
        self.assertEqual(scoring.mfc_value(4, False, 0), 0)
        self.assertEqual(scoring.mfc_value(4, True, 0), -1)
        self.assertEqual(scoring.mfc_value(16, False, 0), -1)
        self.assertEqual(scoring.mfc_value(4, False, -2), -2)  # a carry applies on an ordinary weekday
        self.assertEqual(scoring.mfc_value(4, True, -2), -2)

    def test_everyone_who_follows_clues_earns_it_win_or_lose(self):
        result = score(2, {"ann": broke_clues(3), "bo": solved(4), "cy": UNSOLVED, "di": DNF}, mfc=-1)
        self.assertEqual([result.scores[p].mfc for p in ("ann", "bo", "cy", "di")], [0, -1, -1, 0])
        self.assertEqual(result.scores["ann"].skins, -2)
        self.assertEqual(result.next_mfc_carry, 0)

    def test_it_carries_and_grows_while_everyone_ties_and_follows(self):
        tied = {"ann": solved(4), "bo": solved(4)}
        first = score(2, tied, mfc=-1)
        self.assertEqual(([s.mfc for s in first.scores.values()], first.next_mfc_carry), ([0, 0], -2))
        self.assertEqual(score(2, tied, mfc=-2).next_mfc_carry, -3)
        paid = score(2, {"ann": solved(3), "bo": solved(4)}, mfc=-3)
        self.assertEqual(([s.mfc for s in paid.scores.values()], paid.next_mfc_carry), ([-3, -3], 0))

    def test_a_tie_where_someone_broke_the_clues_pays_out_instead_of_carrying(self):
        result = score(2, {"ann": solved(4), "bo": broke_clues(4)}, mfc=-1)
        self.assertEqual(([s.mfc for s in result.scores.values()], result.next_mfc_carry), ([-1, 0], 0))

    def test_an_ordinary_hole_never_starts_a_carry(self):
        self.assertEqual(score(2, {"ann": solved(4), "bo": solved(4)}, mfc=0).next_mfc_carry, 0)

    def test_in_the_final_phase_breaking_clues_only_loses_the_bonus(self):
        ann = score(16, {"ann": broke_clues(3, 1000), "bo": solved(4)}, mfc=-1).scores["ann"]
        self.assertEqual((ann.golf, ann.skins, ann.speedle, ann.mfc), (-1, -2, -1, 0))


class HailMaryTests(unittest.TestCase):
    def test_it_is_offered_on_eighteen_and_each_later_phases_last_hole(self):
        self.assertEqual([n for n in range(1, 28) if scoring.hail_mary_eligible(n)], [18, 21, 24, 27])

    def test_repeated_letters_set_the_multiplier(self):
        expected = {"crane": 1, "apple": 2, "eerie": 3, "sassy": 3, "queue": 3, "mamma": 4, "aaaaz": 4, "aaaaa": 4}
        self.assertEqual({word: scoring.hail_mary_multiplier(word) for word in expected}, expected)
        self.assertEqual(scoring.hail_mary_multiplier("MAMMA"), 4)

    def test_it_multiplies_the_carried_skins_for_the_winner_only(self):
        plays = {"ann": solved(3, words=["apple", "crane", "crane"]), "bo": solved(4, words=["mamma"] + ["crane"] * 3)}
        scores = score(18, plays, skins=-3).scores
        self.assertEqual((scores["ann"].skins, scores["bo"].skins), (-6, 0))
        self.assertEqual(score(17, plays, skins=-3).scores["ann"].skins, -3)


class RoundAndSeriesTests(unittest.TestCase):
    def after(self, number, totals, winner=None, wins=None, aces=(), **extra):
        result = HoleResult({}, winner, aces, -2, 0)
        outcome = scoring.after_hole(number, result, totals, wins or {}, **extra)
        return outcome.kind, outcome.player, outcome.must_win_last

    def test_a_round_ends_at_eighteen_with_one_leader_even_if_they_lost_the_hole(self):
        self.assertEqual(self.after(17, {"ann": -9, "bo": 0}, "ann"), ("CONTINUE", None, False))
        self.assertEqual(self.after(18, {"ann": -9, "bo": 0}, "bo"), ("ROUND_WON", "ann", False))

    def test_a_shared_lead_plays_on(self):
        self.assertEqual(self.after(18, {"ann": -9, "bo": -9}, "bo"), ("CONTINUE", None, False))
        self.assertEqual(self.after(19, {"ann": -9, "bo": -10}, "bo"), ("ROUND_WON", "bo", False))

    def test_a_round_only_ends_on_a_hole_somebody_wins(self):
        self.assertEqual(self.after(18, {"ann": -9, "bo": 0}, None), ("CONTINUE", None, False))
        self.assertEqual(self.after(19, {"ann": -9, "bo": 0}, None), ("CONTINUE", None, False))
        self.assertEqual(self.after(20, {"ann": -9, "bo": -3}, "bo"), ("ROUND_WON", "ann", False))

    def test_the_series_needs_the_last_hole_too(self):
        wins = {"ann": 2, "bo": 1}
        self.assertEqual(self.after(18, {"ann": -9, "bo": 0}, "ann", wins), ("SERIES_WON", "ann", False))
        self.assertEqual(self.after(18, {"ann": -9, "bo": 0}, "bo", wins), ("CONTINUE", None, True))
        self.assertEqual(self.after(18, {"ann": -9, "bo": 0}, None, wins), ("CONTINUE", None, True))

    def test_once_extended_an_overtaking_player_must_win_their_last_hole(self):
        wins, extra = {"ann": 2, "bo": 1}, {"must_win_last": True}
        self.assertEqual(self.after(19, {"ann": -9, "bo": -10}, None, wins, **extra), ("CONTINUE", None, True))
        self.assertEqual(self.after(19, {"ann": -9, "bo": -10}, "bo", wins, **extra), ("ROUND_WON", "bo", False))
        self.assertEqual(self.after(19, {"ann": -9, "bo": -9}, "bo", wins, **extra), ("CONTINUE", None, True))

    def test_a_hole_in_one_wins_the_series_from_anywhere(self):
        self.assertEqual(self.after(2, {"ann": 9, "bo": -9}, "ann", aces=("ann",))[:2], ("SERIES_WON", "ann"))
        tied = scoring.after_hole(2, HoleResult({}, None, ("ann", "bo"), -2, 0), {}, {})
        self.assertEqual((tied.kind, tied.players), ("TIEBREAK", ("ann", "bo")))


class DateTests(unittest.TestCase):
    def test_the_date_uses_the_league_timezone_through_daylight_saving(self):
        moment = datetime(2026, 4, 5, 14, 30, tzinfo=timezone.utc)
        self.assertEqual(scoring.league_play_date(moment, "Australia/Sydney"), date(2026, 4, 6))
        self.assertEqual(scoring.league_play_date(moment, "UTC"), date(2026, 4, 5))
        with self.assertRaises(ValueError):
            scoring.league_play_date(datetime(2026, 4, 5, 12, 0), "UTC")

    def test_weekends_and_the_chosen_calendars_holidays_count(self):
        special = holiday_calendars.is_weekend_or_public_holiday
        self.assertTrue(special(date(2026, 11, 28), "AU-NSW"))  # Saturday
        self.assertFalse(special(date(2026, 11, 27), "AU-NSW"))
        self.assertTrue(special(date(2026, 12, 25), "AU-NSW"))
        # Melbourne Cup day is a holiday in Victoria only, and Thanksgiving only in the US.
        self.assertTrue(special(date(2026, 11, 3), "AU-VIC"))
        self.assertFalse(special(date(2026, 11, 3), "AU-NSW"))
        self.assertTrue(special(date(2026, 11, 26), "US"))

    def test_every_listed_calendar_loads(self):
        for code in holiday_calendars.CALENDARS:
            self.assertIsNotNone(holiday_calendars.holiday_name(date(2026, 12, 25), code), code)


if __name__ == "__main__":
    unittest.main()
