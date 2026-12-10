import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Cursor, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const START = ['Standup, 10 Dec']
const LINES = ['Linux lane passes CI.', 'Bench: 178 ms a step.', 'Ship 0.9 on Friday.']

/** Agent 1 writes standup notes in a text editor, saves them, and the file lands on the desktop. */
export function Notes(rig: Rig) {
  const p = usePilot(rig.screen, [26, 30])
  const area = useRef<HTMLDivElement>(null)
  const end = useRef<HTMLSpanElement>(null)
  const save = useRef<HTMLSpanElement>(null)
  const [doc, setDoc] = useState(rig.reduce ? [...START, ...LINES] : START)
  const [draft, setDraft] = useState('')
  const [caret, setCaret] = useState(false)
  const [sheet, setSheet] = useState(false)
  const [pressed, setPressed] = useState(false)
  const [dirty, setDirty] = useState(false)
  const [saves, setSaves] = useState(rig.reduce ? 1 : 0)

  useScript(async pause => {
    await pause(1300)
    for (;;) {
      await p.moveTo(area.current, 0.45, 0.3)
      rig.log(1, 'observe Notes', ms(24))
      await pause(500)
      for (const line of LINES) {
        await p.moveTo(end.current, 0.5, 0.7)
        await p.click()
        setCaret(true)
        rig.log(1, `type t1 "${line}"`, ms(18))
        for (let i = 1; i <= line.length; i++) { setDraft(line.slice(0, i)); await pause(jitter(52)) }
        setDoc(d => [...d, line]); setDraft(''); setDirty(true)
        await pause(420)
      }
      setCaret(false)
      rig.log(1, 'key cmd+s', ms(31))
      setSheet(true)
      await pause(800)
      await p.moveTo(save.current)
      await p.click()
      setPressed(true); await pause(130); setPressed(false)
      setSheet(false); setDirty(false); setSaves(n => n + 1)
      rig.log(1, 'click "Save"', ms(12))
      await p.moveTo(area.current, 0.8, 0.45, 0.7)
      await pause(4200)
      setDoc(START)
    }
  }, rig)

  return (
    <>
      <Win title={`Standup.rtf${dirty ? ' — Edited' : ''}`} tag={<Tag>agent 1</Tag>} delay={0.15} className="left-[3%] top-[8%] h-[40%] w-[37%]">
        <div className="flex gap-[.7cqw] border-b border-[#ecebe6] px-[1.2cqw] py-[.8cqw]">
          {['B', 'Geist', '13'].map((t, i) => (
            <span key={t} className={`rounded-[.5cqw] bg-[#ecebe8] px-[.8cqw] py-[.25cqw] text-[1.05cqw] text-[#55535c] ${i === 0 ? 'font-semibold' : ''}`}>{t}</span>
          ))}
        </div>
        <div ref={area} className="h-full px-[2cqw] py-[1.6cqw] text-[1.35cqw] leading-[1.65] text-[#2b2a33]">
          {doc.map((l, i) => <div key={i} className={i === 0 ? 'font-semibold' : ''}>{i === 0 ? l : `· ${l}`}</div>)}
          <div className="min-h-[1.65em]">
            {draft && <>· <Typed text={draft} /></>}
            <span ref={end} className={`inline-block h-[1.1em] w-[1.5px] align-[-.15em] ${caret ? 'animate-pulse bg-[#2b2a33]' : ''}`} />
          </div>
        </div>
        <AnimatePresence>
          {sheet && (
            <motion.div
              initial={{ y: '-108%', scaleX: 0.94, filter: 'blur(4px)' }}
              animate={{ y: 0, scaleX: 1, filter: 'blur(0px)' }}
              exit={{ y: '-108%', opacity: 0.6, filter: 'blur(3px)', transition: { duration: 0.24, ease: [0.5, 0, 0.75, 0] } }}
              transition={{ type: 'spring', stiffness: 320, damping: 26, filter: { duration: 0.25 } }}
              className="absolute left-[16%] top-[3cqw] w-[68%] rounded-b-[1cqw] bg-white p-[1.7cqw] text-center shadow-[0_1.5cqw_3cqw_-1cqw_rgba(30,20,60,.3)]"
            >
              <p className="text-[1.25cqw] font-medium">Save “Standup.rtf”?</p>
              <small className="mt-[.3cqw] block text-[1.05cqw] text-[#8a8892]">Desktop</small>
              <div className="mt-[1.3cqw] flex justify-center gap-[.7cqw] text-[1.1cqw]">
                <span className="rounded-[.6cqw] bg-[#ecebe8] px-[1.2cqw] py-[.35cqw]">Cancel</span>
                <span ref={save} className={`rounded-[.6cqw] bg-ink px-[1.2cqw] py-[.35cqw] text-white transition-[filter] ${pressed ? 'brightness-[.8]' : ''}`}>Save</span>
              </div>
            </motion.div>
          )}
        </AnimatePresence>
      </Win>

      {/* The saved file appears on the desktop, and bounces again on every later save. */}
      <AnimatePresence>
        {saves > 0 && (
          <motion.div
            key={saves}
            initial={saves === 1 ? { y: -24, scale: 0.5, opacity: 0, filter: 'blur(6px)' } : { y: -6, scale: 0.92 }}
            animate={{ y: 0, scale: 1, opacity: 1, filter: 'blur(0px)' }}
            transition={{ type: 'spring', stiffness: 380, damping: 15, opacity: { duration: 0.2 }, filter: { duration: 0.3 } }}
            className="absolute left-[6.5%] top-[57%] flex w-[9cqw] flex-col items-center gap-[.5cqw]"
          >
            <span className="relative block h-[5.4cqw] w-[4.3cqw] rounded-[.5cqw] bg-white shadow-[0_0_0_.5px_rgba(17,17,20,.15),0_.6cqw_1.2cqw_-.4cqw_rgba(30,20,60,.25)]">
              {[30, 46, 62].map(t => <span key={t} className="absolute left-[18%] h-[.35cqw] w-[64%] rounded-full bg-[#e2dfd7]" style={{ top: `${t}%` }} />)}
            </span>
            <span className="rounded-[.4cqw] bg-white/70 px-[.5cqw] text-[1cqw] font-medium text-[#2b2a33]">Standup.rtf</span>
          </motion.div>
        )}
      </AnimatePresence>
      <Cursor pilot={p} label="agent 1" />
    </>
  )
}
