"use client";
/** Gọi BFF từ trình duyệt — 1 chỗ xử lý lỗi thống nhất (code + requestId để báo lỗi kèm mã). */

export class ApiCallError extends Error {
  constructor(
    readonly status: number,
    readonly code: string,
    message: string,
    readonly requestId?: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit & { json?: unknown }): Promise<T> {
  const { json, ...rest } = init ?? {};
  const res = await fetch(path, {
    ...rest,
    headers: { ...(json !== undefined ? { "Content-Type": "application/json" } : {}), ...rest.headers },
    body: json !== undefined ? JSON.stringify(json) : rest.body,
  });
  if (res.status === 204) return undefined as T;
  const data = (await res.json().catch(() => ({}))) as { error?: { code?: string; message?: string; requestId?: string } };
  if (!res.ok) {
    throw new ApiCallError(
      res.status,
      data.error?.code ?? `HTTP_${res.status}`,
      data.error?.message ?? `Lỗi ${res.status}`,
      data.error?.requestId ?? res.headers.get("x-request-id") ?? undefined,
    );
  }
  return data as T;
}
