import asyncio
import os
import subprocess


async def stop_process(proc):
    if proc.returncode is not None:
        return
    if os.name == "nt":
        killer = await asyncio.create_subprocess_exec(
            "taskkill",
            "/PID",
            str(proc.pid),
            "/T",
            "/F",
            stdout=asyncio.subprocess.DEVNULL,
            stderr=asyncio.subprocess.DEVNULL,
        )
        await killer.wait()
    else:
        proc.kill()
    await proc.wait()


async def run_process(args, *, cwd=None, env=None, stdin=None, timeout=900, on_line=None):
    env = dict(env if env is not None else os.environ)
    env.update(PYTHONUTF8="1", PYTHONIOENCODING="utf-8")
    proc = await asyncio.create_subprocess_exec(
        *map(str, args),
        cwd=cwd,
        env=env,
        stdin=asyncio.subprocess.PIPE if stdin is not None else asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        limit=2**21,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )

    async def read_stdout():
        chunks = []
        while line := await proc.stdout.readline():
            text = line.decode("utf-8", errors="replace")
            if on_line:
                on_line(text)
            chunks.append(text)
            if len(chunks) > 500:
                chunks = chunks[-250:]
        return "".join(chunks)

    async def collect():
        if stdin is not None:
            proc.stdin.write(stdin.encode("utf-8"))
            await proc.stdin.drain()
            proc.stdin.close()
        out, err = await asyncio.gather(read_stdout(), proc.stderr.read())
        await proc.wait()
        return out, err.decode("utf-8", errors="replace")[-8000:]

    try:
        stdout, stderr = await asyncio.wait_for(collect(), timeout)
    except BaseException:
        await stop_process(proc)
        raise
    if proc.returncode:
        raise RuntimeError(f"{args[0]} thất bại ({proc.returncode}): {stderr[-2000:]}")
    return stdout
