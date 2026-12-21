import { useEffect } from 'react'
import { MotionConfig } from 'motion/react'
import { Closing, Compare, Features, Footer, Hero, Nav, Score, Speed } from './components/Sections'
import { Voice } from './components/Voice'
import { Tools } from './components/Tools'
import { Play } from './components/Play'
import { ToastProvider, useToast } from './components/ui'

/** Type "hush" anywhere and the page goes quiet while the agent keeps working. */
function QuietEgg() {
  const toast = useToast()
  useEffect(() => {
    let buf = ''
    const onKey = (e: KeyboardEvent) => {
      if (e.metaKey || e.ctrlKey || e.altKey) return
      if (e.key === 'Escape') { document.body.classList.remove('quiet'); return }
      buf = (buf + e.key.toLowerCase()).slice(-4)
      if (buf !== 'hush') return
      buf = ''
      const quiet = document.body.classList.toggle('quiet')
      toast(quiet ? 'Shh. The agent is still working. Type it again to come back.' : 'Welcome back.', 3000)
    }
    addEventListener('keydown', onKey)
    console.log('%cHi.%c Try typing "hush" on the page.', 'font-weight:600', '')
    return () => removeEventListener('keydown', onKey)
  }, [toast])
  return null
}

export function App() {
  useEffect(() => {
    // The browser can look for the initial fragment before React mounts the sections.
    if (location.hash && window.scrollY === 0) {
      document.getElementById(location.hash.slice(1))?.scrollIntoView({ behavior: 'instant' })
    }
  }, [])

  return (
    <MotionConfig reducedMotion="user">
      <ToastProvider>
        <QuietEgg />
        <Nav />
        <main className="grid grid-cols-[minmax(0,1fr)] gap-(--gutter) px-(--gutter) pt-(--gutter)">
          <Hero />
          <Voice />
          <Speed />
          <Score />
          <Tools />
          <Play />
          <Compare />
          <Features />
          <Closing />
        </main>
        <Footer />
      </ToastProvider>
    </MotionConfig>
  )
}
