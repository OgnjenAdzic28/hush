"""Typed task families for new scratch documents and editable views."""

import json
from guest import Blocked
from reading import title, menus
from control import Control


class Agent(Control):
    def new_document(self, kind):
        if kind == "newNote":
            self.command("File", "New Note")
        elif title(self.screen) == "Open" or not any(
            n.role == "textarea" and n.value == "" for n in self.nodes
        ):
            self.enter()
        doc = self.one({"textarea"})
        if doc.value != "":
            raise Blocked("missing blank document")
        return doc

    def document(self, entry, values):
        doc = self.new_document(entry)
        for value in values:
            self.act("set " + doc.ref + " " + json.dumps(value))
            doc = self.one({"textarea"})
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
