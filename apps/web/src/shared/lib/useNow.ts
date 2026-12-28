import { onScopeDispose, ref, type Ref } from 'vue'

/** The time, kept current, for texts such as 「2 小时后重置」. */
export function useNow(everyMs = 30_000): Readonly<Ref<Date>> {
  const now = ref(new Date())
  const timer = setInterval(() => (now.value = new Date()), everyMs)
  onScopeDispose(() => clearInterval(timer))
  return now
}
