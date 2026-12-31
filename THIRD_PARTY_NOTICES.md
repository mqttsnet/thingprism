# Third-party notices

ThingPrism is released under the [Apache License 2.0](LICENSE). It contains code, data and images adapted
from the projects below. Libraries installed as dependencies keep their own licences, which come with
them; this file lists only what was copied or adapted into this repository. One of them reaches a part of
the system that people may want to know about: the desktop app asks for Touch ID or the password on macOS
through [objc2-local-authentication](https://github.com/madsmtm/objc2) (Zlib, Apache-2.0 or MIT). The terminal
in the page is drawn by [xterm.js](https://github.com/xtermjs/xterm.js) (MIT), and codes for a camera by
[uqr](https://github.com/unjs/uqr) (MIT), which are part of the built web app.

| Project | Used for | Licence |
| --- | --- | --- |
| [CC Switch](https://github.com/farion1231/cc-switch) | Signing in to Claude Code, shared settings, reading its usage, opening terminals; where the tools keep skills and MCP servers; the shape of its own database | MIT |
| [claude-swap](https://github.com/realiti4/claude-swap) | How a running process is recognised again | MIT |
| [T3 Code](https://github.com/pingdotgg/t3code) | Layout of a separate Codex directory | MIT |
| [cross-spawn](https://github.com/moxystudio/node-cross-spawn) | Rules for quoting arguments on Windows | MIT |
| [Lobe Icons](https://github.com/lobehub/lobe-icons) | Icons of AI vendors and applications (`apps/web/src/assets/icons/providers`, `apps`) | MIT |
| [flag-icons](https://github.com/lipis/flag-icons) | Country flags (`apps/web/src/assets/icons/flags`) | MIT |
| [Simple Icons](https://github.com/simple-icons/simple-icons) | The Tailscale icon | CC0 1.0 |
| [Tabler Icons](https://github.com/tabler/tabler-icons) | Interface icons | MIT |

Countries and time zones come from the IANA time zone database (public domain).

The wordmark of the logo is drawn from the font [Outfit](https://github.com/Outfitio/Outfit-Fonts) (SIL
Open Font License 1.1); the font itself is not included.

Names and logos of AI vendors and applications belong to their owners. They are used only to say which
service an account belongs to. ThingPrism is not affiliated with, endorsed or sponsored by any of them.

## MIT License

CC Switch: Copyright (c) 2025 Jason Young  
claude-swap: Copyright (c) 2026 Onur Cetinkol  
T3 Code: Copyright (c) 2026 T3 Tools Inc.  
cross-spawn: Copyright (c) 2018-2026 Made With MOXY Lda <hello@moxy.studio>  
Lobe Icons: Copyright (c) 2023 LobeHub  
flag-icons: Copyright (c) 2013 Panayiotis Lipiridis  
Tabler Icons: Copyright (c) 2020-2026 Paweł Kuna  
uqr: Copyright (c) Project Nayuki, Copyright (c) 2023 Anthony Fu

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and
associated documentation files (the "Software"), to deal in the Software without restriction, including
without limitation the rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is furnished to do so, subject to the
following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial
portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT
LIMITED TO THE WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN
NO EVENT SHALL THE AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY,
WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE
SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
