import { describe, expect, it } from "vitest";
import { buildChatSuggestions, type SearchFrequencyMap } from "@/lib/chat-suggestions";
import type { SavedOutfit } from "@/lib/store/types";

const SAVED_WORK_OUTFIT: SavedOutfit = {
  id: "o-1",
  comboId: "c-1",
  totalPrice: 1_200_000,
  reason: "Smart casual work",
  occasion: "work",
  sourceImageUrl: null,
  flatlayUrl: null,
  renderUrl: null,
  createdAt: "2026-11-30T00:00:00Z",
  items: [
    {
      slot: "tops",
      locked: false,
      product: {
        id: "p-1",
        source: "local_brand",
        title: "Áo sơ mi nam trắng công sở",
        category: "tops",
        price: 450_000,
        url: "/p/1",
        images: [],
      },
    },
    {
      slot: "bottoms",
      locked: false,
      product: {
        id: "p-2",
        source: "local_brand",
        title: "Quần tây nam ống suông",
        category: "bottoms",
        price: 550_000,
        url: "/p/2",
        images: [],
      },
    },
  ],
};

describe("buildChatSuggestions", () => {
  it("rotates suggestions across visits so each entry shows a different set", () => {
    const first = buildChatSuggestions({ locale: "en", visitSeed: 1 });
    const second = buildChatSuggestions({ locale: "en", visitSeed: 2 });
    const third = buildChatSuggestions({ locale: "en", visitSeed: 5 });

    expect(first).toHaveLength(4);
    expect(second).toHaveLength(4);
    expect(new Set(first).size).toBe(4);
    expect(first).not.toEqual(second);
    expect(second).not.toEqual(third);
  });

  it("adapts naturally to search frequency and saved outfits without robotic Mad-Libs", () => {
    const freq: SearchFrequencyMap = {
      "Men's straight black jeans": { count: 5, lastAt: Date.now() },
      "Quần jean nam ống suông": { count: 3, lastAt: Date.now() },
    };

    const viSuggestions = buildChatSuggestions({
      locale: "vi",
      visitSeed: 2,
      searchFrequency: freq,
      savedOutfits: [SAVED_WORK_OUTFIT],
    });

    expect(viSuggestions).toHaveLength(4);
    expect(viSuggestions[0].toLowerCase()).toMatch(/đã lưu|vừa lưu/);
    // Never emit robotic template concatenations
    for (const line of viSuggestions) {
      expect(line).not.toMatch(/phối hợp với outfit đã lưu/i);
      expect(line).not.toMatch(/, đánh giá cao$/i);
    }
  });

  it("supports natural English companion prompts linked to saved outfits and excludes noise/recent repeats", () => {
    const firstPass = buildChatSuggestions({
      locale: "en",
      visitSeed: 3,
      savedOutfits: [SAVED_WORK_OUTFIT],
      historyTitles: ["áo cặc", "đĩ mẹ mày", ".env của supabase", "phạm minh khoa"],
    });

    expect(firstPass).toHaveLength(4);
    expect(firstPass[0].toLowerCase()).toMatch(/saved (shirts|pieces|look|outfit)/);
    for (const line of firstPass) {
      expect(line).not.toMatch(/to match your saved style/i);
      expect(line).not.toMatch(/supabase|cặc/i);
    }

    // Putting a previous suggestion into historyTitles must demote it on the next visit
    const secondPass = buildChatSuggestions({
      locale: "en",
      visitSeed: 3,
      savedOutfits: [SAVED_WORK_OUTFIT],
      historyTitles: [firstPass[0], firstPass[1]],
    });
    expect(secondPass).not.toContain(firstPass[0]);
    expect(secondPass).not.toContain(firstPass[1]);
  });
});
