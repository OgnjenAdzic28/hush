import { Fragment, useRef, useState } from 'react'
import { Cursor, Tag, Typed, Win, jitter, usePilot, useScript, type Rig } from './kit'

const CODE = `export function Pricing() {
  const plans = usePlans()
  return (
    <Grid items={plans} />
  )
}`

// Just enough highlighting to read as code: keywords in gray, JSX tags in green.
const TOKEN = /(\b(?:export|function|const|return)\b|<\/?[A-Z]\w*|\/>)/

function Line({ text }: { text: string }) {
  return (
    <>
      {text.split(TOKEN).map((t, i) =>
        i % 2 ? <span key={i} className={t.startsWith('<') || t === '/>' ? 'text-[#2f7d5f]' : 'text-mute'}><Typed text={t} /></span> : <Fragment key={i}><Typed text={t} /></Fragment>,
      )}
    </>
  )
}

/** You: typing in your own editor, which stays in front the whole time. */
export function Editor(rig: Rig) {
  const p = usePilot(rig.screen, [50, 80])
  const body = useRef<HTMLDivElement>(null)
  const [n, setN] = useState(rig.reduce ? CODE.length : 0)

  useScript(async pause => {
    await pause(900)
    for (;;) {
      for (let i = 1; i <= CODE.length; i++) {
        setN(i)
        await pause(CODE[i - 1] === '\n' ? jitter(420) : CODE[i - 1] === ' ' ? jitter(40) : jitter(85))
      }
      await pause(3000)
      for (let i = CODE.length; i >= 0; i -= 3) { setN(Math.max(i, 0)); await pause(12) }
      await pause(600)
    }
  }, rig)

  // Your pointer wanders around your own window now and then, like a real hand on a trackpad.
  useScript(async pause => {
    await pause(1200)
    for (;;) {
      await p.moveTo(body.current, 0.35 + Math.random() * 0.55, 0.2 + Math.random() * 0.5, 0.45)
      if (Math.random() < 0.35) await p.click()
      await pause(jitter(2600, 0.5))
    }
  }, rig)

  const lines = CODE.slice(0, n).split('\n')
  return (
    <>
      <Win title="pricing.tsx" tag={<Tag you>you · in front</Tag>} delay={0.45} className="left-[21%] top-[54%] z-20 h-[36%] w-[46%] shadow-[0_0_0_.5px_rgba(17,17,20,.2),0_3cqw_6cqw_-1.5cqw_rgba(30,20,60,.35)]">
        <div ref={body} className="flex h-full py-[1.4cqw] font-mono text-[1.2cqw] leading-[1.75] text-[#2b2a33]">
          <div className="w-[3.6cqw] shrink-0 select-none pr-[1cqw] text-right text-[#b9b6bf]">
            {CODE.split('\n').map((_, i) => <div key={i}>{i + 1}</div>)}
          </div>
          <div className="whitespace-pre">
            {lines.map((l, i) => (
              <div key={i}>
                <Line text={l} />
                {i === lines.length - 1 && <span className="inline-block h-[1.15em] w-[2px] animate-pulse bg-ink align-[-.2em]" />}
              </div>
            ))}
          </div>
        </div>
      </Win>
      <Cursor pilot={p} label="you" you />
    </>
  )
}
