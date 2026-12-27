"""Skills, MCP servers and rules in the official tools' own files.

The files decide. Whatever installed something, Claude Code, Codex, CC Switch or a person with an
editor, it is found there, and switching something on or off here changes the same files. Nothing
keeps a second truth.

- ``base``: what a tool's folder says about its files; ``servers``: an MCP server without a tool.
- ``jsonc``, ``tomlfile``, ``editing``: changing one entry and nothing else, with a backup.
- ``mcp``, ``skills``, ``rules``: the three kinds; ``mcp_paste``: reading what a user pasted.
- ``probe``: trying an MCP server; ``device``: all of it as commands for a user's computer.

The formats of the tools and the way CC Switch marks its skills follow farion1231/cc-switch (MIT).
"""
