# 网页上点一下，把 API Key 加进 ThingPrism

[English](add-link.en.md)

给提供 API Key 的网站用。用户在你的网页上点一个链接，ThingPrism 桌面版打开「添加账号」，名称、地址和 Key 都已经填好。**链接只负责填写**：用户看清 Key 会发到哪个域名，可以先加载模型、测试一下，点「添加」之后才保存。

需要 ThingPrism 桌面版（macOS、Windows、Linux 的 `.deb` 和 `.rpm`；AppImage 不会登记链接）。

## 格式

```text
thingprism://add?name=ThingRoute&url=https%3A%2F%2Fthingroute.com&format=auto#key=sk-xxxx
```

| 参数 | 必填 | 说明 |
| --- | --- | --- |
| `url` | 是 | 服务的地址。必须是互联网上的 `https://` 地址，不能是 IP、内网地址，也不能带账号、`?` 或 `#`。最长 300 个字符 |
| `#key` | 是 | API Key，**放在 `#` 后面**，不要写进 `?` 参数。最长 500 个字符 |
| `name` | 否 | 在列表里叫什么，最长 80 个字 |
| `format` | 否 | 接口格式：`chat`（OpenAI Chat Completions）、`responses`（OpenAI Responses）、`messages`（Anthropic Messages）、`generate`（Google generateContent），或 `auto`（前三种都支持）。不写就是 `auto` |
| `model` | 否 | 模型名，可以写多个，最多 20 个。只在你的服务不提供模型列表时才需要 |

每个值都要用 `encodeURIComponent` 编码。整个链接最长 4000 个字符。多出来的参数、重复的参数、看不见的字符都会被拒绝，并告诉用户原因。

链接不能做别的：不能切换工具、改代理、运行程序，也不能覆盖已有的账号。同一个地址和 Key 已经有了，会提示它在列表里叫什么。

## 放到网页上

```html
<button id="add">添加到 ThingPrism</button>
<p id="get" hidden>没有反应？先安装 <a href="https://github.com/mqttsnet/thingprism/releases/latest">ThingPrism 桌面版</a>。</p>
<script>
  // key：这个用户自己的 API Key
  document.getElementById('add').addEventListener('click', () => {
    const name = encodeURIComponent('我的服务')
    const url = encodeURIComponent('https://api.example.com/v1')
    location.href = `thingprism://add?name=${name}&url=${url}&format=chat#key=${encodeURIComponent(key)}`
    // 浏览器不会告诉网页有没有装，所以过一会儿还在这一页，就给出下载地址。
    setTimeout(() => { if (!document.hidden) document.getElementById('get').hidden = false }, 1500)
  })
</script>
```

只在用户点击以后打开链接，不要自动打开。

## 用 New API 搭的网站

不用改代码。在后台的聊天设置里加一项：

```json
{ "ThingPrism": "thingprism://add?name=MySite&url={address}&format=auto#key={key}" }
```

`{address}` 和 `{key}` 由 New API 填入，把 `MySite` 换成你的网站名（中文要先编码）。这是按 New API v1.0.0-rc.52 的源码核对的。

## Key 的安全

- Key 不会进入 ThingPrism 的日志、诊断包、网址和浏览记录。应用锁定时，先解锁才会显示。
- 在 Windows 和 Linux 上，系统用启动参数把链接交给程序，所以同一台电脑上的其他程序在那一瞬间可能看得到它。这是系统的做法，所有自定义链接都一样。
- 有人可能用假链接骗用户添加恶意的地址，所以 ThingPrism 总是写明 Key 会发到哪个域名，并且必须由用户确认。
