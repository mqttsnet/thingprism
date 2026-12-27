import { shallowRef, watch, type Ref } from 'vue'

/**
 * The last value that was not empty. A drawer or sheet keeps showing its record while it closes,
 * though nothing is chosen any more.
 */
export function useLast<T>(value: () => T | null | undefined): Readonly<Ref<T | null>> {
  const last = shallowRef<T | null>(value() ?? null)
  watch(value, (next) => next != null && (last.value = next))
  return last
}
