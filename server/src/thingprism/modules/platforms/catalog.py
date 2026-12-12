"""What each platform accepts. One entry per platform; adding a platform starts here.

Limits are the ones the platforms' publishing pages enforced when this was written. They change
from time to time: keep them conservative, and say in ``tips`` what a limit is for.
"""

from dataclasses import dataclass

from .schemas import Automation, Channel, FormatKind, PostOption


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
    channel: Channel = Channel.BROWSER
    region: str = "cn"
    count_wide: bool = False
    """Wide (CJK) characters count twice against ``text_max`` (X)."""
    declarations: tuple[str, ...] = ("original", "ai")
    """The ``declaration`` choices the platform offers, besides not declaring."""
    automation_note: str = ""
    """What the platform's rules say about publishing through a tool, shown where 怎么发 is chosen."""
    semi_recommended: bool = False
    """Suggest semi-automatic publishing (a member clicks 发布 on the platform)."""


FORMAT_LABELS = {FormatKind.GALLERY: "图文", FormatKind.VIDEO: "视频", FormatKind.GOODS: "闲置宝贝"}
AUTOMATION_LABELS = {
    Automation.AUTO: "自动填写并提交",
    Automation.ASSISTED: "自动填写，由你确认后提交",
    Automation.MANUAL: "导出后手动发布",
    Automation.API: "通过官方接口发布",
}
OPTION_LABELS = {
    PostOption.VISIBILITY: "可见范围",
    PostOption.ALLOW_DOWNLOAD: "下载权限",
    PostOption.DECLARATION: "作品声明",
}
OPTION_CHOICES: dict[PostOption, tuple[tuple[str, str], ...]] = {
    PostOption.VISIBILITY: (("default", "平台默认"), ("public", "公开"), ("private", "仅自己可见")),
    PostOption.ALLOW_DOWNLOAD: (("default", "平台默认"), ("allow", "允许下载"), ("disallow", "不允许下载")),
    PostOption.DECLARATION: (("default", "不声明"), ("original", "声明原创"), ("ai", "内容由 AI 生成")),
}

THIRD_PARTY_TOOLS = (
    "{name}的用户协议不允许用未经授权的第三方工具登录或使用账号，"
    "网页代发（无论脚本还是 AI）都可能被判定违规，被限流甚至封号，账号风险由你承担。"
    "自动发布连「发布」也由 ThingPrism 点，风险最高；"
    "半自动只填写，由你本人核对后点发布，风险低一些，但填写同样是工具在操作。"
    "规则以平台最新版本为准。"
)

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
        automation_note=THIRD_PARTY_TOOLS.format(name="小红书")
        + "小红书在整治由工具自动生成、自动发布的「AI 托管」账号，建议半自动。",
        semi_recommended=True,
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
        automation_note=THIRD_PARTY_TOOLS.format(name="抖音"),
        semi_recommended=True,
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
        automation_note=THIRD_PARTY_TOOLS.format(name="快手"),
        semi_recommended=True,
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
        automation_note=THIRD_PARTY_TOOLS.format(name="闲鱼") + "闲鱼宝贝 ThingPrism 只填写，从不替你提交。",
        semi_recommended=True,
    ),
    # Outside mainland China: published through each platform's official API (integrations/official).
    Platform(
        id="instagram",
        name="Instagram",
        short="IG",
        description="图片帖子和轮播。通过官方接口发布到专业账号（商业或创作者账号）。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=1, images_max=10),),
        title_max=None,
        text_max=2200,
        tags_max=30,
        cover_ratios=("4:5", "1:1"),
        tips=(
            "只支持专业账号（商业或创作者），个人账号需要先在 Instagram 里切换",
            "第一行就要说清看点，超过两行会被折叠",
            "图片建议 4:5 竖版，轮播最多 10 张",
            "话题最多 30 个，常用 3 到 5 个",
        ),
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="facebook",
        name="Facebook",
        short="f",
        description="发布到你管理的 Facebook 主页（Page）。个人主页不开放发布接口。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=0, images_max=10),),
        title_max=None,
        text_max=5000,
        tags_max=10,
        cover_ratios=("1:1", "4:5"),
        tips=("开头一两句决定是否展开阅读", "图片 1 到 10 张；纯文字也可以发布", "话题不宜多，2 到 3 个即可"),
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="threads",
        name="Threads",
        short="@",
        description="短文字串，可带图片。语气轻松，像聊天一样。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=0, images_max=20),),
        title_max=None,
        text_max=500,
        tags_max=1,
        cover_ratios=("4:5", "1:1"),
        tips=("正文不超过 500 字", "每条只能带 1 个话题", "图片最多 20 张，第一张最显眼"),
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="x",
        name="X",
        short="X",
        description="短文字和图片。中文、日文和韩文按 2 个字符计入 280 字符上限。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=0, images_max=4),),
        title_max=None,
        text_max=280,
        tags_max=3,
        cover_ratios=("16:9", "1:1"),
        tips=(
            "上限 280 个字符，中文按 2 个字符计，约 140 个汉字",
            "最多 4 张图片",
            "话题 1 到 2 个效果最好",
        ),
        channel=Channel.OFFICIAL,
        region="global",
        count_wide=True,
    ),
    Platform(
        id="linkedin",
        name="LinkedIn",
        short="in",
        description="职场动态，发布到你自己的 LinkedIn 主页。适合专业、克制的表达。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=0, images_max=20),),
        title_max=None,
        text_max=3000,
        tags_max=5,
        cover_ratios=("1.91:1", "1:1"),
        tips=("前三行之后会折叠，开头给出结论", "语气专业，少用表情符号", "话题 3 到 5 个"),
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="tiktok",
        name="TikTok",
        short="T",
        description="短视频和图文轮播。未通过 TikTok 审核的应用只能发布为仅自己可见。",
        formats=(
            Format(FormatKind.VIDEO, Automation.API, video=True),
            Format(FormatKind.GALLERY, Automation.API, images_min=1, images_max=35),
        ),
        title_max=90,
        text_max=2200,
        tags_max=5,
        cover_ratios=("9:16",),
        options=(PostOption.VISIBILITY,),
        tips=(
            "图文从链接下载图片：需要对外访问地址，且域名已在 TikTok 开发者后台验证",
            "标题不超过 90 字，描述口语化",
            "话题 3 到 5 个",
            "封面和图片建议竖版 9:16",
        ),
        preview="video",
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="youtube",
        name="YouTube",
        short="YT",
        description="视频，发布到你的 YouTube 频道。未经 Google 审核的应用上传的视频会设为私享。",
        formats=(Format(FormatKind.VIDEO, Automation.API, video=True),),
        title_max=100,
        text_max=5000,
        tags_max=15,
        cover_ratios=("16:9",),
        options=(PostOption.VISIBILITY, PostOption.DECLARATION),
        declarations=("ai",),
        tips=(
            "标题不超过 100 字，关键词放前面",
            "描述前两行会显示在搜索结果里",
            "自定义封面需要频道已验证",
        ),
        preview="video",
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="pinterest",
        name="Pinterest",
        short="P",
        description="图片 Pin，发布到你选择的画板。轮播 Pin 2 到 5 张。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=1, images_max=5),),
        title_max=100,
        text_max=800,
        tags_max=5,
        cover_ratios=("2:3", "1:1"),
        tips=("竖版 2:3 的图片展示效果最好", "标题和描述写清关键词，方便被搜到", "需要先选择发布到哪个画板"),
        channel=Channel.OFFICIAL,
        region="global",
    ),
    Platform(
        id="bluesky",
        name="Bluesky",
        short="B",
        description="短文字和图片，用应用密码连接账号，不需要开发者应用。",
        formats=(Format(FormatKind.GALLERY, Automation.API, images_min=0, images_max=4),),
        title_max=None,
        text_max=300,
        tags_max=5,
        cover_ratios=("1:1", "16:9"),
        tips=("正文不超过 300 字", "最多 4 张图片，每张不超过 976 KB", "话题会变成可点击的标签"),
        channel=Channel.OFFICIAL,
        region="global",
    ),
)

BY_ID = {platform.id: platform for platform in PLATFORMS}
