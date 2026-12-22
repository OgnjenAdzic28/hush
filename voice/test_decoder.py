import asyncio
import unittest
from unittest.mock import AsyncMock, Mock, patch

import numpy as np

from hush_voice.decoder import Decoder
from hush_voice.speech import BLOCK, Stream


class Listening(unittest.IsolatedAsyncioTestCase):
    async def test_start_on_speech_only_then_reclaim_and_restart(self):
        started, closed, result = asyncio.Event(), asyncio.Event(), asyncio.Queue()
        decoder = Decoder("base.en", None)
        decoder.idle_seconds = 0.05

        async def start():
            if decoder.process is None:
                decoder.process = object()
                started.set()

        async def close():
            decoder.process = None
            closed.set()

        decoder.start, decoder.close = start, close
        decoder.decode = AsyncMock(return_value="Check Notes")
        stream = Stream(decoder, result.put_nowait, lambda event: None)
        worker = asyncio.create_task(stream.run())
        quiet = np.zeros(BLOCK, dtype=np.float32)
        loud = np.full(BLOCK, 0.1, dtype=np.float32)
        try:
            for block in [quiet] * 500 + [loud] * 3 + [quiet] * 30:
                stream.push(block)
            await asyncio.sleep(0)
            self.assertFalse(started.is_set())
            for _ in range(2):
                started.clear()
                closed.clear()
                for block in [loud] * 4:
                    stream.push(block)
                await asyncio.wait_for(started.wait(), 2)
                self.assertTrue(result.empty())
                for block in [quiet] * 20:
                    stream.push(block)
                self.assertEqual(await asyncio.wait_for(result.get(), 2), "Check Notes")
                await asyncio.wait_for(closed.wait(), 2)
                self.assertIsNone(decoder.process)
        finally:
            worker.cancel()
            await asyncio.gather(worker, return_exceptions=True)

    async def test_failed_start_closes_worker(self):
        decoder = Decoder("missing", None)
        child = AsyncMock()
        child.stdin = Mock()
        child.stdout.readline.return_value = b""
        stream = Stream(decoder, self.fail, self.fail)
        for _ in range(4):
            stream.push(np.full(BLOCK, 0.1, dtype=np.float32))
        with patch("asyncio.create_subprocess_exec", return_value=child):
            with self.assertRaisesRegex(RuntimeError, "decoder stopped"):
                await stream.run()
        child.wait.assert_awaited_once()
        self.assertIsNone(decoder.process)
