import type { Metadata, Viewport } from "next";
import { Newsreader, Plus_Jakarta_Sans } from "next/font/google";
import { ViewTransition } from "react";
import { Providers } from "@/components/providers";
import { Topbar } from "@/components/shell/glass-topbar";
import { ROOM_BOOT_SCRIPT } from "@/components/shell/rooms";
import "./globals.css";

// Bộ chữ editorial: Newsreader (serif, tiêu đề + wordmark) và Plus Jakarta Sans (giao diện, tin nhắn, giá).
// Cả hai có subset "vietnamese" → đủ dấu tiếng Việt. next/font tự host, gán biến CSS trên <html>;
// globals.css đọc --font-serif-family / --font-sans-family (→ @theme --font-serif / --font-sans).
const serif = Newsreader({
  subsets: ["latin", "latin-ext", "vietnamese"],
  style: ["normal", "italic"],
  display: "swap",
  variable: "--font-serif-family",
});
const sans = Plus_Jakarta_Sans({
  subsets: ["latin", "latin-ext", "vietnamese"],
  display: "swap",
  variable: "--font-sans-family",
});

export const metadata: Metadata = {
  title: "ViseShoper — Trợ lý mua sắm đa sàn",
  description: "Tìm, so sánh giá trên nhiều sàn và phối outfit trên hình nhân.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#faf9f6" },
    { media: "(prefers-color-scheme: dark)", color: "#121211" },
  ],
};

/**
 * Vỏ chung mọi tab: thanh trên cùng nằm Ở LAYOUT → không dựng lại khi chuyển trang. Body là cột flex cao
 * đúng màn hình; .momo-page chiếm phần còn lại và tự cuộn. Nội dung trang đổi qua <ViewTransition>.
 * Layout KHÔNG đọc cookie/header → vỏ trang vẫn prerender tĩnh (Cache Components).
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="vi" suppressHydrationWarning className={`${serif.variable} ${sans.variable} h-full antialiased`}>
      <body className="flex h-dvh flex-col overflow-hidden font-sans">
        <script dangerouslySetInnerHTML={{ __html: ROOM_BOOT_SCRIPT }} />
        <Providers>
          <Topbar />
          <ViewTransition default="room-swap">
            <div className="momo-page">{children}</div>
          </ViewTransition>
        </Providers>
      </body>
    </html>
  );
}
