import { useEffect, useRef, useState } from 'react'
import { cubicBezier, motion, useInView, useMotionValue, useMotionValueEvent, useReducedMotion, useTransform, type MotionValue } from 'motion/react'
import { VoiceIndicator, voiceGlass } from './VoiceIndicator'
import { ARROW } from './desk/kit'
import { easeOut as curve } from './ui'

const easeOut = cubicBezier(...curve)
const scenes = [
  { start: 0, label: 'Read Notes', phrase: 'Check my notes for the review time.', notes: 'Reading', mail: 'Idle' },
  { start: 3.2, label: 'Check Mail', phrase: 'Can you check my email for the room?', notes: 'Reading', mail: 'Reading' },
  { start: 6.6, label: 'Pause task one', phrase: 'Let’s pause the first task for a sec.', notes: 'Paused', mail: 'Reading' },
  { start: 10, label: 'Resume task one', phrase: 'Okay, finish checking my notes.', notes: 'Reading', mail: 'Done' },
] as const
const speechLength = 1.35
const duration = 16
const mailDone = 8.6
const notesDone = 12.8
type Clock = MotionValue<number>
type Status = 'Idle' | 'Reading' | 'Paused' | 'Done'

// The transcript, cursors and highlights share one playhead. Seeking never has
// to replay the previous steps, and nothing advances in a background tab.
function useDemoClock() {
  const stage = useRef<HTMLDivElement>(null)
  const visible = useInView(stage, { amount: 0.4 })
  const reduce = !!useReducedMotion()
  const [paused, setPaused] = useState(false)
  const clock = useMotionValue(reduce ? duration : 0)
  const turn = useMotionValue(0)
  const [scene, setScene] = useState(reduce ? scenes.length - 1 : 0)
  const [command, setCommand] = useState(reduce ? scenes.length - 1 : -1)
  const [finished, setFinished] = useState(reduce)
  const [mailFound, setMailFound] = useState(reduce)
  useMotionValueEvent(clock, 'change', t => {
    const next = scenes.findLastIndex(s => s.start <= t)
    const spoken = scenes.findLastIndex(s => s.start + speechLength <= t)
    if (next !== scene) setScene(next)
    if (spoken !== command) setCommand(spoken)
    if ((t >= notesDone) !== finished) setFinished(t >= notesDone)
    if ((t >= mailDone) !== mailFound) setMailFound(t >= mailDone)
  })

  useEffect(() => {
    if (reduce) { clock.set(duration); return }
    if (!visible || paused) return
    let last = performance.now()
    const resetTime = () => { last = performance.now() }
    document.addEventListener('visibilitychange', resetTime)
    let frame: number
    const tick = (now: number) => {
      const elapsed = Math.max(0, now - last)
      last = now
      if (!document.hidden) {
        const t = (clock.get() + elapsed / 1000) % duration
        clock.set(t)
        // Accumulate rotation across loops without spinning backwards on seek.
        turn.set(turn.get() + spinSpeed(t) * elapsed / 1000)
      }
      frame = requestAnimationFrame(tick)
    }
    frame = requestAnimationFrame(tick)
    return () => {
      cancelAnimationFrame(frame)
      document.removeEventListener('visibilitychange', resetTime)
    }
  }, [clock, turn, visible, paused, reduce])

  return { stage, clock, turn, scene, command, finished, mailFound, paused, setPaused, reduce }
}

function AppIcon({ notes }: { notes: boolean }) {
  return (
    <svg viewBox="0 0 40 40" className="size-[4cqw] rounded-[1cqw] shadow-xs" aria-hidden>
      {notes ? <>
        <rect width="40" height="40" fill="white" />
        <path fill="#ffce48" d="M0 0h40v11H0z" />
        <path stroke="#dbd8d0" strokeWidth="2" d="M6 18h28M6 25h28M6 32h28" />
      </> : <>
        <rect width="40" height="40" fill="#3187eb" />
        <rect x="6" y="10" width="28" height="20" rx="3" fill="white" />
        <path d="m6 12 14 10 14-10M6 29l10-10m8 0 10 10" fill="none" stroke="#3187eb" strokeWidth="1.4" />
      </>}
    </svg>
  )
}

function Titlebar({ app, status }: { app: 'Notes' | 'Mail'; status: Status }) {
  return (
    <div className="relative flex h-[7.8cqw] items-center justify-between border-b border-desk-line bg-desk-cell px-[2.5cqw] text-[2.25cqw] font-medium">
      <div className="flex gap-[.9cqw]" aria-hidden>
        {['#ff625a', '#ffbd45', '#2fca48'].map(color => <i key={color} className="size-[1.65cqw] rounded-full" style={{ background: color }} />)}
      </div>
      <span className="absolute left-1/2 flex -translate-x-1/2 items-center gap-[1.1cqw] text-[2.55cqw]"><AppIcon notes={app === 'Notes'} />{app}</span>
      {status !== 'Idle' && (
        <span className={`flex items-center gap-[.9cqw] ${status === 'Done' ? 'text-ok-fg' : 'text-desk-2'}`}>
          {status === 'Done'
            ? <svg aria-hidden viewBox="0 0 12 12" className="size-[2.3cqw] fill-none stroke-current stroke-2"><path d="m1 6 3 3 7-7"/></svg>
            : <i className={`size-[1.3cqw] rounded-full ${status === 'Paused' ? 'bg-amber-500' : 'bg-blue-500'}`} />}
          {status}
        </span>
      )}
    </div>
  )
}

const paths = {
  Notes: {
    t: [1.35, 2, 2.4, 3.2, 4, 5.1, 6.3, 7.8, 11.35, 11.8, 12.6],
    x: [63, 15, 15, 41, 24, 44, 48, 44, 44, 9, 20],
    y: [16, 18, 18, 18, 22, 22, 27, 27, 27, 28, 28],
  },
  Mail: {
    t: [4.55, 5.1, 5.65, 6.4, 7.3, 7.6, 8.45],
    x: [85, 40, 50, 69, 41, 41, 51],
    y: [43, 47, 47, 50, 57, 57, 57],
  },
}

function Agent({ clock, app }: { clock: Clock; app: keyof typeof paths }) {
  const p = paths[app]
  const notes = app === 'Notes'
  const move = { ease: cubicBezier(0.32, 0.08, 0.12, 1) }
  const x = useTransform(clock, p.t, p.x.map(x => x + 'cqw'), move)
  const y = useTransform(clock, p.t, p.y.map(y => y + 'cqw'), move)
  const end = notes ? notesDone : mailDone
  const opacity = useTransform(clock, [p.t[0] - 0.2, p.t[0] + 0.1, end, end + 0.3], [0, 1, 1, 0])
  const rotate = useTransform(clock, p.t, p.x.map((v, i) => i && v < p.x[i - 1] ? -14 : 5))
  return (
    <motion.div aria-hidden className="pointer-events-none absolute top-0 left-0 z-10" style={{ x, y, opacity }}>
      <motion.svg viewBox="-1 -1 12 21" className="w-[2.65cqw] origin-top-left overflow-visible drop-shadow-sm" style={{ rotate }}>
        <path d={ARROW} stroke="white" fill="#141416" strokeWidth="1.6" paintOrder="stroke" />
      </motion.svg>
      <span className="absolute top-[3.5cqw] left-[2.5cqw] whitespace-nowrap rounded-full bg-[#141416] px-[1.5cqw] py-[.5cqw] text-[2.1cqw] font-medium text-white shadow-sm">
        task {notes ? 1 : 2}
      </span>
    </motion.div>
  )
}

function Highlight({ clock, app, children }: { clock: Clock; app: keyof typeof paths; children: string }) {
  const notes = app === 'Notes'
  const end = notes ? notesDone : mailDone
  const scaleX = useTransform(clock, [end - 1.1, end - 0.15], [0, 1], { ease: easeOut })
  return (
    <span className="relative isolate">
      <motion.span aria-hidden className={`absolute -inset-x-[.45cqw] inset-y-0 -z-10 origin-left rounded-[.6cqw] ${notes ? 'bg-[#ffdd69] dark:bg-amber-600/60' : 'bg-[#bbdcff] dark:bg-blue-500/60'}`} style={{ scaleX }} />
      {children}
    </span>
  )
}

function Windows({ clock, notes, mail }: { clock: Clock; notes: Status; mail: Status }) {
  const focus = useTransform(clock, [4.2, 4.75], [0.64, 1])
  const rise = useTransform(clock, [4.2, 4.8], ['2cqw', '0cqw'], { ease: easeOut })
  const scroll = useTransform(clock, [3.25, 3.95, 11.3, 11.85], ['0cqw', '-4.9cqw', '-4.9cqw', '-9.8cqw'], { ease: easeOut })
  const open = useTransform(clock, [5.65, 6.25], ['100%', '0%'], { ease: easeOut })
  const win = 'absolute w-[70%] overflow-hidden rounded-[2.5cqw] bg-tile text-[2.85cqw] leading-[4.6cqw] shadow-[0_0_0_1px_var(--color-desk-ring),0_3cqw_7cqw_-2cqw_rgba(25,22,16,.22)]'
  return (
    <>
      <div className={`${win} top-[5cqw] left-[5%]`}>
        <Titlebar app="Notes" status={notes} />
        <div className="mx-[4cqw] mt-[1.2cqw] mb-[2cqw] h-[19.6cqw] overflow-hidden leading-[4.9cqw]">
          <motion.div className="grid grid-cols-[15cqw_1fr] tabular-nums" style={{ y: scroll }}>
            <p className="col-span-2 text-[3.4cqw] font-semibold tracking-tight">Friday agenda</p>
            <span>9:00 AM</span><span>Team breakfast</span>
            <span>10:30 AM</span><span>Product sync</span>
            <span>1:00 PM</span><span>Lunch with Sam</span>
            <span><Highlight clock={clock} app="Notes">3:00 PM</Highlight></span><span>Design review</span>
            <span>4:30 PM</span><span>Team retro</span>
          </motion.div>
        </div>
      </div>
      <motion.div className={`${win} top-[34cqw] right-[5%]`} style={{ opacity: focus, y: rise }}>
        <Titlebar app="Mail" status={mail} />
        <div className="relative h-[22cqw] overflow-hidden">
          {['Design review', 'Weekly roundup', 'Project files'].map((subject, i) => (
            <div key={subject} className="flex h-[7.35cqw] items-center gap-[2cqw] border-b border-desk-line px-[3cqw]">
              <i className={`size-[1.5cqw] rounded-full ${i === 0 ? 'bg-blue-500' : 'bg-track'}`} />
              {subject}<span className="ml-auto text-[2.35cqw] text-desk-3">{['9:41', '9:12', '8:53'][i]}</span>
            </div>
          ))}
          <motion.div className="absolute inset-0 bg-tile px-[3cqw] pt-[2.4cqw]" style={{ y: open }}>
            <div className="flex items-center gap-[1.7cqw]">
              <span className="grid size-[7cqw] place-items-center rounded-full bg-[#e6dafb] text-[2.6cqw] font-medium text-[#543880]">MC</span>
              <div className="leading-[3.6cqw]"><p className="font-semibold">Maya Chen</p><p className="text-[2.5cqw] text-desk-2">Re: Design review</p></div>
              <span className="ml-auto self-start text-[2.35cqw] text-desk-3">9:41</span>
            </div>
            <p className="mt-[2cqw]">I booked <Highlight clock={clock} app="Mail">Room 4</Highlight> for Friday.</p>
          </motion.div>
        </div>
      </motion.div>
      <Agent app="Notes" clock={clock} />
      <Agent app="Mail" clock={clock} />
    </>
  )
}

const firstTask = scenes[0].start + speechLength
const resume = scenes[3].start + speechLength

function smooth(t: number) {
  const x = Math.max(0, Math.min(1, t))
  return x * x * (3 - 2 * x)
}

function spinSpeed(t: number) {
  const start = scenes[scenes.findLastIndex(scene => scene.start <= t)].start
  if (t >= mailDone && t < scenes[3].start) return 0
  const from = start === scenes[3].start ? 0 : 15
  const age = t - start
  return from + (90 - from) * smooth(age / 0.34) - 75 * smooth((age - speechLength) / 0.7)
}

function Word({ clock, start, word }: { clock: Clock; start: number; word: string }) {
  // A fractional track grows to the word's own width, including its leading space.
  const progress = useTransform(clock, [start, start + 0.16], [0, 1], { ease: easeOut })
  const columns = useTransform(progress, value => `${value}fr`)
  const opacity = useTransform(progress, [0.45, 1], [0, 1])
  return (
    <motion.span className="inline-grid" style={{ gridTemplateColumns: columns, opacity }}>
      <span className="min-w-0 whitespace-pre">{word}</span>
    </motion.span>
  )
}

function Overlay({ clock, turn, scene, finished, reduce }: {
  clock: Clock; turn: Clock; scene: number; finished: boolean; reduce: boolean
}) {
  const start = finished ? notesDone : scenes[scene].start
  const end = finished ? duration : scenes[scene + 1]?.start ?? notesDone
  const text = finished ? 'Design review at 3 PM in Room 4.' : scenes[scene].phrase
  const words = text.split(' ')
  // Mail keeps working when Notes pauses. The overlay rests only once Mail finishes.
  const transition = (time: number) => smooth((clock.get() - time) / 0.3)
  const resting = useTransform(() => transition(mailDone) - transition(resume))
  const working = useTransform(() => transition(firstTask) - resting.get() - transition(notesDone))
  const speech = useTransform(() => {
    const age = clock.get() - start
    return finished ? 0 : smooth(age / 0.16) - smooth((age - speechLength) / 0.22)
  })
  const blink = useTransform(() => Math.sin(transition(firstTask) * Math.PI) ** 4)
  const opacity = useTransform(clock, [start, start + 0.28, end - 0.16, end], [0, 1, 1, 0], { ease: [easeOut, easeOut, smooth] })
  const filter = useTransform(opacity, v => `blur(${1.25 * (1 - v)}cqw)`)
  const scale = useTransform(opacity, [0, 1], [0.95, 1])
  const y = useTransform(opacity, [0, 1], ['-1.75cqw', '0cqw'])
  return (
    <div className="absolute inset-x-0 top-[5cqw]">
      <VoiceIndicator turn={turn} speech={speech} working={working} resting={resting} blink={blink} />
      <motion.div style={reduce ? {} : { opacity, scale, y, filter }}
        className={`${voiceGlass} mx-auto mt-[2.5cqw] flex w-fit max-w-[94%] origin-top flex-wrap justify-center px-[4cqw] py-[2.8cqw] text-[3.85cqw] leading-[1.18] font-medium tracking-[-.015em]`}>
        {reduce || finished ? text : words.map((word, i) => (
          <Word key={`${scene}-${i}`} clock={clock} start={start + i * speechLength / words.length} word={i ? ' ' + word : word} />
        ))}
      </motion.div>
    </div>
  )
}

function Segment({ clock, index, onClick }: { clock: Clock; index: number; onClick: () => void }) {
  const { start, label } = scenes[index]
  const scaleX = useTransform(clock, [start, scenes[index + 1]?.start ?? duration], [0, 1])
  return (
    <button type="button" onClick={onClick} title={label} aria-label={label} className="group flex h-11 flex-1 cursor-pointer items-center px-0.5">
      <span className="block h-1 w-full overflow-hidden rounded-full bg-track transition-transform group-hover:scale-y-150">
        <motion.span className="block size-full origin-left rounded-full bg-ink" style={{ scaleX }} />
      </span>
    </button>
  )
}

export function VoiceDemo() {
  const { stage, clock, turn, scene, command, finished, mailFound, paused, setPaused, reduce } = useDemoClock()
  const { phrase } = scenes[scene]
  const { notes, mail } = scenes[command] ?? { notes: 'Idle', mail: 'Idle' }
  const notesStatus = finished ? 'Done' : notes
  const mailStatus = mailFound ? 'Done' : mail
  const action = reduce ? 'Next step' : paused ? 'Play demo' : 'Pause demo'
  const seek = (index: number, still = reduce || paused) => {
    // A manually selected step should rest on a readable caption, before its exit.
    clock.set(still ? (scenes[index + 1]?.start ?? duration) - 0.7 : scenes[index].start)
  }
  const button = 'grid size-11 shrink-0 cursor-pointer place-items-center rounded-full transition-[background-color,transform] hover:bg-ink/5 active:scale-95'
  return (
    <div ref={stage} role="group" aria-label="Hush Voice demo" className="desk max-sm:-mx-3">
      <div className="relative h-[100cqw] overflow-hidden rounded-[22px] bg-wall text-desk-fg" aria-hidden>
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,color-mix(in_srgb,var(--color-ink)_8%,transparent)_1px,transparent_0)] bg-[size:18px_18px]" />
        <div className="absolute inset-x-0 top-[32cqw]">
          <Windows clock={clock} notes={notesStatus} mail={mailStatus} />
        </div>
        <Overlay clock={clock} turn={turn} scene={scene} finished={finished} reduce={reduce} />
      </div>
      <span className="sr-only" aria-live={paused || reduce ? 'polite' : 'off'}>
        {finished ? 'Design review at 3 PM in Room 4.' : phrase} Notes: {notesStatus}. Mail: {mailStatus}.
      </span>
      <div className="mt-2 flex items-center gap-1">
        <button type="button" className={button} aria-label={action} title={action} onClick={() => reduce ? seek((scene + 1) % scenes.length) : setPaused(!paused)}>
          <svg aria-hidden viewBox="0 0 20 20" className="size-5 fill-current">
            {paused || reduce ? <path d="M5 3 17 10 5 17Z"/> : <path d="M4 3h4v14H4zM12 3h4v14h-4z" />}
          </svg>
        </button>
        {scenes.map((s, i) => <Segment key={s.label} clock={clock} index={i} onClick={() => seek(i)} />)}
        <button type="button" className={button} aria-label="Replay demo" title="Replay demo" onClick={() => { setPaused(false); seek(0, reduce) }}>
          <svg aria-hidden viewBox="0 0 20 20" className="size-5 fill-none stroke-current [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:1.65]">
            <path d="M3 8a7 7 0 1 1 1 6M3 3v5h5" />
          </svg>
        </button>
      </div>
      <p className="text-center text-caption text-mute">Demo only · No mic required</p>
    </div>
  )
}
