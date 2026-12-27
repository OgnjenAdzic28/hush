import { createContext, useCallback, useContext, useRef, useState, type ReactNode } from 'react'
import { AnimatePresence, motion, type HTMLMotionProps } from 'motion/react'
import type { Line, Seg } from '../lib/data'

export const easeOut = [0.2, 0.8, 0.2, 1] as const

/** Fades a block up once, the first time it scrolls into view. */
export function Reveal({ delay = 0, className, children, ...rest }: HTMLMotionProps<'div'> & { delay?: number }) {
  return (
    <motion.div
      initial={{ opacity: 0, y: 18 }}
      whileInView={{ opacity: 1, y: 0 }}
      viewport={{ once: true, margin: '0px 0px -10% 0px' }}
      transition={{ duration: 0.7, ease: easeOut, delay }}
      className={className}
      {...rest}
    >
      {children}
    </motion.div>
  )
}

type Variant = 'dark' | 'soft' | 'soft-dark'
const variants: Record<Variant, string> = {
  dark: 'bg-accent text-on-accent hover:bg-accent/90',
  soft: 'bg-paper-2 text-ink hover:bg-line',
  'soft-dark': 'bg-[#26263d] text-[#eeefff] hover:bg-[#343452]',
}
/** Every button on the page is this one size, from the header to the closing block. */
export function buttonClass(variant: Variant = 'dark') {
  return `inline-flex h-10 items-center justify-center gap-2 rounded-full px-[18px] text-body whitespace-nowrap transition-colors ${variants[variant]}`
}

/** A link that presses in a little when tapped. */
export function ButtonLink({ variant, className = '', ...rest }: HTMLMotionProps<'a'> & { variant?: Variant }) {
  return <motion.a whileTap={{ scale: 0.97 }} className={`${buttonClass(variant)} ${className}`} {...rest} />
}

/** Copies text; the label swaps to a check with a short blur crossfade. */
export function CopyButton({ text, label = 'Copy', className = '', icon }: { text: string; label?: string; className?: string; icon?: ReactNode }) {
  const [done, setDone] = useState(false)
  const timer = useRef<number>(undefined)
  const toast = useToast()
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text)
    } catch {
      return
    }
    setDone(true)
    toast('Copied. Paste it in your terminal.')
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setDone(false), 1600)
  }
  return (
    <motion.button whileTap={{ scale: 0.96 }} onClick={copy} className={`relative overflow-hidden ${className}`} aria-label={`${label}: ${text}`}>
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.span
          key={done ? 'done' : 'idle'}
          initial={{ opacity: 0, y: 8, filter: 'blur(4px)' }}
          animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
          exit={{ opacity: 0, y: -8, filter: 'blur(4px)' }}
          transition={{ duration: 0.22, ease: easeOut }}
          className="inline-flex items-center gap-2"
        >
          {done ? (
            <svg viewBox="0 0 24 24" className="size-[1em]" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 6 9 17l-5-5" />
            </svg>
          ) : (
            icon
          )}
          {done ? 'Copied' : label}
        </motion.span>
      </AnimatePresence>
    </motion.button>
  )
}

const segClass: Record<Seg[0], string> = {
  '': '',
  c: 'text-[#6f6c66]',
  r: 'text-white',
  s: 'text-[#e6c98a]',
  add: 'text-[#9fd48f]',
  chg: 'text-[#f0b46b]',
  del: 'text-[#ef8a80]',
  h: 'text-white font-medium',
  f: 'text-[#cccac4]',
  d: 'text-[#6f6c66]',
}

export function Segs({ line }: { line: Line }) {
  return (
    <>
      {line.map(([k, t], i) => (
        <span key={i} className={segClass[k]}>
          {t}
        </span>
      ))}
    </>
  )
}

/* Toasts */
const ToastCtx = createContext<(msg: string, ms?: number) => void>(() => {})
export const useToast = () => useContext(ToastCtx)

export function ToastProvider({ children }: { children: ReactNode }) {
  const [msg, setMsg] = useState<{ id: number; text: string } | null>(null)
  const timer = useRef<number>(undefined)
  const show = useCallback((text: string, ms = 2400) => {
    setMsg({ id: Date.now(), text })
    window.clearTimeout(timer.current)
    timer.current = window.setTimeout(() => setMsg(null), ms)
  }, [])
  return (
    <ToastCtx.Provider value={show}>
      {children}
      <div className="toast-layer pointer-events-none fixed inset-x-0 bottom-7 z-50 flex justify-center px-4">
        <AnimatePresence>
          {msg && (
            <motion.div
              key={msg.id}
              initial={{ opacity: 0, y: 16, scale: 0.96 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, y: 8, scale: 0.98 }}
              transition={{ type: 'spring', stiffness: 420, damping: 32 }}
              className="rounded-full bg-ink px-4.5 py-2.5 text-caption text-on-ink shadow-[0_12px_30px_-12px_rgba(0,0,0,.5)]"
            >
              {msg.text}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  )
}
