"""Keep spoken answers separate from desktop plans."""

import re


COMMAND = re.compile(
    r"(?:open|click|press|select|send|save|run|set|type|edit|delete|change|move|"
    r"paste|scroll|hover|fill|submit|pause|resume|stop|approve|cancel|find|add|create|"
    r"forward|archive|reply|search|do (?:a|the) (?:search|lookup)|compose (?:an? )?email|"
    r"rewrite (?:the|my) (?:title|subject|field))\b", re.I,
)


def polite(text):
    return re.sub(
        r"^(?:(?:and|so|okay|ok|hey|please|well|actually|wait|by the way)[, .]+)*"
        r"(?:(?:can|could|would|will) you (?:please )?)?", "", text, flags=re.I,
    )


def new_request(text):
    """A complete request, as opposed to an answer such as "the April file"."""
    return bool(question(text) or re.match(
        COMMAND.pattern + r"|(?:launch|go to|pull up|bring up|switch to|head over to|let me see|"
        r"read|check|write|show|update|rename|remove|close|start|play|"
        r"make|turn|draft|also|status|list|new topic)\b", polite(text), re.I))


def question(goal):
    # A question mark alone also occurs on polite desktop commands.
    text = polite(goal)
    if COMMAND.match(text):
        return False
    if re.match(
        r"(?:put|turn|condense|convert) .+? (?:in|into) (?:a |an |one |two |short |brief |single )*"
        r"(?:words|sentences?|paragraphs?|summary|message|bullets?|bullet points?|reply)\b",
        text, re.I,
    ):
        return True
    return bool(re.search(
        r"(?:^|[.,?!] +)(?:who|whose|when|which|where|why|what|how|is|are|do|does|did|"
        r"should|can I|could I|tell me|explain|summari[sz]e|give me|rephrase|rewrite|draft|compose|"
        r"turn (?:that|this|it) into)\b|\b(?:ask|tell|show) me (?:what|when|who|how|where)\b",
        text, re.I,
    ))


def window_text(outline):
    rows = []
    for line in outline.splitlines():
        if line.startswith("#"):
            continue
        value = re.sub(r"^\s*[a-z]\d+ \w+ ", "", line).strip()
        field = re.fullmatch(r'"(.*?)" = "(.*)"', value)
        if field:
            label, content = field.groups()
            value = label if label == content else f"{label}: {content}"
        if value:
            rows.append(value.strip('"'))
    return "\n".join(rows)[:3600]


def likely_wording(question, window):
    """Match a misheard word only beside an exact neighbor in the current window."""
    def pairs(text):
        words = re.findall(r"[^\W\d_]+", text.casefold())
        return list(zip(words, words[1:]))

    def one_letter_apart(a, b):
        short, long = sorted((a, b), key=len)
        return (len(long) == len(short) + 1 and long[0] == short[0]
                and any(long[:i] + long[i + 1:] == short for i in range(1, len(long))))

    visible = {p for row in window.splitlines() for p in pairs(row)}
    wording = question
    for left, right in pairs(question):
        if len(left) < 3 or not 4 <= len(right) <= 30 or (left, right) in visible:
            continue
        matches = [b for a, b in visible if a == left and one_letter_apart(right, b)]
        if len(matches) == 1:
            wording = re.sub(r"\b" + re.escape(left + " " + right) + r"\b",
                             left + " " + matches[0], wording, flags=re.I)
    return wording


def request(question, window, history):
    # Respect explicit topic changes without erasing the job log.
    reset = r"^(?:ok(?:ay)?[, ]+)?(?:forget (?:that|the|my|our)|new topic|changing subjects|unrelated question)\b"
    start = 0
    for index, turn in enumerate([*history, {"question": question}]):
        if re.match(reset, turn["question"], re.I):
            start = index
    history = history[start:]
    return dict(window=window, history=history, question=likely_wording(question, window))
