import type { Metadata, Viewport } from "next";
import { DM_Mono, Manrope, Playfair_Display } from "next/font/google";
import { ViewTransition } from "react";
import { Providers } from "@/components/providers";
import { GlassTopbar } from "@/components/shell/glass-topbar";
import { ROOM_BOOT_SCRIPT } from "@/components/shell/rooms";
import "./globals.css";

// Cùng bộ chữ với Style Studio: Manrope (có subset tiếng Việt), Playfair Display cho tiêu đề, DM Mono cho nhãn nhỏ
const font = Manrope({ subsets: ["latin", "vietnamese"], weight: ["400", "500", "600", "700", "800"], variable: "--font-app" });
const display = Playfair_Display({ subsets: ["latin", "vietnamese"], weight: ["500", "600"], style: ["normal", "italic"], variable: "--font-display-serif" });
const mono = DM_Mono({ subsets: ["latin"], weight: ["400", "500"], variable: "--font-label-mono" });

export const metadata: Metadata = {
  title: "MOMO — Trợ lý mua sắm đa sàn",
  description: "Tìm, so sánh giá trên nhiều sàn và phối outfit trên hình nhân.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#eef0ea" },
    { media: "(prefers-color-scheme: dark)", color: "#121815" },
  ],
};

/**
 * Vỏ chung mọi tab: nền boutique (Blender) + thanh tab Liquid Glass cố định nằm Ở LAYOUT → không dựng lại khi
 * chuyển trang; chỉ nội dung trang đổi, qua <ViewTransition> (cross-fade + nhòe). Màu phòng chuyển dần bằng CSS.
 * Layout KHÔNG đọc cookie/header → vỏ trang vẫn prerender tĩnh (Cache Components).
 */
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="vi" suppressHydrationWarning className={`${font.variable} ${display.variable} ${mono.variable} h-full antialiased`}>
      <head>
        <link rel="preload" as="image" href="/blender-icons/chat-bubble-glass.webp" type="image/webp" fetchPriority="high" />
        <link rel="preload" as="image" href="/blender-icons/chat-lounge-3d.webp" type="image/webp" />
      </head>
      <body className="min-h-full font-sans">
        <script dangerouslySetInnerHTML={{ __html: ROOM_BOOT_SCRIPT }} />
        <div className="momo-ambient" aria-hidden>
          <div className="momo-ambient__room momo-ambient__room--studio" />
          <div className="momo-ambient__room momo-ambient__room--chat" />
          <div className="momo-ambient__room momo-ambient__room--saved" />
          <div className="momo-ambient__room momo-ambient__room--login" />
          <div className="momo-ambient__veil" />
        </div>
        <Providers>
          <GlassTopbar />
          <ViewTransition default="room-swap">
            <div className="momo-page">{children}</div>
          </ViewTransition>
        </Providers>
      </body>
    </html>
  );
}
