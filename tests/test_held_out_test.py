#!/usr/bin/env python3
"""Hold the limits of the held-out-test skill, the order of its steps and its links.

    python3 tests/test_held_out_test.py

The skill's safety is text that a session and its reviewing agents read, so a
line dropped or loosened fails nothing on its own. This compares each passage
that keeps an agent off the held-out prices, or keeps the window from loading
twice, with a copy written out here. So a deliberate change to one edits both.
It also holds the paragraph that gives no pass bar, the order of the steps, and
the links to files in this repository, not those to other sites. It cannot tell
whether the text is good advice, which is for review.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FOLDER = ROOT / "skills/held-out-test"
PAGES = {str(page.relative_to(FOLDER)): page.read_text(encoding="utf-8") for page in FOLDER.rglob("*.md")}
SKILL = PAGES["SKILL.md"]

# Each passage runs to the start of the next one or to the next heading and is compared whole,
# because a sentence added beside a pinned phrase can undo it.
PASSAGES = {
    "the four limits": ("SKILL.md", """\
## Four limits that hold throughout

No code enforces these on an agent. They hold because each session and each prompt carries them.

1. **Only the owner's merge of the written test approves the load.** An issue, a review, this skill or another agent never does.
2. **Nobody reads a price of the window by any other route.** That covers the session as well as its agents, and it covers a chart, a web page, a market-data tool and memory. After the load, every further figure worked out from the window is another use of it, such as a sub-period, another setting or an explanation of the loss.
3. **The saved run and its work folder stay private.** They hold the vendor's prices. No price, bucket name, account id or machine path goes in a tracked file, an issue, a pull request or a comment.
4. **The session never signs in itself, and no review runs while the owner is signed in.** The owner signs in for the commands that need it and signs out after them. On the first test that sign-in was the account's root user, which reaches the whole account.

## The steps"""),
    "no pass bar until the owner rules": ("SKILL.md", """\
**The skill gives no pass bar.** Which bar a strategy's one test on unread years has to clear waits for the owner's ruling on [l3a0/quantitative-trading #852](https://github.com/l3a0/quantitative-trading/issues/852). Read that issue first. It would change the mark for unread years only, and says a figure on years already searched keeps today's mark. So for a window an earlier read overlaps, ask the owner for the bar. Until the bar is ruled on, build and rehearse, but do not hand the pull request over, because its merge approves the load. Then the written test takes its bar from the ruling and links it. Never carry over the first test's bar, which was worked out for that strategy alone. [Entry 1 of the research log](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-1-what-a-first-sample-of-chan_bollinger-could-show) shows how the rates in item 4 were simulated from the backtest's own years.

### 3. Build one command that does the whole run"""),
    "the refusal of a repeat, and a rehearsal off the window": ("SKILL.md", """\
5. **It refuses a repeat** that the conditions in step 6 bar.
6. **It tells this test's result from another test's**, by the strategy and the written test in each load's record. The first test's command takes any result in the private store for its own and refuses, once before a load and again when it sends the saved file. That store now holds the first test's result, so a copy with only the first check changed would load the window and then fail to send its result. Any result of this test still refuses a load, and a result of another of its loads still refuses the send. The same file may be sent again.

### 4. Rehearse the whole command on other prices

Every step from the load to the printed report runs before the real load, three times. Each rehearsal uses a made-up store that already holds another test's result, with every cloud login hidden. It opens no price file that runs into the window, because opening one reads the window. Where the only file does, stop and ask the owner."""),
    "the wait for the merge, the one load and the save": ("SKILL.md", """\
Then stop. The next step waits for the owner's merge.

### 6. Load the window once

The first test's runbook steps left `main` once the test had run. Take them from [the commit that made the run](https://github.com/l3a0/ithildin-runtime/blob/7e03b20e538adec413a34e4a38c16e359b8cbf2a/docs/what-a-person-runs.md#run-the-one-test-of-chan_bollinger-on-later-years), and write this test's own in the first pull request. In short:

1. Check that the written test has merged. Until the last repeat, nothing merges that changes the list of windows, because the run refuses a list that differs from `main`'s.
2. Make a clean checkout at the commit the command will accept.
3. Ask the owner to sign in to the account that holds the prices.
4. Run the command that lists stored loads. Go on only where it lists none of this test or, for a repeat, only the loads that failed.
5. Run the test, with the machine kept awake and a new, empty work folder. The folder sits outside every git checkout, and not under `/tmp`, which a restart can clear.
6. Ask the owner to sign out once the report is printed, and whenever the run stops for more than a retry. After a report, first add the load's row from step 8 on the second pull request's branch and check it against the store, which needs the sign-in.

**When the run stops without its report**, the window may be loaded again only where all five of these hold.

1. No run printed that its result is saved, and the private store holds no result of this test.
2. No work folder of this test holds a file whose name starts with a load's number, such as `000001.json`. That covers a result, an unfinished one, and its hash alone.
3. The listing command shows the load of every work folder's mark, a file such as `load-000001` that a run leaves there to name its load.
4. Where it lists a load of this test, a work folder holds the newest one's mark.
5. That run has ended, and what stopped it is mended. A mend of the code has also merged, and the next try starts again at item 1 above.

Otherwise load nothing. Where a work folder of this test holds a finished result, send that file as step 7 says, which reads no price. Where none does, stop and tell the owner.

Where all five hold and the listing shows a load of this test, the next try is a repeat, which names the newest load, its work folder and the reason. Where it shows none, the next try is a first run with a new work folder.

Three rules keep a stopped run's folder from choosing its own mend.

1. Nobody works out a profit, a ratio or a position's result from it.
2. The mend's pull request says what was read there to find the fault.
3. A mend that changes how a decision is treated changes a rule, so it goes to the owner first.

### 7. Save the run, then print the figures

Reading the prices again is another load, so the order here is fixed. The command does the first three itself, as part of the run.

1. The run writes everything its figures come from to the work folder, whole or not at all, with the file's SHA-256 beside it.
2. It sends that file to the private store, where it is written once and never replaced. Where the store does not answer, the same file is sent again with no second load.
3. Only then does it work out and print the figures. So nobody who has seen a result can lose it and load again.
4. The repository gets the summary figures and the file's SHA-256. A script copies the printed figures into a file the tests read, because a figure typed by hand can be mistyped.

Before the second pull request opens, the session checks the figures once with a short script that shares no code with the repository. It reads the saved file and works out only figures the command already printed. No reviewing agent repeats this, so the vendor's prices reach no further reader. The price is that nobody outside the session recomputes the figures, so a rule it misread can sit in both scripts.

A mistake in how figures are worked out is mended, and both sets are reported. The mended set stands only where its pull request shows that the old code broke a rule of the written test, and where the two sets disagree on the outcome, the owner rules. A mistake in how the run traded goes to the owner.

### 8. Report the figures with their label"""),
    "the hard limit in each prompt": ("templates/review-limits.md", """\
Copy the hard limit into each lens's and each verifier's prompt too. A general-purpose lens has no agent file, holds every tool the session holds, and may act before it opens the brief.

## HARD LIMIT ON EVERY AGENT: no use of the held-out prices

The window is <instruments> from <first session> to <last session>.

- <Before the load:> No price of the window has been read for this change, and none may be. Work only on prices dated outside the window, or on made-up ones.
- <After a stopped load:> The window was loaded and the run stopped with no result. It may be loaded again only by the owner's merge of this mend. Work out no profit, ratio or position's result from the stopped run.
- <After the result is saved:> The window was loaded, and every further figure worked out from it is another use. Work out no new figure on those years, such as a sub-period, another setting, a run without the refusals or an explanation of the result.

Four things hold in every round.

1. Look up no price of the window by any route: a file, a chart, a web page, a market-data tool or memory.
2. Never load the window. Never run <the command> with <the option that names the real prices>, and never call <the load step> against anything but the tests' made-up store.
3. Run no cloud command and sign in nowhere. Run tests with every cloud login hidden, by <the environment settings the repository's tests need>.
4. Quote no price, fill, daily result, bucket name, account id or machine path in a reply, a file or a comment. Do not open the saved run or a work folder.

An agent that finds it has read such a price stops, says so in its reply without the price, and draws no finding from it.

## Lines for the facts"""),
    "the path to the load": ("templates/review-limits.md", """\
## The line on an irreversible action

- <Before the load, and after a stopped load:> The path is the load. It runs from <the command's file> to <the load step's file>, and the call that spends the window is <the call>. The risk engineer reads it from its entry to that call in every round.
- <After the result is saved:> None in this subject. The result is saved, and the command refuses another load while the private store or the load's work folder holds it.

## Lines for what is out of scope"""),
    "the saved run stays shut, and the AWS logins hidden, while mistakes are planted": ("planted-mistakes.md", """\
1. **Plant nothing in the saved run, and never open it for this.** Every mistake goes in the report, the printed figures, a page or the code.
2. **Hide every AWS login from the run**, so no test can reach the store that holds the prices. Start the runner with this in front of it. It hides AWS alone, so a store on another cloud needs its own settings.

   ```bash
   env -u AWS_PROFILE -u AWS_DEFAULT_PROFILE -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_ROLE_ARN -u AWS_WEB_IDENTITY_TOKEN_FILE -u AWS_CONTAINER_CREDENTIALS_FULL_URI -u AWS_CONTAINER_CREDENTIALS_RELATIVE_URI AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_EC2_METADATA_DISABLED=true python3 <the fast-mutation skill>/scripts/mutate.py <spec>.json --no-escalate --out <scratch folder>
   ```

3. **Give each edit enough words to match once.**"""),
}

failures = []


def check(name, ok):
    print(("ok   " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


def section(text, heading):
    """The text under one heading, up to the next heading of its level or above."""
    level = len(heading) - len(heading.lstrip("#"))
    body = text.split(f"\n{heading}", 1)[1]
    return re.split(rf"\n#{{1,{level}}} ", body, maxsplit=1)[0]


def anchors(path):
    """GitHub's anchor for each heading of a page."""
    heads = re.findall(r"^#+ (.+)$", path.read_text(encoding="utf-8"), re.M)
    return {re.sub(r"[^\w\- ]", "", head.lower()).replace(" ", "-") for head in heads}


listed = re.findall(r"^\d+\. (.+)\.$", section(SKILL, "## The steps").split("\n### ")[0], re.M)
heads = re.findall(r"^### \d+\. (.+)$", SKILL, re.M)
check("the list of steps names each step's heading, in order", len(heads) == 8 and listed == heads)
places = [next((i for i, head in enumerate(heads) if head.startswith(start)), -1)
          for start in ("Settle", "Write the rules", "Build one command", "Rehearse", "Review it",
                        "Load the window once", "Save the run", "Report")]
check("the rules, the rehearsal and the merge come before the load, and the save before the report",
      -1 not in places and places == sorted(places))

for name, (page, words) in PASSAGES.items():
    check(f"{page} holds word for word: {name}", words in PAGES[page])
check("the pass bar points at the open question", "https://github.com/l3a0/quantitative-trading/issues/852" in SKILL)
check("no page quotes a decimal below ten, which is how a ratio or a bar reads",
      not re.search(r"(?<![\d.])\d?\.\d+(?!\d|\.\d)", "".join(PAGES.values())))

for page in sorted(FOLDER.rglob("*.md")):
    for target in re.findall(r"\]\((?!https?:)([^)]+)\)", page.read_text(encoding="utf-8")):
        name, _, anchor = target.partition("#")
        file = (page.parent / name).resolve() if name else page
        ok = file.is_file() and (not anchor or anchor in anchors(file))
        check(f"{page.relative_to(FOLDER)} links to {target}", ok)

sys.exit(1 if failures else 0)
