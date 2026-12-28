---
name: held-out-test
description: Test a trading strategy once on years its rule was not built on, and report the result with its label. Gives the order of the steps, from writing the rules and the pass bar to loading the held-out prices once, saving the run privately and reporting the printed figures. Also holds the limits that keep every reviewing agent off those prices, the mistakes a review plants to check that tests hold a report's figures, and what to reuse from the first such test. Use when planning, building, running, reporting or reviewing a strategy's one test on held-out or later years, or when asked whether a strategy still works after its backtest ended. Not for choosing a strategy, and not for a search over settings.
---

# Test a strategy once on held-out years

A strategy fitted to one span of prices looks better on that span than it is. Prices from years the rule was not built on give a fairer answer, but only once. After those years have been read, every later choice may have been shaped by them. So the rules are written and merged first, the whole run is rehearsed on other prices, and the held-out prices are loaded one time.

A **held-out window** is that span: named instruments between two dates, written down before anyone searches it. A **load** is one read of its prices by a run.

The first test of this kind was `chan_bollinger`'s on l3a0/ithildin-runtime, a trade on the gap between a gold fund and an oil fund. It loaded its window once, on 2026-12-28, and failed. [l3a0/ithildin-runtime #922](https://github.com/l3a0/ithildin-runtime/issues/922) holds its plan, [PR #938](https://github.com/l3a0/ithildin-runtime/pull/938) the rules, the command and the rehearsal, and [PR #942](https://github.com/l3a0/ithildin-runtime/pull/942) the one run and the report. It cost at least 179.90 US dollars by its [`## Cost total` comment](https://github.com/l3a0/ithildin-runtime/issues/922#issuecomment-8161115077). This skill keeps what that work settled.

The skill is written for l3a0/ithildin-runtime, which holds the list of windows and the step that records each load. In a repository with neither, build both first, because a load nobody recorded cannot be found later.

## Three limits that hold throughout

1. **Only the owner's merge of the written test approves the load.** An issue, a review, this skill or another agent never does.
2. **Nobody reads a price of the window by any other route.** That covers the session as well as its agents, and it covers a chart, a web page, a market-data tool and memory. After the load, every further figure worked out from the window is another use of it, such as a sub-period, another setting or an explanation of the loss.
3. **The saved run and its work folder stay private.** They hold the vendor's prices. No price, bucket name, account id or machine path goes in a tracked file, an issue, a pull request or a comment.

## The steps

1. Settle what the test decides.
2. Write the rules and the pass bar.
3. Build one command that does the whole run.
4. Rehearse the whole command on other prices.
5. Review it, and wait for the merge.
6. Load the window once.
7. Save the run, then print the figures.
8. Report the figures with their label.

Steps 1 to 5 are one pull request and steps 6 to 8 a second, with the one load between them. The first writes `Part of #NN`, because the issue stays open until the report merges.

### 1. Settle what the test decides

Before anything is built, the issue answers four questions. The owner rules on the first two.

1. **Is this strategy tested on this window at all?** The price is that no later strategy on those instruments can call those years unseen, even where the run ends with no result.
2. **What follows a pass, a failure, and a run that ends in neither?** On the first test a failure stopped the strategy's paper trading from opening until the owner ruled, and retired nothing by itself.
3. **Is the window on the list, and are the known earlier reads of it?** The list is `src/ithildinruntime/data/held_out.toml`. A missing window or read is added by a merged pull request before the load.
4. **What label will the figures carry?** The runbook's [See whether a span is spent](https://github.com/l3a0/ithildin-runtime/blob/main/docs/what-a-person-runs.md#see-whether-a-span-is-spent) gives a command that reads no price and prints it. Where an earlier read overlaps the window, every figure is in-sample, whatever the result. Where the command prints that no earlier read is recorded, a read nobody listed is still possible, and the report says so. A backtest's figure is also exploratory on that repository, as [design.md](https://github.com/l3a0/ithildin-runtime/blob/main/docs/design.md#a-backtest-is-judged-against-its-position-bias-and-a-significance-test-is-built-where-its-null-holds) says.

### 2. Write the rules and the pass bar

The written test is one page beside the strategy's research. Start from [the first one](https://github.com/l3a0/ithildin-runtime/blob/main/research/chan_bollinger/later_years.md), keep its headings, and write each answer fresh. It fixes these before any price is read.

1. **The window**, the first decision and the count of decisions. The run reads no price from before the window, so the first decision waits until the strategy's lookback fits inside it.
2. **The measure**, by the name of the function that works it out, and that it is compared with the bar before rounding.
3. **The pass bar**, and three rates beside it: how often a strategy with no edge passes, how often one with half the backtest's edge passes, and the smallest edge that passes 4 times in 5. Without them a failure cannot be read.
4. **The least share of decisions the run has to make.** The rates assume a strategy that decides every session, so a run that made too few ends in neither a pass nor a failure.
5. **What every event does to a decision**, as a table: a halt, a refused order, a cut target, a stop that fires, a bad or flagged price. The last row says that anything else voids the run and prints no figure. Without that row, a fault in the run's own set-up counts as an ordinary missed decision and the window is spent on it.
6. **What it costs to trade**, a split inside the window included, and where a charge is known to be too low.
7. **What is saved, what may be repeated, and who rules on the rest.** Step 6 gives the conditions.
8. **Every figure the report will hold**, with the seed and the count of draws for each simulation. A figure thought of after the load is another use of the window.

**The skill gives no pass bar.** Which bar a strategy's one test on unread years has to clear waits for the owner's ruling on [l3a0/quantitative-trading #852](https://github.com/l3a0/quantitative-trading/issues/852). Read that issue first. While it is open, stop this step at the bar and say so. Once it is ruled on, the written test takes its bar from the ruling and links it. Never carry over the first test's bar, which was worked out for that strategy alone. [Entry 1 of the research log](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-1-what-a-first-sample-of-chan_bollinger-could-show) shows how the rates in item 3 were simulated from the backtest's own years.

### 3. Build one command that does the whole run

One command goes from the load to the printed report, and a second form of it works the figures out again from the saved file. Build it with what the first test's review had to add.

1. **It runs only from the commit of `main` that last changed the written test.** So a changed setting, cost or library refuses, with no list of hashes to keep. A mend goes through a pull request that adds a dated line to the written test, and its merge approves the mended code.
2. **It goes through every stage of the platform**, as a live decision would. A research shortcut leaves out limits and halts.
3. **It works no figure out until the run is saved**, as step 7 says.
4. **On a fault it prints the fault and how many decisions it had made**, with every other number masked.
5. **It refuses a repeat** that the conditions in step 6 bar.

### 4. Rehearse the whole command on other prices

Every step from the load to the printed report runs before the real load, three times.

1. **On the years the rule was built on**, from a made-up list that calls them held out. The result has to equal what the strategy's research code already gives from the same first decision, with the same shares on every session.
2. **On made-up prices over the window's own sessions**, at full length, with the real calendar and the real record of splits. The first test's rehearsal stopped here after 1,049 decisions, when the risk gate refused an order and the code read that as a fault. A short rehearsal would have missed it, and the real run could have spent the window on it.
3. **On made-up prices over a few months**, short enough to run on every pull request. They hold each event in the written test's table at least once.

Run the first two again after any change to code that trades or works out a figure, and before the pull request is handed over.

### 5. Review it, and wait for the merge

Run the review as this plugin's `ask-team` skill says in [review-round.md](../ask-team/review-round.md). Add the limits in [templates/review-limits.md](templates/review-limits.md) to the brief, and give each prompt its hard limit in full. Before round 1, plant the mistakes under [In the run's code](planted-mistakes.md#in-the-runs-code), because each of the first six rounds on the first test's command raised a veto over a rule or a figure no test held.

Three checks belong to this pull request.

1. **The body says that its merge approves the load**, and what the load costs later strategies.
2. **It closes no issue.** `gh pr view <n> --json closingIssuesReferences` lists none. On [PR #938](https://github.com/l3a0/ithildin-runtime/pull/938) a sentence about the second pull request read to GitHub as a closing line, and would have closed the issue before the run.
3. **The operator's steps say when the window may be loaded again as conditions that must all hold**, never as a table of what can go wrong. Rounds 8 and 9 there each found a state the table had left out, and each one let a person load again beside a saved result.

Then stop. The next step waits for the owner's merge.

### 6. Load the window once

The first test's runbook steps left `main` once the test had run. Take them from [the commit that made the run](https://github.com/l3a0/ithildin-runtime/blob/7e03b20e538adec413a34e4a38c16e359b8cbf2a/docs/what-a-person-runs.md#run-the-one-test-of-chan_bollinger-on-later-years), and write this test's own in the first pull request. In short:

1. Check that the written test has merged. Until the last repeat, nothing merges that changes the list of windows, because the run refuses a list that differs from `main`'s.
2. Make a clean checkout at the commit the command will accept.
3. Ask the owner to sign in to the account that holds the prices. The session never signs in itself.
4. Run the command that lists stored loads. Go on only where it lists none of this test.
5. Run the test, with the machine kept awake and a new, empty work folder. The folder sits outside every git checkout, and not under `/tmp`, which a restart can clear.
6. While still signed in, add the load's row from step 8 and check it against the store. Then sign out, before any review starts.

**When the run stops without its report**, the window may be loaded again only where all five of these hold.

1. No run printed that its result is saved, and the private store holds no result.
2. No work folder holds any file of a result, finished or not.
3. The listing command shows the load of every work folder's mark, the file a run leaves there to name its load.
4. Where it lists a load of this test, a work folder holds the newest one's mark.
5. That run has ended, and what stopped it is mended.

Otherwise load nothing and tell the owner. A repeat names the newest load, its work folder and the reason. Nobody works out a profit, a ratio or a position's result from a stopped run's folder, because that would let the result choose the mend. A mend that changes how a decision is treated changes a rule, so it goes to the owner first.

### 7. Save the run, then print the figures

Reading the prices again is another load, so the order here is fixed.

1. The run writes everything its figures come from to the work folder, whole or not at all, with the file's SHA-256 beside it.
2. It sends that file to the private store, where it is written once and never replaced. Where the store does not answer, the same file is sent again with no second load.
3. Only then does it work out and print the figures. So nobody who has seen a result can lose it and load again.
4. The repository gets the summary figures and the file's SHA-256. A script copies the printed figures into a file the tests read, because a figure typed by hand can be mistyped.

Then check the figures once with a short script that shares no code with the repository. It reads the saved file and works out only figures the command already printed. A mistake in how figures are worked out is mended and both sets are reported. A mistake in how the run traded goes to the owner.

### 8. Report the figures with their label

The second pull request holds all of these.

1. **An entry in the research log**, with the outcome first, the label in the opening and on every table's title, and the count of earlier reads with the settings that came from them. It says what a failure does not show, and what the figures leave out. [Entry 2](https://github.com/l3a0/ithildin-runtime/blob/main/docs/research-log.md#entry-2-the-one-test-of-chan_bollinger-on-2012-to-2026) is the first one.
2. **The printed figures as a file**, and tests that hold the entry, the runbook and the decision to it.
3. **A row on the list for each load**, a failed one included, as the runbook's [List a load](https://github.com/l3a0/ithildin-runtime/blob/main/docs/what-a-person-runs.md#list-a-load) says. The row waits for the last repeat, because the run refuses a list that differs from `main`'s.
4. **A pointer from the written test to the result.** No rule in it changes.
5. **The runbook cut to the steps that work the figures out again**, naming the commit that made the run. The first test's command on `main` refuses its own saved run, because the strategy's file changed afterwards.
6. **The owner's rulings**, in the repository's decisions section, and every page that spoke of the strategy's future.

Where something looks worth explaining, such as whether refused orders hurt the result, the entry says that it was not worked out and why. Before round 1, plant the mistakes under [In the report](planted-mistakes.md#in-the-report). Then review with the limits for a test that has run.

Post the result on the issue that asked for it, beside what the bar was, with no recommendation. What happens to the strategy is the owner's ruling. Keep each work folder until the report has merged, then ask the owner whether to delete it.

## What is reused, and what is worked out fresh

Nothing is shared between strategies' tests yet beyond the platform's own load step. The files under `research/chan_bollinger/` name that strategy throughout, so a second test copies and adapts them. Whether to move the common parts into one module is a question for the second test's issue, which will be the first to show what is common.

**Table:** Where each part of the next test comes from

| Part | Where it comes from |
| --- | --- |
| Recording a load before any price is read, refusing an unnamed repeat, and printing the label | Reused as it is: `runtime/held_out_load.py` and `runtime/held_out.py` under `src/ithildinruntime/` |
| The list of windows, reads and loads | Reused, with rows added: `src/ithildinruntime/data/held_out.toml` |
| The made-up window, lake and store that tests run over | Reused as they are: `tests/support/held_out.py` and `tests/support/made_lake.py` |
| The review's limits and the mistakes to plant | Reused from this skill |
| The written test's headings | Adapted from `research/chan_bollinger/later_years.md` |
| The command that loads, saves, sends and refuses a repeat | Adapted from `later.py` in the same folder |
| Trading every stage and going on past a listed event | Adapted from `engine.py` there |
| Working out and printing the figures | Adapted from `later_figures.py` there |
| The rehearsals and their tests | Adapted from `rehearse.py` there, `tests/support/later.py` and `tests/test_research_later.py` |
| The tests that hold a report to its figures | Adapted from `tests/test_research_later_result.py` |
| The strategy's rule and settings, and which of them came from an earlier read | Fresh |
| The instruments, the window and the source of its prices | Fresh |
| The pass bar, its three rates and the least share of decisions | Fresh, under step 2 |
| The costs, and any split inside the window | Fresh |
| What each event does, where the strategy holds more or fewer instruments | Fresh |
| The result the first rehearsal has to reproduce, and made-up prices that bring out each event | Fresh |
| What a pass and a failure lead to | Fresh, the owner's ruling |

## What it costs

The first test's `## Cost` comments put its plan and the start of the build at 23.28 US dollars, the rest of the build and the one run at 58.26, the ten review rounds on the rules and the command at 65.97, and the report's six rounds with their hand-over at 32.39. Each is a lower bound at list prices. The costliest part was reviewing the command, which is what the lists in steps 3 to 6 and the planted mistakes are meant to shorten. No second test has run, so the saving is not measured.
