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
  dark: 'bg-ink text-white hover:bg-black',
  soft: 'bg-paper-2 text-ink hover:bg-[#e0ddd4]',
  'soft-dark': 'bg-[#26262c] text-[#ecebf0] hover:bg-[#303037]',
}
const sizes = { sm: 'h-9 px-4 text-sm', md: 'h-11 px-5 text-base', lg: 'h-14 px-7 text-[19px]' }

export function buttonClass(variant: Variant = 'dark', size: keyof typeof sizes = 'md') {
  return `inline-flex items-center justify-center gap-2 rounded-full whitespace-nowrap transition-colors ${variants[variant]} ${sizes[size]}`
}

/** A link that presses in a little when tapped. */
export function ButtonLink({ variant, size, className = '', ...rest }: HTMLMotionProps<'a'> & { variant?: Variant; size?: keyof typeof sizes }) {
  return <motion.a whileTap={{ scale: 0.97 }} className={`${buttonClass(variant, size)} ${className}`} {...rest} />
}

export function ArrowDown() {
  return (
    <svg viewBox="0 0 24 24" className="size-[1em]" fill="none" stroke="currentColor" strokeWidth={2.2} strokeLinecap="round" strokeLinejoin="round">
      <path d="M12 4v14M6 12l6 6 6-6" />
    </svg>
  )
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
  c: 'text-[#6f6d78]',
  r: 'text-[#9db4ff]',
  s: 'text-[#e6c98a]',
  add: 'text-[#9fd48f]',
  chg: 'text-[#f0b46b]',
  h: 'text-[#b9a6ff]',
  f: 'text-[#a9a4ff]',
  d: 'text-[#6f6d78]',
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
              className="rounded-full bg-ink px-4.5 py-2.5 text-sm text-white shadow-[0_12px_30px_-12px_rgba(17,17,20,.5)]"
            >
              {msg.text}
            </motion.div>
          )}
        </AnimatePresence>
      </div>
    </ToastCtx.Provider>
  )
}
