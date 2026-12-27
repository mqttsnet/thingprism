import { onScopeDispose } from 'vue'

/** Do something again and again while the component is there and the page is looked at. */
export function useIntervalFn(work: () => void, everyMs: number): void {
  const timer = setInterval(() => {
    if (!document.hidden) work()
  }, everyMs)
  onScopeDispose(() => clearInterval(timer))
}
