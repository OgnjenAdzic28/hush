import argparse
import asyncio
import functools
import json
import sys

from .board import Board
from .agents import ADAPTERS, Agent, Host
from .driver import Runner, propose


def safe(text):
    return "".join(c if c.isprintable() else repr(c)[1:-1] for c in text)


def addressed(text, wake):
    if not wake:
        return text
    words = wake.casefold().split()
    parts = text.split(None, len(words))
    if not words or len(parts) < len(words):
        return None
    for spoken, expected in zip(parts, words):
        if spoken.rstrip(".,:!?").casefold() != expected:
            return None
    return parts[-1] if len(parts) > len(words) else ""


def display(event):
    if "partial" in event:
        return
    if "jobs" in event:
        for row in event["jobs"]:
            print(
                safe(f"#{row['id']} {row['state']}  {row['goal'][:72]}  {row['note']}"),
                flush=True,
            )
    else:
        print(event, flush=True)


def options():
    parser = argparse.ArgumentParser(prog="hush-voice")
    parser.add_argument(
        "--allow", action="append", default=[], help="One permitted app per flag"
    )
    parser.add_argument("--workers", type=int, default=3)
    harness = parser.add_mutually_exclusive_group()
    harness.add_argument("--agent", choices=["codex", *ADAPTERS, "auto", "host"])
    parser.add_argument("--agent-model", help="Override the selected CLI model for plans and replies")
    harness.add_argument(
        "--planner", help="Trusted executable reading stdin and returning JSON"
    )
    parser.add_argument(
        "--instant", action="store_true", help="Experimental exact local reads only"
    )
    parser.add_argument("--conversation", metavar="PATH",
                        help="Trusted answer executable for spoken questions")
    parser.add_argument("--context", action="store_true",
                        help="Read the sole allowed app before planning each request")
    parser.add_argument("--automatic", action="store_true",
                        help="Open named apps and start routine actions during speech")
    parser.add_argument("--edits", action="store_true",
                        help="Make a named change with a stated value without review")
    parser.add_argument("--buttons", action="store_true",
                        help="Propose exact single-app button clicks locally, with review")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--activity", action="store_true",
                        help="Include speech start and stop events in JSON dictation")
    audio = parser.add_mutually_exclusive_group()
    audio.add_argument("--listen", action="store_true")
    audio.add_argument("--wav")
    audio.add_argument(
        "--download", action="store_true", help="Cache the chosen speech model and exit"
    )
    parser.add_argument("--model", default="base.en")
    parser.add_argument("--language")
    parser.add_argument("--floor", type=float, default=0.009)
    parser.add_argument(
        "--wake", default="", help="Required spoken prefix, such as Hush Voice"
    )
    parser.add_argument("--dictate", action="store_true", help="Only print transcripts")
    return parser


async def serve(args):

    def emit(record):
        if args.automatic and not args.dictate:
            if "error" in record:
                board.withdraw()
            if record.get("transcript") == "":
                board.withdraw(final=True)
        if args.automatic and not args.dictate and record.get("partial"):
            board.partial(addressed(record["partial"], args.wake) or "")
        if record.get("partial") and addressed(record["partial"], args.wake) is None:
            return
        if args.json:
            print(json.dumps(record), flush=True)
        else:
            display(record)

    host = Host(emit) if args.agent == "host" else None
    if host and (not args.json or args.wav):
        raise ValueError("Use --agent host with interactive --json")
    if args.agent_model is not None and (not args.agent or host or not args.agent_model.strip()):
        raise ValueError("Choose a CLI agent and a nonempty model name")
    planner = functools.partial(propose, [args.planner]) if args.planner else None
    conversation = args.conversation
    if args.agent:
        agent = Agent(args.agent, args.agent_model, host)
        planner = agent.plan
        conversation = conversation or agent.answer

    if args.listen or args.download or args.wav:
        from .speech import Speech, listen, read_audio

        if args.listen:
            from .decoder import Decoder

            speech = Decoder(args.model, args.language)
        else:
            speech = await asyncio.to_thread(
                Speech, args.model, args.language, download=args.download
            )
        if args.download:
            emit({"cached": args.model})
            return
    if not args.allow and not args.dictate:
        raise ValueError("Choose --allow APP or --dictate")
    runner = Runner(args.allow, planner, instant=args.instant,
                    buttons=args.buttons, context=args.context, conversation=conversation,
                    edits=args.edits, automatic=args.automatic)
    board = Board(runner, emit, args.workers)

    def submit(text, spoken=False):
        if spoken:
            command = addressed(text, args.wake)
            if command is None:
                board.withdraw(final=True)
                return
            emit({"transcript": text})
            text = command
        if args.dictate:
            return
        try:
            if spoken:
                board.finish_speech(text)
            else:
                board.submit(text)
        except (ValueError, OSError) as e:
            emit({"error": str(e)})

    def preview(text):
        command = addressed(text, args.wake) if text else ""
        if command is None:
            return
        try:
            if args.dictate:
                emit({"proposal": command})
            else:
                board.preview_button(command)
        except ValueError as error:
            emit({"error": str(error)})

    async def commands():
        lines = asyncio.StreamReader()
        transport, _ = await asyncio.get_running_loop().connect_read_pipe(
            lambda: asyncio.StreamReaderProtocol(lines), sys.stdin
        )
        try:
            while raw := await lines.readline():
                text = raw.decode().strip()
                if text == "/quit":
                    break
                if host and text.startswith("/response "):
                    try:
                        host.receive(text[10:])
                    except ValueError as error:
                        emit({"error": str(error)})
                elif text == "/prepare":
                    board.prepare(agent if args.agent else None)
                elif text.startswith("/partial "):
                    board.partial(addressed(text[9:], args.wake) or "")
                elif text in ("/withdraw", "/end-speech"):
                    board.withdraw(final=text == "/end-speech")
                    preview("")
                elif text.startswith("/preview "):
                    preview(text[9:])
                elif text.startswith("/spoken "):
                    submit(text[8:], True)
                else:
                    submit(text)
        finally:
            transport.close()

    listeners = []
    try:
        emit({"ready": True})
        if args.wav:
            text = await asyncio.to_thread(speech.transcribe, read_audio(args.wav))
            if text:
                submit(text, True)
            await asyncio.gather(*(j.task for j in board.jobs.values() if j.task))
            if any(j.state != "done" for j in board.jobs.values()):
                raise ValueError("Unfinished tasks. Use interactive mode for review.")
            return
        listeners.append(asyncio.create_task(commands()))
        if args.listen:
            listeners.append(
                asyncio.create_task(
                    listen(speech, lambda t: submit(t, True), emit, args.floor,
                           preview if (runner.buttons and not args.automatic) or (args.dictate and args.buttons) else None,
                           activity=args.json and args.dictate and args.activity)
                )
            )
        done, _ = await asyncio.wait(listeners, return_when=asyncio.FIRST_COMPLETED)
        for task in done:
            task.result()
    finally:
        for task in listeners:
            task.cancel()
        await asyncio.gather(*listeners, return_exceptions=True)
        try:
            await board.close()
        finally:
            if args.agent:
                await agent.close()


def main():
    args = options().parse_args()
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass
    except (OSError, ValueError, RuntimeError, ImportError) as e:
        sys.exit(safe(str(e)))


if __name__ == "__main__":
    main()
