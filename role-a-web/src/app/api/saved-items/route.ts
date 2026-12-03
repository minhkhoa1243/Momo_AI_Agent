import { z } from "zod";
import { getViewer } from "@/lib/auth/viewer";
import { SavedItemSchema, toSavedItem } from "@/lib/contracts/cart";
import { apiError, readBody } from "@/lib/http";

const Id = z.object({ id: z.string().min(1).max(200) });

export async function GET() {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  return Response.json({ items: await store.listSavedItems(viewer.id) });
}

export async function PUT(request: Request) {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const body = await readBody(request, SavedItemSchema, 20_000);
  if (!body.ok) return body.response;
  const product = toSavedItem(body.data);
  await store.addSavedItem(viewer.id, product);
  return Response.json(product);
}

export async function DELETE(request: Request) {
  const { viewer, store } = await getViewer();
  if (viewer.kind !== "user") return apiError(401, "LOGIN_REQUIRED", "Cần đăng nhập");
  const body = await readBody(request, Id, 1000);
  if (!body.ok) return body.response;
  await store.removeSavedItem(viewer.id, body.data.id);
  return new Response(null, { status: 204 });
}
