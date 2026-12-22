import asyncio
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

from hush_voice.agents import Agent
from hush_voice.board import Board
from hush_voice.driver import Runner

# A real pipe peer exercises process lifetime and message ordering, without
# starting the installed CLI or using credentials.
SERVER = """
import json, os, sys
from pathlib import Path
log = Path(sys.argv[1])

def send(**data):
    print(json.dumps(data), flush=True)

thread = 0
for line in sys.stdin:
    msg = json.loads(line)
    method, p = msg['method'], msg.get('params', {})
    with log.open('a') as f:
        print(json.dumps([os.getpid(), method, p]), file=f)
    if 'id' not in msg:
        continue
    result = {}
    if method == 'config/read':
        result = dict(config=dict(features=dict.fromkeys(['apps','hooks','memories','plugins','shell_tool'], False)))
    if method == 'thread/start':
        thread += 1
        result = dict(model=p['model'], modelProvider='openai', approvalPolicy=p['approvalPolicy'],
                      sandbox={'type':'readOnly'}, thread=dict(id=str(thread), ephemeral=p['ephemeral']))
    if method == 'turn/start':
        prompt = p['input'][0]['text']
        if 'disconnect' in prompt:
            sys.exit(0)
        if 'wait forever' in prompt:
            continue
        if 'tool call' in prompt:
            send(method='item/tool/call',id=123,params={})
            continue
        turn = dict(id='turn',status='failed' if 'fail turn' in prompt else 'completed')
        for current, ident in [('other','turn'),(str(thread),'wrong'),(str(thread),'turn')]:
            send(method='item/completed', params=dict(threadId=current, turnId=ident,
                item=dict(type='agentMessage',text=json.dumps({'reply':current+ident}))))
            send(method='turn/completed', params=dict(threadId=current,turn=dict(turn,id=ident)))
        result = {'turn':turn}
    send(id=msg['id'], result=result)
"""


class Transport(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        path = self.enterContext(tempfile.TemporaryDirectory())
        self.log = Path(path) / "calls"
        self.enterContext(patch("hush_voice.codex.COMMAND", [sys.executable, "-c", SERVER, str(self.log)]))
        self.agent = Agent("codex", "one")
        self.addAsyncCleanup(self.agent.close)

    def calls(self, method):
        if not self.log.exists():
            return []
        return [(pid, data) for pid, name, data in
                map(json.loads, self.log.read_text().splitlines()) if name == method]

    async def ask(self, text):
        return await asyncio.wait_for(self.agent.answer({"question": text, "history": [], "window": ""}), 4)

    async def test_reuse_transport_not_thread_and_release_on_idle(self):
        self.agent.codex.idle_seconds = 0.2
        board = Board(Runner(["Notes"], self.agent.plan, conversation=self.agent.answer), lambda _: None)
        self.addAsyncCleanup(board.close)
        board.finish_speech("Status")
        self.assertFalse(self.log.exists())
        self.assertEqual(await self.ask("First"), {"reply": "1turn"})
        self.agent.model = "two"
        self.assertEqual(await self.ask("Second"), {"reply": "2turn"})
        first, second = self.calls("thread/start")
        self.assertEqual(first[0], second[0])
        self.assertEqual([first[1]["model"], second[1]["model"]], ["one", "two"])
        self.assertEqual(first[1]["sandbox"], "read-only")
        self.assertEqual(first[1]["environments"], [])
        self.assertEqual(len(self.calls("thread/unsubscribe")), 1)
        proc = self.agent.codex.idle.process
        await asyncio.wait_for(proc.wait(), 3)
        self.assertIsNone(self.agent.codex.idle)
        self.assertEqual(len(self.calls("turn/start")), 2)

    async def test_no_automatic_resubmit_or_reuse_after_failure(self):
        for error in ("fail turn", "disconnect", "tool call"):
            with self.assertRaises(ValueError):
                await self.ask(error)
            self.assertIsNone(self.agent.codex.idle)
        self.assertEqual(await self.ask("New request"), {"reply": "1turn"})
        self.assertEqual(len(self.calls("turn/start")), 4)

    async def test_cancelling_one_job_does_not_abort_another(self):
        waiting = asyncio.create_task(self.ask("wait forever"))
        async with asyncio.timeout(2):
            while not self.calls("turn/start"):
                await asyncio.sleep(0.01)  # Wait for the peer to receive the first job.
        self.assertEqual(await self.ask("Independent"), {"reply": "1turn"})
        waiting.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await waiting
        self.assertEqual(await self.ask("Again"), {"reply": "2turn"})
        a, b, c = self.calls("turn/start")
        self.assertNotEqual(a[0], b[0])
        self.assertEqual(b[0], c[0])

    async def test_continuity_is_bounded_by_context_and_model(self):
        history = []

        async def speak(question, window):
            data = dict(question=question, window=window, history=history[-4:])
            result = await self.agent.answer(data)
            history.append({"question": question, "answer": result["reply"]})
            return result["reply"]

        for i in range(5):
            self.assertEqual(await speak(str(i), "first"), "1turn")
        self.assertEqual(await speak("More", "first"), "2turn")
        self.assertEqual(await speak("More", "changed"), "3turn")
        self.agent.model = "two"
        self.assertEqual(await speak("More", "changed"), "4turn")
        history.clear()
        self.assertEqual(await speak("New topic", "changed"), "5turn")
        history[-1]["answer"] = "A different reply"
        self.assertEqual(await speak("Follow up", "changed"), "6turn")
        self.assertEqual(len(self.calls("initialize")), 1)

    async def test_refuse_enabled_integrations_before_prompt(self):
        features = dict.fromkeys(["apps", "hooks", "memories", "plugins", "shell_tool"], False)
        config = dict(features=features, mcp_servers={"extra": {"enabled": True}})
        with patch("hush_voice.codex.Connection.rpc", return_value={"config": config}) as rpc:
            with self.assertRaisesRegex(ValueError, "tools"):
                await self.ask("Keep this private")
            self.assertEqual([c.args[0] for c in rpc.await_args_list], ["initialize", "config/read"])
            self.assertIsNone(self.agent.codex.idle)

    async def test_plan_does_not_share_an_answer_thread(self):
        await self.ask("When is lunch?")
        await self.agent.send("plan", "Read my notes")
        self.assertEqual(len(self.calls("thread/start")), 2)
        self.assertEqual(len(self.calls("thread/unsubscribe")), 2)
