# rt_net poller backends: model and source audit

Source: `/root/cj_build/wt_009_rt` at 4c46e5a. Run `python3 run_rt_net_all_backends.py`.

## Findings (non-blocking)

F1 is reproduced in the TLA+ and BFS models. F2 to F6 come from reading the code.
None of them has been reproduced against the running runtime.

[FIND] F1 packages/rt_net/src/schdfd.cj:564-571: a timed wait drops readiness it already consumed. schedSocketPollWait (packages/rt_sched/netpoll_live.cj:403-426) turns READY into NOWAIT, then line 569 tests the timeout mask before `ok` and returns TIMEOUT. With EPOLLET/EV_CLEAR the edge does not come back, so a caller that waits again without retrying the I/O can sleep forever.
[FIND] F2 packages/rt_net/src/sock_core.cj:1005 (recvNow, 1017), 1186, 1320, 1501 and packages/rt_net/src/sock_buffer.cj:315: nonblocking recv, sendto, recvfrom and writev use the raw fd without schdfdPin. A concurrent netSockClose can close and recycle the number first, so the call hits another socket. netSockSendNonBlock pins for this reason (sock_core.cj:808-814). Windows send/recv pins inside the PAL (net_pal.cj:697-708).
[FIND] F3 packages/rt_net/src/sock_core.cj:114-119: the socket handle packs type, net type and fd, with no generation. A stale handle used after close and fd reuse, including a second netSockClose (664-679), acts on the new socket. The schdfd generation cannot detect this because lookup is by fd.
[FIND] F4 packages/rt_net/src/sock_buffer.cj:98-105 and 118-123: the SocketBuffer refcount lives in the mapping that the last sbDecRef unmaps. A call that starts while netSocketBufferClose (285-302) drops the last reference reads unmapped memory. Safe only if callers serialise close against new calls; that contract was not checked.
[FIND] F5 packages/rt_net/src/sock_core.cj:379-385: netSockListen ignores a failed netSchdfdNetpollAdd and calls listen without the lock that netSockBind takes (306-322). On failure it still returns a listener handle, which then uses the bounded PAL poll path instead of the poller. Low severity.
[FIND] F6 packages/rt_sched/netpoll_live.cj:353-354 and 655-656: when the poller DEL fails, the descriptor is not freed and schedLiveSchdpollNotifyDel leaves SCH_WAITERS charged. Low severity.

### F1 details

- Affected callers: netSockWaitRecvTimeout (sock_core.cj:1037-1068) and
  netSockWaitSendTimeout (845-868). The ordinary send/recv loops retry the
  syscall before waiting, so they recover.
- The READ path has a short level probe (schdfd.cj:648-654), but only when
  schedCanBrieflyPoll() is true (rt_sched/standalone.cj:242-247). WRITE has none.
- Trace: EAGAIN, timed wait, edge arrives, READY consumed, timer sets the mask,
  TIMEOUT returned, untimed wait, parked with data available.
- Proposed fix: return 0 when `ok` is true before testing the mask.
  `Fix_WaitOnlyTimeout.cfg` checks this order and is clean.

Same pattern as F2, lower impact: listen (379), keepalive (1352), getsockname
(1374), getpeername (1396), setsockopt (1420), getsockopt (1444), UDP bind (355).

Known limit: the 30-bit generation wraps after 2^30 reuses of one fd slot.

## What the model covers

| Production step | Model |
|---|---|
| schedSocketPollWait, schedTrampPollWaitPark, pollUnblock | Reserve, Check, Park, Resume, Unblock |
| pinSocketEvent cookie check, schedLiveSchdpollDel | PinEv, Dispatch, CloseDel |
| netTramp*Timeout, schedDrainDeadline | Fire, SetMask, TimerWake, After |
| closeEntry, netSchdfdDeregister, close(2), fd reuse | CloseStart to CloseOs, Reopen |
| schedWinAwait, CancelIoEx, packet ownership | TryIocp, IocpDone, Ret |
| io_uring OP_REFS with a cancel SQE | TryUring, OpCqe, CancelCqe, UCancel |

| Control | Must violate |
|---|---|
| Neg_NoGenCheck | NoStaleEvent |
| Neg_ClearReadyBeforePark | NoLostWakeup |
| Neg_IocpNoRepark | BufferOwned |
| Neg_NoTimerDrain | NoLateTimer |
| Neg_UringWakeOnOpCqe | BufferOwned |
| Find_WaitOnlyTimeout (F1) | NoLostWakeup |

## Limits

- One fd slot, one direction, one coroutine, two fd incarnations, sequentially
  consistent steps. Weak-memory ordering is not modelled.
- epoll and kqueue share one slot protocol. The only modelled difference is that
  epoll can raise a token without data. Partial kevent registration, EOF flags,
  io_uring multishot streams and buffer rings are not in the state model.
- BFS uses the same abstraction as the TLA+ module, so it does not catch a
  modelling mistake shared by both.
- The production timer is a 4-ary heap, not a wheel. The SMT script proves its
  deadline, millisecond and index bounds.
- SMT assumes the kernel default CQ size (2x SQ) and the MAX_RW_COUNT cap on writev.
  Its formulas are transcribed by hand; anchors.json pins the main constants.
- Read in full: schdfd.cj, schdfd_windows.cj, iouring_worker.cj, iouring_ring.cj.
  Read for most of their code: sock_core.cj, sock_buffer.cj. Partly read:
  net_pal.cj (from line 560) and net_pal_darwin.cj (from line 320); the earlier
  parts were only searched. The files in tests/ were listed but not audited.
