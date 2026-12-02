import katex from 'katex'

function escaped(text, index) {
  let slashes = 0
  while (index > 0 && text[--index] === '\\') slashes++
  return slashes % 2 === 1
}

function closing(text, delimiter, from) {
  let index = text.indexOf(delimiter, from)
  while (index !== -1 && escaped(text, index)) index = text.indexOf(delimiter, index + delimiter.length)
  return index
}

// Parse code before math, and math before emphasis. LaTeX backslashes and
// matrix line breaks must reach KaTeX unchanged. Ordinary text stays escaped
// by Vue; only KaTeX's own output is inserted as HTML.
export function answerTokens(text, depth = 0) {
  const tokens = []
  let plain = '', index = 0
  const flush = () => { if (plain) tokens.push({ type: 'text', text: plain }); plain = '' }
  while (index < text.length) {
    const start = index
    if (text.startsWith('```', index)) {
      const end = text.indexOf('```', index + 3)
      flush()
      tokens.push({ type: 'pre', text: text.slice(index + 3, end === -1 ? text.length : end).replace(/^[\w+-]*\r?\n/, '') })
      index = end === -1 ? text.length : end + 3
      continue
    }
    if (text[index] === '`' && !escaped(text, index)) {
      const end = text.indexOf('`', index + 1)
      if (end !== -1 && !text.slice(index + 1, end).includes('\n')) {
        flush(); tokens.push({ type: 'code', text: text.slice(index + 1, end) }); index = end + 1; continue
      }
    }
    const pair = !escaped(text, index) && (
      text.startsWith('$$', index) ? ['$$', '$$', true] :
      text.startsWith('\\[', index) ? ['\\[', '\\]', true] :
      text.startsWith('\\(', index) ? ['\\(', '\\)', false] :
      text[index] === '$' && !/\s/.test(text[index + 1] || ' ') ? ['$', '$', false] : null)
    if (pair) {
      const [open, close, display] = pair
      const end = closing(text, close, index + open.length)
      const formula = end === -1 ? '' : text.slice(index + open.length, end)
      if (end !== -1 && formula.trim() && (display || !formula.includes('\n'))) {
        flush()
        const original = text.slice(start, end + close.length)
        try {
          const html = katex.renderToString(formula, { displayMode: display, throwOnError: true,
            trust: false, strict: 'ignore', maxExpand: 1000, maxSize: 20, macros: {} })
          tokens.push({ type: 'math', display, html })
        } catch { tokens.push({ type: 'text', text: original }) }
        index = end + close.length
        continue
      }
    }
    if (depth < 8 && text.startsWith('**', index) && !escaped(text, index)) {
      const end = closing(text, '**', index + 2)
      if (end > index + 2) {
        flush(); tokens.push({ type: 'strong', children: answerTokens(text.slice(index + 2, end), depth + 1) })
        index = end + 2; continue
      }
    }
    if (text.startsWith('\\$', index) && !escaped(text, index)) { plain += '$'; index += 2 }
    else { plain += text[index]; index++ }
  }
  flush()
  return tokens
}
