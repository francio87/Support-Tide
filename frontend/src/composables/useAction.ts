import { ref } from 'vue'

/** Busy state and error of a form that talks to the server without vue-query. */
export function useAction() {
  const busy = ref(false)
  const error = ref('')
  async function run(action: () => Promise<void>) {
    busy.value = true
    error.value = ''
    try {
      await action()
    } catch (e) {
      error.value = (e as Error).message
    } finally {
      busy.value = false
    }
  }
  return { busy, error, run }
}
