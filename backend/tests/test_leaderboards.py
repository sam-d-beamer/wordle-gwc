import unittest
from datetime import date
from unittest.mock import patch

from database import get_connection
from leaderboards import player_row, ranked
from support import APP_ORIGIN, AccountTestCase

ORIGIN = {"Origin": APP_ORIGIN}
DAY = date(1991, 1, 1)


class LeaderboardTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        self.addCleanup(self.delete_test_puzzle)
        for target, value in (("daily.today", DAY), ("games.choose_answer", "crane"), ("league_play.choose_answer", "crane")):
            patcher = patch(target, return_value=value)
            patcher.start()
            self.addCleanup(patcher.stop)
        fetch = patch("daily.fetch_nyt_puzzle", return_value=("crane", None))
        fetch.start()
        self.addCleanup(fetch.stop)

    def delete_test_puzzle(self):
        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute("SELECT game_id FROM dbo.daily_games WHERE puzzle_date = ?", (DAY,))
            game_ids = [str(row[0]) for row in cursor.fetchall()]
            cursor.execute("DELETE FROM dbo.daily_games WHERE puzzle_date = ?", (DAY,))
            for game_id in game_ids:
                cursor.execute("DELETE FROM dbo.games WHERE id = ?", (game_id,))
            cursor.execute("DELETE FROM dbo.daily_puzzles WHERE puzzle_date = ?", (DAY,))

    def solo(self, client, words):
        game = client.post("/games", headers=ORIGIN).json()["game"]
        for number, word in enumerate(words, start=1):
            client.post(f"/games/{game['id']}/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN)

    def daily(self, client, words):
        client.post("/daily", headers=ORIGIN)
        for number, word in enumerate(words, start=1):
            client.post(f"/daily/{DAY.isoformat()}/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN)

    def mine(self, board, client):
        me = client.get("/auth/me").json()["user"]["id"]
        return next(row for row in board["players"] if row["player_id"] == me)

    def test_leaderboards_require_sign_in(self):
        self.assertEqual(self.client.get("/leaderboards/overall").status_code, 401)

    def test_overall_counts_server_scored_holes_and_ranks_lowest_points_first(self):
        ada = self.new_player_client("Ada")
        bob = self.new_player_client("Bob")
        self.solo(ada, ["about", "crane"])                                          # -2
        self.daily(ada, ["about", "above", "actor", "adapt", "admit", "adopt"])     # +3
        ada.post("/games/practice", json={"client_ref": "c0ffee00-0000-0000-0000-000000000001", "answer": "apple",
                                          "guesses": ["apple"]}, headers=ORIGIN)     # not counted
        self.solo(bob, ["about", "above", "crane"])                                 # -1

        board = ada.get("/leaderboards/overall").json()
        mine = self.mine(board, ada)
        theirs = self.mine(board, bob)

        self.assertEqual((mine["holes"], mine["solved"], mine["points"], mine["average"], mine["best_points"]), (2, 1, 1, 0.5, -2))
        self.assertGreaterEqual(mine["fastest_solve_ms"], 0)
        self.assertTrue(mine["is_you"])
        self.assertFalse(theirs["is_you"])
        order = [row["player_id"] for row in board["players"]]
        self.assertLess(order.index(theirs["player_id"]), order.index(mine["player_id"]))
        self.assertEqual(board["counted_modes"], ["daily", "solo", "league"])

    def test_overall_shows_todays_daily_finishers_by_guesses_then_time(self):
        ada = self.new_player_client("Ada")
        bob = self.new_player_client("Bob")
        cat = self.new_player_client("Cat")
        self.daily(ada, ["about", "above", "crane"])
        self.daily(bob, ["crane"])
        self.daily(cat, ["about"])                                                  # still playing: hidden

        today = cat.get("/leaderboards/overall").json()["today"]

        self.assertEqual(today["date"], "1991-01-01")
        self.assertEqual([(row["display_name"], row["attempts"]) for row in today["results"]], [("Bob", 1), ("Ada", 3)])
        self.assertNotIn("answer", today["results"][0])

    def test_a_league_board_is_for_members_and_counts_only_that_leagues_holes(self):
        owner = self.new_player_client("Owner")
        member = self.new_player_client("Member")
        outsider = self.new_player_client("Outsider")
        league = owner.post("/leagues", json={"name": "Board League"}, headers=ORIGIN).json()["league"]
        member.post("/leagues/join", json={"code": league["join_code"]}, headers=ORIGIN)
        base = f"/leagues/{league['id']}"
        owner.post(f"{base}/holes", headers=ORIGIN)
        owner.post(f"{base}/holes/1/common-word", json={"word": "about"}, headers=ORIGIN)
        for number, word in enumerate(["about", "crane"], start=1):
            owner.post(f"{base}/holes/1/guesses", json={"word": word, "guess_number": number}, headers=ORIGIN)
        self.solo(member, ["crane"])                                                # solo: not in the league board

        board = member.get(f"/leaderboards/leagues/{league['id']}").json()

        self.assertEqual(board["league"]["name"], "Board League")
        self.assertEqual([(row["display_name"], row["holes"], row["points"]) for row in board["players"]],
                         [("Owner", 1, -2), ("Member", 0, None)])
        self.assertEqual(outsider.get(f"/leaderboards/leagues/{league['id']}").status_code, 404)


class RankingTests(unittest.TestCase):
    def test_lowest_points_first_and_players_without_holes_last(self):
        rows = [
            player_row("b", "Bo", 0, 0, 0, None, None, "x"),
            player_row("c", "Cy", 4, 2, 3, -1, 9000, "x"),
            player_row("a", "Al", 3, 3, -4, -2, 5000, "a"),
        ]

        result = ranked(rows)

        self.assertEqual([row["display_name"] for row in result], ["Al", "Cy", "Bo"])
        self.assertEqual((result[0]["average"], result[0]["is_you"]), (-1.33, True))
        self.assertEqual((result[2]["points"], result[2]["average"]), (None, None))


if __name__ == "__main__":
    unittest.main()
