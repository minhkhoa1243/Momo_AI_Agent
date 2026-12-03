import { z } from "zod";
import { SOURCES } from "./product";

const size = z.string().trim().min(1).max(16).nullable();
export const UserPreferencesSchema = z.object({
  gender: z.enum(["male", "female"]).nullable(),
  size: z.enum(["S", "M", "L", "XL"]).nullable(),
  height_cm: z.number().min(120).max(220).nullable(),
  weight_kg: z.number().min(30).max(200).nullable(),
  top_size: size,
  bottom_size: size,
  liked_colors: z.array(z.string().trim().min(1).max(30)).max(12),
  avoided_colors: z.array(z.string().trim().min(1).max(30)).max(12),
  styles: z.array(z.string().max(30)).max(8),
  default_budget: z.number().int().min(0).max(100_000_000).nullable(),
  preferred_sources: z.array(z.enum(SOURCES)).max(5),
}).partial();

export type UserPreferences = z.infer<typeof UserPreferencesSchema>;
