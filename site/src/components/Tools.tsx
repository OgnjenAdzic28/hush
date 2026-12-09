import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useInView, useReducedMotion } from 'motion/react'
import { ACT, OBSERVE, TOOLS, type Line } from '../lib/data'
import { ButtonLink, Reveal, Segs, easeOut } from './ui'
import { REPO } from '../lib/data'

const SCRIPT: { cmd?: string; out?: Line[] }[] = [
  { cmd: 'hush observe TextEdit' },
  { out: OBSERVE },
  { cmd: `hush act TextEdit 'type t1 " Done."' 'key cmd+s'` },
  { out: ACT },
]

/** Plays the README's observe/act example, once it scrolls into view. */
function Terminal() {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const reduce = useReducedMotion()
  const [done, setDone] = useState<{ cmd?: string; out?: Line[] }[]>([])
  const [typing, setTyping] = useState('')

  useEffect(() => {
    if (reduce) { setDone(SCRIPT); return }
    if (!inView) return
    let alive = true
    const sleep = (ms: number) => new Promise(r => setTimeout(r, ms))
    ;(async () => {
      while (alive) {
        setDone([])
        for (const step of SCRIPT) {
          if (!alive) return
          if (step.cmd) {
            for (let i = 1; i <= step.cmd.length && alive; i++) { setTyping(step.cmd.slice(0, i)); await sleep(22 + Math.random() * 26) }
            setTyping(''); setDone(d => [...d, step]); await sleep(380)
          } else {
            setDone(d => [...d, step]); await sleep(2200)
          }
        }
        await sleep(3000)
      }
    })()
    return () => { alive = false }
  }, [inView, reduce])

  return (
    <div ref={ref} className="relative z-10 overflow-hidden rounded-2xl border border-dark-line bg-[#0f0f12]">
      <div className="flex items-center justify-between border-b border-dark-line px-4.5 py-3.5 text-sm text-[#dcdbe2]">
        What the agent sees <span className="font-mono text-xs text-[#6f6d78]">12 tokens on a repeat read</span>
      </div>
      <pre className="min-h-[420px] whitespace-pre-wrap break-words px-5 pb-6 pt-4.5 font-mono text-[13px] leading-[1.7] text-[#cbcad1] max-sm:min-h-[400px] max-sm:text-xs">
        {done.map((s, i) =>
          s.cmd ? (
            <div key={i}><span className="text-[#6f6d78]">$ </span>{s.cmd}</div>
          ) : (
            <motion.div key={i} className="mb-[1.7em]" initial="hide" animate="show" variants={{ show: { transition: { staggerChildren: 0.05 } } }}>
              {s.out!.map((l, j) => (
                <motion.div key={j} variants={{ hide: { opacity: 0, x: -6 }, show: { opacity: 1, x: 0, transition: { duration: 0.3, ease: easeOut } } }}>
                  <Segs line={l} />
                </motion.div>
              ))}
            </motion.div>
          ),
        )}
        <div>
          <span className="text-[#6f6d78]">$ </span>{typing}
          <span className="ml-px inline-block h-[1.05em] w-2 animate-pulse bg-[#dcdbe2] align-[-.15em]" />
        </div>
      </pre>
    </div>
  )
}

export function Tools() {
  const [open, setOpen] = useState(0)
  return (
    <section className="relative grid grid-cols-[5fr_6fr] items-start gap-[clamp(32px,5vw,80px)] overflow-hidden rounded-[22px] bg-dark px-[clamp(24px,5.6vw,100px)] py-[clamp(56px,8vw,120px)] text-[#ecebf0] max-[1080px]:grid-cols-1 max-sm:rounded-[18px]">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgba(255,255,255,.06)_1px,transparent_0)] bg-[size:22px_22px] [mask-image:linear-gradient(90deg,transparent_35%,#000)]" />
      <Reveal>
        <h2 className="text-[clamp(30px,2.9vw,44px)] leading-[1.12] tracking-[-0.035em]">A few small tools,<br />made for models</h2>
        <ul className="mt-10">
          {TOOLS.map((t, i) => (
            <li key={t.say}>
              <button
                onClick={() => setOpen(i)}
                className={`flex w-full items-center gap-3.5 py-3 text-left text-[19px] tracking-[-0.015em] transition-colors max-sm:text-[17px] ${open === i ? 'text-[#ecebf0]' : 'text-dark-mute hover:text-[#ecebf0]'}`}
              >
                <motion.svg animate={{ rotate: open === i ? 90 : 0 }} transition={{ type: 'spring', stiffness: 400, damping: 28 }} viewBox="0 0 24 24" className="size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round">
                  <path d="m9 6 6 6-6 6" />
                </motion.svg>
                {t.say}
              </button>
              <AnimatePresence initial={false}>
                {open === i && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: 'auto', opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ height: { type: 'spring', stiffness: 380, damping: 36 }, opacity: { duration: 0.2 } }}
                    className="overflow-hidden"
                  >
                    <div className="mb-2.5 mt-1 overflow-x-auto whitespace-pre rounded-xl border border-dark-line bg-dark-2 px-4.5 py-3.5 font-mono text-sm leading-relaxed text-[#dcdbe2] max-sm:text-xs">
                      <span className="text-[#6f6d78]">$ </span><Segs line={t.cmd} />
                    </div>
                  </motion.div>
                )}
              </AnimatePresence>
            </li>
          ))}
        </ul>
        <p className="mt-9 max-w-[460px] text-[19px] tracking-[-0.015em] text-dark-mute">Use it as a CLI, an MCP server or a skill, from Claude Code, Codex, Cursor, Gemini CLI or your own loop.</p>
        <div className="mt-6 flex flex-wrap gap-2.5">
          <ButtonLink variant="soft-dark" href={`${REPO}#tools`}>All tools →</ButtonLink>
          <ButtonLink variant="soft-dark" href={`${REPO}/blob/main/docs/hush-bench.md`}>Hush Bench →</ButtonLink>
        </div>
      </Reveal>
      <Reveal delay={0.1}><Terminal /></Reveal>
    </section>
  )
}
