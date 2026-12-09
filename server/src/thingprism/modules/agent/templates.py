"""Ready-made goals, offered with ``/`` in the goal box and as MCP prompts. Text in 【】 is for the
member to fill in."""

from .schemas import Approval, TemplateOut

TEMPLATES: dict[str, TemplateOut] = {
    t.key: t
    for t in [
        TemplateOut(
            key="daily_check",
            name="每日巡检",
            description="看一遍今天要处理的事，检查马上要发布的账号，列出待办",
            goal=(
                "帮我做今天的巡检：\n"
                "1. 看失败或结果待确认的发布、需要登录或验证的账号、离线的执行节点、有错误的平台稿。\n"
                "2. 对接下来 24 小时内有定时发布、且 6 小时内没检查过的账号检查一次登录。\n"
                "3. 写一份今日待办，按紧急程度排序，每条附上处理链接。"
            ),
            needs=None,
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="fix_failures",
            name="处理失败的发布",
            description="逐个看失败原因，能重试的请你确认后重试",
            goal=(
                "找出最近 3 天失败的发布，逐个查看原因：\n"
                "- 账号可用、不是内容问题的，重试（我会确认）。\n"
                "- 内容问题，说明要怎么改，能改的写成平台稿建议。\n"
                "- 需要人去平台核对或登录的，告诉我怎么做。"
            ),
            needs=None,
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="adapt_work",
            name="一稿多发",
            description="为作品生成各平台稿，并为每个平台写一版",
            goal=(
                "为 @作品 生成【小红书、抖音、快手】的平台稿。逐个检查平台稿的问题，"
                "并按每个平台的风格和字数限制，写一版标题、正文和话题作为建议。"
                "最后列出每份平台稿还需要我处理的地方。"
            ),
            needs="work",
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="schedule_work",
            name="排期发布",
            description="把作品的平台稿排到合适的账号和时间",
            goal=(
                "把 @作品 的平台稿发布到对应平台登录正常的账号，【明天上午 10 点】开始，"
                "同一平台的账号之间间隔 30 分钟。"
                "发布前确认平台稿没有错误；有错误的先不发，告诉我要改什么。"
            ),
            needs="work",
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="weekly_review",
            name="周复盘",
            description="总结近 7 天的发布结果和平台数据，比较平台稿、账号和发布时段，存为笔记",
            goal=(
                "复盘最近 7 天的发布：\n"
                "1. 发布结果：成功率、各平台和账号的情况、主要失败原因。\n"
                "2. 平台数据：用 post_metrics 比较各平台稿、各账号和各发布时段的"
                "阅读/播放、点赞、评论、分享、收藏。"
                "每个比较都写明样本量（几条帖子有数据）和数据来源（官方接口、导入、手填）；"
                "有数据的帖子少于 3 条的分组不做比较；没有数据的写「未接入」，不估算。\n"
                "3. 只描述差异，不下因果结论：写「晚上发的帖子点赞中位数更高（n=4）」，"
                "不写「晚上发导致点赞多」；可以提出下周值得试的做法。\n"
                "4. 给出下周的 3 条具体建议，把复盘保存为资料笔记，标题用「周复盘 + 日期」。"
            ),
            needs=None,
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="account_cleanup",
            name="账号整理",
            description="找出有问题或很久没检查的账号，检查登录并列出要你处理的",
            goal=(
                "检查所有账号：登录失效、需要验证、7 天以上没检查过的账号，各检查一次登录。"
                "按平台列出账号状态，以及需要我登录或验证的账号和链接。"
            ),
            needs=None,
            approval=Approval.PUBLISH,
        ),
        TemplateOut(
            key="draft_from_sources",
            name="根据资料写稿",
            description="读资料库里的相关资料，新建作品并放入初稿",
            goal=(
                "读资料库里和【主题】相关的资料，写一篇 800 字左右的文章："
                "开头一句话说清楚要点，分 3 个小标题。"
                "新建作品，正文作为建议放进去，并在报告里列出参考了哪些资料。"
            ),
            needs=None,
            approval=Approval.PUBLISH,
        ),
    ]
}
