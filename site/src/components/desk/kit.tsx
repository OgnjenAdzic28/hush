import { useCallback, useEffect, useRef, type ReactNode, type RefObject } from 'react'
import { AnimatePresence, animate as tween, motion, useAnimate, useMotionValue, useSpring, useTransform } from 'motion/react'

// The brand's agent cursor (cursor_art.rs), tip at the origin.
export const ARROW =
  'M6.15,5.95L2.20,2.13A1.3,1.3 0 0 0 0.00,3.07L0.00,13.23A1.5,1.5 0 0 0 2.50,14.34L3.38,13.55A0.7,0.7 0 0 1 4.49,13.79L6.31,17.99A1,1 0 0 0 7.61,18.51L8.38,18.19A1,1 0 0 0 8.91,16.88L7.21,12.87A0.7,0.7 0 0 1 7.86,11.90L8.59,11.90A1.5,1.5 0 0 0 9.64,9.32Z'

export const sleep = (ms: number) => new Promise<void>(r => setTimeout(r, ms))
/** A duration with some human unevenness in it. */
export const jitter = (ms: number, spread = 0.4) => ms * (1 - spread + Math.random() * spread * 2)
/**
 * How much faster an agent works than a person. Agents' scripts and cursors run at this pace;
 * your own pointer on the call stays at 1, so the gap between you and them is the point.
 */
export const AGENT_PACE = 2.4
/** A believable tool-call latency in whole milliseconds. */
export const ms = (base: number) => Math.round(jitter(base, 0.5))

/** What every actor on the desk shares. */
export type Rig = {
  screen: RefObject<HTMLDivElement | null>
  /** False while the desk is offscreen, so the scripts hold still. */
  live: RefObject<boolean>
  log: (agent: number, text: string, ms: number) => void
  /** A notification banner, for a result someone else would see: a reply, an approval. */
  notify: (app: string, text: string) => void
  reduce: boolean
}

const STOP = Symbol('stop')

/**
 * Runs a looping script for as long as the component is mounted. `pause` is the only wait:
 * it also holds while the desk is offscreen, and throws to end the script on unmount.
 */
export function useScript(script: (pause: (ms: number) => Promise<void>) => Promise<void>, { live, reduce }: Rig, pace = AGENT_PACE) {
  const run = useRef(script)
  useEffect(() => {
    if (reduce) return
    let on = true
    const pause = async (ms: number) => {
      await sleep(ms / pace)
      while (on && !live.current) await sleep(50)
      if (!on) throw STOP
    }
    run.current(pause).catch(e => { if (e !== STOP) console.error(e) })
    return () => { on = false }
  }, [live, reduce, pace])
}

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const glide = [0.32, 0.08, 0.12, 1] as const

/**
 * Drives one cursor across the screen. Positions are percentages of the screen, so they survive
 * resizes. A move follows a soft arc, takes longer the farther it goes, and the arrow leans into
 * its direction of travel, then springs upright when it lands.
 */
export function usePilot(screen: Rig['screen'], at: [number, number], speed = AGENT_PACE) {
  const [scope, animate] = useAnimate<HTMLDivElement>()
  const ring = useRef<HTMLSpanElement>(null)
  const pos = useRef(at)
  const tilt = useMotionValue(0)
  const lean = useSpring(tilt, { stiffness: 380, damping: 26 })

  const moveTo = useCallback(async (el: Element | null, fx = 0.5, fy = 0.5, pace = 1) => {
    const s = screen.current?.getBoundingClientRect(), r = el?.getBoundingClientRect()
    const node = scope.current
    if (!s || !r || !node) return
    const to: [number, number] = [((r.left - s.left + r.width * fx) / s.width) * 100, ((r.top - s.top + r.height * fy) / s.height) * 100]
    const from = pos.current
    pos.current = to
    const dx = ((to[0] - from[0]) * s.width) / 100, dy = ((to[1] - from[1]) * s.height) / 100
    const dist = Math.hypot(dx, dy)
    if (dist < 1) return
    // The control point sits off the straight line, on a random side, so no two paths match.
    const bend = Math.min(dist * 0.2, 70) * (Math.random() < 0.5 ? -1 : 1)
    const c = [(from[0] + to[0]) / 2 + ((-dy / dist) * bend * 100) / s.width, (from[1] + to[1]) / 2 + ((dx / dist) * bend * 100) / s.height]
    let last = from[0]
    await tween(0, 1, {
      duration: clamp(0.32 + dist / 1500, 0.32, 0.95) / (pace * speed),
      ease: glide,
      onUpdate: t => {
        const u = 1 - t
        const x = u * u * from[0] + 2 * u * t * c[0] + t * t * to[0]
        const y = u * u * from[1] + 2 * u * t * c[1] + t * t * to[1]
        node.style.left = `${x}%`
        node.style.top = `${y}%`
        tilt.set(clamp((((x - last) * s.width) / 100) * 1.6, -16, 16))
        last = x
      },
    })
    tilt.set(0)
  }, [scope, screen, tilt, speed])

  const click = useCallback(async () => {
    if (ring.current) animate(ring.current, { scale: [0.2, 1.7], opacity: [0.5, 0] }, { duration: 0.55, ease: [0.2, 0.7, 0.3, 1] })
    if (scope.current) await animate(scope.current, { scale: [1, 0.82, 1] }, { duration: 0.2 / Math.sqrt(speed), ease: [0.3, 0, 0.2, 1] })
  }, [animate, scope, speed])

  return { scope, ring, moveTo, click, at, lean }
}
export type Pilot = ReturnType<typeof usePilot>

/** `carry` is something held under the pointer mid-drag, like a clip on its way to the timeline. */
export function Cursor({ pilot, label, you = false, carry }: { pilot: Pilot; label: string; you?: boolean; carry?: ReactNode }) {
  return (
    <div ref={pilot.scope} className="pointer-events-none absolute z-30 w-[1.6cqw] origin-top-left" style={{ left: `${pilot.at[0]}%`, top: `${pilot.at[1]}%` }}>
      <span ref={pilot.ring} className={`absolute -left-[1.3cqw] -top-[1.3cqw] size-[2.6cqw] rounded-full border-[.2cqw] opacity-0 ${you ? 'border-ink/30' : 'border-ink/60'}`} />
      <motion.svg viewBox="-1 -1 12 21" style={{ rotate: pilot.lean, originX: 0, originY: 0 }} className="relative block w-full overflow-visible drop-shadow-[0_.25cqw_.35cqw_rgba(0,0,0,.25)]">
        <path d={ARROW} fill={you ? '#fff' : '#111114'} stroke={you ? '#111114' : '#fff'} strokeWidth={you ? 0.8 : 1} strokeLinejoin="round" paintOrder="stroke" />
      </motion.svg>
      <AnimatePresence>
        {carry && (
          <motion.div
            initial={{ opacity: 0, scale: 0.6, rotate: -6 }}
            animate={{ opacity: 0.92, scale: 1, rotate: -4 }}
            exit={{ opacity: 0, scale: 0.7, transition: { duration: 0.15 } }}
            transition={{ type: 'spring', stiffness: 500, damping: 24 }}
            className="absolute left-[.4cqw] top-[.6cqw] -z-[1]"
          >
            {carry}
          </motion.div>
        )}
      </AnimatePresence>
      <em className={`absolute left-[1.4cqw] top-[1.8cqw] whitespace-nowrap rounded-full px-[.65cqw] py-[.15cqw] text-[1cqw] font-medium not-italic ${you ? 'bg-white text-[#111114] shadow-[0_0_0_.5px_rgba(17,17,20,.25)]' : 'bg-[#111114] text-white'}`}>{label}</em>
    </div>
  )
}

export function Tag({ you = false, children }: { you?: boolean; children: ReactNode }) {
  return (
    <span className={`relative z-[1] ml-auto flex items-center gap-[.4cqw] rounded-full px-[.6cqw] py-[.1cqw] font-mono text-[.95cqw] font-medium ${you ? 'bg-ok-bg text-ok-fg' : 'tag-agent'}`}>
      <span className={`size-[.55cqw] rounded-full ${you ? 'animate-pulse bg-[#4caf50]' : 'tag-dot'}`} />
      {children}
    </span>
  )
}

/** A window frame that settles in on load. Position and size come from `className`, in percent of the screen. */
/** With `url`, the window is a browser and the titlebar shows its address instead of a title. */
export function Win({ title, url, tag, dark = false, delay = 0, className = '', children }: { title: string; url?: string; tag?: ReactNode; dark?: boolean; delay?: number; className?: string; children: ReactNode }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 18, scale: 0.965, filter: 'blur(10px)' }}
      animate={{ opacity: 1, y: 0, scale: 1, filter: 'blur(0px)' }}
      transition={{ delay, type: 'spring', stiffness: 260, damping: 28, opacity: { delay, duration: 0.35 }, filter: { delay, duration: 0.4 } }}
      className={`win ${dark ? 'dark' : ''} ${className}`}
    >
      <div className="titlebar">
        <i /><i /><i />
        <b>{url ? <span className="flex items-center gap-[.4cqw] rounded-[.5cqw] bg-desk-input px-[2.2cqw] py-[.15cqw] font-normal shadow-[0_0_0_.5px_var(--color-desk-ring)]"><Lock />{url}</span> : title}</b>
        {tag}
      </div>
      {children}
    </motion.div>
  )
}

/** Text that arrives one character at a time, each one easing in out of a soft blur. */
export function Typed({ text }: { text: string }) {
  return (
    <>
      {[...text].map((ch, i) => (
        <motion.span
          key={i}
          initial={{ opacity: 0, y: '0.18em', filter: 'blur(3px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          transition={{ duration: 0.26, ease: [0.2, 0.8, 0.2, 1] }}
          className="inline-block whitespace-pre"
        >
          {ch}
        </motion.span>
      ))}
    </>
  )
}

/** A value that rolls up into place whenever it changes, the old one rolling out above it. */
export function Roll({ value, className = '' }: { value: string; className?: string }) {
  return (
    <span className={`relative inline-grid overflow-hidden ${className}`}>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={value}
          initial={{ y: '60%', opacity: 0, filter: 'blur(4px)' }}
          animate={{ y: 0, opacity: 1, filter: 'blur(0px)' }}
          exit={{ y: '-60%', opacity: 0, filter: 'blur(4px)' }}
          transition={{ type: 'spring', stiffness: 520, damping: 36 }}
          className="block"
        >
          {value}
        </motion.span>
      </AnimatePresence>
    </span>
  )
}

/** A dollar amount that counts toward its new value instead of jumping. */
export function Money({ value }: { value: number }) {
  const v = useSpring(value, { stiffness: 120, damping: 22 })
  useEffect(() => { v.set(value) }, [v, value])
  const text = useTransform(v, n => `$${n.toFixed(2)}`)
  return <motion.span>{text}</motion.span>
}

function Lock() {
  return (
    <svg viewBox="0 0 10 12" className="h-[.85cqw] w-[.7cqw]" fill="currentColor" aria-hidden>
      <path d="M2.5 5V3.5a2.5 2.5 0 0 1 5 0V5h.5A1 1 0 0 1 9 6v4.5a1 1 0 0 1-1 1H2a1 1 0 0 1-1-1V6a1 1 0 0 1 1-1zm1.2 0h2.6V3.5a1.3 1.3 0 0 0-2.6 0z" />
    </svg>
  )
}
