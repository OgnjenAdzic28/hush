import { useEffect, useRef, useState } from 'react'
import { AnimatePresence, motion, useInView, useReducedMotion } from 'motion/react'
import { REPO, TOOLS, type Line } from '../lib/data'
import { ButtonLink, Reveal, Segs, easeOut } from './ui'

const plain = (line: Line) => line.map(([, t]) => t).join('')

/** Types one tool's command, then lets its output fall in line by line. */
function Run({ tool, play }: { tool: (typeof TOOLS)[number]; play: boolean }) {
  const reduce = useReducedMotion()
  const cmd = plain(tool.cmd)
  const [typed, setTyped] = useState(reduce ? cmd.length : 0)
  const done = typed >= cmd.length

  useEffect(() => {
    if (!play || done) return
    // Fast enough to read as a machine, uneven enough to read as typing.
    const t = setTimeout(() => setTyped(n => n + 1), typed === 0 ? 260 : 9 + Math.random() * 16)
    return () => clearTimeout(t)
  }, [play, typed, done])

  return (
    <>
      <div>
        <span className="text-[#6f6c66]">$ </span>
        {done ? <Segs line={tool.cmd} /> : cmd.slice(0, typed)}
        {!done && <Caret />}
      </div>
      {done && (
        <motion.div
          className="mt-1"
          initial="hide"
          animate="show"
          variants={{ show: { transition: { staggerChildren: 0.06, delayChildren: 0.12 } } }}
        >
          {tool.out.map((l, j) => (
            <motion.div key={j} variants={{ hide: { opacity: 0, x: -6 }, show: { opacity: 1, x: 0, transition: { duration: 0.3, ease: easeOut } } }}>
              <Segs line={l} />
            </motion.div>
          ))}
          <motion.div className="mt-[1.7em]" variants={{ hide: { opacity: 0 }, show: { opacity: 1 } }}>
            <span className="text-[#6f6c66]">$ </span><Caret />
          </motion.div>
        </motion.div>
      )}
    </>
  )
}

const Caret = () => <span className="ml-px inline-block h-[1.05em] w-2 animate-pulse bg-[#dddbd5] align-[-.15em]" />

/**
 * The terminal follows the open tool. On a switch it sinks back, blurs and fades, then the
 * next tool's run rises in on a near-critical spring: the same swap the Rex page uses.
 */
function Terminal({ open }: { open: number }) {
  const ref = useRef<HTMLDivElement>(null)
  const play = useInView(ref, { once: true, amount: 0.3 })
  const tool = TOOLS[open]
  return (
    <div ref={ref}>
      <AnimatePresence mode="wait" initial={false}>
        <motion.div
          key={open}
          initial={{ opacity: 0, scale: 0.96, filter: 'blur(8px)' }}
          animate={{
            opacity: 1, scale: 1, filter: 'blur(0px)',
            transition: { opacity: { duration: 0.35, ease: easeOut }, filter: { duration: 0.35, ease: easeOut }, scale: { type: 'spring', stiffness: 260, damping: 30 } },
          }}
          exit={{ opacity: 0, scale: 0.94, filter: 'blur(8px)', transition: { duration: 0.23, ease: [0.4, 0, 1, 1] } }}
          className="relative z-10 overflow-hidden rounded-2xl border border-dark-line bg-[#10100f] will-change-transform"
        >
          <div className="flex items-center justify-between gap-4 border-b border-dark-line px-4.5 py-3.5 text-sm text-[#dddbd5]">
            What the agent sees <span className="truncate font-mono text-xs text-[#6f6c66]">{tool.note}</span>
          </div>
          <pre className="min-h-[420px] whitespace-pre-wrap break-words px-5 pb-6 pt-4.5 font-mono text-[13px] leading-[1.7] text-[#cccac4] max-sm:min-h-[300px] max-sm:text-xs">
            <Run tool={tool} play={play} />
          </pre>
        </motion.div>
      </AnimatePresence>
    </div>
  )
}

export function Tools() {
  const [open, setOpen] = useState(0)
  return (
    <section className="relative grid grid-cols-[5fr_6fr] items-start gap-[clamp(32px,5vw,80px)] overflow-hidden rounded-[22px] bg-dark px-[clamp(24px,5.6vw,100px)] py-[clamp(56px,8vw,120px)] text-[#edece8] max-[1080px]:grid-cols-1 max-sm:rounded-[18px]">
      <div className="pointer-events-none absolute inset-0 bg-[radial-gradient(circle_at_1px_1px,rgba(255,255,255,.06)_1px,transparent_0)] bg-[size:22px_22px] [mask-image:linear-gradient(90deg,transparent_35%,#000)]" />
      <Reveal>
        <h2 className="text-[clamp(30px,2.9vw,44px)] leading-[1.12] tracking-[-0.035em]">A few small tools,<br />made for models</h2>
        <ul className="mt-10">
          {TOOLS.map((t, i) => (
            <li key={t.say} className={open === i ? 'acc-open' : ''}>
              <button
                onClick={() => setOpen(i)}
                aria-expanded={open === i}
                aria-controls={`tool-${i}`}
                className={`flex w-full items-center gap-3.5 py-3 text-left text-[19px] tracking-[-0.015em] transition-colors duration-[350ms] max-sm:text-[17px] ${open === i ? 'text-[#edece8]' : 'text-dark-mute hover:text-[#edece8]'}`}
              >
                <svg viewBox="0 0 24 24" className="acc-chevron size-3.5 shrink-0" fill="none" stroke="currentColor" strokeWidth={2.4} strokeLinecap="round" strokeLinejoin="round" aria-hidden>
                  <path d="m6 9 6 6 6-6" />
                </svg>
                {t.say}
              </button>
              <div id={`tool-${i}`} className="acc-panel" inert={open !== i}>
                <div className="acc-inner">
                  <div className="mb-2.5 mt-1 overflow-x-auto whitespace-pre rounded-xl border border-dark-line bg-dark-2 px-4.5 py-3.5 font-mono text-sm leading-relaxed text-[#dddbd5] max-sm:text-xs">
                    <span className="text-[#6f6c66]">$ </span><Segs line={t.cmd} />
                  </div>
                </div>
              </div>
            </li>
          ))}
        </ul>
        <p className="mt-9 max-w-[460px] text-[19px] tracking-[-0.015em] text-dark-mute">Use it as a CLI, an MCP server or a skill, from Claude Code, Codex, Cursor, Gemini CLI or your own loop.</p>
        <div className="mt-6 flex flex-wrap gap-2.5">
          <ButtonLink variant="soft-dark" href={`${REPO}#tools`}>All tools</ButtonLink>
          <ButtonLink variant="soft-dark" href={`${REPO}/blob/main/docs/hush-bench.md`}>Hush Bench</ButtonLink>
        </div>
      </Reveal>
      <Reveal delay={0.1}><Terminal open={open} /></Reveal>
    </section>
  )
}
