"""Render phải luôn kết thúc: provider lỗi → thử provider kế; tất cả lỗi → failed + flat-lay dự phòng."""

import asyncio

from app.outfit.providers.embedding import ColorHistogramEmbedder, cosine
from app.outfit.schemas import ComposeConstraints, ComposeRequest, GarmentItem, RenderRequest


class Boom:
    name = "boom"

    def available(self):
        return True

    async def render(self, mannequin, garments):
        raise RuntimeError("provider sập")


class Slow:
    name = "slow"

    def available(self):
        return True

    async def render(self, mannequin, garments):
        await asyncio.sleep(10)


async def _combo(container):
    req = ComposeRequest(
        gender="female",
        seed=1,
        items=[
            GarmentItem(id="tops_0", category="tops", color="white"),
            GarmentItem(id="bottoms_1", category="bottoms", color="black"),
        ],
        constraints=ComposeConstraints(),
    )
    return (await container.compose.run(req)).combos[0]


async def test_falls_through_to_next_provider(container):
    local = container.render.chain[0]
    container.render.chain = [Boom(), local]
    job = await container.render.run_blocking(
        RenderRequest(combo=await _combo(container), mannequin_id="female_medium_regular")
    )
    assert job.status == "done" and job.provider == "local"
    assert any(s.name == "render:boom" and not s.ok for s in job.trace)


async def test_all_fail_gives_flatlay(container):
    container.render.chain = [Boom()]
    job = await container.render.run_blocking(
        RenderRequest(combo=await _combo(container), mannequin_id="female_medium_regular")
    )
    assert job.status == "failed" and job.fallback_flatlay_url and job.image_url is None


async def test_global_timeout(container):
    container.render.chain = [Slow()]
    container.settings.render_timeout_s = 0.5
    job = await container.render.run_blocking(
        RenderRequest(combo=await _combo(container), mannequin_id="female_medium_regular")
    )
    assert job.status == "failed" and "Quá" in job.error


async def test_embedding_same_product_more_similar(container):
    e = ColorHistogramEmbedder()
    p = {x.id: x for x in container.search.products}
    load = container.loader.load
    a = e.embed(await load(p["m_bomber_olive"].images[0]))
    a2 = e.embed((await load(p["m_bomber_olive"].images[0])).resize((300, 300)))
    b = e.embed(await load(p["f_dress_red"].images[0]))
    assert len(a) == 512
    assert cosine(a, a2) > 0.95 > cosine(a, b)
