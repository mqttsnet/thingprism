"""``variants.*``: platform drafts derived from a work."""

import uuid
from typing import Any

from pydantic import Field

from thingprism.modules.content import service as content
from thingprism.modules.content.schemas import VariantCreate

from .base import Args, Tool, ToolContext


class CreateVariants(Args):
    work_id: uuid.UUID
    platforms: list[str] = Field(
        min_length=1, max_length=20, description="平台 ID 列表，可用 list_platforms 查看"
    )


def _create_variants(t: ToolContext, a: CreateVariants) -> dict[str, Any]:
    work = content.create_variants(t.session, t.ctx, a.work_id, VariantCreate(platforms=a.platforms))
    return {
        "variants": [
            {
                "variant_id": d.id,
                "platform": d.platform,
                "title": d.title,
                "link": t.link(f"works/{work.id}/variants/{d.id}"),
            }
            for d in work.documents
            if d.platform
        ]
    }


CAPABILITIES = [
    Tool(
        "create_variants",
        "生成平台稿",
        "从作品的母稿为指定平台生成平台稿；已有的平台会跳过。",
        "variants.write",
        CreateVariants,
        _create_variants,
    ),
]
