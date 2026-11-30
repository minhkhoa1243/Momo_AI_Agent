import { describe, expect, it } from "vitest";
import { deriveAgentHealth } from "@/hooks/use-agent-health";

describe("deriveAgentHealth", () => {
  it("trả về online kèm latencyMs khi agent.ok = true", () => {
    const out = deriveAgentHealth(
      { status: "ok", checks: { web: { ok: true }, agent: { ok: true, latencyMs: 145 }, outfit: { ok: true } } },
      { httpOk: true, attempt: 0, fallbackLatencyMs: 210 },
    );
    expect(out).toEqual({ status: "online", latencyMs: 145, detail: null });
  });

  it("trả về online ngay cả khi outfit degraded nhưng agent.ok = true", () => {
    const out = deriveAgentHealth(
      { status: "degraded", checks: { web: { ok: true }, agent: { ok: true, latencyMs: 88 }, outfit: { ok: false } } },
      { httpOk: false, attempt: 0 },
    );
    expect(out.status).toBe("online");
    expect(out.latencyMs).toBe(88);
  });

  it("trả về waking ở lần thử đầu khi agent chưa sẵn sàng (cold start)", () => {
    const out = deriveAgentHealth(
      { status: "degraded", checks: { web: { ok: true }, agent: { ok: false, detail: "HTTP 502" } } },
      { httpOk: false, attempt: 0 },
    );
    expect(out).toEqual({ status: "waking", latencyMs: null, detail: "HTTP 502" });
  });

  it("trả về offline ở lần thử lại nếu agent vẫn lỗi", () => {
    const out = deriveAgentHealth(null, { httpOk: false, attempt: 1 });
    expect(out).toEqual({ status: "offline", latencyMs: null, detail: null });
  });
});
