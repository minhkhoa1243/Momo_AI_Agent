import { Suspense } from "react";
import { ChatApp } from "@/components/chat/chat-app";

// Vỏ trang tĩnh; ChatApp đọc ?debug=1 bằng useSearchParams nên phải nằm trong <Suspense>.
export default function Home() {
  return (
    <Suspense>
      <ChatApp />
    </Suspense>
  );
}
