import argparse
import asyncio
import functools
import json
import sys

from .board import Board
from .driver import ADAPTERS, Runner, propose


def display(event):
    if "jobs" in event:
        for row in event["jobs"]:
            print(
                f"#{row['id']} {row['state']}  {row['goal'][:72]}  {row['note']}",
                flush=True,
            )
    else:
        print(event, flush=True)


def options():
    parser = argparse.ArgumentParser(prog="hush-voice")
    parser.add_argument(
        "--allow", action="append", required=True, help="One permitted app per flag"
    )
    parser.add_argument("--workers", type=int, default=3)
    harness = parser.add_mutually_exclusive_group()
    harness.add_argument("--agent", choices=ADAPTERS)
    harness.add_argument(
        "--planner", help="Trusted executable that reads stdin and returns JSON"
    )
    parser.add_argument(
        "--instant", action="store_true", help="Experimental exact local reads only"
    )
    parser.add_argument("--json", action="store_true")
    return parser


async def serve(args):
    argv = [args.planner] if args.planner else ADAPTERS.get(args.agent)
    planner = functools.partial(propose, argv) if argv else None

    def emit(record):
        if args.json:
            print(json.dumps(record), flush=True)
        else:
            display(record)

    board = Board(Runner(args.allow, planner, instant=args.instant), emit, args.workers)
    lines = asyncio.StreamReader()
    transport, _ = await asyncio.get_running_loop().connect_read_pipe(
        lambda: asyncio.StreamReaderProtocol(lines), sys.stdin
    )
    try:
        emit({"ready": True})
        while raw := await lines.readline():
            line = raw.decode().strip()
            if line == "/quit":
                break
            try:
                board.submit(line)
            except ValueError as e:
                emit({"error": str(e)})
    finally:
        transport.close()
        await board.close()


def main():
    args = options().parse_args()
    try:
        asyncio.run(serve(args))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
