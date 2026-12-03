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
    rear = io.BytesIO()
    Image.new("RGB", (16, 24), "navy").save(rear, "JPEG")
    generate = AsyncMock(side_effect=[photo, rear.getvalue()])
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
        assert progress.photo_url and progress.back_photo_url and not progress.model_url
    finally:
        finish_meshy.set()
        await asyncio.gather(*tasks)
    completed = await service.get(first.id)
    assert completed.stage == "done" and completed.model_url.endswith(".glb")
    assert generate.await_count == 2
    create.assert_awaited_once()
    front, back = create.await_args.args
    assert front != back
    assert generate.await_args.args[0][1].inline_data.data == front
    assert (await service.start(request)).model_url == completed.model_url


@pytest.mark.asyncio
async def test_try_on_uses_all_garments_once_and_regenerate_bypasses_cache(tmp_path, monkeypatch):
    service = studio(tmp_path, "test-meshy")
    photo, original = outfit()
    request = StudioRequest(references=original.references, mode="try_on", mannequin_gender="male")
    generate = AsyncMock(return_value=photo)
    create = AsyncMock()
    monkeypatch.setattr(service.gemini, "generate_image", generate)
    monkeypatch.setattr(service.meshy, "create", create)
    first = await service.start(request)
    await asyncio.gather(*service.tasks)

    complete = await service.get(first.id)
    assert complete.stage == "done" and complete.provider == "gemini" and complete.error is None
    assert complete.photo_url and not complete.back_photo_url and not complete.model_url
    prompt, context, *reference_parts = generate.await_args.args[0]
    assert "wooden wardrobes" in prompt and "head to soles" in prompt
    assert "masculine" in context
    assert len(reference_parts) == 6
    assert all(part.inline_data.data == photo for part in reference_parts[1::2])
    assert all(
        f'"slot": "{slot}"' in label
        for slot, label in zip(
            ("bottom", "shoes", "top"),
            reference_parts[::2],
            strict=True,
        )
    )
    assert (await service.start(request)).id == first.id
    generate.assert_awaited_once()
    create.assert_not_called()

    second = await service.start(request.model_copy(update={"variation": "b" * 32}))
    await asyncio.gather(*service.tasks)
    assert second.id != first.id and (await service.get(second.id)).photo_url != complete.photo_url
    assert generate.await_count == 2


@pytest.mark.asyncio
async def test_photo_only_keeps_both_views_without_meshy(tmp_path, monkeypatch):
    service = studio(tmp_path)
    photo, request = outfit()
    generate = AsyncMock(return_value=photo)
    monkeypatch.setattr(service.gemini, "generate_image", generate)
    started = await service.start(request)
    await asyncio.gather(*service.tasks)
    completed = await service.get(started.id)
    assert completed.stage == "done"
    assert completed.photo_url and completed.back_photo_url and completed.error == "model_configuration"
    assert generate.await_count == 2


@pytest.mark.asyncio
async def test_back_view_quota_keeps_front_and_skips_meshy(tmp_path, monkeypatch):
    class QuotaError(Exception):
        code = 429

    service = studio(tmp_path, "test-meshy")
    photo, request = outfit()
    create = AsyncMock()
    generate = AsyncMock(side_effect=[photo, QuotaError(), photo])
    monkeypatch.setattr(service.gemini, "generate_image", generate)
    monkeypatch.setattr(service.meshy, "create", create)
    started = await service.start(request)
    await asyncio.gather(*service.tasks)
    completed = await service.get(started.id)
    assert completed.stage == "done" and completed.error == "back_image_quota"
    assert completed.photo_url and not completed.back_photo_url and not completed.model_url
    create.assert_not_called()

    monkeypatch.setattr(service.meshy, "wait", AsyncMock(return_value="https://assets.meshy.ai/model.glb"))
    monkeypatch.setattr(service.meshy, "download", AsyncMock(return_value=b"test-glb"))
    retried = await service.start(request)
    assert retried.id == completed.id and retried.stage == "image"
    await asyncio.gather(*service.tasks)
    recovered = await service.get(retried.id)
    assert recovered.photo_url == completed.photo_url
    assert recovered.back_photo_url and recovered.model_url
    assert generate.await_count == 3
    create.assert_awaited_once()


@pytest.mark.asyncio
@pytest.mark.parametrize(("status", "reason"), [(401, "access"), (403, "access"), (402, "billing"), (429, "quota")])
async def test_gemini_error_is_reported_without_synthetic_output(tmp_path, monkeypatch, status, reason):
    class GoogleError(Exception):
        code = status

    service = studio(tmp_path)
    _, request = outfit()
    monkeypatch.setattr(service.gemini, "generate_image", AsyncMock(side_effect=GoogleError))
    started = await service.start(request)
    await asyncio.gather(*service.tasks)
    completed = await service.get(started.id)
    assert completed.stage == "failed" and completed.error == f"image_{reason}"
    assert completed.photo_url is None and completed.model_url is None
