"""What forwarding says, beyond the reasons in ``integrations.forwarding``."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "forward_several": ("有 {count} 条通知在等你看", "{count} notifications are waiting for you"),
        "forward_test": (
            "转发已经接通，以后的通知会发到这里",
            "Forwarding works. Notifications will arrive here",
        ),
        "forward_too_many": ("最多可以添加 {limit} 个转发地址", "At most {limit} places can be added"),
        "forward_unreadable": (
            "保存的地址打不开（服务密钥可能换过），请重新添加",
            "The saved address cannot be read any more. Please add it again",
        ),
    }
)
register_hints(
    {
        "forward_gone": ("在对方那里重新复制地址，再添加一次", "open_settings"),
        "forward_wrong_secret": ("重新填写签名密钥", "open_settings"),
        "forward_unreachable": ("看看网络，或者对方的服务是否在运行", "open_settings"),
    }
)
