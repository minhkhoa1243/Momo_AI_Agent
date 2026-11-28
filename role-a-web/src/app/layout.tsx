import type { Metadata, Viewport } from "next";
import { Be_Vietnam_Pro } from "next/font/google";
import { Providers } from "@/components/providers";
import "./globals.css";

// Font có đủ dấu tiếng Việt (Geist mặc định của create-next-app không có subset vietnamese)
const font = Be_Vietnam_Pro({ subsets: ["latin", "vietnamese"], weight: ["400", "500", "600", "700"], variable: "--font-app" });

export const metadata: Metadata = {
  title: "MOMO — Trợ lý mua sắm đa sàn",
  description: "Tìm, so sánh giá trên nhiều sàn và phối outfit trên hình nhân.",
};

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  themeColor: [
    { media: "(prefers-color-scheme: light)", color: "#ffffff" },
    { media: "(prefers-color-scheme: dark)", color: "#0b0b0d" },
  ],
};

// Layout KHÔNG đọc cookie/header → cả vỏ trang prerender tĩnh (Cache Components). Dữ liệu theo phiên nạp ở client.
export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="vi" suppressHydrationWarning className={`${font.variable} h-full antialiased`}>
      <body className="h-full font-sans">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
