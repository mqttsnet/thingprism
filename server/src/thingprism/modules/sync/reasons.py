"""Why something of the synced list is not as it should be."""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "sync_removed": (
            "另一台电脑把这台从同步里移除了。这台的名单都还在",
            "Another computer took this one out of sync. Its list is all still here",
        ),
        "sync_stranger": (
            "服务器已经不认识这台电脑，请重新拿一个链接。这台的名单都还在",
            "The server does not know this computer any more. Get a new link. Its list is all still here",
        ),
        "sync_copied": (
            "这台的数据是从别处复制或恢复来的，请重新拿一个链接，免得两台电脑用同一个身份",
            "The data here was copied or restored from somewhere else. Get a new link, so that no two "
            "computers go by one name",
        ),
        "sync_other_vault": (
            "服务器上是另一份名单，不是这几台电脑的那份",
            "The server has another list, not the one of these computers",
        ),
        "sync_key_unproven": (
            "服务器给的内容换过钥匙，却没有证明，没有收下",
            "What the server gave has another key without proof, so it was not taken",
        ),
        "sync_newer": (
            "另一台电脑上的 ThingPrism 更新，请先更新这台",
            "ThingPrism on another computer is newer. Update it here first",
        ),
        "sync_too_large": (
            "名单太大，这次没有发出去。服务器上还是上一次的",
            "The list is too large and was not sent. The server still has the one before",
        ),
        "sync_server_old": (
            "服务器一直给出旧的内容。没有丢什么，但其他电脑可能收不到这里的改动",
            "The server keeps giving old content. Nothing is lost, but other computers may not get the "
            "changes made here",
        ),
        "sync_on_already": (
            "这台已经在同步了，先停止，再加入另一份",
            "This computer syncs already. Stop it first, then join another list",
        ),
        "sync_wrong_link": (
            "这个链接是连接电脑用的。请用服务器或另一台电脑「设置 → 同步」里给出的链接",
            "This link is for connecting a computer. Use the one from Settings → Sync on the server or on "
            "another computer",
        ),
        "sync_no_answer": (
            "给出链接的那台电脑没有回应。让它开着，停在显示链接的页面，再拿一个新链接",
            "The computer that made the link did not answer. Keep it on, with the link still shown, and get "
            "a new link",
        ),
        "sync_link_deceived": (
            "对方的回答不对，没有加入。请重新拿一个链接",
            "The answer was not from your computer, so nothing was joined. Get a new link",
        ),
        "sync_code_wrong": ("恢复码不对", "This recovery code is not right"),
        "sync_not_this_one": (
            "这台自己用「停止同步」离开",
            "This computer itself leaves with “Stop syncing”",
        ),
        "sync_no_computer": ("没有这台电脑", "There is no such computer"),
        "sync_is_server": (
            "这是一台服务器，它只替你的电脑保管，自己不同步",
            "This is a server. It keeps the list for your computers and does not sync itself",
        ),
        "sync_not_on": ("这台没有在同步", "This computer does not sync"),
        "sync_not_owner": (
            "只有工作区的所有者能让名单在几台电脑上保持一致",
            "Only an owner of the workspace can keep its list the same on several computers",
        ),
        "sync_key_needed": (
            "从另一台电脑同步来的，在这台上还没有填 API Key",
            "It came from another computer and has no API key here yet",
        ),
    }
)
register_hints(
    {
        "sync_key_needed": ("填上它的 API Key", "relogin"),
        "sync_newer": ("更新以后会自动继续", "open_settings"),
        "sync_too_large": ("删掉不用的账号，或者把很长的备注改短", None),
        "sync_server_old": ("问一问管理这台服务器的人，它是不是用备份恢复过", None),
    }
)
