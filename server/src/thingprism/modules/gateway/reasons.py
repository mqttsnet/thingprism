"""Why the gateway refused or could not answer, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        # The application is refused.
        "gateway_off": "网关没有打开",
        "gateway_key_wrong": "密钥不对，或者这个应用已经断开",
        "gateway_app_paused": "这个应用已暂停使用网关",
        "gateway_key_expired": "这个应用的密钥已经到期",
        "gateway_only_local": "网关现在只接受这台电脑上的连接",
        "gateway_only_lan": "网关现在只接受同一个网络里的连接",
        "gateway_too_often": "请求太频繁，请过一会儿再试",
        "gateway_rpm_limit_reached": "这个应用每分钟请求次数到了上限（{limit} 次/分）",
        "gateway_too_many_at_once": "这个应用同时进行的请求太多了（最多 {limit} 个），请等前面的结束",
        "gateway_person_too_many_at_once": (
            "同一个人连接的应用同时进行的请求太多了（一共最多 {limit} 个），请等前面的结束"
        ),
        "gateway_daily_limit_reached": "这个应用今天的用量到了上限（{limit} tokens）",
        "gateway_limit_reached": "这个应用本月的用量到了上限（{limit} tokens）",
        "gateway_no_feature": "这个工作区没有开通网关",
        "gateway_pool_gone": "这个应用用的号池已经删除，请给它重新选一个",
        "gateway_person_disabled": "连接这个应用的人已被停用",
        # No account can answer.
        "gateway_no_accounts": "还没有可以用的 API Key，请先在账号里添加",
        "gateway_model_unknown": "没有账号提供「{model}」这个模型",
        "gateway_model_near": "没有账号提供「{model}」这个模型，名字最接近的是「{near}」",
        "gateway_model_off": "「{model}」在网关里已停用",
        "gateway_model_not_allowed": "这个应用不能使用「{model}」",
        "gateway_cannot_count": "提供「{model}」的服务不会先数 token，ThingPrism 也不估算",
        "gateway_all_tried": "能用的账号都试过了，都没有成功",
        # What happened on the way.
        "gateway_account_failed": "{account} 没有回答",
        "gateway_account_answered": "{account} 回答了",
        "gateway_fell_back": "{first} 没有回答，改由 {second} 回答",
        "gateway_fell_back_model": "「{first}」不可用，已自动回退到模型「{model}」（{second}）",
        "gateway_fallback_self": "模型不能把自己设为回退目标",
        "gateway_client_left": "应用在回答结束前断开了",
        "gateway_member_removed": "连接这个应用的人已经离开工作区，回答没有写完",
        "gateway_pool_taken": "这个应用用的号池不再共享给连接它的人",
        "gateway_own_pool_needed": "请选一个共享给你的号池",
        "gateway_stopped": "这个应用已经断开，回答没有写完",
        "gateway_unanswered": "{app} 的请求没有得到回答",
        # The gateway itself.
        "gateway_port_busy": "端口 {port} 被其他程序占用，同一网络的设备暂时连不上",
        "gateway_no_public_url": "还没有设置这台服务器的公开地址",
        "gateway_same_name": "已经有叫「{name}」的模型",
        "gateway_restore_late": "断开超过十分钟，不能恢复了，请重新连接",
    }
)
register_hints(
    {
        "gateway_no_accounts": ("在账号里添加一个 API Key", "add_account"),
        "gateway_model_unknown": ("在网关的模型里看看有哪些名字，或者给它起个别名", "open_gateway"),
        "gateway_model_near": ("把应用里的模型名改成它，或者在网关里给它起个别名", "open_gateway"),
        "gateway_model_off": ("在网关的模型里打开它", "open_gateway"),
        "gateway_limit_reached": ("在网关里提高这个应用的上限，或者等下个月", "open_gateway"),
        "gateway_daily_limit_reached": ("在网关里提高这个应用的每日上限，或者等明天自动恢复", "open_gateway"),
        "gateway_rpm_limit_reached": ("放慢请求频率，或在网关里调高该应用的每分钟请求上限", "open_gateway"),
        "gateway_app_paused": ("在网关的应用列表里重新开启它", "open_gateway"),
        "gateway_key_expired": ("在网关里延长密钥有效期，或重新连接应用", "open_gateway"),
        "gateway_pool_gone": ("在网关里给这个应用选一个号池", "open_gateway"),
        "gateway_all_tried": ("看看这次请求的记录里每个账号的原因", "open_gateway"),
        "gateway_port_busy": ("关掉占用端口的程序，再重新打开网关", None),
    }
)
