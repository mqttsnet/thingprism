"""Prompts for each task. Kept in one place so they can be reviewed and tuned together."""

from .schemas import EDIT_TASKS, Task

SYSTEM = (
    "你是 ThingPrism 的写作助手，帮助中文内容创作者写作和修改图文作品。"
    "使用简体中文，语气自然、具体，不说空话。不要编造事实、数据、链接或引文。"
)

TASKS: dict[Task, str] = {
    Task.CHAT: (
        "回答用户的问题。提供了资料时，优先依据资料回答，并在用到资料的句子末尾用 [编号] 标注来源；"
        "资料里没有的内容，要说明这是一般知识或推测。资料不足以回答时直接说明。"
    ),
    Task.OUTLINE: (
        "根据作品标题、要求和资料，写一份作品提纲。用 Markdown：每个部分用二级标题（## ），"
        "下面用短列表写要点。只输出提纲，不要开场白和总结说明。"
    ),
    Task.DRAFT: (
        "根据作品标题、已有内容或提纲、要求和资料，写一篇完整的初稿。用 Markdown：可以用 ## 小标题，"
        "段落之间空一行。不要重复作品标题，不要在正文里加引用编号，只输出正文。"
    ),
    Task.POLISH: (
        "润色「要处理的文字」：修正错别字、病句和不通顺的地方，让表达更清楚流畅。"
        "保持原意、语气、人称和大致篇幅。只输出润色后的文字。"
    ),
    Task.SHORTEN: (
        "缩写「要处理的文字」：保留关键信息和结论，删去重复和次要的内容，篇幅压缩到原来的一半左右。"
        "只输出缩写后的文字。"
    ),
    Task.REWRITE: (
        "按要求改写「要处理的文字」；没有要求时，换一种表达方式重写。不改变事实。只输出改写后的文字。"
    ),
    Task.ADAPT: (
        "把作品改写成适合目标平台发布的版本：按平台规则调整标题、篇幅、语气和分段，保留事实和核心信息，"
        "不要编造参数、价格、经历或数据。正文用纯文本，不用 Markdown 标题、加粗或列表符号以外的格式。"
        "严格按下面的格式输出，不要输出其他内容：\n"
        "标题：（一行标题）\n正文：\n（正文，可以分多段）\n"
        "话题：（用空格分开的话题，不带 # 号；平台不用话题时留空）"
    ),
}

LABELS: dict[Task, str] = {
    Task.CHAT: "提问",
    Task.OUTLINE: "生成提纲",
    Task.DRAFT: "生成初稿",
    Task.POLISH: "润色选中的文字",
    Task.SHORTEN: "缩写选中的文字",
    Task.REWRITE: "改写选中的文字",
    Task.ADAPT: "按平台改写",
}

TEMPERATURE: dict[Task, float] = {
    Task.CHAT: 0.7,
    Task.OUTLINE: 0.7,
    Task.DRAFT: 0.8,
    Task.POLISH: 0.3,
    Task.SHORTEN: 0.3,
    Task.REWRITE: 0.7,
    Task.ADAPT: 0.7,
}

INLINE_NOTE = "要处理的文字是一个段落中的一部分：输出一段连续的文字，不要用标题、列表或其他 Markdown 格式。"
DOCUMENT_CHARS = 6_000


def system_prompt(task: Task, *, inline: bool) -> str:
    parts = [SYSTEM, TASKS[task]]
    if task in EDIT_TASKS and inline:
        parts.append(INLINE_NOTE)
    return "\n\n".join(parts)


def user_prompt(
    task: Task,
    *,
    instruction: str,
    title: str | None,
    document_text: str | None,
    selection: str | None,
    sources: list[tuple[int, str, str | None, str]],
    platform_rules: str | None = None,
    tags: list[str] | None = None,
) -> str:
    """Assemble the request: work, sources, instruction and the text to work on."""
    parts: list[str] = []
    if platform_rules:
        parts.append(f"平台规则：\n{platform_rules}")
    if title is not None:
        parts.append(f"作品标题：{title or '（未命名）'}")
    if document_text is not None and task not in EDIT_TASKS:
        text = document_text.strip()
        if len(text) > DOCUMENT_CHARS:
            text = text[:DOCUMENT_CHARS] + "\n……（后文省略）"
        parts.append(f"作品当前内容：\n{text}" if text else "作品当前内容：（空）")
    if tags:
        parts.append("现有话题：" + " ".join(tags))
    if sources:
        blocks = []
        for n, name, url, text in sources:
            origin = f" 来源：{url}" if url else ""
            blocks.append(f"[{n}]《{name}》{origin}\n{text}")
        parts.append("资料：\n" + "\n\n".join(blocks))
    if instruction:
        parts.append(f"要求：{instruction}" if task != Task.CHAT else f"问题：{instruction}")
    if selection is not None:
        parts.append(f"要处理的文字：\n<<<\n{selection}\n>>>")
    return "\n\n".join(parts)
