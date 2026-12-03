"use client";
/** Provider gốc: sáng/tối (next-themes, mặc định Light Editorial), ngôn ngữ (next-intl), người dùng hiện tại, gộp lịch sử khách sau đăng nhập. */
import { NextIntlClientProvider } from "next-intl";
import { ThemeProvider } from "next-themes";
import { useEffect, useRef, type ReactNode } from "react";
import { ViewerProvider, useViewer } from "@/hooks/use-viewer";
import { CartProvider } from "@/hooks/use-cart";
import { api } from "@/lib/api-client";
import { guestStore } from "@/lib/guest-store";
import { MESSAGES, useLocaleSetting } from "@/lib/i18n";

export function Providers({ children }: { children: ReactNode }) {
  const locale = useLocaleSetting();
  useEffect(() => { document.documentElement.lang = locale; }, [locale]);
  return (
    <ThemeProvider attribute="class" defaultTheme="light" enableSystem disableTransitionOnChange>
      <NextIntlClientProvider locale={locale} messages={MESSAGES[locale]} timeZone="Asia/Ho_Chi_Minh">
        <ViewerProvider>
          <GuestHistoryMerge />
          <CartProvider>{children}</CartProvider>
        </ViewerProvider>
      </NextIntlClientProvider>
    </ThemeProvider>
  );
}

/**
 * Ngay khi người dùng vừa đăng nhập (kể cả qua Google redirect) mà trình duyệt còn lịch sử khách
 * → gửi lên /api/conversations/import 1 lần rồi xóa bản local (A6 "gộp khi đăng nhập").
 */
function GuestHistoryMerge() {
  const { info } = useViewer();
  const done = useRef(false);
  useEffect(() => {
    if (done.current || info?.viewer.kind !== "user") return;
    const local = guestStore.all();
    if (!local.length) return;
    done.current = true;
    api<{ imported: number }>("/api/conversations/import", {
      method: "POST",
      json: {
        conversations: local.map((c) => ({
          title: c.title, pinned: c.pinned, createdAt: c.createdAt, updatedAt: c.updatedAt, lastIntent: c.lastIntent,
          messages: c.messages.map(({ id, role, content, parts, createdAt }) => ({ id, role, content, parts, createdAt })),
        })),
      },
    })
      .then(() => {
        guestStore.clear();
        window.dispatchEvent(new Event("momo-history-changed"));
      })
      .catch((e) => {
        done.current = false;
        console.warn("merge guest history failed", e);
      });
  }, [info]);
  return null;
}
