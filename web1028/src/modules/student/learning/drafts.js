export function readDraft(key) {
  if (!key) return null
  try { return JSON.parse(localStorage.getItem(key) || 'null') }
  catch { return null }
}

export function writeDraft(key, draft) {
  if (!key) return false
  try {
    if (draft === null) localStorage.removeItem(key)
    else localStorage.setItem(key, JSON.stringify(draft))
    return true
  } catch { return false }
}
