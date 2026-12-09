import { useEffect, useRef, useState } from "react";
import { API_PREFIX, api, getSession, resetSession } from "../api/client";
import type { RunEvent } from "../types/api";

export type StreamStatus = "idle" | "connecting" | "live" | "reconnecting" | "closed" | "error";

interface UseEventStreamOptions {
  kind: "agent" | "job";
  targetId: string | null;
  active: boolean;
  onTerminal?: () => void;
}

const TERMINAL_EVENT_TYPES = new Set(["RUN_COMPLETED", "RUN_FAILED", "RUN_CANCELLED", "RUN_TIMED_OUT"]);

export function useEventStream({ kind, targetId, active, onTerminal }: UseEventStreamOptions) {
  const [events, setEvents] = useState<RunEvent[]>([]);
  const [status, setStatus] = useState<StreamStatus>("idle");
  const seenSeqRef = useRef<Set<number>>(new Set());
  const maxSeqRef = useRef<number>(0);
  const onTerminalRef = useRef(onTerminal);
  onTerminalRef.current = onTerminal;

  useEffect(() => {
    seenSeqRef.current = new Set();
    maxSeqRef.current = 0;
    setEvents([]);
    if (!targetId) {
      setStatus("idle");
      return;
    }

    let cancelled = false;
    let source: EventSource | null = null;
    let reconnectTimer: number | null = null;

    const appendEvents = (incoming: RunEvent[]) => {
      if (!incoming.length || cancelled) return;
      const fresh: RunEvent[] = [];
      for (const evt of incoming) {
        if (!seenSeqRef.current.has(evt.sequence_number)) {
          seenSeqRef.current.add(evt.sequence_number);
          if (evt.sequence_number > maxSeqRef.current) {
            maxSeqRef.current = evt.sequence_number;
          }
          fresh.push(evt);
        }
      }
      if (fresh.length) {
        setEvents((prev) =>
          [...prev, ...fresh].sort((a, b) => a.sequence_number - b.sequence_number)
        );
      }
    };

    const connectSse = async () => {
      if (cancelled || !active) return;
      setStatus((prev) => (prev === "live" || prev === "reconnecting" ? "reconnecting" : "connecting"));
      try {
        await getSession();
      } catch {
        if (!cancelled) setStatus("error");
        return;
      }
      if (cancelled) return;

      const base = kind === "agent" ? "agent-runs" : "jobs";
      const url = `${API_PREFIX}/${base}/${encodeURIComponent(targetId)}/events?after_seq=${maxSeqRef.current}`;
      source = new EventSource(url, { withCredentials: true });
      source.onopen = () => {
        if (!cancelled) setStatus("live");
      };
      const handleFrame = (msg: MessageEvent<string>) => {
        try {
          const parsed = JSON.parse(msg.data) as RunEvent;
          appendEvents([parsed]);
          if (TERMINAL_EVENT_TYPES.has(parsed.event_type)) {
            setStatus("closed");
            source?.close();
            onTerminalRef.current?.();
          }
        } catch {
          // Ignore malformed SSE keepalive payloads
        }
      };

      const knownTypes = [
        "RUN_STARTED",
        "HYPOTHESIS_CREATED",
        "TOOL_EXECUTED",
        "DIAGNOSTIC_EXECUTED",
        "MODEL_REQUEST",
        "MODEL_RESPONSE",
        "CANDIDATE_VALIDATED",
        "CANDIDATE_REJECTED",
        "CORRECTNESS_EVALUATED",
        "WORKLOAD_EVALUATED",
        "FINAL_EVALUATED",
        "RECEIPT_WRITTEN",
        "RUN_COMPLETED",
        "RUN_FAILED",
        "RUN_CANCELLED",
        "RUN_TIMED_OUT",
        "STATE_TRANSITION",
        "BUDGET_UPDATED",
        "EVENT",
      ];
      for (const et of knownTypes) {
        source.addEventListener(et, handleFrame);
      }
      source.onmessage = handleFrame;

      source.onerror = () => {
        if (cancelled) return;
        source?.close();
        if (!active) {
          setStatus("closed");
          return;
        }
        resetSession();
        setStatus("reconnecting");
        reconnectTimer = window.setTimeout(() => {
          void connectSse();
        }, 1200);
      };
    };

    const init = async () => {
      try {
        const hist =
          kind === "agent"
            ? await api.runEventsHistory(targetId)
            : await fetch(`${API_PREFIX}/jobs/${encodeURIComponent(targetId)}/events/history`, {
                credentials: "same-origin",
              }).then((r) => (r.ok ? (r.json() as Promise<{ events: RunEvent[] }>) : { events: [] }));
        if (!cancelled) {
          appendEvents(hist.events ?? []);
        }
      } catch {
        // Ignore initial history failure; live stream will still attempt
      }
      if (!cancelled && active) {
        await connectSse();
      } else if (!cancelled) {
        setStatus("closed");
      }
    };

    void init();

    return () => {
      cancelled = true;
      if (reconnectTimer !== null) window.clearTimeout(reconnectTimer);
      source?.close();
    };
  }, [kind, targetId, active]);

  return { events, status };
}
