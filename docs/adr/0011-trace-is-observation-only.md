# 0011 — The scan trace is for observation only

*Status: accepted*

## Context

Finding out why a machine stopped needs more than the log: the step the program
was in, what it was waiting for, and how the inputs changed before. A tool
outside the PLC process has to be able to read this while the PLC runs, without
becoming a way to disturb it.

[ADR 0002](0002-memory-model-copy-api.md) says PLC memory is never shared. A
record that another process can read must not weaken that.

## Decision

**The core writes a copy of each scan to its own shared memory region. The
record is for observation only: nothing uses it for control, and it is off
unless `[core] trace = on`.**

The difference from what ADR 0002 rules out is that the process image is still
not mapped anywhere else. A copy goes out, one way. The reader maps it
read-only, so it cannot write, and the core reads nothing back from the region:
what it needs from the previous scan it keeps in its own memory.

The core never waits for a reader and does not know whether there is one. If
the region cannot be created, it logs a warning and runs without it.

## Consequences

**The reader is a separate executable, `softplc-watch`, not an option of
`softplc`.** It can be started, stopped, stuck or killed while the PLC runs, it
links no adapter or stack, and `softplc` stays the command that is the PLC.

**The reader takes no `flock`.** The core holds a lock on a region it owns, and
`plc_shm_create()` takes a held lock to mean that a PLC of that name is
running. A reader that locked the region, even briefly, could keep the PLC from
starting. So a reader cannot stop the writer, and has to detect for itself that
what it copied was being overwritten (the state, stop and event slots carry a
sequence number; scan times are checked against the bounds of their ring), that
the region has been replaced, and that the scans have stopped.

**The record is not kept.** It lives in `/dev/shm`, and a clean stop removes
it. A killed core leaves it behind until the next start with the trace on
replaces it; with the trace off it stays, and the watcher reports it as
`stalled`. Keeping history is the business of whatever reads it.

The region is created `0600`, so only the core's user (and root with the right
to bypass that) can read it. It takes about 6 MB. Recording costs time on the
scan thread, which the runtime's scan times do not include.
