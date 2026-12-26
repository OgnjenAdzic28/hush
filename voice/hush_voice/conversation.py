"""Resolve spoken controls and corrections locally, before planning anything."""

import re
import time
from dataclasses import dataclass

from .dialogue import new_request, question
from .edits import spoken_edit

ACTIVE = {"working", "queued", "review", "paused"}
ORDINALS = ["first", "second", "third", "fourth"]
CORRECTION = re.compile(
    r"^(?:actually|instead|(?:(?:no|sorry|wait)[, .]+)?I meant)[, .]+(.+)$", re.I,
)


def clean_command(text):
    clean = re.sub(r"^(?:hey[, ]+)?(?:(?:can|could|would) you |please )", "", text.strip(), flags=re.I)
    clean = re.sub(r"[, ]+please$", "", clean.rstrip(".!? "), flags=re.I)
    return re.sub(
        r"^(?:actually|no)[, .]+(?=(?:pause|stop|cancel|resume|wait|change task|approve)\b)",
        "", clean, flags=re.I,
    )


def version(job):
    return job.revision, len(job.steps), job.approved, job.dispatching


@dataclass(frozen=True)
class Answer:
    question: str


class FollowUps:
    def __init__(self):
        self.pending = None

    def resolve(self, text, jobs, conversation, numbers):
        """Return a command, or an Answer for a read-only conversational turn."""
        pending, self.pending = self.pending, None
        # Repair a number in its own clause. Keep the original boundaries
        # for the board, including a first edit that may already be running.
        parts = re.split(r"(\s+and also\s+)", text, flags=re.I)
        text = "".join(spoken_edit(part) if i % 2 == 0 else part for i, part in enumerate(parts))
        clean = clean_command(text)
        choice = re.fullmatch(r"(?:the )?task[ ,.]+(\w+)", clean, re.I)
        answer = clean.casefold() in ("my question", "the question", "the answer")
        if pending and (choice or answer):
            started, versions, correction, previous = pending
            if time.monotonic() - started > 30:
                raise ValueError("Repeat the correction with its task number.")
            if answer:
                if not previous or previous not in jobs:
                    raise ValueError("Which task? Repeat the correction with its number.")
                return Answer("I meant " + correction)
            value = choice[1].lower()
            number = int(value) if value.isdecimal() else numbers.get(value)
            job = jobs.get(number)
            if (not job or job.state not in ACTIVE
                    or job.withdrawn or versions.get(number) != version(job)):
                raise ValueError("Repeat the correction with its task number.")
            return f"change task {number}, {correction}"

        if choice or (pending and re.match(r"^task\b", clean, re.I)):
            raise ValueError("Say the task number together with the change.")

        reviews = [j for j in jobs.values() if j.state == "review" and not j.withdrawn]
        if reviews and re.fullmatch(
            r"(?:yes|yeah|yep|sure|ok|okay|approve|confirm|do it|go ahead|go for it)"
            r"(?: (?:it|that|do it|go ahead))?", clean.replace(",", ""), re.I,
        ):
            # Anyone in the room can say yes. The screen needs a click.
            raise ValueError("Click Do it to go ahead, or say no.")
        if len(reviews) == 1 and re.fullmatch(r"(?:no|nope|don.t|skip it|no thanks|don.t do (?:it|that))",
                                              clean, re.I):
            return f"stop task {reviews[0].id}"

        ordinal = re.fullmatch(
            r"(stop|cancel|pause|resume|change) (?:the )?(first|second|third|fourth) (?:task|one)(.*)",
            clean, re.I,
        )
        if ordinal:
            return f"{ordinal[1]} task {ORDINALS.index(ordinal[2].lower()) + 1}{ordinal[3]}"
        control = re.fullmatch(
            r"(hold on|wait|pause|stop|cancel|never mind|nevermind|resume|continue|go on|keep going)"
            r"(?: (?:it|that|this|that one|this one|for a (?:sec|second)))?", clean, re.I,
        )
        correction = CORRECTION.fullmatch(clean)
        if not control and not correction:
            if re.match(r"^(pause|stop|cancel|resume|change|approve) (task |all$|everything$|[0-9])", clean, re.I):
                return clean
            # Only a question Hush just asked takes a short answer. Older ones were passed over.
            last = next((j for j in reversed(jobs.values()) if not j.withdrawn), None)
            if (last and last.state == "paused" and last.asked and not reviews
                    and time.monotonic() - last.asked <= 30 and not new_request(clean)):
                return f"change task {last.id}, {text}"
            return text

        visible = [j for j in jobs.values() if not j.withdrawn]
        candidates = [j for j in visible if j.state in ACTIVE]
        if correction:
            body = correction[1]
            previous = None
            if conversation:
                # Polite edits and short alternatives often sound like questions.
                alternative = re.match(
                    r"^(?:(?:can|could|would|will) you )?(?:please )?"
                    r"(?:do (?:it|that|this)\b|(?:what|how) about\b)", body, re.I,
                )
                if (not candidates or not alternative) and question(body):
                    return Answer(text)
                if visible and visible[-1].conversational and visible[-1].state == "done":
                    previous = visible[-1].id
                    # A paused read from before a sustained conversation should
                    # not compete with the latest answer. Never resume it implicitly.
                    prior = visible[-2] if len(visible) > 1 else None
                    if (prior and prior.conversational and prior.state == "done"
                            and not alternative and all(
                                j.state == "paused" and not j.acted and not j.pending
                                and not j.dispatching and not j.approved for j in candidates
                            )):
                        return Answer(text)
                    if not candidates:
                        return Answer(text)
            if len(candidates) > 1 or previous:
                versions = {j.id: version(j) for j in candidates}
                self.pending = time.monotonic(), versions, body, previous
                choices = ", ".join(f"task {number}" for number in versions)
                if previous:
                    choices += " or ‘my question’"
                raise ValueError(f"Which task? Say {choices}.")
            action = "change"
        elif control[1].lower() in ("hold on", "wait", "pause"):
            action = "pause"
            candidates = [j for j in candidates if j.state != "paused"]
        elif control[1].lower() in ("resume", "continue", "go on", "keep going"):
            action = "resume"
            candidates = [j for j in candidates if j.state == "paused"]
        else:
            action = "stop"
        if len(candidates) != 1:
            raise ValueError("Which task? Say a task number.")
        target = candidates[0].id
        if correction:
            return f"change task {target}, {body}"
        return f"{action} task {target}"
