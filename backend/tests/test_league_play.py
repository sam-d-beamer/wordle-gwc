import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from unittest.mock import patch

from fastapi.testclient import TestClient

from daily import PuzzleUnavailable
from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, player_id_of, scalar

ORIGIN = {"Origin": APP_ORIGIN}
MONDAY = date(1992, 3, 2)  # an ordinary NSW weekday, well away from any date another test uses


def execute(sql, *params):
    with get_connection() as connection, connection.cursor() as cursor:
        cursor.execute(sql, params)


class LeagueTestCase(AccountTestCase):
    """Two players, a word the test chooses, and a calendar the test moves."""

    word_source = "random"

    def setUp(self):
        super().setUp()
        self.day = MONDAY
        self.answer = "crane"
        for target, effect in (
            ("league_play.now", lambda: datetime(self.day.year, self.day.month, self.day.day, 2, tzinfo=timezone.utc)),
            ("league_play.choose_answer", lambda recent: self.answer),
            ("daily.today", lambda: self.day),
            ("daily.fetch_nyt_puzzle", lambda day: (self.answer, None)),
        ):
            patcher = patch(target, side_effect=effect)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.owner = self.new_player_client("Owner")
        self.guest = self.new_player_client("Guest")
        self.league = self.owner.post(
            "/leagues", json={"name": "Sunday Golf", "word_source": self.word_source}, headers=ORIGIN
        ).json()["league"]
        self.base = f"/leagues/{self.league['id']}"
        self.join(self.guest)

    def join(self, client):
        response = client.post("/leagues/join", json={"code": self.league["join_code"]}, headers=ORIGIN)
        self.assertEqual(response.status_code, 200, response.text)

    def start(self):
        response = self.owner.post(f"{self.base}/series", headers=ORIGIN)
        self.assertEqual(response.status_code, 201, response.text)
        return response.json()

    def view(self, client=None):
        response = (client or self.owner).get(f"{self.base}/play")
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def next_day(self, answer=None, days=1):
        self.day += timedelta(days=days)
        self.answer = answer or self.answer
        return self.view()

    def start_word(self, word="about", client=None):
        hole = self.view()["hole"]["id"]
        return (client or self.owner).post(f"{self.base}/holes/{hole}/start-word", json={"word": word}, headers=ORIGIN)

    def guess(self, client, word, number, hole=None, **extra):
        hole = hole or self.view()["hole"]["id"]
        return client.post(f"{self.base}/holes/{hole}/guesses", json={"word": word, "guess_number": number, **extra}, headers=ORIGIN)

    def play(self, client, *words, **extra):
        hole = self.view()["hole"]["id"]
        for number, word in enumerate(words, start=1):
            response = self.guess(client, word, number, hole, **extra)
            self.assertEqual(response.status_code, 200, (word, response.text))
        return response.json()

    def jump_to(self, number):
        """Pretend the last hole played was the one before this, so the next to open is `number`."""
        execute(
            """
            UPDATE dbo.league_holes SET hole_number = ? WHERE id = (
                SELECT TOP (1) h.id FROM dbo.league_holes AS h JOIN dbo.league_rounds AS r ON r.id = h.round_id
                WHERE h.league_id = ? AND r.completed_at IS NULL ORDER BY h.hole_number DESC)
            """,
            number - 1, self.league["id"],
        )

    def give_rounds(self, client, count):
        """Record earlier round wins in the current series."""
        for number in range(count):
            execute(
                """
                INSERT INTO dbo.league_rounds (series_id, round_number, completed_at, winner_player_id)
                SELECT id, ?, SYSUTCDATETIME(), ? FROM dbo.league_series WHERE league_id = ? AND completed_at IS NULL
                """,
                -10 + number, player_id_of(client), self.league["id"],
            )

    def scores(self, hole, *parts):
        return {row["display_name"]: tuple(row[part] for part in parts) for row in hole["scores"]}

    def table(self, view):
        return {row["display_name"]: row for row in view["standings"]}


class LeaguePlayTests(LeagueTestCase):
    def test_only_members_play_and_only_the_owner_starts_a_series(self):
        outsider = self.new_player_client("Outsider")
        self.assertEqual(self.client.get(f"{self.base}/play").status_code, 401)
        self.assertEqual(outsider.get(f"{self.base}/play").status_code, 404)
        self.assertEqual(self.guest.post(f"{self.base}/series", headers=ORIGIN).status_code, 403)
        self.assertEqual(self.owner.post(f"{self.base}/series").status_code, 403)
        self.assertEqual((self.view()["series"], self.view()["can_start"], self.view(self.guest)["can_start"]), (None, True, False))

        view = self.start()

        self.assertEqual((view["series"]["number"], view["round"]["number"], view["hole"]["number"]), (1, 1, 1))
        self.assertFalse(view["can_start"])
        self.assertEqual(self.owner.post(f"{self.base}/series", headers=ORIGIN).status_code, 409)
        self.assertEqual(self.guess(outsider, "about", 1).status_code, 404)

    def test_hole_one_waits_for_the_selectors_word(self):
        self.start()
        self.assertEqual(self.guess(self.guest, "about", 1).status_code, 409)
        self.assertEqual(self.start_word(client=self.guest).status_code, 403)
        self.assertEqual(self.start_word("zzzzz").status_code, 422)
        self.assertEqual(self.start_word("about").status_code, 200)
        self.assertEqual(self.start_word("above").status_code, 409)
        self.assertEqual(self.guess(self.guest, "about", 1).status_code, 200)

    def test_results_stay_hidden_until_everyone_finishes_then_every_part_is_scored(self):
        self.start()
        self.start_word()
        waiting = self.play(self.guest, "about", "crane")

        self.assertEqual((waiting["hole"]["status"], waiting["hole"]["you"]["status"]), ("open", "solved"))
        self.assertEqual((waiting["hole"]["answer"], waiting["hole"]["scores"], waiting["history"]), (None, [], []))
        seen = self.view()["hole"]
        self.assertNotIn("crane", str(seen))
        self.assertEqual([(p["display_name"], p["state"]) for p in seen["players"]], [("Owner", "not_started"), ("Guest", "finished")])
        self.assertEqual(self.table(self.view())["Guest"]["series_total"], 0)

        execute("UPDATE dbo.games SET duration_ms = 999999 WHERE player_id = ?", player_id_of(self.guest))
        done = self.play(self.owner, "about", "actor", "crane")

        self.assertEqual((done["hole"]["status"], done["hole"]["answer"]), ("closed", "crane"))
        self.assertEqual(self.scores(done["hole"], "golf", "skins", "speedle", "mfc", "total"),
                         {"Guest": (-2, -2, 0, 0, -4), "Owner": (-1, 0, -1, 0, -2)})
        table = self.table(done)
        self.assertEqual((table["Guest"]["round_total"], table["Guest"]["series_total"]), (-4, -4))
        self.assertEqual((table["Owner"]["series_total"], table["Owner"]["speedle_total"]), (-2, -1))
        self.assertEqual(scalar(
            """SELECT CONCAT(golf_points, ',', skins_points, ',', speedle_points, ',', mfc_points)
               FROM dbo.league_hole_entries WHERE hole_id = ? AND player_id = ?""",
            done["hole"]["id"], player_id_of(self.owner)), "-1,0,-1,0")
        self.assertEqual(self.guess(self.owner, "about", 4).status_code, 409)

    def test_the_wrong_start_word_needs_confirming_and_scores_plus_three(self):
        self.start()
        self.start_word("about")
        refused = self.guess(self.guest, "above", 1)
        self.assertEqual(refused.status_code, 422)
        self.assertIn("ABOUT", refused.json()["detail"])
        self.assertEqual(self.view(self.guest)["hole"]["you"]["status"], "not_started")

        view = self.play(self.guest, "above", "crane", accept_wrong_start=True)
        self.assertTrue(view["hole"]["you"]["wrong_start"])
        done = self.play(self.owner, "about", "above", "actor", "crane")

        self.assertEqual(self.scores(done["hole"], "golf", "skins", "speedle", "wrong_start"),
                         {"Guest": (3, 0, 0, True), "Owner": (0, -2, -1, False)})

    def test_midnight_closes_the_hole_with_plus_three_and_the_next_day_opens(self):
        self.start()
        self.start_word()
        first = self.view()["hole"]["id"]
        self.play(self.owner, "about", "crane")
        self.guess(self.guest, "about", 1)

        self.day += timedelta(days=1)
        self.answer = "slate"
        self.assertEqual(self.guess(self.guest, "crane", 2, first).status_code, 409)
        view = self.view()

        self.assertEqual((view["hole"]["number"], view["hole"]["status"]), (2, "open"))
        self.assertEqual(self.scores(view["history"][0], "status", "golf"), {"Owner": ("solved", -2), "Guest": ("dnf", 3)})
        # Hole 2 starts with yesterday's word.
        self.assertEqual((view["hole"]["starting_word_rule"], view["hole"]["start_word"]), ("LAST_WORD_FIRST", "crane"))
        self.assertEqual(self.guess(self.guest, "about", 1).status_code, 422)
        self.play(self.owner, "crane", "slate")
        done = self.play(self.guest, "crane", "about", "slate")
        # One hole a day: nothing more opens until tomorrow.
        self.assertEqual((self.view()["hole"]["number"], self.view()["hole"]["status"]), (2, "closed"))
        self.assertEqual(done["round"]["next_skins_value"], -2)
        self.assertEqual(self.next_day("moist")["hole"]["starting_word_rule"], "PICK_OWN")

    def test_days_nobody_opens_the_league_are_not_holes(self):
        self.start()
        view = self.next_day(days=5)
        self.assertEqual((view["hole"]["number"], len(view["history"])), (2, 1))

    def test_ties_grow_the_skins_and_the_selector_rotates(self):
        self.start()
        self.start_word()
        self.play(self.owner, "about", "crane")
        self.assertEqual(self.play(self.guest, "about", "crane")["round"]["next_skins_value"], -3)
        self.jump_to(4)
        view = self.next_day()
        self.assertEqual((view["hole"]["number"], view["hole"]["skins_value"]), (4, -3))
        self.assertEqual(view["hole"]["selector"]["display_name"], "Guest")

    def test_following_clues_pays_on_weekends_and_carries_when_all_tie(self):
        self.day = date(1992, 2, 29)  # Saturday
        self.assertEqual(self.start()["hole"]["mfc_value"], -1)
        self.start_word()
        self.play(self.owner, "about", "crane")
        done = self.play(self.guest, "about", "crane")
        self.assertEqual(self.scores(done["hole"], "mfc", "clues_followed"), {"Owner": (0, True), "Guest": (0, True)})

        self.assertEqual(self.next_day("slate")["hole"]["mfc_value"], -2)  # Sunday, doubled
        self.play(self.owner, "crane", "slate")
        done = self.play(self.guest, "crane", "about", "slate")  # ABOUT reuses nothing CRANE showed
        self.assertEqual(self.scores(done["hole"], "mfc", "clues_followed"), {"Owner": (-2, True), "Guest": (0, False)})
        self.assertEqual(self.table(done)["Owner"]["mfc_total"], -2)
        self.assertEqual(self.next_day("moist")["hole"]["mfc_value"], 0)  # Monday, carry spent

    def test_hail_mary_multiplies_the_skins_on_hole_eighteen_and_the_round_ends(self):
        self.start()
        self.jump_to(18)
        hole = self.next_day()["hole"]
        self.assertEqual((hole["number"], hole["hail_mary"], hole["speedle"], hole["mfc_value"]), (18, True, True, -1))
        self.play(self.owner, "apple", "crane")
        done = self.play(self.guest, "about", "actor", "crane")
        self.assertEqual(self.scores(done["history"][0], "skins", "hail_mary")["Owner"], (-6, 2))  # -3 carried, doubled
        self.assertEqual(done["rounds"], [{"number": 1, "winner": "Owner"}])
        self.assertEqual((done["round"]["number"], done["round"]["next_skins_value"]), (2, -2))
        self.assertEqual(self.table(done)["Owner"]["rounds_won"], 1)
        self.assertEqual(self.table(done)["Owner"]["round_total"], 0)
        self.assertLess(self.table(done)["Owner"]["series_total"], -6)
        self.assertEqual(self.next_day("slate")["hole"]["number"], 1)

    def test_a_tied_eighteenth_hole_keeps_the_round_going_until_someone_takes_the_skins(self):
        self.start()
        self.start_word()
        self.play(self.owner, "about", "crane")
        self.play(self.guest, "about", "above", "actor", "crane")
        self.jump_to(18)
        self.next_day("slate")
        self.play(self.owner, "about", "crane", "slate")
        done = self.play(self.guest, "about", "crane", "slate")  # the owner leads, but nobody won the hole
        self.assertEqual((done["rounds"], done["round"]["next_skins_value"]), ([], -3))

        self.assertEqual(self.next_day("moist")["hole"]["number"], 19)
        self.start_word("about", self.owner)
        self.play(self.owner, "about", "moist")
        done = self.play(self.guest, "about", "crane", "moist")
        self.assertEqual(done["rounds"], [{"number": 1, "winner": "Owner"}])

    def test_a_series_winner_must_also_win_the_last_hole(self):
        self.start()
        self.give_rounds(self.owner, 2)
        self.start_word()
        self.play(self.owner, "about", "crane")
        self.play(self.guest, "about", "above", "actor", "adapt", "crane")
        self.jump_to(18)
        self.next_day("slate")
        self.play(self.owner, "about", "crane", "slate")
        done = self.play(self.guest, "about", "crane", "slate")  # tied, so the owner leads but didn't win the hole
        self.assertEqual((done["series"]["completed"], done["round"]["must_win_last"]), (False, True))

        self.assertEqual(self.next_day("moist")["hole"]["number"], 19)
        self.start_word("about", self.owner)
        self.play(self.owner, "about", "moist")
        done = self.play(self.guest, "about", "crane", "moist")
        self.assertEqual((done["series"]["completed"], done["series"]["winner"], done["series"]["win_reason"]), (True, "Owner", "rounds"))
        self.assertIsNone(self.next_day()["hole"])
        self.assertTrue(self.view()["can_start"])
        self.assertEqual(self.start()["series"]["number"], 2)

    def test_a_hole_in_one_wins_the_series(self):
        self.start()
        self.jump_to(3)
        self.next_day()
        self.play(self.owner, "about", "crane")
        done = self.play(self.guest, "crane")
        self.assertEqual((done["series"]["winner"], done["series"]["win_reason"]), ("Guest", "hole_in_one"))

    def test_shared_holes_in_one_go_to_tiebreaker_holes_until_one_player_wins(self):
        third = self.new_player_client("Third")
        self.join(third)
        self.start()
        self.jump_to(3)
        self.next_day()
        self.play(third, "about", "crane")
        self.play(self.owner, "crane")
        self.assertFalse(self.play(self.guest, "crane")["series"]["completed"])

        hole = self.next_day("slate")["hole"]
        self.assertEqual((hole["kind"], hole["starting_word_rule"], hole["speedle"], hole["mfc_value"]), ("tiebreak", "PICK_OWN", False, 0))
        self.assertEqual({p["display_name"]: p["state"] for p in hole["players"]}["Third"], "sitting_out")
        self.assertEqual(self.guess(third, "about", 1).status_code, 409)
        self.play(self.owner, "about", "slate")
        done = self.play(self.guest, "crane", "slate")
        self.assertEqual((done["hole"]["status"], done["series"]["completed"]), ("closed", False))
        self.assertIsNone(done["hole"]["scores"][0]["total"])

        self.next_day("moist")
        self.play(self.owner, "about", "crane", "moist")
        done = self.play(self.guest, "about", "moist")
        self.assertEqual((done["series"]["winner"], done["series"]["win_reason"]), ("Guest", "tiebreak"))

    def test_leaving_and_joining_mid_hole(self):
        third = self.new_player_client("Third")
        self.join(third)
        self.start()
        self.start_word()
        self.play(self.owner, "about", "crane")
        self.assertEqual(self.owner.post(f"{self.base}/leave", headers=ORIGIN).status_code, 409)
        self.guess(self.guest, "about", 1)
        self.assertEqual(self.guest.post(f"{self.base}/leave", headers=ORIGIN).status_code, 409)
        self.assertEqual(third.post(f"{self.base}/leave", headers=ORIGIN).status_code, 204)
        # Someone who joins after the hole opened can play it, but nobody waits for them.
        self.join(self.new_player_client("Late"))
        done = self.guess(self.guest, "crane", 2).json()
        self.assertEqual(done["hole"]["status"], "closed")
        self.assertEqual(set(self.scores(done["hole"], "golf")), {"Owner", "Guest"})

    def test_the_selector_passes_on_if_they_leave_before_choosing(self):
        self.start()
        self.jump_to(4)
        self.assertEqual(self.next_day()["hole"]["selector"]["display_name"], "Guest")
        self.assertEqual(self.guest.post(f"{self.base}/leave", headers=ORIGIN).status_code, 204)
        self.assertEqual(self.view()["hole"]["selector"]["display_name"], "Owner")

    def test_stale_invalid_and_repeated_guesses_are_not_saved(self):
        self.start()
        self.start_word()
        self.assertEqual(self.guess(self.guest, "about", 2).status_code, 409)
        self.assertEqual(self.guess(self.guest, "zzzzz", 1).status_code, 422)
        self.assertEqual(self.guess(self.guest, "about", 1).status_code, 200)
        self.assertEqual(self.guess(self.guest, "about", 1).status_code, 409)
        self.assertEqual(self.guess(self.guest, "about", 1, "00000000-0000-0000-0000-000000000000").status_code, 404)
        self.assertEqual(len(self.view(self.guest)["hole"]["you"]["guesses"]), 1)

    def test_concurrent_requests_open_one_hole_and_apply_a_guess_once(self):
        self.start()
        self.jump_to(3)
        self.day += timedelta(days=1)
        cookies = self.guest.cookies

        def together(call):
            def run(_):
                with TestClient(app, follow_redirects=False) as browser:
                    browser.cookies = copy.copy(cookies)
                    return call(browser)
            with ThreadPoolExecutor(max_workers=4) as pool:
                return sorted(pool.map(run, range(4)))

        self.assertEqual(together(lambda b: b.get(f"{self.base}/play").status_code), [200] * 4)
        self.assertEqual(self.view()["hole"]["number"], 3)
        hole = self.view()["hole"]["id"]
        self.assertEqual(together(lambda b: self.guess(b, "about", 1, hole).status_code), [200, 409, 409, 409])


class DailyWordLeagueTests(LeagueTestCase):
    word_source = "daily"

    def setUp(self):
        self.addCleanup(self.delete_puzzles)
        super().setUp()

    def delete_puzzles(self):
        # Runs last, once the players and their games are gone.
        execute("DELETE FROM dbo.daily_puzzles WHERE puzzle_date BETWEEN '1992-01-01' AND '1992-12-31'")

    def test_the_league_plays_the_days_word_and_daily_sends_the_player_there(self):
        self.assertIsNone(self.guest.get("/daily").json()["league"])  # nothing in play yet
        self.start()
        self.assertEqual(self.guest.get("/daily").json()["league"], {"id": self.league["id"], "name": "Sunday Golf"})
        self.assertEqual(self.guest.post("/daily", headers=ORIGIN).status_code, 409)
        self.start_word()
        self.play(self.owner, "about", "crane")
        self.assertEqual(self.play(self.guest, "about", "actor", "crane")["hole"]["answer"], "crane")

    def test_a_series_starts_tomorrow_if_someone_has_already_played_todays_word(self):
        self.guest.post("/daily", headers=ORIGIN)
        view = self.start()
        self.assertEqual((view["hole"], view["series"]["starts_on"]), (None, "1992-03-03"))
        self.assertIsNotNone(self.guest.get("/daily").json()["game"])
        self.assertEqual(self.next_day("slate")["hole"]["number"], 1)

    def test_someone_who_joins_after_playing_daily_sits_that_hole_out(self):
        self.start()
        self.start_word()
        late = self.new_player_client("Late")
        late.post("/daily", headers=ORIGIN)
        self.join(late)
        self.assertEqual(self.view(late)["hole"]["you"]["status"], "sitting_out")
        self.assertEqual(self.guess(late, "about", 1).status_code, 409)
        self.next_day("slate")
        self.assertEqual(self.view(late)["hole"]["you"]["status"], "not_started")

    def test_leaving_after_playing_does_not_give_a_second_go_at_the_word(self):
        self.start()
        self.start_word()
        self.play(self.guest, "about", "crane")
        self.play(self.owner, "about", "crane")
        self.assertEqual(self.guest.post(f"{self.base}/leave", headers=ORIGIN).status_code, 204)
        self.assertEqual(self.guest.post("/daily", headers=ORIGIN).status_code, 409)

    def test_when_the_word_is_unavailable_yesterday_still_closes(self):
        self.start()
        self.day += timedelta(days=1)
        with patch("daily.fetch_nyt_puzzle", side_effect=PuzzleUnavailable("down")):
            view = self.view()
        self.assertTrue(view["word_unavailable"])
        self.assertEqual((view["hole"], len(view["history"])), (None, 1))
        self.answer = "slate"
        self.assertEqual(self.view()["hole"]["number"], 2)


# The base class has no tests of its own.
del LeagueTestCase

if __name__ == "__main__":
    unittest.main()
