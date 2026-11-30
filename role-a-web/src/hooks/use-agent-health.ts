"use client";
/**
 * Kiểm tra trạng thái sống thực tế của backend (/api/health) cho pill trạng thái trợ lý.
 * Đồng thời đóng vai trò pre-warm nhẹ để đánh thức Render agent sớm trước khi người dùng gửi câu đầu tiên.
 */
import { useCallback, useEffect, useRef, useState } from "react";

export type AgentHealthStatus = "checking" | "online" | "waking" | "offline";

export interface HealthApiPayload {
  status?: string;
  checks?: {
    web?: { ok?: boolean };
    agent?: { ok?: boolean; latencyMs?: number; detail?: string };
    outfit?: { ok?: boolean; latencyMs?: number; detail?: string };
  };
}

export interface AgentHealthState {
  status: AgentHealthStatus;
  latencyMs: number | null;
  detail: string | null;
  checkedAt: number | null;
}

/** Suy ra trạng thái hiển thị từ response /api/health (hàm thuần để dễ unit test). */
export function deriveAgentHealth(
  payload: HealthApiPayload | null,
  opts: { httpOk: boolean; attempt: number; fallbackLatencyMs?: number | null },
): { status: AgentHealthStatus; latencyMs: number | null; detail: string | null } {
  const agent = payload?.checks?.agent;
  if (agent?.ok) {
    return {
      status: "online",
      latencyMs: typeof agent.latencyMs === "number" ? agent.latencyMs : (opts.fallbackLatencyMs ?? null),
      detail: null,
    };
  }
  if (opts.httpOk && payload?.status === "ok") {
    return {
      status: "online",
      latencyMs: opts.fallbackLatencyMs ?? null,
      detail: null,
    };
  }
  // Lần kiểm tra đầu thất bại / 503 → Render free tier có thể đang cold-start, tự thử lại 1 lần
  return {
    status: opts.attempt === 0 ? "waking" : "offline",
    latencyMs: typeof agent?.latencyMs === "number" ? agent.latencyMs : null,
    detail: agent?.detail ?? null,
  };
}

const RETRY_DELAY_MS = 4000;
const STALE_RECHECK_MS = 60_000;

export function useAgentHealth() {
  const [state, setState] = useState<AgentHealthState>({
    status: "checking",
    latencyMs: null,
    detail: null,
    checkedAt: null,
  });
  const timerRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const inFlightRef = useRef(false);
  const checkedAtRef = useRef<number | null>(null);
  const statusRef = useRef<AgentHealthStatus>("checking");

  const probe = useCallback(async (initialAttempt: number) => {
    const run = async (attempt: number) => {
      if (inFlightRef.current) return;
      inFlightRef.current = true;
      const t0 = typeof performance !== "undefined" ? performance.now() : Date.now();
      let shouldRetry = false;
      try {
        const res = await fetch("/api/health", { cache: "no-store" });
        const payload = (await res.json().catch(() => null)) as HealthApiPayload | null;
        const elapsed = Math.max(1, Math.round((typeof performance !== "undefined" ? performance.now() : Date.now()) - t0));
        const derived = deriveAgentHealth(payload, { httpOk: res.ok, attempt, fallbackLatencyMs: elapsed });
        const now = Date.now();
        checkedAtRef.current = now;
        statusRef.current = derived.status;
        setState({ ...derived, checkedAt: now });
        shouldRetry = derived.status === "waking";
      } catch {
        const derived = deriveAgentHealth(null, { httpOk: false, attempt });
        const now = Date.now();
        checkedAtRef.current = now;
        statusRef.current = derived.status;
        setState({ ...derived, checkedAt: now });
        shouldRetry = derived.status === "waking";
      } finally {
        inFlightRef.current = false;
      }

      if (shouldRetry) {
        if (timerRef.current) clearTimeout(timerRef.current);
        timerRef.current = setTimeout(() => {
          void run(attempt + 1);
        }, RETRY_DELAY_MS);
      }
    };

    await run(initialAttempt);
  }, []);

  useEffect(() => {
    void probe(0);
    const onVisibility = () => {
      if (document.visibilityState !== "visible") return;
      const last = checkedAtRef.current ?? 0;
      if (statusRef.current === "offline" || Date.now() - last > STALE_RECHECK_MS) {
        void probe(0);
      }
    };
    document.addEventListener("visibilitychange", onVisibility);
    return () => {
      document.removeEventListener("visibilitychange", onVisibility);
      if (timerRef.current) clearTimeout(timerRef.current);
    };
  }, [probe]);

  const refresh = useCallback(() => {
    if (timerRef.current) clearTimeout(timerRef.current);
    setState((prev) => ({ ...prev, status: "checking" }));
    statusRef.current = "checking";
    void probe(0);
  }, [probe]);

  return { ...state, refresh };
}
