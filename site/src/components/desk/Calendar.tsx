import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Cursor, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const HOURS = [9, 10, 11, 12, 13, 14, 15, 16]
const FIXED = [
  { h: 9.5, len: 0.5, title: 'Standup' },
  { h: 12, len: 1, title: 'Lunch' },
]
const BOOK = [
  { h: 14, title: 'Design review', who: 'Maya Chen' },
  { h: 16, title: 'Expenses sync', who: 'Leo Park' },
]
const label = (h: number) => `${h > 12 ? h - 12 : h} ${h >= 12 ? 'PM' : 'AM'}`
const ROW = 2.75 // cqw per hour

/** Agent 2 books meetings into Friday: picks the free slot, names the event, saves it. */
export function Calendar(rig: Rig) {
  const p = usePilot(rig.screen, [52, 28])
  const slots = useRef<Record<number, HTMLDivElement | null>>({})
  const [booked, setBooked] = useState<{ h: number; title: string; who: string }[]>(rig.reduce ? BOOK : [])
  const [hold, setHold] = useState(-1)

  useScript(async pause => {
    await pause(2200)
    for (;;) {
      rig.log(2, 'observe Calendar', ms(16))
      await pause(900)
      for (const b of BOOK) {
        await p.moveTo(slots.current[Math.floor(b.h)] ?? null, 0.55, b.h % 1 ? 0.78 : 0.3, 1.1)
        await p.click()
        setHold(Math.floor(b.h))
        rig.log(2, `click "${label(Math.floor(b.h))}"`, ms(14))
        await pause(300)
        setBooked(bs => [...bs, { ...b, title: '', who: '' }])
        await pause(250)
        rig.log(2, `type "${b.title}" key return`, ms(21))
        for (let n = 1; n <= b.title.length; n++) {
          setBooked(bs => bs.map(x => (x.h === b.h ? { ...x, title: b.title.slice(0, n) } : x)))
          await pause(jitter(55))
        }
        setBooked(bs => bs.map(x => (x.h === b.h ? { ...x, who: b.who } : x)))
        setHold(-1)
        await pause(jitter(2400))
      }
      await p.moveTo(slots.current[10] ?? null, 0.8, 0.4, 0.7)
      await pause(4000)
      rig.log(2, 'key cmd+z cmd+z', ms(12))
      setBooked([])
      await pause(900)
    }
  }, rig)

  const top = (h: number) => `${(h - HOURS[0]) * ROW}cqw`
  return (
    <>
      <Win title="" tag={<Tag>agent 2</Tag>} delay={0.25} className="left-[42.5%] top-[6%] w-[17.5%]">
        <div className="flex items-baseline gap-[.5cqw] px-[1.1cqw] pb-[.5cqw] pt-[.9cqw]">
          <span className="text-[1.3cqw] font-semibold tracking-[-0.02em] text-ink">Fri</span>
          <span className="text-[1.1cqw] text-[#8a8781]">11 Dec</span>
        </div>
        <div className="relative mx-[.6cqw] mb-[.8cqw]" style={{ height: `${HOURS.length * ROW}cqw` }}>
          {HOURS.map(h => (
            <div key={h} ref={el => { slots.current[h] = el }} className="absolute inset-x-0 flex border-t border-[#ecebe6]" style={{ top: top(h), height: `${ROW}cqw` }}>
              <span className="w-[3.4cqw] shrink-0 -translate-y-[.55em] bg-[#fbfbfa] pr-[.4cqw] text-right text-[.8cqw] text-[#a8a59e]">{label(h)}</span>
              {hold === h && <motion.span layoutId="cal-hold" className="ml-[.2cqw] flex-1 rounded-[.4cqw] bg-ink/[.05]" />}
            </div>
          ))}
          {FIXED.map(e => (
            <div key={e.title} className="absolute left-[3.6cqw] right-[.2cqw] rounded-[.5cqw] bg-[#ecebe6] px-[.6cqw] py-[.2cqw] text-[.9cqw] text-[#56544f]" style={{ top: top(e.h), height: `${e.len * ROW - 0.15}cqw` }}>
              {e.title}
            </div>
          ))}
          <AnimatePresence>
            {booked.map(e => (
              <motion.div
                key={e.h}
                initial={{ opacity: 0, scaleY: 0.4, filter: 'blur(4px)' }}
                animate={{ opacity: 1, scaleY: 1, filter: 'blur(0px)' }}
                exit={{ opacity: 0, scale: 0.94, filter: 'blur(4px)', transition: { duration: 0.25 } }}
                transition={{ type: 'spring', stiffness: 420, damping: 26, filter: { duration: 0.25 } }}
                className="absolute left-[3.6cqw] right-[.2cqw] origin-top overflow-hidden rounded-[.5cqw] bg-ink px-[.6cqw] py-[.3cqw] leading-[1.25] text-white"
                style={{ top: top(e.h), height: `${ROW - 0.15}cqw` }}
              >
                <div className="truncate text-[.9cqw] font-medium">{e.title ? <Typed text={e.title} /> : <span className="opacity-50">New event</span>}</div>
                {e.who && <motion.div initial={{ opacity: 0, y: 4 }} animate={{ opacity: 0.6, y: 0 }} className="truncate text-[.8cqw]">{e.who}</motion.div>}
              </motion.div>
            ))}
          </AnimatePresence>
        </div>
      </Win>
      <Cursor pilot={p} label="agent 2" />
    </>
  )
}
