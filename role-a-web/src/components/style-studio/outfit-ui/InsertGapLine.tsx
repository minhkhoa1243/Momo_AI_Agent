"use client";

import { useEffect, useRef, useState } from "react";
import { SearchLine } from "./SearchLine";
import type { OutfitItemData } from "./types";

export type InsertGapLineProps = {
  id: string;
  placeholder: string;
  align?: "top" | "center" | "bottom";
  getRecommendations: (query: string) => OutfitItemData[];
  onRemoteSearch?: (query: string, slotOrZone: string) => Promise<OutfitItemData[]>;
  onPick: (item: OutfitItemData) => void;
};

export function InsertGapLine({
  id,
  placeholder,
  align = "center",
  getRecommendations,
  onRemoteSearch,
  onPick
}: InsertGapLineProps) {
  const zoneRef = useRef<HTMLDivElement>(null);
  // Bấm vào đường kẻ để bật/tắt ô thêm phụ kiện (không mở bằng hover).
  const [opened, setOpened] = useState(false);
  const [focused, setFocused] = useState(false);
  const [query, setQuery] = useState("");
  const [previewItem, setPreviewItem] = useState<OutfitItemData | null>(null);
  const [remoteItems, setRemoteItems] = useState<OutfitItemData[]>([]);
  const [isSearching, setIsSearching] = useState(false);

  const isOpen = opened || focused;

  useEffect(() => {
    if (!isOpen) return;
    const onOutside = (e: PointerEvent) => {
      if (!zoneRef.current?.contains(e.target as Node)) {
        setOpened(false);
        setFocused(false);
        setPreviewItem(null);
      }
    };
    document.addEventListener("pointerdown", onOutside);
    return () => document.removeEventListener("pointerdown", onOutside);
  }, [isOpen]);
  const localRecs = getRecommendations(query);

  useEffect(() => {
    const trimmed = query.trim();
    if (!onRemoteSearch || trimmed.length < 2) {
      // eslint-disable-next-line react-hooks/set-state-in-effect -- xóa kết quả cũ khi ô tìm trống: hành vi chủ ý
      setRemoteItems([]);
      setIsSearching(false);
      return;
    }
    let cancelled = false;
    setIsSearching(true);
    const timer = window.setTimeout(async () => {
      try {
        const found = await onRemoteSearch(trimmed, id);
        if (!cancelled) setRemoteItems(found);
      } finally {
        if (!cancelled) setIsSearching(false);
      }
    }, 320);
    return () => {
      cancelled = true;
      window.clearTimeout(timer);
    };
  }, [query, id, onRemoteSearch]);

  const recommendations =
    query.trim().length >= 2 && remoteItems.length > 0
      ? [...remoteItems, ...localRecs.filter((l) => !remoteItems.some((r) => r.id === l.id))]
      : localRecs;

  const handleSelect = (picked: OutfitItemData) => {
    onPick(picked);
    setQuery("");
    setRemoteItems([]);
    setPreviewItem(null);
    setOpened(false);
    setFocused(false);
  };

  return (
    <div
      ref={zoneRef}
      className={`insert-zone insert-zone--${align} ${isOpen ? "insert-zone--open" : ""}`}
      data-insert={id}
      onKeyDown={(e) => {
        if (e.key === "Escape" && isOpen) {
          setOpened(false);
          setFocused(false);
          setPreviewItem(null);
        }
      }}
    >
      <div
        className="insert-hairline"
        aria-hidden="true"
        onClick={() => {
          if (isOpen) {
            setOpened(false);
            setFocused(false);
            setPreviewItem(null);
          } else setOpened(true);
        }}
      >
        <span className="insert-line-left" />
        <span className="insert-dot" />
        <span className="insert-line-right" />
      </div>

      <div className="insert-popover">
        <div className="insert-popover-row">
          <div className={`insert-preview ${previewItem ? "insert-preview--visible" : ""}`}>
            {previewItem && (
              <>
                <img src={previewItem.image} alt={previewItem.name} />
                <span>{previewItem.brand}</span>
              </>
            )}
          </div>

          <div className="insert-search-col">
            <SearchLine
              isOpen={isOpen}
              query={query}
              placeholder={placeholder}
              ariaLabel={placeholder}
              recommendations={recommendations}
              isSearching={isSearching}
              onQueryChange={setQuery}
              onFocusChange={setFocused}
              onPreview={setPreviewItem}
              onSelect={handleSelect}
            />
          </div>
        </div>
      </div>
    </div>
  );
}
