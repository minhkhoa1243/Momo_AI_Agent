"use client";
/** Viên nang nhập nổi + hàng chip tiêu chí ngay phía trên (Overview §5). Enter gửi, Shift+Enter xuống dòng. */
import { ArrowUp, ImagePlus, Square, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useRef, useState, type CSSProperties } from "react";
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

  const canSend = Boolean(text.trim() || imageData) && !readingImage && !disabled;

  return (
    <div className="relative mx-auto w-full max-w-3xl px-3 pb-4 sm:px-6 sm:pb-5">
      <div className="scroll-none -mx-1 mb-2.5 flex gap-1.5 overflow-x-auto px-1 py-0.5" role="group" aria-label={tc("label")}>
        {CHIPS.map((c) => (
          <Chip key={c} active={chips.includes(c)} onClick={() => onToggleChip(c)} className="h-7 px-3 text-xs">
            {tc(c)}
          </Chip>
        ))}
      </div>
      {imageError && <p className="mb-2 px-2 text-sm text-destructive" role="alert">{imageError}</p>}
      <form
        className="capsule flex flex-col"
        onSubmit={(e) => {
          e.preventDefault();
          submit();
        }}
      >
        {imageData && (
          <div className="flex items-center gap-3 px-3 pt-3 text-xs text-muted-foreground">
            {/* eslint-disable-next-line @next/next/no-img-element */}
            <img src={imageData} alt={t("imagePreview")} className="aspect-[3/4] w-11 rounded-lg border border-hairline object-cover" />
            <span className="flex-1">{t("imagePreview")}</span>
            <button
              type="button"
              disabled={readingImage}
              onClick={() => setImageData(undefined)}
              aria-label={t("removeImage")}
              className="grid size-7 place-items-center rounded-full transition-colors hover:bg-subtle hover:text-foreground disabled:opacity-40 [&_svg]:size-3.5"
            >
              <X />
            </button>
          </div>
        )}
        <div className="flex items-end gap-1 p-2">
          <input ref={fileInput} type="file" accept="image/jpeg,image/png,image/webp" hidden onChange={(event) => {
            const file = event.currentTarget.files?.[0];
            event.currentTarget.value = "";
            if (file) void attach(file);
          }} />
          <button
            type="button"
            className="grid size-10 shrink-0 place-items-center rounded-full text-muted-foreground transition-colors hover:bg-subtle hover:text-foreground focus-visible:outline-none focus-visible:ring-1 focus-visible:ring-ring disabled:opacity-40 [&_svg]:size-[18px]"
            aria-label={t("attach")}
            title={t("attach")}
            disabled={streaming || disabled || readingImage}
            onClick={() => fileInput.current?.click()}
          >
            <ImagePlus strokeWidth={1.6} />
          </button>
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
            className="max-h-44 min-h-10 flex-1 resize-none bg-transparent px-1.5 py-2.5 text-base leading-relaxed outline-none placeholder:text-muted-foreground sm:text-[15px]"
            style={{ fieldSizing: "content" } as CSSProperties}
            disabled={disabled}
          />
          {streaming ? (
            <button
              type="button"
              onClick={onStop}
              aria-label={t("stop")}
              className="grid size-10 shrink-0 place-items-center rounded-full border border-hairline bg-subtle text-foreground transition-colors hover:border-foreground [&_svg]:size-3.5"
            >
              <Square className="fill-current" />
            </button>
          ) : (
            <button
              type="submit"
              disabled={!canSend}
              aria-label={t("send")}
              className="grid size-10 shrink-0 place-items-center rounded-full bg-[var(--accent-primary)] text-[var(--bg-surface)] transition-opacity hover:opacity-85 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2 focus-visible:ring-offset-surface disabled:opacity-25 [&_svg]:size-[18px]"
            >
              <ArrowUp strokeWidth={2} />
            </button>
          )}
        </div>
      </form>
    </div>
  );
}
