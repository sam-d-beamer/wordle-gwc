# Wordle Golf League: Rules (Ruleset 2)

**Status:** In force. Replaces [Ruleset 1](RULESET_1.md), which was a draft. `backend/league_scoring.py` implements these rules.

## Objective

Win the best-of-five series by winning rounds. The lowest (most negative) score for a round wins that round. Except for a hole in one, to win the whole series you must also win the last hole of that round.

## Structure and daily play

- The **league** is the whole competition. A **series** is best of five rounds. A **round** has 18 or more holes, continuing beyond 18 if there is no clear winner.
- If no player has won three rounds after five, rounds continue until a player wins three. A 2-2-1 split can lead to seven rounds.
- Each day is a hole. A hole closes when everyone has finished, or at midnight in the league's timezone. Anyone who hasn't finished by then scores +3.
- Whoever creates the league chooses its words: the **NYT word of the day**, or **random words** picked by the server. A player can only be in one league that uses the word of the day. While that league has a series in play, the player's Daily is played there.
- Results stay hidden until the hole closes.
- From hole 18, a round ends on the first hole that one player wins outright, taking the skins, as long as one player then has the lowest score. It can end partway through a phase. If the hole is tied, or the lowest score is shared, play another hole.
- The lowest score wins the round, so a normal round can be won without winning its last hole.
- If a potential series winner does not win the last hole, play continues in Phinal Phase Phrenzy until that person wins a hole while leading, or someone overtakes them and wins.

## Phases and start words

A round has six or more phases of three holes each.

| Hole in phase | Start word |
|---|---|
| 1 | One nominated player chooses for everyone. Player 1 chooses in the first phase, player 2 in the second, and so on. |
| 2 | The solution to the previous hole. |
| 3 | Each player picks their own. |

Using the wrong required start word counts as not finished: +3.

## Scoring

| Guesses | Result | Points |
|---|---|---:|
| 1 | Hole in one | wins the series (recorded as -3) |
| 2 | Eagle | -2 |
| 3 | Birdie | -1 |
| 4 | Par | 0 |
| 5 | Bogey | +1 |
| 6 | Double bogey | +2 |
| Not finished | | +3 |

- The **hole winner** is the only player with the fewest guesses.
- If two or more players get a hole in one on the same hole, they all play a tiebreaker hole, each with their own start word. If it ties, they play another. The winner wins the series. Everyone else sits tiebreakers out, and tiebreakers score no points.
- A player's score adds guess-based points, skins, Speedle and May Follow Clues points. The parts are stored separately. Each hole shows them separately, and the standings show one total.

## Skins

- A hole with nothing carried over is worth -2 to the hole winner.
- With no clear winner, the skins carry to the next hole and grow by one: -2, -3, -4 and so on.
- Unclaimed skins reset at the end of a round.

## Speedle

- Played on holes 1, 3, 5 and so on, and on every hole from 16.
- The fastest solve earns -1, even with more guesses. Players tied on the fastest time each earn -1.
- A player who used the wrong required start word can't win it. If nobody eligible solves the hole, nobody does.
- Times are measured by the server, from a player's first guess to their last.

## May Follow Clues

- Available on weekends, on public holidays in the calendar chosen when the league was created (New South Wales by default), and on every hole from 16.
- Every player who follows the clues earns -1, whether or not they win the hole. They must finish the hole, solved or with all six guesses used, and use the right start word.
- Following clues means every guess keeps green letters in place, uses yellow letters in different positions, and doesn't reuse grey letters. If a guess had a grey duplicate of a green or yellow letter, later guesses use exactly as many copies as were green or yellow.
- If all players tie and all followed the clues, nobody earns the bonus and the next hole's is worth -2, whatever day it is. Each further such tie adds one: -3, -4 and so on.
- If all players tie but not all followed the clues, those who did are paid and nothing carries.
- A carried bonus resets at the end of a round.
- Not following clues only costs the bonus, in the final phase too. Golf points, skins and Speedle still count.

## Phinal Phase Phrenzy

Every hole from 16 onwards, including every extra hole, is Speedle and May Follow Clues.

## Hail Mary

On hole 18 and the last hole of each later phase (21, 24 and so on), the hole winner's skins are multiplied by the repeated letters in their start word. It applies automatically.

| Start word has | Skins |
|---|---:|
| Two of the same letter | ×2 |
| Three of the same letter, or two double letters | ×3 |
| Four of the same letter, or three of one and two of another (MAMMA) | ×4 |

## How the app settles what the rules leave open

- A day when nobody opens the league isn't a hole. The next hole is played the next time someone opens it.
- If the nominated player never picks a start word, the hole still closes at midnight and everyone scores +3.
- Someone who joins during a round plays from then on and has no score for earlier holes.
- In a word-of-the-day league, someone who has already played that day's word elsewhere sits the hole out without a score.
