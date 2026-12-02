"use client";
/** Ô nhập + hàng chip tiêu chí ngay trên ô nhập (Overview §5). Enter gửi, Shift+Enter xuống dòng. */
import { ArrowUp, ImagePlus, Square, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState, type CSSProperties } from "react";
import { Button } from "@/components/ui/button";
import { Chip } from "@/components/ui/misc";
import { CHAT_IMAGE_MAX_LENGTH } from "@/lib/contracts/chat-image";
import { CHIPS, type Chip as ChipId } from "@/lib/contracts/product";

interface Props {
  chips: ChipId[];
  onToggleChip: (c: ChipId) => void;
  onSend: (text: string, imageData?: string) => void;
  onStop: () => void;
  streaming: boolean;
  disabled?: boolean;
}

export function Composer({ chips, onToggleChip, onSend, onStop, streaming, disabled }: Props) {
  const t = useTranslations("chat");
  const tc = useTranslations("chips");
  const [text, setText] = useState("");
  const [imageData, setImageData] = useState<string>();
  const [readingImage, setReadingImage] = useState(false);
  const [imageError, setImageError] = useState("");
  const fileInput = useRef<HTMLInputElement>(null);

  async function attach(file: File) {
    setImageError("");
    if (!["image/jpeg", "image/png", "image/webp"].includes(file.type) || file.size > 12 * 1024 * 1024) {
      setImageError(t("imageFileLimit"));
      return;
    }
    setReadingImage(true);
    const url = URL.createObjectURL(file);
    try {
      const image = new Image();
      image.src = url;
      await image.decode();
      const scale = Math.min(1, 1024 / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const context = canvas.getContext("2d");
      if (!context) throw new Error("Canvas unavailable");
      context.fillStyle = "#fff";
      context.fillRect(0, 0, canvas.width, canvas.height);
      context.drawImage(image, 0, 0, canvas.width, canvas.height);
      let compressed = canvas.toDataURL("image/jpeg", 0.86);
      if (compressed.length > CHAT_IMAGE_MAX_LENGTH) compressed = canvas.toDataURL("image/jpeg", 0.66);
      if (compressed.length > CHAT_IMAGE_MAX_LENGTH) {
        setImageError(t("imageFileLimit"));
        return;
      }
      setImageData(compressed);
    } catch {
      setImageError(t("imageReadError"));
    } finally {
      URL.revokeObjectURL(url);
      setReadingImage(false);
    }
  }

  function submit() {
    if ((!text.trim() && !imageData) || readingImage || streaming || disabled) return;
    onSend(text.trim() || t("imageSearchPrompt"), imageData);
    setText("");
    setImageData(undefined);
    setImageError("");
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
      {imageData && (
        <div className="mb-2 flex items-center gap-2 rounded-2xl bg-muted/60 p-2 text-xs">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img src={imageData} alt={t("imagePreview")} className="size-12 rounded-lg object-cover" />
          <span className="flex-1">{t("imagePreview")}</span>
          <Button type="button" variant="ghost" size="icon-sm" disabled={readingImage} onClick={() => setImageData(undefined)} aria-label={t("removeImage")}><X /></Button>
        </div>
      )}
      {imageError && <p className="mb-2 px-2 text-sm text-destructive" role="alert">{imageError}</p>}
      <form
        className="glass-strong flex items-end gap-1.5 rounded-[28px] p-2 transition-shadow focus-within:ring-2 focus-within:ring-ring/60"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => {
          const file = event.currentTarget.files?.[0];
          event.currentTarget.value = "";
          if (file) void attach(file);
        }} />
        <Button type="button" variant="ghost" size="icon" className="text-muted-foreground hover:text-foreground" aria-label={t("attach")} title={t("attach")} disabled={streaming || disabled || readingImage} onClick={() => fileInput.current?.click()}>
          <ImagePlus />
        </Button>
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
          <Button size="icon" type="button" variant="secondary" onClick={onStop} aria-label={t("stop")}>
            <Square className="fill-current" />
          </Button>
        ) : (
          <Button size="icon" type="submit" disabled={(!text.trim() && !imageData) || readingImage || disabled} aria-label={t("send")}>
            <ArrowUp />
          </Button>
        )}
      </form>
    </div>
  );
}
