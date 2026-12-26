"""Shared token representation and linear-chain structured perceptron.

The alphabet is deliberately closed. Literal strings and concrete controls
are replaced by typed pointers. The policy learns which spans to copy and
which operation to attach to the grounded control.
"""

from collections import Counter

# The only free text labels are O (ignore), V (copy), and REFUSE
# (negative response to a local permission or consent question).
STATES = {
    "@field": ("O", "SET"),
    "@picker": ("O", "PICK"),
    "@button": ("O", "CLICK"),
    "@toggle": ("O", "ON", "OFF"),
    "@row": ("O", "CLICK", "OPEN"),
    "@area": ("O", "UP", "DOWN", "LEFT", "RIGHT"),
    "@quoted": ("V", "O"),
    "@word": ("V", "O"),
}
DENIALS = frozenset(["decline", "deny", "reject", "refuse", "disallow"])


def choices(token):
    if token in DENIALS:
        return ("REFUSE", "O", "V")
    return STATES.get(token, ("O", "V"))


def local(tokens, i):
    def at(j):
        return tokens[j] if 0 <= j < len(tokens) else "^" if j < 0 else "$"

    p2, p, t, n, n2 = (at(j) for j in range(i - 2, i + 3))
    return (
        "B",
        "u" + t,
        "l" + p,
        "r" + n,
        "ll" + p2,
        "rr" + n2,
        "w" + p + "/" + t,
        "x" + t + "/" + n,
        "s" + p + "/" + n,
        "a" + tokens[0],
        # A direction can be several words away from a referenced area.
        *(("direction" + at(1),) if t == "@area" else ()),
        "b" + tokens[-1],
    )


def path_features(tokens, tags):
    prev = "^"
    for i, (t, y) in enumerate(zip(tokens, tags)):
        for key in local(tokens, i):
            yield key, y
        yield ">" + prev, y
        yield "d" + prev + "/" + t, y
        prev = y
    yield "$", prev


def viterbi(weights, tokens):
    """Find the highest scoring sequence using Viterbi, constrained by role."""
    layer = {"^": (0, ())}
    quoted = "@quoted" in tokens
    for i, t in enumerate(tokens):
        features = local(tokens, i)
        new = {}
        for tag in choices(t):
            # Text next to a quoted literal cannot extend that literal.
            if quoted and t != "@quoted" and tag == "V":
                continue
            common = sum(weights.get((k, tag), 0) for k in features)

            edges = {
                prev: score
                + weights.get((">" + prev, tag), 0)
                + weights.get(("d" + prev + "/" + t, tag), 0)
                for prev, (score, _) in layer.items()
            }
            best = max(edges, key=edges.__getitem__)
            new[tag] = (common + edges[best], layer[best][1] + (tag,))
        layer = new
    end = max(layer, key=lambda y: layer[y][0] + weights.get(("$", y), 0))
    return layer[end][1]


def protected_span(tokens):
    """Resolve explicit value boundaries before tagging their contents."""
    if (
        not tokens
        or "@quoted" in tokens
        or tokens[0] in ("what", "how", "where", "when", "why", "who")
    ):
        return None
    fields = [i for i, t in enumerate(tokens) if t in {"@field", "@picker"}]
    if len(fields) != 1:
        return None
    i = fields[0]
    if i + 2 < len(tokens) and (
        tokens[i + 1] in (":", "=", "to", "as", "with", "using")
        or (i == 0 and tokens[1] == "is")
    ):
        return i + 2, len(tokens)
    if i + 3 < len(tokens) and tuple(tokens[i + 1 : i + 3]) in (
        ("should", "be"),
        ("field", "to"),
        ("value", "to"),
    ):
        return i + 3, len(tokens)
    if (
        i == len(tokens) - 1
        and i >= 3
        and tokens[0]
        in (
            "enter",
            "put",
            "type",
            "use",
            "assign",
            "write",
            "pick",
            "select",
            "choose",
            "add",
            "place",
            "input",
        )
    ):
        j = i - int(tokens[i - 1] == "the")
        if j >= 3 and tokens[j - 1] in (
            "for",
            "in",
            "as",
            "into",
            "under",
            "to",
            "from",
        ):
            return 1, j - 1
    return None


def decode(weights, tokens):
    """Treat a delimited value as one unit and restore its exact span."""
    span = protected_span(tokens)
    if span is None:
        return viterbi(weights, tokens)
    start, end = span
    shortened = [*tokens[:start], "@quoted", *tokens[end:]]
    tags = viterbi(weights, shortened)
    return tags[:start] + (tags[start],) * (end - start) + tags[start + 1 :]


class Trainer:
    def __init__(self):
        self.weights = Counter()
        self.area = Counter()
        self.last = Counter()
        self.step = 0
        self.updates = 0

    def feed(self, x, y):
        assert len(x) == len(y) and all(t in choices(k) for k, t in zip(x, y))
        self.step += 1
        pred = viterbi(self.weights, x)
        if pred == tuple(y):
            return
        self.updates += 1
        delta = Counter(path_features(x, y))
        delta.subtract(path_features(x, pred))
        for key, count in delta.items():
            if count:
                self.area[key] += (self.step - self.last[key]) * self.weights[key]
                self.weights[key] += count
                self.last[key] = self.step

    def averaged(self):
        # Store fixed-point scores. The whole decoder can use integer arithmetic.
        w = {}
        for k in self.weights:
            total = self.area[k] + (self.step + 1 - self.last[k]) * self.weights[k]
            val = round(2 * total / self.step)
            if val:
                w[k] = val
        return w
