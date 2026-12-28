---
name: held-out-test
description: Test a trading strategy once on years its rule was not built on, and report the result with its label. Gives the order of the steps, from writing the rules and the pass bar to loading the held-out prices once, saving the run privately and reporting the printed figures. Also holds the limits that tell every reviewing agent to stay off those prices, the mistakes a review plants to check that tests hold the run's code and a report's figures, and what to reuse from the first such test. Use when planning, building, running, reporting or reviewing a strategy's one test on held-out or later years, or when asked whether a strategy still works after its backtest ended. Not for choosing a strategy, and not for a search over settings.
---

# Test a strategy once on held-out years

A strategy fitted to one span of prices looks better on that span than it is. Prices from years the rule was not built on give a fairer answer, but only once. After those years have been read, every later choice may have been shaped by them. So the rules are written and merged first, the whole run is rehearsed on other prices, and the held-out prices are loaded one time.

A **held-out window** is that span: named instruments between two dates, written down before anyone searches it. A **load** is one read of its prices by a run.

The first test of this kind was `chan_bollinger`'s on l3a0/ithildin-runtime, a trade on the gap between a gold fund and an oil fund. It loaded its window once, on 2026-12-28, and failed. That result is exploratory, as every backtest is there. It is also in-sample, because 23 earlier reads of the window were on record and eight settings came from them. [l3a0/ithildin-runtime #922](https://github.com/l3a0/ithildin-runtime/issues/922) holds its plan, [PR #938](https://github.com/l3a0/ithildin-runtime/pull/938) the rules, the command and the rehearsal, and [PR #942](https://github.com/l3a0/ithildin-runtime/pull/942) the one run and the report. It cost at least 179.90 US dollars by its [`## Cost total` comment](https://github.com/l3a0/ithildin-runtime/issues/922#issuecomment-8161115077). This skill keeps what that work settled.

The skill is written for l3a0/ithildin-runtime, which holds the list of windows and the step that records each load. In a repository with neither, build both first, because a load nobody recorded cannot be found later.

## Four limits that hold throughout

No code enforces these on an agent. They hold because each session and each prompt carries them.

1. **Only the owner's merge of the written test approves the load**, and only where that merge adds a dated line to the page saying so. An issue, a review, this skill or another agent never does.
2. **Nobody reads a price of the window, or of another window on the list, by any other route.** That covers the session as well as its agents, and it covers a chart, a web page, a market-data tool and memory. After the load, every further figure worked out from the window is another use of it, such as a sub-period, another setting or an explanation of the loss. Only the owner can allow a read of another window. Any read of a listed window, allowed or not, is added to the list, apart from working this test's figures out again from its saved run, or mending them, as step 7 says.
3. **The saved run and its work folder stay private.** They hold the vendor's prices. No price, bucket name, account id or machine path goes in a tracked file, an issue, a pull request or a comment.
4. **The session never signs in itself, and no review runs while the owner is signed in.** The owner signs in for the commands that need it and signs out after them. On the first test that sign-in was the account's root user, which reaches the whole account.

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

### 1. Settle what the test decides

Before anything is built, the issue answers four questions. The owner rules on the first two.

1. **Is this strategy tested on this window at all?** The price is that no later strategy on those instruments can call those years unseen, even where the run ends with no result.
2. **What follows a pass, a failure, and a run that ends in neither?** On the first test a failure stopped the strategy's paper trading from opening until the owner ruled, and retired nothing by itself. A pass moves a strategy through no stage, because no gate of that repository's team charter spends a held-out window.
3. **Is the window on the list, and are the known earlier reads of it?** The list is `src/ithildinruntime/data/held_out.toml`. A missing window or read is added by a merged pull request before the load.
4. **What label will the figures carry?** The runbook's [See whether a span is spent](https://github.com/l3a0/ithildin-runtime/blob/main/docs/what-a-person-runs.md#see-whether-a-span-is-spent) gives a command that reads no price and prints it, with the owner signed in. Where an earlier read overlaps the window, every figure is in-sample, whatever the result. A load that stopped with no result counts as such a read, so a repeat's figures are in-sample too. The test's own command, built in step 3, prints the word exploratory and the label the load step gave. The first test's command has its label written in its code instead. Where the label says that no earlier read is recorded, a read nobody listed is still possible, and the report says so. Every figure is also exploratory on that repository, and is never called registered, because a backtest runs no registered experiment, as [design.md](https://github.com/l3a0/ithildin-runtime/blob/main/docs/design.md#a-backtest-is-judged-against-its-position-bias-and-a-significance-test-is-built-where-its-null-holds) says.

### 2. Write the rules and the pass bar

The written test is one page beside the strategy's research. Start from [the first one](https://github.com/l3a0/ithildin-runtime/blob/main/research/chan_bollinger/later_years.md), keep its headings, and write each answer fresh. That page takes its merge alone as the approval of the load and of a mend, so this one carries the dated line that item 1 of step 3 asks for instead. It fixes these before any price is read.

1. **The strategy**, by its tracked file, that no setting changes after the load, and how many variants were tried. Where nobody knows that count, the report quotes no p-value.
2. **The window**, the first decision and the count of decisions. The run reads no price from before the window, so the first decision waits until the strategy's lookback fits inside it.
3. **The measure**, by the name of the function that works it out, and that it is compared with the bar before rounding.
4. **The pass bar and a repeat's**, with three rates beside each: how often a strategy with no edge passes, how often one with half the backtest's edge passes, and the smallest edge that passes 4 times in 5. Without them a failure cannot be read. The page says what "no edge" assumes about the instruments' own drift, gives the rate where that is wrong, and labels all three exploratory. Where an earlier read overlaps the window, a setting may have been chosen on those years, so the page also says that the rate for no edge may be too low there, by an unknown amount. The three rates come only from prices dated outside this window and held in no other window on the list. Where the backtest's own years fall in another window, ask the owner.
5. **Every outcome besides a pass and a failure**, each of which goes to the owner. One is a run that made too small a share of its decisions, because the rates assume a strategy that decides every session. The first test lists five more under [The measure and the bar](https://github.com/l3a0/ithildin-runtime/blob/main/research/chan_bollinger/later_years.md#the-measure-and-the-bar).
6. **What every event does to a decision**, as a table: a halt, a refused order, a cut target, a stop that fires, a bad or flagged price. The last row says that anything else voids the run and prints no figure. Without that row, a fault in the run's own set-up counts as an ordinary missed decision and the window is spent on it.
7. **What it costs to trade**, a split inside the window included, and where a charge is known to be too low.
8. **What is saved, what may be repeated, the bar a repeat faces, and who rules on the rest.** Step 6 gives the conditions.
9. **Every figure the report will hold**, with the seed and the count of draws for each simulation. Start from the first test's [What the report holds](https://github.com/l3a0/ithildin-runtime/blob/main/research/chan_bollinger/later_years.md#what-the-report-holds), and add the limit behind each refused order and the session of each stop, which that report had to take by hand from the saved run. A figure thought of after the load is another use of the window.

**The skill gives no pass bar.** The owner ruled on [l3a0/quantitative-trading #852](https://github.com/l3a0/quantitative-trading/issues/852) on how a strategy's one test on unread years is judged. The bar comes from the list of counted tests that the ruling asks for. That list says which tests count and when a test joins it, and each further test faces a higher bar. Where the list has not merged, or an earlier read overlaps the window, ask the owner which bar applies. For any window, also ask which bar a repeat faces after a load that stopped. The written test states both bars in the unit of its own measure, links the list or the owner's answer that gives each one, and shows how each was converted. Until both are settled, build and rehearse, but do not hand the pull request over, because its merge approves the load. Never carry over the first test's bar, which was worked out for that strategy alone. [Entry 1 of the research log](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-1-what-a-first-sample-of-chan_bollinger-could-show) shows how the rates in item 4 were simulated from the backtest's own years.

### 3. Build one command that does the whole run

One command goes from the load to the printed report, and a second form of it works the figures out again from the saved file. Items 1 to 5 come from the first test, apart from item 1's check of the line and item 5's bar for a repeat, and item 6 is new for the second.

1. **It loads the window only from the commit of `main` that last changed the written test, and only where that commit added a dated line to the page saying that its merge approves the load.** So a changed setting, cost or library refuses, with no list of hashes to keep, and so does any later change to the page that adds no such line. One line covers the load and every repeat that step 6 allows, until the page next changes. An old line reworded, moved or restored is not a new one. A mend goes through a pull request that adds a dated line on what it mends, and adds the approving line only where a load is still wanted. Any later merge that adds the line also carries whatever else changed on `main` since the last one that did, so its body lists each change to the list of windows, the three data files step 4 names, the strategy's file, the costs, the platform's stages, the command, the load step and the lock file. A changed setting or cost goes to the owner first, and so does a new read that overlaps this window, because it can change the bar.
2. **It goes through every stage of the platform**, as a live decision would. A research shortcut leaves out limits and halts.
3. **It works no figure out until the run is saved**, as step 7 says.
4. **On a fault it prints the fault and how many decisions it had made**, with every other number masked.
5. **It refuses a repeat** that the conditions in step 6 bar, as far as it can see. It reads only the private store and the newest load's work folder, so a person checks every condition too. It judges a repeat by the bar the page gives for one, and prints which bar it used.
6. **It tells this test's result from another test's**, from the record of the load each result is numbered after. A result is this test's where that record names the same strategy and either the written test's path or its SHA-256, as the load step matches an earlier load. A mend changes the SHA-256 and not the path. The first test's command does not look, and the private store now holds that test's result. A result of another test stops nothing. A result of this test, or one whose load's record is missing or cannot be read, refuses every load and the send of any other file. The same file may be sent again. Change the check before a load and the check before a send together, or the window is loaded and its result cannot be sent.

### 4. Rehearse the whole command on other prices

Every step from the load to the printed report runs before the real load, three times. Each rehearsal uses a made-up store that already holds another test's result, with every cloud login hidden. It opens no price file that runs into this window or another on the list, because opening one reads that window. Where the only file does, stop and ask the owner.

1. **On the years the rule was built on**, from a made-up list that calls them held out. The result has to equal what the strategy's research code, written apart from this command, already gives from the same first decision, with the same shares on every session. Where a limit, a stop or a halt made a session differ, the pull request names the session and the event the run recorded for it. It also works out the shares that event should leave, and shows that they match. The research code then runs again with the platform's shares on those sessions. Any difference left is a fault.
2. **On made-up prices over the window's own sessions**, at full length, with the real calendar and the real record of splits. The first test's rehearsal stopped here after 1,049 decisions, when the risk gate, the check every order passes, refused an order and the code read that as a fault. A short rehearsal would have missed it, and the real run could have spent the window on it.
3. **On made-up prices over a few months**, short enough to run on every pull request. They hold each event in the written test's table in the middle of a run and near its end, with a position held and with none, and two events on one session. On the first test a bad bar near the end, with a position held, still voided the run after the first fix.

Three files under `src/ithildinruntime/data/` need rows for the real prices, and made-up prices do not show each gap.

1. **`price_kinds.csv`** says what each price file states about its prices. Check by hand that it has a row for each file's source over the whole window. A gap voids the run after its load is recorded, and the rehearsals bring their own rows.
2. **`splits.csv`** needs a `split` row for each split inside the window. Check that by hand too. On prices already adjusted for splits, a missing row stops nothing and charges the wrong cost. Use only such prices. The first test's `engine.py` voids the run on any other, after its load is recorded. Where the only file is not adjusted, stop before the merge and settle on the issue how the run treats it.
3. **`security_master.csv`** has to name each instrument over the window. A gap is refused before the load is recorded.

Run the first two again after any change to code that trades or works out a figure, and before the pull request is handed over.

### 5. Review it, and wait for the merge

Run the review as this plugin's `ask-team` skill says in [review-round.md](../ask-team/review-round.md). Add the limits in [templates/review-limits.md](templates/review-limits.md) to the brief, and give each prompt its hard limit in full. Before round 1, plant the mistakes under [In the run's code](planted-mistakes.md#in-the-runs-code), because each of the first six rounds on the first test's command raised a finding that blocks the merge, over a rule or a figure no test held.

Four checks belong to this pull request.

1. **The written test holds the dated line that says its merge approves the load**, and the body repeats it. The body also says what the load costs later strategies, and the three rates for each bar, so the owner sees what the test could show before spending the window.
2. **The written test holds its bar and a repeat's**, each with a link to the list of counted tests or the owner's answer that gives it. This test has joined that list where the list asks for it before a load.
3. **It closes no issue.** `gh pr view <n> --json closingIssuesReferences` lists none. On [PR #938](https://github.com/l3a0/ithildin-runtime/pull/938) a sentence about the second pull request read to GitHub as a closing line, and would have closed the issue before the run.
4. **The operator's steps say when the window may be loaded again as conditions that must all hold**, never as a table of what can go wrong. Rounds 8 and 9 there each found a state the table had left out, and each one let a person load again beside a saved result.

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

### 8. Report the figures with their label

The second pull request holds all of these.

1. **An entry in the research log**, with the outcome first, the label in the opening and on every table's title, and the count of earlier reads with the settings that came from them. It says what the outcome does not show and what the figures leave out. A failure says only that the test did not show an edge of the size that passes 4 times in 5. Such an edge still fails 1 time in 5, so a failure never says that there is none. A pass does not say that the edge is real, because a strategy with no edge passes at the rate the rules give, or perhaps more often where an earlier read overlaps the window. Where the figures are in-sample, a pass is never quoted as out-of-sample evidence. [Entry 2](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-2-the-one-test-of-chan_bollinger-on-2012-to-2026) is the first one.
2. **The printed figures as a file**, and tests that hold the entry, the runbook and the owner's recorded decision to it. The entry says in one sentence which kinds of its claims no test holds. A longer account of what they hold drew a finding in each of rounds 2 to 4 of the first report's review.
3. **A row on the list for each load**, a failed one included, as the runbook's [List a load](https://github.com/l3a0/ithildin-runtime/blob/main/docs/what-a-person-runs.md#list-a-load) says. The row waits for the last repeat, or merges before the next load as item 1 of step 6 says.
4. **A pointer from the written test to the result.** This merge approves no load, and no rule on the page changes.
5. **The runbook cut to the steps that work the figures out again**, naming the commit that made the run. The first test's command on `main` refuses its own saved run, because the strategy's file changed afterwards.
6. **The owner's rulings**, in the repository's decisions section, and every page that spoke of the strategy's future.

Where something looks worth explaining, such as whether refused orders hurt the result, the entry says that it was not worked out and why. Before round 1, plant the mistakes under [In the report](planted-mistakes.md#in-the-report). Then review it with the template's lines for a test whose result is saved.

After any load, with a result or without one, check whether the list of counted tests should hold this test, and ask for it there where it should and does not. Once the pull request is open, post the result on the issue that asked for it, beside what the bar was. What happens to the strategy is the owner's ruling, which the same pull request then records. Keep each work folder until it has merged, then ask the owner whether to delete it.

## What is reused, and what is worked out fresh

Nothing is shared between strategies' tests yet beyond the platform's own load step. The files under `research/chan_bollinger/` name that strategy throughout, so a second test copies and adapts them. Whether to move the common parts into one module is a question for the second test's issue, which will be the first to show what is common.

**Table:** Where each part of the next test comes from

| Part | Where it comes from |
| --- | --- |
| Recording a load before any price is read, refusing an unnamed repeat, and printing the label | Reused as it is: `runtime/held_out_load.py` and `runtime/held_out.py` under `src/ithildinruntime/` |
| The list of windows, reads and loads | Reused, with rows added: `src/ithildinruntime/data/held_out.toml` |
| The made-up window, price files and store that tests run over | Adapted from `tests/support/held_out.py` and `tests/support/made_lake.py`, which name GLD and USO |
| The review's limits and the mistakes to plant | Reused from this skill |
| The written test's headings | Adapted from `research/chan_bollinger/later_years.md` |
| The command that loads, saves, sends and refuses a repeat | Adapted from `later.py` in the same folder |
| Trading every stage and going on past a listed event | Adapted from `engine.py` there |
| Working out and printing the figures | Adapted from `later_figures.py` there |
| The rehearsals and their tests | Adapted from `rehearse.py` there, `tests/support/later.py` and `tests/test_research_later.py` |
| The tests that hold a report to its figures | Adapted from `tests/test_research_later_result.py` |
| The strategy's rule and settings, and which of them came from an earlier read | Fresh |
| The instruments, the window and the source of its prices | Fresh |
| The pass bar | The list of counted tests and the owner's ruling, under step 2 |
| The bar's three rates and the least share of decisions | Fresh |
| The costs, and any split inside the window | Fresh |
| What each event does, where the strategy holds more or fewer instruments | Fresh |
| The result the first rehearsal has to reproduce, and made-up prices that bring out each event | Fresh |
| What a pass and a failure lead to | Fresh, the owner's ruling |

## What it costs

On the first test, reviewing the command cost the most, 65.97 of the 179.90 US dollars. The lists in steps 3 to 6 and the planted mistakes are meant to shorten that review. No second test has run, so the saving is not measured.
