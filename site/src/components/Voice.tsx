import { VoiceDemo } from './VoiceDemo'
import { REPO } from '../lib/data'
import { ButtonLink, Reveal } from './ui'

export const voiceSetup = `${REPO}/tree/main/mac#install-the-release`

export function Wave() {
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-5 shrink-0 fill-none stroke-current stroke-2 [stroke-linecap:round]">
      <path d="M3 10v4m4.5-8v12M12 3v18m4.5-14v10M21 10v4" />
    </svg>
  )
}

export function Voice() {
  return (
    <section id="voice" aria-labelledby="voice-title" className="grid scroll-mt-16 grid-cols-[5fr_6fr] items-center gap-10 rounded-[22px] bg-paper px-(--inset) py-[clamp(44px,5vw,80px)] max-[920px]:grid-cols-1 max-sm:rounded-[18px]">
      <Reveal className="max-w-[520px]">
        <h2 id="voice-title" className="text-display text-balance">Talk to Hush while it works.</h2>
        <p className="mt-5 text-body text-pretty text-mute">While Hush reads your notes, ask it to check Mail. Each task has its own history, so you can pause or correct one without interrupting the other.</p>
        <p className="mt-4 text-body text-pretty text-mute">Hush Voice transcribes speech on your Mac. You review each edit before Hush makes it.</p>
        <div className="mt-7 flex flex-wrap items-center gap-4">
          <ButtonLink href={voiceSetup}>Set up Hush Voice</ButtonLink>
          <a href={`${REPO}/tree/main/voice`} className="text-caption text-mute hover:text-ink">Planner options ↗</a>
        </div>
      </Reveal>
      <Reveal className="mx-auto w-full min-w-0 max-w-[620px]">
        <VoiceDemo />
      </Reveal>
    </section>
  )
}
