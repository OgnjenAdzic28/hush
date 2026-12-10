import { useCallback, useEffect, useRef, type ReactNode, type RefObject } from 'react'
import { useAnimate } from 'motion/react'

// The brand's agent cursor (cursor_art.rs), tip at the origin.
const ARROW =
  'M6.15,5.95L2.20,2.13A1.3,1.3 0 0 0 0.00,3.07L0.00,13.23A1.5,1.5 0 0 0 2.50,14.34L3.38,13.55A0.7,0.7 0 0 1 4.49,13.79L6.31,17.99A1,1 0 0 0 7.61,18.51L8.38,18.19A1,1 0 0 0 8.91,16.88L7.21,12.87A0.7,0.7 0 0 1 7.86,11.90L8.59,11.90A1.5,1.5 0 0 0 9.64,9.32Z'

export const sleep = (ms: number) => new Promise<void>(r => setTimeout(r, ms))
/** A duration with some human unevenness in it. */
export const jitter = (ms: number, spread = 0.4) => ms * (1 - spread + Math.random() * spread * 2)
/** A believable settle time in whole milliseconds. */
export const ms = (base: number) => Math.round(jitter(base, 0.5))

export const STOP = Symbol('stop')

/**
 * The only wait the desk uses. It also holds while the desk is offscreen, and throws STOP once
 * the desk unmounts so a running task ends cleanly.
 */
export function usePause(live: RefObject<boolean>) {
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => { mounted.current = false }
  }, [])
  return useCallback(async (ms: number) => {
    await sleep(ms)
    while (mounted.current && !live.current) await sleep(200)
    if (!mounted.current) throw STOP
  }, [live])
}

/** Drives one cursor across the screen. Positions are percentages of the screen, so they survive resizes. */
export function usePilot(screen: RefObject<HTMLDivElement | null>, at: [number, number]) {
  const [scope, animate] = useAnimate<HTMLDivElement>()
  const ring = useRef<HTMLSpanElement>(null)
  const pos = useRef(at)

  const moveTo = useCallback(async (el: Element | null, fx = 0.5, fy = 0.5, pace = 1) => {
    const s = screen.current?.getBoundingClientRect(), r = el?.getBoundingClientRect()
    if (!s || !r || !scope.current) return
    const to: [number, number] = [((r.left - s.left + r.width * fx) / s.width) * 100, ((r.top - s.top + r.height * fy) / s.height) * 100]
    const [x, y] = pos.current
    pos.current = to
    // Timed easing so a move ends when it looks finished; a slightly different curve per axis
    // bends the path into a hand-like arc.
    const duration = 0.5 / pace
    await Promise.all([
      animate(scope.current, { left: [`${x}%`, `${to[0]}%`] }, { duration, ease: [0.22, 1, 0.36, 1] }),
      animate(scope.current, { top: [`${y}%`, `${to[1]}%`] }, { duration, ease: [0.45, 0.9, 0.3, 1] }),
    ])
  }, [animate, scope, screen])

  const click = useCallback(async () => {
    if (ring.current) animate(ring.current, { scale: [0.3, 1.6], opacity: [0.6, 0] }, { duration: 0.5, ease: 'easeOut' })
    if (scope.current) await animate(scope.current, { scale: [1, 0.84, 1] }, { duration: 0.12 })
  }, [animate, scope])

  return { scope, ring, moveTo, click, at }
}
export type Pilot = ReturnType<typeof usePilot>

export function Cursor({ pilot, label, you = false }: { pilot: Pilot; label: string; you?: boolean }) {
  return (
    <div ref={pilot.scope} className="pointer-events-none absolute z-30 w-[1.6cqw] origin-top-left" style={{ left: `${pilot.at[0]}%`, top: `${pilot.at[1]}%` }}>
      <span ref={pilot.ring} className={`absolute -left-[1.3cqw] -top-[1.3cqw] size-[2.6cqw] rounded-full border-[.2cqw] opacity-0 ${you ? 'border-ink/30' : 'border-ink/60'}`} />
      <svg viewBox="-1 -1 12 21" className="relative block w-full overflow-visible drop-shadow-[0_.25cqw_.35cqw_rgba(30,20,60,.25)]">
        <path d={ARROW} fill={you ? '#fff' : '#111114'} stroke={you ? '#111114' : '#fff'} strokeWidth={you ? 0.8 : 1} strokeLinejoin="round" paintOrder="stroke" />
      </svg>
      <em className={`absolute left-[1.4cqw] top-[1.8cqw] whitespace-nowrap rounded-full px-[.65cqw] py-[.15cqw] text-[1cqw] font-medium not-italic ${you ? 'bg-white text-ink shadow-[0_0_0_.5px_rgba(17,17,20,.25)]' : 'bg-ink text-white'}`}>{label}</em>
    </div>
  )
}

export function Tag({ you = false, children }: { you?: boolean; children: ReactNode }) {
  return (
    <span className={`relative z-[1] ml-auto flex items-center gap-[.4cqw] rounded-full px-[.6cqw] py-[.1cqw] font-mono text-[.95cqw] font-medium ${you ? 'bg-[#e7f2e4] text-[#3f8f3f]' : 'bg-ink/[.06] text-[#55535c]'}`}>
      <span className={`size-[.55cqw] rounded-full ${you ? 'animate-pulse bg-[#4caf50]' : 'bg-ink'}`} />
      {children}
    </span>
  )
}

/** A window frame. Position and size come from `className`, in percent of the screen. */
export function Win({ title, tag, dark = false, className = '', children }: { title: string; tag?: ReactNode; dark?: boolean; className?: string; children: ReactNode }) {
  return (
    <div className={`win ${dark ? 'dark' : ''} ${className}`}>
      <div className="titlebar"><i /><i /><i /><b>{title}</b>{tag}</div>
      {children}
    </div>
  )
}
