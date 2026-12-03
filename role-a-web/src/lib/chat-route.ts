"use client";
/**
 * Đường dẫn của cuộc trò chuyện đang mở ("/" hoặc "/c/<id>").
 * ChatApp sống ở layout nên không bị unmount khi sang Style Studio; tab Chat, logo và các nút
 * "về trò chuyện" dùng đường dẫn này để quay lại đúng hội thoại thay vì mở cuộc mới ở "/".
 */
import { useSyncExternalStore } from "react";

let current = "/";
const listeners = new Set<() => void>();

export function chatPathFor(conversationId: string | null | undefined): string {
  return conversationId ? `/c/${encodeURIComponent(conversationId)}` : "/";
}

export function setLastChatPath(path: string) {
  if (path === current) return;
  current = path;
  for (const listener of listeners) listener();
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

export function useLastChatPath(): string {
  return useSyncExternalStore(subscribe, () => current, () => "/");
}
