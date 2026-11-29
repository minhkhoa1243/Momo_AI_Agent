"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { checkAgentHealth, inferSlotKind, searchViaAgent } from "../lib/agent-catalog-client";
import {
  FALLBACK_CATALOG,
  OUTFIT_STYLES,
  getItemsByKind,
  getItemsBySubkind,
  getRecommendations,
  resolveItemImage,
  type GarmentItem,
  type ItemSubkind
} from "../lib/outfit-catalog";
import { momoSplat3DProvider } from "../lib/splat3d-provider";
import { OutfitStage, type OutfitItemData, type OutfitSlot, type TileTier } from "./outfit-ui";

// Calibrated aesthetic snap-tile proportions (invisible grid tiles):
// Hat (0.36) -> Eyewear/Necklace (0.20) -> Top (1.18) -> Bottom (1.30) -> Shoes pair (0.50)
// Bag sits cleanly on side-left beside waist/hip
const LAYER_SPEC: Record<
  ItemSubkind,
  {
    slotId: string;
    layer: number;
    placement: "center" | "side-left";
    tileTier: TileTier;
    label: string;
    weight: number;
    removable: boolean;
  }
> = {
  hat: { slotId: "hat", layer: 10, placement: "center", tileTier: "hat", label: "Nón", weight: 0.36, removable: true },
  eyewear: { slotId: "eyewear", layer: 20, placement: "center", tileTier: "eyewear", label: "Kính râm", weight: 0.2, removable: true },
  necklace: { slotId: "necklace", layer: 20, placement: "center", tileTier: "eyewear", label: "Dây chuyền", weight: 0.2, removable: true },
  top: { slotId: "top", layer: 30, placement: "center", tileTier: "top", label: "Áo", weight: 1.18, removable: false },
  bag: { slotId: "bag", layer: 40, placement: "side-left", tileTier: "bag", label: "Túi xách", weight: 0.85, removable: true },
  bottom: { slotId: "bottom", layer: 50, placement: "center", tileTier: "bottom", label: "Quần", weight: 1.3, removable: false },
  shoes: { slotId: "shoes", layer: 60, placement: "center", tileTier: "shoes", label: "Giày", weight: 0.5, removable: false }
};

function toUiItem(item: GarmentItem): OutfitItemData {
  return {
    id: item.id,
    name: item.name,
    brand: item.brand,
    image: resolveItemImage(item.image),
    backImage: item.backImage ? resolveItemImage(item.backImage) : undefined,
    renderAsPair: item.renderAsPair,
    imageFilter: item.imageFilter,
    productMeta: {
      price: item.price
    },
    iconHint:
      item.subkind === "hat" || item.subkind === "eyewear" || item.subkind === "necklace" || item.subkind === "bag"
        ? item.subkind
        : "garment"
  };
}

function toSlot(item: GarmentItem): OutfitSlot {
  const spec = LAYER_SPEC[item.subkind];
  return {
    slotId: spec.slotId,
    layer: spec.layer,
    placement: spec.placement,
    tileTier: spec.tileTier,
    label: spec.label,
    weight: spec.weight,
    removable: spec.removable,
    item: toUiItem(item)
  };
}

function uiItemToSlot(uiItem: OutfitItemData, targetSlotId?: string): OutfitSlot {
  const inferred = inferSlotKind(uiItem);
  const spec =
    (targetSlotId && Object.values(LAYER_SPEC).find((s) => s.slotId === targetSlotId)) ||
    LAYER_SPEC[inferred];
  return {
    slotId: spec.slotId,
    layer: spec.layer,
    placement: spec.placement,
    tileTier: spec.tileTier,
    label: spec.label,
    weight: spec.weight,
    removable: spec.removable,
    item: uiItem
  };
}

function pickOffset(list: GarmentItem[], index: number): GarmentItem {
  return list[((index % list.length) + list.length) % list.length];
}

function buildDemoSlots(styleIndex: number): OutfitSlot[] {
  const idx = ((styleIndex % OUTFIT_STYLES.length) + OUTFIT_STYLES.length) % OUTFIT_STYLES.length;
  const hats = getItemsBySubkind(FALLBACK_CATALOG, "hat");
  const eyewear = getItemsBySubkind(FALLBACK_CATALOG, "eyewear");
  const bags = getItemsBySubkind(FALLBACK_CATALOG, "bag");
  const tops = getItemsByKind(FALLBACK_CATALOG, "top");
  const bottoms = getItemsByKind(FALLBACK_CATALOG, "bottom");
  const shoes = getItemsByKind(FALLBACK_CATALOG, "shoes");

  const slots: OutfitSlot[] = [
    toSlot(pickOffset(tops, idx)),
    toSlot(pickOffset(bottoms, idx)),
    toSlot(pickOffset(shoes, idx))
  ];

  if (idx === 1) slots.push(toSlot(pickOffset(hats, 0)));
  if (idx === 2) slots.push(toSlot(pickOffset(bags, 0)));
  if (idx === 3) {
    slots.push(toSlot(pickOffset(hats, 0)));
    slots.push(toSlot(pickOffset(eyewear, 0)));
  }
  if (idx === 4) {
    slots.push(toSlot(pickOffset(eyewear, 0)));
    slots.push(toSlot(pickOffset(bags, 0)));
  }

  return slots;
}

export function LookCanvas() {
  const [styleIndex, setStyleIndex] = useState(0);
  const [slots, setSlots] = useState<OutfitSlot[]>(() => buildDemoSlots(0));
  const [shufflePulse, setShufflePulse] = useState(false);
  const [agentOnline, setAgentOnline] = useState(false);
  const dynamicItemsRef = useRef<Map<string, OutfitItemData>>(new Map());

  useEffect(() => {
    let cancelled = false;
    checkAgentHealth().then((status) => {
      if (!cancelled) setAgentOnline(status.online);
    });
    return () => {
      cancelled = true;
    };
  }, []);

  const style = OUTFIT_STYLES[styleIndex] ?? OUTFIT_STYLES[0];
  const findCatalogItem = (id: string) => FALLBACK_CATALOG.find((item) => item.id === id);

  const upsertCatalogItem = (picked: GarmentItem) => {
    const nextSlot = toSlot(picked);
    setSlots((prev) => {
      const existing = prev.find((s) => s.slotId === nextSlot.slotId);
      if (existing) {
        const pool = getItemsBySubkind(FALLBACK_CATALOG, picked.subkind);
        const replacement =
          existing.item.id === picked.id && pool.length > 1
            ? toSlot(pickOffset(pool, pool.findIndex((p) => p.id === picked.id) + 1))
            : nextSlot;
        return prev.map((s) => (s.slotId === nextSlot.slotId ? replacement : s));
      }
      return [...prev, nextSlot];
    });
  };

  const upsertDynamicUiItem = (uiItem: OutfitItemData, targetSlotId?: string) => {
    const nextSlot = uiItemToSlot(uiItem, targetSlotId);
    setSlots((prev) => {
      const existing = prev.find((s) => s.slotId === nextSlot.slotId);
      if (existing) {
        return prev.map((s) => (s.slotId === nextSlot.slotId ? nextSlot : s));
      }
      return [...prev, nextSlot];
    });
  };

  const handleRemoteSearch = useCallback(async (query: string, slotOrZone: string): Promise<OutfitItemData[]> => {
    const res = await searchViaAgent(query, slotOrZone, 6);
    if (res.mode === "agent-rag") {
      setAgentOnline(true);
      for (const item of res.items) {
        dynamicItemsRef.current.set(item.id, item);
      }
    }
    return res.items;
  }, []);

  return (
    <OutfitStage
      eyebrow={style.eyebrow}
      title={style.title}
      theme={style.theme}
      slots={slots}
      shufflePulse={shufflePulse}
      ports={{ splat3D: momoSplat3DProvider }}
      onRemoteSearch={handleRemoteSearch}
      getSlotRecommendations={(slot, query) => {
        const current = findCatalogItem(slot.item.id);
        const kind = current?.kind ?? (slot.slotId === "top" || slot.slotId === "bottom" || slot.slotId === "shoes" || slot.slotId === "bag" ? slot.slotId : "accessory");
        return getRecommendations(FALLBACK_CATALOG, kind, query, slot.item.id).map(toUiItem);
      }}
      getGapRecommendations={(afterLayer, beforeLayer, query) => {
        const isUpperZone = beforeLayer <= 30;
        const hasHat = slots.some((s) => s.slotId === "hat");
        return getRecommendations(
          FALLBACK_CATALOG,
          isUpperZone ? "upper-accessory" : "accessory",
          query,
          undefined,
          isUpperZone && hasHat && afterLayer >= 10
        ).map(toUiItem);
      }}
      onSelectSlotItem={(slotId, uiItem) => {
        const picked = findCatalogItem(uiItem.id);
        if (picked) upsertCatalogItem(picked);
        else upsertDynamicUiItem(uiItem, slotId);
      }}
      onRotateSlot={(slotId, direction) => {
        setSlots((prev) =>
          prev.map((slot) => {
            if (slot.slotId !== slotId) return slot;
            const current = findCatalogItem(slot.item.id);
            const fallbackSubkind = inferSlotKind(slot.item);
            const pool = getItemsBySubkind(FALLBACK_CATALOG, current?.subkind ?? fallbackSubkind);
            if (pool.length === 0) return slot;
            const idx = current ? pool.findIndex((p) => p.id === current.id) : 0;
            const next = pickOffset(pool, idx + direction);
            return toSlot(next);
          })
        );
      }}
      onRemoveSlot={(slotId) => {
        setSlots((prev) => prev.filter((s) => s.slotId !== slotId));
      }}
      onInsertFromGap={(_afterLayer, _beforeLayer, uiItem) => {
        const picked = findCatalogItem(uiItem.id);
        if (picked) upsertCatalogItem(picked);
        else upsertDynamicUiItem(uiItem);
      }}
      onScrambleOutfit={(direction) => {
        const nextIdx = (styleIndex + direction + OUTFIT_STYLES.length) % OUTFIT_STYLES.length;
        setStyleIndex(nextIdx);
        setSlots(buildDemoSlots(nextIdx));
        setShufflePulse(true);
        setTimeout(() => setShufflePulse(false), 280);
      }}
    />
  );
}
