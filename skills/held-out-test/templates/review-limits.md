# Limits to add to the review brief

Copy these into the brief that the `ask-team` skill's `templates/review-brief.md` starts, for each pull request of a held-out test. The first section goes right after `## Subject and anchors`, before `## Facts not to re-derive`, and `brief_anchors.py --next` carries it into every later round. Fill each `<...>`, and delete the line that does not apply.

Copy the hard limit into each lens's and each verifier's prompt too. A general-purpose lens has no agent file, holds every tool the session holds, and may act before it opens the brief.

## HARD LIMIT ON EVERY AGENT: no use of the held-out prices

The window is <instruments> from <first session> to <last session>.

- <Before the load:> No price of the window has been read for this change, and none may be. Work only on prices dated outside the window, or on made-up ones.
- <After the load:> The window was loaded once, and every further figure worked out from it is another use. Work out no new figure on those years, such as a sub-period, another setting, a run without the refusals or an explanation of the result.

Four things hold in every round.

1. Look up no price of the window by any route: a file, a chart, a web page, a market-data tool or memory.
2. Never load the window. Never run <the command> with <the option that names the lake>, and never call <the load step> against anything but the tests' in-memory store.
3. Run no cloud command and sign in nowhere. Run tests with every cloud login hidden, by <the environment settings the repository's tests need>.
4. Quote no price, fill or daily result in a reply, a file or a comment. Nobody opens the saved run or a work folder. <After the load, in round 1 only: the quant researcher may, as its own prompt says.>

An agent that finds it has read such a price stops, says so in its reply without the price, and draws no finding from it.

## Lines for the facts

- <The written test's path, the pull request that merged its rules, and that commit.>
- <The owner's rulings that the test runs, on what follows each outcome, and on the bar, each with its link.>
- <After the load:> <The label every figure carries, how many earlier reads are listed, and the settings that came from them.>
- <After the load:> A script copied the command's printed figures into <the figures file>. No check in CI can work them out again, because the saved run holds the vendor's prices and stays private.
- <How many planted mistakes ran, what they covered and what survived.>

## The line on an irreversible action

- <Before the load:> The path is the load. It runs from <the command's file> to <the load step's file>, and the call that spends the window is <the call>. The risk engineer reads it from its entry to that call in every round.
- <After the load:> None in this subject. The load has been made, and the command refuses another while the store holds the result.

## Lines for what is out of scope

- Whether the strategy is worth trading, and what follows the result. Those are the owner's.
- The pass bar, once the written test has merged.
- An explanation of the result that needs a new figure on the window.

## The one read of the saved run

One agent may check the report against the saved run, once, in round 1 of the report's review. The first test's quant researcher did this, matched every stated figure, and no later round needed the file. Its own prompt adds these lines, and the brief does not hold the path.

- The saved run is at <path>, outside every checkout. Read it there, copy it nowhere, and leave it as it is.
- Work out only the figures the report already states, with a script that uses none of the repository's code. Work out no other figure.
- Reply with each figure's name and whether it matched. Where one does not, give the two summary figures and no price, fill or daily result.
- Delete the script's output when done.
