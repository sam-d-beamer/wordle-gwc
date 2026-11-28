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
