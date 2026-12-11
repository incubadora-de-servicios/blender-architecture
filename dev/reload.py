"""Run a command and run it again when a Python file under the given directories changes.

    python3 dev/reload.py service blender -- python3 -m app.main

The development containers (docker-compose.yml) start the chat server and the web gateway
with it, so an edit of the mounted code takes effect without a rebuild. A restart of the chat
server starts a new conversation (the history lives in memory, as on a node). Each start of
the chat server writes its renders to a new directory /out/<date-time>.
"""

import os
import signal
import subprocess
import sys
import time


def snapshot(roots):
    seen = {}
    for root in roots:
        for folder, dirs, files in os.walk(root):
            dirs[:] = [d for d in dirs if d not in ("__pycache__", ".git", "out")]
            for name in files:
                if name.endswith(".py") and not name.startswith("chat_pb2"):
                    path = os.path.join(folder, name)
                    try:
                        seen[path] = os.stat(path).st_mtime_ns
                    except OSError:
                        pass
    return seen


def start(command):
    env = dict(os.environ)
    out = env.get("OUT_DIR")
    if out:  # a new directory of renders for each run of the server
        env["WORK_DIR"] = os.path.join(out, time.strftime("%Y%m%d-%H%M%S"))
        os.makedirs(env["WORK_DIR"], exist_ok=True)
    cwd = env.get("RUN_DIR") or None
    print("[reload] start: %s%s" % (" ".join(command), "  (renders in %s)" % env["WORK_DIR"]
                                    if out else ""), flush=True)
    return subprocess.Popen(command, env=env, cwd=cwd, start_new_session=True)


def stop(process):
    if process.poll() is None:
        os.killpg(process.pid, signal.SIGTERM)  # the group: Blender too, if it renders
        try:
            process.wait(10)
        except subprocess.TimeoutExpired:
            os.killpg(process.pid, signal.SIGKILL)
            process.wait()


def main(argv):
    if "--" not in argv:
        sys.exit("usage: reload.py DIR... -- COMMAND...")
    roots, command = argv[:argv.index("--")], argv[argv.index("--") + 1:]
    process = start(command)

    def leave(signum, frame):
        stop(process)
        sys.exit(0)

    signal.signal(signal.SIGTERM, leave)
    signal.signal(signal.SIGINT, leave)
    seen = snapshot(roots)
    while True:
        time.sleep(1.0)
        now = snapshot(roots)
        if now != seen:
            changed = sorted(p for p in set(now) | set(seen) if now.get(p) != seen.get(p))
            print("[reload] changed: %s" % ", ".join(changed[:5]), flush=True)
            seen = now
            stop(process)
            process = start(command)
        elif process.poll() is not None:
            print("[reload] the command ended with %s; waiting for a change" % process.returncode,
                  flush=True)
            while snapshot(roots) == seen:
                time.sleep(1.0)


if __name__ == "__main__":
    main(sys.argv[1:])
