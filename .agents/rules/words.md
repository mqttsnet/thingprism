# Rules for words

For everything people read: pages, errors, notifications, the tray, the command line, mails, READMEs and release notes.

## Words for things

| People read | In English | Not |
| --- | --- | --- |
| 工作, 对话 (the two ways to use an account) | Work, Chat | 编程 |
| 窗口 | window | 实例, although the code says `instances` |
| 出口代理 (the way out of an account) | Exit proxy | 从哪里上网 |
| 文件夹 | folder | 目录, except the data directory of a server |
| 中国大陆 | Mainland China | 国内 |
| 菜单栏图标 on macOS, 托盘图标 on Windows and Linux | Menu bar icon, Tray icon | one word for both |
| 按量 (an API key, which has no quota) | By use | 未知 |
| 你 | you | 您 |

Before naming something new, look how the texts name it already. A thing has one name everywhere.

## How it is said

- Everything exists in Simplified Chinese and English, and both are written, not translated word by word. The language follows the system until somebody chooses one (设置 → 通用 → 界面语言). Never build a sentence from fragments.
- Say it as somebody would who has never seen the code. Name what people want to do, not the mechanism behind it. One sentence, and what helps if something is wrong.
- A button says what happens when it is pressed. If it does two things, they are two buttons.
- An error names the real cause. If the cause is not certain, say what was seen. Somebody who is told to get another key goes and gets one.
- Never say "done", "nothing was changed" or "safe" for more than is true. "The server cannot open it" was true for our program and not for a changed one, so the page says that.
- Made-up names in tests and pictures belong to nobody (`…@example.com`).

## Where it stands

- Pages: the `messages.ts` beside the code (`defineMessages` from `shared/i18n`, every language in `LOCALES`), used through `t`. Tests fail on a missing key, and on Chinese that stands anywhere else (`apps/web/src/app/i18n.test.ts`).
- Server: a registered `Reason`, in Chinese, with its English line in the web app. One code has one meaning (`test_a_code_has_one_meaning`).
- Notifications: the short line in `modules/notifications/lines.py`, which explains its style at the top.
- Command line of a connected computer: `runner/words.py`, both languages.
- After changing a sentence, look for the old one in `e2e/tests`: the browser tests find things by their words, and do not run for pull requests into `dev`.
- The README exists in four languages (`README.md`, `.zh-CN`, `.ja`, `.ko`). What changes in one changes in all. Release notes are in two ([release-maintenance](../../docs/release-maintenance.md)).
