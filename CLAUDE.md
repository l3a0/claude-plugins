# CLAUDE.md — claude-plugins

claude-plugins is the owner's personal collection of Claude Code skills, published as one plugin under the `l3a0` namespace. The repository is both the plugin and its own marketplace. `.claude-plugin/plugin.json` describes the plugin, and `.claude-plugin/marketplace.json` lists it. Each skill's `SKILL.md` lives under `skills/<name>/` and carries the method. Fifteen skills ship today.

1. `kindle-highlights` exports a book's Kindle highlights verbatim, recovers the ones Amazon's export limit cuts, and can capture a book's full text. Its `skills/kindle-highlights/scripts/` folder carries the helpers it runs, and `agents/strip-reader.md` transcribes page images for its screenshot route.
2. `ask-board` convenes a board of advisor agents on a strategic decision for a one-person venture. Its agents, hook and seat generator sit at the repository root rather than under `skills/ask-board/`. Its eleven board agents live in `agents/`, and a sitting launches only some of them. The hook in `hooks/` limits those agents to a short list of tools and folders, and `scripts/gen_seats.py` generates the ten seat files.
3. `ask-team` convenes an engineering team's roles on a plan, a design, a pull request or a blog post. Its eight role agents live in `agents/` as `team-<role>.md`, and `scripts/gen_team.py` generates them.
4. `book-text` turns a book PDF the user owns into page-numbered plain text and reading parts.
5. `book-to-rules` turns a book into rules for an engineering team and design principles for repositories. Its reader agent is `agents/book-reader.md`.
6. `clear-wall-of-text` rewrites a dense passage of a design doc or a README so a reader follows it on one read.
7. `decompose-problem` plans a tracked unit of work by auditing its plan against the code, compacting it and splitting it.
8. `fast-mutation` runs a batch of mutants in one call, scoped to the tests that reach each one.
9. `find-free-cash` works out how much cash in a brokerage account is free to spend without margin.
10. `held-out-test` tests a trading strategy once on years its rule was not built on, and tells every reviewing agent to stay off those prices.
11. `loop-cost` prices a plan, build or review loop in tokens and dollars from its agents' transcripts.
12. `rewrite-calls` rewrites every call of one Python function across a codebase in one pass.
13. `sync-prune-next` syncs with origin, prunes finished worktrees and branches, and recommends what to take next.
14. `todo-to-reminders` moves Microsoft To Do lists into Apple Reminders on a Mac and compares the copy with the plan made from the original.
15. `update-build-board` keeps a repository's build board true by setting the labels, links and lines it reads on GitHub.

**Every gotcha in `kindle-highlights` was earned on a real run.** The opening of `skills/kindle-highlights/SKILL.md` names fourteen books the skill has run against and what each run recovered. Nine runs recovered highlights the export limit cut, one recovered none, and four had nothing to recover. One more run, of *The Evaluation and Optimization of Trading Strategies* on 2026-11-08, appears only in the sweep step, because it found the sweep running past the book's last screen. [PR #2](https://github.com/l3a0/claude-plugins/pull/2), [PR #3](https://github.com/l3a0/claude-plugins/pull/3), [PR #13](https://github.com/l3a0/claude-plugins/pull/13), [PR #44](https://github.com/l3a0/claude-plugins/pull/44), [PR #52](https://github.com/l3a0/claude-plugins/pull/52) and [PR #89](https://github.com/l3a0/claude-plugins/pull/89) each folded one or more runs' lessons into the skill. [PR #5](https://github.com/l3a0/claude-plugins/pull/5) and [PR #18](https://github.com/l3a0/claude-plugins/pull/18) hardened the capture receiver. [PR #5](https://github.com/l3a0/claude-plugins/pull/5) followed a CodeQL alert, and [PR #18](https://github.com/l3a0/claude-plugins/pull/18) followed a review of [PR #17](https://github.com/l3a0/claude-plugins/pull/17) that found any web page open in the browser could write into the receiver's pages folder. The skill also runs against the user's own logged-in browser session and local app data, and is designed to keep that data on the user's machine, apart from the page images it shows the model. [SECURITY.md](SECURITY.md) states that scope. The capture receiver binds `127.0.0.1`. It refuses a write outside its pages folder, the guard [PR #5](https://github.com/l3a0/claude-plugins/pull/5) added, and any request whose `Origin` is not `https://read.amazon.com`, the guard [PR #18](https://github.com/l3a0/claude-plugins/pull/18) added. It never replaces a file already in that folder, so a capture posted under a used name is refused with a 409 and the first capture stays.

Status: the repo has no design doc, no build plan and no milestones. [README.md](README.md) and each `SKILL.md` carry the reasoning. The tests are plain scripts, run with no third-party test runner such as pytest. Most sit in `tests/`, and the `kindle-highlights` skill keeps its own in `skills/kindle-highlights/tests/`. Each test step in CI runs one script. Five kinds of check run on every pull request:

1. The Board checks workflow in `.github/workflows/board-guard-test.yml`. Its `test` job runs the guard hook's tests, checks that the seat and team files match their generators, and runs every other `test_` script in `tests/` apart from `test_book_text.py`. Its `removed-tests-on-python-3-9` job runs `test_removed_tests.py` and `test_compile_warnings.py` again on Python 3.9, because 3.9 reports some errors and warnings differently from the Python that `ubuntu-latest` ships.
2. The book-text checks workflow in `.github/workflows/book-text-test.yml`, which runs `tests/test_book_text.py` with `pdftotext` installed.
3. The kindle-highlights JavaScript checks workflow in `.github/workflows/kindle-highlights-js.yml`, which runs the skill's tests under WebKitGTK's JavaScript shell, `jsc`, on Linux, the tests of its screenshot route and of its capture reading with numpy, scipy and Pillow installed, and the tests of its export route.
4. The Plugin Security Scan workflow in `.github/workflows/plugin-security-scan.yml`.
5. CodeQL, through GitHub's default code-scanning setup.

The four workflows also run on every push. Dependabot bumps their pinned actions weekly, per `.github/dependabot.yml`.

## Writing style

The owner's global `~/.claude/CLAUDE.md` is the source for these rules. This section repeats them because the repo is public and a reader or an agent may arrive without that file. The price is that the two copies can drift. The global file wins, and this section is what gets corrected.

Clarity comes first. Write plain sentences a reader understands on one read. Prefer short, complete sentences, but never at the cost of clarity. Do not chop an idea into cryptic one-idea fragments. When a short sentence turns hard to parse, write the clear sentence instead, even if it runs a little longer. Explain as you go, like teaching, so the reader follows without backtracking. Avoid em dashes and semicolons. This applies to every prose surface: this file, each `SKILL.md`, commit messages, pull request bodies, chat replies, and the words in an architecture or design diagram.

**Impersonal voice.** Write without the first person. No "I," "my," or "mine." The subject is the process, the mechanism, or the finding, not the author. "Running the script reproduced the result" beats "I ran the script to reproduce it." Keep it active, not passive: "The check reads the config," never "the config is read." Direct advice stays as an imperative. Drop the explicit "you" and "your" where it reads cleaner.

**Explain every concept on first use.** Coined vocabulary, borrowed tools, and non-obvious behaviors get their gloss where they first appear, not in a glossary. If a reader must ask "what is X," the writing failed at X's first appearance.

**Drop the jargon rather than glossing it.** Given the choice between defining an in-group term and deleting it, delete it. The test: when a sentence names a concept where it could say what happens, say what happens. "No test covers it" beats "it is unheld." A gloss works once, at first use, while the term keeps reappearing and costs the reader attention every time. Being native to a repo does not save a term. Cut the whole family at once, since the same idiom usually survives under a second word. One exemption: a term a `SKILL.md` defines on purpose and then reuses with that exact meaning, like the `kindle-highlights` skill's run directory.

**List a counted set. Do not inline it.** When a sentence names a count of items, like "four seams" or "three tests," the items follow as a list, not a run-on of sentences. Number the list when the prose states the count. Use a bulleted list for an unordered set with no count.

**Lead with why it matters, show the reasoning, and name the price.** Establish why something matters before explaining what it is. State the claim, then walk through why. When a choice carries a cost, name it outright, as in "the price for X is Y." When weighing two options, hand over the metric that decides between them instead of gesturing at "tradeoffs."

**Cut what carries nothing.** Throat-clearing, significance-announcing pivots, self-effort asides, hedging, redundancy, decorative modifiers that survive the subtraction test, unsubstantiated superlatives, reversal scaffolding, reassurance tags, and a closing moral that restates the heading. The global file carries the worked examples for each.

**A diagram's words follow the rules a blog post follows (owner directive, 2026-11-06).** A reader takes a diagram as the short version of the text beside it, so a label written as shorthand fails the reader the way a cryptic sentence does. So these rules govern every label, note, edge and legend in an architecture or design diagram.

1. A label says what happens, in a plain phrase with a verb and its actor clear. Write "dies before the broker answers" rather than "dies before the ack". A label that only names a component or a participant needs no verb.
2. A term a reader has not met is dropped, or the text beside the diagram explains it. An abbreviation gets the same treatment.
3. A label holds one idea. Several ideas become several arrows or a note, and a long label wraps.
4. Code identifiers, state names, entry names and a term a `SKILL.md` defines on purpose stay exact, and a restyle changes no fact, actor, arrow or order.

**Say what a rule says, then point to it (owner directive, 2026-11-06).** A number chain such as "under case 3 of rule 5 of design.md's `### A fill is measured from the decision`" makes the reader open another file to learn what the sentence means, and the number breaks when the list moves. So a design doc, a charter, a CLAUDE.md or a diagram states what the rule requires in plain words, and a link to the section by name follows for a reader who wants more. A section link alone is fine where the sentence already says what happens. A list item in view of the sentence naming it needs no gloss, and neither does a heading.

**Shape a design or architecture doc by four standards (owner directive, 2026-11-09).** Each answers a different question a reader has about a page: where to look, what kind of page it is, how far a diagram zooms in, and whether the words work. The owner asked how to apply them to the docs, then said "update agent instructions and skills to do this as well".

1. [arc42](https://arc42.org/overview) places each part of an architecture doc in the section of its template that answers that kind of question, such as context and scope, runtime, deployment or decisions. A large doc keeps one page per section, with an index that maps all twelve sections to their pages. The index is named `00-README.md` so it sorts first in the file list, above the pages it maps. A section the design doc already holds is linked from the index rather than copied, and a section that names a price is listed under risks.
2. [The C4 model](https://c4model.com/) gives each diagram one zoom level: system context, container, component or code, or a supplementary dynamic or deployment view. The sentence or caption before it names the level, and a diagram that needs two levels is split.
3. [Diátaxis](https://diataxis.fr/) keeps each page to one kind of writing: a tutorial, a how-to, reference or explanation. Operator steps such as a runbook or a drill are how-to or reference, and they live on an operator's page with a link to the reasoning that explains them.
4. [ISO 24495-1:2023](https://www.iso.org/standard/78907.html), the plain-language standard, asks that readers get what they need, can find it, can understand it and can act on it.

Docs split into pages this way also need a test that fails any relative link whose file or heading is gone, because pages that link across each other break silently when a heading is renamed.

**Restyle an existing file in a change of its own.** `README.md` and `skills/kindle-highlights/SKILL.md` predate these rules and still carry em dashes and the second person. An edit to one line follows the rules for that line and leaves the rest of the file alone, since a restyle swept into an unrelated change hides the change it rode in with.

**Link every issue and pull request number (owner directive, 2026-09-26).** In a chat reply, a message to another session, or a Markdown file in this repository, each number is a Markdown link: `[#NN](https://github.com/l3a0/claude-plugins/issues/NN)` for an issue and `[PR #NN](https://github.com/l3a0/claude-plugins/pull/NN)` for a pull request. [Issue 6](https://github.com/l3a0/claude-plugins/issues/6) and [PR #13](https://github.com/l3a0/claude-plugins/pull/13) are written that way. A number written out in prose, like "issue 6", takes the same link around the words. Link every mention, not only the first, including numbers inside lists, tables and summaries. A bare `#NN` in chat is text the owner has to copy into a browser, and GitHub renders a bare `#NN` in a repository file as plain text too. A report that links its first number and leaves the rest bare fails the same way. A number that belongs to another repository links there.

The prefix still matters. Issues and pull requests share one number space, so a bare number cannot tell the reader whether it names scope or work in review. An issue is `#NN` and a pull request is `PR #NN`.

Two places keep the bare form.

1. **GitHub's own text.** In an issue body, a comment, a pull request body or a commit message, GitHub links a bare `#NN` on its own, and a closing keyword needs the number right after it.
2. **Code and quotations.** A command, a code span, a file name or a quoted commit subject stays exactly as written, because a link inside it breaks it.

## Markdown hygiene

No CI job runs markdownlint here yet, and the repo carries no markdownlint config, so nothing enforces these rules and each change checks them by hand. markdownlint's defaults are not the standard either, because they cap lines at 80 columns, which `README.md`, each `SKILL.md`, the blog post and this file already exceed. The rules that bite most: use real headings, never a bold line as a heading (MD036). No trailing whitespace (MD009). No stacked blank lines (MD012). End the file with exactly one newline (MD047). Table delimiter rows use single-space padding, so `| --- |` and never `|---|` (MD060). Escape an "approximately" tilde in prose as `\~`, since a bare tilde can render as strikethrough on some surfaces. Code fences are exempt.

Every table has a title, on a line of its own above it, starting with `**Table:**`, because Markdown has no caption (owner directive, 2026-11-05). `tests/test_table_titles.py` holds this, so it is the one rule here that CI enforces.

After any edit, sweep. Both commands also match inside code spans and fences, so read each hit before changing it.

The first sweep already reports four lines in `skills/kindle-highlights/SKILL.md`, which predate this file. Fix those in a change of their own, per the restyle rule under `## Writing style`.

```bash
rg -n --pcre2 '(?<![\s~\\`<])~' --glob '*.md' .
rg -n '\|-{1,}\|' --glob '*.md' .
```

## Cross-surface consistency

A repo drifts when two surfaces describe the same thing and only one gets updated. The fix is to give each surface exactly one job, so nothing is stated twice. Where a fact has to appear in more than one place, the list below names every place, so an edit to one is checked against the others.

- **The list of CI checks** sits in the Status paragraph near the top of this file and the paragraph after its list, and the rule on a conflicting pull request under `## Pull requests` counts the workflows that run on push. So a workflow added, renamed or removed in `.github/workflows/`, or a change to its triggers, changes all three. No test holds them together, so the check is by hand.
- **The plugin's version** sits in `.claude-plugin/plugin.json`. The supported-versions table in [SECURITY.md](SECURITY.md) names only the major and minor version, followed by `.x`. So a patch bump changes `plugin.json` alone, the way [PR #5](https://github.com/l3a0/claude-plugins/pull/5) moved 0.2.1 to 0.2.2, and a minor bump changes both, the way [PR #13](https://github.com/l3a0/claude-plugins/pull/13) moved to 0.3.0.
- **What the plugin holds** is described in four places, each worded differently: `.claude-plugin/plugin.json`, the marketplace and plugin entries in `.claude-plugin/marketplace.json`, and the repository's About text on GitHub. Each one names the skills, so adding a skill changes all four, and [README.md](README.md)'s `## Skills` section and the numbered list of skills at the top of this file with them.
- **The run counts.** `skills/kindle-highlights/SKILL.md` carries each run's own figures where the run recorded them, and [README.md](README.md) carries totals in two sentences.
  1. The nine runs that recovered highlights: nine books, 3,591 highlights, 1,291 of them blocked by the export limit. A new run that recovers highlights moves these, and the split of the blocked count beside them.
  2. The four runs with nothing blocked, named by title: 940 highlights in all. A new run that exports every highlight in full adds its title and moves the total.

  A run that recovers none of its blocked highlights, like the sixth, adds its figures to `SKILL.md` and moves neither total.
- **Each team role's protects line and always-asks question** sit in `ROLES` in `scripts/gen_team.py` and in the table of roles in `skills/ask-team/SKILL.md`. The list of roles in [README.md](README.md)'s `### ask-team` section restates each always-asks question in its own words. `python3 scripts/gen_team.py --check` compares only the agent files with `ROLES`, so a change to a role's line checks the other two places by hand.
- **Each board seat's title, what it optimizes and its always-asks question, and the count of ten seats,** sit in `SEATS` in `scripts/gen_seats.py`, which writes the ten seat files. The Board checks workflow runs `python3 scripts/gen_seats.py --check`, which compares only those files with the generator. So a change to a seat's line, or a seat added or removed, checks these places by hand. Removing a seat also deletes its `agents/board-<seat>.md` by hand, because `--check` passes with the old file still there.
  1. The table of seats in `skills/ask-board/SKILL.md` repeats each title and question word for word, and gives what each seat optimizes, often shortened. Step 2 of the sitting in the same file names seats by short title in its typical sittings.
  2. The numbered list of seats in [README.md](README.md)'s `### ask-board` section repeats each title and restates each question in its own words.
  3. The count also sits in the prose of both files, in the docstring and `--help` text of `scripts/gen_seats.py`, in item 2 of the list of skills at the top of this file, which says eleven board agents because it counts the secretary, and in the descriptions in `.claude-plugin/plugin.json` and `.claude-plugin/marketplace.json`. The limit of twenty-two agent runs in a sitting is worked out from it, under `## A sitting, in seven steps` in `skills/ask-board/SKILL.md`. That file's `## Limits` and the README repeat it.
- **The rules the board's guard hook enforces** are described in eight places besides the code in `hooks/board_guard.py` and `hooks/board-guard.sh`, and the `matcher` in `hooks/hooks.json` that sends every tool call to them. So a change to which agents the hook checks, to which tools, folders, searches or sites it allows, or to what it leaves uncovered, is checked against all eight.
  1. The two scripts' own comments: the numbered rules in the docstring of `board_guard.py`, the comments on its lists of tools and sites, its refusal message, and the header of `board-guard.sh`.
  2. The `description` in `hooks/hooks.json`.
  3. `skills/ask-board/SKILL.md`, from the paragraph that starts "A hook enforces the file rules" through the list under "What the hook does not cover", the sentences on the hook in steps 1 and 4 of the sitting, and the marker file's item under `## Where the files live`. Its ten rules are numbered differently from the docstring's ten, so match them by what they say.
  4. [README.md](README.md)'s `### ask-board` section, from the paragraph that starts "The seats can read and search files" through the paragraph that starts "The price of seat notes".
  5. The `ask-board` item of [SECURITY.md](SECURITY.md)'s scope list.
  6. `ADVICE` and `TAIL` in `scripts/gen_seats.py`, which tell each seat what the hook refuses, and each seat's `tools` line there.
  7. The sentences that say the hook leaves the team's agents alone, in `skills/ask-team/SKILL.md`, in the README's `### ask-team` section and in the `ask-team` item of `SECURITY.md`'s scope list. `skills/ask-team/SKILL.md` also says the board's seats read only inside the session's working directory.
  8. Item 2 of the list of skills at the top of this file, which says the hook limits the board's agents to a short list of tools and folders.

  `tests/test_board_guard.sh` runs sample calls and checks which ones the hook blocks. It does not cover every rule and never reads `hooks/hooks.json`, so it can pass on a hook that allows more than it should. No test holds the eight descriptions together, so that check is by hand.
- **The faults a Mermaid diagram can pass a render check with** are listed in step 6 of `skills/clear-wall-of-text/SKILL.md` and under step 2 of `skills/ask-team/SKILL.md`, and `skills/ask-team/scripts/diagram_words.py` looks for each one. `tests/test_diagram_words.py` holds what the script finds, and no test holds the two lists together, so a fault added to one is added to the other by hand.
- **The `book-to-rules` counts.** `skills/book-to-rules/SKILL.md` carries how many books have run through the pipeline, a table of their pull requests, and the numbered checks with how many came from reviews. [README.md](README.md)'s `### book-to-rules` section states the book count and both check figures in words. A new book or a new check moves every place that states them.
- **The form of a transcribed strip**, such as `<<0066L>>`, `<cont>` and `[[EQ 0066L2]]`, is set for the agents in `skills/kindle-highlights/templates/strip-brief.md` and read by `transcriptions` and `parse` in `skills/kindle-highlights/scripts/shot_blocks.py`. The mark for a line the e-book cuts short is also read by `CUT` in `shot_check.py`. `skills/kindle-highlights/tests/test_shots.py` checks that the scripts read every form the brief shows, so a form added to the brief is added to that test.
- **The capture receiver's guards** are described in three places besides `receiver.py` itself, so a change to what the receiver accepts changes all three.
  1. The opening paragraph of this file.
  2. The scope list in [SECURITY.md](SECURITY.md).
  3. The receiver gotcha under Step 2 of `skills/kindle-highlights/SKILL.md`.
- **The form of a question for the owner** sits in step 6 of `skills/ask-team/SKILL.md` and in `skills/ask-team/templates/review-comment.md`, and `review-round.md` points at the first. `tests/test_ask_team_links.py` holds the links between them.
- **The rules on a diagram's words and on number chains** sit in three places here: `## Writing style` above, the reader lens's questions 1 and 6 in `skills/ask-team/SKILL.md`, and steps 3 and 4 of `skills/clear-wall-of-text/SKILL.md`. The owner's global file wins over all three, so a change there reaches each.
- **The rule on choosing between a Mermaid diagram and a sketch** sits in two places, and `tests/test_ask_team_links.py` holds the pointers between them.
  1. Step 3 of `skills/clear-wall-of-text/SKILL.md` states it, and its step 6 says how to check a sketch.
  2. The reader lens in `skills/ask-team/SKILL.md` points at both steps, and its question 3 also states the rule's clauses on a figure drawn to scale and on the tests that pin a sketch, so an edit to step 3 checks question 3 too. Its question 1 points at step 3 and its question 3 at step 6, and its question 6 holds a sketch's labels to the rules it sets for a diagram's words.

  The owner's global file wins over both, so a change there reaches each. This file's `## Writing style` leaves the rule out, because it governs how a design doc draws a figure, and this repository holds no design doc. The four standards above sit in `## Writing style` all the same, because the skills here apply them to other repositories' design docs, and the reader lens's question 7 points at them.
- **The four standards for a design or architecture doc** sit in three places here: `## Writing style` above, the reader lens's question 7 in `skills/ask-team/SKILL.md`, and steps 2, 3 and 7 of `skills/clear-wall-of-text/SKILL.md`. A change to one reaches the other two.
- **The checks a comment posted by hand passes, and the decision that `review_post.py cost` checks no anchor history,** each sit in more than one place, so a change to one reaches the others.
  1. The hand-post checks sit in step 6 of `skills/ask-team/SKILL.md`, in step 5's paragraph that starts "Text bound for an issue" and step 7's paragraph that starts "The script counts only comments by the session's own login" in `skills/ask-team/review-round.md`, in the `check` paragraph of `skills/ask-team/scripts/review_post.py`'s docstring, and in the `review_post.py` item of [SECURITY.md](SECURITY.md)'s scope list.
  2. The cost decision sits in the `cost` paragraph of that docstring and in step 7's paragraph on the `## Cost` comment, which starts "One pull request is the main one".

  `tests/test_review_post.py` holds what `check` refuses, and that `cost` posts with an anchor GitHub cannot compare, so a change to either changes a test too.
- **The checks on an edit that may change which issues a pull request body closes** are described in three places besides the code in `skills/ask-team/scripts/review_post.py`. So a change to what `revision`, `section` or `reword` refuses because an edit may change which issues the body closes, or to what their lines print about those issues, is checked against all three, and changes each one that states it. Round 8 of the review of [PR #125](https://github.com/l3a0/claude-plugins/pull/125) found step 8 stating the code-span check with a condition the code does not use.
  1. That script's docstring, in the `revision` and `section` paragraphs and in every paragraph from the one that starts "`reword` replaces the one passage" to the one that starts "A rerun finds the new passage".
  2. Step 8 of `skills/ask-team/review-round.md`, in the paragraph that starts "A passage that may close an issue".
  3. The `review_post.py` item of [SECURITY.md](SECURITY.md)'s scope list.

  `tests/test_review_post.py` holds what each of the three commands refuses and prints, so a change to a check changes a test too. A pull request that changes a check and describes it in its own body checks that body against the three as well.
- **The freeze of a passage that keeps drawing findings** is stated in five places. So a change to when the check runs, what a cut keeps, what the owner is asked, or what stays in review on a frozen passage is checked against all five. The review of [PR #131](https://github.com/l3a0/claude-plugins/pull/131) found the rule in these places with no entry here naming them, and its closing comment asked for one.
  1. Step 1 of `skills/ask-team/review-round.md`, from the paragraph that starts "From round 3 on, before writing the brief" through the paragraph on [l3a0/ithildin-runtime PR #270](https://github.com/l3a0/ithildin-runtime/pull/270). The same file's opening list, step 1's sentence that carries `## Out of scope` forward, and step 6's sentence that points at the check name it too.
  2. Three places under `## Out of scope` in `skills/ask-team/templates/review-brief.md`.
     1. The line for passages the owner froze.
     2. The paragraph that starts "Listing other work".
     3. The last line, which keeps those paragraphs while a passage is frozen.
  3. The `### Findings in two rounds` line of `skills/ask-team/templates/review-comment.md`.
  4. Step 1's sentence on listing other work, and step 5's sentence on a finding that waits for a freeze ruling, in `skills/ask-team/SKILL.md`.
  5. The sentence that starts "From round 3 on" in [README.md](README.md)'s `### ask-team` section.

  `tests/test_ask_team_links.py` holds the wording in each, so a change to one changes a test too.
- **The cut of a passage that drew findings in two rounds running to the plain action** is stated in six places. So a change to when the cut fires, what it keeps, what a later fix may add, or who checks it is checked against all six. [PR #134](https://github.com/l3a0/claude-plugins/pull/134) added the rule and named this entry as a follow-up.
  1. Step 5 of `skills/ask-team/review-round.md`, in the two paragraphs that start "Where one passage of the subject" and "A passage this cut has already made plain". The same step's paragraph that starts "From round 2 on, before editing" lists such a passage, and the move paragraph's sentence that starts "With no answer" names the cut.
  2. Step 1's sentence that starts "Where step 5 cut the passage to the plain action", in the same file.
  3. Step 4's paragraph that starts "Where the session weighs cutting", in the same file: its first sentence's clause on a cut to the plain action, and its sentence that starts "For a cut to the plain action".
  4. In `skills/ask-team/SKILL.md`, step 4's sentence on what `review-round.md`'s step 4 adds, and step 5's list of fixes that keep to `review-round.md`'s step 5.
  5. The `### Findings in two rounds` line of `skills/ask-team/templates/review-comment.md`.
  6. The three sentences that start "A passage that drew a must-fix or a should-fix in two rounds running" in [README.md](README.md)'s `### ask-team` section.

  `agents/team-risk-engineer.md` is not a seventh place, because the cut paragraph links to its checks rather than restating them. `tests/test_ask_team_links.py` holds the main sentences of each of the six places, so a change to one of those changes a test too.
- **The `ci_runs.py` command and what it covers** are stated in four places. So a change to its options, to how the workflow name is quoted, or to what it covers is checked against every passage below. Round 1 of the review of [PR #141](https://github.com/l3a0/claude-plugins/pull/141) found two of them quoting the workflow name differently.
  1. The whole of `skills/ask-team/scripts/ci_runs.py`.
  2. Item 4 of step 4 in `skills/ask-team/SKILL.md`.
  3. The sentence in step 1 of `skills/ask-team/review-round.md` that starts "Where the subject makes a claim about CI runs".
  4. The facts line in `skills/ask-team/templates/review-brief.md` that starts "<Where the subject makes a claim about CI runs".

  No test holds the four together, so the check is by hand.
- **What `brief_anchors.py --next` changes in a brief** is stated in three places. So a change to which lines it moves, what its options write, or which bullet `--left` reads is checked against all three. Round 1 of the review of [PR #142](https://github.com/l3a0/claude-plugins/pull/142) found the three describing the follow-up bullet differently from the code.
  1. The numbered list in the docstring of `skills/ask-team/scripts/brief_anchors.py`.
  2. The numbered list of changes in step 1 of `skills/ask-team/review-round.md`, with the paragraph after it.
  3. The anchors paragraph, the paragraph on what the round reads, the line on CI passed under `## Facts not to re-derive`, and the follow-up line under `## Out of scope`, all in `skills/ask-team/templates/review-brief.md`. The CI line joined the list with `--ci-passed` in [PR #149](https://github.com/l3a0/claude-plugins/pull/149).

  `tests/test_brief_anchors.py` holds what the script does, and no test holds the three descriptions together, so that check is by hand.
- **The five kinds of item `compaction_diff.py` compares** are stated in six places. So a change to what the script compares, or to what counts as one of the kinds, is checked against all six. The review of [PR #144](https://github.com/l3a0/claude-plugins/pull/144) asked for this entry in round 1, and the owner approved it on 2026-12-06.
  1. The numbered list of kinds in the docstring of `skills/decompose-problem/scripts/compaction_diff.py`.
  2. The list that follows "The script compares the two bodies as sets of five kinds of item" in `skills/decompose-problem/SKILL.md`.
  3. The sentence in [README.md](README.md)'s `### decompose-problem` section that names what the script checks a compacted body lost.
  4. The description in `.claude-plugin/plugin.json`.
  5. The plugin entry's description in `.claude-plugin/marketplace.json`.
  6. The `compaction_diff.py` item in [SECURITY.md](SECURITY.md)'s scope list.

  The script, `SKILL.md`, the README and `SECURITY.md` describe the fifth kind as a word that holds a digit, and the script also names it `numbers` in its docstring and its output. The two manifests call it a number, which a summary's shorter wording allows.

  The count "five" also sits outside the six passages, so a change to how many kinds there are reaches these as well.
  - The sentences in `skills/decompose-problem/SKILL.md` that start "`scripts/compaction_diff.py` in this skill checks", "The script compares the two bodies as sets of five kinds of item" and "The script reads only these".
  - The README sentence that starts "The script reads only those five kinds".
  - In the script, its docstring's first line, its docstring's sentence that starts "The script collects five kinds", the docstring of `collect`, and its `ok:` line.
  - The checks in `tests/test_compaction_diff.py` that hold the `ok:` line, whole or in part.

  `tests/test_compaction_diff.py` holds what the script compares, and no test holds the six descriptions together, so that check is by hand.
- **What each exit code of `push_body.py` means, and when a rerun may follow,** are stated in three places besides the code in `skills/decompose-problem/scripts/push_body.py`. So a change to what an exit means, to which outcome gets which code, or to when a rerun may run is checked against all three. Every round of the review of [PR #159](https://github.com/l3a0/claude-plugins/pull/159) asked for this entry, and the owner approved it on 2026-12-10.
  1. That script's docstring, in five passages.
     1. Steps 1 and 3 to 5 of its numbered list.
     2. The list that starts "It exits with one code per outcome".
     3. The paragraph that starts "After exit 4 or 6".
     4. The paragraph that starts "No body or comment text reaches a command line", which names more cases that exit 2.
     5. Item 3 of its list of what it does not do, which says the pass decides whether to run it again, and when.
  2. Rule 6 of `## Compacting` in `skills/decompose-problem/SKILL.md`, in its list of exit codes and the paragraph that starts "After exit 4 or 6". The paragraph after rule 7 says [#147](https://github.com/l3a0/claude-plugins/issues/147) tracks how long a rerun waits, so the change that settles the wait changes it too.
  3. The `push_body.py` item of [SECURITY.md](SECURITY.md)'s scope list, in the sentence that starts "In scope is", which names exits 0, 2 and 6.

  `tests/test_push_body.py` holds the code each outcome exits with and the word its line starts with, and no test holds the three descriptions together, so that check is by hand. [README.md](README.md)'s `### decompose-problem` section says what the script does and names no exit code, so a change to an exit leaves it alone.
- **The five checks `merge_check.py` runs on a merge of the base, and what each prints,** are stated in two places besides the code in `skills/ask-team/scripts/merge_check.py`. So a change to a check, to the labels `tree` gives a file git could not merge, to when the script exits 1, or to what `numbered lists` calls a `restart` or a `split` is checked against both. Round 1 of the review of [PR #176](https://github.com/l3a0/claude-plugins/pull/176) asked for this entry, and the owner approved it on 2026-12-14.
  1. That script's docstring, in three passages: its numbered list of checks, the paragraph that starts "What it does not catch", and the paragraph that starts "It exits 0", which says when the script exits 1.
  2. Item 2 of `## A round after a merge of the base` in `skills/ask-team/review-round.md`, in its numbered list of the five sections.

  `tests/test_merge_check.py` holds what each check prints, and no test holds the two descriptions together, so that check is by hand. [README.md](README.md)'s `### ask-team` section says only that a script runs the round's checks and names none of them, so a change to a check leaves it alone.
- **What `worktrees.sh` checks before a worktree or a branch is removed** is stated in four places besides the code in `skills/sync-prune-next/scripts/worktrees.sh`. So a change to a word `live=[...]` can hold, to what makes the script print one, to what it counts in `safe=`, `dirty=` or `ignored=`, to when it calls a worktree unreadable, to what `--safe` accepts, or to when it exits 0 with a path or with `--safe` is checked against all four. The owner approved this entry on 2026-12-16, for [#66](https://github.com/l3a0/claude-plugins/issues/66).
  1. That script's comments: its header, which says when it exits 0, and the comments beside its checks.
  2. `skills/sync-prune-next/SKILL.md`, in six passages.
     1. Checks 2 to 5 of the numbered list under `## 2. Remove what is finished, and only that`.
     2. `### Signs of a session the list leaves out`, whose table says what each word means. The sentence before the table counts the signs and names the other words. The paragraph that starts "**A live session can still show nothing**" says what the script misses, and the one that starts "The price is that finished worktrees stay longer" says how long each word keeps a worktree.
     3. `### What counts as safe`.
     4. `### Fetch the merged pull requests once`, whose two blocks write the files the script reads.
     5. `### The loops`, which says how the script times a worktree's `HEAD`, what `safe=` holds, and when a line reads unreadable or `unread`. Its branch loop runs the script with `--safe` for each commit, and the paragraph that starts "The loop calls the script with `--safe`" says what a line without `safe=` means.
     6. `### Remove, and report`, which chains the removal to the script's exit.
  3. The `update-build-board` and `sync-prune-next` item of [SECURITY.md](SECURITY.md)'s scope list, which names what the script reads and puts a wrong `live=[]` in scope.
  4. The first paragraph of [README.md](README.md)'s `### sync-prune-next` section. It names no word the script prints, so a new one leaves it alone.

  `tests/test_prune_loop.py` holds each word in `live=[...]` and, with a path, `safe=`, `dirty=`, `ignored=`, the unreadable line and the exit code. It holds what `--safe` prints, refuses and exits with. It also runs the branch loop, and holds each line that loop prints and which branches it lists. The test file runs neither the two blocks that write the script's files nor the removal command. No test holds the four descriptions together, so that check is by hand too.
- **The rule on `## Cost` and `## Cost total` comments** is stated in four skills, and the owner's global `~/.claude/CLAUDE.md` wins over all four. So a change to either comment's first line, to when one is posted, to what a total sums, or to who posts it is checked against each place. The owner approved this entry on 2026-12-16, for [#55](https://github.com/l3a0/claude-plugins/issues/55).
  1. `## Post it on the issue` in `skills/loop-cost/SKILL.md`, which holds the form of both comments.
  2. Moments 2 and 4 in `skills/update-build-board/SKILL.md`: a decompose loop exits, and a session hands its pull request over.
  3. `### Post the cost totals a merge left owed` in `skills/sync-prune-next/SKILL.md`, with the command that finds an owed total.
  4. Step 6 of `skills/ask-team/SKILL.md`, steps 6 and 7 of `skills/ask-team/review-round.md`, the `### Cost` section of `skills/ask-team/templates/review-comment.md`, and the `cost` paragraph of `skills/ask-team/scripts/review_post.py`'s docstring.

  [README.md](README.md)'s `### sync-prune-next` section and the `loop-cost` item of [SECURITY.md](SECURITY.md)'s scope list summarize who posts, so a change to that checks them too. `tests/test_review_post.py` holds what `review_post.py cost` posts and refuses, and no test holds the four skills together, so that check is by hand.
- **What `fast-mutation` can drive** is stated in six places. Each names pytest, a suite of plain test scripts, or another program that exits non-zero when a test fails, and most give all three. So a change to which programs the runner can run tests with is checked against all six. Round 1 of the review of [PR #163](https://github.com/l3a0/claude-plugins/pull/163) asked for this entry, and the owner approved it on 2026-12-16.
  1. `skills/fast-mutation/SKILL.md`, in its `description`, in item 3 of the numbered list under `## The runner`, in the first paragraph of `## Plain test scripts` and of `## An OpenTofu module's tests`, and in the sentence of `## Safety` that starts "The runner executes code only through pytest".
  2. The docstring of `skills/fast-mutation/scripts/mutate.py`, in the comments of its example spec, which name pytest, and in the paragraph on `"runner": "script"`.
  3. [README.md](README.md)'s `### fast-mutation` section, in the sentence that starts "It drives pytest".
  4. The description in `.claude-plugin/plugin.json`.
  5. The plugin entry's description in `.claude-plugin/marketplace.json`.
  6. The "Mutate only a copy" check in `scripts/gen_team.py`, which writes the eight role agents' files, in the two sentences that start "For a suite of plain test scripts" and "For another program".

  The `fast-mutation` item of [SECURITY.md](SECURITY.md)'s scope list names `tofu test` as an example of a command that can reach a cloud API, so a new kind of program checks that item too. `python3 scripts/gen_team.py --check` compares the agent files with the generator. `tests/test_fast_mutation.py` pins the commands and safety wording of `## An OpenTofu module's tests`, and the agents' sentence that starts "For `tofu test`". No test holds the six places together, so that check is by hand.
- **The procedure for building and scanning a branch's container image before it merges** is stated in five places besides `skills/ask-team/scan-branch-image.md`, which holds its steps. So a change to when a session runs it, to the access or secrets its workflow has, to what its pushes may start, to which branches it pushes or deletes, or to how a run is matched to the pull request's head is checked against all five. The owner approved this entry on 2026-12-16, for [#191](https://github.com/l3a0/claude-plugins/issues/191).
  1. `skills/ask-team/SKILL.md`, in the sentence of its `description` that names the file, and in item 5 of step 4's list of claims and how to check each, which holds the command that compares a run's commit with the anchor and what it must print.
  2. The last sentence of step 1's paragraph in `skills/ask-team/review-round.md` that starts "The template's sections say what else the brief holds".
  3. The facts line in `skills/ask-team/templates/review-brief.md` that starts "<Where the subject changes its container image".
  4. The sentence in [README.md](README.md)'s `### ask-team` section that starts "Beside it, `scan-branch-image.md`".
  5. The `scan-branch-image.md` item of [SECURITY.md](SECURITY.md)'s scope list.

  `tests/test_ask_team_links.py` pins the procedure's commands, its workflow template and its five checks before a push, and the compare command in `SKILL.md`. So a change to one of those changes a test too. No test holds the five places together, so that check is by hand.
- **When `book-text`'s `stitch.py` stops over the crops and their OCR text, and the recovery steps it names,** are stated in three places. So a change to what makes it stop there, to how it finds the crops, or to a recovery step is checked against all three. Four of the five rounds of the review of [PR #207](https://github.com/l3a0/claude-plugins/pull/207) raised findings in this wording, and the owner approved this entry on 2026-12-17. The `kindle-highlights` skill has a `stitch.py` of its own, which this entry does not cover.
  1. The docstring of `skills/book-text/scripts/stitch.py`, in the paragraph that starts "PAGE_DIR holds one image". It says when the script stops and names no recovery step.
  2. The messages the same script stops with, the comments beside them, and the `--crops` help text. The variable `again` holds the recovery step that two of the messages share: delete the crops and their `.tsv` files, then rerun `prep.py` and `ocr_pages.py`. The stop on a missing body crop names its own: pass `--crops`, or rerun `prep.py`.
  3. Step B5 of `skills/book-text/SKILL.md`, in the paragraph that starts "Each page block holds the body lines". It tells the reader to delete the old crops and `.tsv` files before cutting the pages into another folder, so it changes with the recovery step.

  `tests/test_book_text.py` holds each of these stops and the wording of the shared recovery step. No test holds the three places together, so that check is by hand.
- **The rule that a review round reads CI's settled result before every push, and runs no local suite,** is stated in three places. So a change to which checks a session still runs before a push, to which head's result it reads, to what it does when that result is red, or to what the round's comment records about it is checked against all three. The owner ruled "just use ci" on 2026-11-30. [PR #133](https://github.com/l3a0/claude-plugins/pull/133) wrote the rule that leaves the suite to CI, [PR #212](https://github.com/l3a0/claude-plugins/pull/212) added the read of CI's settled result before every push, and the owner asked for this entry on 2026-12-18.
  1. Item 4 of step 5 in `skills/ask-team/review-round.md`, the paragraph that starts "Run only what CI cannot see".
  2. The push step, item 4 of `## A round after a merge of the base` in the same file, which points at item 4 of step 5.
  3. The `### Checks` placeholder in `skills/ask-team/templates/review-comment.md`, which names the head whose settled CI result the session read before the push.

  No test holds the three together, so the check is by hand. `skills/ask-team/SKILL.md`, [README.md](README.md) and `skills/ask-team/templates/review-brief.md` say nothing about reading CI before a push, so a change to the rule leaves them alone. Check 1 of the test engineer's checks in `scripts/gen_team.py` tells a reviewing lens to run the suite itself where no suite job passed. That is a separate rule for a lens rather than for a push, and a change to "runs no local suite" checks it too.
- **The limits of a held-out test, and where its pass bar comes from,** are stated in `skills/held-out-test/SKILL.md`. `templates/review-limits.md` in that folder restates the limits for a review's brief, `SECURITY.md` says what is in scope, and item 5 under `## Secrets and machine paths` below says what stays out of tracked files. [README.md](README.md) points at the ruling on the bar, [l3a0/quantitative-trading #852](https://github.com/l3a0/quantitative-trading/issues/852), and `tests/test_held_out_test.py` holds the limits and the bar's paragraph word for word. So a later ruling there, or a change to a limit, changes each of these that states it.
- **The blog post** in `blog/how-to-take-back-your-kindle-highlights.md` is also published on Substack, and nothing syncs the two copies.

Before reporting a change done, sweep the prose surfaces for what the change could have invalidated, and end the response with a short **Consistency sweep** note listing what was checked, what was updated, and what is still stale. For a pure-internal refactor that changes no observable behavior, say "no prose-facing surfaces affected" so it is clear the check was considered rather than forgotten.

A mechanical consequence of an edit is part of that edit, not a separate decision. When a change leaves a generated artifact stale, regenerate it in the same change without asking.

## Secrets and machine paths

This repo is public. Tracked files never carry secrets or machine-specific paths. Sweep for leaks before any publish.

The repo holds no secrets today, and no skill needs a credential of its own. The `kindle-highlights` skill works through the user's existing Amazon session in Chrome and the Mac Kindle app's local files, and the `ask-board` skill keeps the user's finances in files on their machine. So six things stay out of tracked files.

1. **Extracted highlights, captures and run directories.** They hold copyrighted book text, and [README.md](README.md) asks that extracted notes stay private.
2. **Amazon account identifiers.** The Kindle app's annotation database sits under a folder named for the account, so a tracked file writes that segment as a wildcard, the way `skills/kindle-highlights/SKILL.md` writes `amzn1.account.*`.
3. **The board's files under `~/.config/board/`, each seat's notes under `~/.claude/agent-memory/l3a0-board-<seat>/`, and any figure from the brief.** The brief is the file that describes the user's venture and finances. Together they hold the user's finances and the seats' reasoning about the venture, so none of them goes into an issue, a pull request or a comment either. `skills/ask-board/SKILL.md` lists each file under `## Where the files live`.
4. **A `todo-to-reminders` run folder.** It holds the owner's tasks, notes and files, so its tests use made-up tasks only.
5. **A held-out test's saved run, its work folder and any price in them.** They hold a data vendor's prices, and a pull request, an issue and a comment leave them out too. The name of the store that keeps them and its account's id stay out the same way.
6. **A path that names a machine or a person.** A home-relative path such as `~/Downloads` is fine.

## Committing

**Commit, push and open the pull request without waiting.** A session that has finished the deliverable it was given commits it, pushes the branch, and opens the pull request on its own. It does not stop to ask first.

An earlier version of this rule asked for explicit approval before every commit. The cost was a session idle on finished work whenever the owner was away from the keyboard, and the approval bought nothing the pull request's own diff does not show better and later.

Three things still hold.

1. `main` requires a pull request. An active repository ruleset enforces it, and it also asks for one approving review. The owner is the only collaborator, so a merge goes through the owner's bypass. Never use that bypass to push to `main`: branch, push, and open a PR, even for a one-line docs change.
2. A commit carries only what the session actually did. Unrelated edits found on the way past are filed as their own issue, per the closing rule below, and never swept into the branch.
3. Work outside the session's own deliverable still waits for the owner. That covers this file and anything outside the repository, such as the owner's `~/.claude/` folder.

Branch before the first edit, not just before the commit. The moment a task will modify any tracked file, run `git branch --show-current` and branch if it shows `main`. Re-check before every commit, not just the first of a session, because a mid-session squash-merge deletes the branch and leaves the checkout on `main`.

## Pull requests

**Review every pull request before the owner does.** A PR the owner has not seen reviewed is not finished work. This holds whether the PR is yours or someone else's, whether it is one line or a thousand, and whether or not a review was asked for. The owner's time is the scarce thing, so a PR reaches them already checked rather than waiting to be read cold.

**Send the link as soon as the pull request exists, then review it.** Opening the pull request and starting the review are one step, and neither waits on the owner. The link is what lets them watch the review land, so holding it back leaves them blind to work that is already pushed. Post the findings on the pull request, and say plainly what the review found and what it refuted, including when it found nothing.

Review by fanning out independent lenses, then verifying each finding adversarially. Several reviewers in parallel, each with one lens and no sight of the others, produce the findings. Verifiers then try to refute each one, and only what survives is acted on. Point one lens at completeness and one at over-reach, which catch the two failures that recur:

1. Fixing the instance rather than the class, such as a false claim corrected in one file while it still stands in three more.
2. Fixing past the class, such as generalising a change into places it does not belong.

Verify by executing, not by reading. Break the code and confirm a check notices. A check that still passes on broken code does not cover what it claims to cover. Here that means a test or a fixture that fails against the changed script before the fix and passes after it, the way [PR #13](https://github.com/l3a0/claude-plugins/pull/13) reproduced a `finalize.py` bug on a fixture before fixing it.

**Watch the checks and fix what they find.** A pull request is not handed over until its checks have run and settled. Pushing is not the end of the work, because the branch that passes locally is not the branch CI builds. CI builds the merge of the branch and its base, and the base moves.

So watch the run rather than assume it. `gh pr checks <n> --watch` blocks until every check settles, and `gh pr view <n> --json statusCheckRollup` says what each one concluded. When a check fails, read its log, fix the cause, and push again, in the same session and without waiting to be asked. A red check the owner finds first is work handed over unfinished.

Three behaviours make the rule sharper than "look for a green tick". The first two were measured on pull requests in the sibling `marketlake` repo, and the third on the template this file was seeded from.

1. **A conflicting pull request gets no run at all.** A `pull_request` workflow builds the merge ref, and a branch that conflicts has none, so no run is created. [PR #414](https://github.com/l3a0/marketlake/pull/414) there showed three green CodeQL entries and no `test` run whatsoever. An absent check reads as a short rollup rather than as a failure, so count what ran instead of scanning for red. Here all four workflows also run on every push, and a push run tests the branch alone rather than its merge with `main`. So a head pushed while it conflicts still shows every job once, from its push run, and no CodeQL entry. Read `gh pr view <n> --json mergeable` before trusting the rollup. `CONFLICTING` means the head may have no `pull_request` run, and any it has was computed against an older `main`. `UNKNOWN` means GitHub has not worked it out yet, so read it again. `gh run list --commit <full sha> --event pull_request` should list at least one run per workflow, and fewer means a run is missing. A short SHA matches nothing and lists none.
2. **Green goes stale.** A run is computed against one merge ref, and a later merge to the base replaces it. [PR #433](https://github.com/l3a0/marketlake/pull/433) there read green after the branch had already conflicted underneath it. Re-read the rollup whenever the base has moved.
3. **Red goes stale the same way, and costs more.** A failure inherited from the base survives in the rollup after the base has been fixed. The template's [PR #3](https://github.com/l3a0/repo-template/pull/3) carried a red `test` check from a run computed 25 seconds before the pull request that fixed its base merged. Rebasing made it green, and a monitor reading the older snapshot reported the failure again afterwards. A red check is a claim about one merge ref at one moment, so re-read it before acting, and check whether the pull request has already merged before fixing anything.

Fix the cause rather than the symptom. A check that fails on one file usually fails on its siblings, so sweep for the class. Re-running a job changes nothing the second time unless the failure was the runner rather than the code. Where a failure comes from another branch's merge rather than from this change, say so on the pull request instead of absorbing an unrelated fix into it.

**A filed issue carries its labels.** Filing is not finished when the issue exists. An issue with no label appears in no view scoped by kind, so only a sweep for unlabelled issues finds it, and nothing brings it back on its own. The repo has no milestones today, so a label is the only grouping an issue has. A filed issue is finished when it says two things.

1. A label says what kind of work it is.
2. A dependency says what it waits on, where it waits on anything.

No automation supplies the label. The same applies to an issue a spawned session is told it may file. The instruction to file carries the instruction to triage, or the work lands where nothing will look for it.

**Close an issue only when nothing is left in it.** Before a PR closes an issue, move whatever that PR does not do into its own issue. A piece described only inside a body goes when the body closes, and nothing surfaces it again.

While a piece is outstanding, a PR writes `Part of #NN` and the closing keyword waits for the PR that leaves nothing. GitHub reads the keyword only when the number follows it immediately, so `Closes #101` closes and `Closes the second half of #101` closes nothing at all. The keyword also has to be plain text, and a code span around it defeats it the same way. Rendered, a code span and plain text differ only in font, so reading the body back does not distinguish them. `gh pr view <n> --json closingIssuesReferences` does, and an empty result on a pull request that means to close something is the signal to fix the body before merging.

An issue whose pieces have all been split has no finishing PR left, so close it by hand and name where each piece went. Do the same when two PRs are open against one issue, because merge order decides which lands last and neither body can know it. A split leaves code comments pointing at the parent for work that moved, so repoint those in the PR that splits. A comment naming a closed issue in the past tense records what happened rather than pointing anywhere, and it stays.

PR titles use a Conventional Commits prefix. The form is `type(scope): summary`. `gh pr list --state merged --json title` reports which prefixes this repo has used, rather than a list here that goes stale on the first unfamiliar one. Add a scope in parens when it sharpens the title, like `docs(CLAUDE.md)`. Drop it when none does, like a plain `docs:` for a whole-doc change.

PR bodies use Markdown section headings, not a wall of prose. Lead with `## Why`, then `## What`. Add situational sections after as the change needs them, like `## Scope`, `## Notes`, or `## Evidence`. The body's prose obeys the writing-style rules above. So clear, short sentences and no em dashes. End every body with the footer line: `🤖 Generated with [Claude Code](https://claude.com/claude-code)`.
