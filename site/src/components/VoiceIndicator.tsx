import { motion, useTransform, type MotionValue } from 'motion/react'
import cursor from '../assets/hush-default.webp'

type Value = MotionValue<number>
type IndicatorProps = { turn: Value; speech: Value; working: Value; resting: Value; blink: Value }

export const voiceGlass = 'rounded-full bg-[#fffaf1]/90 text-[#2b1f17] shadow-[inset_0_1px_1px_#ffffffc0,0_0_0_1px_#5d3a1b22,0_1cqw_3cqw_-1cqw_#39230e2b] backdrop-blur-xl dark:bg-[#393331]/85 dark:text-[#fff7e8] dark:shadow-[inset_0_1px_1px_#ffffff26,0_0_0_1px_#ffffff14,0_1cqw_3cqw_-1cqw_#0006]'

function Label({ text, amount, direction }: { text: string; amount: Value; direction: number }) {
  const y = useTransform(() => (1 - amount.get()) * direction * 2.25 + 'cqw')
  const filter = useTransform(amount, v => `blur(${(1 - v) * 0.85}cqw)`)
  return <motion.span className="absolute" style={{ opacity: amount, y, filter }}>{text}</motion.span>
}

function Bar({ index, turn, speech }: { index: number; turn: Value; speech: Value }) {
  const height = useTransform(() => {
    const wave = Math.sin(turn.get() * Math.PI / 30 + index * 1.2)
    const pulse = Math.cos(turn.get() * Math.PI / 18 - index * 0.8)
    const peak = 4 - Math.abs(index - 3)
    return (3 + peak * (0.7 + speech.get() * (2.4 + 1.3 * wave + 0.8 * pulse))) / 4 + 'cqw'
  })
  return <motion.i className="w-[.625cqw] rounded-full bg-current" style={{ height }} />
}

function Dot({ index, turn }: { index: number; turn: Value }) {
  const lift = useTransform(turn, angle => Math.max(0, Math.sin(angle * Math.PI / 9 - index * 1.05)))
  const opacity = useTransform(lift, [0, 1], [0.48, 1])
  const y = useTransform(lift, [0, 1], ['.375cqw', '-.625cqw'])
  return <motion.i className="size-[1.125cqw] rounded-full bg-current" style={{ opacity, y }} />
}

// The Mac capsule is 196 × 48 points. One point here is a quarter of a
// container unit, including the fixed stop target and the animated bars.
export function VoiceIndicator({ turn, speech, working, resting, blink }: IndicatorProps) {
  const listening = useTransform(() => 1 - working.get() - resting.get())
  const scale = useTransform(speech, [0, 1], [1, 1.04])
  const eyes = useTransform(() => 0.14 + 0.86 * (1 - resting.get()) * (1 - blink.get()))
  const bars = useTransform(() => listening.get() + (1 - listening.get()) * speech.get())
  const dots = useTransform(() => working.get() * (1 - speech.get()))
  const pause = useTransform(() => resting.get() * (1 - speech.get()))

  return (
    <div className={`${voiceGlass} relative mx-auto flex h-[12cqw] w-[49cqw] items-center`}>
      <div className="absolute left-[1.25cqw] grid size-[9.5cqw] place-items-center">
        <motion.span className="absolute inset-0 rounded-full bg-linear-to-b from-white to-[#c1a788]" style={{ rotate: turn }} />
        <motion.div className="relative size-[9cqw] overflow-hidden rounded-full" style={{ scale }}>
          <img src={cursor} alt="" className="size-full" />
          <svg viewBox="0 0 1024 1024" className="absolute inset-0 size-full fill-white">
            <motion.g style={{ scaleY: eyes, transformOrigin: 'center', transformBox: 'fill-box' }}>
              <ellipse cx="398" cy="511" rx="53" ry="94" transform="rotate(-16 398 511)" />
              <ellipse cx="565" cy="476" rx="60" ry="105" transform="rotate(-6 565 476)" />
            </motion.g>
          </svg>
        </motion.div>
      </div>
      <div className="absolute left-[12.75cqw] flex items-center font-[ui-rounded,system-ui,sans-serif] text-[3.25cqw] font-semibold tracking-normal">
        <Label text="Listening" amount={listening} direction={-1} />
        <Label text="Working" amount={working} direction={1} />
        <Label text="Paused" amount={resting} direction={-1} />
      </div>
      <div className="absolute left-[29.75cqw] grid w-[7.5cqw] place-items-center text-[#7b5236] dark:text-[#edc79e]">
        <motion.div className="absolute flex items-center gap-[.5cqw]" style={{ opacity: bars }}>
          {[0, 1, 2, 3, 4, 5, 6].map(i => <Bar key={i} index={i} turn={turn} speech={speech} />)}
        </motion.div>
        <motion.div className="absolute flex gap-[1cqw]" style={{ opacity: dots }}>
          {[0, 1, 2].map(i => <Dot key={i} index={i} turn={turn} />)}
        </motion.div>
        <motion.svg viewBox="0 0 16 16" className="absolute size-[3.5cqw] fill-current" style={{ opacity: pause }}>
          <rect x="3" y="2" width="4" height="12" rx="1" />
          <rect x="9" y="2" width="4" height="12" rx="1" />
        </motion.svg>
      </div>
      <span className="absolute right-[2.5cqw] grid size-[7cqw] place-items-center rounded-full bg-current">
        <span className="size-[2.5cqw] rounded-[.6cqw] bg-[#fffaf1] dark:bg-[#393331]" />
      </span>
    </div>
  )
}
