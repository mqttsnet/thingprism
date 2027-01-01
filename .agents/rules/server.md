# Rules for the server (`server/`)

Read this before changing anything in `server/`. What is built, and why, is in [docs/architecture.md](../../docs/architecture.md). The rules that tests enforce are in [AGENTS.md](../../AGENTS.md).

## Workspaces and rights

- Every workspace-scoped table has a `workspace_id`. Every workspace-scoped route lives under `/api/workspaces/{workspace_id}/…` and checks a permission. Its router declares the workspace feature it belongs to, `dependencies=[Depends(requires_feature(Feature.X))]` (`test_workspace_routes_declare_their_feature`); MCP tools carry the same `feature`.
- Roles are owner, admin, member and viewer. The permission catalogue (`<domain>.<action>`, risk, minimum role) is `modules/workspace/permissions.py`; a new kind of action gets a key there.
- A computer belongs to the person who paired it. Everything that acts on a computer (start, stop, sign in, apply a skill) goes through the one check in `modules/devices/service.py`.
- Platform roles (`users.platform_role`: superadmin, admin, user) are about the installation: users, sign-up, and each workspace's features and limits. They never open a workspace's content; platform-admin routes live in `modules/admin` and depend on `identity.PlatformAdmin` or `identity.SuperAdmin`.
- Cookie-authenticated, state-changing requests must send `X-CSRF-Token`. The web client adds it automatically.

## Data and answers

- IDs are UUIDv7 (`thingprism.core.ids.uuid7`). Timestamps are timezone-aware UTC (`thingprism.core.db.utcnow`).
- Errors are raised as `AppError` subclasses and returned as `{"error": {"code", "message", "details"}}`. Codes are snake_case English. The message is Chinese and the fallback; the web translates the code.
- An answer that is streamed can no longer be refused once it has begun. Check everything that can be wrong before the first byte.
- Looking first and writing then is wrong as soon as two do it at once. Take the row with `core.db.hold_row`, then look. Rows are taken in one order: workspace, computer, proxy, account, and then what hangs on them. Test it with `tests/together.py`.
- Nobody waits for something outside (a vendor, a computer) while holding the database. Commit, then wait inside `core.db.only_waiting`, and read again afterwards.
- A limit that is gone is not "no limit". Where an application or a window was kept to something that no longer exists, refuse until somebody has chosen anew.
- A new kind of command for computers raises `PROTOCOL` (`runner/protocol.py`), and every other computer then has to be updated. Another field in a command that exists does not. An older computer passes over it, so look in its answer whether it was done.
- Files written by others (settings of Codex, Claude Code, CC Switch) are changed only where we own the entry, atomically, after a backup, and never overwritten when they changed meanwhile.

## Going out

- Outbound HTTP goes through `integrations/`. A user-supplied address is reached only through `integrations/web/addresses.py`: public addresses always, the installation's own network only where its setting allows it (one's own computer, never by default on a team server), link-local and cloud metadata addresses never.
- A key or a password is sent only to the address it was entered for. Whoever changes the address, of a service, a proxy or the mail server, enters the secret again.
- What holds for vendors and relays is in [vendors.md](vendors.md).

## Secrets and logs

- API keys, proxy passwords and two-step secrets are sealed with `core/crypto.py` (`SecretBox`) and shown only as a hint.
- Every program we start gets `env=child_env()` (`core/child_env.py`), or it could read what this installation is locked with (`test_no_program_inherits_our_settings`).
- Every action a user starts is one `trace` (`core/trace.py`): steps, reason, and what helps. Text goes through `core/redact.py` before it is stored or shown; code that handles a secret wraps it in `hiding`. Conversations are never logged.
