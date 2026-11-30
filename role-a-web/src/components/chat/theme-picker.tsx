"use client";
/** Chọn theme cho cuộc trò chuyện (A13, P1): 9 bộ có sẵn + màu tùy chọn + biệt danh trợ lý. */
import { Palette } from "lucide-react";
import { useLocale, useTranslations } from "next-intl";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/misc";
import { PRESETS, type ThemeSetting } from "@/lib/theme";
import { cn } from "@/lib/utils";

export function ThemePicker({ value, onChange }: { value: ThemeSetting | null; onChange: (v: ThemeSetting) => void }) {
  const t = useTranslations("theme");
  const locale = useLocale() as "vi" | "en";
  const [open, setOpen] = useState(false);
  const current = value ?? { preset: "default" };

  return (
    <div className="relative">
      <Button variant="ghost" size="icon-sm" onClick={() => setOpen((o) => !o)} aria-label={t("chatTheme")} aria-expanded={open}>
        <Palette />
      </Button>
      {open && (
        <div className="glass-strong animate-glass-rise absolute right-0 top-10 z-50 w-80 rounded-3xl p-4">
          <p className="eyebrow-label mb-3">{t("chatTheme")}</p>
          <div className="grid grid-cols-6 gap-2">
            {PRESETS.map((p) => (
              <button
                key={p.id}
                type="button"
                title={p.name[locale]}
                aria-label={p.name[locale]}
                aria-pressed={current.preset === p.id}
                onClick={() => onChange({ ...current, preset: p.id })}
                className={cn("size-10 rounded-full border-2 shadow-[inset_0_1px_0_rgba(255,255,255,0.35),0_4px_10px_-4px_rgba(0,0,0,0.3)] transition-transform hover:scale-105", current.preset === p.id ? "border-ring" : "border-white/60")}
                style={{ background: `linear-gradient(135deg, ${p.from}, ${p.to})` }}
              />
            ))}
            <label className={cn("relative size-10 cursor-pointer rounded-full border-2", current.preset === "custom" ? "border-ring" : "border-border")} title={t("custom")}>
              <input
                type="color"
                aria-label={t("custom")}
                value={current.bubble ?? "#2563eb"}
                onChange={(e) => onChange({ ...current, preset: "custom", bubble: e.target.value })}
                className="absolute inset-0 size-full cursor-pointer opacity-0"
              />
              <span className="block size-full rounded-full" style={{ background: current.bubble ?? "conic-gradient(red,yellow,lime,cyan,blue,magenta,red)" }} />
            </label>
          </div>
          <label className="mt-3 block text-xs text-muted-foreground">
            {t("nickname")}
            <Input
              className="mt-1 h-9"
              maxLength={40}
              defaultValue={current.agentNickname ?? ""}
              onBlur={(e) => onChange({ ...current, agentNickname: e.target.value.trim() || undefined })}
            />
          </label>
          <p className="mt-2 text-[11px] text-muted-foreground">{t("contrastNote")}</p>
        </div>
      )}
    </div>
  );
}
