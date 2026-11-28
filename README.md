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

Practice validates guesses against the five-letter entries from [ENABLE1](https://github.com/dolph/dictionary/blob/233d25a56b9ac8bef906916ccf091a976995cce0/enable1.txt), the public-domain word list compiled by M. Leo Cooper and Alan Beale. The Practice answers come from a small curated pool.

## Profile and sign-in

Set `VITE_API_BASE_URL` at build time when a compatible FastAPI backend is available. For local development, set it in `frontend/.env.local` and restart Vite. It can be an HTTPS API origin or the path to a same-origin proxy such as `/api`. The frontend uses `GET /auth/me`, `GET /auth/google/login`, `GET /profile`, and `POST /auth/logout` relative to that base. The API owns the Google callback and the session cookie. A separate API origin needs credentialed CORS for the frontend origin. Keep Google secrets on the API server.

With this variable unset, Profile explains that sign-in is unavailable and Practice remains open to guests.

## Run SQL Server locally

Start Docker Desktop in Linux-container mode. On first setup, copy `.env.example` to an untracked root `.env` and set `WORDLE_GWC_DB_PASSWORD` to a strong local SQL Server password. From the repository root, run:

```powershell
docker compose up -d --wait db
docker compose run --rm db-init
docker compose run --rm db-migrate
```

Connect to `127.0.0.1,1433` with database `wordle-gwc` and user `sa` for local setup. Use the password from `.env`. Set `WORDLE_GWC_DB_PORT` if you need a different host port. The named volume keeps the database when the container is recreated. Run `docker compose stop db` to stop it.

## Apply the schema to Azure SQL

Open the `wordle-gwc` **database** in the Azure portal, select **Query editor**, and sign in as the database administrator. If network access was disabled at creation, enable **Selected networks** under the logical server’s **Networking** settings and allow only your current public IP for this setup session. Remove the temporary IP rule when finished. Run [001_player_accounts.sql](database/migrations/001_player_accounts.sql) as one batch. The migration records its version and can be run again safely.

Verify the migration with:

```sql
SELECT DB_NAME() AS database_name, version, applied_at
FROM dbo.schema_migrations
WHERE version = '001_player_accounts';
```

The initial migration creates players, provider identities, sessions, and pending OAuth login requests. Dates are stored in UTC. Session, state, and browser-token hashes use the 32 raw bytes of SHA-256. Game and score tables will be added with the gameplay backend.
