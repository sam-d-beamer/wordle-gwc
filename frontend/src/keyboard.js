const feedbackRank = { absent: 1, present: 2, correct: 3 }

export function getKeyboardFeedback(guesses) {
  const letters = {}

  for (const { word, feedback } of guesses) {
    for (const [index, letter] of [...word].entries()) {
      const previous = letters[letter]
      if (!previous || feedbackRank[feedback[index]] > feedbackRank[previous]) {
        letters[letter] = feedback[index]
      }
    }
  }

  return letters
}

export function getGameKey(event) {
  if (event.ctrlKey || event.altKey || event.metaKey || event.isComposing) {
    return null
  }

  if (event.key === 'Enter') return 'Enter'
  if (event.key === 'Backspace' || event.key === 'Delete') return 'Delete'
  if (/^[a-z]$/i.test(event.key)) return event.key.toLowerCase()

  return null
}
