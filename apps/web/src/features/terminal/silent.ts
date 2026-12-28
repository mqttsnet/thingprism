import type { Terminal } from '@xterm/xterm'

/**
 * Programs ask their terminal things: where the cursor is, what kind it is, which colours it has. The
 * terminal in the page must not answer. What is shown again after a reconnect holds questions of long
 * ago, and two people who look would both answer: the program would take that for typing.
 */
export function answerNothing({ parser }: Terminal): void {
  const drop = () => true
  for (const prefix of [undefined, '?'] as const) {
    parser.registerCsiHandler({ prefix, final: 'n' }, drop)
    parser.registerCsiHandler({ prefix, intermediates: '$', final: 'p' }, drop)
  }
  for (const prefix of [undefined, '>', '='] as const) parser.registerCsiHandler({ prefix, final: 'c' }, drop)
  parser.registerCsiHandler({ final: 't' }, drop)
  parser.registerDcsHandler({ intermediates: '$', final: 'q' }, drop)
  // Colours are set with the same codes; only the question is dropped.
  for (const code of [4, 10, 11, 12]) parser.registerOscHandler(code, (data) => data.split(';').includes('?'))
}
