/** Chọn cài đặt agent/outfit theo cấu hình. Route handler chỉ gọi 2 hàm này. */
import { getConfig } from "@/lib/config";
import { HttpAgentClient, HttpOutfitClient } from "./http";
import { MockAgentClient } from "./mock/client";
import { MockOutfitClient } from "./mock/outfit";
import type { AgentClient, OutfitClient } from "./types";

let agent: AgentClient | null = null;
let outfit: OutfitClient | null = null;

export function getAgent(): AgentClient {
  if (!agent) {
    const c = getConfig();
    agent = c.agentMode === "http" ? new HttpAgentClient(c.agentUrl, c.agentApiKey, c.agentTimeoutMs) : new MockAgentClient();
  }
  return agent;
}

export function getOutfit(): OutfitClient {
  if (!outfit) {
    const c = getConfig();
    outfit = c.outfitMode === "http" ? new HttpOutfitClient(c.outfitUrl, c.agentApiKey, Math.max(45_000, c.agentTimeoutMs)) : new MockOutfitClient();
  }
  return outfit;
}

/** Chỉ dùng trong test. */
export function __setClients(a: AgentClient | null, o: OutfitClient | null) {
  agent = a;
  outfit = o;
}

export type { AgentClient, OutfitClient } from "./types";
