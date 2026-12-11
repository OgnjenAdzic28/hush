import { useEffect, useRef, useState } from 'react'
import { motion } from 'motion/react'
import { Cursor, Tag, Win, jitter, usePilot, useScript, type Rig } from './kit'

const PEOPLE = [
  { name: 'Maya', bg: '#5f5a50' },
  { name: 'Leo', bg: '#4f5a4d' },
  { name: 'Sam', bg: '#615247' },
  { name: 'You', bg: '#3c3b38' },
]

/** You: on a video call, in front the whole time, while the agents work behind it. */
export function Call(rig: Rig) {
  const p = usePilot(rig.screen, [52, 30], 1)
  const grid = useRef<HTMLDivElement>(null)
  const [speaker, setSpeaker] = useState(0)
  const [secs, setSecs] = useState(14 * 60 + 32)

  useEffect(() => {
    const t = window.setInterval(() => setSecs(s => s + 1), 1000)
    return () => window.clearInterval(t)
  }, [])

  // Whoever is talking changes every few seconds, you included.
  useScript(async pause => {
    for (;;) {
      await pause(jitter(2600, 0.5))
      setSpeaker(s => (s + 1 + Math.floor(Math.random() * 3)) % PEOPLE.length)
    }
  }, rig, 1)

  // Your pointer rests on the call and drifts now and then, like a real hand on a trackpad.
  useScript(async pause => {
    await pause(600)
    for (;;) {
      await p.moveTo(grid.current, 0.2 + Math.random() * 0.6, 0.25 + Math.random() * 0.6, 0.45)
      await pause(jitter(3200, 0.5))
    }
  }, rig, 1)

  const clock = `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, '0')}`
  return (
    <>
      <Win dark title="" tag={<Tag you>you · on a call</Tag>} delay={0.05} className="left-[42.5%] top-[7%] z-20 w-[17.5%]">
        <div className="flex items-center justify-between px-[.9cqw] pt-[.7cqw] text-[.9cqw]">
          <span className="font-medium text-white">Weekly sync</span>
          <span className="font-mono text-[#8d8a83] tabular-nums">{clock}</span>
        </div>
        <div ref={grid} className="grid grid-cols-2 gap-[.45cqw] p-[.9cqw] pb-[.7cqw]">
          {PEOPLE.map((m, i) => (
            <div key={m.name} className="relative grid aspect-[4/3] place-items-center overflow-hidden rounded-[.6cqw]" style={{ background: m.bg }}>
              <span className="grid size-[2.6cqw] place-items-center rounded-full bg-white/15 text-[1cqw] font-semibold text-white">{m.name[0]}</span>
              <span className="absolute bottom-[.35cqw] left-[.45cqw] flex items-center gap-[.3cqw] text-[.75cqw] text-white/85">
                {speaker === i && <Bars />}
                {m.name}
              </span>
              {speaker === i && (
                <motion.span layoutId="speaking" transition={{ type: 'spring', stiffness: 420, damping: 34 }} className="absolute inset-0 rounded-[.6cqw] shadow-[inset_0_0_0_.18cqw_#5aa45a]" />
              )}
            </div>
          ))}
        </div>
        <div className="flex justify-center gap-[.5cqw] pb-[.9cqw]">
          {['mic', 'cam', 'share'].map(k => <span key={k} className="grid size-[1.9cqw] place-items-center rounded-full bg-[#3b3a37]"><Icon k={k} /></span>)}
          <span className="grid h-[1.9cqw] w-[3cqw] place-items-center rounded-full bg-[#c4473a]"><Icon k="end" /></span>
        </div>
      </Win>
      <Cursor pilot={p} label="you" you />
    </>
  )
}

function Bars() {
  return (
    <span className="flex h-[.7cqw] items-end gap-[.1cqw]">
      {[0, 0.15, 0.3].map(d => (
        <motion.i key={d} animate={{ height: ['30%', '100%', '45%', '80%', '30%'] }} transition={{ duration: 0.9, repeat: Infinity, delay: d }} className="w-[.15cqw] rounded-full bg-[#9fd48f]" />
      ))}
    </span>
  )
}

function Icon({ k }: { k: string }) {
  const d = {
    mic: 'M5 1.5a1.5 1.5 0 0 1 1.5 1.5v2.5a1.5 1.5 0 0 1-3 0V3A1.5 1.5 0 0 1 5 1.5zM2.5 5.2a2.5 2.5 0 0 0 5 0M5 7.8V9',
    cam: 'M1.5 3h5v4h-5zM6.5 4.5L9 3v4l-2.5-1.5',
    share: 'M1.5 2h7v5h-7zM5 6V3.6M3.8 4.6L5 3.4l1.2 1.2',
    end: 'M1.5 6c2-2 5-2 7 0l-.8 1-1.5-.6V5.3a5 5 0 0 0-2.4 0v1.1L2.3 7z',
  }[k]
  return (
    <svg viewBox="0 0 10 10" className="size-[1cqw]" fill="none" stroke="#fff" strokeWidth=".9" strokeLinecap="round" strokeLinejoin="round">
      <path d={d} fill={k === 'end' ? '#fff' : 'none'} />
    </svg>
  )
}
