import { useState, type RefObject } from 'react'
import { Tag, Win } from './kit'

export const KEYS = ['AC', '±', '%', '÷', '7', '8', '9', '×', '4', '5', '6', '−', '1', '2', '3', '+', '0', '.', '=']
const OPS = new Set(['÷', '×', '−', '+', '='])

export function Calculator({ line, value, hit, keys }: { line: string; value: string; hit: string; keys: RefObject<Record<string, HTMLSpanElement | null>> }) {
  return (
    <Win dark title="" tag={<Tag>agent</Tag>} className="left-[4%] top-[9%] w-[17%]">
      <div className="px-[1.2cqw] pb-[.6cqw] pt-[1.4cqw] text-right">
        <div className="h-[1.6cqw] truncate font-mono text-[1.05cqw] text-[#8c8998]">{line}</div>
        <div className="truncate text-[3cqw] font-light leading-[1.1] tracking-[-0.03em] text-white tabular-nums">{value}</div>
      </div>
      <div className="grid grid-cols-4 gap-[.5cqw] px-[1cqw] pb-[1cqw]">
        {KEYS.map(k => (
          <span
            key={k}
            ref={el => { keys.current[k] = el }}
            className={`grid h-[2.9cqw] place-items-center rounded-full text-[1.25cqw] font-medium transition duration-100 ${k === '0' ? 'col-span-2' : ''} ${
              OPS.has(k) ? 'bg-paper text-ink' : k === 'AC' || k === '±' || k === '%' ? 'bg-[#55545c] text-white' : 'bg-[#3a393f] text-white'
            } ${hit === k ? `scale-[.92] ${OPS.has(k) ? 'brightness-[.8]' : 'brightness-[1.45]'}` : ''}`}
          >
            {k}
          </span>
        ))}
      </div>
    </Win>
  )
}

export function Notes({ lines, draft, typing, end }: { lines: string[]; draft: string; typing: boolean; end: RefObject<HTMLSpanElement | null> }) {
  return (
    <Win title={`Standup.rtf${typing ? ' — Edited' : ''}`} tag={<Tag>agent</Tag>} className="left-[24%] top-[9%] h-[60%] w-[33%] max-[1080px]:h-[84%]">
      <div className="h-[calc(100%-3cqw)] overflow-hidden px-[1.8cqw] py-[1.5cqw] text-[1.3cqw] leading-[1.65] text-[#2b2a33]">
        {lines.map((l, i) => <div key={i} className={i === 0 ? 'font-semibold' : ''}>{i === 0 ? l : `· ${l}`}</div>)}
        <div className="min-h-[1.65em]">
          {draft && `· ${draft}`}
          <span ref={end} className={`inline-block h-[1.1em] w-[1.5px] align-[-.15em] ${typing ? 'animate-pulse bg-[#2b2a33]' : ''}`} />
        </div>
      </div>
    </Win>
  )
}

const DRAFT = `Pricing page

Starter is free.
Pro is $12 a month.

Click here and type. The agent keeps working, and this window stays yours.`

/** The visitor's own window: a real text box that keeps focus while the agent works. */
export function Yours() {
  const [focused, setFocused] = useState(false)
  return (
    <Win title="Draft" tag={<Tag you>{focused ? 'you · typing' : 'you · in front'}</Tag>} className="left-[60%] top-[9%] z-20 h-[60%] w-[36%] max-[1080px]:h-[84%] shadow-[0_0_0_.5px_rgba(17,17,20,.2),0_3cqw_6cqw_-1.5cqw_rgba(30,20,60,.35)]">
      <textarea
        defaultValue={DRAFT}
        spellCheck={false}
        aria-label="Your own window. Type here while the agent works."
        onFocus={() => setFocused(true)}
        onBlur={() => setFocused(false)}
        className="block h-[calc(100%-3cqw)] w-full resize-none bg-transparent px-[1.8cqw] py-[1.5cqw] text-[max(1.3cqw,11px)] leading-[1.65] text-[#2b2a33] caret-ink outline-none"
      />
    </Win>
  )
}
