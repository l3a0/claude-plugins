---
name: decompose-problem
description: Plan a tracked unit of work to completion by repeatedly auditing its plan against the real code, compacting when it grows, and splitting when compaction stops paying. Use when asked whether a plan is complete, to keep planning an issue, to compress an issue, to decide whether something should be split into sub-tasks, or to reduce work to atomic units before starting it.
---

# Decompose a problem

A plan is a hypothesis about work that has not happened yet. Planning is not writing the
hypothesis down once. It is running passes against reality until the passes stop changing
the plan in any way that matters, then deciding whether what is left is one unit of work or
several.

## The loop

Run this against one tracked issue. Each pass is a full cycle.

1. **Audit** the plan against the current code. Findings come from the code, never from
   re-reading the plan.
2. **Apply** what the audit found, to the issue body, so the next reader gets the correction
   rather than the next message. Before pushing any edit to the body, check it as
   `## Compacting` says.
3. **Record** the pass as a comment: what was found, what it changes, what it was derived
   against. An audit that changed nothing meaningful is reported and written nowhere, because
   an issue padded with empty notes is harder to read.
4. **Compact** if the body has grown past the band, and verify the compaction mechanically.
5. **Repeat** until a pass that asks new questions makes no meaningful change to the plan.
6. **Split** only if the unit is still large when the loop stops, and give each child
   the same loop.

Some repositories track a loop's state on the tracker itself, such as a label while it runs
and a verdict comment when it exits. Before the first pass, read the repository's
`CLAUDE.md` and its skills for what a loop sets when it starts and exits, and set it at both
moments.

## What makes a pass find something

A pass that re-reads the plan finds nothing. These are the questions that return findings.
They are ordered by how often they have paid.

1. **Read what the code already decided in writing.** A docstring stating a rule is a decision
   somebody made on purpose. A plan that contradicts one either loses to it or owes it an
   answer, and a builder meeting it mid-change will either delete it quietly or stop. Grep the
   modules the plan names for their stated rules before trusting the plan's account of them.
2. **Open every signature the plan names.** Plans routinely describe a function by what it
   does and get its arguments wrong. "It takes a path, not a root" is a small correction that
   saves a builder an hour.
3. **Measure instead of assuming.** List the directory. Read the row counts. Query the real
   data. A plan that cites a number nobody measured is carrying a guess in a factual voice.
4. **Ask what the second run does.** Idempotence is where plans break. Run it twice, run it
   with a different argument, run it after a partial failure. Two of the sharpest findings in
   the session this skill came from were "this appends every night forever" and "re-running
   with a corrected value corrupts the record".
5. **Ask where the error surfaces**, not just that it is raised. An exception that reaches an
   operator as a stack trace is a weaker guard than one that prints a line, and plans specify
   the raise while forgetting the reader.
6. **Look for the document contradicting itself.** After a split or an edit, one section
   claims what another section gave away. Sweep for the class, not the instance.
7. **Ask whether a new capability makes an unreachable failure reachable.** A guard that was
   never needed becomes owed the moment an option lets two runs disagree.

Pin every finding to the commit it was derived against. Line numbers move, and a plan that
cites them without a commit goes stale the next time anything merges.

## Compacting

Compact when the body passes the band, not on a schedule. Cut second tellings, never substance.
The usual candidates, in order of yield:

- a summary of a list that appears in full further down
- a passage re-deriving arithmetic a table already gives
- reasoning that moved to a child issue when a piece was split out
- a moral restating the sentence above it
- a clause saying the same thing as the clause beside it

**Verify every compaction mechanically.** Prose judgment is not enough, because the whole risk
of compacting is losing a fact while the paragraph still reads well. `scripts/compaction_diff.py`
in this skill checks five kinds of item. Run it before every push of a body, including a split's
edit of the parent. Keep each issue's files in a folder of their own outside the checkout, such
as `<scratch>/OWNER/NAME/N/` for issue N of OWNER/NAME, that nothing else writes. Each
`before.md`, `after.md` and `comment.md` the rules name is that folder's file, so give its full
path in every command. A commit then cannot sweep them in, and a loop working on another issue at
the same time, in this repository or another, cannot overwrite them. Seven rules hold.

1. Save the live body with `gh issue view N --repo OWNER/NAME --json body -q .body > before.md`,
   and stop the pass if `gh` fails.
2. Write the new body to `after.md`, and any comment to `comment.md`, with a file-writing tool,
   never a heredoc or a shell argument. The body is text anyone with write access can edit, and
   a line of it can end a heredoc or run as a command. No step puts body text on a command line,
   so a check of the live body against `before.md` by hand pipes a fresh fetch, made as rule 1
   makes it, into `cmp -s - before.md`, a stricter check than the one rule 5's script makes.
3. Run `python3 -I <this skill>/scripts/compaction_diff.py before.md after.md --repo OWNER/NAME`
   after the last write to `before.md` or `after.md`. Push nothing unless that run exited 0,
   or exited 1 and `comment.md`, written after that run, says for every item it listed as lost
   where it went, why it is gone, or why the listing is a false alarm.
4. After the last write to `before.md` or `after.md`, read the two bodies side by side for a
   fact `compaction_diff.py` does not read, as the paragraph below says. Restore each fact the read finds
   lost, or account for it in `comment.md` as well.
5. Push only `after.md`, and only while the live body still matches `before.md`. Push it with
   `python3 -I <this skill>/scripts/push_body.py N <folder> --repo OWNER/NAME`, where `<folder>`
   is the issue's folder. The script pushes nothing unless the live body matches `before.md`,
   and then pushes the text of `after.md` it checked. Two bodies that differ only in line endings
   and in whitespace at their end match, so the extra newline that
   `gh issue view N --json body -q .body` prints does not count as a change. Give the shell that
   runs it a time limit of at least six minutes, because it makes up to six `gh` calls of up to
   60 seconds each.
6. Decide whether a push or a comment landed by reading the issue back, never by `gh`'s exit
   status. Post `comment.md` only once the new body is live, and only a `comment.md` written
   after the last run of `compaction_diff.py`. The same run of `push_body.py` does this. It
   reads the body back, posts `comment.md` only once the body matches `after.md`, and skips a
   comment whose text is already among the newest 20 comments by the login `gh` writes as. It
   exits with one code per outcome.
   - 0: the new body is live, and `comment.md` is posted, was already there, or does not exist.
   - 2: nothing was written, because an argument or a file was wrong, the folder or a file is a
     link, the first fetch failed, or the script failed before any write and before the body read
     as `after.md`.
   - 3: the live body matches neither `before.md` nor `after.md`, so nothing was written.
   - 4: `gh` reported the push as done and the body reads back as neither `before.md` nor
     `after.md`, so another edit came after it or GitHub has not shown the push yet, and no
     comment was posted.
   - 5: the new body is live, and the comments could not be read or the script failed before the
     post, so nothing was posted.
   - 6: a write was sent and what it did is not known, such as a push or a comment that got an
     error or no answer and may still land. The line it prints names that write.

   After exit 4 or 6, or a run that printed no outcome line, wait until the write that line names,
   or any write that run sent, would have landed, before a rerun. A rerun before then can post the
   comment twice, or be overwritten by a push that lands late. A rerun keeps the same `after.md`
   and `comment.md` and runs as the same `gh` login. It pushes only while the live body still
   matches `before.md`, and once the body matches `after.md` it only posts the comment, unless
   the comment is already among the newest 20 by the same login. Of the recovery steps a pass
   needs, the script carries three as code: comparing a fetched body with a saved one, telling
   whether a push landed, and not posting a comment again while it is among the newest 20 by the
   same login.
7. Stop and tell the owner after two failed tries at any step, or before a sixth run of
   `compaction_diff.py` in one pass. A run that exits 1 with its list is a result, not a failed
   try.

[#147](https://github.com/l3a0/claude-plugins/issues/147) tracks writing down how a pass
recovers from the failures these rules name that `push_body.py` does not handle, among them how
long a rerun waits and how many tries each step gets.

The script compares the two bodies as sets of five kinds of item.

1. Code spans, and the lines of fenced code blocks.
2. Issue and pull request references, where a link to an issue counts the same as
   `owner/name#N`, and `--repo` makes a reference into that repository count the same as `#N`.
3. Other links, including a link to a comment on an issue.
4. Headings, with their level.
5. Words of the prose that hold a digit, each kept whole, such as `close-20`, `1,038` or
   `4af721b`. A number of up to nine digits that opens a line and ends in `.` or `)`, such as a
   list's `3.`, is its own item and prints with a dot, so a `3` lost from a sentence is reported
   while a list still holds `3.`. Merging, renumbering or bulleting a list shows the markers it
   dropped as lost. `comment.md` names each one it checked as a list marker, and an item with a
   dot that a hard wrap put at the start of a line needs the same account as any other number.
   In three cases a number at the start of a line and another number of the same value count as
   one item, so cutting one passes while the other stays, and the side-by-side read checks them.
   1. A sentence's number that a hard wrap put at the start of a line counts the same as a list
      marker of that number.
   2. A numbered marker after a bullet on the same line, such as `- 3.`, counts the same as that
      number in a sentence.
   3. A number of ten digits or more at the start of a line counts the same as that number in a
      sentence.

It prints what the new body lost and gained of each kind, then the word counts of both, then
each line of either body where it reads a fenced code block opening on a list marker's line
outside a quote. A
printed item shows some characters as escapes and each backslash doubled, so `comment.md` quotes
an item from the body rather than from the output. Text
that moved, and a second telling that was cut, count as kept. The script reads only these
five kinds, and its docstring lists the forms of them it does not read, such as a heading
underlined with `---`, a heading or a fenced block inside a quote, a link with a relative target, or how often
an item appears. So a fact in one
of those forms, or held in words, such as "halts" against "does not halt", a time zone, or which
row of a table a number sits in, still needs the two bodies read side by side. So does every
fenced code block, because the script finds fences by patterns, and a fence it misreads turns the
code and prose after it around. Start with the blocks it lists by line, because it misreads some
fences on a list marker's line, such as `2. ```text` inside a paragraph. The word counts show how
much prose changed.

Three loops in l3a0/ithildin-runtime wrote this check by hand, on
[#261](https://github.com/l3a0/ithildin-runtime/issues/261),
[#390](https://github.com/l3a0/ithildin-runtime/issues/390) and
[#440](https://github.com/l3a0/ithildin-runtime/issues/440). On
[#440](https://github.com/l3a0/ithildin-runtime/issues/440), pass 6 ran it and found a `## Tests`
section that pass 1 had dropped.

Two mechanical rules for the edit itself:

1. Assert every match before writing anything, and write the file only after every assertion
   passes. A script that aborts halfway must leave the source untouched.
2. Never push an edit whose script did not complete. Re-fetch the live body and start again.

## Deciding the band

Do not carry a fixed word count. Derive it from what has already shipped in this tracker: pull
the bodies of recently completed issues and take their range. The same for pull request size,
which is what tells you whether a unit is one change or several. A band derived from the
project answers "is this long" in the project's own terms.

## When to stop

Stop when a pass no longer changes the plan in a way that matters. Counting findings does not
decide it, because a pass can return several findings and still change nothing a builder would
do differently.

**A meaningful change** is one that alters what gets built, how it is verified, or how the
work is ordered. Four kinds qualify.

1. The contract changes: a signature, a data shape, a rule the code already decided, or where
   an error surfaces.
2. The scope changes: a piece is added, removed, filed elsewhere, or split out.
3. A failure mode or a decision gets named that the plan had missed.
4. A dependency or the build order changes.

**Anything else is not meaningful.** That covers rewording, compaction, refreshed line numbers,
reassurance that something already holds, and detail a builder would pick up anyway on opening
the file. Apply those edits if they help the reader, but they do not keep the loop running.

So the loop stops at the first pass that meets both conditions:

1. It asked questions no earlier pass asked. A pass that re-asks what the last one covered is
   the same data point again, not a new one. Work down the question list above and then reach
   past it: the failure path rather than the happy one, the operator rather than the caller,
   the second run rather than the first, the surface nobody has opened yet.
2. Nothing it found makes a meaningful change.

A pass that makes even one meaningful change earns another pass, because that change can
invalidate plan text that earlier passes accepted.

**When passes keep finding how a rule is built, state the rule and leave the building to the
builder.** A plan that spells out one way to build a rule invites each pass to find another
detail of that way. Each detail changes the plan, so each pass earns another, and the loop does
not settle. So once a pass's findings are about how a rule is built rather than what it must
guarantee, rewrite that part of the plan body to state the rule that must hold, and leave how to
build it to the builder. The rewrite is itself a meaningful change, so one more pass runs, and
that pass judges the stated rule rather than one way to build it.

From then on, a finding about how the rule is built counts as a meaningful change only when it
does one of three things.

1. It shows the rule cannot hold as stated, or it changes a number the rule depends on, such as
   a time limit.
2. It names a failure path, a write that could happen twice, or a place an error surfaces that
   the rule does not cover.
3. It shows that what the plan states as the rule is really one way of building it.

[l3a0/ithildin-runtime#580](https://github.com/l3a0/ithildin-runtime/issues/580) needed eleven
plan passes on 2026-12-08. One of its items described a check that pages a person when an
order's runner stalls, and passes 8 and 9 each found another detail of when that check should
read the order record and send its page. Pass 9 replaced those steps with three rules and left
how to build them to the builder:

1. Hold the page only while an order's outcome at the broker is unknown.
2. Read the order record again each time a hold ends.
3. Never hold the page so long that a cancel would miss the broker's cutoff for cancels.

Passes 9 and 10 still found changes that counted under the cases above. A cancel could leave its
partner order working, and adding up a cancel's steps moved its time from 80 s to 140 s, which
raised a time limit. Pass 11 judged the check against the three rules, found nothing that changed
the plan, and the loop stopped.

**Predicting that the next pass will change nothing is not evidence.** Only a pass that ran is.
The prediction comes from the same reading that produced the plan, so it inherits that
reading's blind spots, and it is reliably wrong. In the session this skill came from, a unit
was called complete and handed to a builder, and the next pass found that every refusal in the
command reached the operator as a stack trace rather than a line. The pass before that one had
found the epoch measured from the wrong surface entirely. Each was called the last one at the
time. A unit that feels finished is the cue to run the pass, not to skip it.

When the loop stops, say which question the last pass asked and why nothing it found counted as
a meaningful change. That lets the next reader check the call instead of trusting it.

Say what the loop cost, too, in tokens and dollars. The `l3a0:loop-cost` skill prices it from the
transcripts of every agent the loop used.

## Splitting

Reach for a split only when the loop has stopped and the unit is still large. Size
alone is not a reason, and neither is a section boundary.

**Test each piece for separability.** A piece is separable when both hold:

1. It has its own consumers, ideally more than one, or independent value to someone.
2. It can be built, verified, and merged without the rest.

A piece is welded to the rest when separating it would do any of these:

1. Ship a broken intermediate state, such as a writer without the gate that guards it.
2. Leave code nothing can run, such as a library with no entry point until a later issue.
3. Produce a piece that cannot be verified on its own.

Write the verdict down with the argument, whichever way it goes. "It should not be split, and
here is what is welded to what" is as useful to the next reader as a split would have been, and
it stops the question being reopened every pass.

When a split does happen:

- Use the tracker's own sub-issue mechanism rather than prose references.
- Move the reasoning, not a copy of it. The parent keeps the argument for why the pieces
  belong together, and each child owns its own scope.
- Sweep the parent for sentences that still claim what just left.
- Give each child a milestone, a label, and its dependencies, and state what it blocks.
- Run this loop on each child.

## Atomic

A unit is atomic when the stop rule above has been met and every remaining piece fails the
separability test. That is the exit condition. Record it on the issue, with the argument,
so the next reader inherits the conclusion rather than the question.

## When work is already running

A correction found after a build session has started must reach that session, not only the
tracker. The session read the issue once, at spawn, and reads none of the conversation that
follows. Send it the finding directly, say plainly whether it changes what they are building,
and say what is deliberately not theirs.

Run the stopping pass before spawning. That is the last moment a correction arrives ahead of
the person acting on it, and it is exactly where the optimistic stop rule does its damage:
declaring the plan finished is what authorises the spawn, so a pass skipped there is a finding
that now has to chase a builder mid-change.

## Scope discipline

Two failures recur, and they pull in opposite directions.

1. **Fixing the instance rather than the class.** One call site corrected while three more
   carry the same mistake.
2. **Fixing past the class.** A correction generalised into places it does not belong, which is
   how a change grows until nothing can review it.

When a pass turns up a defect that predates the work, file it separately rather than absorbing
it. Name it on both issues so neither reader loses it. A unit that fixes everything it touched
on the way past is no longer atomic.
