"use client";
/**
 * Bảng phối đồ (lookbook) — vẽ outfit bằng HTML thay vì dùng ảnh PNG flat-lay của C, vì mỗi món phải là
 * một phần tử riêng: hover (máy tính) hoặc chạm (điện thoại) vào món nào thì hiện thẻ có link mua món đó.
 *
 * Bố cục dọc như ảnh chụp flat-lay: phụ kiện → áo khoác/áo → đầm → túi + quần → giày.
 * Ảnh sản phẩm thường có nền trắng → mix-blend-multiply để hòa vào "giấy" của bảng.
 */
import { ExternalLink, Lock, Unlock } from "lucide-react";
import { useTranslations } from "next-intl";
import { useState } from "react";
import { boardRows, type BoardPiece } from "@/lib/studio-board";
import { cn, formatVnd } from "@/lib/utils";

interface LookbookProps {
  pieces: BoardPiece[];
  /** Bấm "Giữ món này"/"Bỏ giữ" trong thẻ hover. Không truyền → ẩn nút. */
  onToggleLock?: (piece: BoardPiece) => void;
}

export function Lookbook({ pieces, onToggleLock }: LookbookProps) {
  const rows = boardRows(pieces);
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-1 px-5 pb-6 pt-2">
      {rows.map((row, r) => (
        <div key={r} className="flex min-h-0 items-center justify-center gap-3" style={{ flex: `${row.weight} 1 0%` }}>
          {row.pieces.map((p, n) => (
            <Piece
              key={p.key}
              piece={p}
              align={row.pieces.length === 1 ? "center" : n === 0 ? "start" : "end"}
              above={r >= rows.length / 2}
              small={p.slot === "bags" && row.pieces.length > 1}
              onToggleLock={onToggleLock}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

function Piece({
  piece,
  align,
  above,
  small,
  onToggleLock,
}: {
  piece: BoardPiece;
  align: "start" | "center" | "end";
  above: boolean;
  small: boolean;
  onToggleLock?: (piece: BoardPiece) => void;
}) {
  const t = useTranslations("studio");
  const tc = useTranslations("categories");
  const ts = useTranslations("sources");
  const [broken, setBroken] = useState(false);
  const label = piece.title ?? `${tc(piece.slot)}${piece.color ? ` · ${piece.color}` : ""}`;
  const sourceName = piece.source ? (ts.has(piece.source) ? ts(piece.source) : piece.source) : null;

  return (
    // tabIndex: chạm trên điện thoại = focus → thẻ hiện (focus-within); chạm chỗ khác = ẩn
    <div
      tabIndex={0}
      aria-label={label}
      className={cn(
        "group/piece relative flex h-full min-w-0 items-center justify-center rounded-2xl outline-none focus-visible:ring-2 focus-visible:ring-plum",
        small ? "basis-[38%]" : "flex-1",
      )}
    >
      {/* Khung ôm sát ảnh → nhãn giá / "Giữ lại" bám góc món đồ thay vì mép hàng */}
      <span className="relative flex h-full max-w-full items-center justify-center">
        {piece.image && !broken ? (
          // eslint-disable-next-line @next/next/no-img-element
          <img
            src={piece.image}
            alt=""
            onError={() => setBroken(true)}
            className="max-h-full max-w-full rounded-xl object-contain mix-blend-multiply drop-shadow-[0_10px_12px_rgba(26,20,31,0.18)] transition-transform duration-300 group-hover/piece:scale-[1.04] group-focus-within/piece:scale-[1.04]"
          />
        ) : (
          <span
            className="flex aspect-square h-3/4 max-h-28 items-center justify-center rounded-2xl text-[11px] font-medium text-ink/70"
            style={{ background: piece.color ? `color-mix(in srgb, ${cssColor(piece.color)} 35%, #e9e4df)` : "#e9e4df" }}
          >
            {tc(piece.slot)}
          </span>
        )}
        {piece.locked && (
          <span className="absolute -left-1 top-1 inline-flex items-center gap-1 rounded-full bg-ink/85 px-1.5 py-0.5 text-[10px] font-medium text-white">
            <Lock className="size-2.5" /> {t("kept")}
          </span>
        )}
        {piece.price != null && !piece.owned && (
          <span className="absolute -right-2 bottom-1 whitespace-nowrap rounded-full bg-white/90 px-1.5 py-0.5 text-[10px] font-semibold text-ink shadow-sm">{formatVnd(piece.price)}</span>
        )}
      </span>

      {/* Thẻ hover: link mua + giữ món */}
      <div
        role="tooltip"
        className={cn(
          "invisible absolute z-20 w-56 rounded-xl border border-black/5 bg-white/95 p-3 text-left text-ink opacity-0 shadow-xl backdrop-blur transition-all duration-150",
          "group-hover/piece:visible group-hover/piece:opacity-100 group-focus-within/piece:visible group-focus-within/piece:opacity-100",
          above ? "bottom-1/2 mb-2" : "top-1/2 mt-2",
          align === "start" ? "left-0" : align === "end" ? "right-0" : "left-1/2 -translate-x-1/2",
        )}
      >
        <p className="text-[10px] font-semibold uppercase tracking-wider text-plum">
          {tc(piece.slot)}
          {sourceName ? ` · ${sourceName}` : ""}
        </p>
        <p className="mt-0.5 line-clamp-2 text-sm font-medium leading-snug">{label}</p>
        {piece.owned ? (
          <p className="mt-2 text-xs text-[#6e6273]">{t("owned")}</p>
        ) : piece.url ? (
          <a
            href={piece.url}
            target="_blank"
            rel="noopener noreferrer sponsored"
            className="bg-brand-gradient mt-2 flex items-center justify-between gap-2 rounded-lg px-2.5 py-1.5 text-xs font-semibold text-white hover:opacity-90"
          >
            <span>{piece.price != null ? formatVnd(piece.price) : t("buy")}</span>
            <span className="inline-flex min-w-0 items-center gap-1 truncate">
              {sourceName ? t("buyOn", { source: sourceName }) : t("buy")} <ExternalLink className="size-3 shrink-0" />
            </span>
          </a>
        ) : (
          <p className="mt-2 text-xs text-[#6e6273]">{piece.locked ? t("keptHint") : t("noLink")}</p>
        )}
        {onToggleLock && (
          <button
            type="button"
            onClick={() => onToggleLock(piece)}
            className="mt-1.5 inline-flex w-full items-center justify-center gap-1 rounded-lg border border-black/10 px-2 py-1 text-xs font-medium hover:bg-black/5"
          >
            {piece.locked ? <Unlock className="size-3" /> : <Lock className="size-3" />}
            {piece.locked ? t("unlock") : t("lock")}
          </button>
        )}
      </div>
    </div>
  );
}

const NAMED: Record<string, string> = {
  white: "#f2f2ee", black: "#1f1f22", denim: "#4b6991", navy: "#1e2a4a", olive: "#696e37", beige: "#d8c3a5",
  cream: "#efe6d2", brown: "#7a5236", gray: "#8a8a8f", grey: "#8a8a8f", red: "#b60e0e", pink: "#e8a0b4", yellow: "#e9c46a",
};
function cssColor(c: string): string {
  return NAMED[c.toLowerCase()] ?? (/^#[0-9a-f]{6}$/i.test(c) ? c : "#b9b1a8");
}
