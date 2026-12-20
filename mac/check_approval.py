"""Extend the follow-up checks with approved single writes and changed targets."""

from check_followups import check, rename, form


def pair(before, after):
    return [(None, before), ('set t1 "Hello"', after)]


end = 't1 field "Subject" = "Hello"'
start = end.replace("Hello", "Old")
task = "Change the subject line to Hello"
duplicate = '\nt2 field "Subject"'
buttons = form.replace("Save", "Save changes")
email = 't1 field "Email address" = "Hello"\nt2 field "Email confirmation"'
cases = [
    (task, pair(start, end), "done"),
    (task, [('set t1 "Hello"', end)], "done"),
    ("Set the greeting to Hello", pair("t1 field", 't1 field = "Hello"'), "done"),
    ("Change my headline to Hello", pair(start, end), "done"),
    ("Change my headline to Hello then submit", pair(start, end), "ask"),
    ("Click Save and change my headline to Hello", pair(start, end), "ask"),
    (task, pair(start, end.replace("Subject", "Other")), "ask"),
    (task, pair(start, end.replace("field", "textarea")), "ask"),
    (task, pair(start, end.replace("Hello", "Hello there")), "ask"),
    (task, pair(start + duplicate, end + duplicate), "ask"),
    ("Change the email to Hello", pair(email.replace("Hello", "Old"), email), "ask"),
    ("Change Name to Ada and save", [(rename[0], buttons), ("click b1", form)], "done"),
    (
        "Change Name to Ada and save",
        [(rename[0], buttons + "\nb2 button Save as"), ("click b1", form)],
        "ask",
    ),
]
hits = sum(check(*case) for case in cases)
print(hits, "of", len(cases))
if hits != len(cases):
    raise SystemExit(1)

# Approval of a navigation click does not replace approval of the write.
opened = [(None, 'b7 button "Profile"'), ("click b7", start)]
focused = [(None, start), ("click t1", start)]
written = ('set t1 "Hello"', end)
send = form.replace("Save", '"Send"')
edited = [(rename[0], send)]
sent = edited + [("click b1", send)]
send_task = "Set Name to Ada and send it"
additional = [
    ("Change my headline to Hello", opened + [written], "done"),
    ("Change my headline to Hello", focused + [written], "done"),
    ("Change my headline to Hello and save", focused + [written], "ask"),
    ("Open Security and change Subject to Hello", opened + [written], "ask"),
    (send_task, edited, "step"),
    (send_task, sent, "done"),
    (send_task, edited + [("click b2", send)], "ask"),
    (send_task, [rename, ("click b1", form)], "ask"),
    (send_task, edited + [("click b1", send.replace("Ada", "Jane"))], "ask"),
    ("Set Name to Ada and press the Send button", sent, "done"),
    ("Set Name to Ada and send it and click Save", sent, "ask"),
]
passed = sum(check(*case) for case in additional)
print(hits + passed, "of", len(cases) + len(additional))
if passed != len(additional):
    raise SystemExit(1)
