import { useEffect, useRef, useState, type ReactNode } from 'react'
import { animate, motion, useInView, useMotionValueEvent, useReducedMotion, useScroll } from 'motion/react'
import { BENCH, INSTALL, REPO, SKILLS } from '../lib/data'
import { AppIcon, Mascot } from './Mascot'
import { Wave, voiceSetup } from './Voice'
import { Desk } from './Desk'
import { GitHubMark, Stars } from './Stars'
import { ButtonLink, CopyButton, Reveal, buttonClass, easeOut } from './ui'

const pad = 'px-(--inset)'
const tile = 'rounded-[22px] bg-paper max-sm:rounded-[18px]'
const lede = 'text-lede text-pretty'

/** The logo as the header and footer show it: a 32 px mark beside a 22 px wordmark. */
function Brand() {
  return (
    <a href="#" className="group flex items-center gap-[9.6px] text-[22px] font-semibold tracking-[-0.045em]">
      <span className="grid size-8 place-items-center transition-transform duration-300 ease-[cubic-bezier(.3,1.6,.5,1)] group-hover:-rotate-10"><Mascot className="h-7 w-[25px]" /></span>
      hush
    </a>
  )
}
const link = 'transition-opacity hover:opacity-60'

/**
 * The header stays out of the way at the top, where the hero already says what this is.
 * Once the hero's icon has scrolled off, it slides down; scrolling back up past it hides it again.
 */
export function Nav() {
  const { scrollY } = useScroll()
  const [shown, setShown] = useState(false)
  const check = () => {
    const mark = document.getElementById('hero-mark')
    setShown(mark ? mark.getBoundingClientRect().bottom <= 0 : scrollY.get() > 300)
  }
  useMotionValueEvent(scrollY, 'change', check)
  // A reload or a #link can land mid-page with no scroll event yet.
  useEffect(check, [])
  return (
    // The bar slides inside a still header: quiet mode owns the header's own transition.
    <header inert={!shown} className={`fixed inset-x-0 top-0 z-40 ${shown ? '' : 'pointer-events-none'}`}>
      <div className={`flex h-[54px] items-center justify-between bg-surface/75 px-(--edge) shadow-[0_.5px_0_var(--color-line)] backdrop-blur-[10px] backdrop-saturate-[1.4] transition-transform duration-[320ms] ease-glide will-change-transform ${shown ? 'translate-y-0' : '-translate-y-[calc(100%+2px)]'}`}>
        <Brand />
        <nav className="flex items-center gap-7 text-body max-sm:gap-4">
          <a className={link} href="#voice">Voice</a>
          <a className={`${link} max-sm:hidden`} href={`${REPO}#readme`}>Docs</a>
          <a className={`${link} flex items-center gap-1.5 max-sm:hidden`} href={REPO}>GitHub<Stars className="text-code text-mute" /></a>
          <ButtonLink href="#install">Install</ButtonLink>
        </nav>
      </div>
    </header>
  )
}

const rise = { hidden: { opacity: 0, y: 14, filter: 'blur(6px)' }, show: { opacity: 1, y: 0, filter: 'blur(0px)', transition: { duration: 0.7, ease: easeOut } } }

export function Hero() {
  return (
    <section className="grid min-h-[calc(100svh-2*var(--gutter))] grid-cols-[minmax(340px,4fr)_9fr] gap-(--gutter) max-[1080px]:min-h-0 max-[1080px]:grid-cols-1">
      <motion.div
        initial="hidden"
        animate="show"
        variants={{ show: { transition: { staggerChildren: 0.08, delayChildren: 0.1 } } }}
        className={`${tile} flex flex-col justify-end px-(--inset) py-[clamp(24px,5.6vw,100px)] max-[1080px]:pt-16 max-sm:pb-9 max-sm:pt-12`}
      >
        {/* Sizes and gaps follow the Rex page's hero: a 64 px icon, a display headline, large buttons. */}
        <motion.div variants={rise} id="hero-mark" className="mb-9 w-fit max-sm:mb-7"><AppIcon size={64} track /></motion.div>
        <motion.h1 variants={rise} className="text-display">
          Meet Hush. <span className="block text-mute">Your agents work in the background.</span>
        </motion.h1>
        <motion.p variants={rise} className="mt-5 max-w-[31em] text-body text-pretty">Let Codex update a spreadsheet while Claude checks your calendar. Keep using your cursor and keyboard.</motion.p>
        <motion.div variants={rise} className="mt-7 flex flex-wrap gap-2.5">
          <ButtonLink href="#install">Install</ButtonLink>
          <ButtonLink href={REPO} variant="soft"><GitHubMark className="size-5" />GitHub<Stars divider /></ButtonLink>
        </motion.div>
        <motion.a variants={rise} href="#voice" className="mt-5 flex w-fit items-center gap-2 text-body hover:opacity-70"><Wave /> Try the Voice demo ↓</motion.a>
        <motion.div variants={rise} className="mt-8 flex flex-wrap gap-4.5 font-mono text-code text-mute"><span>macOS 15+</span><span>Linux</span><span>MIT</span></motion.div>
      </motion.div>
      <motion.div initial={{ opacity: 0, scale: 0.985 }} animate={{ opacity: 1, scale: 1 }} transition={{ duration: 0.9, ease: easeOut, delay: 0.15 }} className="h-full">
        <Desk />
      </motion.div>
    </section>
  )
}

function Count({ to, run }: { to: number; run: boolean }) {
  const ref = useRef<HTMLSpanElement>(null)
  const reduce = useReducedMotion()
  useEffect(() => {
    if (!run || !ref.current) return
    if (reduce) { ref.current.textContent = to.toLocaleString('en-US'); return }
    const c = animate(0, to, { duration: 1.2, ease: easeOut, onUpdate: v => { if (ref.current) ref.current.textContent = Math.round(v).toLocaleString('en-US') } })
    return () => c.stop()
  }, [run, to, reduce])
  return <span ref={ref}>0</span>
}

export function Speed() {
  const bars = useRef<HTMLDivElement>(null)
  const inView = useInView(bars, { once: true, amount: 0.4 })
  const max = BENCH[BENCH.length - 1].ms
  return (
    <section className={`${tile} ${pad} py-(--section-y)`}>
      <Reveal>
        <p className={`${lede} max-w-[1000px]`}>Hush took 178 ms. <span className="text-mute">Each tool read the same window, clicked, typed and read it again.</span></p>
      </Reveal>
      <div ref={bars} className="mt-[clamp(48px,6vw,88px)] grid gap-3.5">
        {BENCH.map((b, i) => {
          const me = i === 0
          return (
            <div key={b.name} className="grid grid-cols-[180px_1fr_90px] items-center gap-5 text-body max-sm:grid-cols-[1fr_auto] max-sm:gap-x-3 max-sm:gap-y-1.5">
              <span className={me ? 'text-ink' : 'text-mute'}>{b.name}</span>
              <div className="h-2.5 rounded-full bg-ink/[.06] max-sm:col-span-2 max-sm:row-start-2">
                <motion.div
                  className={`h-full min-w-2.5 origin-left rounded-full ${me ? 'bg-ink' : 'bg-track'}`}
                  style={{ width: `${(b.ms / max) * 100}%` }}
                  initial={{ scaleX: 0 }}
                  animate={inView ? { scaleX: 1 } : {}}
                  transition={{ type: 'spring', stiffness: 60, damping: 18, delay: i * 0.08 }}
                />
              </div>
              <span className={`text-right font-mono text-code tabular-nums ${me ? 'font-medium text-ink' : 'text-mute'}`}><Count to={b.ms} run={inView} /> ms</span>
            </div>
          )
        })}
      </div>
      <Reveal>
        <p className="mt-7 text-caption text-mute">One round of read, click, type, read. Same window, same machine. <a className="border-b border-track text-ink transition-colors hover:border-ink" href={`${REPO}/blob/main/docs/comparison.md`}>How it was measured</a></p>
      </Reveal>
    </section>
  )
}

const TRIALS = 24

/** Cua Driver Bench v2, background condition: 8 tasks, 3 runs each, Claude Opus 5.5 (10 Dec 2026). */
export function Score() {
  const grid = useRef<HTMLDivElement>(null)
  const inView = useInView(grid, { once: true, amount: 0.5 })
  return (
    <section className={`${tile} ${pad} grid grid-cols-[auto_1fr] items-end gap-x-[clamp(40px,6vw,110px)] gap-y-12 py-(--section-y) max-[1080px]:grid-cols-1`}>
      <div>
        <p className="font-mono text-code text-mute">Cua Driver Bench v2</p>
        <p className="mt-3 text-[clamp(110px,15vw,240px)] font-medium leading-[0.82] tracking-[-0.07em] tabular-nums grid">
          {/* The final value reserves the width, so the layout holds still while it counts. */}
          <span className="invisible col-start-1 row-start-1" aria-hidden>100%</span>
          <span className="col-start-1 row-start-1"><Count to={100} run={inView} />%</span>
        </p>
      </div>
      <div className="max-w-[620px] pb-2">
        <Reveal>
          <p className={lede}>Eight tasks, three runs each. <span className="text-mute">Claude Opus 5.5 with Hush passed all 24 background trials in December 2026. The benchmark covered mail, chat, calendars, spreadsheets, accounting and Chrome.</span></p>
        </Reveal>
        <div ref={grid} className="mt-10 grid w-fit grid-cols-12 gap-2 max-sm:grid-cols-8">
          {Array.from({ length: TRIALS }, (_, i) => (
            <span
              key={i}
              className={`grid size-6 place-items-center rounded-[7px] transition-colors duration-300 max-sm:size-7 ${inView ? 'bg-ink' : 'bg-ink/[.06]'}`}
              style={{ transitionDelay: `${150 + i * 45}ms` }}
            >
              <motion.svg viewBox="0 0 12 12" className="size-3 fill-none stroke-on-ink [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:1.8]" initial={{ opacity: 0, scale: 0.4 }} animate={inView ? { opacity: 1, scale: 1 } : {}} transition={{ type: 'spring', stiffness: 500, damping: 22, delay: 0.3 + i * 0.045 }}>
                <path d="M2.5 6.2l2.3 2.3 4.7-5" />
              </motion.svg>
            </span>
          ))}
        </div>
        <Reveal delay={0.1} className="mt-6 flex flex-wrap gap-x-6 gap-y-1 font-mono text-code text-mute">
          <span><span className="text-ink">24/24</span> passed</span>
          <span><span className="text-ink">0</span> disturbances</span>
          <span><span className="text-ink">8</span> tasks, 3 runs each</span>
          <a className="border-b border-track text-ink transition-colors hover:border-ink" href={`${REPO}/blob/main/docs/benchmark.md`}>How it was run</a>
        </Reveal>
      </div>
    </section>
  )
}

const dot = { yes: 'bg-ink', no: 'shadow-[inset_0_0_0_1.5px_var(--color-track)]', mostly: 'bg-[linear-gradient(90deg,var(--color-ink)_50%,transparent_0)] shadow-[inset_0_0_0_1.5px_var(--color-ink)]' }
const word = { yes: 'Yes', no: 'No', mostly: 'Mostly' }

export function Compare() {
  return (
    <section className={`${tile} ${pad} py-(--section-y)`}>
      <Reveal><p className={lede}>How it compares. <span className="text-mute">Same window, same machine, one round each.</span></p></Reveal>
      <Reveal className="mt-12 overflow-x-auto">
        <table className="w-full min-w-[680px] border-collapse text-body">
          <thead>
            <tr className="text-left text-caption text-mute">{['Tool', 'One round', 'Hidden windows', 'Other Spaces', 'MCP tool list'].map(h => <th key={h} className="pb-4 pr-4 font-normal">{h}</th>)}</tr>
          </thead>
          <tbody>
            {BENCH.map((b, i) => (
              <motion.tr key={b.name} initial={{ opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ delay: i * 0.06 }} className={`border-t border-line tabular-nums ${i === 0 ? 'text-ink' : 'text-mute'}`}>
                <td className={`py-4.5 pr-4 ${i === 0 ? 'font-medium' : ''}`}>{b.name}</td>
                <td className="py-4.5 pr-4">{b.ms.toLocaleString('en-US')} ms</td>
                {[b.hidden, b.spaces].map((v, j) => (
                  <td key={j} className="py-4.5 pr-4"><span className={`mr-2 inline-block size-2 rounded-full align-[1px] ${dot[v]}`} />{word[v]}</td>
                ))}
                <td className="py-4.5 pr-4">{b.tokens.toLocaleString('en-US')} tokens</td>
              </motion.tr>
            ))}
          </tbody>
        </table>
      </Reveal>
    </section>
  )
}

const FEATS: { h: string; p: string; icon: ReactNode }[] = [
  { h: 'Background', p: 'Works on hidden windows and other Spaces.', icon: <><rect x="6" y="12" width="30" height="22" rx="3" /><rect x="16" y="20" width="30" height="22" rx="3" fill="var(--color-paper)" /></> },
  { h: 'Settles, then answers', p: "Hush learns each app's pace.", icon: <><circle cx="26" cy="26" r="18" /><path d="M26 15v11l7 5" /></> },
  { h: 'Only the diff', p: 'Short refs that survive re-renders.', icon: <><path d="M10 16h32M10 26h20M10 36h12" /><path d="M36 32l4 4 6-8" /></> },
  { h: 'Exact typing', p: 'Emoji, right-to-left and combining marks.', icon: <><rect x="8" y="14" width="36" height="24" rx="4" /><path d="M16 22h2M23 22h2M30 22h2M37 22h-1M16 30h20" /></> },
  { h: 'Timeline', p: 'Schedule keystrokes, curved drags and pen strokes.', icon: <path d="M8 38V20M17 38V12M26 38V24M35 38V16M44 38V28" /> },
  { h: 'Any harness', p: 'CLI, MCP server or skill.', icon: <path d="M14 18l-7 8 7 8M38 18l7 8-7 8M30 12l-8 28" /> },
  { h: 'Asks when it must', p: 'You do the sign-in, then it carries on.', icon: <><circle cx="26" cy="19" r="7" /><path d="M12 42c2-8 8-12 14-12s12 4 14 12" /></> },
  { h: 'Private clipboard', p: 'Pass text between apps without replacing what you copied.', icon: <><path d="M20 10h-5a3 3 0 0 0-3 3v28a3 3 0 0 0 3 3h22a3 3 0 0 0 3-3V13a3 3 0 0 0-3-3h-5" /><rect x="20" y="7" width="12" height="7" rx="2" /><path d="M19 23h14M19 29h14M19 35h9" /></> },
]

export function Features() {
  return (
    <section className={`${tile} ${pad} grid grid-cols-4 gap-x-8 gap-y-[clamp(48px,5vw,80px)] py-(--section-y) text-center max-[1080px]:grid-cols-2 max-sm:gap-x-4 max-sm:gap-y-11`}>
      {FEATS.map((f, i) => (
        <Reveal key={f.h} delay={(i % 4) * 0.06} className="group">
          <motion.svg whileHover={{ y: -4 }} transition={{ type: 'spring', stiffness: 500, damping: 15 }} viewBox="0 0 52 52" className="mx-auto mb-4.5 size-13 fill-none stroke-ink [stroke-linecap:round] [stroke-linejoin:round] [stroke-width:1.3]">
            {f.icon}
          </motion.svg>
          <h3 className="text-body">{f.h}</h3>
          <p className="mx-auto mt-1 max-w-[260px] text-body text-mute">{f.p}</p>
        </Reveal>
      ))}
    </section>
  )
}

export function Closing() {
  return (
    <section id="install" className="scroll-mt-16">
      <Reveal className="flex flex-wrap items-center gap-7 px-(--inset) py-[clamp(64px,9vw,140px)] max-sm:pb-16 max-sm:pt-18">
        <AppIcon size={64} track />
        <h2 className="min-w-[min(280px,100%)] flex-1 text-display">Your agent drives. You keep working.</h2>
        <div className="flex flex-wrap gap-2.5">
          <ButtonLink variant="soft" href={`${REPO}#install`}>Docs</ButtonLink>
          <CopyButton text={INSTALL} label="Copy install" className={buttonClass('dark')} />
        </div>
      </Reveal>
      <Reveal className="mx-(--inset) -mt-10 flex items-center gap-3 rounded-[14px] bg-paper py-3.5 pl-5 pr-3.5 font-mono text-code max-sm:-mt-6">
        <span className="select-none text-soft">$</span>
        <code className="min-w-0 flex-1 overflow-x-auto whitespace-nowrap [scrollbar-width:none]">{INSTALL}</code>
        <CopyButton text={INSTALL} className="shrink-0 rounded-full bg-surface px-3.5 py-1.5 font-sans text-caption shadow-[0_0_0_1px_var(--color-line)] transition-colors hover:bg-paper-2" />
      </Reveal>
      <p className="mx-(--inset) mt-3 text-caption text-mute">
        This installs the CLI and MCP server. <a href={voiceSetup} className="border-b border-track text-ink hover:border-ink">Set up Voice separately on Mac.</a> Prefer to pick your agents? <code className="font-mono text-code text-ink">{SKILLS}</code>
      </p>
    </section>
  )
}

export function Footer() {
  return (
    <footer className="flex items-center gap-6 px-(--edge) pb-14 pt-18 max-sm:flex-wrap max-sm:pb-10 max-sm:pt-14">
      <Brand />
      <div className="h-px flex-1 bg-line max-sm:hidden" />
      <nav className="flex flex-wrap gap-7 font-mono text-caption">
        <a className={link} href={REPO}>GitHub</a>
        <a className={link} href={`${REPO}/releases`}>Releases</a>
        <a className={link} href={`${REPO}/blob/main/LICENSE`}>MIT</a>
        <span className="group relative cursor-default">
          © 2026
          <span className="pointer-events-none absolute bottom-[150%] right-0 translate-y-1 whitespace-nowrap rounded-full bg-ink px-2.5 py-1 font-sans text-caption text-on-ink opacity-0 transition duration-200 group-hover:translate-y-0 group-hover:opacity-100">Built for background work</span>
        </span>
      </nav>
    </footer>
  )
}
