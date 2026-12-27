import { useEffect, useRef } from 'react'
import { motion, useAnimate, useReducedMotion, useSpring } from 'motion/react'

import lightIcon from '../assets/hush-default.webp'
import darkIcon from '../assets/hush-dark.webp'

// The Icon Composer exports omit the eye layer so we can animate it here.
const BODY = 'M340 167C240 121 168 179 187 284L261 692C278 787 364 809 429 740L458 709C478 688 499 692 516 718L592 829C622 873 668 883 718 850L765 819C814 787 823 738 789 691L710 583C691 557 699 539 730 530L776 517C865 492 881 416 792 375Z'

type Props = {
  className?: string
  eye?: string
  /** Eyes follow the pointer. */
  track?: boolean
  eyesOnly?: boolean
}

export function Mascot({ className = '', eye = 'var(--color-surface)', track = false, eyesOnly = false }: Props) {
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
    if (!track || reduce) return
    const move = (e: PointerEvent) => {
      const r = svg.current?.getBoundingClientRect()
      if (!r) return
      const dx = e.clientX - (r.left + r.width / 2), dy = e.clientY - (r.top + r.height / 2)
      const d = Math.hypot(dx, dy) || 1, k = Math.min(d / 320, 1) * 29
      ex.set((dx / d) * k)
      ey.set((dy / d) * k)
    }
    window.addEventListener('pointermove', move, { passive: true })
    return () => window.removeEventListener('pointermove', move)
  }, [track, reduce, ex, ey])

  return (
    <motion.svg
      ref={svg}
      viewBox={eyesOnly ? '0 0 1024 1024' : '180 145 680 730'}
      className={className}
      aria-hidden="true"
      style={{ originX: 0.5, originY: 0.6, overflow: 'visible' }}
    >
      {!eyesOnly && <path fill="currentColor" d={BODY} />}
      <motion.g style={{ x: ex, y: ey }}>
        <g ref={scope} style={{ fill: eye, transformBox: 'fill-box', transformOrigin: 'center' }}>
          <ellipse cx="398" cy="511" rx="53" ry="94" transform="rotate(-16 398 511)" />
          <ellipse cx="565" cy="476" rx="60" ry="105" transform="rotate(-6 565 476)" />
        </g>
      </motion.g>
    </motion.svg>
  )
}

export function IconArtwork({ size = 240 }: { size?: number }) {
  return (
    <picture className="block size-full">
      <source media="(prefers-color-scheme: dark)" srcSet={darkIcon} />
      <img src={lightIcon} alt="" width={size} height={size} className="size-full" />
    </picture>
  )
}

export function AppIcon({ size = 76, track = false }: { size?: number; track?: boolean }) {
  return (
    <motion.span
      whileHover={{ rotate: -4, scale: 1.03 }}
      transition={{ type: 'spring', stiffness: 400, damping: 18 }}
      className="relative block shrink-0 drop-shadow-[0_0.06em_0.12em_#30231729]"
      style={{ width: size, height: size, fontSize: size }}
      aria-hidden="true"
    >
      <IconArtwork size={size} />
      <Mascot className="absolute inset-0 size-full" eye="white" track={track} eyesOnly />
    </motion.span>
  )
}
