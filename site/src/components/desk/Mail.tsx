import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Cursor, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'

const THREADS = [
  {
    from: 'Maya Chen',
    initials: 'MC',
    time: '9:41',
    subject: 'Move Thursday’s review?',
    body: 'Thursday is packed for me. Any chance we can push the design review to Friday?',
    reply: 'Friday at 2pm works. I just sent you an invite.',
  },
  {
    from: 'Leo Park',
    initials: 'LP',
    time: '10:02',
    subject: 'December expenses',
    body: 'Can you send me the December expense total before Friday?',
    reply: 'It came to $329.70. The report is attached.',
  },
]

/** Agent 1 answers email: reads the message, writes the reply, sends it, moves on to the next one. */
export function Mail(rig: Rig) {
  const p = usePilot(rig.screen, [26, 30])
  const box = useRef<HTMLDivElement>(null)
  const send = useRef<HTMLSpanElement>(null)
  const [at, setAt] = useState(0)
  const [draft, setDraft] = useState(rig.reduce ? THREADS[0].reply : '')
  const [writing, setWriting] = useState(false)
  const [sent, setSent] = useState(false)
  const [pressed, setPressed] = useState(false)
  const t = THREADS[at]

  useScript(async pause => {
    await pause(250)
    for (let i = 0; ; i = (i + 1) % THREADS.length) {
      setAt(i); setDraft(''); setSent(false)
      rig.log(1, 'observe Browser "Inbox"', ms(22))
      await pause(i === 0 ? 350 : 800)
      await p.moveTo(box.current, 0.3, 0.45)
      await p.click()
      setWriting(true)
      const text = THREADS[i].reply
      rig.log(1, `type t4 "${text.slice(0, 18)}…"`, ms(19))
      for (let n = 1; n <= text.length; n++) { setDraft(text.slice(0, n)); await pause(jitter(46)) }
      setWriting(false)
      await pause(300)
      await p.moveTo(send.current)
      await p.click()
      setPressed(true); await pause(130); setPressed(false)
      setSent(true)
      rig.log(1, 'click "Send"', ms(13))
      await p.moveTo(box.current, 0.85, 0.2, 0.7)
      await pause(1800)
    }
  }, rig)

  return (
    <>
      <Win title="Inbox" url="mail.acme.co" tag={<Tag>agent 1</Tag>} delay={0} className="left-[3%] top-[8%] h-[40%] w-[37%]">
        <AnimatePresence mode="popLayout" initial={false}>
          <motion.div
            key={at}
            initial={{ opacity: 0, y: 14, filter: 'blur(6px)' }}
            animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
            exit={{ opacity: 0, y: -10, filter: 'blur(4px)', transition: { duration: 0.2 } }}
            transition={{ type: 'spring', stiffness: 300, damping: 30, filter: { duration: 0.35 } }}
            className="flex h-full flex-col px-[1.6cqw] pb-[4.4cqw] pt-[1.3cqw] text-desk-fg"
          >
            <div className="flex items-center gap-[.9cqw]">
              <span className="grid size-[2.8cqw] shrink-0 place-items-center rounded-full bg-desk-chip text-[1cqw] font-semibold text-desk-2">{t.initials}</span>
              <div className="min-w-0 leading-[1.3]">
                <div className="text-[1.15cqw] font-semibold">{t.from}</div>
                <div className="truncate text-[1.05cqw] text-desk-3">{t.subject}</div>
              </div>
              <span className="ml-auto self-start text-[.95cqw] text-desk-3 tabular-nums">{t.time}</span>
            </div>
            <p className="mt-[1cqw] text-[1.15cqw] leading-[1.55] text-desk-2">{t.body}</p>

            {/* The thread leaving unmounts after the new one mounts, so its null is ignored and the refs stay on the new thread. */}
            <div ref={el => { if (el) box.current = el }} className="relative mt-auto rounded-[.9cqw] bg-desk-input px-[1.1cqw] pb-[3cqw] pt-[.8cqw] shadow-[0_0_0_.5px_var(--color-desk-ring)]">
              <div className="text-[.95cqw] text-desk-3">Re: {t.subject}</div>
              <div className="mt-[.3cqw] min-h-[1.6em] text-[1.15cqw] leading-[1.5]">
                <Typed key={at} text={draft} />
                {writing && <span className="inline-block h-[1.05em] w-[1.5px] animate-pulse bg-desk-fg align-[-.15em]" />}
              </div>
              <span className="absolute bottom-[.7cqw] right-[.8cqw] flex items-center">
                <AnimatePresence mode="popLayout" initial={false}>
                  {sent ? (
                    <motion.span
                      key="sent"
                      initial={{ opacity: 0, scale: 0.6, filter: 'blur(3px)' }}
                      animate={{ opacity: 1, scale: 1, filter: 'blur(0px)' }}
                      transition={{ type: 'spring', stiffness: 500, damping: 22 }}
                      className="flex items-center gap-[.35cqw] rounded-full bg-ok-bg px-[.9cqw] py-[.3cqw] text-[1cqw] font-medium text-ok-fg"
                    >
                      <svg viewBox="0 0 12 12" className="size-[.9cqw]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M2.5 6.5l2.3 2.2L9.5 3.5" /></svg>
                      Sent
                    </motion.span>
                  ) : (
                    <motion.span
                      key="send"
                      ref={el => { if (el) send.current = el }}
                      exit={{ opacity: 0, scale: 0.8, transition: { duration: 0.12 } }}
                      className={`rounded-full bg-ink px-[1.1cqw] py-[.3cqw] text-[1cqw] font-medium text-on-ink transition-[filter] ${pressed ? 'brightness-[.7]' : ''}`}
                    >
                      Send
                    </motion.span>
                  )}
                </AnimatePresence>
              </span>
            </div>
          </motion.div>
        </AnimatePresence>
      </Win>
      <Cursor pilot={p} label="agent 1" />
    </>
  )
}
