"""Training sentences for a single action on a named control."""

# $A is the kind of control in this world, $V the user's literal.
FRAMES = {
    ("field", "SET"): [
        "set $A to $V",
        "set $A = $V",
        "$A to $V",
        "$A : $V",
        "$A = $V",
        "set $A as $V",
        "$A should be $V",
        "edit $A to $V",
        "make $A $V",
        "enter $V into $A",
        "fill $A with $V",
        "write $V to $A",
        "put $V in $A",
        "use $V for $A",
        "change $A to $V",
        "update $A to $V",
        "set $A field to $V",
        "replace $A with $V",
        "type $V in $A",
        "set $A $V",
        "type $V into $A",
        "fill in $A with $V",
        "enter $V in $A",
        "set $A value to $V",
        "write $V in $A",
        "fill $A : $V",
        "put $V into $A",
    ],
    ("picker", "PICK"): [
        "choose $V from $A",
        "select $V for $A",
        "pick $V in $A",
        "choose $A $V",
        "select $A as $V",
        "pick $V from $A",
        "$A : $V",
        "$A = $V",
        "$A to $V",
        "set $A to $V",
        "change $A to $V",
        "choose $V in $A",
        "select $V from $A",
        "choose $V for $A",
        "set $A as $V",
        "pick $A $V",
    ],
    ("button", "CLICK"): [
        "$A",
        "press $A",
        "tap $A",
        "select $A",
        "click $A",
        "click on $A",
        "choose $A",
        "hit $A",
        "go to $A",
        "use $A",
        "open $A",
        "activate $A",
        "click $A button",
        "press $A button",
        "switch to $A",
        "click $A once",
        "press $A once",
        "select $A tab",
        "use $A button",
        "click button $A",
    ],
    ("toggle", "ON"): [
        "enable $A",
        "check $A",
        "tick $A",
        "select $A",
        "turn on $A",
        "turn $A on",
        "set $A to on",
        "$A on",
        "$A checked",
        "switch on $A",
        "switch $A on",
        "mark $A",
        "set $A to true",
    ],
    ("toggle", "OFF"): [
        "disable $A",
        "uncheck $A",
        "untick $A",
        "deselect $A",
        "turn off $A",
        "turn $A off",
        "set $A to off",
        "$A off",
        "$A unchecked",
        "switch off $A",
        "switch $A off",
        "clear $A",
        "set $A to false",
    ],
    ("row", "CLICK"): ["click $A", "select $A", "choose $A", "click on $A", "pick $A"],
    ("row", "OPEN"): ["open $A", "double click $A", "double-click $A"],
}
# Compose families of utterances instead of enumerating any app's labels.
for role, op in (("field", "SET"), ("picker", "PICK")):
    act = FRAMES[role, op]
    for verb in (
        "write",
        "enter",
        "use",
        "put",
        "assign",
        "add",
        "select",
        "place",
        "input",
        "type",
    ):
        act += [
            f"{verb} $V {prep} $A"
            for prep in ("for", "in", "as", "into", "as the new", "under", "to")
        ]
        act += [f"$A {verb} $V", f"{verb} $A : $V", f"for $A {verb} $V"]
    for verb in ("fill", "set", "populate", "replace", "change", "update", "edit"):
        act += [f"{verb} $A {prep} $V" for prep in ("with", "to", "as", "using")]
    act += ["$A should read $V", "$A is $V", "$A $V", "for $A : $V", "with $A $V"]
for verb in (
    "mark",
    "choose",
    "click",
    "select",
    "use",
    "pick",
    "check",
    "enable",
    "tick",
):
    FRAMES["toggle", "ON"].extend(
        [verb + " $A", verb + " $A option", verb + " $A @word"]
    )
FRAMES["toggle", "OFF"] += [
    "keep $A unchecked",
    "leave $A unchecked",
    "leave $A off",
    "keep $A off",
    "leave $A unticked",
    "keep $A unticked",
    "deselect $A option",
]
for verb in ("press", "use", "hit", "click", "select", "choose"):
    for end in (
        "to finish",
        "at the end",
        "when complete",
        "when ready",
        "next",
        "button once",
        "to proceed",
        "button below",
    ):
        FRAMES["button", "CLICK"].append(verb + " $A " + end)
for direction in ("up", "down", "left", "right"):
    FRAMES["area", direction.upper()] = [
        f"scroll $A {direction}",
        f"scroll {direction} in $A",
        f"scroll {direction} on $A",
        f"scroll {direction} through $A",
        f"move {direction} inside $A",
        f"page {direction} in $A",
        f"scroll $A to the {direction}",
    ]
# Positive intent can be expressed without an imperative verb.
for kind in (("field", "SET"), ("picker", "PICK")):
    for speaker in ("i", "we"):
        for intent in ("need", "want", "prefer", "require"):
            phrase = f"{speaker} {intent}"
            FRAMES[kind] += [
                f"{phrase} $A set to $V",
                f"{phrase} $V as the $A",
                f"for $A {phrase} $V",
            ]
    for noun in ("content", "contents", "selection", "value", "text", "option"):
        FRAMES[kind].append(f"set the {noun} of $A to $V")
    for adverb in ("please", "kindly"):
        FRAMES[kind].append(f"for $A {adverb} use $V")
    for verb in ("belongs", "goes"):
        FRAMES[kind].append(f"$V {verb} in $A")

NEGATIVES = [
    "do not press $A",
    "never click $A",
    "must not use $A",
    "do not change $A",
    "look at $A",
    "is $A visible",
    "find $A",
    "inspect $A",
    "read $A",
    "where is $A",
    "when $A is ready",
    "review $A",
    "show $A",
    "leave $A alone",
    "verify $A",
    "wait for $A",
    "what is $A",
    "is $A $V",
    "avoid $A",
    "describe $A",
    "does $A contain $V",
]
DECLINE = [
    "decline",
    "deny access",
    "refuse the request",
    "decline this permission",
    "reject the request",
    "disallow access",
    "deny this request",
    "decline this request for @word access",
    "deny the permission request",
    "reject optional tracking",
    "refuse tracking",
    "deny permission",
]


def examples():
    for (role, action), frames in FRAMES.items():
        for template in frames:
            yield role, action, template
    for role in ("field", "picker", "button", "toggle", "row", "area"):
        for template in NEGATIVES:
            yield role, "O", template
    for template in DECLINE:
        yield None, "REFUSE", template


# Extra context is frequent around exactly quoted values. Both orders
# are possible, and a question may also mention a value without requesting it.
def context_examples(rng):
    def sample_noise():
        return ["@word"] * rng.randrange(4)

    for role, verb in (("field", "SET"), ("picker", "PICK")):
        for swap in (True, False):
            before = sample_noise()
            between = sample_noise()
            after = sample_noise()
            words = before + ["@" + role] + between + ["@quoted"] + after
            tags = (
                ["O"] * len(before)
                + [verb]
                + ["O"] * len(between)
                + ["V"]
                + ["O"] * len(after)
            )
            if swap:
                words.reverse()
                tags.reverse()
            yield words, tags


def sample(rng, pattern):
    role, action, template = pattern
    literal = rng.choice(
        [
            ["@quoted"],
            ["@word"],
            ["@word", "@word"],
            ["@word", "@word", "@word"],
            ["@word", "of", "@word"],
        ]
    )
    words, tags = [], []
    for t in template.split():
        if t == "$A":
            if rng.random() < 0.4 and words:
                words.append("the")
                tags.append("O")
            words.append("@" + role)
            tags.append(action)
        elif t == "$V":
            words.extend(literal)
            tags.extend(["V" if action != "O" else "O"] * len(literal))
        else:
            tags.append("REFUSE" if not words and action == "REFUSE" else "O")
            words.append(t)
    return words, tags
