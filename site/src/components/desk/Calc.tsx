import { useRef, useState } from 'react'
import { Cursor, Roll, Tag, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const KEYS = ['AC', '±', '%', '÷', '7', '8', '9', '×', '4', '5', '6', '−', '1', '2', '3', '+', '0', '.', '=']
const OPS = new Set(['÷', '×', '−', '+', '='])
const RUNS = ['128×12=', '3600÷24=', '99+178=', '42×42=']

const fmt = (n: number) => n.toLocaleString('en-US', { maximumFractionDigits: 6 })
const apply = (a: number, op: string, b: number) => (op === '+' ? a + b : op === '−' ? a - b : op === '×' ? a * b : a / b)

/** Agent 2 works sums on a calculator, one real key press at a time. */
export function Calc(rig: Rig) {
  const p = usePilot(rig.screen, [52, 28])
  const keys = useRef<Record<string, HTMLSpanElement | null>>({})
  const st = useRef({ a: 0, op: '', cur: '0', fresh: true })
  const [shown, setShown] = useState(rig.reduce ? { line: '128×12', value: '1,536' } : { line: '', value: '0' })
  const [hit, setHit] = useState('')

  const press = (k: string) => {
    const s = st.current
    if (k === 'AC') { st.current = { a: 0, op: '', cur: '0', fresh: true }; setShown({ line: '', value: '0' }); return }
    if (k === '=') {
      const r = apply(s.a, s.op, Number(s.cur))
      setShown({ line: `${fmt(s.a)}${s.op}${fmt(Number(s.cur))}`, value: fmt(r) })
      st.current = { a: r, op: '', cur: String(r), fresh: true }
      return
    }
    if (OPS.has(k)) { st.current = { ...s, a: Number(s.cur), op: k, fresh: true }; setShown({ line: `${fmt(Number(s.cur))}${k}`, value: fmt(Number(s.cur)) }); return }
    const cur = s.fresh || s.cur === '0' ? k : s.cur + k
    st.current = { ...s, cur, fresh: false }
    setShown(v => ({ ...v, value: fmt(Number(cur)) }))
  }

  useScript(async pause => {
    await pause(1900)
    for (;;) {
      for (const run of RUNS) {
        rig.log(2, `click ${run.length} keys "${run}"`, ms(38))
        for (const k of run) {
          await p.moveTo(keys.current[k] ?? null, 0.5, 0.55, 1.9)
          await p.click()
          press(k); setHit(k)
          await pause(110)
          setHit('')
          await pause(jitter(120))
        }
        await pause(1900)
        await p.moveTo(keys.current.AC ?? null, 0.5, 0.55, 1.6)
        await p.click()
        press('AC'); setHit('AC'); await pause(110); setHit('')
        await pause(500)
      }
    }
  }, rig)

  return (
    <>
      <Win dark title="" tag={<Tag>agent 2</Tag>} delay={0.25} className="left-[43%] top-[6%] w-[16.5%]">
        <div className="px-[1.2cqw] pb-[.6cqw] pt-[1.4cqw] text-right">
          <div className="h-[1.6cqw] font-mono text-[1.05cqw] text-[#8c8998]">{shown.line}</div>
          <div className="truncate text-[3cqw] font-light leading-[1.1] tracking-[-0.03em] text-white tabular-nums"><Roll value={shown.value} /></div>
        </div>
        <div className="grid grid-cols-4 gap-[.5cqw] px-[1cqw] pb-[1cqw]">
          {KEYS.map(k => (
            <span
              key={k}
              ref={el => { keys.current[k] = el }}
              className={`grid h-[2.9cqw] place-items-center rounded-full text-[1.25cqw] font-medium transition-[transform,filter] duration-150 ease-out ${k === '0' ? 'col-span-2' : ''} ${OPS.has(k) ? 'bg-paper text-ink' : k === 'AC' || k === '±' || k === '%' ? 'bg-[#55545c] text-white' : 'bg-[#3a393f] text-white'} ${hit === k ? `scale-[.92] ${OPS.has(k) ? 'brightness-[.8]' : 'brightness-[1.45]'}` : ''}`}
            >
              {k}
            </span>
          ))}
        </div>
      </Win>
      <Cursor pilot={p} label="agent 2" />
    </>
  )
}
