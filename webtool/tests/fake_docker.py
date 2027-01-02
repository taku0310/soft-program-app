# SPDX-License-Identifier: Apache-2.0
"""Stands in for the `docker` command: installed as `docker` in a test folder put first on PATH.

Every call reads scenario.json in that folder again:
  container  state that `ps` reports, or null for no container
  watch      "lines" (streams lines.jsonl), "missing", "hang", "escape", or "real" for the softplc-watch
             of a built softplc
  program, instance   for "real": the path of softplc-watch, and which PLC it reads
  copy       for "real": a file that also gets every line
  daemon     "up" or "down"
  ps         "hang" to make `ps` never answer, "escape" the same with a descendant that left the
             process group and keeps the output open, "orphan" to exit while a child keeps it open,
             "fail" to fail with an error of its own

lines.jsonl is written out line by line, except for these:
  #sleep S    wait S seconds
  #stderr T   write T to standard error
  #flood N    write N bytes to standard error
  #exit N     exit with code N
  #follow     from here on, also write what is appended to the file later
At its end the fake waits until standard input closes, as softplc-watch does.
"""

import json
import os
import subprocess
import sys
import threading
import time
from pathlib import Path

FOLDER = Path(__file__).resolve().parent
DAEMON_DOWN = "Cannot connect to the Docker daemon at unix:///var/run/docker.sock. Is the docker daemon running?"
NO_WATCH = 'OCI runtime exec failed: exec failed: unable to start container process: exec: "softplc-watch": ' \
    "executable file not found in $PATH"
RESTARTING = "Error response from daemon: Container 0123 is restarting, wait until the container is running"


def record(**entry) -> None:
    with (FOLDER / "calls.jsonl").open("a") as file:
        file.write(json.dumps(entry) + "\n")


def fail(code: int, message: str) -> None:
    print(message, file=sys.stderr, flush=True)
    sys.exit(code)


def hang() -> None:
    while True:
        time.sleep(60)


def leave_child(**options) -> None:
    """A descendant that inherits the output pipes."""
    child = subprocess.Popen(["sleep", "60"], **options)
    record(child=child.pid)


def ps(scenario: dict, service: str) -> None:
    mode = scenario.get("ps")
    if mode == "fail":
        fail(1, "ps went wrong")
    if mode == "orphan":
        leave_child()
        return
    if mode == "escape":
        leave_child(start_new_session=True)
    if mode in ("hang", "escape"):
        hang()
    if scenario["container"] is not None:
        print(json.dumps({"Service": service, "State": scenario["container"]}))


def end_with_stdin() -> None:
    sys.stdin.buffer.read()
    os._exit(0)


def directive(line: str) -> None:
    name, _, value = line.partition(" ")
    if name == "#sleep":
        time.sleep(float(value))
    elif name == "#stderr":
        print(value, file=sys.stderr, flush=True)
    elif name == "#flood":
        sys.stderr.write("x" * int(value))
        sys.stderr.flush()
    elif name == "#exit":
        sys.stderr.flush()
        os._exit(int(value))


def stream_lines() -> None:
    reader = threading.Thread(target=end_with_stdin)
    reader.start()
    with (FOLDER / "lines.jsonl").open() as file:
        for line in file:
            if line.startswith("#follow"):
                follow(file)
            elif line.startswith("#"):
                directive(line.rstrip("\n"))
            else:
                print(line, end="", flush=True)
    reader.join()


def follow(file) -> None:
    rest = ""
    while True:  # until standard input closes
        rest += file.readline()
        if rest.endswith("\n"):
            print(rest, end="", flush=True)
            rest = ""
        else:
            time.sleep(0.01)


def real_watch(scenario: dict) -> None:
    command = [scenario["program"], "--until-stdin-closes", scenario["instance"]]
    if not scenario.get("copy"):
        os.execv(command[0], command)  # nothing in between that could add time
    process = subprocess.Popen(command, stdout=subprocess.PIPE)
    with open(scenario["copy"], "ab", buffering=0) as copy:
        for line in process.stdout:
            copy.write(line)
            sys.stdout.buffer.write(line)
            sys.stdout.buffer.flush()
    sys.exit(process.wait())


def watch(scenario: dict, service: str) -> None:
    if scenario["container"] == "restarting":
        fail(1, RESTARTING)
    if scenario["container"] != "running":
        fail(1, f'service "{service}" is not running')
    if scenario["watch"] == "missing":
        print(NO_WATCH, flush=True)
        sys.exit(127)
    if scenario["watch"] == "hang":
        # A child of its own, as the real CLI runs compose as a plugin process.
        leave_child()
        hang()
    if scenario["watch"] == "escape":
        leave_child(start_new_session=True)
        hang()
    if scenario["watch"] == "real":
        real_watch(scenario)
    if scenario["watch"] != "lines":
        fail(2, f"fake docker: unknown watch {scenario['watch']!r}")
    stream_lines()


def main() -> None:
    args = sys.argv[1:]
    record(args=args, cwd=os.getcwd(), compose_file=os.environ.get("COMPOSE_FILE"), pid=os.getpid())
    scenario = json.loads((FOLDER / "scenario.json").read_text())
    if scenario["daemon"] == "down":
        fail(1, DAEMON_DOWN)
    if args[1] == "ps":
        ps(scenario, args[-1])
    else:
        watch(scenario, args[3])


if __name__ == "__main__":
    main()
