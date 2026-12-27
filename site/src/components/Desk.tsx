import { useCallback, useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useInView, useReducedMotion } from 'motion/react'
import { Mascot } from './Mascot'
import { Call } from './desk/Call'
import { Mail } from './desk/Mail'
import { Sheet } from './desk/Sheet'
import { Video } from './desk/Video'
import { jitter, ms, type Rig } from './desk/kit'

type Call = { id: number; agent: number; text: string; ms: number }
type Note = { id: number; app: string; text: string }

const SEED: Call[] = [
  { id: -5, agent: 1, text: 'open "mail.acme.co"', ms: 41 },
  { id: -4, agent: 3, text: 'open Expenses Dec.xlsx', ms: 37 },
  { id: -3, agent: 2, text: 'open "Launch teaser"', ms: 33 },
  { id: -2, agent: 3, text: 'observe Finder "Receipts"', ms: 24 },
  { id: -1, agent: 1, text: 'observe Browser "Inbox"', ms: 22 },
]

/**
 * Between their visible moves, agents keep reading and acting: the three on screen re-read
 * their windows, and three more work on the lane, Hush's hidden display, where you never see them.
 */
const CHATTER: [agent: number, text: string, base: number][] = [
  [1, 'observe Browser "Inbox"', 22],
  [1, 'observe Browser "Calendar"', 24],
  [2, 'observe "Launch teaser"', 28],
  [2, 'see "Launch teaser" viewer', 28],
  [3, 'observe "Expenses Dec.xlsx"', 25],
  [3, 'observe Finder "Receipts"', 24],
  [4, 'observe Notes "Groceries"', 19],
  [4, 'type t1 "oat milk" key return', 21],
  [4, 'click "Checklist"', 12],
  [5, 'observe Calendar "Week 50"', 23],
  [5, 'click "Fri 2 PM"', 13],
  [5, 'type t2 "Design review"', 18],
  [6, 'observe Numbers "Q4 plan"', 26],
  [6, 'set c7 "12,400"', 15],
  [6, 'key cmd+s', 9],
]
const AGENTS = 6

/** A live desktop: agents each drive an app in the background each drive an app in the background while you stay on your call in front. */
export function Desk() {
  const reduce = !!useReducedMotion()
  const desk = useRef<HTMLDivElement>(null)
  const screen = useRef<HTMLDivElement>(null)
  const inView = useInView(desk, { amount: 0.15 })
  const live = useRef(false)
  useEffect(() => { live.current = inView }, [inView])

  const seq = useRef(0)
  const [calls, setCalls] = useState(SEED)
  const [total, setTotal] = useState(1284)
  const log = useCallback((agent: number, text: string, ms: number) => {
    setCalls(c => [...c.slice(-4), { id: seq.current++, agent, text, ms }])
    setTotal(t => t + 1)
  }, [])

  useEffect(() => {
    if (reduce) return
    let t = 0
    const tick = () => {
      if (live.current) {
        const [agent, text, base] = CHATTER[Math.floor(Math.random() * CHATTER.length)]
        log(agent, text, ms(base))
      }
      t = window.setTimeout(tick, jitter(150, 0.6))
    }
    t = window.setTimeout(tick, 900)
    return () => window.clearTimeout(t)
  }, [log, reduce])

  const [notes, setNotes] = useState<Note[]>([])
  const notify = useCallback((app: string, text: string) => {
    const id = seq.current++
    setNotes(n => [...n.slice(-2), { id, app, text }])
    window.setTimeout(() => setNotes(n => n.filter(x => x.id !== id)), 4200)
  }, [])

  const rig: Rig = { screen, live, log, notify, reduce }
  return (
    <div ref={desk} className="desk relative grid h-full min-h-[520px] place-items-center overflow-hidden rounded-[22px] wallpaper max-[1080px]:min-h-0 max-[1080px]:pb-4 max-[1080px]:pt-[4cqw] max-sm:rounded-[18px]">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,color-mix(in_srgb,var(--color-ink)_7%,transparent)_1px,transparent_0)] bg-[size:22px_22px]" />
      <Menubar total={total} />
      <div ref={screen} className="relative aspect-[16/11] w-full min-[1081px]:aspect-auto min-[1081px]:self-stretch">
        <Folder />
        <Mail {...rig} />
        <Call {...rig} />
        <Sheet {...rig} />
        <Video {...rig} />
        <Hud calls={calls} total={total} />
        <Banners notes={notes} />
      </div>
      <div className="pointer-events-none absolute bottom-4 left-1/2 z-40 -translate-x-1/2 translate-y-2 whitespace-nowrap rounded-full bg-ink/90 px-3 py-1.5 text-[13px] text-on-ink opacity-0 transition duration-200 [.desk:hover_&]:translate-y-0 [.desk:hover_&]:opacity-100">
        Six agents at work, three of them on the lane. Your call never left the front.
      </div>
    </div>
  )
}

function Menubar({ total }: { total: number }) {
  const [now, setNow] = useState(() => new Date())
  useEffect(() => {
    const t = window.setInterval(() => setNow(new Date()), 15_000)
    return () => window.clearInterval(t)
  }, [])
  const clock = now.toLocaleString('en-US', { weekday: 'short', hour: 'numeric', minute: '2-digit' })
  return (
    <div className="absolute inset-x-0 top-0 z-30 flex h-[2.6cqw] items-center gap-[1.6cqw] bg-surface/55 px-[1.8cqw] text-[1.1cqw] text-desk-fg backdrop-blur-md">
      {/* The front app never changes, which is the whole point. */}
      <b className="font-semibold text-ink">Call</b>
      {['File', 'Edit', 'View', 'Window'].map(m => <span key={m}>{m}</span>)}
      <span className="ml-auto flex items-center gap-[.6cqw]">
        <motion.span key={total} initial={{ scale: 1.3 }} animate={{ scale: 1 }} transition={{ type: 'spring', stiffness: 500, damping: 15 }} className="flex">
          <Mascot className="h-[1.45cqw] w-[1.35cqw] text-ink" eye="var(--color-paper)" />
        </motion.span>
        <span className="text-desk-3">{AGENTS} agents</span>
      </span>
      <span className="tabular-nums">{clock}</span>
    </div>
  )
}

/** The same settle-in as the windows, for things on the desk that aren't windows. */
const enter = (delay: number) => ({
  initial: { opacity: 0, y: 18, scale: 0.965, filter: 'blur(10px)' },
  animate: { opacity: 1, y: 0, scale: 1, filter: 'blur(0px)' },
  transition: { delay, type: 'spring', stiffness: 260, damping: 28, opacity: { delay, duration: 0.35 }, filter: { delay, duration: 0.4 } },
}) as const

function Folder() {
  return (
    <motion.div {...enter(0.05)} className="absolute left-[6.5%] top-[76%] flex w-[9cqw] flex-col items-center gap-[.5cqw]">
      <span className="relative block h-[4.2cqw] w-[5.4cqw]">
        <span className="absolute left-0 top-0 h-[1.2cqw] w-[2.4cqw] rounded-t-[.5cqw] bg-[#6281e8]" />
        <span className="absolute inset-x-0 bottom-0 top-[.7cqw] rounded-[.5cqw] bg-[#91b8ff] shadow-[0_.6cqw_1.2cqw_-.4cqw_rgba(0,0,0,.25)]" />
      </span>
      <span className="rounded-[.4cqw] bg-surface/70 px-[.5cqw] text-[1cqw] font-medium text-desk-fg">Receipts</span>
    </motion.div>
  )
}

/** Notifications stack in the top right, the way macOS shows them, newest on top. */
function Banners({ notes }: { notes: Note[] }) {
  return (
    <div className="pointer-events-none absolute right-[1.2%] top-[4.5%] z-40 flex w-[27%] flex-col gap-[.6cqw]">
      <AnimatePresence initial={false} mode="popLayout">
        {[...notes].reverse().map(n => (
          <motion.div
            key={n.id}
            layout
            initial={{ opacity: 0, x: '40%', filter: 'blur(6px)' }}
            animate={{ opacity: 1, x: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, x: '30%', filter: 'blur(4px)', transition: { duration: 0.25 } }}
            transition={{ type: 'spring', stiffness: 320, damping: 30, filter: { duration: 0.3 } }}
            className="flex items-start gap-[.8cqw] rounded-[1.1cqw] bg-surface/85 p-[.9cqw] text-[1cqw] text-desk-fg shadow-[0_0_0_.5px_var(--color-desk-ring),0_1cqw_2.4cqw_-.6cqw_rgba(0,0,0,.3)] backdrop-blur-xl"
          >
            <span className="grid size-[2.4cqw] shrink-0 place-items-center rounded-[.6cqw] bg-ink text-[1.1cqw] font-semibold text-on-ink">{n.app[0]}</span>
            <span className="min-w-0 leading-[1.35]">
              <b className="block font-semibold">{n.app}</b>
              <span className="text-desk-2">{n.text}</span>
            </span>
          </motion.div>
        ))}
      </AnimatePresence>
    </div>
  )
}

/** The Hush activity panel: every tool call as it lands. */
function Hud({ calls, total }: { calls: Call[]; total: number }) {
  return (
    <motion.div {...enter(0.2)} className="absolute left-[70.5%] top-[57%] z-20 w-[26.5%] rounded-[1.2cqw] bg-[#171716] px-[1.3cqw] pb-[1cqw] pt-[1.1cqw] font-mono text-[1.02cqw] text-[#d4d2cc] shadow-[0_2cqw_5cqw_-1cqw_rgba(17,17,20,.45)]">
      <div className="mb-[.7cqw] flex items-center gap-[.6cqw] border-b border-white/10 pb-[.9cqw] font-sans">
        <Mascot className="h-[1.5cqw] w-[1.4cqw] text-white" eye="#171716" />
        <span className="text-[1.3cqw] font-semibold tracking-[-0.04em] text-white">hush</span>
        <span className="ml-auto flex items-center gap-[.4cqw] text-[1cqw] text-[#8d8a83]">
          <span className="size-[.55cqw] animate-pulse rounded-full bg-[#5aa45a]" />demo
        </span>
      </div>
      <ul className="relative flex h-[9.5cqw] flex-col justify-end overflow-hidden">
        <AnimatePresence initial={false} mode="popLayout">
          {calls.map(c => (
            <motion.li
              key={c.id}
              layout
              initial={{ opacity: 0, y: 10, filter: 'blur(4px)' }}
              animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
              exit={{ opacity: 0, filter: 'blur(3px)', transition: { duration: 0.18 } }}
              transition={{ type: 'spring', stiffness: 380, damping: 32, filter: { duration: 0.3 } }}
              className="flex h-[1.9cqw] shrink-0 items-center gap-[.7cqw]"
            >
              <span className="text-[#8d8a83]">a{c.agent}</span>
              <span className="min-w-0 truncate">{c.text}</span>
              <span className="ml-auto shrink-0 text-[#9fd48f] tabular-nums">{c.ms} ms</span>
            </motion.li>
          ))}
        </AnimatePresence>
      </ul>
      <div className="mt-[.7cqw] flex justify-between border-t border-white/10 pt-[.8cqw] text-[.95cqw] text-[#8d8a83]">
        <span className="tabular-nums">{total.toLocaleString('en-US')} calls</span>
        <span>call in front</span>
      </div>
    </motion.div>
  )
}
