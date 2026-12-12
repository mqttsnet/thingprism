"""Checks a platform version passes before it is published: what the law and the platforms' rules
say about the words, contacts, ads and AI-generated content in it.

These are heuristics over the text. They point at what is worth a second look and say why; a
member confirms the warnings before publishing (``Issue.confirm``). AI-generated content that is
not declared on a mainland platform is an error: the post is not published until it is declared.

Sources (summarised, not legal advice):

- 《广告法》第九条: ads may not use 「国家级」「最高级」「最佳」 or similar absolute terms.
- 《互联网广告管理办法》第九条: an ad must be recognisable as one and, on paid promotion, carry 「广告」.
- 《人工智能生成合成内容标识办法》 (in force 2025-09-01): users who publish generated content
  declare it and use the platform's labelling feature.
- The mainland platforms' community rules forbid steering users off the platform (contacts such
  as WeChat IDs, phone numbers or QQ numbers in posts).
"""

import re

from .schemas import Issue, IssueLevel

ABSOLUTE = re.compile(
    r"(国家级|世界级|全球级|宇宙级|最高级|最佳|最强|最低价|最便宜|最优惠|史上最|全网最|销量第一|排名第一|"
    r"行业第一|全网第一|第一品牌|顶级|极品|首选|万能|100%有效|百分百有效|零风险|根治)"
)
PHONE = re.compile(r"(?<!\d)1[3-9]\d{9}(?!\d)")
WECHAT = re.compile(
    r"(微信|威信|薇信|v信|V信|vx|VX|Vx|wx|WX|加v|加V|weixin|wechat|WeChat)\s*(号|号码)?\s*[：:]?\s*"
    r"[A-Za-z][-_A-Za-z0-9]{5,19}"
)
QQ = re.compile(r"(QQ|qq|扣扣)\s*(号|群)?\s*[：:]?\s*\d{5,11}")
EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[A-Za-z]{2,}")
CONTACT_WORDS = re.compile(r"(加我微信|加微信|私信微信|微信联系|加vx|加VX|加v|加V|扫码加|扫二维码)")
PROMOTION = re.compile(
    r"(优惠码|折扣码|优惠券|领券|下单|购买链接|点击链接|戳链接|小黄车|橱窗|团购|限时优惠|立减|抢购|拍下|"
    r"买一送一|全场包邮|官方旗舰店)"
)
AD_LABEL = re.compile(r"(广告|推广|商业合作|品牌合作|合作推广|赞助|#ad\b|\[ad\]|（ad）)", re.IGNORECASE)
AI_STATEMENT = re.compile(
    r"((AI|ＡＩ|人工智能)\s*(辅助)?\s*(生成|创作|合成|制作|写作)|AIGC|AI[- ]?(generated|assisted|created))",
    re.IGNORECASE,
)


def _found(pattern: re.Pattern[str], text: str, limit: int = 3) -> list[str]:
    return list(dict.fromkeys(m.group(0).strip() for m in pattern.finditer(text)))[:limit]


def _words(found: list[str]) -> str:
    return "、".join(f"「{w}」" for w in found)


def check(
    *,
    name: str,
    region: str,
    goods: bool,
    title: str,
    text: str,
    ai: bool,
    declaration: str | None,
    declares_ai: bool,
) -> list[Issue]:
    """Compliance issues of one platform version.

    ``declaration`` is the post's declaration choice, None when the platform has no such option;
    ``declares_ai`` says whether that option can say 内容由 AI 生成.
    """
    issues: list[Issue] = []
    whole = f"{title}\n{text}"

    def add(code: str, level: IssueLevel, field: str, message: str) -> None:
        confirm = level == IssueLevel.WARNING
        issues.append(Issue(code=code, level=level, field=field, message=message, confirm=confirm))

    absolute = _found(ABSOLUTE, whole)
    if absolute:
        add(
            "absolute_wording",
            IssueLevel.WARNING,
            "text",
            f"用了{_words(absolute)}这类绝对化用语。推广内容按《广告法》不能用，平台也可能限流",
        )

    if region == "cn":
        contacts = _found(PHONE, whole) + _found(WECHAT, whole) + _found(QQ, whole) + _found(EMAIL, whole)
        contacts += _found(CONTACT_WORDS, whole)
        if contacts:
            add(
                "outside_contact",
                IssueLevel.WARNING,
                "text",
                f"含有站外联系方式（{_words(contacts[:3])}）。{name}禁止站外导流，可能被限流或处罚",
            )
        if not goods and _found(PROMOTION, whole) and not AD_LABEL.search(whole):
            add(
                "ad_unlabelled",
                IssueLevel.WARNING,
                "text",
                "像是推广内容，但没有标明「广告」。商业合作按《互联网广告管理办法》要标明，"
                "并按平台要求走商业合作报备",
            )

    if ai:
        stated = bool(AI_STATEMENT.search(whole))
        if declares_ai:
            if declaration != "ai":
                add(
                    "ai_undeclared",
                    IssueLevel.ERROR,
                    "declaration",
                    "这篇作品采纳过 AI 生成的内容，「作品声明」要选「内容由 AI 生成」才能发布",
                )
        elif not stated:
            if region == "cn":
                add(
                    "ai_undeclared",
                    IssueLevel.ERROR,
                    "text",
                    f"这篇作品采纳过 AI 生成的内容。{name}的发布页没有 AI 声明选项，"
                    "请在正文里写明「内容由 AI 辅助生成」后再发布",
                )
            else:
                add(
                    "ai_undeclared",
                    IssueLevel.WARNING,
                    "text",
                    f"这篇作品采纳过 AI 生成的内容。{name}没有可用的 AI 声明字段，建议在正文里写明",
                )
    return issues
