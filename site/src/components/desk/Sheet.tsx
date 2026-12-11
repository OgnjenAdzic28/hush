import { useRef, useState, type ReactNode } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Cursor, Money, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const cell = 'flex h-[2.7cqw] items-center border-b border-r border-desk-line px-[.9cqw]'
const gutter = `${cell} justify-center bg-desk-cell text-[.95cqw] text-desk-3`
const ROWS = [['Taxi to airport', 38.2], ['Hotel, 2 nights', 212], ['Team lunch', 64.5], ['Figma', 15]] as const
const fmt = (v: number) => v.toFixed(2)

/** Agent 3 turns the receipts folder into an expense report, then exports it to the desktop. */
export function Sheet(rig: Rig) {
  const p = usePilot(rig.screen, [82, 30])
  const cells = useRef<(HTMLDivElement | null)[]>([])
  const [vals, setVals] = useState<string[]>(() => ROWS.map(([, v]) => (rig.reduce ? fmt(v) : '')))
  const [done, setDone] = useState(rig.reduce ? ROWS.length : 0)
  const [active, setActive] = useState(-1)
  const [exports, setExports] = useState(rig.reduce ? 1 : 0)
  const total = ROWS.slice(0, done).reduce((s, [, v]) => s + v, 0)

  useScript(async pause => {
    await pause(650)
    for (;;) {
      rig.log(3, 'observe Finder "Receipts"', ms(26))
      await pause(250)
      for (const [i, [, v]] of ROWS.entries()) {
        await p.moveTo(cells.current[i] ?? null, 0.7, 0.5, 1.3)
        await p.click()
        setActive(i)
        const s = fmt(v)
        rig.log(3, `type b${i + 2} "${s}" key return`, ms(22))
        for (let n = 1; n <= s.length; n++) {
          setVals(vs => vs.map((x, j) => (j === i ? s.slice(0, n) : x)))
          await pause(jitter(100))
        }
        await pause(180)
        setDone(i + 1)
        await pause(jitter(300))
      }
      setActive(-1)
      await p.moveTo(cells.current[ROWS.length] ?? null, 0.3, 0.5, 0.8)
      await pause(500)
      rig.log(3, 'menu File > Export as PDF', ms(34))
      await pause(300)
      setExports(n => n + 1)
      await pause(2200)
      rig.log(3, 'key delete b2:b5', ms(16))
      // Clear bottom-up, a row at a time, so the reset reads as the agent's own action.
      for (let i = ROWS.length - 1; i >= 0; i--) {
        setVals(vs => vs.map((x, j) => (j === i ? '' : x))); setDone(i)
        await pause(90)
      }
      await pause(400)
    }
  }, rig)

  return (
    <>
      <Win title="Expenses Dec.xlsx" tag={<Tag>agent 3</Tag>} delay={0.1} className="left-[62.5%] top-[11%] w-[34%]">
        <div className="grid grid-cols-[2.4cqw_1.7fr_1fr] text-[1.15cqw] text-desk-fg">
          {['', 'A', 'B'].map((h, i) => <div key={i} className={gutter.replace('h-[2.7cqw]', 'h-[2.1cqw]')}>{h}</div>)}
          <div className={gutter}>1</div>
          <div className={`${cell} font-semibold`}>Receipt</div>
          <div className={`${cell} justify-end font-semibold`}>Amount</div>
          {ROWS.map(([name], i) => (
            <Row key={name} n={i + 2} name={name}>
              <div ref={el => { cells.current[i] = el }} className={`${cell} relative justify-end tabular-nums`}>
                {vals[i] && <>$<Typed text={vals[i]} /></>}
                {active === i && <motion.span layoutId="sheet-sel" transition={{ type: 'spring', stiffness: 500, damping: 36 }} className="absolute inset-[-1px] rounded-[.2cqw] border-[.2cqw] border-ink" />}
              </div>
            </Row>
          ))}
          <div className={gutter}>6</div>
          <div className={`${cell} font-semibold`}>Total</div>
          <div ref={el => { cells.current[ROWS.length] = el }} className={`${cell} justify-end font-semibold tabular-nums`}>
            <Money value={total} />
          </div>
        </div>
        <div className="flex items-center gap-[.6cqw] px-[.9cqw] py-[.6cqw] font-mono text-[.95cqw] text-desk-3">
          <span className="rounded-[.3cqw] bg-desk-chip px-[.5cqw]">fx</span> =SUM(B2:B5)
        </div>
      </Win>

      {/* The exported report lands on the desktop, and bounces again on every later export. */}
      <AnimatePresence>
        {exports > 0 && (
          <motion.div
            key={exports}
            initial={exports === 1 ? { y: -24, scale: 0.5, opacity: 0, filter: 'blur(6px)' } : { y: -6, scale: 0.92 }}
            animate={{ y: 0, scale: 1, opacity: 1, filter: 'blur(0px)' }}
            transition={{ type: 'spring', stiffness: 380, damping: 15, opacity: { duration: 0.2 }, filter: { duration: 0.3 } }}
            className="absolute left-[6.5%] top-[57%] flex w-[9cqw] flex-col items-center gap-[.5cqw]"
          >
            <span data-desk="pdf" className="relative block h-[5.4cqw] w-[4.3cqw] rounded-[.5cqw] bg-white shadow-[0_0_0_.5px_rgba(17,17,20,.15),0_.6cqw_1.2cqw_-.4cqw_rgba(0,0,0,.25)]">
              {[24, 38, 52].map(t => <span key={t} className="absolute left-[18%] h-[.35cqw] w-[64%] rounded-full bg-[#e2dfd7]" style={{ top: `${t}%` }} />)}
              <span className="absolute bottom-[10%] left-[18%] rounded-[.2cqw] bg-[#111114] px-[.3cqw] text-[.65cqw] font-semibold leading-[1.4] text-white">PDF</span>
            </span>
            <span className="whitespace-nowrap rounded-[.4cqw] bg-surface/70 px-[.5cqw] text-[1cqw] font-medium text-desk-fg">Expenses Dec.pdf</span>
          </motion.div>
        )}
      </AnimatePresence>
      <Cursor pilot={p} label="agent 3" />
    </>
  )
}

function Row({ n, name, children }: { n: number; name: string; children: ReactNode }) {
  return (
    <>
      <div className={gutter}>{n}</div>
      <div className={`${cell} min-w-0`}><span className="truncate">{name}</span></div>
      {children}
    </>
  )
}
