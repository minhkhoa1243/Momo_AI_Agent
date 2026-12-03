"use client";
/** Thanh lịch sử (A6): nhóm Hôm nay / 7 ngày / Cũ hơn, ghim, đổi tên, xóa, tìm kiếm. Mobile: ngăn kéo trượt. */
import { MessageSquarePlus, Pencil, Pin, PinOff, Search, Trash2, X } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
import { groupHistory, type HistoryItem } from "@/lib/history";
import { cn } from "@/lib/utils";

interface Props {
  items: HistoryItem[];
  activeId: string | null;
  guest: boolean;
  open?: boolean;
  onClose: () => void;
  onNew: () => void;
  onRename: (id: string, title: string) => void;
  onTogglePin: (id: string, pinned: boolean) => void;
  onDelete: (id: string) => void;
}

export function HistorySidebar({ items, activeId, guest, open, onClose, onNew, onRename, onTogglePin, onDelete }: Props) {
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
      {open && <div className="absolute inset-0 z-30 bg-[var(--scrim)] lg:hidden" onClick={onClose} aria-hidden />}
      <aside id="chat-history"
        className={cn(
          "chat-history absolute inset-y-0 left-0 z-40 w-64 max-w-[85vw] shrink-0 flex-col border-r border-border bg-sidebar lg:static lg:z-auto",
          open === true ? "flex" : open === false ? "hidden" : "hidden lg:flex",
        )}
        aria-label={ta("history")}
      >
        <div className="flex items-center gap-2 p-3">
          <Button className="flex-1" onClick={onNew}>
            <MessageSquarePlus /> {ta("newChat")}
          </Button>
          <Button variant="ghost" size="icon" onClick={onClose} aria-label={ta("close")}>
            <X />
          </Button>
        </div>
        <div className="relative px-3 pb-2">
          <Search className="pointer-events-none absolute left-6 top-3 size-4 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={t("search")} className="h-9 rounded-full pl-9" aria-label={t("search")} />
        </div>
        <nav className="scroll-thin flex-1 overflow-y-auto px-2 pb-3">
          {items.length === 0 && <p className="px-2 py-6 text-center text-sm text-muted-foreground">{t("empty")}</p>}
          {sections.map(([label, list]) =>
            list.length ? (
              <section key={label} className="mb-3">
                <h3 className="eyebrow-label px-3 py-1.5 text-[9.5px]">{label}</h3>
                <ul>
                  {list.map((it) => (
                    <li key={it.id} className={cn("group flex items-center rounded-2xl transition-colors", it.id === activeId ? "surface-pill" : "hover:bg-accent")}>
                      <Link href={`/c/${it.id}`} onClick={onClose} className="min-w-0 flex-1 truncate px-3 py-2 text-sm" title={it.title}>
                        {it.title}
                      </Link>
                      <div className="flex shrink-0 opacity-100 lg:opacity-0 lg:group-hover:opacity-100 lg:group-focus-within:opacity-100">
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={t("rename")}
                          onClick={() => {
                            const title = window.prompt(t("renamePrompt"), it.title)?.trim();
                            if (title) onRename(it.id, title.slice(0, 120));
                          }}
                        >
                          <Pencil />
                        </Button>
                        <Button variant="ghost" size="icon-sm" aria-label={it.pinned ? t("unpin") : t("pin")} onClick={() => onTogglePin(it.id, !it.pinned)}>
                          {it.pinned ? <PinOff /> : <Pin />}
                        </Button>
                        <Button
                          variant="ghost"
                          size="icon-sm"
                          aria-label={t("delete")}
                          onClick={() => {
                            if (window.confirm(t("confirmDelete"))) onDelete(it.id);
                          }}
                        >
                          <Trash2 />
                        </Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            ) : null,
          )}
        </nav>
        {guest && (
          <Link href="/login" className="surface-pill m-3 rounded-2xl px-3.5 py-2.5 text-xs text-secondary-foreground transition-transform hover:-translate-y-px">
            {t("guestHint")}
          </Link>
        )}
      </aside>
    </>
  );
}
