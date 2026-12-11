import type { RefObject } from 'react'
import { AnimatePresence, motion } from 'motion/react'
import { Typed } from './kit'

// The calendar and expenses pages agent 1 works in. They only draw state; the script lives in Mail.

const pop = { initial: { opacity: 0, scale: 0.9, filter: 'blur(4px)' }, animate: { opacity: 1, scale: 1, filter: 'blur(0px)' }, transition: { type: 'spring', stiffness: 520, damping: 30 } } as const
const field = 'flex h-[2.4cqw] items-center rounded-[.6cqw] bg-desk-input px-[.8cqw] shadow-[0_0_0_.5px_var(--color-desk-ring)]'
const Caret = () => <span className="ml-px inline-block h-[1em] w-[1.5px] animate-pulse bg-desk-fg align-[-.12em]" />

const DAYS = ['Mon 7', 'Tue 8', 'Wed 9', 'Thu 10', 'Fri 11']
const HOURS = ['9', '10', '11', '12', '1', '2', '3']
/** Meetings already on the week: [day, first hour row, rows, title]. */
const BUSY: [number, number, number, string][] = [
  [0, 0, 1, 'Standup'], [1, 2, 2, 'Roadmap'], [2, 4, 1, 'Lunch w/ Sam'], [3, 1, 1, 'Weekly sync'], [4, 0, 1, 'Standup'], [4, 3, 1, '1:1 Leo'],
]
export const SLOT = { day: 4, row: 5 } // Fri 11, 2 PM

export type Booking = { title: string; guest: string; saved: boolean; editing: 'title' | 'guest' | null } | null

export function CalendarPage({ booking, slot, guestField, save }: {
  booking: Booking
  slot: RefObject<HTMLDivElement | null>
  guestField: RefObject<HTMLDivElement | null>
  save: RefObject<HTMLSpanElement | null>
}) {
  return (
    <div className="relative flex h-full flex-col px-[1.2cqw] pb-[1cqw] pt-[.9cqw] text-desk-fg">
      <div className="flex items-baseline gap-[.7cqw]"><b className="text-[1.25cqw] font-semibold">December 2026</b><span className="text-[1cqw] text-desk-3">Week 50</span></div>
      <div className="mt-[.7cqw] grid flex-1 grid-cols-[2cqw_repeat(5,1fr)] grid-rows-[1.6cqw_repeat(7,1fr)] text-[.85cqw]">
        <span />
        {DAYS.map((d, i) => <span key={d} className={`text-center ${i === 4 ? 'font-semibold text-ink' : 'text-desk-3'}`}>{d}</span>)}
        {HOURS.map((h, r) => (
          <div key={h} className="contents">
            <span className="pr-[.3cqw] text-right text-desk-3" style={{ gridRow: r + 2, gridColumn: 1 }}>{h}</span>
            {DAYS.map((d, c) => (
              <div
                key={d}
                ref={c === SLOT.day && r === SLOT.row ? slot : undefined}
                className="border-l border-t border-desk-line"
                style={{ gridRow: r + 2, gridColumn: c + 2 }}
              />
            ))}
          </div>
        ))}
        {BUSY.map(([d, r, n, t]) => (
          <span key={`${d}${r}`} className="z-[1] m-[.15cqw] truncate rounded-[.35cqw] bg-desk-chip px-[.35cqw] py-[.1cqw] text-desk-2" style={{ gridColumn: d + 2, gridRow: `${r + 2} / span ${n}` }}>{t}</span>
        ))}
        <AnimatePresence>
          {booking && (
            <motion.span
              {...pop}
              exit={{ opacity: 0, transition: { duration: 0.15 } }}
              className={`z-[2] m-[.15cqw] truncate rounded-[.35cqw] px-[.35cqw] py-[.1cqw] ${booking.saved ? 'bg-ink text-on-ink' : 'bg-ink/15 text-ink shadow-[inset_0_0_0_.15cqw_var(--color-ink)]'}`}
              style={{ gridColumn: SLOT.day + 2, gridRow: SLOT.row + 2 }}
            >
              {booking.title || 'New event'}
            </motion.span>
          )}
        </AnimatePresence>
      </div>
      <AnimatePresence>
        {booking && !booking.saved && (
          <motion.div {...pop} exit={{ opacity: 0, y: 6, transition: { duration: 0.15 } }} className="absolute bottom-[1cqw] left-[1.2cqw] right-[1.2cqw] z-[3] flex items-center gap-[.6cqw] rounded-[.8cqw] bg-surface p-[.6cqw] text-[1cqw] shadow-[0_0_0_.5px_var(--color-desk-ring),0_1cqw_2cqw_-.6cqw_rgba(0,0,0,.3)]">
            <div className={`${field} flex-[1.3]`}>{booking.title ? <Typed text={booking.title} /> : <span className="text-desk-3">Title</span>}{booking.editing === 'title' && <Caret />}</div>
            <div ref={guestField} className={`${field} flex-1`}>
              {booking.guest ? <span className="rounded-full bg-desk-chip px-[.5cqw]"><Typed text={booking.guest} /></span> : <span className="text-desk-3">Guests</span>}
              {booking.editing === 'guest' && <Caret />}
            </div>
            <span ref={save} className="rounded-full bg-ink px-[1cqw] py-[.3cqw] font-medium text-on-ink">Save</span>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}

export type Report = { name: string; amount: string; attached: boolean; submitted: boolean; editing: 'name' | 'amount' | null }
export const EMPTY_REPORT: Report = { name: '', amount: '', attached: false, submitted: false, editing: null }

export function ExpensesPage({ report, nameField, amountField, drop, submit }: {
  report: Report
  nameField: RefObject<HTMLDivElement | null>
  amountField: RefObject<HTMLDivElement | null>
  drop: RefObject<HTMLDivElement | null>
  submit: RefObject<HTMLSpanElement | null>
}) {
  return (
    <div className="relative flex h-full flex-col gap-[.75cqw] px-[1.6cqw] pb-[1.2cqw] pt-[1cqw] text-[1.05cqw] text-desk-fg">
      <div className="flex items-baseline justify-between"><b className="text-[1.25cqw] font-semibold">New expense report</b><span className="text-[.95cqw] text-desk-3">Approver: Leo Park</span></div>
      <div className="grid grid-cols-[1.4fr_1fr] gap-[.7cqw]">
        <div ref={nameField} className={field}>{report.name ? <Typed text={report.name} /> : <span className="text-desk-3">Report name</span>}{report.editing === 'name' && <Caret />}</div>
        <div ref={amountField} className={`${field} justify-end tabular-nums`}>{report.amount ? <Typed text={report.amount} /> : <span className="text-desk-3">Amount</span>}{report.editing === 'amount' && <Caret />}</div>
      </div>
      <div ref={drop} className={`grid flex-1 place-items-center rounded-[.7cqw] border-[.15cqw] border-dashed text-[1cqw] transition-colors ${report.attached ? 'border-transparent bg-desk-cell' : 'border-desk-ring text-desk-3'}`}>
        <AnimatePresence mode="popLayout" initial={false}>
          {report.attached ? (
            <motion.span key="file" {...pop} className="flex items-center gap-[.5cqw] rounded-[.5cqw] bg-surface px-[.8cqw] py-[.35cqw] shadow-[0_0_0_.5px_var(--color-desk-ring)]">
              <span className="rounded-[.2cqw] bg-[#111114] px-[.3cqw] text-[.7cqw] font-semibold text-white">PDF</span>Expenses Dec.pdf<span className="text-desk-3">84 KB</span>
            </motion.span>
          ) : (
            <motion.span key="hint" exit={{ opacity: 0, transition: { duration: 0.1 } }}>Drop receipts here</motion.span>
          )}
        </AnimatePresence>
      </div>
      <div className="flex justify-end"><span ref={submit} className="rounded-full bg-ink px-[1.1cqw] py-[.3cqw] text-[1cqw] font-medium text-on-ink">Submit</span></div>
      <AnimatePresence>
        {report.submitted && (
          <motion.div
            initial={{ opacity: 0, backdropFilter: 'blur(0px)' }}
            animate={{ opacity: 1, backdropFilter: 'blur(4px)' }}
            exit={{ opacity: 0, transition: { duration: 0.2 } }}
            className="absolute inset-0 z-[3] grid place-items-center bg-surface/70"
          >
            <motion.div {...pop} className="flex flex-col items-center gap-[.4cqw]">
              <span className="grid size-[3cqw] place-items-center rounded-full bg-ok-bg text-ok-fg">
                <svg viewBox="0 0 12 12" className="size-[1.4cqw]" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round"><path d="M2.5 6.5l2.3 2.2L9.5 3.5" /></svg>
              </span>
              <b className="text-[1.2cqw] font-semibold">Report #4821 submitted</b>
              <span className="text-desk-3">$329.70 · waiting on Leo Park</span>
            </motion.div>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  )
}
