// Pure logic behind the hero desk: reading a visitor's task and running a calculator.

export type Task =
  | { kind: 'calc'; keys: string[] }
  | { kind: 'note'; text: string }

const OP: Record<string, string> = { '+': '+', '-': '−', '−': '−', '*': '×', x: '×', '×': '×', '/': '÷', '÷': '÷' }

/** Arithmetic goes to the calculator; anything else becomes a line in the agent's notes. */
export function parseTask(raw: string): Task | null {
  const text = raw.trim()
  if (!text) return null
  const sum = text
    .toLowerCase()
    .replace(/^(what'?s|what is|calculate|calc|compute)\s+/, '')
    .replace(/[\s?=,]/g, '')
  if (/^\d[\d.+\-−*x×/÷]*\d$/.test(sum) && /[+\-−*x×/÷]/.test(sum) && sum.length <= 24) {
    return { kind: 'calc', keys: [...sum].map(c => OP[c] ?? c) }
  }
  const note = text.replace(/^(write|note|add)\s*:?\s*/i, '').slice(0, 60)
  return note ? { kind: 'note', text: note[0].toUpperCase() + note.slice(1) } : null
}

export type Calc = { a: number | null; op: string; cur: string; fresh: boolean }
export const CALC0: Calc = { a: null, op: '', cur: '0', fresh: true }

export const fmt = (n: number) => (Number.isFinite(n) ? n.toLocaleString('en-US', { maximumFractionDigits: 6 }) : 'Error')
const apply = (a: number, op: string, b: number) => (op === '+' ? a + b : op === '−' ? a - b : op === '×' ? a * b : a / b)

/** One key press, the way a pocket calculator chains operators left to right. */
export function press(s: Calc, k: string): Calc {
  if (k === 'AC') return CALC0
  if (/[\d.]/.test(k)) {
    const cur = s.fresh ? (k === '.' ? '0.' : k) : s.cur === '0' && k !== '.' ? k : s.cur + k
    return { ...s, cur, fresh: false }
  }
  const b = Number(s.cur)
  const acc = s.a !== null && s.op && !s.fresh ? apply(s.a, s.op, b) : s.a !== null && s.op ? s.a : b
  if (k === '=') return { a: null, op: '', cur: String(acc), fresh: true }
  return { a: acc, op: k, cur: String(acc), fresh: true }
}

export const display = (s: Calc) => (s.cur.endsWith('.') ? s.cur : fmt(Number(s.cur)))
