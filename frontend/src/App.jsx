import './App.css'

function App() {
  const league = null
  const mode = 'Practice'
  const guessesLeft = 6
  const maxGuesses = 6
  const headerRows = [
    { label: 'League', value: league },
    { label: 'Mode', value: mode },
    {
      label: 'Guesses left',
      value: guessesLeft != null && maxGuesses != null
        ? `${guessesLeft}/${maxGuesses}`
        : null,
    },
  ]

  const boardTiles = Array.from({ length: 30 }, (_, i) => i + 1)
  const keyboardRows = [
    'QWERTYUIOP'.split(''),
    'ASDFGHJKL'.split(''),
    ['Enter', ...'ZXCVBNM'.split(''), 'Delete'],
  ]

  return (
    <>
    <h1>Wordle Golf World Championship</h1>
    <div className="game-header">
      {headerRows
        .filter((row) => row.value != null)
        .map((row) => (
          <p key={row.label}>
            {row.label}: <strong>{row.value}</strong>
          </p>
        ))}
    </div>
      <div className="game-board">
        {boardTiles.map((num) => (
          <div key={num}></div>
        ))}
      </div>
      <div className="keyboard">
        {keyboardRows.map((row, rowIndex) => (
          <div className="keyboard-row" key={rowIndex}>
            {row.map((key) => (
              <button 
              type="button" 
              key={key}
              className={
                key === 'Enter' || key === 'Delete' 
                  ? 'key-wide' 
                  : 'key'
                }
              >
                {key}
              </button>
            ))}
          </div>
        ))}
      </div>
    </>
  )
}

export default App
