from thingprism.core.reasons import reason, register_reasons
from thingprism.core.trace import register_hints

__all__ = ["reason"]

register_reasons(
    {
        "backup_running": "正在备份，请稍等",
        "backup_no_room": "磁盘空间不够：备份大约要 {needed} MB，只剩 {free} MB",
        "backup_failed": "备份没有做成：{why}",
        "backup_unreadable": "这个备份用不了：{why}",
        "backup_not_readable": "这是升级时自动留下的文件，要按升级说明手动恢复",
        "backup_before_the_hub": "这是 0.0.x 的数据，在这里恢复会清掉其中的作品，请按升级说明用命令恢复",
        "backup_not_ours": "这不是 ThingPrism 的备份文件",
        "restore_needs_command": "用的是 PostgreSQL，要在服务器上用命令恢复，命令在下面每个备份的菜单里",
        "restore_cannot_restart": "这样启动的服务不能自己重启，要停下来用命令恢复",
    }
)
register_hints({"backup_no_room": ("清理一些空间，再备份一次", None)})
