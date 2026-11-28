# Wordle Golf League — Rules

**Status:** Draft transcription of the league's existing house rules. Items marked **Needs league decision** are intentionally not invented.

## 1. Competition structure

- A **hole** is one Wordle-style puzzle played under that hole's starting-word rule.
- A **phase** contains three consecutive holes.
- A **round** is scheduled for 18 holes (six phases), but can continue beyond Hole 18 if the closing Skins condition has not been met.
- A **series** is best of five rounds: the first player to win three rounds wins the series.
- The player selecting the phase's common starting word rotates when a new phase begins.

## 2. Hole sequence

The following three-hole pattern repeats every phase:

| Hole in phase | Starting-word rule |
|---|---|
| 1 | **Pick common word:** the phase's designated player selects a common starting word for all players. |
| 2 | **Last word first:** start with the designated word from the preceding hole. **Needs league decision:** exact definition of “last word” (solution, last guess, or another word). |
| 3 | **Pick own word:** each player chooses their own starting word. |

The next phase begins with a different player choosing the common word. This pattern continues into any extra phases (Holes 19–21, 22–24, etc.).

## 3. Hole score (golf strokes relative to par)

| Result | Wordle attempts | Hole points |
|---|---:|---:|
| Albatross / hole in one | 1 | -3 |
| Eagle | 2 | -2 |
| Birdie | 3 | -1 |
| Par | 4 | 0 |
| Bogey | 5 | +1 |
| Double bogey | 6 | +2 |
| Did not finish | Unsolved | +3 |
| Cheat | Rule violation | +4 and a stern rebuke |

The **combined scoring system** is: **hole points + Skins points + eligible bonus points**. Lower (more negative) points are better. All awards for winning Skins and earning bonuses are negative points.

## 4. Skins

- The default Skins award is **-2 points** to the hole's winner.
- If a hole has no outright winner (a tie), **Jack wins**: no player receives that hole's Skins, and the Skins prize for the next hole increases by one point in magnitude (from -2 to -3, then -4, etc., for further consecutive ties).
- When an outright winner takes the accumulated Skins, they receive the current negative Skins award, and the next hole resets to the normal **-2**.
- **Needs league decision:** how to decide the hole winner if players have equal attempts but different speeds, and whether hole-winner determination uses raw guesses only or additional metrics.

### Example

| Hole | Result | Skins awarded | Next hole's Skins |
|---|---|---:|---:|
| 1 | Tie | None | -3 |
| 2 | Tie | None | -4 |
| 3 | Outright winner | -4 to winner | -2 |
| 4 | Outright winner | -2 to winner | -2 |

## 5. Bonuses

### 5.1 Speedle (-1 point)

- A Speedle bonus is available on **every odd-numbered hole before Hole 16** (1, 3, 5, …, 15).
- **Phinal Phase Phrenzy** begins on **Hole 16**: every hole from Hole 16 onward is a Speedle hole, including extra holes beyond Hole 18.
- An eligible Speedle award is **-1 point**.
- **Needs league decision:** the criterion for earning Speedle (fastest finish, completion before a threshold, etc.), what happens on a speed tie, and whether unsolved holes are eligible.

### 5.2 MFC — May Follow Clues (-1 point)

- Before Hole 16, MFC operates only on **weekends and public holidays**.
- Beginning with Hole 16, MFC is available on **every hole**, including extra holes.
- MFC rewards qualifying players who follow clues.
- For a **two-way tied win**, both winners receive **-1 point each** if they followed the clues.
- For a **three-way tie**, that hole's MFC award **rolls over to the next day's hole**. The rolled-over award is **-2 points for a clear winner** or **-1 point each for tied winners**.
- The original rules do not specify what happens after repeated three-way MFC ties across multiple days.
- **Needs league decision:** precise clue-following validity test, what defines an MFC winner, how normal outright wins are awarded, the tie-handling rule if the player count is not three, whether a rollover can be awarded on a normally ineligible weekday, and whether the phrase “next day's hole” means the next scheduled hole if play skips a day.

### 5.3 HMO — Hail Mary Option ×2 / ×3 / ×4

- HMO is available **on Hole 18 and not before**, and can also be used on **Holes 21, 24, …** when the round continues.
- A player taking HMO must **pick their own starting word** with repeated letters.
- A word containing a **double letter** qualifies for **2× the current Skins value**.
- A word containing a **triple letter** qualifies for **3× the current Skins value**.
- A word with **four occurrences of a letter**, or a **triple plus a double**, qualifies for **4× the current Skins value**.
- These are multipliers of the **current Skins prize**, including any rollover value; they are not multipliers of total hole points or bonuses.
- **Needs league decision:** whether HMO is only awarded if the opting-in player outright wins the hole; how multiple HMO players interact; whether a tied HMO attempt leaves Skins rolling over; and how letter-count patterns are validated when repeated groups overlap.

## 6. End of round and series

- The round is scheduled for 18 holes.
- **The round ends once the Skins are won on Hole 18 or a later hole.** A tie at Hole 18 does not end the round.
- If no player wins the Skins at Hole 18, play continues with Hole 19, starting **Phase 7**, using the normal three-hole phase pattern.
- HMO becomes available again at Hole 21, then Hole 24, and every third hole thereafter.
- A player may win a round without winning its final hole, **unless the round is a series decider**.
- In a **series-deciding round**, the player winning the series must also win the round's final hole.
- **Needs league decision:** how the round champion is calculated from cumulative points; whether a tie for lowest cumulative points requires a playoff; and what happens if the points leader does not win the last hole in a series decider (including whether the round continues).

## 7. Dates, locality, and fair play

- Weekend and public-holiday eligibility requires a league timezone and a holiday jurisdiction/calendar.
- All players must use the same authoritative hole date for bonus eligibility.
- The source rules specify a cheating score of +4 but do not define detection, adjudication, or any further sanction.

## 8. Questions to agree before automated league scoring

1. How exactly are Skins winners, Speedle winners, and MFC winners determined?
2. What is the precise meaning of “Last word first”?
3. What does “follow clues” mean operationally?
4. How do MFC carryovers behave after consecutive three-way ties?
5. What is the exact process for selecting a round champion from combined scores, especially for tied totals?
6. How does the final-hole requirement work in a series decider when the points leader did not win that hole?
7. How are multiple HMO declarations and tied HMO attempts handled?
8. Which timezone and public-holiday jurisdiction apply?

Until those questions are settled, show provisional results rather than silently making up outcomes.
