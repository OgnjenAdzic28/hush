import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, animate, motion, useReducedMotion } from 'motion/react'
import { REPO } from '../lib/data'
import { easeOut } from './ui'

const API = REPO.replace('https://github.com/', 'https://api.github.com/repos/')
const KEY = 'hush-stars'

// One request per page load, shared by every star count on the page. GitHub allows 60
// unauthenticated requests an hour per visitor IP, and a session cache keeps reloads off it.
let pending: Promise<number | null> | undefined
function fetchStars() {
  pending ??= (async () => {
    try {
      const cached = sessionStorage.getItem(KEY)
      if (cached) return Number(cached)
    } catch { /* storage blocked: just fetch */ }
    try {
      const r = await fetch(API, { headers: { Accept: 'application/vnd.github+json' } })
      if (!r.ok) return null
      const n = (await r.json()).stargazers_count
      if (typeof n !== 'number') return null
      try { sessionStorage.setItem(KEY, String(n)) } catch { /* fine without a cache */ }
      return n
    } catch {
      return null
    }
  })()
  return pending
}

function useStars() {
  const [n, setN] = useState<number | null>(null)
  useEffect(() => {
    let on = true
    fetchStars().then(v => { if (on) setN(v) })
    return () => { on = false }
  }, [])
  return n
}

const short = (n: number) => (n >= 1000 ? `${(n / 1000).toFixed(n >= 10_000 ? 0 : 1).replace(/\.0$/, '')}k` : String(Math.round(n)))

function Count({ to }: { to: number }) {
  const ref = useRef<HTMLSpanElement>(null)
  const reduce = useReducedMotion()
  useEffect(() => {
    if (!ref.current) return
    if (reduce) { ref.current.textContent = short(to); return }
    const c = animate(0, to, { duration: 0.9, ease: easeOut, onUpdate: v => { if (ref.current) ref.current.textContent = short(v) } })
    return () => c.stop()
  }, [to, reduce])
  return <span ref={ref} className="tabular-nums">{short(to)}</span>
}

export function StarIcon({ className = '' }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" className={className} aria-hidden="true">
      <path fill="currentColor" d="M8 .25a.75.75 0 0 1 .673.418l1.882 3.815 4.21.612a.75.75 0 0 1 .416 1.279l-3.046 2.97.719 4.192a.751.751 0 0 1-1.088.791L8 12.347l-3.766 1.98a.75.75 0 0 1-1.088-.79l.72-4.194L.818 6.374a.75.75 0 0 1 .416-1.28l4.21-.611L7.327.668A.75.75 0 0 1 8 .25Z" />
    </svg>
  )
}

export function GitHubMark({ className = '' }: { className?: string }) {
  return (
    <svg viewBox="0 0 16 16" className={className} aria-hidden="true">
      <path fill="currentColor" d="M8 0c4.42 0 8 3.58 8 8a8.013 8.013 0 0 1-5.45 7.59c-.4.08-.55-.17-.55-.38 0-.27.01-1.13.01-2.2 0-.75-.25-1.23-.54-1.48 1.78-.2 3.65-.88 3.65-3.95 0-.88-.31-1.59-.82-2.15.08-.2.36-1.02-.08-2.12 0 0-.67-.22-2.2.82-.64-.18-1.32-.27-2-.27-.68 0-1.36.09-2 .27-1.53-1.03-2.2-.82-2.2-.82-.44 1.1-.16 1.92-.08 2.12-.51.56-.82 1.28-.82 2.15 0 3.06 1.86 3.75 3.64 3.95-.23.2-.44.55-.51 1.07-.46.21-1.61.55-2.33-.66-.15-.24-.6-.83-1.23-.82-.67.01-.27.38.01.53.34.19.73.9.82 1.13.16.45.68 1.31 2.69.94 0 .67.01 1.3.01 1.49 0 .21-.15.45-.55.38A7.995 7.995 0 0 1 0 8c0-4.42 3.58-8 8-8Z" />
    </svg>
  )
}

/**
 * The repo's live star count, sliding in once GitHub answers. Renders nothing until then, and
 * nothing at all if GitHub can't be reached, so the link around it still reads as plain "GitHub".
 */
export function Stars({ divider = false, className = '' }: { divider?: boolean; className?: string }) {
  const n = useStars()
  return (
    <AnimatePresence initial={false}>
      {n !== null && (
        <motion.span
          initial={{ opacity: 0, width: 0, filter: 'blur(4px)' }}
          animate={{ opacity: 1, width: 'auto', filter: 'blur(0px)' }}
          transition={{ duration: 0.45, ease: easeOut }}
          className={`inline-flex items-center overflow-hidden whitespace-nowrap ${className}`}
          aria-label={`${n} stars on GitHub`}
        >
          {divider && <span className="mr-2.5 h-4 w-px bg-current opacity-20" />}
          <StarIcon className="mr-1 size-3.5 shrink-0 opacity-70" />
          <Count to={n} />
        </motion.span>
      )}
    </AnimatePresence>
  )
}
