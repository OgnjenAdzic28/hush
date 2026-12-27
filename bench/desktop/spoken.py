"""Run one final transcript through the Voice board with a bounded guest adapter."""

import asyncio
from time import monotonic

from guest import Blocked
from reading import quoted, title


async def exercise(app, window, goals, call, output):
    from hush_voice.board import Board
    from hush_voice.driver import Runner

    # Synthesize reviews only in this fresh guest, for the same harmless,
    # previously verified row changes as the qualifying run.
    steps = ["select row " + quoted(goal) for goal in goals]
    sent = output["steps"] = []
    reviewed = output["reviews"] = []

    class Guest:
        async def call(self, name, **args):
            if args.get("app") != app or args.get("window", window) != window:
                raise ValueError("guest target changed")
            if name == "observe" and args.get("full") and "focus" not in args:
                text = await asyncio.to_thread(
                    call, "observe", "--native", "--window", window, "--full"
                )
            elif (
                name == "plan"
                and len(sent) < len(steps)
                and len(reviewed) == len(sent) + 1
                and args.get("steps") == [steps[len(sent)]]
            ):
                sent.append(steps[len(sent)])
                text = await asyncio.to_thread(call, "plan", "--window", window, sent[-1])
            else:
                raise ValueError("not part of the trial")
            if title(text) != window:
                raise ValueError("unexpected guest title")
            return text

        async def close(self):
            pass

    async def planner(job, apps):
        if not sent:
            return {"app": app, "window": window, "plan": steps}
        if sent != steps:
            raise ValueError("unexpected stopping point")
        return {
            "app": app,
            "done": "Back to the original selection.",
            "evidence": "row " + quoted(goals[-1]) + " [selected]",
        }

    runner = Runner([app], automatic=True, factory=lambda _: Guest())
    runner.planner, runner.context = planner, True
    board = Board(runner, lambda _: None)
    t = monotonic()
    try:
        board.finish_speech("Visit " + " then ".join(goals[:-1]) + " and return.")
        job = board.jobs[board.serial]
        await job.task
        for step in steps:
            if job.state != "review" or job.describe().get("step") != step:
                raise Blocked("missing matching review")
            reviewed.append(step)
            board.submit("approve task " + str(job.id))
            await job.task
        if job.state != "done" or sent != steps or not job.proof:
            raise Blocked("voice outcome unverified")
        output["passed"] = True
    except (Blocked, ValueError):
        output["passed"] = False
    finally:
        output["wall_ms"] = round(1000 * (monotonic() - t), 2)
        await board.close()
