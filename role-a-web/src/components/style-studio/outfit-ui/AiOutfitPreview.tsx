"use client";

import { Download, LoaderCircle, RotateCw, X } from "lucide-react";
import { useTranslations } from "next-intl";
import { useEffect, useRef, useState } from "react";
import { Button, buttonVariants } from "@/components/ui/button";
import { api, ApiCallError } from "@/lib/api-client";
import { STUDIO_JOB_ID, type StudioImageRequest, type StudioJob, type StudioReference, type StudioReferenceSlot } from "@/lib/contracts/outfit";
import { loadImageCorsSafe } from "./outfitCompositor";
import type { OutfitSlot } from "./types";

const supportedSlots: ReadonlySet<string> = new Set<StudioReferenceSlot>([
  "top", "bottom", "outerwear", "shoes", "accessory", "full_body", "hat", "eyewear", "necklace", "bag",
]);
const SESSION_KEY = "momo.studio-try-on";
const CACHE_LIFETIME_MS = 50 * 60_000; // Server job expires after one hour.
type CachedImage = { key: string; jobId: string; expires: number };

function readCache(): CachedImage[] {
  try {
    const entries: unknown = JSON.parse(sessionStorage.getItem(SESSION_KEY) ?? "[]");
    return Array.isArray(entries)
      ? entries.filter((entry: CachedImage | null) => entry && typeof entry.key === "string" && STUDIO_JOB_ID.test(entry.jobId) && entry.expires > Date.now())
      : [];
  } catch {
    return [];
  }
}

function writeCache(key: string, jobId?: string) {
  try {
    const kept = readCache().filter((entry) => entry.key !== key);
    if (jobId) kept.unshift({ key, jobId, expires: Date.now() + CACHE_LIFETIME_MS });
    sessionStorage.setItem(SESSION_KEY, JSON.stringify(kept.slice(0, 12)));
  } catch { /* A disabled browser store has no effect on image generation. */ }
}

class ReferencePhotoError extends Error {
  constructor(readonly product: string) { super(product); }
}

async function makeReference(slot: StudioReferenceSlot, item: OutfitSlot["item"], signal: AbortSignal): Promise<StudioReference> {
  for (const src of new Set([item.image, item.originalImage])) {
    if (!src) continue;
    try {
      const image = await loadImageCorsSafe(src, null, AbortSignal.any([signal, AbortSignal.timeout(10_000)]));
      const scale = Math.min(1, 640 / Math.max(image.naturalWidth, image.naturalHeight));
      const canvas = document.createElement("canvas");
      canvas.width = Math.max(1, Math.round(image.naturalWidth * scale));
      canvas.height = Math.max(1, Math.round(image.naturalHeight * scale));
      const ctx = canvas.getContext("2d");
      if (!ctx) break;
      ctx.fillStyle = "white";
      ctx.fillRect(0, 0, canvas.width, canvas.height);
      ctx.filter = item.imageFilter ?? "none";
      ctx.drawImage(image, 0, 0, canvas.width, canvas.height);
      const imageData = canvas.toDataURL("image/jpeg", 0.86);
      if (imageData.length <= 470_000) return { slot, title: item.name.slice(0, 200), image_data: imageData };
      const compressed = canvas.toDataURL("image/jpeg", 0.65);
      if (compressed.length <= 470_000) return { slot, title: item.name.slice(0, 200), image_data: compressed };
    } catch {
      signal.throwIfAborted();
    }
  }
  throw new ReferencePhotoError(item.name);
}

async function outfitCacheKey(slots: OutfitSlot[], photo: string | undefined, gender: StudioImageRequest["mannequin_gender"]) {
  const identity = slots.map(({ slotId, item }) => [slotId, item.id, item.originalImage || item.image, item.imageFilter]).sort();
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(JSON.stringify([identity, photo, gender])));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

export default function AiOutfitPreview({ slots, referenceImage, gender, onClose, onBusyChange }: {
  slots: OutfitSlot[];
  referenceImage?: string;
  gender?: StudioImageRequest["mannequin_gender"];
  onClose: () => void;
  onBusyChange: (busy: boolean) => void;
}) {
  const t = useTranslations("styleStudio.aiPreview");
  const dialog = useRef<HTMLDialogElement>(null);
  const [result, setResult] = useState<{ key: string; jobId: string } | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [job, setJob] = useState<StudioJob | null>(null);
  const [variation, setVariation] = useState<string>();
  const pending = !result && !failure && job?.stage !== "failed";
  const photo = result ? `/api/outfit/studio-ai/${result.jobId}/photo` : null;

  useEffect(() => {
    if (dialog.current && !dialog.current.open) dialog.current.showModal();
  }, []);

  useEffect(() => {
    onBusyChange(pending);
    return () => onBusyChange(false);
  }, [pending, onBusyChange]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout> | undefined;

    function watch(next: StudioJob, key: string) {
      if (signal.aborted) return;
      setJob(next);
      if (next.stage === "done" && next.photo_url) {
        const cached = { key, jobId: next.id };
        writeCache(key, next.id);
        setResult(cached);
      } else if (next.stage === "image" || next.stage === "model") {
        timer = setTimeout(async () => {
          try {
            watch(await api<StudioJob>(`/api/outfit/studio-ai/${next.id}`, { signal }), key);
          } catch (error) {
            if (!signal.aborted) setFailure(error);
          }
        }, 1600);
      } else if (next.stage === "done") {
        setFailure(new Error("Generated photo unavailable"));
      }
    }

    void (async () => {
      try {
        const selected = slots.filter(({ slotId }) => supportedSlots.has(slotId));
        const key = await outfitCacheKey(selected, referenceImage, gender);
        signal.throwIfAborted();
        const cached = !variation && readCache().find((entry) => entry.key === key);
        if (cached) {
          setResult({ key, jobId: cached.jobId });
          return;
        }
        const photoInputs = selected.map(({ slotId, item }) => makeReference(slotId as StudioReferenceSlot, item, signal));
        if (referenceImage) photoInputs.push(makeReference("outfit_reference", {
          id: "reference", name: t("referenceImage"), brand: "", image: referenceImage,
        }, signal));
        const request: StudioImageRequest = {
          references: await Promise.all(photoInputs),
          mode: "try_on",
          variation,
          mannequin_gender: gender,
        };
        signal.throwIfAborted();
        watch(await api<StudioJob>("/api/outfit/studio-ai", { method: "POST", json: request, signal }), key);
      } catch (error) {
        if (!signal.aborted) setFailure(error);
        controller.abort();
      }
    })();

    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [slots, referenceImage, gender, variation, t]);

  function regenerate() {
    setResult(null);
    setFailure(null);
    setJob(null);
    setVariation(crypto.randomUUID().replaceAll("-", ""));
  }

  const status = failure instanceof ReferencePhotoError ? t("referenceError", { product: failure.product })
    : failure instanceof ApiCallError && failure.code === "STUDIO_AI_UNAVAILABLE" ? t("image_configuration")
    : failure instanceof ApiCallError && failure.status === 429 ? t("appQuota")
    : failure === "photo" ? t("photoLoadFailed")
    : failure ? t("requestFailed")
    : job?.error ? t(job.error)
    : pending ? t("dressing") : null;

  return (
    <dialog ref={dialog} className="studio-try-on" aria-labelledby="try-on-title" onClose={onClose}>
      <div className="studio-try-on__content">
        <header className="studio-try-on__header">
          <h2 id="try-on-title">{t("title")}</h2>
          <Button variant="ghost" size="icon" aria-label={t("backToFlatLay")} onClick={() => dialog.current?.close()}><X aria-hidden /></Button>
        </header>
        {photo && result && !failure ? (
          // The image comes from the existing same-origin Studio asset proxy.
          // eslint-disable-next-line @next/next/no-img-element
          <img className="studio-try-on__photo" src={photo} alt={t("photoAlt")} onError={() => {
            writeCache(result.key);
            setResult(null);
            setFailure("photo");
          }} />
        ) : (
          <div className="studio-try-on__feedback" role={pending ? "status" : "alert"}>
            {pending && <LoaderCircle className="studio-try-on__spinner" aria-hidden />}
            <p>{status}</p>
          </div>
        )}
        <footer className="studio-try-on__actions">
          <Button variant="ghost" onClick={() => dialog.current?.close()}>{t("backToFlatLay")}</Button>
          {!pending && <Button variant="outline" onClick={regenerate}><RotateCw aria-hidden />{t(photo ? "regenerate" : "retry")}</Button>}
          {photo && <a className={buttonVariants({})} href={photo} download="momo-mannequin.jpg"><Download aria-hidden />{t("download")}</a>}
        </footer>
      </div>
    </dialog>
  );
}
