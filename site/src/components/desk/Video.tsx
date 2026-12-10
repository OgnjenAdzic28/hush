import { useRef, useState } from 'react'
import { AnimatePresence, animate as tween, motion, useMotionValue, useTransform } from 'motion/react'
import { Cursor, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

type Clip = { id: string; name: string; from: number; to: number; look: string }

// Each clip's "footage" is a warm gradient, so the viewer visibly cuts between shots.
const LOOK = {
  intro: 'linear-gradient(135deg,#dccaa8,#8a7458)',
  product: 'linear-gradient(135deg,#a9b8a4,#52634f)',
  broll: 'linear-gradient(135deg,#e4b88e,#94583a)',
}
const BASE: Clip[] = [
  { id: 'a', name: 'Intro.mov', from: 0, to: 28, look: LOOK.intro },
  { id: 'b', name: 'Product.mov', from: 28, to: 55, look: LOOK.product },
]
const BROLL: Clip = { id: 'c', name: 'B-roll 03.mov', from: 55, to: 86, look: LOOK.broll }
const TITLE = 'Launch day'
const END = 77 // where the cut ends once the b-roll is trimmed
// A fixed waveform, so it looks the same on every render.
const WAVE = Array.from({ length: 64 }, (_, i) => 0.25 + 0.75 * Math.abs(Math.sin(i * 1.7) * Math.cos(i * 0.45)))

const tc = (pct: number) => {
  const s = (pct / 100) * 20
  return `00:00:${String(Math.floor(s)).padStart(2, '0')}:${String(Math.floor((s % 1) * 24)).padStart(2, '0')}`
}

/** Agent 2 cuts a launch video: drops in b-roll, trims it, adds a title, plays it back, exports. */
export function Video(rig: Rig) {
  const p = usePilot(rig.screen, [40, 70])
  const bin = useRef<HTMLDivElement>(null)
  const track = useRef<HTMLDivElement>(null)
  const viewer = useRef<HTMLDivElement>(null)
  const titleBtn = useRef<HTMLSpanElement>(null)
  const play = useRef<HTMLSpanElement>(null)
  const exportBtn = useRef<HTMLSpanElement>(null)
  const [clips, setClips] = useState<Clip[]>(rig.reduce ? [...BASE, { ...BROLL, to: END }] : BASE)
  const [carry, setCarry] = useState(false)
  const [title, setTitle] = useState(rig.reduce ? TITLE : '')
  const [titleClip, setTitleClip] = useState(rig.reduce)
  const [typing, setTyping] = useState(false)
  const [playing, setPlaying] = useState(false)
  const [progress, setProgress] = useState(-1)
  const head = useMotionValue(0)
  const headLeft = useTransform(head, v => `${v}%`)
  const [at, setAt] = useState(0)
  const shot = clips.find(c => at >= c.from && at < c.to) ?? clips[clips.length - 1]

  useScript(async pause => {
    await pause(450)
    for (;;) {
      rig.log(2, 'observe "Launch teaser"', ms(28))
      await pause(250)
      // Drag the b-roll from the media bin onto the end of the timeline.
      await p.moveTo(bin.current, 0.5, 0.82)
      await p.click()
      setCarry(true)
      rig.log(2, 'drag "B-roll 03.mov" to V1 00:11', ms(31))
      await p.moveTo(track.current, 0.66, 0.5, 0.75)
      setCarry(false)
      setClips([...BASE, BROLL])
      await pause(400)
      // Trim its tail.
      await p.moveTo(track.current, 0.855, 0.5, 1.4)
      await p.click()
      rig.log(2, 'drag trim "B-roll 03" -1.8s', ms(19))
      setClips([...BASE, { ...BROLL, to: END }])
      await p.moveTo(track.current, END / 100, 0.5, 0.9)
      await pause(500)
      // Add a title over the intro.
      await p.moveTo(titleBtn.current)
      await p.click()
      setTitleClip(true)
      rig.log(2, 'click "Title"', ms(12))
      await p.moveTo(viewer.current, 0.62, 0.62)
      setTyping(true)
      rig.log(2, `type "${TITLE}"`, ms(17))
      for (let n = 1; n <= TITLE.length; n++) { setTitle(TITLE.slice(0, n)); await pause(jitter(80)) }
      setTyping(false)
      await pause(500)
      // Play it back once.
      await p.moveTo(play.current)
      await p.click()
      rig.log(2, 'key space', ms(9))
      setPlaying(true)
      await tween(head, END, { duration: 3.4, ease: 'linear', onUpdate: v => setAt(v) })
      setPlaying(false)
      await pause(400)
      // Export.
      await p.moveTo(exportBtn.current)
      await p.click()
      rig.log(2, 'click "Export"', ms(14))
      await tween(0, 100, { duration: 2.4, ease: [0.4, 0, 0.6, 1], onUpdate: v => setProgress(Math.round(v)) })
      await p.moveTo(viewer.current, 0.85, 0.3, 0.7)
      await pause(2000)
      // Reset for the next pass.
      setProgress(-1); setTitle(''); setTitleClip(false); setClips(BASE)
      head.set(0); setAt(0)
      await pause(500)
    }
  }, rig)

  const showTitle = title && (!playing || at < 24)
  return (
    <>
      <Win dark title="Launch teaser" tag={<Tag>agent 2</Tag>} delay={0.15} className="left-[21%] top-[54%] h-[36%] w-[46%]">
        <div className="flex h-[calc(100%-3cqw)] flex-col gap-[.8cqw] p-[.9cqw] text-[#d4d2cc]">
          <div className="flex min-h-0 flex-1 gap-[.9cqw]">
            {/* Viewer */}
            <div ref={viewer} className="relative aspect-video h-full shrink-0 overflow-hidden rounded-[.5cqw]" style={{ background: shot.look }}>
              <AnimatePresence initial={false}>
                <motion.div key={shot.id} initial={{ opacity: 0 }} animate={{ opacity: 1 }} exit={{ opacity: 0 }} transition={{ duration: 0.18 }} className="absolute inset-0" style={{ background: shot.look }}>
                  <span className="absolute bottom-[18%] left-[16%] size-[22%] rounded-full bg-white/20" />
                  <span className="absolute bottom-0 left-[30%] h-[38%] w-[34%] rounded-t-[40%] bg-white/15" />
                </motion.div>
              </AnimatePresence>
              {showTitle && (
                <div className="absolute inset-x-0 top-[38%] text-center text-[1.6cqw] font-semibold tracking-[-0.03em] text-white drop-shadow-[0_.2cqw_.4cqw_rgba(0,0,0,.35)]">
                  <Typed key={titleClip ? 'on' : 'off'} text={title} />
                  {typing && <span className="ml-[.1cqw] inline-block h-[1em] w-[1.5px] animate-pulse bg-white align-[-.12em]" />}
                </div>
              )}
              <span className="absolute bottom-[.5cqw] left-[.6cqw] rounded-[.25cqw] bg-black/45 px-[.4cqw] font-mono text-[.75cqw] text-white tabular-nums">{tc(at)}</span>
            </div>
            {/* Media bin and actions */}
            <div className="flex min-w-0 flex-1 flex-col gap-[.6cqw]">
              <div className="text-[.85cqw] text-[#8d8a83]">Media</div>
              <div className="grid grid-cols-3 gap-[.4cqw]">
                {[['Intro', LOOK.intro], ['Product', LOOK.product], ['B-roll 03', LOOK.broll]].map(([n, look], i) => (
                  <div key={n} ref={i === 2 ? bin : undefined} className="min-w-0">
                    <div className="aspect-video rounded-[.3cqw]" style={{ background: look }} />
                    <div className="mt-[.2cqw] truncate text-[.75cqw] text-[#a8a59e]">{n}</div>
                  </div>
                ))}
              </div>
              <div className="mt-auto flex items-center gap-[.5cqw] text-[.9cqw]">
                <span ref={titleBtn} className={`rounded-[.4cqw] px-[.7cqw] py-[.25cqw] font-semibold transition-colors ${titleClip ? 'bg-white text-[#111114]' : 'bg-[#3b3a37]'}`}>T</span>
                <span ref={play} className="grid size-[1.9cqw] place-items-center rounded-full bg-[#3b3a37]">
                  {playing
                    ? <span className="flex gap-[.18cqw]"><i className="h-[.7cqw] w-[.2cqw] bg-white" /><i className="h-[.7cqw] w-[.2cqw] bg-white" /></span>
                    : <svg viewBox="0 0 10 10" className="ml-[.1cqw] size-[.7cqw]" fill="#fff"><path d="M2 1l7 4-7 4z" /></svg>}
                </span>
                <span ref={exportBtn} className="relative ml-auto overflow-hidden rounded-full bg-[#f4f2ec] px-[1cqw] py-[.3cqw] font-medium text-[#111114] tabular-nums">
                  {progress >= 0 && progress < 100 && <span className="absolute inset-y-0 left-0 bg-[#d9d5cb]" style={{ width: `${progress}%` }} />}
                  <span className="relative">{progress < 0 ? 'Export' : progress < 100 ? `Exporting ${progress}%` : 'Exported ✓'}</span>
                </span>
              </div>
            </div>
          </div>

          {/* Timeline */}
          <div className="relative shrink-0 rounded-[.5cqw] bg-[#1d1d1b] px-[.6cqw] pb-[.5cqw] pt-[.3cqw]">
            <div className="relative ml-[2cqw] flex h-[1.2cqw] justify-between font-mono text-[.7cqw] text-[#6f6c66]">
              {['0:00', '0:05', '0:10', '0:15', '0:20'].map(t => <span key={t}>{t}</span>)}
            </div>
            {[['T', 'h-[1.3cqw]'], ['V1', 'h-[2.3cqw]'], ['A1', 'h-[1.6cqw]']].map(([name, h]) => (
              <div key={name} className={`mt-[.25cqw] flex items-center ${h}`}>
                <span className="w-[2cqw] shrink-0 font-mono text-[.7cqw] text-[#6f6c66]">{name}</span>
                <div ref={name === 'V1' ? track : undefined} className="relative h-full flex-1 rounded-[.25cqw] bg-white/[.04]">
                  {name === 'T' && (
                    <AnimatePresence>
                      {titleClip && (
                        <motion.div initial={{ opacity: 0, scaleX: 0 }} animate={{ opacity: 1, scaleX: 1 }} exit={{ opacity: 0 }} transition={{ type: 'spring', stiffness: 400, damping: 30 }} className="absolute inset-y-0 left-0 w-[24%] origin-left truncate rounded-[.25cqw] bg-[#f4f2ec] px-[.4cqw] text-[.7cqw] font-medium leading-[1.3cqw] text-[#111114]">
                          {title || 'Title'}
                        </motion.div>
                      )}
                    </AnimatePresence>
                  )}
                  {name === 'V1' && (
                    <AnimatePresence initial={false}>
                      {clips.map(c => (
                        <motion.div
                          key={c.id}
                          initial={{ opacity: 0, y: -8, scale: 0.9 }}
                          animate={{ opacity: 1, y: 0, scale: 1, left: `${c.from}%`, width: `calc(${c.to - c.from}% - 2px)` }}
                          exit={{ opacity: 0, transition: { duration: 0.2 } }}
                          transition={{ type: 'spring', stiffness: 380, damping: 30 }}
                          className="absolute inset-y-0 overflow-hidden rounded-[.25cqw] shadow-[inset_0_0_0_1px_rgba(255,255,255,.18)]"
                          style={{ background: c.look }}
                        >
                          <span className="absolute left-[.4cqw] top-[.2cqw] truncate text-[.7cqw] font-medium text-white drop-shadow">{c.name}</span>
                        </motion.div>
                      ))}
                    </AnimatePresence>
                  )}
                  {name === 'A1' && (
                    <div className="absolute inset-y-0 left-0 flex items-center gap-[1px] overflow-hidden px-[.2cqw]" style={{ width: `${clips.at(-1)?.to ?? 55}%`, transition: 'width .4s' }}>
                      {WAVE.map((v, i) => <i key={i} className="w-[.18cqw] shrink-0 rounded-full bg-[#8d8a83]" style={{ height: `${v * 80}%` }} />)}
                    </div>
                  )}
                </div>
              </div>
            ))}
            {/* Playhead */}
            <div className="pointer-events-none absolute inset-y-[.3cqw] left-[2.6cqw] right-[.6cqw]">
              <motion.div className="absolute inset-y-0 w-[2px] -translate-x-1/2 bg-white" style={{ left: headLeft }}>
                <span className="absolute -left-[.35cqw] -top-[.1cqw] size-[.8cqw] rotate-45 rounded-[.1cqw] bg-white" />
              </motion.div>
            </div>
          </div>
        </div>
      </Win>
      <Cursor
        pilot={p}
        label="agent 2"
        carry={carry && <div className="h-[2.4cqw] w-[4.2cqw] rounded-[.3cqw] shadow-[0_.4cqw_1cqw_rgba(0,0,0,.35)]" style={{ background: LOOK.broll }} />}
      />
    </>
  )
}
