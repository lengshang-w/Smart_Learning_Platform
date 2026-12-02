const PREFIX = 'teacher-selection:v1:'
const fields = ['categoryId', 'courseId', 'sectionId']
const clean = value => Object.fromEntries(fields.map(field => [field,
  typeof value?.[field] === 'string' && value[field].length <= 256 ? value[field] : '']))

export function clearTeacherSelections(storage = () => globalThis.sessionStorage) {
  try {
    const target = storage()
    for (const key of Object.keys(target)) if (key.startsWith(PREFIX)) target.removeItem(key)
  } catch { /* Selection memory is optional when browser storage is unavailable. */ }
}

export function createTeacherSelection(userId, page, storage = () => globalThis.sessionStorage) {
  const key = PREFIX + encodeURIComponent(userId || '') + ':' + page
  function read() {
    try { return clean(userId ? JSON.parse(storage().getItem(key) || '{}') : {}) }
    catch { return clean({}) }
  }
  function save(value) {
    try { if (userId) storage().setItem(key, JSON.stringify(clean(value))) }
    catch { /* Do not block normal page operations when storage is unavailable. */ }
  }
  function category(query, categories) {
    const remembered = read()
    const requested = query.categoryId !== undefined ? query.categoryId : remembered.categoryId
    const id = typeof requested === 'string' && categories.some(item => item.categoryId === requested) ? requested : ''
    save({ ...remembered, categoryId: id, ...(id !== remembered.categoryId ? { courseId: '', sectionId: '' } : {}) })
    return id
  }
  return { read, save, category }
}
