import type { Metadata, Viewport } from "next";
import { Providers } from "@/components/providers";
import { Topbar } from "@/components/shell/glass-topbar";
import { ROOM_BOOT_SCRIPT } from "@/components/shell/rooms";
import "./globals.css";

export const metadata: Metadata = {
  title: "MOMO — Trợ lý mua sắm đa sàn",
  description: "Tìm, so sánh giá trên nhiều sàn và phối outfit trên hình nhân.",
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
    <html lang="vi" suppressHydrationWarning className="h-full antialiased">
      <body className="flex h-dvh flex-col overflow-hidden font-sans">
        <script dangerouslySetInnerHTML={{ __html: ROOM_BOOT_SCRIPT }} />
        <Providers>
          <Topbar />
          <div className="momo-page">{children}</div>
        </Providers>
      </body>
    </html>
  );
}
