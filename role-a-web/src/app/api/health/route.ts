/**
 * GET /api/health — cho UptimeRobot / Better Stack (A11) và smoke test sau deploy.
 * 200 khi web + agent + outfit đều ổn; 503 khi có phần hỏng (để dịch vụ uptime báo động).
 *
 * `await connection()` là BẮT BUỘC: với Cache Components, GET không đọc dữ liệu request sẽ bị
 * prerender lúc build → luôn trả "ok" cũ, dù agent đã sập.
 */
import { connection } from "next/server";
import { getAgent, getOutfit } from "@/lib/agent";
import { describeConfig } from "@/lib/config";

export async function GET() {
  await connection();
  const [agent, outfit] = await Promise.all([getAgent().health(), getOutfit().health()]);
  const ok = agent.ok && outfit.ok;
  return Response.json(
    { status: ok ? "ok" : "degraded", time: new Date().toISOString(), checks: { web: { ok: true }, agent, outfit }, modes: describeConfig() },
    { status: ok ? 200 : 503, headers: { "Cache-Control": "no-store" } },
  );
}
