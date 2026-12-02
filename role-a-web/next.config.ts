import type { NextConfig } from "next";

const nextConfig: NextConfig = {
  // Gói server tối giản trong .next/standalone → image Docker nhỏ (Railway / docker compose). Vercel bỏ qua tùy chọn này.
  output: "standalone",
  poweredByHeader: false,
  cacheComponents: true,
  partialPrefetching: true,
};

export default nextConfig;
