import { useEffect, useRef } from 'react'
import { animate as run, motion, useAnimate, useReducedMotion, useSpring } from 'motion/react'

// The Hush mascot from the brand kit (hush-brand/t3/hush-icon.svg): a soft cursor with two eyes.
const BODY =
  'M298.90,175.80A160.00,160.00 0 0 0 60.22,341.50L219.04,1242.24A180.00,180.00 0 0 0 532.45,1328.73L579.64,1274.16A80.00,80.00 0 0 1 706.12,1281.25L905.43,1571.85A150.00,150.00 0 0 0 1112.37,1611.80L1232.61,1531.60A150.00,150.00 0 0 0 1271.28,1319.41L1112.60,1098.10A80.00,80.00 0 0 1 1163.73,972.70L1113.23,981.60A160.00,160.00 0 0 0 1166.56,686.12Z'

type Props = {
  className?: string
  eye?: string
  /** Eyes follow the pointer. */
  track?: boolean
  /** Bump this number to make it wiggle. */
  wiggle?: number
}

export function Mascot({ className = '', eye = '#fff', track = false, wiggle = 0 }: Props) {
  const reduce = useReducedMotion()
  const svg = useRef<SVGSVGElement>(null)
  const [scope, animate] = useAnimate<SVGGElement>()
  const ex = useSpring(0, { stiffness: 260, damping: 22 })
  const ey = useSpring(0, { stiffness: 260, damping: 22 })

  // Blink now and then: a quick squash of both eyes.
  useEffect(() => {
    if (reduce) return
    let t: number
    const loop = () => {
      t = window.setTimeout(() => {
        if (scope.current) animate(scope.current, { scaleY: [1, 0.1, 1] }, { duration: 0.2, ease: 'easeInOut' })
        loop()
      }, 2600 + Math.random() * 4200)
    }
    loop()
    return () => window.clearTimeout(t)
  }, [reduce, animate, scope])

  useEffect(() => {
    if (wiggle && svg.current) run(svg.current, { rotate: [0, -12, 10, -7, 4, 0] }, { duration: 0.7, ease: 'easeInOut' })
  }, [wiggle])

  useEffect(() => {
    if (!track || reduce) return
    const move = (e: PointerEvent) => {
      const r = svg.current?.getBoundingClientRect()
      if (!r) return
      const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2)
      const d = Math.hypot(dx, dy) || 1, k = Math.min(d / 320, 1) * 70
      ex.set((dx / d) * k)
      ey.set((dy / d) * k)
    }
    window.addEventListener('pointermove', move, { passive: true })
    return () => window.removeEventListener('pointermove', move)
  }, [track, reduce, ex, ey])

  return (
    <motion.svg
      ref={svg}
      viewBox="-20 -20 1581 1734"
      className={className}
      aria-hidden="true"
      style={{ originX: 0.5, originY: 0.6, overflow: 'visible' }}
    >
      <path fill="currentColor" d={BODY} />
      <motion.g style={{ x: ex, y: ey }}>
        <g ref={scope} fill={eye} style={{ transformBox: 'fill-box', transformOrigin: 'center' }}>
          <ellipse cx="481.3" cy="829.0" rx="95.0" ry="135.0" transform="rotate(-10 481.3 829.0)" />
          <ellipse cx="806.3" cy="771.7" rx="95.0" ry="135.0" transform="rotate(-10 806.3 771.7)" />
        </g>
      </motion.g>
    </motion.svg>
  )
}

/** The app icon: the mascot on the light brand tile. */
export function AppIcon({ size = 76, track = false, wiggle = 0, onClick }: { size?: number; track?: boolean; wiggle?: number; onClick?: () => void }) {
  return (
    <motion.div
      onClick={onClick}
      whileHover={{ rotate: -4, scale: 1.03 }}
      whileTap={{ scale: 0.94 }}
      transition={{ type: 'spring', stiffness: 400, damping: 18 }}
      className="grid shrink-0 cursor-pointer place-items-center bg-gradient-to-b from-white to-[#eeebe4] text-ink shadow-[0_0_0_.5px_rgba(17,17,20,.08),inset_0_1px_0_#fff,0_14px_30px_-12px_rgba(30,20,60,.35)]"
      style={{ width: size, height: size, borderRadius: size * 0.235 }}
      role="img"
      aria-label="Hush"
    >
      <Mascot className="h-[60%] w-[52%]" track={track} wiggle={wiggle} />
    </motion.div>
  )
}
