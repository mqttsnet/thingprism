"""Why a proxy cannot be used or checked, and what helps."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        # How a check failed (``integrations.proxies.ProxyError``).
        "proxy_unreachable": (
            "代理连不上，请检查地址、端口和它是否在运行",
            "The proxy cannot be reached. Check its address and port, and whether it is running",
        ),
        "proxy_not_allowed": (
            "代理的地址在内网里，这台服务器不允许使用",
            "The proxy is in a local network, which this server may not reach",
        ),
        "proxy_timeout": ("代理没有回应", "The proxy did not answer"),
        "proxy_auth": ("代理不接受这个用户名和密码", "The proxy does not accept this user name and password"),
        "proxy_protocol": (
            "代理的类型不对，请在 HTTP、HTTPS 和 SOCKS5 里换一个试试",
            "The type of the proxy is wrong. Try another of HTTP, HTTPS and SOCKS5",
        ),
        "proxy_tls": ("代理的加密证书不可信", "The proxy's certificate cannot be trusted"),
        "target_unreachable": (
            "代理能连上，但经过它连不上外网",
            "The proxy answers, but the internet cannot be reached through it",
        ),
        "target_refused": (
            "代理不允许连接需要的地址",
            "The proxy does not allow connections to an address that is needed",
        ),
        "proxy_check_silent": (
            "用来检测的电脑没有回应",
            "The computer that checks this proxy did not answer",
        ),
        # Why it is not used.
        "proxy_down": ("代理「{name}」连不上", "Proxy “{name}” cannot be reached"),
        "proxy_exit_moved": (
            "代理「{name}」的出口从 {before} 换到了 {after}，确认后才能继续使用",
            "The exit of proxy “{name}” moved from {before} to {after}. Confirm it before it is used again",
        ),
        "proxy_back": ("代理「{name}」恢复正常", "Proxy “{name}” works again"),
        "proxy_new_address": (
            "代理「{name}」换了出口地址，还在同一个国家",
            "Proxy “{name}” has a new exit address in the same country",
        ),
        "proxy_is_default": "新账号默认用这个代理，先把默认的换成别的，再删除它",
        "proxy_address_needs_password": "换到另一个地址，要把密码再填一次：密码只发给填它时的那个地址",
        "proxy_password_unreadable": "代理「{name}」的密码打不开（服务密钥可能换过），请重新填写",
        # What the exit check could not tell.
        "exit_unknown": (
            "代理能用，但没有查到出口在哪里",
            "The proxy works, but where it comes out could not be found",
        ),
        # Quality of the address.
        "quality_no_api": "这个网站没有公开的查询接口，请打开网页查看",
        "quality_limit": "今天的免费查询次数用完了，明天再查",
        "quality_unavailable": "查询网站暂时连不上",
        "quality_changed": "查询网站的回复格式变了，暂时读不出来",
        "quality_no_exit": "还不知道这个代理的出口，先检测一次",
        # Reading what was pasted.
        "proxy_line_unreadable": "没有认出代理的地址和端口",
        "proxy_line_kind": "只支持 HTTP、HTTPS 和 SOCKS5",
        "proxy_line_known": "已经有这个代理",
        "proxy_not_shared": "这个代理没有共享给你，或者不再共享给你",
        # Notifications.
        "note_proxy_expires": ("代理「{name}」{days} 天后到期", "Proxy “{name}” expires in {days} days"),
        "note_proxy_expires_tomorrow": ("代理「{name}」明天到期", "Proxy “{name}” expires tomorrow"),
        "note_proxy_expires_today": ("代理「{name}」今天到期", "Proxy “{name}” expires today"),
        "note_proxy_down": ("代理「{name}」连不上了", "Proxy “{name}” cannot be reached"),
        "note_proxy_down_detail": (
            "用它的 {count} 个账号先不使用，不会改成直连",
            "Accounts that use it: {count}. They are paused and never connect directly instead",
        ),
        "note_proxy_moved": (
            "代理「{name}」的出口换了国家",
            "The exit of proxy “{name}” moved to another country",
        ),
        "note_proxy_moved_detail": (
            "从 {before} 到 {after}，确认前先不启动用它的 {count} 个账号",
            "From {before} to {after}. Until you confirm it, its accounts ({count}) are not started",
        ),
        "note_proxy_unclean": (
            "代理「{name}」的出口不太干净",
            "The exit of proxy “{name}” has a poor reputation",
        ),
        "note_proxy_unclean_detail": (
            "{source} 给它 {score} 分，低于你设的 {limit} 分",
            "{source} gives it {score} points, less than your limit of {limit}",
        ),
    }
)
register_hints(
    {
        "proxy_down": ("换一个代理，或者等它恢复", "change_proxy"),
        "proxy_unreachable": ("看看代理程序是否在运行，地址和端口有没有写错", "change_proxy"),
        "proxy_timeout": ("稍后再试；一直这样就换一个代理", "change_proxy"),
        "proxy_auth": ("重新填写代理的用户名和密码", "change_proxy"),
        "proxy_protocol": ("在代理设置里换一种类型再检测", "change_proxy"),
        "proxy_tls": ("向代理的提供方确认证书，或者改用别的类型", "change_proxy"),
        "proxy_exit_moved": ("确认新的出口没有问题，或者换一个代理", "accept_exit"),
        "proxy_password_unreadable": ("重新填写代理密码", "change_proxy"),
        "proxy_not_shared": ("请管理员把它共享给你，或者换一个代理", "change_proxy"),
    }
)
