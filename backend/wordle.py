"""Wordle rules shared by the solo game and, later, league play. No database or HTTP code lives here."""

import random
import re
from collections import Counter
from pathlib import Path

WORD_LENGTH = 5
MAX_GUESSES = 6
WORD_PATTERN = re.compile(r"[a-z]{5}")
DATA = Path(__file__).resolve().parent / "data"


def load_words(name):
    lines = (DATA / name).read_text(encoding="utf-8").splitlines()
    return frozenset(word for word in (line.strip().lower() for line in lines) if WORD_PATTERN.fullmatch(word))


# ENABLE1 (public domain) decides which guesses are valid; answers are a curated list of common words.
ALLOWED_WORDS = load_words("allowed_words.txt")
ANSWERS = tuple(sorted(load_words("answers.txt")))


def is_valid_guess(word):
    return bool(WORD_PATTERN.fullmatch(word)) and word in ALLOWED_WORDS


def score_guess(guess, answer):
    """Return one letter per position: c (correct), p (present elsewhere) or a (absent)."""
    feedback = ["a"] * WORD_LENGTH
    remaining = Counter()

    # Exact matches claim their letters first so repeated letters are never over-credited.
    for index, letter in enumerate(guess):
        if letter == answer[index]:
            feedback[index] = "c"
        else:
            remaining[answer[index]] += 1

    for index, letter in enumerate(guess):
        if feedback[index] == "c":
            continue
        if remaining[letter] > 0:
            feedback[index] = "p"
            remaining[letter] -= 1

    return "".join(feedback)


def hole_points(solved, attempts):
    """Golf points for a finished hole: attempts minus par (4) when solved, +3 otherwise."""
    return attempts - 4 if solved else 3


def choose_answer(recent_answers=(), rng=random):
    recent = set(recent_answers)
    choices = [answer for answer in ANSWERS if answer not in recent] or list(ANSWERS)
    return rng.choice(choices)
