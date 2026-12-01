import type { OutfitStagePorts, ProductMetadata } from "./ports";

export type TileTier = "hat" | "eyewear" | "top" | "bottom" | "shoes" | "bag";

export type OutfitItemData = {
  id: string;
  name: string;
  brand: string;
  image: string;
  originalImage?: string;
  /** Optional back-view transparent PNG cutout for rear outfit inspection. */
  backImage?: string;
  /** Optional icon hint provided by the AI agent or catalog. */
  iconHint?: "hat" | "eyewear" | "necklace" | "bag" | "garment";
  /** Render a single-shoe cutout asset as a matched left+right pair automatically. */
  renderAsPair?: boolean;
  /** Optional CSS filter (e.g., color wash variant on a transparent cutout PNG). */
  imageFilter?: string;
  /** Pre-generated Apple SHARP front `.ply` Gaussian Splat URL for instant 3D rotation. */
  sharpSplatUrl?: string;
  /** Pre-generated Apple SHARP back `.ply` Gaussian Splat URL for dual-side 360° rotation. */
  backSplatUrl?: string;
  /** Optional commercial metadata consumed strictly via ProductInfoPort (not rendered by core UI). */
  productMeta?: ProductMetadata;
};

export type OutfitSlot = {
  slotId: string;
  layer: number;
  placement?: "center" | "side-left";
  /** Invisible snap-tile proportion preset so every item snaps to balanced human-body scale. */
  tileTier?: TileTier;
  label: string;
  item: OutfitItemData;
  removable?: boolean;
  weight?: number;
};

export type OutfitStageTheme = {
  id: string;
  /** Ambient studio backdrop tint chosen by the AI agent or rule set for this outfit style. */
  backdropTint: string;
  /** Accent color (used for subtle dots, active pills, and highlights). */
  accent: string;
  /** Primary ink color for headings & icons. */
  ink?: string;
  /** Heading font family chosen by AI agent or rule set for this outfit style. */
  titleFont?: string;
  /** Heading CSS font-size (supports clamp/px/rem). */
  titleSize?: string;
  /** Heading font-weight (e.g., 400, 500, 700, 800). */
  titleWeight?: number;
  /** Heading font-style ("normal" | "italic"). */
  titleStyle?: "normal" | "italic";
  /** Heading letter-spacing (e.g., "-0.03em", "0.08em"). */
  titleLetterSpacing?: string;
  /** Heading text-transform ("none" | "uppercase" | "capitalize"). */
  titleTransform?: "none" | "uppercase" | "capitalize";
  /** Eyebrow font family. */
  eyebrowFont?: string;
  /** Eyebrow font-size. */
  eyebrowSize?: string;
  /** Eyebrow letter-spacing. */
  eyebrowLetterSpacing?: string;
};

export type OutfitStageProps = {
  eyebrow: string;
  title: string;
  /** Optional style theme supplied by the AI agent or rule set. */
  theme?: OutfitStageTheme;
  slots: OutfitSlot[];
  getSlotRecommendations: (slot: OutfitSlot, query: string) => OutfitItemData[];
  getGapRecommendations: (afterLayer: number, beforeLayer: number, query: string) => OutfitItemData[];
  onSelectSlotItem: (slotId: string, item: OutfitItemData) => void;
  onRotateSlot: (slotId: string, direction: -1 | 1) => void;
  onRemoveSlot: (slotId: string) => void;
  onInsertFromGap: (afterLayer: number, beforeLayer: number, item: OutfitItemData) => void;
  onScrambleOutfit: (direction: -1 | 1) => void;
  /** Optional async Database RAG + Live AI Agent search hook for unseen brands/items or pasted URLs. */
  onRemoteSearch?: (query: string, slotOrZone: string) => Promise<OutfitItemData[]>;
  shufflePulse?: boolean;
  /** Optional local ml-sharp-web dev URL fallback (default: http://localhost:5173) */
  sharpLocalUrl?: string;
  /** Optional native Apple Silicon MPS SHARP API URL (default: http://localhost:8765) */
  sharpNativeApiUrl?: string;
  /** Extension ports for ChatBot Tab, Product Info/Pricing, and custom 3D Splat providers. */
  ports?: OutfitStagePorts;
};
