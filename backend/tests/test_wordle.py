import random
import unittest

import wordle


class ScoreGuessTests(unittest.TestCase):
    def test_exact_match(self):
        self.assertEqual(wordle.score_guess("crane", "crane"), "ccccc")

    def test_repeated_guess_letter_is_only_credited_as_often_as_the_answer_has_it(self):
        # APPLE has one L: the first L is present, the second gets nothing.
        self.assertEqual(wordle.score_guess("allee", "apple"), "cpaac")

    def test_exact_matches_claim_letters_before_partial_matches(self):
        # THERE has one trailing E that matches exactly, so the first E is still present but the second is not.
        self.assertEqual(wordle.score_guess("eerie", "there"), "papac")
        self.assertEqual(wordle.score_guess("sassy", "glass"), "ppaca")

    def test_absent_letters(self):
        self.assertEqual(wordle.score_guess("zzzzz", "apple"), "aaaaa")


class HolePointsTests(unittest.TestCase):
    def test_golf_points_by_attempts(self):
        self.assertEqual([wordle.hole_points(True, n) for n in range(1, 7)], [-3, -2, -1, 0, 1, 2])

    def test_unsolved_hole_scores_three(self):
        self.assertEqual(wordle.hole_points(False, 6), 3)


class VocabularyTests(unittest.TestCase):
    def test_every_answer_is_a_valid_unique_five_letter_guess(self):
        self.assertEqual(len(wordle.ANSWERS), len(set(wordle.ANSWERS)))
        self.assertGreater(len(wordle.ANSWERS), 500)
        for answer in wordle.ANSWERS:
            self.assertTrue(wordle.is_valid_guess(answer), answer)

    def test_guess_validation(self):
        self.assertTrue(wordle.is_valid_guess("crane"))
        for word in ("", "cran", "cranes", "CRANE", "cr4ne", "zzzzz"):
            self.assertFalse(wordle.is_valid_guess(word), word)

    def test_choose_answer_avoids_recent_answers_until_none_are_left(self):
        recent = set(wordle.ANSWERS[:-1])
        self.assertEqual(wordle.choose_answer(recent, random.Random(1)), wordle.ANSWERS[-1])
        self.assertIn(wordle.choose_answer(set(wordle.ANSWERS)), wordle.ANSWERS)


if __name__ == "__main__":
    unittest.main()
