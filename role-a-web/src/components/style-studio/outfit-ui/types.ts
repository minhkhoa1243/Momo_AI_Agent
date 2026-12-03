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
  /** Keep the recommended product and its price if its photo cannot be cut out. */
  preserveProductOnCutoutFailure?: boolean;
};

export type OutfitStageProps = {
  eyebrow: string;
  title: string;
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
  mannequinGender?: "male" | "female";
  /** Optional local ml-sharp-web dev URL fallback (default: http://localhost:5173) */
  sharpLocalUrl?: string;
  /** Optional native Apple Silicon MPS SHARP API URL (default: http://localhost:8765) */
  sharpNativeApiUrl?: string;
  /** Extension ports for ChatBot Tab, Product Info/Pricing, and custom 3D Splat providers. */
  ports?: OutfitStagePorts;
};
