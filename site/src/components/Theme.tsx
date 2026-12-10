import { useEffect, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'

type Theme = 'light' | 'dark'
const KEY = 'hush-theme'
const media = () => window.matchMedia('(prefers-color-scheme: dark)')

/** The theme in effect: the visitor's pick if they made one, else the system's. index.html applies the pick before paint. */
function current(): Theme {
  const pick = document.documentElement.dataset.theme
  if (pick === 'light' || pick === 'dark') return pick
  return media().matches ? 'dark' : 'light'
}

export function ThemeToggle() {
  const [theme, setTheme] = useState<Theme>(current)

  // Follow the system while the visitor hasn't picked.
  useEffect(() => {
    const m = media()
    const sync = () => setTheme(current())
    m.addEventListener('change', sync)
    return () => m.removeEventListener('change', sync)
  }, [])

  const flip = () => {
    const next: Theme = theme === 'dark' ? 'light' : 'dark'
    const root = document.documentElement
    root.classList.add('theme-fade')
    root.dataset.theme = next
    try { localStorage.setItem(KEY, next) } catch { /* private mode: the pick lasts until reload */ }
    window.setTimeout(() => root.classList.remove('theme-fade'), 400)
    setTheme(next)
  }

  return (
    <motion.button
      whileTap={{ scale: 0.9 }}
      onClick={flip}
      aria-label={theme === 'dark' ? 'Switch to light mode' : 'Switch to dark mode'}
      className="relative grid size-9 place-items-center overflow-hidden rounded-full opacity-85 transition-[opacity,background-color] hover:bg-paper-2 hover:opacity-100"
    >
      <AnimatePresence mode="popLayout" initial={false}>
        <motion.svg
          key={theme}
          initial={{ y: 14, rotate: -60, opacity: 0, filter: 'blur(3px)' }}
          animate={{ y: 0, rotate: 0, opacity: 1, filter: 'blur(0px)' }}
          exit={{ y: -14, rotate: 60, opacity: 0, filter: 'blur(3px)' }}
          transition={{ type: 'spring', stiffness: 420, damping: 28 }}
          viewBox="0 0 24 24"
          className="size-[18px]"
          fill="none"
          stroke="currentColor"
          strokeWidth={1.8}
          strokeLinecap="round"
          strokeLinejoin="round"
        >
          {theme === 'dark' ? (
            <path d="M20 14.5A8 8 0 0 1 9.5 4a8 8 0 1 0 10.5 10.5Z" />
          ) : (
            <>
              <circle cx="12" cy="12" r="4" />
              <path d="M12 2.5v2M12 19.5v2M2.5 12h2M19.5 12h2M5.3 5.3l1.4 1.4M17.3 17.3l1.4 1.4M5.3 18.7l1.4-1.4M17.3 6.7l1.4-1.4" />
            </>
          )}
        </motion.svg>
      </AnimatePresence>
    </motion.button>
  )
}
