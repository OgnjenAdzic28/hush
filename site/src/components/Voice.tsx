import { useState } from 'react'
import { motion } from 'motion/react'
import { REPO } from '../lib/data'
import { ButtonLink, Reveal, buttonClass } from './ui'

export const voiceSetup = `${REPO}/tree/main/mac#install-the-release`

export function Wave() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-5 shrink-0 fill-none stroke-current stroke-2 [stroke-linecap:round]">
      <path d="M3 10v4m4.5-8v12M12 3v18m4.5-14v10M21 10v4" />
    </svg>
  )
}

const examples = [
  { said: 'Hush, read Notes. Also read Mail.', notes: 'Reading', mail: 'Reading', next: 'Pause task one' },
  { said: 'Pause task one.', notes: 'Paused', mail: 'Done', next: 'Resume task one' },
  { said: 'Resume task one.', notes: 'Done', mail: 'Done', next: 'Replay example' },
] as const

function Task({ name, status, result }: { name: 'Notes' | 'Mail'; status: 'Paused' | 'Reading' | 'Done'; result: string }) {
  return (
    <div className="flex min-h-19 items-center gap-3 py-3">
      <svg viewBox="0 0 40 40" className="size-10 shrink-0" aria-hidden>
        {name === 'Notes' ? <>
          <rect x=".5" y=".5" width="39" height="39" rx="10" fill="#fff" stroke="#ebe7db" />
          <path fill="#ffce48" d="M0 11A11 11 0 0 1 11 0h18a11 11 0 0 1 11 11Z" />
          <path stroke="#dbd8d0" d="M6 17h28M6 24h28M6 31h28" />
        </> : <>
          <rect width="40" height="40" rx="10" fill="#3187eb" />
          <rect x="6" y="10" width="28" height="20" rx="3" fill="white" />
          <path d="m6 12 14 10 14-10M6 29l10-10m8 0 10 10" fill="none" stroke="#3187eb" strokeWidth="1.4" />
        </>}
      </svg>
      <div className="min-w-0 flex-1">
        <div className="text-body font-medium">{name === 'Notes' ? '1. Notes' : '2. Mail'}</div>
        <div className="text-caption text-mute">{status === 'Done' ? result : status === 'Paused' ? 'Ready to resume' : name === 'Notes' ? 'Meeting notes' : 'Inbox'}</div>
      </div>
      <span className="flex shrink-0 items-center gap-1.5 text-caption text-mute">
        <span aria-hidden className={`size-1.5 rounded-full ${status === 'Reading' ? 'bg-blue-500 motion-safe:animate-pulse' : status === 'Done' ? 'bg-green-600' : 'bg-amber-500'}`} />
        {status}
      </span>
    </div>
  )
}

export function Voice() {
  const [index, setIndex] = useState(0)
  const example = examples[index]
  return (
    <section id="voice" aria-labelledby="voice-title" className="grid scroll-mt-16 grid-cols-2 items-center gap-12 rounded-[22px] bg-paper px-(--inset) py-(--section-y) max-[920px]:grid-cols-1 max-sm:rounded-[18px]">
      <Reveal className="max-w-[520px]">
        <p className="mb-5 flex items-center gap-2 font-mono text-code"><Wave /> Hush Voice <span className="text-mute">for Mac</span></p>
        <h2 id="voice-title" className="text-display text-balance">Say “also” to start another task.</h2>
        <p className="mt-5 text-body text-pretty text-mute">Ask Hush to read Notes, then add Mail. Pause or correct one task while the other keeps going. Each keeps its own history.</p>
        <p className="mt-4 text-body text-pretty text-mute">Your Mac transcribes speech locally. Review each proposed edit before Hush makes it.</p>
        <div className="mt-7 flex flex-wrap items-center gap-4">
          <ButtonLink href={voiceSetup}>Set up Hush Voice</ButtonLink>
          <a href={`${REPO}/tree/main/voice`} className="text-caption text-mute hover:text-ink">Planner options ↗</a>
        </div>
      </Reveal>
      <Reveal className="mx-auto w-full max-w-[520px] rounded-[24px] bg-tile p-[clamp(18px,3vw,36px)] shadow-[0_22px_48px_-22px_rgba(27,24,15,.22),0_1px_4px_rgba(0,0,0,.05)]">
        <div className="flex items-center justify-between gap-2 font-mono text-code text-mute">
          <span>Interactive example</span><span>{index + 1} / {examples.length}</span>
        </div>
        <div aria-live="polite" aria-atomic>
          <motion.p key={example.said} initial={{ opacity: 0 }} animate={{ opacity: 1 }} className="mt-5 min-h-[2.65em] text-lede text-balance">“{example.said}”</motion.p>
          <div className="my-5 divide-y divide-line border-y border-line">
            <Task name="Notes" status={example.notes} result="Design review at 3 pm" />
            <Task name="Mail" status={example.mail} result="Room 4 is booked" />
          </div>
        </div>
        <button type="button" onClick={() => setIndex((index + 1) % examples.length)} className={`${buttonClass('soft')} w-full cursor-pointer`}>
          {index < examples.length - 1 && <Wave />}{example.next}
        </button>
        <p className="mt-3 text-center text-caption text-mute">Sample tasks · No mic required</p>
      </Reveal>
    </section>
  )
}
