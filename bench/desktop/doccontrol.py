"""Typed task families for new scratch documents and editable views."""

import json
import re
from guest import Blocked
from reading import title, menus
from control import Control


class Agent(Control):
    def editor(self):
        areas = [n for n in self.nodes if n.role == "textarea"]
        if len(areas) == 1:
            return self.one({"textarea"})
        # A blank, untitled document can also have a description or notes.
        # Require an explicit focus on a single editor and unchanged blank peers.
        focus = re.search(r"^# menus: .* · focus ([a-z]\d+)$", self.screen, re.M)
        if (
            focus
            and title(self.screen) == "Untitled"
            and all(n.ref == focus[1] or n.value == "" for n in areas)
        ):
            active = [n for n in areas if n.ref == focus[1] and n.enabled]
            if len(active) == 1 and re.search(
                r"\b(?:body|content|document|draft|editor|source|text)\b", active[0].name, re.I
            ):
                return active[0]
        raise Blocked("ambiguous editor")

    def new_document(self, kind):
        if kind == "newNote":
            self.command("File", "New Note")
        elif title(self.screen) == "Open" or not any(
            n.role == "textarea" and n.value == "" for n in self.nodes
        ):
            self.enter()
        doc = self.editor()
        if doc.value != "":
            raise Blocked("missing blank document")
        return doc

    def document(self, entry, values):
        doc = self.new_document(entry)
        for value in values:
            self.act("set " + doc.ref + " " + json.dumps(value))
            before = doc
            doc = self.editor()
            if doc.name != before.name:
                raise Blocked("editor changed")
            if doc.value != value.replace("\n", r"\n"):
                raise Blocked("unverified document value")

    def settings(self):
        if title(self.screen) == "Open" and self.button("Cancel"):
            self.act("click " + self.button("Cancel").ref, refresh=False)
        options = [
            (group, item)
            for group, item in menus(self.do("observe", "--menus"))
            if item in {"Settings…", "Preferences…", "Settings...", "Preferences..."}
        ]
        if len(options) != 1:
            raise Blocked("settings missing")
        group, item = options[0]
        if not group.isalpha():
            raise Blocked("unexpected menu")
        self.act("menu " + group + " > " + item)

    def track(self, name):
        def tracks():
            return sum(
                n.name in {"Mono Track", "Audio 1", "Audio Track"}
                and n.role in {"row", "group", "item", "text", "button"}
                for n in self.nodes
            )

        count = tracks()
        self.command("Tracks", "Add New > " + name)
        if tracks() != count + 1:
            raise Blocked("new track not verified")
        undo = [
            item
            for group, item in menus(self.do("observe", "--menus"))
            if group == "Edit" and item.startswith("Undo") and "Track" in item
        ]
        if len(undo) != 1:
            raise Blocked("no track-specific undo")
        self.act("menu Edit > " + undo[0])
        if tracks() != count:
            raise Blocked("track count not restored")

    def execute(self, task):
        if task["kind"] in {"document", "track"} or task.get("entry") == "settings":
            self.look()
            if task["kind"] == "document":
                self.document(task["entry"], task["drafts"])
            elif task["kind"] == "track":
                self.track(task["target"])
            else:
                self.settings()
                self.visit(task["choices"], task["count"])
        else:
            super().execute(task)
