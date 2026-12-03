"use client";
/**
 * Giữ ChatApp sống ở layout: chuyển sang Style Studio / Giỏ hàng rồi quay lại không reset cuộc trò chuyện,
 * và câu trả lời đang stream không bị cắt. Trang "/" và "/c/[id]" chỉ là vỏ rỗng; ChatApp hiện khi room = chat.
 * Chỉ mount lần đầu khi người dùng vào Chat, để các trang khác không tốn công dựng chat.
 */
import { usePathname } from "next/navigation";
import { Suspense, useState } from "react";
import { roomFor } from "@/components/shell/rooms";
import { ChatApp } from "./chat-app";

export function ChatHost() {
  const pathname = usePathname();
  const active = roomFor(pathname) === "chat";
  const [mounted, setMounted] = useState(active);
  if (active && !mounted) setMounted(true);
  if (!mounted) return null;
  return (
    <div className="chat-host h-full" hidden={!active}>
      <Suspense>
        <ChatApp active={active} />
      </Suspense>
    </div>
  );
}
