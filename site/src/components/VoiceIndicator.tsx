import { useId } from 'react'
import { motion, useTransform, type MotionValue } from 'motion/react'

type Value = MotionValue<number>

// Use the same paths and point sizes as the Mac overlay. Keep the cursor
// outside the rotating layer so its eyes stay level as the glass turns.
const glass = 'M28 1C36 1 39 7 41 10C44 13 54 12 54 24C54 30 50 33 49 37C48 42 49 50 38 53C32 55 28 50 23 51C12 53 5 49 5 41C5 35 6 34 4 29C-2 17 5 12 12 10C18 9 19 1 28 1Z'
const cursor = 'M4.5 1C2.8 0 .6 1.6 1 3.5L3.5 17C4 19.6 6.7 20.2 8.3 18.3Q10 16 11 18L14 22.4Q15.3 24.4 17.2 23L19 21.8Q21 20.5 19.6 18.6L17.1 15.2Q16.2 13.7 18 13.3C20.6 12.9 20.7 10.1 18.2 8.8Z'

function Glass({ turn, light }: { turn: Value; light: Value }) {
  const id = useId()
  return (
    <motion.svg viewBox="0 0 56 55" className="absolute inset-0 w-full overflow-visible" style={{ rotate: turn }}>
      <defs>
        <linearGradient id={id + 'base'} x2="1" y2="1">
          <stop className="[stop-color:#d4f2ff] dark:[stop-color:#85bfd9]" />
          <stop offset="1" className="[stop-color:#a3b0f0] dark:[stop-color:#52529c]" />
        </linearGradient>
        <radialGradient id={id + 'light'} cx=".7" cy=".85" r=".83">
          <stop offset=".09" stopColor="#4d5ef5" />
          <stop offset=".54" stopColor="#40adff" />
          <stop offset="1" stopColor="#80f5eb" />
        </radialGradient>
        <filter id={id + 'blur'}><feGaussianBlur stdDeviation="4" /></filter>
        <clipPath id={id + 'clip'}><path d={glass} /></clipPath>
      </defs>
      <path d={glass} fill={`url(#${id}base)`} />
      <motion.path d={glass} fill={`url(#${id}light)`} style={{ opacity: light }} />
      <g clipPath={`url(#${id}clip)`} fill="none" stroke="white">
        <path d={glass} strokeWidth="8" filter={`url(#${id}blur)`} className="opacity-80 dark:opacity-50" />
        <path d={glass} strokeWidth="1.6" opacity=".64" />
      </g>
      <path d={glass} fill="none" stroke="black" strokeWidth=".6" className="opacity-15 dark:opacity-40" />
    </motion.svg>
  )
}

function Label({ text, amount }: { text: string; amount: Value }) {
  const y = useTransform(amount, [0, 1], [text === 'Working' ? 14 : -14, 0])
  return <motion.text x="46" y="72" style={{ opacity: amount, y }}>{text}</motion.text>
}

type IndicatorProps = { turn: Value; light: Value; working: Value; resting: Value; blink: Value }

export function VoiceIndicator({ turn, light, working, resting, blink }: IndicatorProps) {
  const id = useId()
  // Motion writes ry as a CSS length. WebKit ignores a unitless value.
  const eye = useTransform(() => `${0.55 + 1.75 * (1 - resting.get()) * (1 - blink.get())}px`)
  const listening = useTransform(() => 1 - working.get() - resting.get())
  const width = useTransform(() => 89 - working.get() * 5 - resting.get() * 11)
  const inset = useTransform(width, w => (110 - w) / 2)
  const stop = useTransform(width, w => 55 + w / 2 - 14.5)

  return (
    <div className="relative mx-auto w-[27.5cqw] drop-shadow-[0_1cqw_2.25cqw_#0002]">
      <svg viewBox="0 0 110 82" className="w-full overflow-visible text-[#242424] dark:text-[#f0f0f0]">
        <motion.rect x={inset} y="54.5" width={width} height="27" rx="13.5" className="fill-[#f2f2f2] dark:fill-[#212121]" stroke="currentColor" strokeOpacity=".15" />
        <clipPath id={id + 'labels'}><rect x="15" y="57.5" width="62" height="21" /></clipPath>
        <g clipPath={`url(#${id}labels)`} textAnchor="middle" fill="currentColor" fontFamily="system-ui" fontWeight="600" fontSize="11">
          <Label text="Listening" amount={listening} />
          <Label text="Working" amount={working} />
          <Label text="Paused" amount={resting} />
        </g>
        <motion.g style={{ x: stop }}>
          <circle cy="68" r="8" fill="currentColor" />
          <rect x="-3" y="65" width="6" height="6" rx="1.4" className="fill-[#f5f5f5] dark:fill-[#212121]" />
        </motion.g>
      </svg>
      <div className="absolute top-[1.375cqw] left-1/2 w-[14cqw] -translate-x-1/2">
        <Glass turn={turn} light={light} />
        <svg viewBox="0 0 56 55" className="relative w-full">
          <mask id={id} maskUnits="userSpaceOnUse" x="0" y="0" width="21" height="24">
            <path d={cursor} fill="white" />
            <g transform="rotate(-9.74)">
              <motion.ellipse cx="5.5" cy="11.7" rx="1.55" ry={eye} />
              <motion.ellipse cx="10.7" cy="11.7" rx="1.55" ry={eye} />
            </g>
          </mask>
          <rect width="21" height="24" transform="translate(18 16) scale(1.048 1.042)" mask={`url(#${id})`} fill="#121a2e" />
        </svg>
      </div>
    </div>
  )
}
