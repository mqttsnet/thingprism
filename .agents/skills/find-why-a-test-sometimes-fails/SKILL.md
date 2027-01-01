---
name: find-why-a-test-sometimes-fails
description: Find out why a test fails once and passes the next time, and repair what is really wrong. Use it when a check on GitHub is red and the change seems to have nothing to do with it, when a test passes alone and fails in the whole suite, or before running a failed job again.
---

# Find why a test sometimes fails

A job is only run again when it never got a machine (cancelled, without a single step). Everything else has a reason.

1. **Read what it said.** `gh run view <run> --log-failed`. Which test, which database, what it expected and what it got. Keep the text: the next run may be green, and it is gone.
2. **Do not decide yet.** It can be the product. Look what the product does at that moment, and what the test takes for granted. [lessons/tests.md](../../lessons/tests.md) has the reasons there were so far; the most common is that the server had asked for something by itself just before.
3. **Make it happen every time.** Do on purpose what you suspect:
   - let the background run first, or the other computer answer a second and a half later;
   - two at the same moment: `meeting` and `at_once` in `server/tests/together.py`;
   - a slow machine: the one test again and again in a container with little processor (`docker run --cpus 0.5 …`);
   - PostgreSQL, when it failed there (`make test-pg`, or `THINGPRISM_TEST_DATABASE_URL`).

   As long as it does not fail every time, the reason is a guess.
4. **Repair the one that is wrong.** If it is the product, repair that and keep the disturbance as a test. If it is the test, let it look only at what it is about. A longer wait alone, a second try or leaving the test out is no repair.
5. **Show it.** With the disturbance the old one always fails and the new one passes. Where the test guards something important, show that this still holds: a test that "sometimes opened a changed message" was settled when twenty thousand changed messages had been refused.
6. **Look for its sisters.** The same mistake is mostly in other tests, too. Search for it.
7. **Commit it by itself**, as `test(…): …`, with the reason in the message, so that it can go into a release without the rest. If the reason is a new one, add it to `lessons/tests.md`.
