import { useRef, useState, type ReactNode } from 'react'
import { motion } from 'motion/react'
import { Cursor, Tag, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const cell = 'flex h-[2.7cqw] items-center border-b border-r border-[#ecebe6] px-[.9cqw]'
const ROWS = [['Hosting', 48], ['Domain', 0], ['Design', 120], ['Coffee', 36]] as const

/** Agent 3 fills in a budget, and the total keeps up. */
export function Sheet(rig: Rig) {
  const p = usePilot(rig.screen, [82, 30])
  const cells = useRef<(HTMLDivElement | null)[]>([])
  const [vals, setVals] = useState<string[]>(() => ROWS.map(([, v]) => (rig.reduce ? String(v) : '')))
  const [done, setDone] = useState(rig.reduce ? ROWS.length : 0)
  const [active, setActive] = useState(-1)
  const total = ROWS.slice(0, done).reduce((s, [, v]) => s + v, 0)

  useScript(async pause => {
    await pause(2600)
    for (;;) {
      rig.log(3, 'observe Budget', ms(19))
      await pause(400)
      for (const [i, [, v]] of ROWS.entries()) {
        await p.moveTo(cells.current[i] ?? null, 0.7, 0.5, 1.3)
        await p.click()
        setActive(i)
        rig.log(3, `type b${i + 2} "${v}" key return`, ms(22))
        const s = String(v)
        for (let n = 1; n <= s.length; n++) {
          setVals(vs => vs.map((x, j) => (j === i ? s.slice(0, n) : x)))
          await pause(jitter(120))
        }
        await pause(180)
        setDone(i + 1)
        await pause(jitter(500))
      }
      setActive(-1)
      await p.moveTo(cells.current[ROWS.length] ?? null, 0.3, 0.5, 0.8)
      await pause(3600)
      rig.log(3, 'key delete b2:b5', ms(16))
      setVals(ROWS.map(() => '')); setDone(0)
      await pause(900)
    }
  }, rig)

  return (
    <>
      <Win title="Budget" tag={<Tag>agent 3</Tag>} className="left-[62.5%] top-[11%] w-[34%]">
        <div className="grid grid-cols-[2.4cqw_1fr_1fr] text-[1.15cqw] text-[#2b2a33]">
          {['', 'A', 'B'].map((h, i) => <div key={i} className={`${cell.replace('h-[2.7cqw]', 'h-[2.1cqw]')} justify-center bg-[#f5f4f1] text-[.95cqw] text-[#8a8892]`}>{h}</div>)}
          <div className={`${cell} justify-center bg-[#f5f4f1] text-[.95cqw] text-[#8a8892]`}>1</div>
          <div className={`${cell} font-semibold`}>Item</div>
          <div className={`${cell} justify-end font-semibold`}>Cost</div>
          {ROWS.map(([name], i) => (
            <Row key={name} n={i + 2} name={name}>
              <div ref={el => { cells.current[i] = el }} className={`${cell} relative justify-end tabular-nums`}>
                {vals[i] && `$${vals[i]}`}
                {active === i && <motion.span layoutId="sheet-sel" transition={{ type: 'spring', stiffness: 500, damping: 36 }} className="absolute inset-[-1px] rounded-[.2cqw] border-[.2cqw] border-violet" />}
              </div>
            </Row>
          ))}
          <div className={`${cell} justify-center bg-[#f5f4f1] text-[.95cqw] text-[#8a8892]`}>6</div>
          <div className={`${cell} font-semibold`}>Total</div>
          <div ref={el => { cells.current[ROWS.length] = el }} className={`${cell} justify-end font-semibold tabular-nums`}>
            <motion.span key={total} initial={{ color: total ? '#6d4aff' : '#2b2a33' }} animate={{ color: '#2b2a33' }} transition={{ duration: 0.9 }}>${total}</motion.span>
          </div>
        </div>
        <div className="flex items-center gap-[.6cqw] px-[.9cqw] py-[.6cqw] font-mono text-[.95cqw] text-[#8a8892]">
          <span className="rounded-[.3cqw] bg-[#f0eee9] px-[.5cqw]">fx</span> =SUM(B2:B5)
        </div>
      </Win>
      <Cursor pilot={p} label="agent 3" />
    </>
  )
}

function Row({ n, name, children }: { n: number; name: string; children: ReactNode }) {
  return (
    <>
      <div className={`${cell} justify-center bg-[#f5f4f1] text-[.95cqw] text-[#8a8892]`}>{n}</div>
      <div className={cell}>{name}</div>
      {children}
    </>
  )
}
