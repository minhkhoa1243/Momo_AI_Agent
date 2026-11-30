"use client";
/** Ô nhập + hàng chip tiêu chí ngay trên ô nhập (Overview §5). Enter gửi, Shift+Enter xuống dòng. */
import { ArrowUp, ImagePlus, Square } from "lucide-react";
import { useTranslations } from "next-intl";
import Link from "next/link";
import { useState, type CSSProperties } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { Chip } from "@/components/ui/misc";
import { CHIPS, type Chip as ChipId } from "@/lib/contracts/product";

interface Props {
  chips: ChipId[];
  onToggleChip: (c: ChipId) => void;
  onSend: (text: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export function Composer({ chips, onToggleChip, onSend, onStop, streaming, disabled }: Props) {
  const t = useTranslations("chat");
  const tc = useTranslations("chips");
  const [text, setText] = useState("");

  function submit() {
    if (!text.trim() || streaming || disabled) return;
    onSend(text);
    setText("");
  }

  return (
    <div className="relative mx-auto w-full max-w-3xl px-3 pb-3 sm:px-4">
      <div className="scroll-thin -mx-1 mb-2 flex gap-2 overflow-x-auto px-1 py-1" role="group" aria-label={tc("label")}>
        {CHIPS.map((c) => (
          <Chip key={c} active={chips.includes(c)} onClick={() => onToggleChip(c)}>
            {tc(c)}
          </Chip>
        ))}
      </div>
      <form
        className="glass-strong flex items-end gap-1.5 rounded-[28px] p-2 transition-shadow focus-within:ring-2 focus-within:ring-ring/60"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <Link href="/studio" className={`${buttonVariants({ variant: "ghost", size: "icon" })} text-muted-foreground hover:text-foreground`} aria-label={t("attach")} title={t("attach")}>
          <ImagePlus />
        </Link>
        <textarea
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
              e.preventDefault();
              submit();
            }
          }}
          rows={1}
          maxLength={2000}
          placeholder={t("placeholder")}
          aria-label={t("placeholder")}
          className="max-h-40 min-h-10 flex-1 resize-none bg-transparent px-1 py-2.5 text-base outline-none placeholder:text-muted-foreground sm:text-sm"
          style={{ fieldSizing: "content" } as CSSProperties}
          disabled={disabled}
        />
        {streaming ? (
          <Button size="icon" variant="secondary" onClick={onStop} aria-label={t("stop")}>
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button size="icon" type="submit" disabled={!text.trim() || disabled} aria-label={t("send")}>
            <ArrowUp />
          </Button>
        )}
      </form>
    </div>
  );
}
