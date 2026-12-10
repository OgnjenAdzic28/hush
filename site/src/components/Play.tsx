import { useEffect, useRef, useState } from 'react'
import { motion, useReducedMotion } from 'motion/react'
import { Reveal } from './ui'

const WHITE: [key: string, hz: number][] = [['a', 261.63], ['s', 293.66], ['d', 329.63], ['f', 349.23], ['g', 392], ['h', 440], ['j', 493.88], ['k', 523.25]]
const BLACK: Record<number, [key: string, hz: number]> = { 1: ['w', 277.18], 2: ['e', 311.13], 4: ['t', 369.99], 5: ['y', 415.3], 6: ['u', 466.16] }

let ctx: AudioContext | undefined
function tone(hz: number) {
  try { ctx ??= new AudioContext() } catch { return }
  const t = ctx.currentTime, o = ctx.createOscillator(), o2 = ctx.createOscillator(), g = ctx.createGain()
  o.type = 'triangle'; o.frequency.value = hz; o2.type = 'sine'; o2.frequency.value = hz * 2
  g.gain.setValueAtTime(0, t); g.gain.linearRampToValueAtTime(0.2, t + 0.008); g.gain.exponentialRampToValueAtTime(0.001, t + 1.3)
  o.connect(g); o2.connect(g); g.connect(ctx.destination)
  o.start(t); o2.start(t); o.stop(t + 1.35); o2.stop(t + 1.35)
}

function Piano() {
  const ref = useRef<HTMLDivElement>(null)
  const [down, setDown] = useState<Record<string, number>>({})
  const press = (key: string, hz: number) => {
    tone(hz)
    setDown(d => ({ ...d, [key]: Date.now() }))
    setTimeout(() => setDown(d => { const n = { ...d }; delete n[key]; return n }), 150)
  }
  useEffect(() => {
    const all = new Map<string, number>([...WHITE, ...Object.values(BLACK)])
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey || e.repeat) return
      const r = ref.current?.getBoundingClientRect()
      const hz = all.get(e.key.toLowerCase())
      if (hz && r && r.top < innerHeight && r.bottom > 0) press(e.key.toLowerCase(), hz)
    }
    addEventListener('keydown', onKey)
    return () => removeEventListener('keydown', onKey)
  }, [])

  return (
    <div>
      <div ref={ref} className="relative flex h-[210px] touch-manipulation select-none max-sm:h-[170px]">
        {WHITE.map(([k, hz], i) => (
          <div key={k} className="relative">
            <motion.button
              aria-label={`Note ${k.toUpperCase()}`}
              onPointerDown={() => press(k, hz)}
              animate={down[k] ? { y: 4, boxShadow: '0 0 0 1px #d6d3cb, 0 2px 0 #d6d3cb' } : { y: 0, boxShadow: '0 0 0 1px #dedbd3, 0 6px 0 #dedbd3' }}
              transition={{ type: 'spring', stiffness: 900, damping: 30 }}
              className="mx-0.5 h-[210px] outline-none focus-visible:ring-2 focus-visible:ring-ink w-[54px] rounded-b-[10px] bg-white max-sm:h-[170px] max-sm:w-[36px]"
            >
              <kbd className="absolute inset-x-0 bottom-3.5 text-center font-mono text-[11px] text-soft">{k.toUpperCase()}</kbd>
            </motion.button>
            {BLACK[i + 1] && (() => {
              const [bk, bhz] = BLACK[i + 1]
              return (
                <motion.button
                  aria-label={`Note ${bk.toUpperCase()}`}
                  onPointerDown={() => press(bk, bhz)}
                  animate={down[bk] ? { y: 3, boxShadow: '0 1px 0 #000', backgroundColor: '#3b3a37' } : { y: 0, boxShadow: '0 4px 0 #000', backgroundColor: '#111114' }}
                  transition={{ type: 'spring', stiffness: 900, damping: 30 }}
                  className="absolute -right-[17px] outline-none focus-visible:ring-2 focus-visible:ring-ink top-0 z-10 h-[60%] w-[34px] rounded-b-[7px] max-sm:-right-[11px] max-sm:w-[22px]"
                />
              )
            })()}
          </div>
        ))}
      </div>
      <p className="mt-6.5 text-center text-[13px] text-mute">
        Your turn. Click the keys or type <kbd className="rounded-[5px] bg-surface px-1.5 py-px font-mono text-xs shadow-[0_0_0_1px_var(--color-line)]">A</kbd> to <kbd className="rounded-[5px] bg-surface px-1.5 py-px font-mono text-xs shadow-[0_0_0_1px_var(--color-line)]">K</kbd>.
      </p>
    </div>
  )
}

const APPS = ['TextEdit', 'Notes', 'Mail', 'Calculator', 'Finder', 'Preview', 'Numbers', 'Safari', 'Music', 'Terminal']
type State = 'observe' | 'act' | 'settled'

function Fleet() {
  const reduce = useReducedMotion()
  const [states, setStates] = useState<State[]>(() => APPS.map((_, i) => (['act', 'settled', 'observe'] as State[])[i % 3]))
  useEffect(() => {
    if (reduce) return
    const timers: number[] = []
    APPS.forEach((_, i) => {
      const loop = () => {
        setStates(s => { const n = [...s]; const r = Math.random(); n[i] = r < 0.3 ? 'observe' : r < 0.55 ? 'act' : 'settled'; return n })
        timers[i] = window.setTimeout(loop, 500 + Math.random() * 1600)
      }
      timers[i] = window.setTimeout(loop, i * 120)
    })
    return () => timers.forEach(clearTimeout)
  }, [reduce])

  return (
    <div className="w-full">
      <div className="mx-auto grid w-full max-w-[560px] grid-cols-5 gap-3 max-sm:grid-cols-2 max-sm:gap-2">
        {APPS.map((a, i) => {
          const busy = states[i] !== 'settled'
          return (
            <motion.div
              key={a}
              className={`flex aspect-[1/.95] flex-col justify-between rounded-xl bg-surface p-3 transition-shadow duration-300 ${busy ? 'shadow-[0_0_0_1px_color-mix(in_srgb,var(--color-ink)_35%,transparent)]' : 'shadow-[0_0_0_1px_var(--color-line)]'} max-sm:aspect-auto max-sm:flex-row max-sm:items-center max-sm:px-3 max-sm:py-2.5`}
            >
              <b className="text-[13px] font-medium">{a}</b>
              <span className="flex items-center gap-1.5 font-mono text-[11px] text-mute">
                <motion.i animate={{ scale: busy ? [1, 1.35, 1] : 1 }} transition={{ duration: 0.35 }} className={`size-1.5 rounded-full transition-colors duration-300 ${busy ? 'bg-ink' : 'bg-[#5aa45a]'}`} />
                {states[i]}
              </span>
            </motion.div>
          )
        })}
      </div>
      <div className="mt-7 flex flex-wrap justify-center gap-7 font-mono text-[13px] text-mute">
        <span><b className="font-medium text-ink">500</b> calls</span><span><b className="font-medium text-ink">2.2 s</b></span><span><b className="font-medium text-ink">0</b> errors</span><span><b className="font-medium text-ink">101 MB</b> on one core</span>
      </div>
    </div>
  )
}

export function Play() {
  const tile = 'flex min-h-[640px] flex-col rounded-[22px] bg-paper px-[clamp(28px,4.2vw,80px)] py-[clamp(40px,5vw,80px)] max-[1080px]:min-h-0 max-sm:rounded-[18px]'
  const lede = 'max-w-[620px] text-[clamp(22px,2.05vw,30px)] leading-[1.3] tracking-[-0.02em] text-pretty'
  return (
    <section className="grid grid-cols-2 gap-2.5 max-[1080px]:grid-cols-1">
      <Reveal className={tile}>
        <p className={lede}>Fast enough to play. <span className="text-mute">Hush plays the third movement of the Moonlight Sonata at full tempo with every note on time, and wins one-minute bullet against a 2200 chess bot.</span></p>
        <div className="grid flex-1 place-items-center pb-12 pt-6"><Piano /></div>
      </Reveal>
      <Reveal className={tile} delay={0.08}>
        <p className={lede}>Ten agents, ten apps, one machine. <span className="text-mute">Every session runs in the background at once, and the app you're using stays in front the whole time.</span></p>
        <div className="grid flex-1 place-items-center pb-12 pt-6"><Fleet /></div>
      </Reveal>
    </section>
  )
}
