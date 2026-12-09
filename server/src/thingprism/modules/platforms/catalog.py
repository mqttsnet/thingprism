"""What each platform accepts. One entry per platform; adding a platform starts here.

Limits are the ones the platforms' publishing pages enforced when this was written. They change
from time to time: keep them conservative, and say in ``tips`` what a limit is for.
"""

from dataclasses import dataclass

from .schemas import Automation, FormatKind, PostOption


@dataclass(frozen=True, slots=True)
class Format:
    kind: FormatKind
    automation: Automation
    images_min: int = 0
    images_max: int = 0
    video: bool = False


@dataclass(frozen=True, slots=True)
class Platform:
    id: str
    name: str
    short: str
    description: str
    formats: tuple[Format, ...]
    title_max: int | None
    text_max: int
    tags_max: int
    cover_ratios: tuple[str, ...]
    options: tuple[PostOption, ...] = ()
    price: bool = False
    tips: tuple[str, ...] = ()
    preview: str = "note"


FORMAT_LABELS = {FormatKind.GALLERY: "图文", FormatKind.VIDEO: "视频", FormatKind.GOODS: "闲置宝贝"}
AUTOMATION_LABELS = {
    Automation.AUTO: "自动填写并提交",
    Automation.ASSISTED: "自动填写，由你确认后提交",
    Automation.MANUAL: "导出后手动发布",
}
OPTION_LABELS = {
    PostOption.VISIBILITY: "可见范围",
    PostOption.ALLOW_DOWNLOAD: "下载权限",
    PostOption.DECLARATION: "作品声明",
}
OPTION_CHOICES: dict[PostOption, tuple[tuple[str, str], ...]] = {
    PostOption.VISIBILITY: (("default", "平台默认"), ("public", "公开"), ("private", "仅自己可见")),
    PostOption.ALLOW_DOWNLOAD: (("default", "平台默认"), ("allow", "允许下载"), ("disallow", "不允许下载")),
    PostOption.DECLARATION: (("default", "不声明"), ("original", "声明原创")),
}

PLATFORMS: tuple[Platform, ...] = (
    Platform(
        id="xiaohongshu",
        name="小红书",
        short="红",
        description="图文笔记和短视频。标题短、首图决定点击，正文适合分段短句。",
        formats=(
            Format(FormatKind.GALLERY, Automation.AUTO, images_min=1, images_max=18),
            Format(FormatKind.VIDEO, Automation.AUTO, video=True),
        ),
        title_max=20,
        text_max=1000,
        tags_max=10,
        cover_ratios=("3:4", "1:1", "4:3"),
        options=(PostOption.VISIBILITY, PostOption.DECLARATION),
        tips=(
            "标题不超过 20 字，把最吸引人的信息放在前面",
            "正文分段、多用短句，可以适度使用表情符号",
            "话题放在正文末尾，3 到 5 个最常见",
            "首图建议竖版 3:4",
        ),
    ),
    Platform(
        id="douyin",
        name="抖音",
        short="抖",
        description="短视频为主，也支持图文。作品描述和话题会显示在画面下方。",
        formats=(
            Format(FormatKind.VIDEO, Automation.AUTO, video=True),
            Format(FormatKind.GALLERY, Automation.ASSISTED, images_min=1, images_max=35),
        ),
        title_max=30,
        text_max=1000,
        tags_max=5,
        cover_ratios=("9:16", "3:4"),
        options=(PostOption.VISIBILITY, PostOption.ALLOW_DOWNLOAD, PostOption.DECLARATION),
        tips=(
            "作品标题不超过 30 字，一句话说清看点",
            "描述口语化，前两行决定用户是否展开",
            "话题不超过 5 个",
            "封面建议竖版 9:16",
        ),
        preview="video",
    ),
    Platform(
        id="kuaishou",
        name="快手",
        short="快",
        description="短视频为主。没有单独的标题，标题会放在作品描述的开头。",
        formats=(
            Format(FormatKind.VIDEO, Automation.AUTO, video=True),
            Format(FormatKind.GALLERY, Automation.ASSISTED, images_min=1, images_max=31),
        ),
        title_max=None,
        text_max=500,
        tags_max=4,
        cover_ratios=("9:16", "3:4"),
        options=(PostOption.VISIBILITY, PostOption.ALLOW_DOWNLOAD),
        tips=(
            "没有单独的标题：描述的第一句就是标题",
            "作品描述不超过 500 字，话题也算在内",
            "语气接地气，少用书面语",
        ),
        preview="video",
    ),
    Platform(
        id="xianyu",
        name="闲鱼",
        short="闲",
        description="闲置宝贝：图片、描述和售价。类目、成色和运费在闲鱼里确认。",
        formats=(Format(FormatKind.GOODS, Automation.ASSISTED, images_min=1, images_max=9),),
        title_max=30,
        text_max=1500,
        tags_max=0,
        cover_ratios=("1:1", "3:4"),
        price=True,
        tips=(
            "第一句写清楚是什么、几成新、为什么出",
            "描述写明尺寸、瑕疵和交易方式，减少来回询问",
            "最多 9 张图，第一张作为主图",
        ),
        preview="goods",
    ),
)

BY_ID = {platform.id: platform for platform in PLATFORMS}
