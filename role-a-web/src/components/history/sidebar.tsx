"use client";
/**
 * Ngăn lịch sử (A6): nhóm Ghim / Hôm nay / 7 ngày / Cũ hơn, ghim, đổi tên, xóa, tìm kiếm.
 * Editorial: nền đá nhạt, viền phải hairline, mục chỉ là chữ. Desktop: thu gọn được; mobile: ngăn kéo trượt.
 */
import { Pencil, Pin, PinOff, Plus, Search, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { groupHistory, type HistoryItem } from "@/lib/history";
import { cn } from "@/lib/utils";

interface Props {
  items: HistoryItem[];
  activeId: string | null;
  guest: boolean;
  /** Ngăn kéo trên mobile đang mở */
  open: boolean;
  /** Desktop: thu gọn ngăn lịch sử (nút ở thanh trên cùng) */
  collapsed?: boolean;
  onClose: () => void;
  onNew: () => void;
  onRename: (id: string, title: string) => void;
  onTogglePin: (id: string, pinned: boolean) => void;
  onDelete: (id: string) => void;
}

const rowAction =
  "grid size-7 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-surface hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring [&_svg]:size-3.5";

export function HistorySidebar({ items, activeId, guest, open, collapsed = false, onClose, onNew, onRename, onTogglePin, onDelete }: Props) {
  const t = useTranslations("history");
  const ta = useTranslations("app");
  const [q, setQ] = useState("");
  const groups = groupHistory(items, new Date(), q);
  const sections: [string, HistoryItem[]][] = [
    [t("pinned"), groups.pinned],
    [t("today"), groups.today],
    [t("week"), groups.week],
    [t("older"), groups.older],
  ];

  return (
    <>
      {open && <div className="fixed inset-0 top-[var(--topbar-h)] z-30 bg-black/25 lg:hidden" onClick={onClose} aria-hidden />}
      <aside
        className={cn(
          "fixed bottom-0 left-0 top-[var(--topbar-h)] z-40 flex w-72 shrink-0 flex-col overflow-hidden border-r border-hairline bg-subtle",
          "transition-[transform,width,border-color] duration-300 ease-[cubic-bezier(0.22,1,0.36,1)]",
          "lg:static lg:z-auto lg:translate-x-0",
          open ? "translate-x-0" : "-translate-x-full",
          collapsed && "lg:w-0 lg:border-transparent",
        )}
        aria-label={ta("history")}
        aria-hidden={collapsed && !open ? true : undefined}
        inert={collapsed && !open ? true : undefined}
      >
        <div className="flex w-72 min-w-72 flex-1 flex-col overflow-hidden">
          <div className="flex items-center gap-2 px-4 pb-3 pt-4">
            <button
              type="button"
              onClick={onNew}
              className="editorial-pill h-10 flex-1 justify-center px-4 text-[13px] font-semibold focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring"
            >
              <Plus className="size-4" strokeWidth={1.8} /> {ta("newChat")}
            </button>
            <button type="button" className={cn(rowAction, "size-9 lg:hidden")} onClick={onClose} aria-label={ta("close")}>
              <X />
            </button>
          </div>
          <label className="relative mx-4 mb-3 block">
            <Search className="pointer-events-none absolute left-0 top-1/2 size-3.5 -translate-y-1/2 text-muted-foreground" strokeWidth={1.8} />
            <input
              value={q}
              onChange={(e) => setQ(e.target.value)}
              placeholder={t("search")}
              aria-label={t("search")}
              className="h-9 w-full border-b border-hairline bg-transparent pl-6 text-[13px] text-foreground outline-none transition-colors placeholder:text-muted-foreground focus:border-foreground"
            />
          </label>
          <nav className="scroll-thin flex-1 overflow-y-auto px-2 pb-4">
            {items.length === 0 && <p className="px-3 py-8 text-center text-[13px] text-muted-foreground">{t("empty")}</p>}
            {sections.map(([label, list]) =>
              list.length ? (
                <section key={label} className="mb-4">
                  <h3 className="eyebrow-label px-3 pb-1.5 pt-2 text-[10px]">{label}</h3>
                  <ul>
                    {list.map((it) => {
                      const active = it.id === activeId;
                      return (
                        <li key={it.id} className={cn("group relative flex items-center rounded-lg transition-colors", active ? "bg-surface" : "hover:bg-surface/60")}>
                          <Link
                            href={`/c/${it.id}`}
                            onClick={onClose}
                            aria-current={active ? "page" : undefined}
                            className={cn(
                              "min-w-0 flex-1 truncate px-3 py-2 text-[13.5px] leading-snug transition-colors",
                              active ? "font-medium text-foreground" : "text-muted-foreground group-hover:text-foreground",
                            )}
                            title={it.title}
                          >
                            {it.title}
                          </Link>
                          <div className="flex shrink-0 pr-1 opacity-100 lg:opacity-0 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100">
                            <button
                              type="button"
                              className={rowAction}
                              aria-label={t("rename")}
                              onClick={() => {
                                const title = window.prompt(t("renamePrompt"), it.title)?.trim();
                                if (title) onRename(it.id, title.slice(0, 120));
                              }}
                            >
                              <Pencil />
                            </button>
                            <button type="button" className={rowAction} aria-label={it.pinned ? t("unpin") : t("pin")} onClick={() => onTogglePin(it.id, !it.pinned)}>
                              {it.pinned ? <PinOff /> : <Pin />}
                            </button>
                            <button
                              type="button"
                              className={rowAction}
                              aria-label={t("delete")}
                              onClick={() => {
                                if (window.confirm(t("confirmDelete"))) onDelete(it.id);
                              }}
                            >
                              <Trash2 />
                            </button>
                          </div>
                        </li>
                      );
                    })}
                  </ul>
                </section>
              ) : null,
            )}
          </nav>
          {guest && (
            <Link href="/login" className="mx-4 mb-4 border-t border-hairline pt-3 text-xs leading-relaxed text-muted-foreground transition-colors hover:text-foreground">
              {t("guestHint")} →
            </Link>
          )}
        </div>
      </aside>
    </>
  );
}
