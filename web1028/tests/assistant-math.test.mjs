import test from 'node:test'
import assert from 'node:assert/strict'
import { answerTokens } from '../src/modules/assistant/answerTokens.js'

test('renders all four delimiters and math inside emphasis', () => {
  const tokens = answerTokens(String.raw`$A^{-1}$ $$A A^{-1}=I$$ \(x_1\) \[\frac{1}{2}\] **条件 $n>0$**`)
  const maths = tokens.filter(token => token.type === 'math')
  assert.equal(maths.length, 4)
  assert.deepEqual(maths.map(token => token.display), [false, true, false, true])
  assert.ok(maths.every(token => token.html.includes('katex')))
  assert.equal(tokens.find(token => token.type === 'strong').children[1].type, 'math')
})

test('renders actual inverse-matrix answer syntax including augmented matrices and Chinese text', () => {
  for (const formula of [String.raw`A \cdot A^{-1}=I`, String.raw`\mathbf{x}_1,\dots,\mathbf{x}_n`,
    String.raw`\begin{bmatrix}1&2&3\\0&1&4\\5&6&0\end{bmatrix}`,
    String.raw`\left[\begin{array}{ccc|ccc}1&2&3&1&0&0\\0&1&4&0&1&0\\5&6&0&0&0&1\end{array}\right]`,
    String.raw`\text{新的右边}=E_{total}I=A^{-1}`]) {
    const tokens = answerTokens(`$$${formula}$$`)
    assert.equal(tokens[0].type, 'math', formula)
    assert.ok(tokens[0].html.includes('<math'))
  }
})

test('preserves code blocks and inline code without rendering their formulas', () => {
  const tokens = answerTokens('```latex\n$$A^{-1}$$\n``` and `$x$` and $y$')
  assert.equal(tokens[0].type, 'pre')
  assert.equal(tokens[0].text, '$$A^{-1}$$\n')
  assert.equal(tokens.find(token => token.type === 'code').text, '$x$')
  assert.equal(tokens.filter(token => token.type === 'math').length, 1)
  assert.equal(answerTokens('```latex\n$x$')[0].type, 'pre')
})

test('invalid or unfinished formulas remain literal without preventing later math', () => {
  const tokens = answerTokens(String.raw`$$\notARealCommand{x}$$ and $y$`)
  assert.equal(tokens[0].type, 'text')
  assert.equal(tokens[0].text, String.raw`$$\notARealCommand{x}$$`)
  assert.equal(tokens.at(-1).type, 'math')
  assert.ok(answerTokens('unfinished $$A^{-1}').every(token => token.type !== 'math'))
})

test('ordinary HTML stays text and untrusted LaTeX cannot insert links or images', () => {
  const text = '<img src=x onerror=alert(1)>'
  assert.deepEqual(answerTokens(text), [{ type: 'text', text }])
  for (const formula of [String.raw`\href{javascript:alert(1)}{click}`, String.raw`\includegraphics{https://example.invalid/image}`]) {
    const output = answerTokens(`$$${formula}$$`).map(token => token.html || '').join('')
    assert.doesNotMatch(output, /<a\b|<img\b|href="javascript:/)
  }
})

test('escaped dollars and matrix backslashes are handled independently', () => {
  const tokens = answerTokens(String.raw`价格 \$10；$A^{-1}$`)
  assert.equal(tokens[0].text, '价格 $10；')
  assert.equal(tokens[1].type, 'math')
})
