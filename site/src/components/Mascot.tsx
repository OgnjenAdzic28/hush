import { useEffect, useRef } from 'react'
import { motion, useAnimate, useReducedMotion, useSpring } from 'motion/react'

import lightIcon from '../assets/hush-default.webp'
import darkIcon from '../assets/hush-dark.webp'

// The Icon Composer exports omit the eye layer so we can animate it here.
function Eyes({ track }: { track: boolean }) {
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
      viewBox="0 0 1024 1024"
      className="absolute inset-0 size-full fill-white"
      aria-hidden="true"
      style={{ originX: 0.5, originY: 0.6, overflow: 'visible' }}
    >
      <motion.g style={{ x: ex, y: ey }}>
        <g ref={scope} style={{ transformBox: 'fill-box', transformOrigin: 'center' }}>
          <ellipse cx="398" cy="511" rx="53" ry="94" transform="rotate(-16 398 511)" />
          <ellipse cx="565" cy="476" rx="60" ry="105" transform="rotate(-6 565 476)" />
        </g>
      </motion.g>
    </motion.svg>
  )
}

export function IconArtwork() {
  return (
    <picture className="block size-full">
      <source media="(prefers-color-scheme: dark)" srcSet={darkIcon} />
      <img src={lightIcon} alt="" width={240} height={240} className="size-full" />
    </picture>
  )
}

export function AppIcon({ size, track = false }: { size: number | string; track?: boolean }) {
  return (
    <motion.span
      whileHover={{ rotate: -4, scale: 1.03 }}
      transition={{ type: 'spring', stiffness: 400, damping: 18 }}
      className="relative block shrink-0 drop-shadow-[0_0.06em_0.12em_#30231729]"
      style={{ width: size, height: size, fontSize: size }}
      aria-hidden="true"
    >
      <IconArtwork />
      <Eyes track={track} />
    </motion.span>
  )
}
