import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, scalar

ORIGIN = {"Origin": APP_ORIGIN}


class LeaguePlayTests(AccountTestCase):
    def setUp(self):
        super().setUp()
        answer = patch("league_play.choose_answer", return_value="crane")
        answer.start()
        self.addCleanup(answer.stop)
        self.owner = self.new_player_client("Owner")
        self.guest = self.new_player_client("Guest")
        self.league = self.owner.post("/leagues", json={"name": "Sunday Golf"}, headers=ORIGIN).json()["league"]
        self.base = f"/leagues/{self.league['id']}"
        self.guest.post("/leagues/join", json={"code": self.league["join_code"]}, headers=ORIGIN)

    def open_hole(self, client=None):
        return (client or self.owner).post(f"{self.base}/holes", headers=ORIGIN)

    def common_word(self, number, word="about", client=None):
        return (client or self.owner).post(f"{self.base}/holes/{number}/common-word", json={"word": word}, headers=ORIGIN)

    def guess(self, client, number, word, guess_number):
        return client.post(
            f"{self.base}/holes/{number}/guesses", json={"word": word, "guess_number": guess_number}, headers=ORIGIN
        )

    def play(self, client, number, words):
        response = None
        for index, word in enumerate(words, start=1):
            response = self.guess(client, number, word, index)
            self.assertEqual(response.status_code, 200, (word, response.text))
        return response.json()["hole"]

    def start_hole_one(self):
        self.assertEqual(self.open_hole().status_code, 201)
        self.assertEqual(self.common_word(1).status_code, 200)

    def standings(self, client=None):
        return (client or self.owner).get(f"{self.base}/standings").json()

    def points(self, standings):
        return {row["display_name"]: (row["golf"], row["skins"], row["total"]) for row in standings["standings"]}

    def test_only_members_can_use_league_holes_and_only_owners_can_open_them(self):
        outsider = self.new_player_client("Outsider")
        self.open_hole()

        self.assertEqual(self.client.get(f"{self.base}/holes").status_code, 401)
        for path in ("/holes", "/holes/1", "/standings"):
            self.assertEqual(outsider.get(self.base + path).status_code, 404, path)
        self.assertEqual(self.guess(outsider, 1, "about", 1).status_code, 404)
        self.assertEqual(self.open_hole(self.guest).status_code, 403)
        self.assertEqual(self.owner.post(f"{self.base}/holes").status_code, 403)
        self.assertEqual(self.owner.post(f"{self.base}/holes", headers={"Origin": "https://evil.example"}).status_code, 403)

    def test_opening_a_hole_sets_the_phase_rule_and_selector_and_hides_the_answer(self):
        response = self.open_hole()
        hole = response.json()["hole"]

        self.assertEqual(response.status_code, 201)
        self.assertEqual((hole["number"], hole["phase"], hole["phase_slot"]), (1, 1, 1))
        self.assertEqual(hole["starting_word_rule"], "PICK_COMMON")
        self.assertEqual(hole["selector"]["display_name"], "Owner")
        self.assertTrue(hole["waiting_for_common_word"])
        self.assertTrue(hole["speedle_eligible"])
        self.assertFalse(hole["hmo_eligible"])
        self.assertIsNone(hole["answer"])
        self.assertNotIn("crane", self.guest.get(f"{self.base}/holes/1").text)
        self.assertEqual(self.open_hole().status_code, 409)
        listing = self.owner.get(f"{self.base}/holes").json()
        self.assertEqual((listing["current_hole"], listing["can_open"]), (1, False))
        self.assertEqual(self.guest.get(f"{self.base}/holes").json()["can_open"], False)

    def test_guessing_waits_for_the_selector_and_the_first_guess_must_be_the_common_word(self):
        self.open_hole()

        self.assertEqual(self.guess(self.guest, 1, "about", 1).status_code, 409)
        self.assertEqual(self.common_word(1, client=self.guest).status_code, 403)
        self.assertEqual(self.common_word(1, "zzzzz").status_code, 422)
        self.assertEqual(self.common_word(1, "about").status_code, 200)
        self.assertEqual(self.common_word(1, "above").status_code, 409)

        self.assertEqual(self.guess(self.guest, 1, "above", 1).status_code, 422)
        first = self.guess(self.guest, 1, "about", 1)
        self.assertEqual(first.status_code, 200)
        self.assertEqual(first.json()["hole"]["common_word"], "about")
        self.assertEqual(self.guess(self.guest, 1, "above", 2).status_code, 200)

    def test_a_hole_scores_golf_and_skins_and_closes_when_everyone_finishes(self):
        self.start_hole_one()

        guest = self.play(self.guest, 1, ["about", "crane"])
        self.assertEqual(guest["status"], "open")
        self.assertEqual(guest["you"]["status"], "solved")
        self.assertEqual(guest["you"]["points"], -2)
        self.assertIsNone(guest["answer"])
        self.assertNotIn("attempts", next(player for player in guest["players"] if not player["is_you"]))

        owner = self.play(self.owner, 1, ["about", "above", "crane"])

        self.assertEqual(owner["status"], "closed")
        self.assertEqual(owner["answer"], "crane")
        self.assertEqual(owner["outcome"], {"kind": "WINNER", "player_id": self.owner_id_of(owner, "Guest"), "source": "rule"})
        result = self.standings()
        self.assertEqual(self.points(result), {"Guest": (-2, -2, -4), "Owner": (-1, 0, -1)})
        self.assertEqual(result["leaders"], [self.owner_id_of(owner, "Guest")])
        self.assertFalse(result["provisional"])
        self.assertEqual(self.guess(self.owner, 1, "about", 4).status_code, 409)

    def owner_id_of(self, hole, name):
        return next(player["id"] for player in hole["players"] if player["display_name"] == name)

    def test_level_finishes_wait_for_the_owner_who_decides_and_it_is_audited(self):
        self.start_hole_one()
        self.play(self.guest, 1, ["about", "above", "crane"])
        hole = self.play(self.owner, 1, ["about", "actor", "crane"])
        guest_id = self.owner_id_of(hole, "Guest")

        self.assertTrue(hole["needs_decision"])
        self.assertEqual(hole["outcome"]["kind"], "PENDING")
        self.assertEqual(sorted(hole["tied_player_ids"]), sorted([guest_id, self.owner_id_of(hole, "Owner")]))
        pending = self.standings()
        self.assertTrue(pending["provisional"])
        self.assertEqual(self.points(pending), {"Guest": (-1, 0, -1), "Owner": (-1, 0, -1)})
        self.assertEqual(pending["next_skins_value"], None)

        adjudicate = lambda client, body: client.post(f"{self.base}/holes/1/adjudicate", json=body, headers=ORIGIN)
        self.assertEqual(adjudicate(self.guest, {"outcome": "TIE"}).status_code, 403)
        self.assertEqual(adjudicate(self.owner, {"outcome": "WINNER"}).status_code, 422)
        self.assertEqual(adjudicate(self.owner, {"outcome": "WINNER", "player_id": "00000000-0000-0000-0000-000000000000"}).status_code, 422)
        self.assertEqual(adjudicate(self.owner, {"outcome": "TIE", "player_id": guest_id}).status_code, 422)
        decided = adjudicate(self.owner, {"outcome": "WINNER", "player_id": guest_id, "note": "Guest was faster"})

        self.assertEqual(decided.status_code, 200)
        view = decided.json()["hole"]
        self.assertEqual(view["outcome"], {"kind": "WINNER", "player_id": guest_id, "source": "adjudication"})
        self.assertEqual(view["decision"]["note"], "Guest was faster")
        self.assertEqual(self.points(self.standings()), {"Guest": (-1, -2, -3), "Owner": (-1, 0, -1)})
        self.assertFalse(self.standings()["provisional"])
        self.assertEqual(adjudicate(self.owner, {"outcome": "TIE"}).status_code, 409)
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.league_hole_adjudications WHERE hole_id = ?", view["id"]), 1)

    def test_closing_early_marks_unfinished_players_did_not_finish_and_reveals_the_answer(self):
        self.start_hole_one()
        self.play(self.owner, 1, ["about", "crane"])

        self.assertEqual(self.owner.post(f"{self.base}/holes/1/close").status_code, 403)
        self.assertEqual(self.guest.post(f"{self.base}/holes/1/close", headers=ORIGIN).status_code, 403)
        closed = self.owner.post(f"{self.base}/holes/1/close", headers=ORIGIN).json()["hole"]

        self.assertEqual(closed["status"], "closed")
        self.assertEqual(closed["answer"], "crane")
        guest = next(player for player in closed["players"] if player["display_name"] == "Guest")
        self.assertEqual((guest["status"], guest["points"]), ("dnf", 3))
        self.assertEqual(self.points(self.standings()), {"Guest": (3, 0, 3), "Owner": (-2, -2, -4)})
        self.assertEqual(self.guess(self.guest, 1, "about", 1).status_code, 409)
        self.assertEqual(self.owner.post(f"{self.base}/holes/1/close", headers=ORIGIN).status_code, 409)

    def test_ties_carry_the_skins_jackpot_into_the_next_hole_and_phases_rotate(self):
        self.start_hole_one()
        self.owner.post(f"{self.base}/holes/1/close", headers=ORIGIN)  # nobody finished: no outright winner
        second = self.open_hole().json()["hole"]
        self.assertEqual((second["number"], second["starting_word_rule"]), (2, "LAST_WORD_FIRST"))
        self.assertIn("isn't enforced", second["rule_note"])
        self.play(self.guest, 2, ["about", "crane"])
        self.play(self.owner, 2, ["above", "actor", "adapt", "admit", "adopt", "adult"])

        result = self.standings()
        self.assertEqual([row["skins_value"] for row in result["holes"]], [-2, -3])
        self.assertEqual(self.points(result)["Guest"], (3 + -2, -3, -2))

        third = self.open_hole().json()["hole"]
        self.assertEqual((third["number"], third["starting_word_rule"], third["common_word"]), (3, "PICK_OWN", None))
        self.assertFalse(third["waiting_for_common_word"])
        self.play(self.guest, 3, ["crane"])
        self.owner.post(f"{self.base}/holes/3/close", headers=ORIGIN)
        fourth = self.open_hole().json()["hole"]
        self.assertEqual((fourth["number"], fourth["starting_word_rule"]), (4, "PICK_COMMON"))
        self.assertEqual(fourth["selector"]["display_name"], "Guest")

    def test_invalid_stale_and_retried_guesses_are_not_saved(self):
        self.start_hole_one()

        self.assertEqual(self.guess(self.guest, 1, "about", 2).status_code, 409)
        self.assertEqual(self.guess(self.guest, 1, "about", 1).status_code, 200)
        self.assertEqual(self.guess(self.guest, 1, "about", 1).status_code, 409)
        self.assertEqual(self.guess(self.guest, 1, "zzzzz", 2).status_code, 422)
        self.assertEqual(self.guess(self.guest, 1, "cr4ne", 2).status_code, 422)
        self.assertEqual(self.guess(self.guest, 9, "about", 1).status_code, 404)

        view = self.guest.get(f"{self.base}/holes/1").json()["hole"]
        self.assertEqual(len(view["you"]["guesses"]), 1)

    def test_concurrent_identical_guesses_are_applied_once(self):
        self.start_hole_one()
        cookies = self.guest.cookies

        def submit():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.guess(browser, 1, "about", 1).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = sorted(pool.map(lambda _: submit(), range(4)))

        self.assertEqual(statuses, [200, 409, 409, 409])

    def test_each_players_hole_is_a_league_game_linked_to_the_hole(self):
        self.start_hole_one()
        self.play(self.guest, 1, ["about", "crane"])
        self.owner.post(f"{self.base}/holes/1/close", headers=ORIGIN)
        hole_id = self.owner.get(f"{self.base}/holes/1").json()["hole"]["id"]

        with get_connection() as connection, connection.cursor() as cursor:
            cursor.execute(
                """
                SELECT g.id, g.mode, g.status, g.attempts, g.points, g.answer,
                       (SELECT COUNT(*) FROM dbo.game_guesses AS gg WHERE gg.game_id = g.id)
                FROM dbo.league_hole_entries AS e JOIN dbo.games AS g ON g.id = e.game_id
                WHERE e.hole_id = ? ORDER BY g.points
                """,
                (hole_id,),
            )
            games = cursor.fetchall()

        self.assertEqual([tuple(row[1:]) for row in games], [
            ("league", "solved", 2, -2, "crane", 2),
            ("league", "dnf", 0, 3, "crane", 0),
        ])
        # League games are only played through the league, never through the Solo endpoints.
        self.assertEqual(self.guest.get(f"/games/{games[0][0]}").status_code, 404)
        self.assertEqual(
            self.guest.post(f"/games/{games[0][0]}/guesses", json={"word": "crane", "guess_number": 3}, headers=ORIGIN).status_code,
            404,
        )
        self.assertEqual(self.guest.get("/profile").json()["stats"]["holes_played"], 0)
        self.assertEqual(self.guest.get("/profile").json()["recent_holes"][0]["mode"], "league")

    def test_the_database_allows_one_game_per_player_per_hole(self):
        self.start_hole_one()
        self.guess(self.guest, 1, "about", 1)

        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                # Reusing the guest's game for a second entry breaks the one-entry-per-game rule.
                cursor.execute(
                    """
                    INSERT INTO dbo.league_hole_entries (hole_id, player_id, game_id)
                    SELECT e.hole_id, m.player_id, e.game_id
                    FROM dbo.league_hole_entries AS e
                    JOIN dbo.league_holes AS h ON h.id = e.hole_id
                    JOIN dbo.league_members AS m ON m.league_id = h.league_id AND m.player_id <> e.player_id
                    WHERE h.league_id = ?
                    """,
                    (self.league["id"],),
                )
        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                # Only league games can be left unfinished.
                cursor.execute(
                    """
                    UPDATE dbo.games SET mode = 'solo', status = 'dnf', points = 3, completed_at = SYSUTCDATETIME()
                    WHERE id IN (SELECT game_id FROM dbo.league_hole_entries AS e
                                 JOIN dbo.league_holes AS h ON h.id = e.hole_id WHERE h.league_id = ?)
                    """,
                    (self.league["id"],),
                )

    def test_a_league_can_only_have_one_open_hole(self):
        self.open_hole()
        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                cursor.execute(
                    """
                    INSERT INTO dbo.league_holes (league_id, hole_number, answer, selector_player_id, play_date, ruleset_version, opened_by)
                    SELECT league_id, 2, 'about', selector_player_id, play_date, ruleset_version, opened_by
                    FROM dbo.league_holes WHERE league_id = ?
                    """,
                    (self.league["id"],),
                )

    def test_a_player_who_leaves_keeps_their_results_but_loses_their_standing(self):
        third = self.new_player_client("Third")
        self.start_hole_one()
        third.post("/leagues/join", json={"code": self.league["join_code"]}, headers=ORIGIN)
        self.play(third, 1, ["about", "crane"])

        self.assertEqual(third.post(f"{self.base}/leave", headers=ORIGIN).status_code, 409)
        self.play(self.guest, 1, ["about", "above", "actor", "crane"])
        hole = self.play(self.owner, 1, ["about", "above", "adapt", "admit", "crane"])
        self.assertEqual(hole["status"], "closed")
        self.assertEqual(third.post(f"{self.base}/leave", headers=ORIGIN).status_code, 204)

        result = self.standings()

        self.assertEqual({row["display_name"] for row in result["standings"]}, {"Owner", "Guest"})
        self.assertEqual(self.points(result), {"Guest": (0, 0, 0), "Owner": (1, 0, 1)})
        self.assertNotIn("Third", {player["display_name"] for player in hole["players"]} - {"Owner", "Guest", "Third"})
        self.assertEqual(third.get(f"{self.base}/holes/1").status_code, 404)


if __name__ == "__main__":
    unittest.main()
