import { onScopeDispose, ref } from 'vue'
import { useRouter } from 'vue-router'
import { fromStudentPage } from '../learning/navigation.js'
import { startPathQuiz } from './api.js'

export function useTaskQuiz() {
  const router = useRouter()
  const starting = ref(false), quizError = ref('')
  const keys = new Map()
  let active = true
  onScopeDispose(() => { active = false })

  async function openQuiz(quizId, from) {
    if (starting.value) return
    starting.value = true
    quizError.value = ''
    try {
      if (!keys.has(quizId)) keys.set(quizId, crypto.randomUUID())
      const result = await startPathQuiz(quizId, keys.get(quizId))
      keys.delete(quizId)
      if (!active) return
      await router.push(fromStudentPage({ path: '/student/quiz', query: { attemptId: result.attemptId } }, from))
    } catch (error) {
      quizError.value = error.message
    } finally {
      starting.value = false
    }
  }

  return { openQuiz, starting, quizError }
}
