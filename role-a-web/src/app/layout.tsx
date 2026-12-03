import type { Metadata, Viewport } from "next";
import { Space_Grotesk } from "next/font/google";
import { Suspense } from "react";
import { ChatHost } from "@/components/chat/chat-host";
import { Providers } from "@/components/providers";
import { Topbar } from "@/components/shell/glass-topbar";
import { ROOM_BOOT_SCRIPT } from "@/components/shell/rooms";
import "./globals.css";

// Font chữ logo theo bản thiết kế ViseShoper (chỉ dùng cho wordmark). next/font tự host, có dấu tiếng Việt.
const brandFont = Space_Grotesk({
  subsets: ["latin", "latin-ext", "vietnamese"],
  weight: "600",
  display: "swap",
  variable: "--font-brand-family",
});

export const metadata: Metadata = {
  title: "ViseShoper — Trợ lý mua sắm đa sàn",
  applicationName: "ViseShoper",
  description: "Tìm, so sánh giá trên nhiều sàn và phối outfit trong Style Studio.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#f5f6f8" },
    { media: "(prefers-color-scheme: dark)", color: "#171a21" },
  ],
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="vi" suppressHydrationWarning className={`${brandFont.variable} h-full antialiased`}>
      <body className="flex h-dvh flex-col overflow-hidden font-sans">
        <script dangerouslySetInnerHTML={{ __html: ROOM_BOOT_SCRIPT }} />
        <Providers>
          <Topbar />
          <div className="momo-page">
            {children}
            <Suspense>
              <ChatHost />
            </Suspense>
          </div>
        </Providers>
      </body>
    </html>
  );
}
