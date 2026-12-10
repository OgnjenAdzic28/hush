import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useInView, useReducedMotion } from 'motion/react'
import { Mascot } from './Mascot'
import { buttonClass } from './ui'
import { Calculator, Notes, Yours } from './desk/apps'
import { Cursor, STOP, jitter, ms, sleep, usePause, usePilot } from './desk/kit'
import { CALC0, display, fmt, parseTask, press, type Task } from './desk/task'

const CHIPS = ["What's 128 × 12?", 'Write: ship 0.9 on Friday', '3600 ÷ 24']
const DEMOS = [...CHIPS, 'Write: bench is 178 ms a step']
/** After a visitor does anything, the desk waits this long before it plays demos again. */
const IDLE_MS = 12_000

type Job = { task: Task; demo: boolean }
/** Thrown inside a demo when a visitor's own task arrives, so theirs runs right away. */
const CANCEL = Symbol('cancel')

type Status = { kind: 'idle' } | { kind: 'run'; cmd: string } | { kind: 'done'; text: string }

/**
 * The hero: a desktop you can use. Give the agent a task and it works in its own windows, while
 * your window keeps focus and takes your typing. With no visitor input it plays demo tasks.
 */
export function Desk() {
  const reduce = !!useReducedMotion()
  const desk = useRef<HTMLDivElement>(null)
  const screen = useRef<HTMLDivElement>(null)
  const inView = useInView(desk, { amount: 0.15 })
  const live = useRef(false)
  useEffect(() => { live.current = inView }, [inView])
  const pause = usePause(live)
  const agent = usePilot(screen, [40, 40])

  const keys = useRef<Record<string, HTMLSpanElement | null>>({})
  const end = useRef<HTMLSpanElement>(null)
  const [calc, setCalc] = useState(CALC0)
  const [line, setLine] = useState('')
  const [hit, setHit] = useState('')
  const [lines, setLines] = useState(['Standup, 10 Dec', 'Linux lane passes CI.'])
  const [draft, setDraft] = useState('')
  const [typing, setTyping] = useState(false)
  const [status, setStatus] = useState<Status>({ kind: 'idle' })
  const [queued, setQueued] = useState(0)

  const queue = useRef<Job[]>([])
  const running = useRef(false)
  const cancel = useRef(false)
  const touched = useRef(0)
  const current = useRef<Job | null>(null)

  const run = useCallback(async (t: Task) => {
    const step = async (n: number) => { await pause(n); if (cancel.current) throw CANCEL }
    if (t.kind === 'calc') {
      const steps = ['AC', ...t.keys, '=']
      setStatus({ kind: 'run', cmd: `hush act Calculator ${steps.map(k => `'click ${k}'`).join(' ')}` })
      let expr = ''
      for (const k of steps) {
        await agent.moveTo(keys.current[k] ?? null, 0.5, 0.55, 3.2)
        await agent.click()
        setCalc(s => press(s, k)); setHit(k)
        expr = k === 'AC' ? '' : k === '=' ? `${expr}=` : expr + k
        setLine(expr)
        await step(70)
        setHit('')
        await step(20)
      }
      const value = display(steps.reduce(press, CALC0))
      setStatus({ kind: 'done', text: `${t.keys.join('')} = ${value} · ${steps.length} steps · settled in ${ms(30)} ms` })
    } else {
      setStatus({ kind: 'run', cmd: `hush act Notes 'type t1 "${t.text}"' 'key cmd+s'` })
      await agent.moveTo(end.current, 0.5, 0.7, 1.6)
      await step(0)
      await agent.click()
      setTyping(true)
      for (let i = 1; i <= t.text.length; i++) { setDraft(t.text.slice(0, i)); await step(jitter(24)) }
      setLines(l => [l[0], ...l.slice(1).slice(-5), t.text]); setDraft('')
      setTyping(false)
      setStatus({ kind: 'done', text: `Wrote “${t.text}” and saved · 2 steps · settled in ${ms(28)} ms` })
    }
  }, [agent, pause])

  const pump = useCallback(async () => {
    if (running.current) return
    running.current = true
    try {
      for (let job = queue.current.shift(); job; job = queue.current.shift()) {
        setQueued(queue.current.length)
        current.current = job
        try {
          await run(job.task)
        } catch (e) {
          if (e !== CANCEL) throw e
          cancel.current = false
          setTyping(false); setDraft(''); setHit('')
        }
      }
    } catch (e) {
      if (e !== STOP) throw e
    } finally {
      current.current = null
      running.current = false
    }
  }, [run])

  const submit = useCallback((raw: string, byVisitor = true) => {
    const t = parseTask(raw)
    if (!t) return
    if (byVisitor) {
      touched.current = Date.now()
      queue.current = queue.current.filter(j => !j.demo)
      if (current.current?.demo) cancel.current = true
    }
    queue.current.push({ task: t, demo: !byVisitor })
    setQueued(queue.current.length)
    void pump()
  }, [pump])

  // Demo tasks keep the desk alive until a visitor takes over.
  useEffect(() => {
    if (reduce) return
    let on = true
    ;(async () => {
      await sleep(1400)
      for (let i = 0; on; await sleep(4200)) {
        if (live.current && !running.current && Date.now() - touched.current > IDLE_MS) submit(DEMOS[i++ % DEMOS.length], false)
      }
    })()
    return () => { on = false }
  }, [reduce, submit])

  return (
    <div
      ref={desk}
      onPointerDown={() => { touched.current = Date.now() }}
      onKeyDown={() => { touched.current = Date.now() }}
      className="desk relative flex h-full min-h-[520px] flex-col overflow-hidden rounded-[22px] bg-[#e6e2d8] max-[1080px]:min-h-0 max-[1080px]:pb-[4%] max-[1080px]:pt-[2.6cqw] max-sm:rounded-[18px]"
    >
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgba(17,17,20,.07)_1px,transparent_0)] bg-[size:22px_22px]" />
      <Menubar />
      <div ref={screen} className="relative aspect-[16/10] w-full min-[1081px]:aspect-auto min-[1081px]:flex-1">
        <Calculator line={line} value={display(calc)} hit={hit} keys={keys} />
        <Notes lines={lines} draft={draft} typing={typing} end={end} />
        <Yours />
        <Cursor pilot={agent} label="agent" />
      </div>
      {/* Outside the screen so that on narrow layouts it sits below the windows instead of over them. */}
      <Bar status={status} queued={queued} onSubmit={submit} />
    </div>
  )
}

function Menubar() {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 15_000)
    return () => window.clearInterval(t)
  }, [])
  return (
    <div className="absolute inset-x-0 top-0 z-30 flex h-[2.6cqw] items-center gap-[1.6cqw] bg-white/55 px-[1.8cqw] text-[1.1cqw] text-[#3b3a42] backdrop-blur-md">
      {/* Your app stays the front app the whole time. */}
      <b className="font-semibold text-ink">Draft</b>
      {['File', 'Edit', 'View', 'Window'].map(m => <span key={m}>{m}</span>)}
      <Mascot className="ml-auto h-[1.45cqw] w-[1.35cqw] text-ink" eye="#efece6" />
      <span className="tabular-nums">{now.toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' })}</span>
    </div>
  )
}

function Bar({ status, queued, onSubmit }: { status: Status; queued: number; onSubmit: (task: string) => void }) {
  const [v, setV] = useState('')
  const small = 'text-[max(1.05cqw,11px)]'
  return (
    <div className="absolute inset-x-[4%] bottom-[5%] z-20 max-[1080px]:relative max-[1080px]:inset-auto max-[1080px]:mx-[4%]">
      <div className="mb-[max(.8cqw,8px)] flex flex-wrap gap-[max(.6cqw,6px)]">
        {CHIPS.map(c => (
          <motion.button
            key={c}
            type="button"
            whileTap={{ scale: 0.96 }}
            onClick={() => onSubmit(c)}
            className={`rounded-full bg-white/70 px-[max(1cqw,10px)] py-[max(.35cqw,4px)] ${small} text-[#3b3a42] shadow-[0_0_0_.5px_rgba(17,17,20,.12)] transition-colors hover:bg-white`}
          >
            {c}
          </motion.button>
        ))}
      </div>
      <form
        onSubmit={e => { e.preventDefault(); onSubmit(v); setV('') }}
        className="rounded-[max(1.3cqw,12px)] bg-white shadow-[0_0_0_.5px_rgba(17,17,20,.14),0_1.5cqw_3cqw_-1cqw_rgba(30,20,60,.22)]"
      >
        <div className="flex items-center gap-[max(1cqw,10px)] py-[max(.8cqw,8px)] pl-[max(1.4cqw,14px)] pr-[max(.8cqw,8px)]">
          <Mascot className="h-[max(1.8cqw,16px)] w-[max(1.65cqw,15px)] shrink-0 text-ink" />
          <input
            value={v}
            onChange={e => setV(e.target.value)}
            placeholder="Give the agent a task: a sum, or a note to write"
            aria-label="A task for the agent"
            maxLength={80}
            className="min-w-0 flex-1 bg-transparent text-[max(1.45cqw,15px)] tracking-[-0.01em] outline-none placeholder:text-soft"
          />
          <button className={`${buttonClass('dark', 'sm')} disabled:opacity-40`} disabled={!v.trim()}>Run</button>
        </div>
        <div className={`flex items-center gap-[.6cqw] border-t border-line px-[max(1.4cqw,14px)] py-[max(.6cqw,7px)] font-mono ${small} text-mute`}>
          <AnimatePresence mode="wait" initial={false}>
            <motion.span
              key={status.kind === 'run' ? status.cmd : status.kind === 'done' ? status.text : 'idle'}
              initial={{ opacity: 0, y: 3 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0, y: -3 }}
              transition={{ duration: 0.18 }}
              className="flex min-w-0 items-center gap-[.6cqw]"
            >
              {status.kind === 'run' && <span className="size-[max(.55cqw,6px)] shrink-0 animate-pulse rounded-full bg-ink" />}
              {status.kind === 'done' && <span className="shrink-0 text-[#3f8f3f]">✓</span>}
              <span className="truncate">
                {status.kind === 'idle' ? 'The agent works in its own windows. Yours keeps focus.' : status.kind === 'run' ? status.cmd : status.text}
              </span>
            </motion.span>
          </AnimatePresence>
          {queued > 0 && <span className="ml-auto shrink-0">{fmt(queued)} queued</span>}
        </div>
      </form>
    </div>
  )
}
