export function questionOptions(question) {
  const value = question.options
  if (Array.isArray(value)) return value.map((option, index) => {
    const letter = String.fromCharCode(65 + index)
    return typeof option === 'object' && option !== null
      ? { id: option.option_id ?? option.optionId ?? option.id ?? option.key ?? option.label ?? letter,
          label: option.label || option.key || option.id || letter,
          text: option.text ?? option.content ?? option.value ?? JSON.stringify(option) }
      : { id: letter, label: letter, text: String(option) }
  })
  if (value && typeof value === 'object') return Object.entries(value).map(([label, text]) => (
    { id: label, label, text: typeof text === 'object' ? JSON.stringify(text) : text }
  ))
  return typeof value === 'string' ? [{ id: '', label: '', text: value }] : []
}

export function questionAnswer(question, options = questionOptions(question)) {
  const ids = question.correctOptionIds ?? question.answer?.correct_option_ids
  if (Array.isArray(ids)) return ids.map(id => options.find(option => option.id === id)?.label ?? String(id)).join('、')
  const answer = question.answer
  if (answer == null) return ''
  if (Array.isArray(answer)) return answer.join('、')
  return typeof answer === 'object' ? JSON.stringify(answer) : String(answer)
}
