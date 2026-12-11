// Every number here comes from the README or docs/comparison.md.

export const REPO = 'https://github.com/OgnjenAdzic28/hush'
export const INSTALL = 'curl -fsSL https://raw.githubusercontent.com/OgnjenAdzic28/hush/main/install.sh | sh'
export const SKILLS = 'npx skills add OgnjenAdzic28/hush --skill hush'

export type Bench = { name: string; ms: number; hidden: 'yes' | 'no' | 'mostly'; spaces: 'yes' | 'no' | 'mostly'; tokens: number }

export const BENCH: Bench[] = [
  { name: 'Hush', ms: 178, hidden: 'yes', spaces: 'yes', tokens: 972 },
  { name: 'agent-desktop', ms: 653, hidden: 'yes', spaces: 'no', tokens: 10514 },
  { name: 'cua-driver', ms: 1134, hidden: 'yes', spaces: 'mostly', tokens: 50397 },
  { name: 'Peekaboo', ms: 3506, hidden: 'no', spaces: 'no', tokens: 13847 },
  { name: 'open-computer-use', ms: 4297, hidden: 'yes', spaces: 'yes', tokens: 2654 },
]

/** A line of terminal text as coloured segments: [kind, text]. */
export type Seg = [kind: 'c' | 'r' | 's' | 'add' | 'chg' | 'h' | 'f' | 'd' | '', text: string]
export type Line = Seg[]

export const OBSERVE: Line[] = [
  [['c', '# TextEdit · window "Notes.rtf" 800x600 · focus t1']],
  [['r', 'e1'], ['', ' window '], ['s', '"Notes.rtf"']],
  [['', '  '], ['r', 'e2'], ['', ' toolbar']],
  [['', '    '], ['r', 'b1'], ['', ' button '], ['s', '"Bold"']],
  [['', '    '], ['r', 'p1'], ['', ' popup '], ['s', '"Font"'], ['', ' = '], ['s', '"Helvetica"']],
  [['', '  '], ['r', 't1'], ['', ' textarea = '], ['s', '"Meeting notes, 13 Nov. Ship the…"'], ['', ' (412 chars)']],
]

export const ACT: Line[] = [
  [['c', '# 2/2 steps · 0.09 s · settled in 31 ms']],
  [['chg', '~'], ['', ' '], ['r', 't1'], ['', ' textarea: (412 chars) → (418 chars)']],
  [['add', '+'], ['', ' '], ['r', 'e3'], ['', ' sheet '], ['s', '"Do you want to save changes?"']],
  [['add', '+'], ['', '   '], ['r', 'b2'], ['', ' button '], ['s', '"Save"']],
]

export const TOOLS: { say: string; cmd: Line }[] = [
  { say: 'Read a window as a short outline.', cmd: [['h', 'hush'], ['', ' observe TextEdit']] },
  { say: 'Run a batch of steps, get back what changed.', cmd: [['h', 'hush'], ['', ' act TextEdit '], ['s', `'type t1 " Done."'`], ['', ' '], ['s', `'key cmd+s'`]] },
  { say: 'Wait for the app, never for a timer.', cmd: [['h', 'hush'], ['', ' act Mail '], ['s', `'click b3'`], ['', ' '], ['s', `'wait text "Sent"'`]] },
  { say: 'Play keys on a millisecond schedule.', cmd: [['', 'printf '], ['s', `'0 tap a\\n120 tap s\\n'`], ['', ' | '], ['h', 'hush'], ['', ' timeline Piano -']] },
  { say: 'Look at pixels only when you need to.', cmd: [['h', 'hush'], ['', ' see Preview '], ['f', '--out'], ['', ' shot.jpg']] },
  { say: 'Hand the window to you for a sign-in.', cmd: [['h', 'hush'], ['', ' act Safari '], ['s', `'ask until gone sheet "Sign In" within 5m'`]] },
]
