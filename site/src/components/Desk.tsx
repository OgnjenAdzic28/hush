import { useEffect, useRef, useState, type ReactNode } from 'react'
import { AnimatePresence, motion, useAnimate, useReducedMotion } from 'motion/react'

// The brand's agent cursor (cursor_art.rs), tip at the origin.
const ARROW =
  'M6.15,5.95L2.20,2.13A1.3,1.3 0 0 0 0.00,3.07L0.00,13.23A1.5,1.5 0 0 0 2.50,14.34L3.38,13.55A0.7,0.7 0 0 1 4.49,13.79L6.31,17.99A1,1 0 0 0 7.61,18.51L8.38,18.19A1,1 0 0 0 8.91,16.88L7.21,12.87A0.7,0.7 0 0 1 7.86,11.90L8.59,11.90A1.5,1.5 0 0 0 9.64,9.32Z'

type LogLine = { cmd: string; out: ReactNode[] }

const sleep = (ms: number) => new Promise(r => setTimeout(r, ms))

const L = {
  observe: { cmd: 'hush observe TextEdit', out: [<span className="text-[#77757f]"># window "Notes.rtf" · focus t1</span>, <><span className="text-[#9db4ff]">t1</span> textarea = "Meeting notes, 13 Nov…"</>] },
  act: { cmd: `hush act TextEdit 'type t1 " Done."' 'key cmd+s'`, out: [<span className="text-[#77757f]"># 2/2 steps · settled in 31 ms</span>, <><span className="text-[#9fd48f]">+</span> <span className="text-[#9db4ff]">e3</span> sheet "Do you want to save changes?"</>] },
  save: { cmd: `hush act TextEdit 'click b2'`, out: [<span className="text-[#77757f]"># 1/1 steps · settled</span>, <><span className="text-[#9fd48f]">-</span> <span className="text-[#9db4ff]">e3</span> sheet</>] },
} satisfies Record<string, LogLine>

/** A small desktop: an agent edits TextEdit in the background while "your app" stays in front. */
export function Desk() {
  const reduce = useReducedMotion()
  const screen = useRef<HTMLDivElement>(null)
  const area = useRef<HTMLDivElement>(null)
  const saveBtn = useRef<HTMLSpanElement>(null)
  const [cursor, animateCursor] = useAnimate<HTMLDivElement>()
  const [typed, setTyped] = useState('')
  const [caret, setCaret] = useState(false)
  const [sheet, setSheet] = useState(false)
  const [pressed, setPressed] = useState(false)
  const [log, setLog] = useState<{ cmd: string; shown: number; out: ReactNode[] }>({ cmd: '', shown: 0, out: [] })

  useEffect(() => {
    if (reduce) {
      setTyped(' Done.')
      setLog({ cmd: L.act.cmd, shown: L.act.cmd.length, out: L.act.out })
      return
    }
    let alive = true
    const go = async (el: HTMLElement | null, fx = 0.5, fy = 0.5) => {
      const s = screen.current?.getBoundingClientRect(), r = el?.getBoundingClientRect()
      if (!s || !r || !cursor.current) return
      await animateCursor(cursor.current, { x: r.left - s.left + r.width * fx, y: r.top - s.top + r.height * fy }, { type: 'spring', stiffness: 70, damping: 16, mass: 0.9 })
    }
    const click = async () => {
      if (!cursor.current) return
      await animateCursor(cursor.current, { scale: [1, 0.82, 1] }, { duration: 0.22 })
    }
    const type = async (line: LogLine) => {
      for (let i = 1; i <= line.cmd.length && alive; i += 2) {
        setLog({ cmd: line.cmd, shown: i, out: [] })
        await sleep(16)
      }
      setLog({ cmd: line.cmd, shown: line.cmd.length, out: [] })
    }
    const result = (line: LogLine) => alive && setLog({ cmd: line.cmd, shown: line.cmd.length, out: line.out })

    ;(async () => {
      while (alive) {
        setTyped(''); setSheet(false); setLog({ cmd: '', shown: 0, out: [] })
        await go(area.current, 0.72, 0.85); await sleep(500)
        await type(L.observe); await sleep(250); result(L.observe); await sleep(1300)
        if (!alive) break
        await type(L.act); await sleep(150)
        await go(area.current, 0.6, 0.5); await click()
        setCaret(true)
        for (const ch of ' Done.') { if (!alive) break; setTyped(t => t + ch); await sleep(75) }
        await sleep(220); setSheet(true); result(L.act); await sleep(1500)
        setCaret(false)
        if (!alive) break
        await type(L.save)
        await go(saveBtn.current); await click()
        setPressed(true); await sleep(150); setPressed(false); setSheet(false)
        result(L.save); await sleep(2600)
      }
    })()
    return () => { alive = false }
  }, [reduce, animateCursor, cursor])

  return (
    <div className="desk relative grid h-full min-h-[520px] place-items-center overflow-hidden rounded-[22px] bg-[#e6e2d8] max-[1080px]:min-h-0 max-[1080px]:py-6 max-sm:rounded-[18px]">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgba(17,17,20,.07)_1px,transparent_0)] bg-[size:22px_22px]" />
      <div ref={screen} className="group relative aspect-[16/11] w-full">
        {/* TextEdit */}
        <div className="win left-[6%] top-[9%] h-[70%] w-[58%]">
          <div className="titlebar"><i /><i /><i /><b>Notes.rtf</b></div>
          <div className="flex gap-[.8cqw] border-b border-[#ecebe6] px-[1.2cqw] py-[.9cqw]">
            {['B', 'Helvetica', '12'].map((t, i) => (
              <span key={t} className={`rounded-[.5cqw] bg-[#ecebe8] px-[.9cqw] py-[.3cqw] text-[1.2cqw] text-[#55535c] ${i === 0 ? 'font-semibold' : ''}`}>{t}</span>
            ))}
          </div>
          <div ref={area} className="px-[2.4cqw] py-[2cqw] text-[1.55cqw] leading-[1.6] text-[#2b2a33]">
            Meeting notes, 13 Nov.<br />Ship the release on Friday.
            <span className="whitespace-pre">{typed}</span>
            {caret && <span className="inline-block h-[1.1em] w-[1.5px] animate-pulse bg-[#2b2a33] align-[-.15em]" />}
          </div>
          <AnimatePresence>
            {sheet && (
              <motion.div
                initial={{ y: '-105%' }}
                animate={{ y: 0 }}
                exit={{ y: '-105%', transition: { duration: 0.22, ease: [0.4, 0, 1, 1] } }}
                transition={{ type: 'spring', stiffness: 380, damping: 32 }}
                className="absolute left-[18%] top-[3.6cqw] w-[64%] rounded-b-[1cqw] bg-white p-[2cqw] text-center shadow-[0_1.5cqw_3cqw_-1cqw_rgba(30,20,60,.3)]"
              >
                <p className="text-[1.45cqw] font-medium">Do you want to save changes?</p>
                <small className="mt-[.4cqw] block text-[1.2cqw] text-[#8a8892]">Notes.rtf</small>
                <div className="mt-[1.6cqw] flex justify-center gap-[.8cqw] text-[1.25cqw]">
                  <span className="rounded-[.6cqw] bg-[#ecebe8] px-[1.4cqw] py-[.4cqw]">Don't Save</span>
                  <span ref={saveBtn} className={`rounded-[.6cqw] px-[1.4cqw] py-[.4cqw] text-white transition-[filter] ${pressed ? 'brightness-[.82]' : ''} bg-[#2f6bf2]`}>Save</span>
                </div>
              </motion.div>
            )}
          </AnimatePresence>
        </div>

        {/* The user's own app, which never loses the front */}
        <div className="win right-[5%] top-[18%] h-[46%] w-[34%]">
          <div className="titlebar"><i /><i /><i /><b>Your app</b></div>
          <span className="absolute right-[1.2cqw] top-[4.4cqw] flex items-center gap-[.4cqw] rounded-full bg-[#e7f2e4] px-[.7cqw] py-[.2cqw] font-mono text-[1.05cqw] font-medium text-[#3f8f3f]">
            <span className="size-[.6cqw] animate-pulse rounded-full bg-[#4caf50]" />in front
          </span>
          <div className="p-[1.6cqw]">
            {[85, 60, 85, 40, 60].map((w, i) => <div key={i} className="my-[.9cqw] h-[.9cqw] rounded-full bg-[#e7e5df]" style={{ width: `${w}%` }} />)}
          </div>
        </div>

        {/* What the agent is running */}
        <div className="absolute bottom-[5%] left-[30%] min-h-[15cqw] w-[64%] rounded-[1.2cqw] bg-[#16161a] px-[1.8cqw] py-[1.4cqw] font-mono text-[1.3cqw] leading-[1.65] text-[#d2d1d8] shadow-[0_2cqw_5cqw_-1cqw_rgba(17,17,20,.45)]">
          {log.cmd && (
            <div><span className="text-[#77757f]">$ </span>{log.cmd.slice(0, log.shown)}</div>
          )}
          <AnimatePresence>
            {log.out.map((o, i) => (
              <motion.div key={log.cmd + i} initial={{ opacity: 0, x: -4 }} animate={{ opacity: 1, x: 0 }} transition={{ delay: i * 0.06, duration: 0.25 }}>
                {o}
              </motion.div>
            ))}
          </AnimatePresence>
        </div>

        {/* The agent's own cursor */}
        <div ref={cursor} className="pointer-events-none absolute left-0 top-0 z-10 w-[2.2cqw]" style={{ transform: 'translate(70cqw, 60cqw)' }}>
          <svg viewBox="-1 -1 12 21" className="block w-full overflow-visible drop-shadow-[0_.3cqw_.4cqw_rgba(30,20,60,.3)]">
            <defs>
              <linearGradient id="agv" x1="0" y1="0" x2=".7" y2="1"><stop offset="0" stopColor="#8569ff" /><stop offset="1" stopColor="#5a37f4" /></linearGradient>
            </defs>
            <path d={ARROW} fill="url(#agv)" stroke="#fff" strokeWidth={0.9} strokeLinejoin="round" paintOrder="stroke" />
          </svg>
          <em className="absolute left-[1.8cqw] top-[2cqw] whitespace-nowrap rounded-full bg-violet px-[.7cqw] py-[.2cqw] text-[1.1cqw] font-medium not-italic text-white">agent</em>
        </div>
      </div>
      <div className="pointer-events-none absolute bottom-4 left-1/2 -translate-x-1/2 translate-y-2 whitespace-nowrap rounded-full bg-ink/90 px-3 py-1.5 text-[13px] text-white opacity-0 transition duration-200 group-hover:translate-y-0 group-hover:opacity-100 [.desk:hover_&]:translate-y-0 [.desk:hover_&]:opacity-100">
        Your pointer stays yours. The agent has its own.
      </div>
    </div>
  )
}
