"use client";

import dynamic from "next/dynamic";
import { useTranslations } from "next-intl";
import { useEffect, useState } from "react";
import { api, ApiCallError } from "@/lib/api-client";
import type { StudioJob, StudioReference, StudioReferenceSlot } from "@/lib/contracts/outfit";
import { loadImageCorsSafe } from "./outfitCompositor";
import type { OutfitSlot } from "./types";

const MannequinStage = dynamic(() => import("./MannequinStage"), { ssr: false });
const supportedSlots: ReadonlySet<string> = new Set<StudioReferenceSlot>([
  "top", "bottom", "outerwear", "shoes", "accessory", "full_body", "hat", "eyewear", "necklace", "bag",
]);

class ReferenceError extends Error {
  constructor(readonly product: string) { super(product); }
}

async function makeReference(slot: StudioReferenceSlot, item: OutfitSlot["item"], signal: AbortSignal): Promise<StudioReference> {
  const sources = [...new Set([item.originalImage, item.image])];
  for (const src of sources) {
    if (!src) continue;
    try {
      const image = await loadImageCorsSafe(src, "http://localhost:5173", AbortSignal.any([signal, AbortSignal.timeout(12_000)]));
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
      let imageData = canvas.toDataURL("image/jpeg", 0.87);
      if (imageData.length > 470_000) imageData = canvas.toDataURL("image/jpeg", 0.69);
      return { slot, title: item.name.slice(0, 200), image_data: imageData };
    } catch {
      signal.throwIfAborted();
    }
  }
  throw new ReferenceError(item.name);
}

export default function AiOutfitPreview({ slots, referenceImage, yaw, onYawChange, onModelView }: {
  slots: OutfitSlot[];
  referenceImage?: string;
  yaw: number;
  onYawChange: (angle: number) => void;
  onModelView: (visible: boolean) => void;
}) {
  const t = useTranslations("styleStudio.aiPreview");
  const [job, setJob] = useState<StudioJob | null>(null);
  const [failure, setFailure] = useState<unknown>(null);
  const [attempt, setAttempt] = useState(0);
  const [view, setView] = useState<"front" | "back" | "model" | null>(null);
  const [unavailablePhotos, setUnavailablePhotos] = useState<ReadonlySet<string>>(new Set());
  const modelView = Boolean(job?.model_url) && (view === null || view === "model");
  const backView = view === "back" && Boolean(job?.back_photo_url);
  const photo = job?.photo_url ? `/api/outfit/studio-ai/${job.id}/${backView ? "photo-back" : "photo"}` : null;
  const photoLoadFailed = photo ? unavailablePhotos.has(photo) : false;
  const retryable = job?.error && ["back_image_failed", "back_image_quota", "model_failed", "model_quota"].includes(job.error);

  useEffect(() => {
    onModelView(modelView);
    return () => onModelView(false);
  }, [modelView, onModelView]);

  useEffect(() => {
    const controller = new AbortController();
    const { signal } = controller;
    let timer: ReturnType<typeof setTimeout> | undefined;

    const poll = async (id: string) => {
      try {
        const next = await api<StudioJob>(`/api/outfit/studio-ai/${id}`, { signal });
        if (signal.aborted) return;
        setJob(next);
        if (next.stage === "image" || next.stage === "model") {
          timer = setTimeout(() => void poll(id), 2500);
        }
      } catch (error) {
        if (!signal.aborted) setFailure(error);
      }
    };

    void (async () => {
      try {
        const selected = slots.filter(({ slotId }) => supportedSlots.has(slotId));
        const inputs = selected.map(({ slotId, item }) => makeReference(slotId as StudioReferenceSlot, item, signal));
        if (referenceImage) inputs.push(makeReference("outfit_reference", {
          id: "reference", name: t("referenceImage"), brand: "", image: referenceImage,
        }, signal));
        const references = await Promise.all(inputs);
        signal.throwIfAborted();
        const next = await api<StudioJob>("/api/outfit/studio-ai", {
          method: "POST", json: { references }, signal,
        });
        if (signal.aborted) return;
        setJob(next);
        if (next.stage === "image" || next.stage === "model") {
          timer = setTimeout(() => void poll(next.id), 1500);
        }
      } catch (error) {
        if (!signal.aborted) setFailure(error);
      }
    })();

    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [slots, referenceImage, attempt, t]);

  const status = failure instanceof ReferenceError ? t("referenceError", { product: failure.product })
    : failure instanceof ApiCallError && failure.code === "STUDIO_AI_UNAVAILABLE" ? t("image_configuration")
    : failure instanceof ApiCallError && failure.status === 429 ? t("appQuota")
    : failure ? t("requestFailed")
    : job?.error ? t(job.error)
    : !job ? t("preparing")
    : job.stage === "image" ? t(job.photo_url ? "generatingBack" : "generatingImage")
    : job.stage === "model" ? t("generatingModel", { progress: job.progress ?? 0 })
    : null;

  return (
    <div className="studio-ai-preview">
      {modelView && job ? (
        <MannequinStage key={job.id} modelUrl={`/api/outfit/studio-ai/${job.id}/model`} yaw={yaw} onYawChange={onYawChange} />
      ) : photo && !photoLoadFailed ? (
        // Backend serves the generated images through the allowlisted asset proxy.
        // eslint-disable-next-line @next/next/no-img-element
        <img
          key={photo}
          className="studio-ai-preview__photo"
          src={photo}
          alt={t(backView ? "backPhotoAlt" : "photoAlt")}
          onError={() => setUnavailablePhotos((current) => new Set([...current, photo]))}
        />
      ) : null}
      <div className="studio-ai-preview__panel">
        {job?.photo_url && (job.back_photo_url || job.model_url) ? (
          <div className="sharp-toggle" role="group" aria-label={t("previewLabel")}>
            <button type="button" className={!modelView && !backView ? "active" : ""} aria-pressed={!modelView && !backView} onClick={() => setView("front")}>{t("frontPhoto")}</button>
            {job.back_photo_url && <button type="button" className={backView ? "active" : ""} aria-pressed={backView} onClick={() => setView("back")}>{t("backPhoto")}</button>}
            {job.model_url && <button type="button" className={modelView ? "active" : ""} aria-pressed={modelView} onClick={() => setView("model")}>{t("model")}</button>}
          </div>
        ) : null}
        {job?.photo_url ? <span className="studio-ai-preview__label">{t("generatedLabel")}</span> : null}
        {status ? <p className="studio-ai-preview__status" role="status">{status}</p> : null}
        {photoLoadFailed && !modelView ? <p className="studio-ai-preview__status" role="status">{t("photoLoadFailed")}</p> : null}
        {failure || job?.stage === "failed" || retryable ? (
          <button type="button" className="orbit-full3d-btn" onClick={() => {
            setFailure(null);
            setJob(null);
            setUnavailablePhotos(new Set());
            setView(null);
            setAttempt((previous) => previous + 1);
          }}>{t("retry")}</button>
        ) : null}
      </div>
    </div>
  );
}
