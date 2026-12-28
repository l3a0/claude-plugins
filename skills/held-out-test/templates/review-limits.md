# Limits to add to the review brief

Copy these into the brief that the `ask-team` skill's `templates/review-brief.md` starts, for each pull request of a held-out test. `brief_anchors.py --next` carries them into every later round. Fill each `<...>`, and keep only the lines for the state the test is in.

1. **Before the load** is the pull request with the rules and the command, or a change to either before any run.
2. **After a stopped load** is a mend, or another change to the written test, that adds the line approving a load, where no result is saved.
3. **After the result is saved** is any other change after a run, the pull request with the report included. A result saved on the machine and not yet sent counts as saved. Where there is no saved result, leave out only the fact about the printed figures.

The hard limit goes right after `## Subject and anchors`, before `## Facts not to re-derive`. The other three sections add lines to the facts, to the brief's line on the path to an irreversible action, and to `## Out of scope`.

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

## Lines for the facts

- <The written test's path, the pull request that merged its rules, and that commit.>
- <The owner's rulings that the test runs, on what follows each outcome, and on the bar, each with its link, and the list of counted tests.>
- <After the result is saved:> <The label every figure carries, how many earlier reads are listed, and the settings that came from them.>
- <After the result is saved:> A script copied the command's printed figures into <the figures file>. No check in CI can work them out again, because the saved run holds the vendor's prices and stays private. The session checked them against that run once, with a script that shares no code with the repository, and <what it found>.
- <How many planted mistakes ran, what they covered and what survived.>

## The line on an irreversible action

- <Before the load, after a stopped load, and after the result is saved where the change edits a file that holds the command that loads or the load step, or adds or changes a step that tells a person to load:> The path is the load. It runs from <the command's file> to <the load step's file>, and the call that spends the window is <the call>. The risk engineer reads it from its entry to that call in every round. <After the result is saved:> This merge approves no load, so the reading checks that the change loosens no refusal of a load and tells nobody to load.
- <After the result is saved, for any other change:> None in this subject. This merge approves no load.

## Lines for what is out of scope

- Whether the strategy is worth trading, and what follows the result. Those are the owner's.
- The pass bar, once the written test has merged, unless this change edits a bar on that page.
- An explanation of the result that needs a new figure on the window.
