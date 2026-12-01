import asyncio
import base64
import io
from unittest.mock import AsyncMock

import pytest
from PIL import Image

from app.outfit.config import OutfitSettings
from app.outfit.providers.jobstore import MemoryJobStore
from app.outfit.providers.loader import HttpImageLoader
from app.outfit.providers.storage import LocalStorage
from app.outfit.studio_generation import JPEG_PREFIX, StudioGeneration, StudioRequest


def outfit():
    buf = io.BytesIO()
    Image.new("RGB", (16, 24), "gray").save(buf, "JPEG")
    photo = buf.getvalue()
    payload = JPEG_PREFIX + base64.b64encode(photo).decode()
    return photo, StudioRequest(
        references=[{"slot": slot, "title": slot, "image_data": payload} for slot in ("top", "bottom", "shoes")]
    )


def studio(tmp_path, meshy_api_key=""):
    settings = OutfitSettings(gemini_api_key="test", gemini_image_model="test-image", meshy_api_key=meshy_api_key)
    storage = LocalStorage(tmp_path, "http://localhost:8000")
    return StudioGeneration(settings, storage, HttpImageLoader(storage), MemoryJobStore())


@pytest.mark.asyncio
async def test_photo_is_visible_while_model_is_building_and_jobs_are_deduplicated(tmp_path, monkeypatch):
    service = studio(tmp_path, "test-meshy")
    photo, request = outfit()
    generate = AsyncMock(return_value=photo)
    monkeypatch.setattr(service.gemini, "generate_image", generate)
    create = AsyncMock(return_value="test-task")
    monkeypatch.setattr(service.meshy, "create", create)
    reached_meshy, finish_meshy = asyncio.Event(), asyncio.Event()

    async def wait(task_id, report):
        assert task_id == "test-task"
        await report(42)
        reached_meshy.set()
        await finish_meshy.wait()
        return "https://assets.meshy.ai/model.glb"

    monkeypatch.setattr(service.meshy, "wait", wait)
    monkeypatch.setattr(service.meshy, "download", AsyncMock(return_value=b"test-glb"))
    first, second = await asyncio.gather(service.start(request), service.start(request))
    assert first.id == second.id
    tasks = list(service.tasks)
    try:
        await asyncio.wait_for(reached_meshy.wait(), 2)
        progress = await service.get(first.id)
        assert progress.stage == "model" and progress.progress == 42
        assert progress.photo_url and not progress.model_url
    finally:
        finish_meshy.set()
        await asyncio.gather(*tasks)
    completed = await service.get(first.id)
    assert completed.stage == "done" and completed.model_url.endswith(".glb")
    assert generate.await_count == 2
    create.assert_awaited_once()
    assert (await service.start(request)).model_url == completed.model_url


@pytest.mark.asyncio
async def test_photo_only_keeps_photo_without_second_gemini_call(tmp_path, monkeypatch):
    service = studio(tmp_path)
    photo, request = outfit()
    generate = AsyncMock(return_value=photo)
    monkeypatch.setattr(service.gemini, "generate_image", generate)
    started = await service.start(request)
    await asyncio.gather(*service.tasks)
    completed = await service.get(started.id)
    assert completed.stage == "done"
    assert completed.photo_url and completed.error == "model_configuration"
    generate.assert_awaited_once()


@pytest.mark.asyncio
async def test_gemini_quota_is_reported_without_synthetic_output(tmp_path, monkeypatch):
    class QuotaError(Exception):
        code = 429

    service = studio(tmp_path)
    _, request = outfit()
    monkeypatch.setattr(service.gemini, "generate_image", AsyncMock(side_effect=QuotaError))
    started = await service.start(request)
    await asyncio.gather(*service.tasks)
    completed = await service.get(started.id)
    assert completed.stage == "failed" and completed.error == "image_quota"
    assert completed.photo_url is None and completed.model_url is None
