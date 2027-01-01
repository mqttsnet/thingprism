"""The one line of every notification, all in one place so that they keep one voice.

Who it is about stands above the line (``Card``), so no line repeats it. It says what happened and what comes
next, in words people use, without a full stop. Nothing is claimed that nobody knows: where a number or a
moment may be missing there is a line without it. ``at`` is a moment something comes back or lapses, which the
page says as people do (「2 小时 14 分后」, 「周四」); it stands right before 「恢复」 or 「过期」.

These are for the screen only. Mail, forwarding and the log have whole sentences (``note_…``), with the name
in them. The English words are in the web app, like those of every other reason.
"""

from thingprism.core.reasons import reason, register_reasons
from thingprism.core.schemas import Reason

register_reasons(
    {
        # A window.
        "line_waiting": "停下来等你批准，批准后接着做",
        "line_waiting_there": "在「{device}」上等你批准，批准后接着做",
        "line_finished": "做完了，用了 {minutes} 分钟",
        "line_finished_hours": "做完了，用了 {hours} 小时 {minutes} 分",
        "line_temporary_goes": "里面的文件明天删除，想留下就存到文件夹",
        # What an account has left.
        "line_left": "还剩 {left}%",
        "line_left_until": "还剩 {left}%，{at}恢复",
        "line_used_up": "额度用完了",
        "line_used_up_until": "额度用完了，{at}恢复",
        "line_quota_back": "额度恢复了，现在就能接着用",
        "line_reset_lapses": "送的那次额度重置{at}过期，要用就去官网用",
        # Its sign-in, and the end of what is paid by the month (accounts and proxies).
        "line_sign_in": "登录过期了，重新登录后接着用",
        "line_key": "API Key 不能用了，换一个后接着用",
        "line_ends_in": "{days} 天后到期，记得续费",
        "line_ends_tomorrow": "明天到期，记得续费",
        "line_ends_today": "今天到期，记得续费",
        "line_ended": "已经到期，续费后改一下到期日就能接着用",
        "line_moving": "登录收好了，保存文件才算搬走",
        "line_moved": "登录搬走了，文件在 {until} 前有效",
        "line_moved_works": "那边登录好了，确认后删掉这边收起来的",
        "line_moved_back": "文件过期了，那边没用上就放回来",
        # A pool.
        "line_switched_low": "「{before}」快用完，已换到「{after}」",
        "line_switched_used_up": "「{before}」用完了，已换到「{after}」",
        "line_switched_away": "「{before}」现在不能用，已换到「{after}」",
        "line_switched": "已换到「{after}」",
        "line_pool_empty": "没有能用的账号了",
        "line_pool_empty_until": "账号都用完了，最早{at}恢复",
        "line_pool_stops": "没有能用的账号了，窗口先停下",
        "line_pool_stops_until": "账号都用完了，窗口先停下，最早{at}恢复",
        # A proxy. An account never connects directly instead.
        "line_proxy_down": "连不上，{count} 个账号先停着，不会直连",
        "line_proxy_down_unused": "连不上，没有账号在用它",
        "line_proxy_stands_in": "连不上，{count} 个账号先走备用的「{backup}」",
        "line_proxy_moved": "出口从{from_country}换到了{to_country}，确认前 {count} 个账号先停着",
        "line_proxy_moved_unknown": "出口换了国家，确认前 {count} 个账号先停着",
        "line_proxy_moved_unused": "出口换了国家，没有账号在用它",
        "line_proxy_unclean": "{source} 只给它的出口 {score} 分，低于你设的 {limit} 分",
        # A computer.
        "line_computer_lost": "连不上了，上面还开着 {count} 个窗口",
        # The list that is the same on several computers.
        "line_sync_there": "另一台电脑删掉了 {count} 个账号，这里还留着，等你决定",
        "line_sync_here": "删掉了 {count} 个账号，其他电脑上也删掉吗",
        "line_sync_conflicts": "{count} 处和另一台电脑改得不一样，选一个",
        "line_sync_stopped": "同步停下来了，看看怎么继续",
        # What somebody, or a group together, may use in a month.
        "line_month_near": "这个月用了 {percent}%，用完要等下个月 1 日",
        "line_month_near_only": "这个月用了 {percent}%，用完也能接着用",
        "line_month_out": "这个月用完了，下个月 1 日恢复",
        "line_month_out_only": "这个月用完了，还能接着用",
        # People.
        "line_joined": "接受邀请加入了，角色是{role}",
        "line_joined_only": "接受邀请加入了",
        "line_role": "{actor} 把你的角色改成了{role}",
        "line_exported": "导出了 {count} 个账号",
        "line_exported_keys": "导出了 {count} 个账号，文件里有 API Key",
        "line_password_link": "{by} 请你设置新密码，链接在邮件里",
        "line_password_reset": "{by} 重置了你的密码，不是你要的就联系管理员",
        "line_two_step_off": "{by} 关闭了你的两步验证，不是你要的就联系管理员",
        "line_seat": "席位收回了，还要去 {vendor} 那边移除",
        "line_seat_email": "席位收回了，还要去 {vendor} 那边移除 {email}",
        # ThingPrism itself.
        "line_update": "可以更新了，先看看有什么变化",
        # Roles, as a word in a line.
        "role_owner": "所有者",
        "role_admin": "管理员",
        "role_member": "成员",
        "role_viewer": "只读",
    }
)


def ends(days: int) -> Reason:
    """How long something that is paid by the month still runs."""
    match days:
        case 0:
            return reason("line_ends_today")
        case 1:
            return reason("line_ends_tomorrow")
        case _ if days < 0:
            return reason("line_ended")
        case _:
            return reason("line_ends_in", days=days)
