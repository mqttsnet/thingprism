"""What the command line of a connected computer says, in the language of its terminal. Nobody is signed in
there, so there is no setting to ask: the system says it (``LANG``). Chinese where it says nothing."""

import os
from collections.abc import Mapping

from thingprism.core.reasons import in_language
from thingprism.core.schemas import Reason

WORDS: dict[str, tuple[str, str]] = {
    "about": (
        "服务器：{server}\n"
        "工作区：{workspace}\n"
        "这台电脑会属于：{person}\n"
        "\n"
        "它可以在这台电脑上启动和停止官方工具、登录账号。\n"
        "它会看到：装了哪些工具、工具里登录着哪个邮箱、"
        "这些工具里已有会话的标题和用量（不含会话内容）。\n"
        "登录信息只留在这台电脑上。",
        "Server: {server}\n"
        "Workspace: {workspace}\n"
        "This computer will belong to: {person}\n"
        "\n"
        "It can start and stop the official tools on this computer, and sign accounts in.\n"
        "It will see which tools are installed, which address is signed in to them, and the titles "
        "and usage of their conversations (not what was said).\n"
        "Sign-ins stay on this computer.",
    ),
    "stays": (
        "它会留在后台工作，没有人登录时也运行，电脑重启后自己连回来。不想要时运行 thingprism uninstall。",
        "It stays in the background, also while nobody is signed in, and connects again after a restart. "
        "thingprism uninstall removes it.",
    ),
    "connect?": (
        "连接吗？[y/N] ",
        "Connect? [y/N] ",
    ),
    "nobody_to_ask": (
        "这里没有人可以回答。确认要连接的话，在命令后面加上 --yes",
        "There is nobody to ask here. To connect without a question, add --yes",
    ),
    "connected": (
        "已经连接。",
        "Connected.",
    ),
    "keep_open": (
        "让这个窗口开着，或者以后运行 thingprism runner。",
        "Leave this open, or run thingprism runner later.",
    ),
    "works_always": (
        "它在后台工作，重启以后也会自己连回来。",
        "It works in the background, and connects again by itself after a restart.",
    ),
    "works_until_sign_out": (
        "它在后台工作。你退出登录以后它会停下；要一直工作，请管理员运行一次：\n"
        "  sudo loginctl enable-linger {user}",
        "It works in the background, and stops when you sign out. To keep it working, have an "
        "administrator run this once:\n"
        "  sudo loginctl enable-linger {user}",
    ),
    "works_until_restart": (
        "它在后台工作，日志在 {log}。\n"
        "这台电脑没有用户级的 systemd，所以重启以后不会自己启动。"
        "请把下面这一行加到开机时运行的命令里：\n"
        "  {command}\n"
        "一般的 Linux：运行 crontab -e，加一行 @reboot {command}\n"
        "NAS：在「任务计划」里新建一个开机时运行的任务，用户选你自己，内容填上面那一行。",
        "It works in the background, and writes its log to {log}.\n"
        "This computer has no systemd for users, so it does not start again after a restart. Have "
        "this line run when the computer starts:\n"
        "  {command}\n"
        "On most Linux systems: run crontab -e and add the line @reboot {command}\n"
        "On a NAS: make a task that runs at boot-up as yourself, with the line above.",
    ),
    "open_hint": (
        "在页面上给它登录账号、新建窗口；在这里用 thingprism open <窗口> 打开。",
        "Sign accounts in and make windows on the page. Open one here with thingprism open <window>.",
    ),
    "not_connected": (
        "这台电脑还没有连接服务器。在服务器的「电脑 → 连接电脑」里选「没有屏幕」，复制那一行命令",
        "This computer is not connected to a server. On the server, choose Computers → Connect → "
        "Without one, and copy the command",
    ),
    "no_connection": (
        "没有这个连接，用 --list 看看有哪些",
        "There is no such connection. --list shows them",
    ),
    "left": (
        "已经断开 {server}（{workspace}）。",
        "Disconnected from {server} ({workspace}).",
    ),
    "left_kept": (
        "{count} 个账号的登录还在这台电脑上：{folder}",
        "The sign-ins of {count} accounts are still on this computer: {folder}",
    ),
    "left_untold": (
        "没有联系上服务器，请在它的「电脑」里也断开这台。",
        "The server could not be reached. Disconnect this computer there, too.",
    ),
    "runs_already": (
        "它已经在后台运行了。",
        "It is running in the background already.",
    ),
    "runs_old": (
        "你在另一个终端里运行的 thingprism runner 还是旧版，请结束它再运行一次。",
        "The thingprism runner in your other terminal is still the old version. End it and run it again.",
    ),
    "not_running": (
        "ThingPrism 没有在这台电脑的后台运行，所以打不开窗口。运行这一行，让它重新开始：\n"
        "  {command} connect",
        "ThingPrism is not running in the background of this computer, so it cannot open a window. This line "
        "starts it again:\n  {command} connect",
    ),
    "only_in_terminal": (
        "请在终端里运行它",
        "Run this in a terminal",
    ),
    "not_on_windows": (
        "这个命令还不支持 Windows",
        "This command does not work on Windows yet",
    ),
    "attached": (
        "「{name}」 按 Ctrl+] 离开，窗口会继续运行",
        "“{name}”: Ctrl+] leaves, and the window goes on",
    ),
    "screen_gone": (
        "这个窗口的画面已经关了",
        "The screen of this window is closed",
    ),
    "windows_here": (
        "这台电脑上的窗口，要打开哪一个？",
        "The windows of this computer. Which one shall be opened?",
    ),
    "is_open": (
        "开着",
        "open",
    ),
    "say_which": (
        "写上要看哪一个：thingprism {command} <窗口>。开着的有：",
        "Say which one: thingprism {command} <window>. These are open:",
    ),
    "window_unknown": (
        "找不到窗口「{name}」，这台电脑上有：",
        "There is no window “{name}”. On this computer there are:",
    ),
    "window_untold": (
        "「{name}」没有开着。连不上服务器的时候，只能打开已经开着的窗口，现在有：",
        "“{name}” is not open. While the server cannot be reached, only windows that are open can be shown. "
        "These are:",
    ),
    "windows_none": (
        "这台电脑上还没有窗口，先在页面上新建一个",
        "There are no windows on this computer yet. Make one on the page first",
    ),
    "screens_none": (
        "没有开在 ThingPrism 里的窗口",
        "No window is open in ThingPrism",
    ),
    "which": (
        "有几个窗口叫「{name}」，要哪一个？",
        "Several windows are called “{name}”. Which one?",
    ),
    "which?": (
        "输入编号（回车放弃）：",
        "Number (Enter to give up): ",
    ),
    "opening": (
        "正在打开「{name}」…",
        "Opening “{name}” …",
    ),
    "open_elsewhere": (
        "「{name}」开着，但不在 ThingPrism 的终端里，这里看不到它",
        "“{name}” is open, but not in a terminal of ThingPrism, so it cannot be shown here",
    ),
    "opens_slowly": (
        "「{name}」还没有打开，可以在页面上看它停在哪一步",
        "“{name}” is not open yet. The page shows how far it has got",
    ),
    "server_away": (
        "连不上 {server}",
        "{server} cannot be reached",
    ),
    "server_old": (
        "{server} 的版本还不能从终端打开窗口，请先更新它",
        "{server} is a version that cannot open windows from a terminal. Update it first",
    ),
    "update_not_ours": (
        "这个程序不是用那一行命令装的，请用原来的方式更新",
        "This program was not installed with that command. Update it the way it was installed",
    ),
    "update_newest": (
        "已经是最新版（{version}）。",
        "This is the newest version ({version}).",
    ),
    "update_unknown": (
        "查不到最新版本：{why}",
        "The newest version cannot be found out: {why}",
    ),
    "updated": (
        "已经更新到 {version}，开着的窗口没有受影响。",
        "Updated to {version}. Open windows were not touched.",
    ),
    "uninstall?": (
        "会断开 {count} 台服务器，并删掉程序和开机自启。{kept}\n继续吗？[y/N] ",
        "This disconnects {count} servers and deletes the program and what starts it. {kept}\nGo on? [y/N] ",
    ),
    "uninstall_keeps": (
        "账号的登录会留着。",
        "The sign-ins of the accounts stay.",
    ),
    "uninstall_forgets": (
        "账号的登录也会删掉。",
        "The sign-ins of the accounts are deleted, too.",
    ),
    "ended_theirs": (
        "你在另一个终端里运行的 thingprism runner 也结束了。",
        "The thingprism runner in your other terminal was ended, too.",
    ),
    "command_unknown": (
        "没有「{name}」这个命令。",
        "There is no command “{name}”.",
    ),
    "help": (
        "ThingPrism {version}\n"
        "\n"
        "  thingprism open             列出这台电脑上的窗口，选一个打开\n"
        "  thingprism open <窗口>      在这个终端里打开它；按 Ctrl+] 离开，窗口继续运行\n"
        "  thingprism attach <窗口>    看一个已经开着的窗口\n"
        "  thingprism connect <链接>   再连接一台服务器；不写链接就让后台重新开始工作\n"
        "  thingprism runner --list    看连接着哪些服务器\n"
        "  thingprism update           更新到最新版\n"
        "  thingprism uninstall        卸载；加上 --forget 就连账号的登录一起删掉\n"
        "\n"
        "账号和窗口在服务器的页面上管理。",
        "ThingPrism {version}\n"
        "\n"
        "  thingprism open             list the windows of this computer and open one\n"
        "  thingprism open <window>    open it in this terminal; Ctrl+] leaves, and the window goes on\n"
        "  thingprism attach <window>  look at one that is open\n"
        "  thingprism connect <link>   connect to one more server; without a link it goes back to work\n"
        "  thingprism runner --list    the servers it is connected to\n"
        "  thingprism update           update to the newest version\n"
        "  thingprism uninstall        remove it; with --forget the sign-ins of the accounts go as well\n"
        "\n"
        "Accounts and windows are looked after on the page of the server.",
    ),
    "uninstalled": (
        "已经卸载。",
        "Uninstalled.",
    ),
    "boot_line_goes": (
        "如果你加过开机运行的那一行（crontab，或者 NAS 的「任务计划」），请把它也删掉：\n  {command}",
        "If you had this line run when the computer starts (in crontab, or as a task of the NAS), remove it "
        "there, too:\n  {command}",
    ),
    "still_runs": (
        "它还在后台运行，这里结束不了它，所以什么都没有删。"
        "它可能是别的用户启动的：先结束 thingprism runner，再试一次",
        "It is still running and cannot be ended from here, so nothing was deleted. Another user may have "
        "started it: end thingprism runner first, and try again",
    ),
    "uninstalled_kept": (
        "登录还在 {folder}，不需要的话可以自己删掉。",
        "The sign-ins are still in {folder}. Delete them if you do not need them.",
    ),
    "linger_kept": (
        "「没人登录也运行」没有关，因为别的程序可能也在用。要关：loginctl disable-linger {user}",
        "Running while nobody is signed in was left on, since other programs may need it. To turn it "
        "off: loginctl disable-linger {user}",
    ),
}


def language(environ: Mapping[str, str] = os.environ) -> str:
    said = next((v for name in ("LC_ALL", "LC_MESSAGES", "LANG") if (v := environ.get(name))), "")
    return "zh-CN" if said.lower().startswith("zh") or said.split(".")[0] in ("", "C", "POSIX") else "en"


def plain(text: object) -> str:
    """Names and reasons come from a server, which may be anybody's until somebody has said yes. What moves
    the cursor, or turns the direction of writing, could write over what was said before, such as whose
    server it is."""
    return "".join(c for c in str(text) if c.isprintable())


def say(key: str, **values: object) -> str:
    return WORDS[key][language() == "en"].format(**{name: plain(value) for name, value in values.items()})


def said(why: Reason) -> str:
    """What a server or this program gives as a reason."""
    return "\n".join(plain(line) for line in in_language(why, language()).split("\n"))
