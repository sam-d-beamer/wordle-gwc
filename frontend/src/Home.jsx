const exampleGuesses = [
  { word: 'DRIVE', feedback: ['absent', 'correct', 'absent', 'absent', 'present'] },
  { word: 'SWING', feedback: ['absent', 'absent', 'absent', 'present', 'present'] },
  { word: 'GREEN', feedback: ['correct', 'correct', 'correct', 'correct', 'correct'] },
]

export default function Home() {
  return (
    <main className="home">
      <div className="home-intro">
        <h1 tabIndex={-1}>Wordle Golf <span>World Championship</span></h1>
        <p>Guess the five-letter word in six tries. Four guesses is par, and every guess under par takes a point off your score.</p>
        <a className="practice-link" href="#play/practice">Play a practice hole</a>
      </div>

      <figure className="example-hole">
        <figcaption>Example hole</figcaption>
        <div className="example-board" aria-hidden="true">
          {exampleGuesses.map(({ word, feedback }) =>
            Array.from(word, (letter, index) => (
              <span className="tile" key={`${word}-${index}`} data-feedback={feedback[index]}>
                {letter}
              </span>
            )),
          )}
        </div>
        <div className="example-result">
          <span>Solved in 3 guesses</span>
          <strong>Birdie · −1</strong>
        </div>
      </figure>
    </main>
  )
}
