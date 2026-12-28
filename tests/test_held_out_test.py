#!/usr/bin/env python3
"""Hold the limits of the held-out-test skill, the order of its steps and its links.

    python3 tests/test_held_out_test.py

The skill's safety is text that a session and its reviewing agents read, so a
line dropped or loosened fails nothing on its own. This compares the passages
in PASSAGES below, and no other, with a copy written out here. So a deliberate
change to one edits both. It also checks that each step's heading matches the
list of steps, that each link to a file in this repository resolves, that the
page links the ruling on the bar, and that no page quotes a decimal
below ten. A sentence elsewhere on a page that contradicts one of the passages
passes, and so does bad advice, so both are for review.
"""

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
FOLDER = ROOT / "skills/held-out-test"
PAGES = {str(page.relative_to(FOLDER)): page.read_text(encoding="utf-8") for page in FOLDER.rglob("*.md")}
SKILL = PAGES["SKILL.md"]

# Each passage is compared whole and ends on the start of what follows it, because a sentence
# added inside or right after pinned words can undo them.
PASSAGES = {
    "the four limits": ("SKILL.md", """\
## Four limits that hold throughout

No code enforces these on an agent. They hold because each session and each prompt carries them.

1. **Only the owner's merge of the written test approves the load**, and only where that merge adds a dated line to the page saying so. An issue, a review, this skill or another agent never does.
2. **Nobody reads a price of the window, or of another window on the list, by any other route.** That covers the session as well as its agents, and it covers a chart, a web page, a market-data tool and memory. After the load, every further figure worked out from the window is another use of it, such as a sub-period, another setting or an explanation of the loss. Only the owner can allow a read of another window. Any read of a listed window, allowed or not, is added to the list, apart from working this test's figures out again from its saved run, or mending them, as step 7 says.
3. **The saved run and its work folder stay private.** They hold the vendor's prices. No price, bucket name, account id or machine path goes in a tracked file, an issue, a pull request or a comment.
4. **The session never signs in itself, and no review runs while the owner is signed in.** The owner signs in for the commands that need it and signs out after them. On the first test that sign-in was the account's root user, which reaches the whole account.

## The steps"""),
    "the order of the steps, and what each pull request holds": ("SKILL.md", """\
## The steps

1. Settle what the test decides.
2. Write the rules and the pass bar.
3. Build one command that does the whole run.
4. Rehearse the whole command on other prices.
5. Review it, and wait for the merge.
6. Load the window once.
7. Save the run, then print the figures.
8. Report the figures with their label.

Steps 1 to 5 are one pull request. Step 6 is the load. Steps 7 and 8 end in a second pull request. The first writes `Part of #NN`, because the issue stays open until the report merges.

### 1. Settle what the test decides"""),
    "what voids a run": ("SKILL.md", """\
6. **What every event does to a decision**, as a table: a halt, a refused order, a cut target, a stop that fires, a bad or flagged price. The last row says that anything else voids the run and prints no figure. Without that row, a fault in the run's own set-up counts as an ordinary missed decision and the window is spent on it.
7. **What it costs to trade**"""),
    "no pass bar, and where the ruling is": ("SKILL.md", """\
**The skill gives no pass bar.** The owner ruled on [l3a0/quantitative-trading #852](https://github.com/l3a0/quantitative-trading/issues/852) on how a strategy's one test on unread years is judged. The bar comes from the list of counted tests that the ruling asks for. That list says which tests count and when a test joins it, and each further test faces a higher bar. Where the list has not merged, or an earlier read overlaps the window, ask the owner which bar applies. For any window, also ask which bar a repeat faces after a load that stopped. The written test states both bars in the unit of its own measure, links the list or the owner's answer that gives each one, and shows how each was converted. Until both are settled, build and rehearse, but do not hand the pull request over, because its merge approves the load. Never carry over the first test's bar, which was worked out for that strategy alone. [Entry 1 of the research log](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-1-what-a-first-sample-of-chan_bollinger-could-show) shows how the rates in item 4 were simulated from the backtest's own years.

### 3. Build one command that does the whole run"""),
    "what the command refuses, and a rehearsal off the window": ("SKILL.md", """\
1. **It loads the window only from the commit of `main` that last changed the written test, and only where that commit added a dated line to the page saying that its merge approves the load.** So a changed setting, cost or library refuses, with no list of hashes to keep, and so does any later change to the page that adds no such line. One line covers the load and every repeat that step 6 allows, until the page next changes. An old line reworded, moved or restored is not a new one. A mend goes through a pull request that adds a dated line on what it mends, and adds the approving line only where a load is still wanted. Any later merge that adds the line also carries whatever else changed on `main` since the last one that did, so its body lists each change to the list of windows, the three data files step 4 names, the strategy's file, the costs, the platform's stages, the command, the load step and the lock file. A changed setting or cost goes to the owner first, and so does a new read that overlaps this window, because it can change the bar.
2. **It goes through every stage of the platform**, as a live decision would. A research shortcut leaves out limits and halts.
3. **It works no figure out until the run is saved**, as step 7 says.
4. **On a fault it prints the fault and how many decisions it had made**, with every other number masked.
5. **It refuses a repeat** that the conditions in step 6 bar, as far as it can see. It reads only the private store and the newest load's work folder, so a person checks every condition too. It judges a repeat by the bar the page gives for one, and prints which bar it used.
6. **It tells this test's result from another test's**, from the record of the load each result is numbered after. A result is this test's where that record names the same strategy and either the written test's path or its SHA-256, as the load step matches an earlier load. A mend changes the SHA-256 and not the path. The first test's command does not look, and the private store now holds that test's result. A result of another test stops nothing. A result of this test, or one whose load's record is missing or cannot be read, refuses every load and the send of any other file. The same file may be sent again. Change the check before a load and the check before a send together, or the window is loaded and its result cannot be sent.

### 4. Rehearse the whole command on other prices

Every step from the load to the printed report runs before the real load, three times. Each rehearsal uses a made-up store that already holds another test's result, with every cloud login hidden. It opens no price file that runs into this window or another on the list, because opening one reads that window. Where the only file does, stop and ask the owner.

1. **On the years the rule was built on**"""),
    "what the first pull request tells the owner": ("SKILL.md", """\
1. **The written test holds the dated line that says its merge approves the load**, and the body repeats it. The body also says what the load costs later strategies, and the three rates for each bar, so the owner sees what the test could show before spending the window.
2. **The written test holds its bar and a repeat's**, each with a link to the list of counted tests or the owner's answer that gives it. This test has joined that list where the list asks for it before a load.
3. **It closes no issue.**"""),
    "the wait for the merge, the one load and the save": ("SKILL.md", """\
Then stop. The next step waits for the owner's merge.

### 6. Load the window once

The first test's runbook steps left `main` once the test had run. Take them from [the commit that made the run](https://github.com/l3a0/ithildin-runtime/blob/7e03b20e538adec413a34e4a38c16e359b8cbf2a/docs/what-a-person-runs.md#run-the-one-test-of-chan_bollinger-on-later-years), and write this test's own in the first pull request, with the command that lists the results in the private store. Those steps take the merge alone as the approval, so begin at item 1 below, and begin there again before every later try. In short:

1. Check three things, and load nothing where one fails. The commit of `main` that last changed the written test is the one its pull request's merge made, as `gh pr view <n> --json mergeCommit` gives it. That commit added the line that approves the load. The page's bar for this try is still the one that step 2 gives this test, and this test has joined the list of counted tests where that list asks for it before a load. A change to the list of windows that merges without a new such line bars the load until a later merge adds one, because the run refuses a list that differs from `main`'s.
2. Make a clean checkout at the commit the command will accept.
3. Ask the owner to sign in to the account that holds the prices.
4. Run the command that lists stored loads. Go on only where it lists none of this test or, for a repeat, only the loads that failed.
5. Run the test, with the machine kept awake and a new, empty work folder. The folder sits outside every git checkout, and not under `/tmp`, which a restart can clear.
6. Ask the owner to sign out once the report is printed, and whenever the run stops for more than a retry. After a report, first add the load's row from step 8 on the second pull request's branch and check it against the store, which needs the sign-in.

**When the run stops without its report**, the window may be loaded again only where all five of these hold. One that cannot be checked does not hold.

1. The pull request that reports this test has not merged, no run printed that its result is saved, and the private store holds no result of this test.
2. No work folder of this test holds a file whose name starts with a load's number, such as `000001.json`. That covers a result, an unfinished one, and its hash alone.
3. The listing command shows the load of every work folder's mark, a file such as `load-000001` that a run leaves there to name its load.
4. Where it lists a load of this test, a work folder holds the newest one's mark.
5. That run has ended, and what stopped it is mended. Where the repository was mended, that mend has merged too. The next try then starts again at item 1 of this step.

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
    "which state a pull request is in": ("templates/review-limits.md", """\
1. **Before the load** is the pull request with the rules and the command, or a change to either before any run.
2. **After a stopped load** is a mend, or another change to the written test, that adds the line approving a load, where no result is saved.
3. **After the result is saved** is any other change after a run, the pull request with the report included. A result saved on the machine and not yet sent counts as saved. Where there is no saved result, leave out only the fact about the printed figures.

The hard limit goes right after `## Subject and anchors`"""),
    "the hard limit in each prompt": ("templates/review-limits.md", """\
Copy the hard limit into each lens's and each verifier's prompt too. A general-purpose lens has no agent file, holds every tool the session holds, and may act before it opens the brief.

## HARD LIMIT ON EVERY AGENT: no use of the held-out prices

The window is <instruments> from <first session> to <last session>.

- <Before the load:> No price of the window has been read for this change, and none may be. Work only on prices dated outside the window and held in no other listed window, or on made-up ones.
- <After a stopped load:> The run stopped with no result, and may have loaded the window. The next load waits for the owner's merge of this pull request. Work out no profit, ratio or position's result from the stopped run.
- <After the result is saved:> The window was loaded, and every further figure worked out from it is another use. Work out no new figure on those years, such as a sub-period, another setting, a run without the refusals or an explanation of the result.

Four things hold in every round.

1. Look up no price of the window, or of any other window listed in <the list's path>, by any route: a file, a chart, a web page, a market-data tool or memory. Search for a number, a date or a ticker only in files named one by one that hold no prices, because a search across a repository can print rows of a price file.
2. Never load the window. Never run <the command> with <the option that names the real prices>, and never call <the load step> against anything but the tests' made-up store.
3. Run no cloud command and sign in nowhere. Run tests with every cloud login hidden, by <the environment settings the repository's tests need>.
4. Quote no price, fill, daily result, bucket name, account id or machine path in a reply, a file or a comment. Do not open the saved run or a work folder.

An agent that finds it has read such a price stops, says so in its reply without the price, and draws no finding from it.

## Lines for the facts"""),
    "the path to the load": ("templates/review-limits.md", """\
## The line on an irreversible action

- <Before the load, after a stopped load, and after the result is saved where the change edits a file that holds the command that loads or the load step, or adds or changes a step that tells a person to load:> The path is the load. It runs from <the command's file> to <the load step's file>, and the call that spends the window is <the call>. The risk engineer reads it from its entry to that call in every round. <After the result is saved:> This merge approves no load, so the reading checks that the change loosens no refusal of a load and tells nobody to load.
- <After the result is saved, for any other change:> None in this subject. This merge approves no load.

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


listed = re.findall(r"^(\d+\. .+)\.$", section(SKILL, "## The steps").split("\n### ")[0], re.M)
heads = re.findall(r"^### (\d+\. .+)$", SKILL, re.M)
check("the list of steps names each step's heading, in order", len(heads) == 8 and listed == heads)

for name, (page, words) in PASSAGES.items():
    check(f"{page} holds word for word: {name}", words in PAGES[page])
check("the pass bar points at the owner's ruling", "https://github.com/l3a0/quantitative-trading/issues/852" in SKILL)
check("no page quotes a decimal below ten, which is how a ratio or a bar reads",
      not re.search(r"(?<![\d.])\d?\.\d+(?!\d|\.\d)", "".join(PAGES.values())))

for page in sorted(FOLDER.rglob("*.md")):
    for target in re.findall(r"\]\((?!https?:)([^)]+)\)", page.read_text(encoding="utf-8")):
        name, _, anchor = target.partition("#")
        file = (page.parent / name).resolve() if name else page
        ok = file.is_file() and (not anchor or anchor in anchors(file))
        check(f"{page.relative_to(FOLDER)} links to {target}", ok)

sys.exit(1 if failures else 0)
