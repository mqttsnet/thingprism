/**
 * The last answer again while nothing it was worked out from has changed. For what every row of a long
 * list asks: each has its own `computed`, and without this each would work it out for itself.
 */
export function remember<Args extends readonly unknown[], Answer>(work: (...args: Args) => Answer): (...args: Args) => Answer {
  let last: { args: Args; answer: Answer } | undefined
  return (...args) => {
    if (!last || args.some((arg, i) => arg !== last!.args[i])) last = { args, answer: work(...args) }
    return last.answer
  }
}

/** A list by the ids of its entries, made once for each list. */
export function rememberById<T extends { id: string }>(): (list: readonly T[] | undefined) => ReadonlyMap<string, T> {
  return remember((list) => new Map((list ?? []).map((entry) => [entry.id, entry])))
}
