"""Optional supervisor for the bot process, with standalone fallback."""
import asyncio
import os
from pathlib import Path
import signal
import sys
from urllib.parse import urlsplit

from dotenv import load_dotenv

from funtions.startup import panel_enabled


ROOT = Path(__file__).resolve().parent
load_dotenv(ROOT / ".env")
load_dotenv(ROOT.parent / ".env")
child = None
running_commit = None
repo = {}
update = None
requirements = next((p for p in (ROOT / "requirements.txt", ROOT.parent / "requirements.txt") if p.is_file()), None)
allow_install = os.getenv("PANEL_ALLOW_DEPENDENCY_INSTALL") == "1"


async def git(*args, timeout=3):
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never"}
    try:
        proc = await asyncio.create_subprocess_exec(
            "git", "-C", str(ROOT), *args, env=env,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
        )
    except FileNotFoundError:
        raise RuntimeError("Git executable not found inside the container") from None
    except PermissionError:
        raise RuntimeError("Git executable cannot be accessed by the container user") from None
    try:
        output, stderr = await asyncio.wait_for(proc.communicate(), timeout)
    except asyncio.TimeoutError:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.communicate()
        raise RuntimeError("Git timed out; refresh status before retrying")
    if proc.returncode:
        detail = stderr.decode("utf-8", errors="replace").lower()
        # Return known error categories, not raw stderr (which may contain credentials).
        if "dubious ownership" in detail or "unsafe repository" in detail:
            raise RuntimeError("Git refuses repository ownership; ask the host to check file ownership")
        if "not a git repository" in detail:
            raise RuntimeError("No Git checkout visible from the bot directory inside the container")
        if "permission denied" in detail:
            raise RuntimeError("Git permission denied; ask the host to check access")
        if "authentication failed" in detail or "could not read username" in detail:
            raise RuntimeError("Git remote authentication failed")
        if "could not resolve host" in detail:
            raise RuntimeError("Git remote hostname could not be resolved")
        if "no upstream" in detail or "no tracking information" in detail:
            raise RuntimeError("Git branch has no configured upstream")
        if "unknown revision" in detail or "ambiguous argument" in detail or "bad revision" in detail:
            raise RuntimeError("Git revision or upstream reference unavailable")
        raise RuntimeError(f"Git {args[0]} failed (exit {proc.returncode})")
    return output.decode("utf-8", errors="replace").strip()


async def refresh_repo():
    global repo, update
    previous = repo.get("commit")
    try:
        commit = await git("rev-parse", "HEAD")
        branch = await git("rev-parse", "--abbrev-ref", "HEAD")
        subject = await git("log", "-1", "--format=%s")
        dirty = bool(await git("status", "--porcelain", "--untracked-files=no"))
        repo = {"commit": commit, "branch": branch[:200], "subject": subject[:300], "dirty": dirty}
    except RuntimeError as exc:
        repo = {"error": str(exc)[:300]}
    except OSError:
        repo = {"error": "Git could not be launched inside the container"}
    if previous != repo.get("commit") or not repo.get("commit"):
        update = None


async def check_updates():
    global update
    await refresh_repo()
    update = None
    if not repo.get("commit"):
        raise RuntimeError(repo.get("error", "Git repository unavailable"))
    if repo["branch"] == "HEAD":
        raise RuntimeError("Detached HEAD; check out a branch first")
    await git("rev-parse", "--abbrev-ref", "@{upstream}")
    await git("fetch", "--no-tags", timeout=25)
    await refresh_repo()
    if not repo.get("commit"):
        raise RuntimeError(repo.get("error", "Git repository unavailable after fetch"))
    counts = (await git("rev-list", "--left-right", "--count", "HEAD...@{upstream}")).split()
    ahead, behind = map(int, counts)
    update = {"ahead": ahead, "behind": behind}


async def install_dependencies():
    if running():
        raise RuntimeError("Stop the bot before installing dependencies")
    if not allow_install:
        raise RuntimeError("Host has not enabled dependency installation")
    if requirements is None or not requirements.is_file():
        raise RuntimeError("No requirements.txt found")
    # Use the manager/bot interpreter, not system pip or a shell.
    env = os.environ.copy()
    for key in ("MANAGER_TOKEN", "AGENT_TOKEN", "PANEL_PASSWORD", "SESSION_SECRET"):
        env.pop(key, None)
    proc = await asyncio.create_subprocess_exec(
        sys.executable, "-m", "pip", "--disable-pip-version-check", "--no-input",
        "install", "-r", str(requirements), cwd=requirements.parent, env=env,
    )
    try:
        await asyncio.wait_for(proc.wait(), 90)
    except asyncio.TimeoutError:
        if proc.returncode is None:
            try:
                proc.kill()
            except ProcessLookupError:
                pass
        await proc.wait()
        raise RuntimeError("Dependency installation timed out; check the host before starting")
    if proc.returncode:
        raise RuntimeError(f"Dependency installation failed (exit {proc.returncode}); check host logs")


async def pull():
    if running():
        raise RuntimeError("Stop the bot before pulling updates")
    await refresh_repo()
    if not repo.get("commit"):
        raise RuntimeError(repo.get("error", "Git repository unavailable"))
    if repo["branch"] == "HEAD":
        raise RuntimeError("Detached HEAD; check out a branch on the host first")
    if repo["dirty"]:
        raise RuntimeError("Tracked files have local changes; resolve them on the host first")
    try:
        await git("pull", "--ff-only", "--no-rebase", "--no-autostash", timeout=15)
    finally:
        await refresh_repo()



def running():
    return child is not None and child.returncode is None


async def start():
    global child, running_commit
    if not running():
        await refresh_repo()
        child_env = os.environ.copy()
        child_env.pop("MANAGER_TOKEN", None)
        child = await asyncio.create_subprocess_exec(
            sys.executable, "-u", str(ROOT / "bot.py"), cwd=ROOT, env=child_env
        )
        running_commit = repo.get("commit")


async def stop():
    if running():
        try:
            child.terminate()
            await asyncio.wait_for(child.wait(), timeout=10)
        except asyncio.TimeoutError:
            try:
                child.kill()
            except ProcessLookupError:
                pass
        except ProcessLookupError:
            pass
        await child.wait()


async def update_and_start(shutdown):
    # Check Git, remote tracking, and permission before stopping anything.
    await check_updates()
    if repo.get("dirty"):
        raise RuntimeError("Tracked files have local changes; resolve them on the host first")
    if update["ahead"]:
        raise RuntimeError("Local branch is ahead or diverged; ask the host to resolve it")
    if not update["behind"]:
        if not shutdown.is_set():
            await start()
        return
    if not allow_install:
        raise RuntimeError("Host has not enabled dependency installation; bot unchanged")
    if requirements is None or not requirements.is_file():
        raise RuntimeError("No requirements.txt found; bot unchanged")
    if shutdown.is_set():
        return
    await stop()
    if shutdown.is_set():
        return
    try:
        await pull()
        if shutdown.is_set():
            return
        await install_dependencies()
    except Exception as exc:
        # Do not start a potentially incomplete update.
        raise RuntimeError(f"Update failed; bot left stopped: {exc}" if isinstance(exc, RuntimeError)
                           else f"Update failed; bot left stopped ({type(exc).__name__})") from None
    if not shutdown.is_set():
        await start()


async def serve(ws, shutdown):
    reply = error = None
    while not shutdown.is_set():
        await ws.send_json({
            "running": running(), "exit": child.returncode if child else None,
            "reply": reply, "error": error, "git": repo,
            "running_commit": running_commit if running() else None,
            "update": update, "can_install": allow_install and requirements is not None,
        })
        reply = error = None
        try:
            message = await ws.receive_json(timeout=2)
        except asyncio.TimeoutError:
            continue
        if not isinstance(message, dict):
            continue
        action = message.get("action")
        ident = message.get("id")
        if action not in ("start", "stop", "restart", "pull", "git-status", "check-updates", "install-deps", "update-start") or not isinstance(ident, str) or shutdown.is_set():
            continue
        try:
            if action in ("stop", "restart"):
                await stop()
            if action in ("start", "restart") and not shutdown.is_set():
                await start()
            if action == "pull":
                await pull()
            if action == "git-status":
                await refresh_repo()
                if not repo.get("commit"):
                    raise RuntimeError(repo.get("error", "Git repository unavailable"))
            if action == "check-updates":
                await check_updates()
            if action == "install-deps":
                await install_dependencies()
            if action == "update-start":
                await update_and_start(shutdown)
        except RuntimeError as exc:
            error = str(exc)[:300]
        except Exception as exc:
            error = f"Operation failed ({type(exc).__name__})"
        reply = ident


async def main(connect):
    url = urlsplit(os.environ["PANEL_URL"])
    endpoint = url._replace(path="/ws/manager", query="", fragment="").geturl()
    token = os.environ["MANAGER_TOKEN"]
    if len(token) < 32 or token == os.getenv("AGENT_TOKEN"):
        raise ValueError("Use a separate random MANAGER_TOKEN of at least 32 characters")

    shutdown = asyncio.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        try:
            asyncio.get_running_loop().add_signal_handler(sig, shutdown.set)
        except NotImplementedError:
            pass
    try:
        await start()
        while not shutdown.is_set():
            try:
                async with connect(endpoint, token, max_size=2048) as ws:
                    await serve(ws, shutdown)
            except Exception as exc:
                print("Panel manager disconnected:", type(exc).__name__, flush=True)
                try:
                    await asyncio.wait_for(shutdown.wait(), 5)
                except asyncio.TimeoutError:
                    pass
    finally:
        await stop()


if __name__ == "__main__":
    if panel_enabled() and os.getenv("PANEL_URL") and os.getenv("MANAGER_TOKEN"):
        try:
            from funtions.panel.socket_client import connect
        except ImportError:
            print("Manager unavailable. Starting the bot directly.", flush=True)
        else:
            asyncio.run(main(connect))
            sys.exit(0)

    os.chdir(ROOT)
    os.execv(sys.executable, [sys.executable, "-u", str(ROOT / "bot.py")])
