import { VoiceDemo } from './VoiceDemo'
import { REPO } from '../lib/data'
import { ButtonLink, Reveal } from './ui'

export const voiceSetup = `${REPO}/tree/main/mac#install-the-release`

export function Voice() {
  return (
    <section id="voice" aria-labelledby="voice-title" className="grid scroll-mt-16 grid-cols-[5fr_6fr] items-center gap-10 rounded-[22px] bg-paper px-(--inset) py-[clamp(44px,5vw,80px)] max-[920px]:grid-cols-1 max-sm:rounded-[18px]">
      <Reveal className="max-w-[520px]">
        <h2 id="voice-title" className="text-display text-balance">Keep talking while your agent works.</h2>
        <p className="mt-5 text-body text-pretty text-mute">“When’s the review?” Follow up with “Which room?” Or ask your agent to check Notes and Mail at the same time. You can pause either task.</p>
        <p className="mt-4 text-body text-pretty text-mute">Your Mac transcribes speech locally. Codex, Claude or Gemini can answer you. Silence sends no new requests, and you approve edits before they happen.</p>
        <div className="mt-7 flex flex-wrap items-center gap-4">
          <ButtonLink href={voiceSetup}>Set up Hush Voice</ButtonLink>
          <a href={`${REPO}/tree/main/voice#use-your-agent-for-spoken-replies`} className="text-caption text-mute hover:text-ink">Choose your agent</a>
        </div>
      </Reveal>
      <Reveal className="mx-auto w-full min-w-0 max-w-[620px]">
        <VoiceDemo />
      </Reveal>
    </section>
  )
}
