"""Load the speech runtime only for a burst of speech, then reclaim it in full."""

import asyncio
import json
import sys


class Decoder:
    idle_seconds = 20

    def __init__(self, model, language):
        self.model, self.language = model, language
        self.process = None
        self.metal = False

    async def start(self):
        if self.process is None:
            self.process = await asyncio.create_subprocess_exec(
                sys.executable, "-m", "hush_voice.decoder", self.model, self.language or "",
                stdin=-1, stdout=-1,
            )
            self.metal = await self.receive()

    async def receive(self):
        line = await asyncio.wait_for(self.process.stdout.readline(), 60)
        if not line:
            raise RuntimeError("Speech decoder stopped. Check the cached model.")
        return json.loads(line)

    async def decode(self, audio):
        await self.start()
        pipe = self.process.stdin
        pipe.write(f"{audio.nbytes}\n".encode())
        pipe.write(audio.tobytes())
        await pipe.drain()
        return await self.receive()

    async def close(self):
        if self.process is not None:
            self.process.stdin.close()
            try:
                await asyncio.wait_for(self.process.wait(), 1)
            except TimeoutError:
                if self.process.returncode is None:
                    self.process.kill()
                await self.process.wait()
            self.process = None
            self.metal = False


def main():
    import numpy as np
    from .speech import Speech

    speech = Speech(sys.argv[1], sys.argv[2] or None)
    speech.prepare_input()
    print(json.dumps(speech.metal), flush=True)
    source = sys.stdin.buffer
    while line := source.readline():
        size = int(line)
        data = source.read(size)
        if len(data) != size:
            break
        text = speech.transcribe(np.frombuffer(data, dtype=np.float32))
        print(json.dumps(text), flush=True)


if __name__ == "__main__":
    main()
