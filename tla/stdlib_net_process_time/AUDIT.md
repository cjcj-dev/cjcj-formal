# std.net, std.process and std.time audit

Source: `/root/cj_build/wt_009_stdlib` at `114939eb29`. The three packages are
identical at `87eeeb9761`. Paths below are relative to `stdlib/libs/std/`.

TLC and Python check bounded models of the source, not the compiled code. The
one finding also run on a real SDK is TIME-1. No stdlib file was changed.

| ID | Severity | Finding |
|---|---|---|
| TIME-1 | High | Local times just before a fall-back are one hour late in zones east of UTC |
| PROC-1 | Medium | `terminate()` can signal an unrelated process after PID reuse |
| PROC-2 | Medium | `wait()` closes pipes under an active reader: lost output, or a read from an unrelated descriptor |
| NET-1 | Low | `close()` during lazy socket creation does not cancel the operation in progress |

## [FIND] TIME-1: wrong instant before a fall-back transition

`time/date_time.cj:977-991`, `DateTime.ofUnchecked`. Callers: `of` (:338),
`addYears` (:677), `addMonths` (:716), `addDays` (:756).

1. `DateTime.of(2026-10-25 01:30, Europe/Berlin)`. The transition is at 01:00
   UTC, `preOffset` is +2h and `offset` is +1h.
2. `lookup` is given the wall time as if it were UTC, 01:30, so it returns the
   interval after the transition (:969).
3. `unix - offset` (00:30) and `unix - preOffset` (23:30) are both before
   `start`. Only `preOffset` is valid.
4. Line 977 needs `unix - preOffset >= start`. The first half of line 980 needs
   `unix - offset >= start`, the second half needs `preOffset < offset`. None
   holds.
5. Line 991 uses `offset`. The result is 00:30 UTC, which prints as
   `02:30+02:00`.

Confirmed with the SDK in `/tmp/final_stack_v5` (cjc 1.2.0-alpha.20260721165458;
not shown to be built from this checkout):

    of(2026-10-25 01:30, Berlin)          -> 2026-10-25T02:30:00+02:00
    2026-10-24T01:30+02:00 .addDays(1)    -> 2026-10-25T02:30:00+02:00
    New York, same hours on 2026-11-01    -> correct

In the model, 1624 sampled wall times fail, in 55 of 108 synthetic zones. Every
failure has the shape in step 3.

Fix: change the condition at :980 to `unix - preOffset < start`. The model then
resolves every sampled wall time in all 108 zones, including gaps and overlaps.

## [FIND] PROC-1: terminate() races with wait() and PID reuse

`process/process.cj:327` checks the start time, `:330` calls `kill`. Neither
holds `_waitMutex`.

1. The child exits. Thread T calls `terminate()`; the zombie still has its start
   time, so :327 returns ALIVE.
2. Thread W in `wait()` reaps it (`process/sub_process.cj:474`). The PID is free.
3. The kernel gives the PID to another process.
4. T calls `kill(pid)` at :330 and signals that process.

If step 3 does not happen, `kill` fails with ESRCH and `terminate()` throws
`ProcessException` although the child has already exited.

Fix for `SubProcess`: hold `_waitMutex` across the check and the kill, and return
early when `_waitReaped` is set. The model then holds. A `Process` that is not a
child cannot be protected this way; on Linux that needs `pidfd_send_signal`.

## [FIND] PROC-2: wait() closes pipes that are being read

`wait()` closes the streams after the reap (`process/sub_process.cj:200`, close
at :301). `_stdStreamMutex` (:287) only orders closers. Readers
(`process/process_stream.cj:149`, :191), including those started by
`waitOutput()` (`sub_process.cj:262`, :271), do not take it.

- Lost output: a reader passes the check at :149, `wait()` closes the pipe, and
  the read fails with EBADF while data is still buffered. `waitOutput()` then
  throws "OutputStream is invalid." The child is already reaped, so the output
  cannot be recovered.
- Foreign read: `close` runs at `process_stream.cj:173` but the handle becomes
  invalid only at :174. If another thread opens a file in between, the number is
  reused, and :191 reads from that file.

Both need `wait()` to run concurrently with a reader on the same `SubProcess`.
The stdin writer has the same pattern (:82, :103, :129) but is not modelled.

Fix: use a session count like `SocketHolder`, so the last user closes the
descriptor and `wait()` does not close a stream with an active reader. The model
with that rule holds.

## [FIND] NET-1: close() can miss a socket that is being created

`net/socket_holder.cj`, `tryCreate` against `tryClose`/`doShutdown`.

1. The first operation creates the native socket and passes the closing check
   at :378.
2. `close()` moves the state to closing (:451). `doShutdown` reads `state_`,
   still `NotCreated`, so it skips `shutdown()` (:473) and returns.
3. The creator publishes `Ready` (:385). `markCreated` ignores the closing state
   (:95), and the operation runs on a live socket.

`connect()` and `bind()` are the usual creators, so the visible effect is a
`connect()` that `close()` does not interrupt. The socket is still disposed when
the operation ends, so nothing leaks and there is no use after dispose.

Fix: after `markCreated()`, test `disposedOrShuttingDown` again and call
`s.shutdown()`. The session count makes this safe. The model then holds.

## Source observations, not modelled

- `process/sub_process.cj:278-282`: if a reader future throws, `waitOutput()`
  skips both the reap and the close. The child stays a zombie until another
  `wait()`.
- `process/native/process_ffi_unix.c:1027`: a signal death returns the bare
  signal number, so `exit(9)` and SIGKILL give the same exit code.

## Verified properties

NetSocketLifecycle, 2 readers, 1 writer, 2 closers, 2 operations each:

- No I/O or shutdown on a disposed socket, and dispose runs at most once.
- At most one reader and one writer session. Accept is a read session.
- After all calls finish, the socket is disposed and the use count is 0,
  including when creation throws.
- Every run terminates, given that each I/O call ends (weak fairness).

ProcessLifecycle, 3 waiters (one timed), 1 terminator, 1 reader:

- Concurrent `wait()` calls all get the real exit status, never ECHILD.
- The child is reaped before its status is cached. A successful wait leaves no
  zombie, and a timed-out wait does not affect later waits.
- Concurrent closers close the pipe once and never close a reused descriptor.

std.time, Python port with Int64 traps and truncating division:

- Leap years, days since year 1, year splitting, dates and weekdays match an
  independent calendar, including years -999,999,999 and 999,999,999.
- `addYears`, `addMonths`, `addDays`, `addSeconds` and `+ Duration` (UTC) give
  the exact result or throw, with arguments up to the Int64 limits.
- POSIX TZ month/week/day rules pick the right Sunday for 1970 to 2400.
- `MonoTime` `+` and `-` range guards are exact on a reduced range.

Not covered: Windows and macOS branches, native socket code, TZif parsing, date
parsing and formatting, `- Duration`, memory ordering.

## Reproduce

    python3 bfs_stdlib_net_process_time.py          # about 1 s, stdlib only
    JAVA=... TLA2TOOLS_JAR=... python3 bfs_stdlib_net_process_time.py --tlc

`--tlc` takes about 30 s. It runs both committed configurations, which must
pass, and 11 variants. The 4 finding properties and 4 negative controls must be
violated (TLC exit 12), and the 3 fixed variants must pass. The committed
configurations model production and omit the violated properties, so they stay
green in `scripts/verify_all.py`.

TLC results: NetSocketLifecycle 35,280 distinct states, ProcessLifecycle 42,713,
both exit 0. `tla/run_tla.py` does not exist; `scripts/verify_all.py` was the
reference for calling TLC.
