import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch

from fastapi.testclient import TestClient

import leagues
from database import get_connection
from main import app
from support import APP_ORIGIN, AccountTestCase, scalar

ORIGIN = {"Origin": APP_ORIGIN}


class LeagueCodeTests(unittest.TestCase):
    def test_codes_are_readable_and_normalised(self):
        code = leagues.new_join_code()
        self.assertEqual(len(code), leagues.CODE_LENGTH)
        self.assertTrue(set(code) <= set(leagues.CODE_ALPHABET))
        self.assertEqual(leagues.normalise_code(" ab cd-ef gh "), "ABCDEFGH")

    def test_timezones_are_validated(self):
        self.assertTrue(leagues.valid_timezone("Australia/Sydney"))
        self.assertFalse(leagues.valid_timezone("Mars/Olympus"))
        self.assertFalse(leagues.valid_timezone("../etc"))


class LeaguesTests(AccountTestCase):
    def create(self, client=None, name="Sunday Golf", **extra):
        return (client or self.client).post("/leagues", json={"name": name, "word_source": "random", **extra}, headers=ORIGIN)

    def join(self, code, client=None):
        return (client or self.client).post("/leagues/join", json={"code": code}, headers=ORIGIN)

    def test_leagues_need_a_signed_in_player_and_the_app_origin(self):
        self.assertEqual(self.client.get("/leagues").status_code, 401)
        self.assertEqual(self.create().status_code, 401)
        self.assertEqual(self.join("ABCDEFGH").status_code, 401)
        self.sign_in(self.new_subject())
        self.assertEqual(self.client.post("/leagues", json={"name": "x", "word_source": "random"}).status_code, 403)
        self.assertEqual(
            self.client.post("/leagues", json={"name": "x", "word_source": "random"}, headers={"Origin": "https://evil.example"}).status_code, 403
        )
        self.assertEqual(self.client.post("/leagues/join", json={"code": "ABCDEFGH"}).status_code, 403)

    def test_creating_a_league_makes_the_creator_its_owner(self):
        self.sign_in(self.new_subject(), name="Ada")

        response = self.create(name="  Sunday   Golf  ")
        league = response.json()["league"]

        self.assertEqual(response.status_code, 201)
        self.assertEqual(league["name"], "Sunday Golf")
        self.assertEqual(league["role"], "owner")
        self.assertEqual(league["timezone"], "Australia/Sydney")
        self.assertEqual(league["ruleset_version"], 2)
        self.assertEqual((league["word_source"], league["holiday_calendar"]), ("random", "AU-NSW"))
        self.assertEqual(len(league["join_code"]), 8)
        self.assertEqual([(m["display_name"], m["role"], m["is_you"]) for m in league["members"]],
                         [("Ada", "owner", True)])
        listed = self.client.get("/leagues").json()["leagues"]
        self.assertEqual([(entry["id"], entry["role"], entry["member_count"]) for entry in listed],
                         [(league["id"], "owner", 1)])
        self.assertNotIn("join_code", listed[0])

    def test_invalid_names_and_timezones_are_rejected(self):
        self.sign_in(self.new_subject())

        for payload in ({"name": ""}, {"name": "   "}, {"name": "x" * 61}, {"name": "ok", "timezone": "Nowhere/Land"},
                        {"name": "ok", "holiday_calendar": "XX"}, {"name": "ok", "word_source": "mine"}):
            self.assertEqual(self.create(**payload).status_code, 422, payload)
        self.assertEqual(self.client.post("/leagues", json={"name": "ok"}, headers=ORIGIN).status_code, 422)
        self.assertEqual(self.create(timezone="Europe/London").json()["league"]["timezone"], "Europe/London")

    def test_a_player_can_own_a_limited_number_of_leagues(self):
        self.sign_in(self.new_subject())

        with patch("leagues.MAX_OWNED_LEAGUES", 2):
            self.assertEqual(self.create(name="One").status_code, 201)
            self.assertEqual(self.create(name="Two").status_code, 201)
            self.assertEqual(self.create(name="Three").status_code, 409)

    def test_joining_with_a_code_adds_a_member_and_is_idempotent(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        league = self.create(owner).json()["league"]

        first = self.join(league["join_code"].lower(), guest)
        again = self.join(f" {league['join_code'][:4]}-{league['join_code'][4:]} ", guest)

        self.assertEqual(first.status_code, 200)
        self.assertEqual(again.status_code, 200)
        self.assertEqual(first.json()["league"]["role"], "member")
        members = again.json()["league"]["members"]
        self.assertEqual([m["display_name"] for m in members], ["Owner", "Guest"])
        self.assertEqual([m["is_you"] for m in members], [False, True])
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.league_members WHERE league_id = ?", league["id"]), 2)
        self.assertEqual(owner.get(f"/leagues/{league['id']}").json()["league"]["member_count"], 2)

    def test_a_player_can_only_be_in_one_league_that_uses_the_days_word(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        first = self.create(owner, name="First", word_source="daily").json()["league"]
        self.assertEqual(self.create(owner, word_source="daily").status_code, 409)
        self.assertEqual(self.create(owner).status_code, 201)  # random words are unlimited

        self.assertEqual(self.create(guest, name="Other", word_source="daily").status_code, 201)
        refused = self.join(first["join_code"], guest)
        self.assertEqual(refused.status_code, 409)
        self.assertIn("Other", refused.json()["detail"])
        self.assertEqual(self.join(first["join_code"], owner).status_code, 200)  # rejoining is still harmless

    def test_the_options_list_the_holiday_calendars(self):
        options = self.client.get("/leagues/options").json()
        self.assertEqual(options["default_holiday_calendar"], "AU-NSW")
        self.assertIn({"code": "NZ", "name": "New Zealand"}, options["holiday_calendars"])

    def test_unknown_or_malformed_codes_are_rejected(self):
        self.sign_in(self.new_subject())

        for code in ("ZZZZZZZZ", "short", "!!!!!!!!", "A" * 40):
            self.assertIn(self.join(code).status_code, (404, 422), code)
        self.assertEqual(self.join("ZZZZZZZZ").json()["detail"], "No league has that code.")

    def test_only_members_can_see_a_league_and_its_code(self):
        owner = self.new_player_client("Owner")
        outsider = self.new_player_client("Outsider")
        league = self.create(owner).json()["league"]

        self.assertEqual(outsider.get(f"/leagues/{league['id']}").status_code, 404)
        self.assertEqual(outsider.get("/leagues").json()["leagues"], [])
        self.assertEqual(outsider.post(f"/leagues/{league['id']}/leave", headers=ORIGIN).status_code, 404)
        self.assertEqual(self.client.get(f"/leagues/{league['id']}").status_code, 401)
        self.assertEqual(owner.get("/leagues/not-a-uuid").status_code, 422)

    def test_members_can_leave_but_the_owner_cannot(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        league = self.create(owner).json()["league"]
        self.join(league["join_code"], guest)

        self.assertEqual(owner.post(f"/leagues/{league['id']}/leave", headers=ORIGIN).status_code, 409)
        self.assertEqual(guest.post(f"/leagues/{league['id']}/leave").status_code, 403)
        self.assertEqual(guest.post(f"/leagues/{league['id']}/leave", headers=ORIGIN).status_code, 204)

        self.assertEqual(guest.get(f"/leagues/{league['id']}").status_code, 404)
        self.assertEqual(owner.get(f"/leagues/{league['id']}").json()["league"]["member_count"], 1)
        self.assertEqual(self.join(league["join_code"], guest).status_code, 200)

    def test_a_full_league_rejects_new_members_but_lets_members_back_in(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        late = self.new_player_client("Late")
        league = self.create(owner).json()["league"]

        with patch("leagues.MAX_MEMBERS", 2):
            self.assertEqual(self.join(league["join_code"], guest).status_code, 200)
            self.assertEqual(self.join(league["join_code"], late).status_code, 409)
            self.assertEqual(self.join(league["join_code"], guest).status_code, 200)

    def test_concurrent_joins_by_one_player_add_one_membership(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        league = self.create(owner).json()["league"]
        cookies = guest.cookies

        def join():
            with TestClient(app, follow_redirects=False) as browser:
                browser.cookies = copy.copy(cookies)
                return self.join(league["join_code"], browser).status_code

        with ThreadPoolExecutor(max_workers=4) as pool:
            statuses = list(pool.map(lambda _: join(), range(4)))

        self.assertEqual(statuses, [200] * 4)
        self.assertEqual(scalar("SELECT COUNT(*) FROM dbo.league_members WHERE league_id = ?", league["id"]), 2)

    def test_the_database_allows_only_one_owner_per_league(self):
        owner = self.new_player_client("Owner")
        guest = self.new_player_client("Guest")
        league = self.create(owner).json()["league"]
        self.join(league["join_code"], guest)
        guest_id = guest.get("/auth/me").json()["user"]["id"]

        with self.assertRaises(Exception):
            with get_connection() as connection, connection.cursor() as cursor:
                cursor.execute(
                    "UPDATE dbo.league_members SET role = 'owner' WHERE league_id = ? AND player_id = ?",
                    (league["id"], guest_id),
                )


if __name__ == "__main__":
    unittest.main()
