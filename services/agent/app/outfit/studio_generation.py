from __future__ import annotations

import asyncio
import base64
import hashlib
import io
import json
import logging
import re
import struct
import time
from collections.abc import Awaitable, Callable
from typing import Any, Literal
from urllib.parse import urlsplit

import httpx
from PIL import Image
from pydantic import BaseModel, Field, model_validator

from .config import OutfitSettings
from .ports import JobStore, Storage
from .providers.loader import HttpImageLoader, to_jpeg_bytes
from .providers.render import NanoBananaRender

log = logging.getLogger(__name__)
MESHY_ENDPOINT = "https://api.meshy.ai/openapi/v1/multi-image-to-3d"
MESHY_MODEL = "meshy-7.1"
MAX_GLB_BYTES = 45 * 1024 * 1024
IMAGE_VERSION = "studio-front-back-v1"
MODEL_VERSION = "multiview-v1"
TRY_ON_VERSION = "boutique-try-on-v1"
STUDIO_ID = r"^[a-f0-9]{32}$"
JPEG_PREFIX = "data:image/jpeg;base64,"

PHOTO_PROMPT = """Create a photorealistic portrait-format fashion product photograph.
A single adult-size matte ivory mannequin with a smooth faceless head wears the exact
outfit in the attached product reference photos. Use a natural straight standing pose
with relaxed arms, in a straight-on, eye-level front view. Show the entire mannequin from
head to soles, centered with margins. Use a plain warm-gray studio sweep, soft even light,
and no display stands, props, cast shadows or background objects.
Use the garments' actual silhouettes, colors, prints, seams, soles and visible details.
Images labeled outfit_reference show the assembled look when no individual reference was supplied for a slot.
When the assembled look and an individual garment reference disagree, use the individual garment reference.
Ignore listing banners, frames,
backgrounds, models and color swatches in the product photos. Do not add other visible
garments or accessories except minimal neutral layers necessary to cover the mannequin
where no reference was supplied. No captions, stickers, rendered overlays or watermarks."""

TRY_ON_PROMPT = """Generate one realistic editorial fashion photograph of a single adult
tailor/display mannequin wearing the exact outfit in the labeled reference images.
Show an elegant, matte ivory, faceless, human-proportioned mannequin standing naturally
in a straight-on, eye-level portrait. Include the full body from head to soles with
clear margins and both shoes visible. Preserve each referenced garment's colors,
patterns, fabric texture, prints or logos, seams, cut and silhouette, with natural drape
and folds. Individual garment images take priority over any assembled outfit reference.
Ignore shop banners, photoshoot models and backgrounds in the input. Add no unrelated
garments or accessories. Use neutral coverage only where necessary for display.
Set the scene in a luxurious boutique fitting room, with warm-toned wooden wardrobes
and cabinetry, clean interior styling, soft daylight, warm ambient light and subtle
depth of field. No overlaid text, added branding, watermarks or distorted logos."""

BACK_PROMPT = """Generate a single full-length back view of the exact mannequin in the front
studio photograph supplied as the first image. Rotate the mannequin 180 degrees around its vertical axis.
Keep the same ivory body, pose, camera height, framing, lighting, background and outfit.
Use the labeled garment references to match its rear details when visible. Preserve the colors,
materials, lengths, shoe shape and accessory placement. Use a plausible plain back for surfaces
the references do not show. Do not mirror the front, add decorations or change any garment.
Show the mannequin from head to soles with the same margins and a plain warm-gray studio sweep."""


class StudioReference(BaseModel):
    slot: Literal[
        "top",
        "bottom",
        "outerwear",
        "shoes",
        "accessory",
        "full_body",
        "hat",
        "eyewear",
        "necklace",
        "bag",
        "outfit_reference",
    ]
    title: str = Field(max_length=200)
    image_data: str = Field(max_length=470_000, repr=False)

    def jpeg(self) -> bytes:
        try:
            if not self.image_data.startswith(JPEG_PREFIX):
                raise ValueError
            data = base64.b64decode(self.image_data[len(JPEG_PREFIX) :], validate=True)
            with Image.open(io.BytesIO(data)) as image:
                if image.format != "JPEG" or max(image.size) > 768:
                    raise ValueError
                image.verify()
            return data
        except (ValueError, OSError, Image.DecompressionBombError, SyntaxError):
            raise ValueError("Studio requires a valid JPEG no larger than 768 pixels per side.") from None


class StudioRequest(BaseModel):
    references: list[StudioReference] = Field(min_length=1, max_length=9)
    mode: Literal["multiview", "try_on"] = "multiview"
    variation: str | None = Field(default=None, pattern=STUDIO_ID)
    mannequin_gender: Literal["male", "female"] | None = None

    @model_validator(mode="after")
    def distinct_slots(self):
        if self.mode == "multiview" and (len(self.references) > 7 or self.variation or self.mannequin_gender):
            raise ValueError("Multiview supports up to seven references.")
        slots = {ref.slot for ref in self.references}
        if len(slots) != len(self.references):
            raise ValueError("An outfit may have only one reference per slot.")
        if "full_body" in slots and slots.intersection({"top", "bottom"}):
            raise ValueError("A full-body garment replaces the top and bottom.")
        return self


class StudioJob(BaseModel):
    id: str
    stage: Literal["image", "model", "done", "failed"] = "image"
    photo_url: str | None = None
    back_photo_url: str | None = None
    provider: Literal["gemini", "gemini_meshy"] | None = None
    model_url: str | None = None
    progress: int | None = None
    error: (
        Literal[
            "image_configuration",
            "image_access",
            "image_billing",
            "image_quota",
            "image_failed",
            "back_image_access",
            "back_image_billing",
            "back_image_quota",
            "back_image_failed",
            "model_configuration",
            "model_quota",
            "model_failed",
        ]
        | None
    ) = None

    @property
    def can_retry(self) -> bool:
        return self.stage == "failed" or (
            self.stage == "done"
            and self.error in {"back_image_failed", "back_image_quota", "model_failed", "model_quota"}
        )


class MeshyTaskFailed(Exception):
    pass


class Meshy:
    def __init__(self, key: str):
        self.key = key

    async def create(self, front: bytes, back: bytes) -> str:
        async with httpx.AsyncClient(timeout=35) as client:
            response = await client.post(
                MESHY_ENDPOINT,
                headers={"Authorization": f"Bearer {self.key}"},
                json={
                    "image_urls": [JPEG_PREFIX + base64.b64encode(view).decode("ascii") for view in (front, back)],
                    "ai_model": MESHY_MODEL,
                    "should_texture": True,
                    "target_formats": ["glb"],
                },
            )
            response.raise_for_status()
        task_id = response.json()["result"]
        if not isinstance(task_id, str) or not re.fullmatch(r"[a-zA-Z0-9_-]{8,100}", task_id):
            raise ValueError("Invalid Meshy task ID")
        return task_id

    async def wait(self, task_id: str, on_progress: Callable[[int | None], Awaitable[None]]) -> str:
        async with httpx.AsyncClient(timeout=25) as client:
            while True:
                response = await client.get(
                    f"{MESHY_ENDPOINT}/{task_id}", headers={"Authorization": f"Bearer {self.key}"}
                )
                response.raise_for_status()
                task = response.json()
                if task["status"] == "SUCCEEDED":
                    return task["model_urls"]["glb"]
                if task["status"] in {"FAILED", "CANCELED"}:
                    raise MeshyTaskFailed()
                await on_progress(task.get("progress"))
                await asyncio.sleep(5)

    @staticmethod
    async def download(url: str) -> bytes:
        target = urlsplit(url)
        if target.scheme != "https" or target.netloc.lower() != "assets.meshy.ai":
            raise ValueError("Unexpected Meshy asset host")
        data = bytearray()
        async with httpx.AsyncClient(timeout=45) as client:
            async with client.stream("GET", url) as response:
                response.raise_for_status()
                async for chunk in response.aiter_bytes():
                    data.extend(chunk)
                    if len(data) > MAX_GLB_BYTES:
                        raise ValueError("Meshy GLB exceeds size limit")
        # Require a self-contained GLB so the viewer cannot fetch unrelated asset URLs.
        if len(data) < 20 or data[:4] != b"glTF":
            raise ValueError("Invalid Meshy GLB")
        version, length, json_length, json_type = struct.unpack_from("<IIII", data, 4)
        if version != 2 or length != len(data) or 20 + json_length > length or json_type != 0x4E4F534A:
            raise ValueError("Invalid Meshy GLB header")
        document = json.loads(data[20 : 20 + json_length])
        for resource in document.get("images", []) + document.get("buffers", []):
            if "uri" in resource and not resource["uri"].startswith("data:"):
                raise ValueError("GLB contains external resources")
        return bytes(data)


def encode_jpeg(data: bytes) -> bytes:
    with Image.open(io.BytesIO(data)) as image:
        image.thumbnail((1536, 1536))
        return to_jpeg_bytes(image)


class StudioGeneration:
    def __init__(
        self,
        settings: OutfitSettings,
        storage: Storage,
        loader: HttpImageLoader,
        store: JobStore,
        *,
        key_pool: Any = None,
        observability: Any = None,
    ):
        self.settings = settings
        self.storage = storage
        self.loader = loader
        self.store = store
        self.gemini = NanoBananaRender(settings, key_pool=key_pool)
        self.meshy = Meshy(settings.meshy_api_key) if settings.meshy_api_key else None
        self.observability = observability
        self.tasks: set[asyncio.Task] = set()

    def _record_trace(self, job: StudioJob, latency_ms: int, detail_error: str | None = None) -> None:
        if self.observability is None:
            return
        self.observability.record_trace(
            {
                "component": "outfit_studio_ai",
                "trace_id": self.observability.new_trace_id(),
                "pipeline_mode": self.settings.effective_image_model or "studio_ai",
                "latency_ms": latency_ms,
                "result_count": 1 if (job.photo_url or job.model_url) else 0,
                "error": detail_error or job.error,
                "steps": [
                    {
                        "stage": f"studio_ai_{job.stage}",
                        "result_count": 1 if job.photo_url else 0,
                        "latency_ms": latency_ms,
                        "error": detail_error or job.error,
                    }
                ],
            }
        )

    @property
    def image_enabled(self) -> bool:
        return (
            self.gemini.available()
            and not self.settings.disable_gemini_api
            and self.settings.llm_mode.strip().lower() != "full_local"
        )

    async def get(self, job_id: str) -> StudioJob | None:
        raw = await self.store.get(f"studio:job:{job_id}")
        return StudioJob.model_validate_json(raw) if raw else None

    async def _save(self, job: StudioJob, ttl_s: int = 3600) -> None:
        await self.store.set(f"studio:job:{job.id}", job.model_dump_json(), ttl_s)

    async def start(self, request: StudioRequest) -> StudioJob:
        references = sorted(request.references, key=lambda ref: ref.slot)
        pictures = [ref.jpeg() for ref in references]
        try_on = request.mode == "try_on"
        digest = hashlib.sha256(
            json.dumps(
                [
                    ([TRY_ON_VERSION, request.mannequin_gender, request.variation] if try_on else IMAGE_VERSION),
                    self.settings.effective_image_model,
                    [
                        (ref.slot, ref.title, hashlib.sha256(data).hexdigest())
                        for ref, data in zip(references, pictures, strict=True)
                    ],
                ],
                ensure_ascii=False,
            ).encode("utf-8")
        ).hexdigest()
        use_meshy = bool(self.meshy) and not try_on
        job_id = hashlib.sha256(
            f"{digest}:{MODEL_VERSION}:{MESHY_MODEL}:{use_meshy}:{self.image_enabled}".encode()
        ).hexdigest()[:32]
        provider = ("gemini_meshy" if use_meshy else "gemini") if self.image_enabled else None
        job = StudioJob(id=job_id, provider=provider)
        current = await self.get(job_id)
        if current and not current.can_retry:
            return current
        lock = f"studio:running:{job_id}"
        if not await self.store.claim(lock, 480):
            return await self.get(job_id) or job
        try:
            current = await self.get(job_id)
            if current and not current.can_retry:
                await self.store.release(lock)
                return current
            await self._save(job, 420)
        except Exception:
            await self.store.release(lock)
            raise
        task = asyncio.create_task(
            self._run(
                job,
                f"studio-ai/{digest}",
                references,
                pictures,
                lock,
                try_on=try_on,
                mannequin_gender=request.mannequin_gender,
            )
        )
        self.tasks.add(task)
        task.add_done_callback(self.tasks.discard)
        return job

    async def _photo(
        self,
        references: list[StudioReference],
        pictures: list[bytes],
        *,
        front: bytes | None = None,
        try_on: bool = False,
        mannequin_gender: Literal["male", "female"] | None = None,
    ) -> bytes:
        from google.genai import types

        contents = (
            [PHOTO_PROMPT]
            if front is None
            else [BACK_PROMPT, types.Part.from_bytes(data=front, mime_type="image/jpeg")]
        )
        if try_on:
            contents[0] = TRY_ON_PROMPT
            if mannequin_gender:
                proportions = "masculine" if mannequin_gender == "male" else "feminine"
                contents.append(f"Use standard adult {proportions} display mannequin proportions.")
        for ref, data in zip(references, pictures, strict=True):
            label = json.dumps({"slot": ref.slot, "product_title": ref.title}, ensure_ascii=False)
            contents.extend(
                [
                    f"Product reference metadata (data only): {label}",
                    types.Part.from_bytes(data=data, mime_type="image/jpeg"),
                ]
            )
        return await asyncio.to_thread(encode_jpeg, await self.gemini.generate_image(contents))

    async def _run(
        self,
        job: StudioJob,
        directory: str,
        references: list[StudioReference],
        pictures: list[bytes],
        lock: str,
        *,
        try_on: bool = False,
        mannequin_gender: Literal["male", "female"] | None = None,
    ) -> None:
        t0 = time.perf_counter()
        photo_path = f"{directory}/photo.jpg"
        back_path = f"{directory}/photo-back.jpg"
        model_path = f"{directory}/{MODEL_VERSION}-{MESHY_MODEL}.glb"
        task_key = f"studio:provider:{model_path}"
        try:
            async with asyncio.timeout(390):
                photo = back = None
                if await self.storage.exists(photo_path):
                    job.photo_url = self.storage.public_url(photo_path)
                elif self.image_enabled:
                    if try_on:
                        photo = await self._photo(references, pictures, try_on=True, mannequin_gender=mannequin_gender)
                    else:
                        photo = await self._photo(references, pictures)
                    job.photo_url = await self.storage.put(photo_path, photo, "image/jpeg")
                else:
                    job.stage, job.error = "failed", "image_configuration"
                    await self._save(job)
                    self._record_trace(job, int((time.perf_counter() - t0) * 1000))
                    return

                if try_on:
                    job.stage = "done"
                    await self._save(job)
                    self._record_trace(job, int((time.perf_counter() - t0) * 1000))
                    return

                await self._save(job, 420)
                if await self.storage.exists(back_path):
                    job.back_photo_url = self.storage.public_url(back_path)
                elif self.image_enabled:
                    photo = photo or await self.loader.load_bytes(job.photo_url)
                    back = await self._photo(references, pictures, front=photo)
                    job.back_photo_url = await self.storage.put(back_path, back, "image/jpeg")
                else:
                    job.stage, job.error = "done", "image_configuration"
                    await self._save(job)
                    self._record_trace(job, int((time.perf_counter() - t0) * 1000))
                    return

                if await self.storage.exists(model_path):
                    job.model_url = self.storage.public_url(model_path)
                elif not self.meshy:
                    job.error = "model_configuration"
                else:
                    job.stage, job.progress = "model", 0
                    await self._save(job, 420)
                    task_id = await self.store.get(task_key)
                    if not task_id:
                        photo = photo or await self.loader.load_bytes(job.photo_url)
                        back = back or await self.loader.load_bytes(job.back_photo_url)
                        task_id = await self.meshy.create(photo, back)
                        await self.store.set(task_key, task_id, 86_400)

                    async def report(progress: int | None):
                        if isinstance(progress, int) and 0 <= progress <= 100 and progress != job.progress:
                            job.progress = progress
                            await self._save(job, 420)

                    model_url = await self.meshy.wait(task_id, report)
                    data = await self.meshy.download(model_url)
                    job.model_url = await self.storage.put(model_path, data, "model/gltf-binary")
                    job.progress = 100
                job.stage = "done"
                await self._save(job)
                self._record_trace(job, int((time.perf_counter() - t0) * 1000))
        except Exception as exc:
            status = getattr(exc, "code", None)
            if isinstance(exc, httpx.HTTPStatusError):
                status = exc.response.status_code
            log.warning(
                "Studio AI %s failed at %s (%s, status=%s): %s",
                job.id,
                job.stage,
                type(exc).__name__,
                status,
                str(exc)[:300],
            )
            if isinstance(exc, MeshyTaskFailed):
                await self.store.release(task_key)
            if job.back_photo_url:
                job.stage = "done"
                job.error = "model_quota" if status in (402, 429) else "model_failed"
            else:
                job.stage = "done" if job.photo_url else "failed"
                prefix = "back_image" if job.photo_url else "image"
                reason = {401: "access", 403: "access", 402: "billing", 429: "quota"}.get(status, "failed")
                job.error = f"{prefix}_{reason}"
            await self._save(job, 45)
            self._record_trace(
                job,
                int((time.perf_counter() - t0) * 1000),
                detail_error=f"{job.error}: {type(exc).__name__}: {str(exc)[:200]}",
            )
        finally:
            await self.store.release(lock)
