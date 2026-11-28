import { Suspense } from "react";
import { ChatApp } from "@/components/chat/chat-app";

// Không đọc params ở server — ChatApp lấy id bằng useParams() và tự nạp hội thoại (user: API, khách: localStorage).
export default function ConversationPage() {
  return (
    <Suspense>
      <ChatApp />
    </Suspense>
  );
}
