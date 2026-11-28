import unittest

import league_scoring as scoring
from league_standings import build_standings, hole_outcome, resolve_outcome, tied_leaders

MEMBERS = [{"id": "ann", "name": "Ann"}, {"id": "bo", "name": "Bo"}, {"id": "cy", "name": "Cy"}]


def solved(attempts):
    return {"status": "solved", "attempts": attempts, "points": attempts - 4}


def missed(status="unsolved", attempts=6):
    return {"status": status, "attempts": attempts, "points": 3}


def hole(number, entries, status="closed", outcome=None, player=None, weekend=False):
    return {"number": number, "status": status, "entries": entries, "outcome_kind": outcome,
            "outcome_player_id": player, "weekend_or_holiday": weekend}


class OutcomeTests(unittest.TestCase):
    def test_the_fewest_guesses_wins_outright(self):
        entries = {"ann": solved(3), "bo": solved(4), "cy": missed()}
        self.assertEqual(resolve_outcome(entries), scoring.winner("ann"))

    def test_equal_best_attempts_need_a_league_decision(self):
        entries = {"ann": solved(3), "bo": solved(3), "cy": solved(5)}
        self.assertEqual(resolve_outcome(entries), scoring.PENDING)
        self.assertEqual(tied_leaders(entries), ["ann", "bo"])

    def test_nobody_solving_is_a_tie_and_unsolved_players_never_lead(self):
        self.assertEqual(resolve_outcome({"ann": missed(), "bo": missed("dnf", 2)}), scoring.TIE)
        self.assertEqual(tied_leaders({"ann": missed()}), [])

    def test_a_hole_outcome_is_pending_until_it_is_closed_and_decided(self):
        self.assertEqual(hole_outcome(hole(1, {}, status="open")), scoring.PENDING)
        self.assertEqual(hole_outcome(hole(1, {}, outcome="TIE")), scoring.TIE)
        self.assertEqual(hole_outcome(hole(1, {}, outcome="WINNER", player="bo")), scoring.winner("bo"))
        self.assertEqual(hole_outcome(hole(1, {}, outcome="PENDING")), scoring.PENDING)


class StandingsTests(unittest.TestCase):
    def test_golf_and_skins_are_added_and_ties_carry_the_jackpot(self):
        holes = [
            hole(1, {"ann": solved(4), "bo": solved(4), "cy": solved(5)}, outcome="TIE"),
            hole(2, {"ann": solved(3), "bo": solved(5), "cy": solved(6)}, outcome="WINNER", player="ann"),
            hole(3, {"ann": solved(4), "bo": solved(2), "cy": missed()}, outcome="WINNER", player="bo"),
        ]

        result = build_standings(holes, MEMBERS)

        self.assertEqual([row["skins_value"] for row in result["holes"]], [-2, -3, -2])
        self.assertEqual([row["skins_winner_id"] for row in result["holes"]], [None, "ann", "bo"])
        totals = {row["player_id"]: (row["golf"], row["skins"], row["total"]) for row in result["standings"]}
        self.assertEqual(totals["ann"], (0 + -1 + 0, -3, -4))
        self.assertEqual(totals["bo"], (0 + 1 + -2, -2, -3))
        self.assertEqual(totals["cy"], (1 + 2 + 3, 0, 6))
        self.assertEqual([row["player_id"] for row in result["standings"]], ["ann", "bo", "cy"])
        self.assertEqual(result["leaders"], ["ann"])
        self.assertFalse(result["provisional"])
        self.assertEqual(result["next_skins_value"], -2)

    def test_components_are_independent_and_undecided_bonuses_are_never_zero(self):
        result = build_standings([hole(1, {"ann": solved(3)}, outcome="WINNER", player="ann")], MEMBERS[:1])

        row = result["holes"][0]["players"]["ann"]
        self.assertEqual((row["golf"], row["skins"]), (-1, -2))
        self.assertIsNone(row["speedle"])
        self.assertIsNone(row["mfc"])
        self.assertEqual(result["standings"][0]["total"], -3)
        self.assertEqual(result["undecided_components"], ["speedle", "mfc"])

    def test_a_pending_hole_counts_golf_but_holds_back_skins_and_later_jackpots(self):
        holes = [
            hole(1, {"ann": solved(3), "bo": solved(3)}, outcome="PENDING"),
            hole(2, {"ann": solved(2), "bo": solved(4)}, outcome="WINNER", player="ann"),
        ]

        result = build_standings(holes, MEMBERS[:2])

        self.assertTrue(result["provisional"])
        self.assertTrue(result["holes"][0]["needs_decision"])
        self.assertEqual([row["skins_value"] for row in result["holes"]], [-2, None])
        self.assertTrue(all(row["provisional"] for row in result["holes"]))
        ann = next(row for row in result["standings"] if row["player_id"] == "ann")
        self.assertEqual((ann["golf"], ann["skins"]), (-1 + -2, 0))
        self.assertIsNone(result["next_skins_value"])

    def test_adjudicating_the_pending_hole_recalculates_downstream_jackpots(self):
        entries1 = {"ann": solved(3), "bo": solved(3)}
        entries2 = {"ann": solved(2), "bo": solved(4)}
        pending = build_standings([hole(1, entries1, outcome="PENDING"), hole(2, entries2, outcome="WINNER", player="ann")], MEMBERS[:2])
        tied = build_standings([hole(1, entries1, outcome="TIE"), hole(2, entries2, outcome="WINNER", player="ann")], MEMBERS[:2])
        decided = build_standings([hole(1, entries1, outcome="WINNER", player="bo"), hole(2, entries2, outcome="WINNER", player="ann")], MEMBERS[:2])

        self.assertEqual([row["skins_value"] for row in tied["holes"]], [-2, -3])
        self.assertEqual([row["skins_value"] for row in decided["holes"]], [-2, -2])
        self.assertFalse(tied["provisional"] or decided["provisional"])
        self.assertTrue(pending["provisional"])

    def test_an_open_hole_is_provisional_and_scores_nothing_yet(self):
        result = build_standings([hole(1, {"ann": {"status": "in_progress", "attempts": 2, "points": None}}, status="open")], MEMBERS[:1])

        self.assertTrue(result["provisional"])
        self.assertEqual(result["standings"][0]["total"], 0)
        self.assertEqual(result["standings"][0]["holes"], 0)
        self.assertEqual(result["leaders"], [])
        self.assertIsNone(result["holes"][0]["players"]["ann"]["golf"])

    def test_extra_holes_after_eighteen_carry_the_eligibility_flags(self):
        result = build_standings([hole(18, {}, status="open"), hole(19, {}, status="open", weekend=True), hole(21, {}, status="open")], MEMBERS)

        flags = {row["number"]: (row["speedle_eligible"], row["mfc_eligible"], row["hmo_eligible"]) for row in result["holes"]}
        self.assertEqual(flags, {18: (True, True, True), 19: (True, True, False), 21: (True, True, True)})

    def test_players_who_left_keep_their_hole_history_but_have_no_standing(self):
        result = build_standings([hole(1, {"ann": solved(3), "gone": solved(2)}, outcome="WINNER", player="gone")], MEMBERS[:1])

        self.assertEqual([row["player_id"] for row in result["standings"]], ["ann"])
        self.assertNotIn("gone", result["holes"][0]["players"])
        self.assertEqual(result["standings"][0]["skins"], 0)

    def test_ties_on_total_are_listed_together_as_leaders(self):
        holes = [hole(1, {"ann": solved(4), "bo": solved(4)}, outcome="TIE")]

        result = build_standings(holes, MEMBERS[:2])

        self.assertEqual(result["leaders"], ["ann", "bo"])


if __name__ == "__main__":
    unittest.main()
