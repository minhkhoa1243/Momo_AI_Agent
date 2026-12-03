"use client";

import { ChevronLeft, ChevronRight } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { ProductInfoPort } from "./ports";
import { SearchLine } from "./SearchLine";
import type { OutfitItemData, OutfitSlot } from "./types";

export type GarmentBackdropSlotProps = {
  slot: OutfitSlot;
  compact?: boolean;
  sideLeft?: boolean;
  productInfoPort?: ProductInfoPort;
  getRecommendations: (slot: OutfitSlot, query: string) => OutfitItemData[];
  onRemoteSearch?: (query: string, slotOrZone: string) => Promise<OutfitItemData[]>;
  onSelect: (item: OutfitItemData) => void;
  onRotate: (direction: -1 | 1) => void;
  onRemove?: () => void;
};

function GarmentImage({ item, src, alt, className, style }: {
  item: OutfitItemData;
  src: string;
  alt: string;
  className: string;
  style?: CSSProperties;
}) {
  const t = useTranslations("styleStudio");
  const [index, setIndex] = useState(0);
  const direct = [...new Set([src, item.image, item.originalImage].filter((url): url is string => Boolean(url)))];
  const proxied = direct.filter((url) => /^https?:\/\//i.test(url))
    .map((url) => `/api/img-proxy?url=${encodeURIComponent(url)}`);
  const current = [...direct, ...proxied][index];
  return current
    ? <img src={current} alt={alt} className={className} style={style} onError={() => setIndex(index + 1)} />
    : <span className="garment-img-unavailable">{t("garmentImageUnavailable", { name: item.name })}</span>;
}

/**
 * Một món trên khung phối. Bấm 1 lần vào món để bật/tắt ô tìm món thay thế (không mở bằng hover).
 * Khi bật chỉ hiện bộ tìm kiếm và hai mũi tên đổi món; nút giỏ hàng nhỏ gọn luôn nằm ở góc món.
 */
export function GarmentBackdropSlot({
  slot,
  compact = false,
  sideLeft = false,
  productInfoPort,
  getRecommendations,
  onRemoteSearch,
  onSelect,
  onRotate,
  onRemove
}: GarmentBackdropSlotProps) {
  const t = useTranslations("styleStudio");
  const slotRef = useRef<HTMLElement>(null);
  const [isOpen, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [previewItem, setPreviewItem] = useState<OutfitItemData | null>(null);
  const [remoteItems, setRemoteItems] = useState<OutfitItemData[]>([]);
  const [isSearching, setIsSearching] = useState(false);

  const close = () => {
    setOpen(false);
    setPreviewItem(null);
  };

  useEffect(() => {
    if (!isOpen) return;
    const onOutside = (e: PointerEvent) => {
      if (!slotRef.current?.contains(e.target as Node)) {
        setOpen(false);
        setPreviewItem(null);
      }
    };
    document.addEventListener("pointerdown", onOutside);
    return () => document.removeEventListener("pointerdown", onOutside);
  }, [isOpen]);
  const localRecs = getRecommendations(slot, query);

  useEffect(() => {
    if (!onRemoteSearch || !isOpen) return;
    const trimmed = query.trim();
    let cancelled = false;
    const delay = trimmed.length === 0 ? 60 : 240;
    const timer = window.setTimeout(async () => {
      if (!cancelled) setIsSearching(true);
      try {
        const found = await onRemoteSearch(trimmed, slot.slotId);
        if (!cancelled) setRemoteItems(found);
      } finally {
        if (!cancelled) setIsSearching(false);
      }
    }, delay);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [isOpen, query, slot.slotId, onRemoteSearch]);

  const recommendations =
    remoteItems.length > 0
      ? [...remoteItems, ...localRecs.filter((l) => !remoteItems.some((r) => r.id === l.id))]
      : localRecs;
  const displayed = previewItem ?? slot.item;
  const imageKey = JSON.stringify([displayed.id, displayed.image, displayed.originalImage]);
  const tileTier = slot.tileTier ?? "top";
  const isUncutExternal =
    /^https?:\/\//i.test(displayed.image) && !displayed.image.includes("/product-cutouts/v4-");
  const garmentImgClass = isUncutExternal ? "garment-img garment-img--uncut" : "garment-img";

  const imgStyle = displayed.imageFilter
    ? { filter: `${displayed.imageFilter}` }
    : undefined;

  const handleSelect = (picked: OutfitItemData) => {
    onSelect(picked);
    setQuery("");
    close();
  };

  const quickActions = productInfoPort?.renderQuickActions?.({ item: slot.item, slot, isHovered: isOpen, viewSide: "front" });

  return (
    <article
      ref={slotRef}
      className={[
        "garment",
        `garment--tile-${tileTier}`,
        compact ? "garment--compact" : "",
        sideLeft ? "garment--side-left" : "",
        isOpen ? "garment--active" : "",
        previewItem ? "garment--previewing" : ""
      ]
        .filter(Boolean)
        .join(" ")}
      data-slot={slot.slotId}
      style={!compact && !sideLeft && slot.weight ? { flexGrow: slot.weight } : undefined}
      onKeyDown={(e) => {
        if (e.key === "Escape" && isOpen) {
          e.stopPropagation();
          close();
        }
      }}
    >

      <div className="garment-center">
        <button
          type="button"
          className="item-arrow item-arrow--left"
          aria-label={`Đổi ${slot.label} trước`}
          title={`Đổi ${slot.label}`}
          tabIndex={isOpen ? undefined : -1}
          onClick={(e) => {
            e.stopPropagation();
            onRotate(-1);
          }}
        >
          <ChevronLeft size={18} aria-hidden />
        </button>

        {/* Invisible calibrated snap-tile: every garment snaps cleanly into aesthetic proportion */}
        <div className={`garment-snap-tile garment-snap-tile--${tileTier}`}>
          <div className="garment-3d-rig">
            <div className="garment-face garment-face--front" key={`front-${imageKey}`}>
              {displayed.renderAsPair ? (
                <div className="shoe-pair" key={`${displayed.id}-front`}>
                  <GarmentImage item={displayed}
                    src={displayed.image}
                    alt={`${displayed.name} - ${displayed.brand} (trái)`}
                    className={`${garmentImgClass} shoe-pair__left`}
                    style={imgStyle}
                  />
                  <GarmentImage item={displayed}
                    src={displayed.image}
                    alt={`${displayed.name} - ${displayed.brand} (phải)`}
                    className={`${garmentImgClass} shoe-pair__right`}
                    style={imgStyle}
                  />
                </div>
              ) : (
                <GarmentImage item={displayed}
                  key={`${displayed.id}-front`}
                  src={displayed.image}
                  alt={`${displayed.name} - ${displayed.brand}`}
                  className={garmentImgClass}
                  style={imgStyle}
                />
              )}
            </div>
          </div>

          {/* Click 1 lần để bật/tắt bộ tìm kiếm của món này */}
          <button
            type="button"
            className="garment-toggle"
            aria-expanded={isOpen}
            aria-label={t("openSearch", { label: slot.label.toLowerCase() })}
            title={`${displayed.name} · ${displayed.brand}`}
            onClick={() => (isOpen ? close() : setOpen(true))}
          />

          {(quickActions || (slot.removable && onRemove)) && (
            <div className="garment-quick-actions">
              {quickActions}
              {slot.removable && onRemove && (
                <button
                  type="button"
                  className="remove-slot"
                  aria-label={`Bỏ ${slot.item.name}`}
                  onClick={(e) => {
                    e.stopPropagation();
                    onRemove();
                  }}
                >
                  ×
                </button>
              )}
            </div>
          )}
        </div>

        <button
          type="button"
          className="item-arrow item-arrow--right"
          aria-label={`Đổi ${slot.label} tiếp theo`}
          title={`Đổi ${slot.label}`}
          tabIndex={isOpen ? undefined : -1}
          onClick={(e) => {
            e.stopPropagation();
            onRotate(1);
          }}
        >
          <ChevronRight size={18} aria-hidden />
        </button>

        <div className={`garment-drawer ${isOpen ? "garment-drawer--open" : ""}`} inert={!isOpen}>
          <SearchLine
            isOpen={isOpen}
            query={query}
            placeholder={`Tìm ${slot.label.toLowerCase()} hoặc tên brand…`}
            ariaLabel={`Tìm ${slot.label}`}
            recommendations={recommendations}
            selectedItemId={slot.item.id}
            isSearching={isSearching}
            onQueryChange={setQuery}
            onFocusChange={(focused) => { if (focused) setOpen(true); }}
            onPreview={setPreviewItem}
            onSelect={handleSelect}
          />
        </div>
      </div>
    </article>
  );
}
