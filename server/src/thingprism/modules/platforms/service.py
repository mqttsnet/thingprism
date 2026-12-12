"""The platform catalog, the fields a platform version carries and the checks before publishing.

Platform-specific fields of a variant are kept as one JSON object next to its title, text and
cover. ``normalize_fields`` gives every platform's object the same canonical shape, so equal
content hashes the same; ``check`` lists what the platform would refuse (errors) or what is
worth a look (warnings), including the compliance checks in ``compliance.py``. The checks run on
every draft save and again before publishing (M4).
"""

import re
import unicodedata
import uuid
from dataclasses import dataclass
from typing import Any

from thingprism.core.errors import AppError

from . import compliance
from .catalog import (
    AUTOMATION_LABELS,
    BY_ID,
    FORMAT_LABELS,
    OPTION_CHOICES,
    OPTION_LABELS,
    PLATFORMS,
    Platform,
)
from .schemas import (
    Channel,
    Choice,
    FormatKind,
    FormatOut,
    Issue,
    IssueLevel,
    OptionOut,
    PlatformOut,
    PostOption,
)

TAG_LENGTH = 20
MAX_TAGS = 30
_PRICE = re.compile(r"\d{1,7}(?:\.\d{1,2})?")
_TAG_STRIP = re.compile(r"^[#＃\s]+|[#＃\s]+$")


class UnknownPlatform(AppError):
    status = 422
    code = "unknown_platform"


class InvalidFields(AppError):
    status = 422
    code = "invalid_platform_fields"


@dataclass(frozen=True, slots=True)
class Post:
    """What a platform version says, as the checks see it."""

    title: str
    text: str
    images: int
    cover: bool
    fields: dict[str, Any]
    ai: bool = False
    """The work contains AI-generated content (an accepted AI suggestion)."""


def _out(platform: Platform) -> PlatformOut:
    return PlatformOut(
        id=platform.id,
        name=platform.name,
        short=platform.short,
        description=platform.description,
        formats=[
            FormatOut(
                kind=f.kind,
                label=FORMAT_LABELS[f.kind],
                automation=f.automation,
                automation_label=AUTOMATION_LABELS[f.automation],
                images_min=f.images_min,
                images_max=f.images_max,
                video=f.video,
            )
            for f in platform.formats
        ],
        title_max=platform.title_max,
        text_max=platform.text_max,
        tags_max=platform.tags_max,
        cover_ratios=list(platform.cover_ratios),
        options=[
            OptionOut(
                key=key,
                label=OPTION_LABELS[key],
                choices=[Choice(value=v, label=label) for v, label in _choices(platform, key)],
            )
            for key in platform.options
        ],
        price=platform.price,
        tips=list(platform.tips),
        preview=platform.preview,
        channel=platform.channel,
        region=platform.region,
        automation_note=platform.automation_note,
        semi_recommended=platform.semi_recommended,
    )


def _choices(platform: Platform, option: PostOption) -> tuple[tuple[str, str], ...]:
    choices = OPTION_CHOICES[option]
    if option == PostOption.DECLARATION:
        choices = tuple((v, label) for v, label in choices if v == "default" or v in platform.declarations)
    return choices


def declares_ai(platform_id: str) -> bool:
    """The platform's declaration option can say 内容由 AI 生成."""
    p = platform(platform_id)
    return PostOption.DECLARATION in p.options and "ai" in p.declarations


def list_platforms() -> list[PlatformOut]:
    return [_out(p) for p in PLATFORMS]


def platform(platform_id: str) -> Platform:
    found = BY_ID.get(platform_id)
    if found is None:
        raise UnknownPlatform("不支持这个平台", details={"platform": platform_id})
    return found


def platform_name(platform_id: str | None) -> str:
    found = BY_ID.get(platform_id or "")
    return found.name if found else (platform_id or "")


def is_known(platform_id: str) -> bool:
    return platform_id in BY_ID


def is_official(platform_id: str | None) -> bool:
    """Published through the platform's official API rather than its website."""
    found = BY_ID.get(platform_id or "")
    return found is not None and found.channel == Channel.OFFICIAL


def official_ids() -> list[str]:
    return [p.id for p in PLATFORMS if p.channel == Channel.OFFICIAL]


def text_length(platform_id: str, text: str) -> int:
    """How the platform counts the text against ``text_max``."""
    if platform(platform_id).count_wide:
        return sum(2 if unicodedata.east_asian_width(c) in ("W", "F") else 1 for c in text)
    return len(text)


def default_fields(platform_id: str, *, ai: bool = False) -> dict[str, Any]:
    """A new platform version's fields. For a work with AI-generated content the declaration
    starts at 内容由 AI 生成 where the platform offers it."""
    return normalize_fields(platform_id, {"declaration": "ai"} if ai and declares_ai(platform_id) else {})


def normalize_fields(platform_id: str, raw: Any) -> dict[str, Any]:
    """Validate a variant's platform fields and return them in canonical form.

    Keys a platform does not use are dropped; missing ones get their defaults.
    """
    p = platform(platform_id)
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise InvalidFields("平台设置格式不正确")
    formats = [f.kind.value for f in p.formats]
    fmt = raw.get("format") or formats[0]
    if fmt not in formats:
        raise InvalidFields(f"{p.name}不支持这种内容形式", details={"format": fmt})
    fields: dict[str, Any] = {"format": fmt, "tags": _tags(raw.get("tags", []))}

    video = raw.get("video_asset_id")
    fields["video_asset_id"] = str(_uuid(video, "视频")) if video else None
    if p.price:
        fields["price"] = _price(raw.get("price", ""))
    for option in p.options:
        value = raw.get(option.value) or "default"
        if value not in {v for v, _ in _choices(p, option)}:
            raise InvalidFields(f"{OPTION_LABELS[option]}的选项无效", details={option.value: value})
        fields[option.value] = value
    return fields


def video_asset_id(fields: dict[str, Any]) -> uuid.UUID | None:
    value = fields.get("video_asset_id")
    return uuid.UUID(value) if value else None


def _tags(raw: Any) -> list[str]:
    if not isinstance(raw, list) or any(not isinstance(t, str) for t in raw):
        raise InvalidFields("话题格式不正确")
    tags: list[str] = []
    for item in raw:
        tag = _TAG_STRIP.sub("", " ".join(item.split()))
        if not tag:
            continue
        if len(tag) > TAG_LENGTH:
            raise InvalidFields(f"话题不能超过 {TAG_LENGTH} 个字", details={"tag": tag})
        if tag not in tags:
            tags.append(tag)
    if len(tags) > MAX_TAGS:
        raise InvalidFields(f"话题最多 {MAX_TAGS} 个")
    return tags


def _price(raw: Any) -> str:
    if raw is None or raw == "":
        return ""
    value = str(raw).strip().lstrip("¥￥").strip()
    if not _PRICE.fullmatch(value) or not any(c in "123456789" for c in value):
        raise InvalidFields("售价须为大于零的金额，最多两位小数；也可以留空，在平台发布时再填")
    return value


def _uuid(value: Any, label: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        raise InvalidFields(f"{label}无效") from None


def check(platform_id: str, post: Post) -> list[Issue]:
    """What the platform would refuse (errors) and what is worth a look (warnings)."""
    p = platform(platform_id)
    fmt = next((f for f in p.formats if f.kind.value == post.fields.get("format")), p.formats[0])
    issues: list[Issue] = []

    def add(code: str, level: IssueLevel, field: str, message: str) -> None:
        issues.append(Issue(code=code, level=level, field=field, message=message))

    title = post.title.strip()
    if p.title_max is not None:
        if not title:
            add("title_missing", IssueLevel.WARNING, "title", "还没有标题")
        elif len(title) > p.title_max:
            add(
                "title_too_long",
                IssueLevel.ERROR,
                "title",
                f"标题 {len(title)} 字，超过{p.name}的 {p.title_max} 字上限",
            )
    text = post.text.strip()
    # Without a separate title field the title is published as the first line of the text.
    length = text_length(p.id, text) + (text_length(p.id, title) + 1 if p.title_max is None and title else 0)
    if not text and not (p.title_max is None and title):
        add("text_missing", IssueLevel.WARNING, "text", "正文是空的")
    elif length > p.text_max:
        if p.count_wide:
            message = f"正文 {length} 个字符，超过{p.name}的 {p.text_max} 字符上限（中文按 2 个字符计）"
        else:
            message = f"正文 {length} 字，超过{p.name}的 {p.text_max} 字上限"
        add("text_too_long", IssueLevel.ERROR, "text", message)

    tags = post.fields.get("tags", [])
    if tags and p.tags_max == 0:
        add("tags_unsupported", IssueLevel.WARNING, "tags", f"{p.name}不使用话题，发布时会忽略")
    elif len(tags) > p.tags_max:
        message = f"话题 {len(tags)} 个，{p.name}建议不超过 {p.tags_max} 个"
        add("tags_too_many", IssueLevel.WARNING, "tags", message)

    if fmt.video:
        if not post.fields.get("video_asset_id"):
            add("video_missing", IssueLevel.ERROR, "video", "视频平台稿需要选择一个视频")
        if not post.cover:
            add("cover_missing", IssueLevel.WARNING, "cover", "还没有设置封面，平台会截取视频画面")
    else:
        if post.images < fmt.images_min:
            message = f"{FORMAT_LABELS[fmt.kind]}至少需要 {fmt.images_min} 张图片"
            add("images_missing", IssueLevel.ERROR, "images", message)
        elif post.images > fmt.images_max:
            add(
                "images_too_many",
                IssueLevel.ERROR,
                "images",
                f"图片 {post.images} 张，{p.name}最多 {fmt.images_max} 张",
            )
    if p.price and not post.fields.get("price"):
        add("price_missing", IssueLevel.WARNING, "price", "还没有填写售价，也可以在闲鱼发布时再填")
    issues += compliance.check(
        name=p.name,
        region=p.region,
        goods=fmt.kind == FormatKind.GOODS,
        title=title,
        text=text,
        ai=post.ai,
        declaration=post.fields.get("declaration") if PostOption.DECLARATION in p.options else None,
        declares_ai=declares_ai(p.id),
    )
    return issues


def format_label(kind: str) -> str:
    try:
        return FORMAT_LABELS[FormatKind(kind)]
    except ValueError:
        return kind


def writing_rules(platform_id: str, fields: dict[str, Any]) -> str:
    """The platform's rules, written for the model that adapts a post."""
    p = platform(platform_id)
    kind = format_label(fields.get("format", p.formats[0].kind.value))
    lines = [f"目标平台：{p.name}（{kind}）。{p.description}"]
    if p.title_max is None:
        lines.append("这个平台没有单独的标题，标题会作为正文第一句发布；标题仍然要短。")
    else:
        lines.append(f"标题不超过 {p.title_max} 个字。")
    if p.count_wide:
        lines.append(f"正文不超过 {p.text_max} 个字符，中文按 2 个字符计，约 {p.text_max // 2} 个汉字。")
    else:
        lines.append(f"正文不超过 {p.text_max} 个字。")
    if p.tags_max:
        lines.append(f"话题不超过 {p.tags_max} 个，每个不超过 {TAG_LENGTH} 个字，不带 # 号。")
    else:
        lines.append("这个平台不使用话题，话题一行留空。")
    lines.extend(f"- {tip}" for tip in p.tips)
    lines.append("- 不用「最」「第一」「顶级」这类绝对化用语，不写微信号、手机号等站外联系方式")
    return "\n".join(lines)
