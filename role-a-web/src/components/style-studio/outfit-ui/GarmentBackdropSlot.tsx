"use client";

import { useTranslations } from "next-intl";
import { useEffect, useRef, useState, type CSSProperties } from "react";
import type { ProductInfoPort } from "./ports";
import { SearchLine } from "./SearchLine";
import type { OutfitItemData, OutfitSlot } from "./types";

export type GarmentBackdropSlotProps = {
  slot: OutfitSlot;
  compact?: boolean;
  sideLeft?: boolean;
  viewSide?: "front" | "back";
  productInfoPort?: ProductInfoPort;
  getRecommendations: (slot: OutfitSlot, query: string) => OutfitItemData[];
  onRemoteSearch?: (query: string, slotOrZone: string) => Promise<OutfitItemData[]>;
  onSelect: (item: OutfitItemData) => void;
  onRotate: (direction: -1 | 1) => void;
  onOpenFullView?: (item: OutfitItemData) => void;
  onInspectProduct?: (item: OutfitItemData, slot: OutfitSlot) => void;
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

export function GarmentBackdropSlot({
  slot,
  compact = false,
  sideLeft = false,
  viewSide = "front",
  productInfoPort,
  getRecommendations,
  onRemoteSearch,
  onSelect,
  onRotate,
  onOpenFullView,
  onInspectProduct,
  onRemove
}: GarmentBackdropSlotProps) {
  const slotRef = useRef<HTMLElement>(null);
  const [hovered, setHovered] = useState(false);
  const [focused, setFocused] = useState(false);
  const [query, setQuery] = useState("");
  const [previewItem, setPreviewItem] = useState<OutfitItemData | null>(null);
  const [remoteItems, setRemoteItems] = useState<OutfitItemData[]>([]);
  const [isSearching, setIsSearching] = useState(false);
  const [itemYaw, setItemYaw] = useState(0);
  const dragRef = useRef<{ startX: number; startYaw: number } | null>(null);

  const isOpen = hovered || focused;

  useEffect(() => {
    if (!isOpen) return;
    const onOutside = (e: PointerEvent) => {
      if (!slotRef.current?.contains(e.target as Node)) {
        setHovered(false);
        setFocused(false);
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
  const imageKey = JSON.stringify([displayed.id, displayed.image, displayed.backImage, displayed.originalImage]);
  const tileTier = slot.tileTier ?? "top";
  const isUncutExternal =
    /^https?:\/\//i.test(displayed.image) && !displayed.image.includes("/product-cutouts/v4-");
  const garmentImgClass = isUncutExternal ? "garment-img garment-img--uncut" : "garment-img";
  const activeImgSrc =
    viewSide === "back" && displayed.backImage ? displayed.backImage : displayed.image;

  const imgStyle = displayed.imageFilter
    ? { filter: `${displayed.imageFilter} drop-shadow(0 18px 22px rgba(24, 38, 31, 0.24))` }
    : undefined;

  const normalizeYaw = (deg: number) => {
    let v = ((deg + 180) % 360 + 360) % 360 - 180;
    if (Math.abs(v) < 3) v = 0;
    return Math.round(v);
  };

  const handleSelect = (picked: OutfitItemData) => {
    onSelect(picked);
    setQuery("");
    setPreviewItem(null);
    setItemYaw(0);
    setFocused(false);
  };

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
      onMouseEnter={() => setHovered(true)}
      onMouseLeave={() => {
        setHovered(false);
        setPreviewItem(null);
      }}
      onPointerDown={(e) => {
        if (e.pointerType === "touch" && !(e.target as HTMLElement).closest("button, a, input")) {
          setHovered((v) => !v);
        }
      }}
    >
      <div className="garment-backdrop-shadow" aria-hidden="true" />

      <div className="garment-center">
        <button
          type="button"
          className="item-arrow item-arrow--left"
          aria-label={`Đổi ${slot.label} trước`}
          title={`Đổi ${slot.label}`}
          onClick={(e) => {
            e.stopPropagation();
            setItemYaw(0);
            onRotate(-1);
          }}
        >
          <img src="/blender-icons/arrow-left-3d.png" alt="" aria-hidden="true" />
        </button>

        {/* Invisible calibrated snap-tile: every garment snaps cleanly into aesthetic proportion */}
        <div className={`garment-snap-tile garment-snap-tile--${tileTier}`}>
          <div
            className="garment-3d-rig"
            style={{ transform: `rotateY(${itemYaw}deg)` }}
          >
            {/* Front face (0°): hides cleanly at ±90° via backface-visibility: hidden */}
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

            {/* Real un-flipped Back face (180°): shows the actual back of the garment when turned */}
            <div className="garment-face garment-face--back" key={`back-${imageKey}`}>
              {displayed.renderAsPair ? (
                <div className="shoe-pair" key={`${displayed.id}-back`}>
                  <GarmentImage item={displayed}
                    src={displayed.backImage ?? displayed.image}
                    alt={`${displayed.name} - ${displayed.brand} (mặt sau trái)`}
                    className={`${garmentImgClass} shoe-pair__left`}
                    style={imgStyle}
                  />
                  <GarmentImage item={displayed}
                    src={displayed.backImage ?? displayed.image}
                    alt={`${displayed.name} - ${displayed.brand} (mặt sau phải)`}
                    className={`${garmentImgClass} shoe-pair__right`}
                    style={imgStyle}
                  />
                </div>
              ) : (
                <GarmentImage item={displayed}
                  key={`${displayed.id}-back`}
                  src={displayed.backImage ?? displayed.image}
                  alt={`${displayed.name} - ${displayed.brand} (mặt sau)`}
                  className={garmentImgClass}
                  style={imgStyle}
                />
              )}
            </div>
          </div>

          {/* Per-item 3D rotation arc + brand tag + ml-sharp-web Full View trigger directly below garment */}
          <div
            className="item-rotator"
            onPointerDown={(e) => {
              if ((e.target as HTMLElement).closest("button")) return;
              e.currentTarget.setPointerCapture(e.pointerId);
              dragRef.current = { startX: e.clientX, startYaw: itemYaw };
            }}
            onPointerMove={(e) => {
              if (!dragRef.current) return;
              const dx = e.clientX - dragRef.current.startX;
              const nextYaw = normalizeYaw(dragRef.current.startYaw + dx * 0.85);
              setItemYaw(nextYaw);
              if (Math.abs(nextYaw) >= 50 && onOpenFullView) {
                dragRef.current = null;
                setItemYaw(0);
                onOpenFullView(displayed);
              }
            }}
            onPointerUp={() => {
              dragRef.current = null;
            }}
          >
            <button
              type="button"
              className="item-rotator__btn"
              aria-label={`Xoay ${slot.label} sang trái`}
              onClick={(e) => {
                e.stopPropagation();
                const next = normalizeYaw(itemYaw - 35);
                if (Math.abs(next) >= 50 && onOpenFullView) {
                  setItemYaw(0);
                  onOpenFullView(displayed);
                } else {
                  setItemYaw(next);
                }
              }}
            >
              ⟲
            </button>

            <button
              type="button"
              className="garment-brand-pill"
              title="Bấm để reset góc xoay về 0°"
              onClick={(e) => {
                e.stopPropagation();
                setItemYaw(0);
                onInspectProduct?.(displayed, slot);
              }}
            >
              {previewItem ? "Xem trước · " : ""}
              {displayed.brand}
              {itemYaw !== 0 ? ` · ${itemYaw}°` : ""}
            </button>

            {productInfoPort?.renderHoverBadge ? (
              <span className="slot-port-badge" data-port="product-badge">
                {productInfoPort.renderHoverBadge({
                  item: displayed,
                  slot,
                  isHovered: isOpen,
                  viewSide
                })}
              </span>
            ) : null}

            <button
              type="button"
              className="item-rotator__btn"
              aria-label={`Xoay ${slot.label} sang phải`}
              onClick={(e) => {
                e.stopPropagation();
                const next = normalizeYaw(itemYaw + 35);
                if (Math.abs(next) >= 50 && onOpenFullView) {
                  setItemYaw(0);
                  onOpenFullView(displayed);
                } else {
                  setItemYaw(next);
                }
              }}
            >
              ⟳
            </button>

            {onOpenFullView && (
              <button
                type="button"
                className="sharp-trigger"
                title="Mở góc nhìn 3D Gaussian Splat (ml-sharp-web)"
                onClick={(e) => {
                  e.stopPropagation();
                  onOpenFullView(displayed);
                }}
              >
                3D
              </button>
            )}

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
        </div>

        <button
          type="button"
          className="item-arrow item-arrow--right"
          aria-label={`Đổi ${slot.label} tiếp theo`}
          title={`Đổi ${slot.label}`}
          onClick={(e) => {
            e.stopPropagation();
            setItemYaw(0);
            onRotate(1);
          }}
        >
          <img src="/blender-icons/arrow-right-3d.png" alt="" aria-hidden="true" />
        </button>

        <div className={`garment-drawer ${isOpen ? "garment-drawer--open" : ""}`}>
          <SearchLine
            isOpen={isOpen}
            query={query}
            placeholder={`Tìm ${slot.label.toLowerCase()} hoặc tên brand…`}
            ariaLabel={`Tìm ${slot.label}`}
            recommendations={recommendations}
            selectedItemId={slot.item.id}
            isSearching={isSearching}
            onQueryChange={setQuery}
            onFocusChange={setFocused}
            onPreview={setPreviewItem}
            onSelect={handleSelect}
          />
        </div>
      </div>
    </article>
  );
}
