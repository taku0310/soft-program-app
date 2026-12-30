# 0012 — The browser tool only looks, from the user's own machine

*Status: accepted*

## Context

The trace ([ADR 0011](0011-trace-is-observation-only.md)) holds why a program
stopped, and `softplc-watch` writes it as JSON lines. Reading those by eye does
not answer the question of someone standing at a stopped machine: which step,
which condition, and what happened just before. That takes a page.

Something has to serve the page. Inside the PLC process, or as one more process
in its container, it would put a network-facing server next to the scan and the
process image, and tie its releases to those of the image. And a page that can
show a value is soon asked to change one, which would be a second way to control
the machine, beside the program.

## Decision

**The tool in `webtool/` runs outside the PLC, on the user's own machine, and
writes no value of the PLC. All it relies on from the PLC is the JSON of
`softplc-watch`.**

It starts `softplc-watch` in the core's container with `docker compose exec`,
keeps what it reads in its own memory and serves a page on `127.0.0.1`. It does
not map the trace region, does not link anything of this repository, and has no
operation to force a value or to pause the scan.

The line format in `src/trace/json_out.h` is therefore an interface. Every line
carries its version, and the tool says that the versions do not fit rather than
guess.

The only place the tool writes to is `~/.softplc-tool`: one file for each stop.

## Consequences

**The PLC does not depend on the tool.** It can be started, frozen, killed or
updated while the PLC runs. The image has nothing of it, and a deployment that
does not use it pays nothing.

What this costs:

* **The user's machine needs Python 3.12 and the right to use Docker.** Whoever
  may do that can do far more to the containers than this tool does, so the tool
  is no way to give somebody a view and nothing else.
* **The record lives and dies with the PLC and the tool.** A restart of the PLC
  empties its trace, and the changes the tool holds are in memory. Only the
  stops are saved, each with the 10 s before and 5 s after it, and only those
  the tool saw or found in the trace: the PLC keeps the last 32. What happened
  between two stops can be looked at only while the tool and the PLC keep
  running, and no further back than an hour.
* **There is no authentication, so it listens on `127.0.0.1` only**, and there
  is no option to change that. Looking from another machine is not possible.
  Because other sites are open in the same browser, `Host` is checked on every
  request and `Origin` on everything that could change or stream something.
* **What is shown is late.** The lines come every 100 ms and the page is updated
  every 200 ms at most. The limit is 500 ms from the change in the PLC to the
  page, which `webtool/tests/test_real_plc.py` measures.
* **A change of the line format has to be made twice**, in C and in Python, and
  a tool and an image of different versions may not work together.
