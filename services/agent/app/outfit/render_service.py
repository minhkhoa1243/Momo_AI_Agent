"""Pipeline 3 — Render lên hình nhân (C8, C10). Endpoint: POST /v1/outfit/render (202) + GET /v1/outfit/render/{id}

    start:  lấy combo + hình nhân → flat-lay dự phòng → tra cache (mannequin, tập món)
            → có cache: trả "done" ngay | không: tạo job "queued" + chạy nền
    _run:   preparing (tải ảnh) → removing_background → rendering:<provider> (thử lần lượt chuỗi
            RENDER_PROVIDERS, mỗi provider có timeout riêng) → uploading → done
            Quá RENDER_TIMEOUT_S hoặc mọi provider lỗi → "failed" + fallback_flatlay_url (UI hiện flat-lay).

Web hỏi lại trạng thái mỗi ~2 giây. Mọi bước + thời gian nằm trong job.trace để debug.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import time
import uuid

from .flatlay import flatlay_path
from .schemas import Combo, Mannequin, RenderJob, RenderRequest
from .trace import Tracer

log = logging.getLogger("outfit")
JOB_TTL_S = 3600
CACHE_TTL_S = 30 * 24 * 3600


class NotFound(Exception):
    pass


def render_cache_key(mannequin_id: str, combo: Combo, chain: list[str]) -> str:
    parts = sorted(
        i.product.id if i.product else (i.source_item.image_url or i.source_item.id)  # type: ignore[union-attr]
        for i in combo.items
    )
    raw = f"{mannequin_id}|{'+'.join(chain)}|{'|'.join(parts)}"
    return hashlib.sha1(raw.encode()).hexdigest()[:20]


def _content_type(data: bytes) -> tuple[str, str]:
    return ("image/png", "png") if data[:8] == b"\x89PNG\r\n\x1a\n" else ("image/jpeg", "jpg")


class RenderService:
    def __init__(
        self,
        chain,
        loader,
        storage,
        store,
        bg_remover,
        flatlay,
        catalog: dict[str, Mannequin],
        settings,
        emit_event=None,
    ):
        self.chain = chain
        self.loader = loader
        self.storage = storage
        self.store = store
        self.bg_remover = bg_remover
        self.flatlay = flatlay
        self.catalog = catalog
        self.settings = settings
        self.emit_event = emit_event or (lambda type_, payload: log.info("event %s %s", type_, payload))
        self._tasks: dict[str, asyncio.Task] = {}

    async def _save(self, job: RenderJob) -> None:
        await self.store.set(f"render:{job.render_id}", job.model_dump_json(), JOB_TTL_S)

    async def get(self, render_id: str) -> RenderJob | None:
        raw = await self.store.get(f"render:{render_id}")
        return RenderJob.model_validate_json(raw) if raw else None

    async def _combo(self, req: RenderRequest) -> Combo:
        if req.combo:
            return req.combo
        raw = await self.store.get(f"combo:{req.combo_id}")
        if not raw:
            raise NotFound(f"combo {req.combo_id} không còn trong store (hết hạn 2 giờ?) — gửi kèm combo đầy đủ")
        return Combo.model_validate_json(raw)

    async def start(self, req: RenderRequest) -> RenderJob:
        combo = await self._combo(req)
        mannequin = self.catalog.get(req.mannequin_id)
        if not mannequin:
            raise NotFound(f"mannequin {req.mannequin_id} không tồn tại")
        expected_flatlay = self.storage.public_url(flatlay_path(combo.id))
        fallback = expected_flatlay if combo.flatlay_url == expected_flatlay else await self.flatlay.build(combo)
        key = render_cache_key(mannequin.id, combo, [p.name for p in self.chain])
        job = RenderJob(
            render_id=uuid.uuid4().hex[:16],
            status="queued",
            mannequin_id=mannequin.id,
            combo_id=combo.id,
            fallback_flatlay_url=fallback,
        )
        cached = None if req.force else await self.store.get(f"render_cache:{key}")
        if cached:
            job.status, job.step, job.image_url, job.cached, job.duration_ms = "done", "done", cached, True, 0
            await self._save(job)
            return job
        await self._save(job)
        task = asyncio.create_task(self._run(job, combo, mannequin, key))
        self._tasks[job.render_id] = task
        task.add_done_callback(lambda _t, rid=job.render_id: self._tasks.pop(rid, None))
        return job

    async def run_blocking(self, req: RenderRequest) -> RenderJob:
        """Dùng trong job/script (prerender, benchmark): chờ render xong rồi trả kết quả."""
        job = await self.start(req)
        task = self._tasks.get(job.render_id)
        if task:
            await task
        return await self.get(job.render_id) or job

    async def _step(self, job: RenderJob, step: str, status: str = "running") -> None:
        job.status, job.step = status, step  # type: ignore[assignment]
        await self._save(job)

    async def _run(self, job: RenderJob, combo: Combo, mannequin: Mannequin, key: str) -> None:
        tr = Tracer("render", job.render_id)
        t0 = time.perf_counter()
        try:
            async with asyncio.timeout(self.settings.render_timeout_s):
                await self._step(job, "preparing")
                async with tr.step("load_images") as s:
                    m_img = await self.loader.load(mannequin.image_url)
                    items = [i for i in combo.items if i.image_url]
                    imgs = await asyncio.gather(*(self.loader.load(i.image_url) for i in items))  # type: ignore[arg-type]
                    s["n"] = len(imgs)
                await self._step(job, "removing_background")
                async with tr.step("remove_background", provider=self.bg_remover.name):
                    garments = [
                        (i.slot, await asyncio.to_thread(self.bg_remover.remove, im))
                        for i, im in zip(items, imgs, strict=True)
                    ]
                data: bytes | None = None
                for prov in self.chain:
                    if not prov.available():
                        tr.fail(f"render:{prov.name}", "provider chưa cấu hình key/model — bỏ qua")
                        continue
                    await self._step(job, f"rendering:{prov.name}")
                    try:
                        async with tr.step(f"render:{prov.name}"):
                            data = await asyncio.wait_for(
                                prov.render(m_img, garments), self.settings.render_provider_timeout_s
                            )
                        job.provider = prov.name
                        break
                    except Exception:  # đã ghi trong trace; thử provider kế
                        continue
                if data is None:
                    raise RuntimeError("Mọi render provider đều lỗi — dùng flat-lay")
                await self._step(job, "uploading")
                async with tr.step("upload"):
                    ct, ext = _content_type(data)
                    url = await self.storage.put(f"renders/{key}.{ext}", data, ct)
                await self.store.set(f"render_cache:{key}", url, CACHE_TTL_S)
                job.status, job.step, job.image_url = "done", "done", url
        except TimeoutError:
            job.status, job.error = "failed", f"Quá {self.settings.render_timeout_s:.0f}s — dùng flat-lay"
            tr.fail("timeout", job.error)
        except Exception as e:
            job.status, job.error = "failed", f"{type(e).__name__}: {e}"
        finally:
            job.duration_ms = round((time.perf_counter() - t0) * 1000, 1)
            job.trace = tr.steps
            await self._save(job)
            self.emit_event(
                "render",
                {
                    "render_id": job.render_id,
                    "status": job.status,
                    "provider": job.provider,
                    "duration_ms": job.duration_ms,
                    "mannequin_id": job.mannequin_id,
                },
            )
