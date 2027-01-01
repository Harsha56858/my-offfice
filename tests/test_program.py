import asyncio
import os
import subprocess
import sys
import time

import pytest

from agents import brains


def test_gets_all_text_even_if_it_reads_late():
    code = "import sys,time; time.sleep(.5); d=sys.stdin.buffer.read(); print(len(d)); sys.exit(3)"
    out, _, status = asyncio.run(brains.run_program([sys.executable, "-c", code], dict(os.environ), b"x" * 300000))
    assert out.strip() == b"300000" and status == 3


def test_slow_start_does_not_freeze_the_app(monkeypatch):
    real = subprocess.Popen

    def slow(*a, **k):
        time.sleep(1)
        return real(*a, **k)
    monkeypatch.setattr(brains.subprocess, "Popen", slow)

    async def go():
        job, ticks = asyncio.create_task(brains.run_program([sys.executable, "-c", "print(1)"], dict(os.environ))), 0
        while not job.done():
            await asyncio.sleep(.05)
            ticks += 1
        return ticks
    assert asyncio.run(go()) > 10


@pytest.mark.parametrize("how", ["timeout", "cancel"])
def test_stopping_ends_the_program(how, monkeypatch):
    started, real = [], subprocess.Popen
    monkeypatch.setattr(brains.subprocess, "Popen", lambda *a, **k: started.append(real(*a, **k)) or started[-1])

    async def go():
        job = asyncio.create_task(brains.run_program([sys.executable, "-c", "import time; time.sleep(30)"], dict(os.environ), timeout=1 if how == "timeout" else 60))
        if how == "cancel":
            await asyncio.sleep(1)
            job.cancel()
        with pytest.raises((TimeoutError, asyncio.CancelledError)):
            await job
    begin = time.time()
    asyncio.run(go())
    assert started[0].wait(5) is not None and time.time() - begin < 10
