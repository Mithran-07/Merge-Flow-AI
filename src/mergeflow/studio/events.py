"""Thread-safe event bus and SSE generator with Last-Event-ID replay and duplicate suppression."""

from __future__ import annotations

import asyncio
import json
import threading
import time
from collections.abc import AsyncIterator
from typing import Any

from mergeflow.studio.persistence import ACTIVE_JOB_STATES, StudioPersistence
from mergeflow.studio.security import sanitize_payload


class StudioEventBus:
    """Broadcasts live run/job events to SSE subscribers backed by persistent SQLite storage."""

    def __init__(self, persistence: StudioPersistence, *, heartbeat_seconds: float = 15.0) -> None:
        self._db = persistence
        self._heartbeat = heartbeat_seconds
        self._lock = threading.Lock()
        self._subscribers: dict[
            str, set[tuple[asyncio.AbstractEventLoop, asyncio.Queue[dict[str, Any]]]]
        ] = {}

    def publish(self, event: dict[str, Any]) -> None:
        """Persist event and fan out to active async SSE subscribers."""
        run_id = str(event["run_id"])
        clean_evt = sanitize_payload(event)
        self._db.append_run_event(clean_evt)
        with self._lock:
            subs = list(self._subscribers.get(run_id, ()))
        for loop, q in subs:
            if not loop.is_closed():
                loop.call_soon_threadsafe(q.put_nowait, clean_evt)

    def _register(
        self, stream_key: str, loop: asyncio.AbstractEventLoop
    ) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=500)
        with self._lock:
            self._subscribers.setdefault(stream_key, set()).add((loop, q))
        return q

    def _unregister(
        self,
        stream_key: str,
        loop: asyncio.AbstractEventLoop,
        q: asyncio.Queue[dict[str, Any]],
    ) -> None:
        with self._lock:
            bucket = self._subscribers.get(stream_key)
            if bucket is not None:
                bucket.discard((loop, q))
                if not bucket:
                    del self._subscribers[stream_key]

    async def stream_run_events(
        self,
        *,
        run_id: str,
        after_seq: int = 0,
        poll_interval: float = 0.5,
        max_seconds: float = 600.0,
    ) -> AsyncIterator[str]:
        """Yield SSE formatted frames starting strictly after ``after_seq``."""
        loop = asyncio.get_running_loop()
        q = self._register(run_id, loop)
        last_seq = after_seq
        t_start = time.monotonic()
        last_beat = t_start
        try:
            # Replay missed persisted events first (deduplicated by monotonic sequence)
            for evt in self._db.list_run_events(run_id, after_seq=last_seq, limit=1000):
                seq = int(evt["sequence_number"])
                if seq > last_seq:
                    last_seq = seq
                    yield self._format_sse(evt)

            # Check if run/job already terminal (close cleanly after replay)
            if self._is_stream_terminal(run_id, last_seq):
                return

            while (time.monotonic() - t_start) < max_seconds:
                emitted_any = False
                # Drain any queued in-memory events
                while not q.empty():
                    evt = q.get_nowait()
                    seq = int(evt.get("sequence_number", 0))
                    if seq > last_seq:
                        last_seq = seq
                        emitted_any = True
                        yield self._format_sse(evt)

                # Also poll SQLite because worker subprocesses write across process boundaries
                for evt in self._db.list_run_events(run_id, after_seq=last_seq, limit=200):
                    seq = int(evt.get("sequence_number", 0))
                    if seq > last_seq:
                        last_seq = seq
                        emitted_any = True
                        yield self._format_sse(evt)

                if self._is_stream_terminal(run_id, last_seq):
                    # Final drain before exiting
                    for evt in self._db.list_run_events(run_id, after_seq=last_seq, limit=200):
                        seq = int(evt.get("sequence_number", 0))
                        if seq > last_seq:
                            last_seq = seq
                            yield self._format_sse(evt)
                    return

                now = time.monotonic()
                if not emitted_any and (now - last_beat) >= self._heartbeat:
                    last_beat = now
                    yield ": keepalive\n\n"

                await asyncio.sleep(poll_interval)
        finally:
            self._unregister(run_id, loop, q)

    def _is_stream_terminal(self, stream_key: str, last_seq: int) -> bool:
        run_rec = self._db.get_agent_run(stream_key)
        job_id = run_rec.get("job_id") if run_rec else None
        if job_id:
            job = self._db.get_job(job_id)
            if job is not None and job["status"] in ACTIVE_JOB_STATES:
                return False
        job_direct = self._db.get_job(stream_key)
        if job_direct is not None:
            return job_direct["status"] not in ACTIVE_JOB_STATES
        return run_rec is not None

    @staticmethod
    def _format_sse(evt: dict[str, Any]) -> str:
        seq = int(evt.get("sequence_number", 0))
        etype = str(evt.get("event_type", "EVENT"))
        data = json.dumps(evt)
        return f"id: {seq}\nevent: {etype}\ndata: {data}\n\n"
