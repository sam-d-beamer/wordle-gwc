# Wordle Golf World Championship

A Wordle-inspired golf game I’m building as a Christmas present for my dad and as a way to learn React.

Practice mode is a single-player game. Use your keyboard or the on-screen keys to guess the five-letter word within six attempts. Four guesses is par. Each guess under par takes one point off your score, each guess over par adds a point, and an unsolved hole scores +3. Lower scores are better.

## Run locally

Requires Node.js and npm.

From the repository root:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite. Run `npm test` for the Practice rules tests and `npm run build` to produce the static site in `frontend/dist`.

Practice plays a random word from a past NYT Wordle puzzle, fetched from `GET /practice/word`. That endpoint never returns today's word or a future one, so it can't reveal Daily. Practice starts at once on a word from its built-in list. If a past NYT word arrives before the first guess, it takes that word's place, and the next word is fetched ahead of time. If the API is asleep or unreachable, Practice keeps using the built-in list.

Practice always plays in the browser, so it works for guests and never waits for the API. Guest holes aren't saved. When a signed-in player finishes a Practice hole, the browser sends its answer and guesses to `POST /games/practice` in the background. FastAPI re-checks every word, re-scores the hole, and saves it as a Practice game. An id made by the browser for each hole means a retried save returns the first one instead of saving twice. The browser knew the answer, so Practice totals are shown apart from Solo in Profile.

Practice validates guesses against the five-letter entries from [ENABLE1](https://github.com/dolph/dictionary/blob/233d25a56b9ac8bef906916ccf091a976995cce0/enable1.txt), the public-domain word list compiled by M. Leo Cooper and Alan Beale. The Practice answers come from a small curated pool.

## Daily

Signed-in players can open **Play → Daily** to play the day's NYT Wordle word once, scored by the server like Solo. The day turns over at midnight Sydney time. The API fetches the word from `https://www.nytimes.com/svc/wordle/v2/<date>.json` the first time anyone needs it that day. It stores the word in `daily_puzzles` and never changes it afterwards. That endpoint is unofficial and undocumented, so if it fails Daily shows "today's word isn't available yet" rather than using a different word. The answer stays on the server until the hole is finished. A refresh or another device resumes the same hole, and once a new day starts the old hole can't be continued.

| Endpoint | Purpose |
| --- | --- |
| `GET /daily` | Today's date and your Daily hole, or `null` (503 if the word isn't available) |
| `POST /daily` | Start or resume today's hole |
| `POST /daily/{date}/guesses` | Submit `{"word", "guess_number"}` for today's hole |
| `GET /practice/word` | A random past NYT word for Practice (no sign-in needed) |

## Leaderboards

Signed-in players can open **Leaderboards** and choose **Overall** or one of their leagues. Overall ranks every player by their Daily, Solo and League holes. It shows lifetime points, average per hole, holes played, holes solved, best hole and fastest solve, and players can sort by any column. Practice isn't counted because the browser reports its own result. Overall also lists today's Daily finishers by fewest guesses, then time, without showing the word. A league board shows only that league's holes for its current members, and only members can see it. Lower points are better.

| Endpoint | Purpose |
| --- | --- |
| `GET /leaderboards/overall` | Every player's totals and today's Daily finishers |
| `GET /leaderboards/leagues/{id}` | A league's members and their totals from that league (members only) |

## Hole times

Every finished hole records how long it took in `games.duration_ms`. Daily and Solo are timed by the server from starting the hole to the last guess. A league game is created at its first guess, so its time starts there. Practice is timed by the browser from the board appearing (or the NYT word arriving) to the last guess. A league hole the owner closes early has no time. Times show at the end of a hole and in Profile.

Profile shows speed **accolades**: each player's fastest hole in one, eagle, birdie and par from Daily, Solo and League holes. A ★ Record badge marks a time that no player has beaten for that score. Practice times aren't counted because the browser measures them.

## Play saved holes

Signed-in players can open **Play** to play a hole that is saved to their Profile. FastAPI picks the word from a curated pool in `backend/data/answers.txt`, keeps the answer on the server until the hole ends, validates each guess against `backend/data/allowed_words.txt` (the same ENABLE1 list Practice uses), scores it, and records the result. Points follow the golf scale: guesses minus four when solved, and +3 when unsolved. A player has one unfinished hole at a time, so a refresh or a new device resumes it. Each guess carries the number the client expects, so a retried request is rejected instead of counted twice. Profile shows the player's totals and most recent holes, and no player can read another player's holes.

| Endpoint | Purpose |
| --- | --- |
| `GET /games/current` | The unfinished hole, or `null` |
| `POST /games` | Start a hole, or return the unfinished one |
| `GET /games/{id}` | One of the player's own holes |
| `POST /games/{id}/guesses` | Submit `{"word", "guess_number"}`; returns the updated hole |
| `POST /games/practice` | Save a finished signed-in Practice hole `{"client_ref", "answer", "guesses"}` |
| `GET /profile` | Profile, Solo and Practice totals, and recent holes from every mode |

Every saved game, whether Practice, Solo or League, is a row in `dbo.games` with a `mode`, and every guess is in `dbo.game_guesses`. The `/games/{id}` endpoints only play Solo holes. League games are played through their league.

## Leagues

Signed-in players can open **Play → Leagues** to create a league, join one with an invite code, and see its members. A league has a name, a timezone (it decides each hole's authoritative date; the league hasn't confirmed one yet, so it defaults to `Australia/Sydney` and can be set when creating), a ruleset version, and a join code written as `XXXX-XXXX` using letters and digits that are hard to confuse. The creator is the one owner, and members are ordered by when they joined, which the phase selector rotation will use later. Only members can see a league or its code, and anyone else gets "not found". Joining is safe to repeat, joins are serialised so the cap holds, a player can own up to 5 leagues, and a league holds up to 30 players. Members can leave; the owner can't.

| Endpoint | Purpose |
| --- | --- |
| `GET /leagues` | Leagues the player belongs to |
| `POST /leagues` | Create a league `{"name", "timezone"?}` |
| `POST /leagues/join` | Join with `{"code"}` |
| `GET /leagues/{id}` | League details and members (members only) |
| `POST /leagues/{id}/leave` | Leave a league |

Holes, competition scoring and standings come next and will build on the pure rules in `league_scoring.py`.

## League competition

Inside a league the owner opens holes one at a time. Every member plays the same word, and the server picks it, hides it until the hole closes, validates each guess, and scores it (a retried guess is rejected, and concurrent guesses are serialised). A hole follows Ruleset 1's three-hole phases: hole 1 of a phase uses a **common starting word** chosen by that phase's selector (rotating through members in join order), and everyone's first guess must be that word; **last word first** isn't enforced because the league hasn't defined it; and **pick your own** needs nothing. A hole closes when every member has finished, or the owner closes it, in which case anyone unfinished scores +3.

When a hole closes, the lowest number of guesses wins the Skins outright and the jackpot resets. If nobody solves it, the Skins jackpot carries to the next hole. If players finish level on guesses the rules can't say who wins (speed isn't defined), so the hole shows **needs a decision** and the owner picks one of the tied players or calls a tie. Each player's play of a hole is a League game in `dbo.games`, and `league_hole_entries` links the hole and player to it. Each decision is saved in `league_hole_adjudications` and standings recalculate from the saved results, so later jackpots follow. Standings add Golf and Skins only. Speedle and MFC appear as **Pending** until the league decides how they are won, HMO isn't scored, the ★ only marks the current lowest total, and everything is labelled **Provisional** until every hole is decided. Members can't leave while a hole is open because how absences work isn't decided.

| Endpoint | Purpose |
| --- | --- |
| `GET /leagues/{id}/holes` | Hole list, the current hole and what the owner can open next |
| `POST /leagues/{id}/holes` | Owner opens the next hole |
| `GET /leagues/{id}/holes/{n}` | A hole, your guesses, and other players' progress (results show after it closes) |
| `POST /leagues/{id}/holes/{n}/common-word` | The selector sets the common starting word |
| `POST /leagues/{id}/holes/{n}/guesses` | Submit `{"word", "guess_number"}` |
| `POST /leagues/{id}/holes/{n}/close` | Owner closes the hole |
| `POST /leagues/{id}/holes/{n}/adjudicate` | Owner decides a level hole |
| `GET /leagues/{id}/standings` | Hole-by-hole breakdown and totals |

Rounds closing after Hole 18, series wins, and leaderboards across rounds are still to come.

## League scoring rules

[backend/league_scoring.py](backend/league_scoring.py) implements the defined parts of [RULESET_1](rulesets/RULESET_1.md) as pure, tested functions: golf points, phases and starting-word rules, selector rotation, Skins jackpots, Speedle, MFC and HMO eligibility, HMO letter classification, round closing, series wins, and league-local play dates. It has no database or HTTP code. Rules the league hasn't decided, such as how Skins winners are chosen or who wins a tied round, are not guessed: they appear as `PENDING` outcomes or as provisional standings.

## Profile and sign-in

Set `VITE_API_BASE_URL` at build time when a compatible FastAPI backend is available. For local development, set it in `frontend/.env.local` (for example `VITE_API_BASE_URL=http://localhost:8000`) and restart Vite. It can be an HTTPS API origin or the path to a same-origin proxy such as `/api`. The frontend uses `GET /auth/me`, `GET /auth/google/login`, `GET /profile`, and `POST /auth/logout` relative to that base. The API owns the Google callback and the session cookie. A separate API origin needs credentialed CORS for the frontend origin. Keep Google secrets on the API server.

With this variable unset, Profile explains that sign-in is unavailable and Practice remains open to guests.

### Run Google sign-in locally

Create a Google OAuth **Web application** client with `http://localhost:8000/auth/google/callback` as an authorized redirect URI. Set these in the untracked root `.env` (see `.env.example`):

```text
GOOGLE_CLIENT_ID=<client id>
GOOGLE_CLIENT_SECRET=<client secret>
APP_ORIGIN=http://localhost:5173
API_ORIGIN=http://localhost:8000
```

Start the database, apply the migration, and run FastAPI as described below, then run Vite with `VITE_API_BASE_URL=http://localhost:8000`. Sign-in requests only the `openid` and `profile` scopes and stores no email address. The API sets an `HttpOnly` session cookie and keeps only a SHA-256 hash of the session token in SQL. Sessions last 30 days, and Sign out deletes the session. `APP_ORIGIN` is the only origin allowed by CORS and the only origin that can sign a player out.

## Run SQL Server locally

Start Docker Desktop in Linux-container mode. On first setup, copy `.env.example` to an untracked root `.env` and set `WORDLE_GWC_DB_PASSWORD` to a strong local SQL Server password. From the repository root, run:

```powershell
docker compose up -d --wait db
docker compose run --rm db-init
docker compose run --rm db-migrate
```

Connect to `127.0.0.1,1433` with database `wordle-gwc` and user `sa` for local setup. Use the password from `.env`. Set `WORDLE_GWC_DB_PORT` if you need a different host port. The named volume keeps the database when the container is recreated. Run `docker compose stop db` to stop it.

## Run FastAPI locally

With the Docker database running, use [uv](https://docs.astral.sh/uv/) to start the API from the repository root:

```powershell
cd backend
uv sync --locked
uv run --locked uvicorn main:app --reload
```

FastAPI reads the local SQL password and optional port from the same root `.env` as Docker Compose. Open `http://localhost:8000/docs` to try the endpoints. If port 8000 is busy, add `--port 8001` to the Uvicorn command and use port 8001 in the browser.

`GET /health` checks that the API is running. `GET /ready` runs a SQL query and returns HTTP 503 if the database is unavailable. Run `uv run --locked python -m unittest discover -s tests -v` from `backend` to run the API tests. The account tests use the local SQL Server and skip themselves when it isn't reachable. The `Backend tests` workflow runs them on every pull request against a disposable SQL Server container.

`uv run --locked python migrate.py` applies every file in `database/migrations` in order and is safe to repeat. Add `--create-database` to create `wordle-gwc` first on a fresh local server.

## Build the FastAPI container

From the repository root, run:

```powershell
docker build --platform linux/amd64 -t wordle-gwc-api:0.1.1 ./backend
```

The container listens on port 8000. See the [Azure deployment runbook](docs/DEPLOYMENT.md) for frontend publishing, Azure Container Apps, and database connectivity.

Pushing a tag like `api-v0.1.1` runs the image publishing workflow. GitHub Actions builds the tagged commit, checks `/health`, and publishes the corresponding version to `ghcr.io/sam-d-beamer/wordle-gwc-api`.

## Apply the schema to Azure SQL

Open the `wordle-gwc` **database** in the Azure portal, select **Query editor**, and sign in as the database administrator. If network access was disabled at creation, enable **Selected networks** under the logical server’s **Networking** settings and allow only your current public IP for this setup session. Remove the temporary IP rule when finished. Run each file in [database/migrations](database/migrations) in order (`001_player_accounts.sql`, then `002_saved_holes.sql`, and so on), each as one batch. Every migration records its version and can be run again safely.

Verify the migrations with:

```sql
SELECT DB_NAME() AS database_name, version, applied_at
FROM dbo.schema_migrations
ORDER BY version;
```

`001_player_accounts` creates players, provider identities, sessions, and pending OAuth login requests. `002_saved_holes` creates `games` and `game_guesses` for saved solo holes; a filtered unique index allows each player one unfinished hole, and check constraints keep points consistent with the result. `003_leagues` creates `leagues` and `league_members`, with a unique join code per league and a filtered unique index that allows exactly one owner per league. `004_league_holes` creates `league_holes`, `league_hole_entries`, `league_hole_guesses` and `league_hole_adjudications`; a filtered unique index allows one open hole per league, and check constraints keep results and Skins outcomes consistent. `005_unified_games` moves every saved game into `games`. It adds a `mode` column (`practice`, `solo` or `league`) and a `client_ref` for Practice saves. It moves each league entry's result into a League game and its guesses into `game_guesses`, keeping their timestamps. It then drops `league_hole_guesses` and reduces `league_hole_entries` to `(hole_id, player_id, game_id)`, with `game_id` unique and referencing `games`. The one-unfinished-hole rule now applies to Solo games only, and only League games can be did-not-finish. `006_daily_puzzles` adds `daily_puzzles` (one stored word per date) and `daily_games`, which links each player's Daily game to its date, one per player per day. `007_hole_times` adds `games.duration_ms` and fills it in for finished server-scored games from their saved start and finish times. **Release 005 together with the API version that expects it.** Earlier API versions read the dropped league columns, and this version needs the new ones. Dates are stored in UTC. Session, state, and browser-token hashes use the 32 raw bytes of SHA-256.
