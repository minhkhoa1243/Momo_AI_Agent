/**
 * /api/profile — hồ sơ + onboarding 3 câu (A8). Agent của B đọc cùng bảng profiles (tool get_user_profile).
 * Số đo là dữ liệu cá nhân → chỉ chủ tài khoản đọc/ghi (RLS). Không bao giờ trả BMI hay nhãn vóc dáng (Overview §4.2).
 */
import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { apiError, readBody } from "@/lib/http";
import { SOURCES } from "@/lib/contracts/product";
import { UserPreferencesSchema } from "@/lib/contracts/profile";

const Profile = UserPreferencesSchema.extend({
  gender: z.enum(["male", "female"]).nullable(),
  size: z.enum(["S", "M", "L", "XL"]).nullable(),
  height_cm: z.number().min(120).max(220).nullable(),
  weight_kg: z.number().min(30).max(200).nullable(),
  styles: z.array(z.string().max(30)).max(8),
  default_budget: z.number().int().min(0).max(100_000_000).nullable(),
  preferred_sources: z.array(z.enum(SOURCES)).max(5),
  onboarded: z.boolean(),
});

export async function GET() {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  return Response.json(await store.getProfile(viewer.id));
}

export async function PUT(request: Request) {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const body = await readBody(request, Profile);
  if (!body.ok) return body.response;
  return Response.json(await store.saveProfile(viewer.id, body.data));
}
