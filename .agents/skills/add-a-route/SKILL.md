---
name: add-a-route
description: Add or change an API route or a schema of the server, with its rights, contract, types and tests. Use it whenever something in server/src/thingprism/modules/*/api.py or schemas.py changes.
---

# Add or change a route

1. **The module.** `api.py` has the route, `service.py` what it does, `schemas.py` what goes in and out. Another module is used only through its `service` or `schemas`.
2. **Who may.** The router has `requires_feature(Feature.X)`, the route a permission from `modules/workspace/permissions.py`. Things of other people and other workspaces are "not found", not "forbidden".
3. **The database** is `thingprism.core.db.DB`. Before waiting for anything outside (a vendor, a computer), commit and use `only_waiting`, or open a session only for the moments it is needed.
4. **What goes wrong** is an `AppError` with a `Reason` that has a registered code. If the answer is streamed, everything that can be refused is refused before it begins.
5. **Secrets** have `repr=False` in the schema, are wrapped in `hiding` where they are used, and come back only as a hint. Addresses people type go through `accounts.address` and `integrations/web/addresses.py`.
6. **A changed table** needs a migration with the next free number. Look at `dev` again before merging: somebody may have taken it.
7. **The contract**: `make openapi`, and commit `contracts/` together with `apps/web/src/shared/api/generated/schema.d.ts`. Look at the difference: only what you have changed may be in it.
8. **Tests**: that it works; who may not; what is refused, on every route that takes the same input; that no secret is in the answer or the log. `test_server_computer.py` and `test_architecture.py` walk through all routes, so run them as well.
