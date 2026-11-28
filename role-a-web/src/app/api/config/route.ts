/** GET /api/config — chế độ đang chạy (không chứa bí mật). Tắt bằng DEBUG_TRACE=false. */
import { connection } from "next/server";
import { describeConfig, getConfig } from "@/lib/config";
import { apiError } from "@/lib/http";

export async function GET() {
  await connection();
  if (!getConfig().debugTrace) return apiError(404, "NOT_FOUND", "Đã tắt");
  return Response.json(describeConfig(), { headers: { "Cache-Control": "no-store" } });
}
