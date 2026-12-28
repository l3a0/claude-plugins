# Mistakes to plant before a review

A test that still passes on a wrong figure does not hold that figure. So before round 1 of each pull request, plant each mistake of its list in a copy, one at a time, and check that a test fails. The pull request with the rules and the command takes [In the run's code](#in-the-runs-code), and the one with the result takes [In the report](#in-the-report). A mistake no test catches gets a test, or the text says that no test holds that claim.

Run them in one call with this plugin's `fast-mutation` skill, on an archive copy, with `--no-escalate`. Its section [A sentence a test pins in a document](../fast-mutation/SKILL.md#a-sentence-a-test-pins-in-a-document) covers the entries that edit Markdown. Four things matter here.

1. **Plant nothing in the saved run, and never open it for this.** Every mistake goes in the report, the printed figures, a page or the code.
2. **Hide every AWS login from the run**, so no test can reach the store that holds the prices. Start the runner with this in front of it. It hides AWS alone, so a store on another cloud needs its own settings.

   ```bash
   env -u AWS_PROFILE -u AWS_DEFAULT_PROFILE -u AWS_ACCESS_KEY_ID -u AWS_SECRET_ACCESS_KEY -u AWS_SESSION_TOKEN -u AWS_ROLE_ARN -u AWS_WEB_IDENTITY_TOKEN_FILE -u AWS_CONTAINER_CREDENTIALS_FULL_URI -u AWS_CONTAINER_CREDENTIALS_RELATIVE_URI AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null AWS_EC2_METADATA_DISABLED=true python3 <the fast-mutation skill>/scripts/mutate.py <spec>.json --no-escalate --out <scratch folder>
   ```

3. **Give each edit enough words to match once.** The runner writes nothing where the old text occurs twice, and a headline figure occurs in many places.
4. **Name the runs in the review brief's facts**, with the count and what survived, so no lens spends its turns on the same ones.

## In the report

The review of [PR #942](https://github.com/l3a0/ithildin-runtime/pull/942) ran 25 of these over its first three rounds. No figure was wrong. What the lenses kept finding was a sentence or a copy that no test compared with the printed figures. Below, the entry is the one in the research log, and the decision is the owner's ruling as the repository records it.

**Table:** What to change in the report, and what each change shows

| Change | What it means if no test fails |
| --- | --- |
| Turn the outcome round, in each sentence that states it | The entry can say the test passed when it failed |
| Change a digit of the headline figure, and of the bar, in the entry, the decision and every other page that repeats them | A copy can disagree with the run |
| Change a digit in the figures file that is too small to show once rounded | The file is not the one the command printed |
| Change a field of that file that no table shows, such as a hash | The same, for what nobody reads |
| Add a row to a table with a figure the command never printed | A new figure can enter the report, which is another use of the window |
| Drop the label from the opening, from a table's title and from the decision | A figure can be quoted as better evidence than it is |
| Change an end of the result's interval, and of the backtest's interval beside it | Only one of two quoted intervals is held |
| Change the count of draws, and the seed | A simulation cannot be repeated from the text |
| Change the load's date and number in the entry, and a digit of its row on the list | The report can name another load |
| Change the commit and the SHA-256 in the runbook | A person would check the saved file against the wrong value |
| Change the session of a flagged price | An event can sit on the wrong day |
| Change a count written as a word, such as "two more sessions" | Tests read digits and miss words |
| Put "not" into a claim made in words, such as what a limit would have done | A sentence can be reversed |
| Change the source of a figure quoted from earlier research, and of a setting the entry quotes | The entry can outlive the value it quotes |

One more change has to pass every test: **add a later entry to the log, with a table of its own and another label.** A test that fails on it reads past its own entry, and would block the next strategy's report. `fast-mutation` reports it as `SURVIVED`, which is right for this one.

## In the run's code

Rounds 1 to 6 of [PR #938](https://github.com/l3a0/ithildin-runtime/pull/938)'s review each raised a veto, a finding that blocks the merge, because a rule or a figure could be wrong with every test green. The code each veto named was right, but rounds 1 to 3 also found code that could load the window a second time, so read the refusals in item 6 as well as testing them. Naming the figures one by one never ended it. What ended it was one test that works out every key the report holds and compares the whole mapping, and a sweep of 60 mistakes over both modules, of which the standing tests missed 8.

1. Work the ratio out before cost.
2. Print a pass for a failure, judge a repeat by the first try's bar, and move the count of decisions a pass needs by one.
3. Get each figure of the report wrong in turn. A figure added later with no test fails the test on the whole mapping.
4. Read a price before the load's record is stored.
5. Drop the check that the code which runs is the checkout's own. Then drop the check that the commit is the last to change the written test, the check that it added a line approving the load, and the one that refuses an old line reworded, moved or restored.
6. Drop each refusal of a repeat: an older load, a load still running, a folder without the load's mark, and a folder that holds a finished result, an unfinished one, or its hash alone. Then drop each check on the private store: a result of this test before a load, one of another of its loads before a send, and one whose load's record is missing before either.
7. Drop each rule that voids the run, and join a second fault to an event the run goes on from.
8. Drop a price flag that only a later decision raised, and one from before the first decision.
9. Send a saved file whose SHA-256 no longer matches, or one that lost a fill.
10. Print a number, a position or a folder's name in a fault's message.
