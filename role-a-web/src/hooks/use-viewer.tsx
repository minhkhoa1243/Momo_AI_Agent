"use client";
/** Người dùng hiện tại (gọi /api/me 1 lần, làm mới sau đăng nhập/đăng xuất). */
import { createContext, use, useCallback, useEffect, useMemo, useState, type ReactNode } from "react";
import { api } from "@/lib/api-client";

export interface ViewerInfo {
  viewer: { kind: "user"; email: string | null; name: string | null; provider: string } | { kind: "guest" };
  auth: "supabase" | "dev" | "none";
  limits: { guestDailySearches: number; guestDailyOutfits: number };
}

interface Ctx {
  info: ViewerInfo | null;
  refresh: () => Promise<void>;
}

const ViewerContext = createContext<Ctx>({ info: null, refresh: async () => {} });

export function ViewerProvider({ children }: { children: ReactNode }) {
  const [info, setInfo] = useState<ViewerInfo | null>(null);
  const refresh = useCallback(async () => {
    try {
      setInfo(await api<ViewerInfo>("/api/me", { cache: "no-store" }));
    } catch {
      setInfo({ viewer: { kind: "guest" }, auth: "none", limits: { guestDailySearches: 10, guestDailyOutfits: 1 } });
    }
  }, []);
  useEffect(() => {
    let alive = true;
    api<ViewerInfo>("/api/me", { cache: "no-store" })
      .then((v) => alive && setInfo(v))
      .catch(() => alive && setInfo({ viewer: { kind: "guest" }, auth: "none", limits: { guestDailySearches: 10, guestDailyOutfits: 1 } }));
    return () => {
      alive = false;
    };
  }, []);
  const value = useMemo(() => ({ info, refresh }), [info, refresh]);
  return <ViewerContext value={value}>{children}</ViewerContext>;
}

export function useViewer() {
  return use(ViewerContext);
}

export function isUser(info: ViewerInfo | null): boolean {
  return info?.viewer.kind === "user";
}
