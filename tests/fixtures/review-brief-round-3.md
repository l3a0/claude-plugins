# Review brief: settle an order, round 3

## Subject and anchors

1. **o/r PR #5**, head `fffffff`, base `bbbbbbb` on `main`. Checkout: `/co` (branch `feat`). Diff: `git diff bbbbbbb fffffff`. Earlier rounds read round 1 `aaaaaaa`, round 2 `eeeeeee`.

   Changes `order_path.py` and its tests.

This round reads round 2's fixes: `git -C /co diff eeeeeee fffffff` on o/r PR #5, leaving out what a merge of the base brought, and any passage or function that diff touches or that states the same fact. Round 2's review comment on o/r PR #5 is https://github.com/o/r/pull/5#issuecomment-222. The fixes make every `strategy off` write a version of its own, in `_stop`.

Review the head commit named here, not the branch tip, which may move while the round runs.

The path to an irreversible action: `order_path.py`'s `send`, with its tests.

## Facts not to re-derive

- Plain scripts CI runs as `python3 tests/<file>`.
- The repository's charter is `docs/team-charter.md` at `fffffff`, and its rules are `CLAUDE.md` at the same commit.
- The owner's login is `owner`.

## Limits for every agent in the round

- Mutate only a copy taken with `git -C /co archive fffffff | tar -x -C <your scratch folder>`.

## Out of scope

- Prose style beyond the clarity of the change.
- Anything the diffs do not touch, except where a change contradicts or duplicates something already there.
- o/r#10 owns the account's lease and how cancels are sent, by the owner's rulings.
- Questions waiting for the owner's ruling: none waiting, after reading o/r#10 and o/r#11.
- Left for a follow-up issue, so not a new finding unless this change made it worse:
  - Round 1: a pull replaced before its read-back.
  - Round 2: `gh` with no timeout on the pull's path.
  - Round 2: a refused delete leaving an entry for a login that released nothing.

What other work owns comes in two kinds.

1. **A ruling binds.** It is a dated record of the owner's decision.
2. **Everything else proposes.** An open pull request counts only when the owner opened it.

- A new order and the path to any other irreversible action.
- The halt on a missing or stale input.
