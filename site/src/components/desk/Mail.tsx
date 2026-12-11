import { useRef, useState } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Cursor, Tag, Typed, Win, jitter, ms, usePilot, useScript, type Rig } from './kit'
import { CalendarPage, EMPTY_REPORT, ExpensesPage, type Booking, type Report } from './Pages'

const THREADS = [
  {
    from: 'Maya Chen',
    initials: 'MC',
    time: '9:41',
    subject: 'Move Thursday’s review?',
    body: 'Thursday is packed for me. Any chance we can push the design review to Friday?',
    reply: 'Friday at 2pm works. I just sent you an invite.',
    // Before replying, the agent does the work the email asks for.
    work: 'calendar',
  },
  {
    from: 'Leo Park',
    initials: 'LP',
    time: '10:02',
    subject: 'December expenses',
    body: 'Can you send me the December expense total before Friday?',
    reply: 'It came to $329.70. The report is in Expenses for your approval.',
    work: 'expenses',
  },
] as const

const TABS = [
  { id: 'mail', name: 'Inbox', url: 'mail.acme.co' },
  { id: 'cal', name: 'Calendar', url: 'calendar.acme.co' },
  { id: 'exp', name: 'Expenses', url: 'expenses.acme.co' },
] as const
type TabId = (typeof TABS)[number]['id']

/**
 * Agent 1 works through the inbox in a browser, and does what each email asks before answering:
 * books the meeting Maya wants in Calendar, and files the December report in Expenses with the PDF
 * agent 3 just exported to the desktop, dragged in from there. Results arrive as notifications.
 */
export function Mail(rig: Rig) {
  const p = usePilot(rig.screen, [26, 30])
  const box = useRef<HTMLDivElement>(null)
  const send = useRef<HTMLSpanElement>(null)
  const tabs = useRef<Partial<Record<TabId, HTMLSpanElement>>>({})
  const slot = useRef<HTMLDivElement>(null)
  const guestField = useRef<HTMLDivElement>(null)
  const save = useRef<HTMLSpanElement>(null)
  const nameField = useRef<HTMLDivElement>(null)
  const amountField = useRef<HTMLDivElement>(null)
  const drop = useRef<HTMLDivElement>(null)
  const submit = useRef<HTMLSpanElement>(null)
  const [tab, setTab] = useState<TabId>('mail')
  const [at, setAt] = useState(0)
  const [draft, setDraft] = useState<string>(rig.reduce ? THREADS[0].reply : '')
  const [writing, setWriting] = useState(false)
  const [sent, setSent] = useState(false)
  const [pressed, setPressed] = useState(false)
  const [booking, setBooking] = useState<Booking>(null)
  const [report, setReport] = useState<Report>(EMPTY_REPORT)
  const [carry, setCarry] = useState(false)
  const t = THREADS[at]

  useScript(async pause => {
    const go = async (id: TabId) => {
      await p.moveTo(tabs.current[id] ?? null, 0.5, 0.5, 1.2)
      await p.click()
      setTab(id)
      rig.log(1, `click tab "${TABS.find(x => x.id === id)!.name}"`, ms(11))
      await pause(260)
    }
    const type = async (text: string, put: (s: string) => void, each = 46) => {
      for (let n = 1; n <= text.length; n++) { put(text.slice(0, n)); await pause(jitter(each)) }
    }

    const book = async () => {
      await go('cal')
      rig.log(1, 'observe Browser "Calendar"', ms(24))
      await p.moveTo(slot.current, 0.5, 0.5)
      await p.click()
      rig.log(1, 'click "Fri 2 PM"', ms(13))
      setBooking({ title: '', guest: '', saved: false, editing: 'title' })
      await pause(250)
      rig.log(1, 'type t1 "Design review"', ms(18))
      await type('Design review', title => setBooking(b => b && { ...b, title }))
      await p.moveTo(guestField.current, 0.3, 0.5)
      await p.click()
      setBooking(b => b && { ...b, editing: 'guest' })
      rig.log(1, 'type t2 "Maya Chen" key return', ms(17))
      await type('Maya Chen', guest => setBooking(b => b && { ...b, guest }))
      await p.moveTo(save.current)
      await p.click()
      setBooking(b => b && { ...b, saved: true, editing: null })
      rig.log(1, 'click "Save"', ms(12))
      await pause(700)
    }

    const file = async () => {
      // Reset before the tab shows, or it opens on the last loop's "submitted" screen.
      setReport(EMPTY_REPORT)
      await go('exp')
      rig.log(1, 'observe Browser "New expense report"', ms(26))
      await p.moveTo(nameField.current, 0.3, 0.5)
      await p.click()
      setReport(r => ({ ...r, editing: 'name' }))
      rig.log(1, 'type t1 "December travel"', ms(19))
      await type('December travel', name => setReport(r => ({ ...r, name })))
      await p.moveTo(amountField.current, 0.6, 0.5)
      await p.click()
      setReport(r => ({ ...r, editing: 'amount' }))
      rig.log(1, 'type t2 "329.70"', ms(16))
      await type('$329.70', amount => setReport(r => ({ ...r, amount })))
      setReport(r => ({ ...r, editing: null }))
      // The PDF comes from agent 3's export; on the first loop it may still be on its way.
      let pdf = rig.screen.current?.querySelector('[data-desk="pdf"]') ?? null
      while (!pdf) { await pause(200); pdf = rig.screen.current?.querySelector('[data-desk="pdf"]') ?? null }
      await p.moveTo(pdf, 0.5, 0.45)
      setCarry(true)
      await pause(120)
      rig.log(1, 'drag "Expenses Dec.pdf" to "Drop receipts here"', ms(31))
      await p.moveTo(drop.current, 0.5, 0.5, 0.8)
      setCarry(false)
      setReport(r => ({ ...r, attached: true }))
      await pause(300)
      await p.moveTo(submit.current)
      await p.click()
      setReport(r => ({ ...r, submitted: true }))
      rig.log(1, 'click "Submit"', ms(14))
      rig.notify('Expenses', 'Report #4821 sent to Leo Park for approval')
      await pause(1100)
    }

    await pause(250)
    for (let i = 0; ; i = (i + 1) % THREADS.length) {
      setAt(i); setDraft(''); setSent(false)
      if (i === 0) setBooking(null)
      rig.log(1, 'observe Browser "Inbox"', ms(22))
      await pause(i === 0 ? 350 : 700)
      if (THREADS[i].work === 'calendar') await book()
      else await file()
      await go('mail')
      await p.moveTo(box.current, 0.3, 0.45)
      await p.click()
      setWriting(true)
      const text = THREADS[i].reply
      rig.log(1, `type t4 "${text.slice(0, 18)}…"`, ms(19))
      await type(text, setDraft)
      setWriting(false)
      await pause(300)
      await p.moveTo(send.current)
      await p.click()
      setPressed(true); await pause(130); setPressed(false)
      setSent(true)
      rig.log(1, 'click "Send"', ms(13))
      if (THREADS[i].work === 'calendar') {
        await pause(500)
        rig.notify('Calendar', 'Maya Chen accepted "Design review", Fri 2 PM')
      }
      await p.moveTo(box.current, 0.85, 0.2, 0.7)
      await pause(1500)
    }
  }, rig)

  const url = TABS.find(x => x.id === tab)!.url
  return (
    <>
      <Win title="Inbox" url={url} tag={<Tag>agent 1</Tag>} delay={0} className="left-[3%] top-[8%] flex h-[40%] w-[37%] flex-col">
        <div className="flex h-[2.4cqw] shrink-0 items-end gap-[.3cqw] border-b border-desk-line bg-desk-cell px-[.8cqw] text-[1cqw]">
          {TABS.map(x => (
            <span
              key={x.id}
              ref={el => { if (el) tabs.current[x.id] = el }}
              className={`relative flex h-[1.9cqw] items-center gap-[.4cqw] rounded-t-[.5cqw] px-[.9cqw] ${tab === x.id ? 'text-desk-fg' : 'text-desk-3'}`}
            >
              {tab === x.id && <motion.span layoutId="browser-tab" transition={{ type: 'spring', stiffness: 520, damping: 38 }} className="absolute inset-0 rounded-t-[.5cqw] bg-[var(--win,#fbfbfa)] shadow-[0_0_0_.5px_var(--color-desk-ring)]" />}
              <span className="relative size-[.7cqw] rounded-[.15cqw] bg-current opacity-50" />
              <span className="relative">{x.name}</span>
            </span>
          ))}
        </div>
        <div className="relative min-h-0 flex-1">
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.div
              key={tab}
              initial={{ opacity: 0, filter: 'blur(4px)' }}
              animate={{ opacity: 1, filter: 'blur(0px)' }}
              exit={{ opacity: 0, transition: { duration: 0.12 } }}
              transition={{ duration: 0.22 }}
              className="absolute inset-0"
            >
              {tab === 'cal' && <CalendarPage booking={booking} slot={slot} guestField={guestField} save={save} />}
              {tab === 'exp' && <ExpensesPage report={report} nameField={nameField} amountField={amountField} drop={drop} submit={submit} />}
              {tab === 'mail' && (
              <AnimatePresence mode="popLayout" initial={false}>
                <motion.div
                  key={at}
                  initial={{ opacity: 0, y: 14, filter: 'blur(6px)' }}
                  animate={{ opacity: 1, y: 0, filter: 'blur(0px)' }}
                  exit={{ opacity: 0, y: -10, filter: 'blur(4px)', transition: { duration: 0.2 } }}
                  transition={{ type: 'spring', stiffness: 300, damping: 30, filter: { duration: 0.35 } }}
                  className="flex h-full flex-col px-[1.6cqw] pb-[1.2cqw] pt-[1cqw] text-desk-fg"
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
              )}
            </motion.div>
          </AnimatePresence>
        </div>
      </Win>
      <Cursor pilot={p} label="agent 1" carry={carry ? <PdfChip /> : undefined} />
    </>
  )
}

function PdfChip() {
  return (
    <span className="flex items-center gap-[.35cqw] whitespace-nowrap rounded-[.4cqw] bg-white px-[.5cqw] py-[.2cqw] text-[.9cqw] text-[#2b2a28] shadow-[0_.4cqw_1cqw_-.3cqw_rgba(0,0,0,.35)]">
      <span className="rounded-[.15cqw] bg-[#111114] px-[.25cqw] text-[.6cqw] font-semibold text-white">PDF</span>Expenses Dec.pdf
    </span>
  )
}
