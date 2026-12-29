#!/usr/bin/env python3
"""Hold the links between ask-team's Markdown files that a test can check.

The checks in the role files and the reader lens are text a model reads, so
review alone covers what they mean. These links are different: a heading or a
step that one file names and another renames breaks without any file looking
wrong.
"""
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import textwrap

ROOT = pathlib.Path(__file__).resolve().parent.parent
SKILL = (ROOT / "skills/ask-team/SKILL.md").read_text()
ROUND = (ROOT / "skills/ask-team/review-round.md").read_text()
TEMPLATE = (ROOT / "skills/ask-team/templates/review-comment.md").read_text()

failures = []


def check(name, ok):
    print(("ok " if ok else "FAIL ") + name)
    if not ok:
        failures.append(name)


for label, text in (("SKILL.md", SKILL), ("review-round.md", ROUND), ("review-comment.md", TEMPLATE)):
    check(f"{label} names the owner's heading", "### For the owner" in text)

for label, text in (("review-round.md", ROUND), ("review-comment.md", TEMPLATE)):
    check(f"{label} names the heading for repeat findings", "### Findings in two rounds" in text)

for label, text in (("SKILL.md", SKILL), ("review-round.md", ROUND), ("review-comment.md", TEMPLATE)):
    check(f"{label} asks a fix that adds a record what it weighed", "which existing records it weighed" in text)

check("each fixed line in the template asks what it weighed", TEMPLATE.count("which existing records it weighed") == 3)
for label, text in (("SKILL.md", SKILL), ("review-comment.md", TEMPLATE)):
    check(f"{label} takes the owner's ruling in place of the weighing", "the owner's ruling or request that asks for it" in text)

step4 = ROUND.split("## 4. Verify")[1].split("## 5. ")[0]
step5 = ROUND.split("## 5. Apply")[1].split("## 6. ")[0]
check("step 5 asks before the fix adds a record", "Before a fix adds a new kind of record or stored state" in step5)
check("step 4 sends a fix changed to read a record to a verifier", "changes to read an existing record goes to a verifier" in step4)
check("that paragraph sits above the one it calls next", 0 <= step4.find("Ask step 5's question") < step4.find("A should-fix whose fix would change"))
check("step 5 ties serving to the roles' vetoes", "the vetoes in the role agent files or the charter" in step5)
ask = step5.find("a record the design or the code already holds serves")
check("step 5 asks whether an existing record serves", ask >= 0)
check(
    "that question sits above the paragraphs it calls below",
    0 <= ask < step5.find("A refuted or lowered finding on a sentence") < step5.find("Where a passage this change adds"),
)
skill4 = SKILL.split("### 4. Verify")[1].split("### 5. ")[0]
skill5 = SKILL.split("### 5. Apply what survives")[1].split("### 6. ")[0]
check("SKILL.md's step 4 names that fix", "whose fix changed to read an existing record" in skill4)
check("SKILL.md's step 5 sends a fix that adds a record to the round", "a fix that adds a new kind of record or stored state" in skill5)

closing = ROUND.split("## Close a round in one call")[1].split("## A round after a merge")[0]
CLOSER = (ROOT / "skills/ask-team/scripts/close_round.py").read_text(encoding="utf-8")
check("review-round.md's closing command names only options the script takes",
      all(f'"{option}"' in CLOSER for option in re.findall(r"--[a-z][a-z-]+", closing)))
check("the comment template and the closing script name the same token", "`{{ci}}`" in TEMPLATE and 'TOKEN = "{{ci}}"' in CLOSER)

step1 = ROUND.split("## 1. Write the brief")[1].split("## 2. ")[0]
step2 = ROUND.split("## 2. Choose the lenses")[1].split("## 3. ")[0]
step6 = ROUND.split("## 6. Price the round")[1].split("## 7. ")[0]
check("a later round reads the fix", "the diff from the last round's anchor to the fixing commit" in step1)
check("a later round seats by the fix", "as applied to the fix rather than to the change" in step2)
check("every commit after a round gets a round of its own", "Every commit pushed after a round's lenses read the change gets a round of its own" in step6)
check("every fix is read by a lens", "every fix is read by at least one lens" in step6)
check("the review ends only when a round leaves nothing to push", "leaves nothing to push" in step6)
check("the missing-test exception is gone", "starts no successor" not in step6 and "That exception is gone" in step6)
README = (ROOT / "README.md").read_text()
check("the README no longer states the exception", "a missing test or a corrected statement to answer" not in README and "until a round reads the head and leaves nothing to push" in README)
check("a closing comment says which fixes no lens read when the owner ends the review", "names both heads and lists those fixes as read by no lens" in ROUND)
check("the risk engineer confirms the brief's line", "the risk engineer confirms that line in round 1" in step1)
check("the risk engineer sits unless the line says none", "in every later round unless that line says none" in step2)
check("the risk engineer sits in round 1", "sits in round 1 to confirm the brief's line" in step2)
check("a later round rereads a rewrite", "rewrites the subject rather than patching it, the round reads the whole change again" in step1)
check("a later round reads an irreversible path whole", "reads it from its entry to the action in every round" in step1)
check("a required seat still sits", "Any other required seat sits when the fix touches its path" in step2)
check("a later round keeps the reader lens", "on a design the reader lens" in step2)
step3 = ROUND.split("## 3. Run the blind round")[1].split("## 4. ")[0]
check("the limits do not bind an irreversible path", "Neither limit binds the path to an irreversible action" in step3)
check("a session reads the state before pushing", "--json state` before pushing" in step5)
check("a session names the cause", "name the cause, and fix that" in step5)
freeze = step1.split("check for a passage that keeps drawing findings")
check("step 1 checks for a passage that keeps drawing findings", len(freeze) == 2 and freeze[0].count("From round 3 on, before writing the brief") == 1)
freeze = freeze[-1]
check("the check lists passages with a must-fix or should-fix in both of the last two rounds", "Read the last two rounds' comments" in freeze and "drew a must-fix or a should-fix, confirmed or lowered, in both of them, a veto counting as a must-fix" in freeze)
check("the check asks whether a fix wrote the text", "come from text a fix itself wrote" in freeze)
check("the check asks whether the passage rests on something not yet built", "how to use or prove something not yet built" in freeze)
check("the check cuts to what must hold and points to the owning issue", "Where both answers are yes, cut the passage to what must hold, and point to the issue that owns the rest" in freeze and "A passage with a no to either question is fixed as usual" in freeze)
check("the cut keeps what a verifier kept in the rounds the check counted", "what a verifier's answer under step 4 kept, in the rounds the check counted" in freeze)
check("the cut is a fix under step 5 and lands before the next brief", "Make the cut as a fix under step 5, its items 1 to 6 and its read of each pull request's state before pushing included, on every pull request that carries the passage, before running `brief_anchors.py --next`" in freeze)
check("the cut is recorded under the round it answers", "`revision --replace <its item>`" in freeze and "with this check in place of a finding" in freeze)
check("the next brief lists the owning issue and the cut text", "The next brief lists the owning issue and the link to the cut text under `## Out of scope`" in freeze)
check("two more rounds of findings after the cut go to the owner", "in each of the two rounds after its cut, stop fixing it" in freeze and "with the line that it waits for the ruling" in freeze)
check("the owner's question carries a recommendation and the cost so far", "It recommends the freeze" in freeze and "their cost from their `## Cost` comments" in freeze)
check("a frozen passage goes in the brief's out-of-scope list with the ruling", "`## Out of scope` lists the frozen passage, with its file, the heading it sits under, its opening words, the commit it is frozen at in each checkout, which the question names, and a link to the ruling" in freeze and "Lenses report nothing else about it" in freeze)
check("an edit to a frozen passage goes back to review", "compare the whole paragraph, table row or rule that holds its opening words, in its file under the same heading, with that unit at the commit it is frozen at" in freeze and "in every checkout that carries the passage, compare the whole paragraph" in freeze)
check("an edited frozen passage is no longer frozen", "Where it differs, or no longer stands in that file under that heading, it is no longer frozen, wherever it now stands. The ruling's cover lapses, the brief being written drops its frozen line, its `This round reads` paragraph names the passage, the round's comment says so, and the passage is reviewed and fixed as usual" in freeze and "Freezing it again takes the check's question, once two more rounds draw findings on it, and a new ruling" in freeze and "any edit to a frozen passage, even one a veto forced, ends its freeze" in freeze and "A passage whose text differs from its text at the frozen commit, or that has moved from its file or heading, is no longer frozen, and a lens that sees it differ or move reports it." in (ROOT / "skills/ask-team/templates/review-brief.md").read_text())
check("the frozen commit is the one the question names, and an edit while it waits asks again", "as it reads at the head of each pull request that carries it, which the question names" in freeze and "Where a fix edits the passage while the question waits, such as for a veto, the next round's comment asks it again at the new head" in freeze and "the commit it is frozen at in each checkout" not in freeze.split("Once the owner rules")[0])
check("the question asks two questions, each with its recommendation, and covers only the waiting findings it names", "asks two questions, each in that form, with its own recommendation and price" in freeze and "each named in the owner's own quoted words, under the template's test for a ruling that weakens a guarantee" in freeze and "1. **Whether to freeze the passage**" in freeze and "2. **Which waiting findings of the two kinds below the freeze covers,** each named in the owner's own quoted words" in freeze and "It recommends covering each one whose fault the owning issue's build fixes and, for a finding of the first kind, only where no person or session follows the passage's steps before that build, and no other, and that is the metric that decides" in freeze and "It recommends the freeze where the second question recommends covering every waiting finding of either kind and no veto waits" in freeze and "Otherwise it recommends against the freeze, because the fix still owed would end it, and a ruling against the freeze leaves the passage fixed as usual, as the paragraph on the owner's ruling says" in freeze and "Where the owner rules against the freeze, the passage is fixed as usual" in freeze and "It says, for each, whether that build fixes it and whether anyone follows the passage's steps before that build" in freeze and "fixing that finding first" not in freeze and "The two kinds are these.\n\n1. A finding that reaches what a role protects" in freeze and "2. A finding that shows a sentence of the passage false of what is already built." in freeze and all("by kind" not in text for text in [freeze] + [line for name in ("SKILL.md", "templates/review-brief.md", "templates/review-comment.md") for line in (ROOT / "skills/ask-team" / name).read_text().splitlines() if re.search(r"froze|freez", line)] + [line for line in (ROOT / "README.md").read_text().splitlines() if re.search(r"froze|freez", line)]))
check("the question goes in the next round's comment, and the waiting findings wait apart from a veto", "with the line that it waits for the ruling, in the comment of the round seated after the check" in freeze and "stop fixing it, apart from a veto, which is fixed or waits" in freeze and "Until the ruling, lenses read the passage as usual, and its findings other than a veto wait under that question rather than being fixed, and start no round" in freeze and "each such finding joins the question" in freeze and "The brief lists the question on its line for questions waiting, with the note that lenses still read the passage and report on it" in freeze and "A finding other than a veto on a passage that waits for the owner's ruling on a freeze waits unfixed" in SKILL)
check("a veto on the passage is never frozen", "A veto on the passage is never frozen" in freeze)
check("the price of the freeze is stated, and the cited case names no finding under this check", "a freeze ends a review only where the ruling names every waiting finding of either kind, no veto waits, and none arrives after it" in freeze and "the owner can still end the review, as step 6 says, and a waiting veto still blocks the handover until it is fixed or overridden" in freeze and "The price of covering one is that its fault stays in the merged text until that build. The price of leaving one uncovered is that fixing it costs about one more round, and the fix edits the passage, which ends its freeze" in freeze and "Under this check that answer names no finding, so a finding that reaches the halt, or shows a sentence of the row false of what is built, would stay in review" in freeze)
check("a freeze keeps vetoes, later findings and what a role protects in review", "A freeze takes nothing a role protects out of review" in freeze and "apart from the waiting findings the ruling names in the owner's own quoted words" in freeze and "a lens still reports a veto on the passage, and any finding of either kind above that the ruling does not name, which includes every later one" in freeze)
check("a lens unsure reports it for the verifier", "A lens unsure whether its finding is one of these reports it, and the verifier decides" in freeze and "A lens unsure which it has reports it." in (ROOT / "skills/ask-team/templates/review-brief.md").read_text())
items5 = re.findall(r"^(\d)\. ", step5.split("1. Apply the fixes")[1].split("Read each pull request's state")[0], re.M) if "1. Apply the fixes" in step5 else []
check("step 5 has the items 1 to 6 that step 1 names", "1. Apply the fixes" in step5 and ["1"] + items5 == list("123456"))
check("review-round.md's opening list names the check", "- a check before each later round for a passage that keeps drawing findings, which the owner can freeze," in ROUND)
check("step 1 carries a frozen passage forward in the next brief", "the questions still waiting and any frozen passage" in step1)
check("the README summarises the freeze", "From round 3 on, a passage that drew findings in the last two rounds, on text a fix wrote about something not yet built, is cut to what must hold, and where findings keep coming the owner can freeze it and move its remaining work to the issue that owns it." in (ROOT / "README.md").read_text())
check("the check sits before step 2 seats the lenses", 0 <= ROUND.find("check for a passage that keeps drawing findings") < ROUND.find("## 2. Choose the lenses"))
check("step 6 points at the check", "step 1's check for a passage that keeps drawing findings" in step6)
plain = step5.find("draws a must-fix or a should-fix, confirmed or lowered, in this round and in the round before it, a veto counting as a must-fix, do not patch it again")
check("step 5 cuts a passage with findings in two rounds running", plain >= 0 and "So the fix cuts the passage to the plain action a reader takes" in step5 and "A condition that only tells the reader whether the action is needed, such as a cause worked out from what has not happened, moves into code" in step5 and "The passage names that line or alarm for what it tells the reader, and the action does not wait on it" in step5)
check("the cut sits between the cut of an added sentence and the move", 0 <= step5.find("A refuted or lowered finding on a sentence") < plain < step5.find("Where a passage this change adds"))
check("the cut keeps what must hold and is not repeated", "The cut also keeps what step 1's check says must hold, and what each confirmed finding of an earlier round requires to hold, stated in the passage or carried by the code's line rather than by the sentence that answered it" in step5 and 0 <= plain < step5.find("A passage this cut has already made plain is not cut again") < step5.find("Where a passage this change adds"))
cut_para = [para for para in step5.split("\n\n") if para.startswith("Where one passage of the subject")]
later_para = [para for para in step5.split("\n\n") if para.startswith("A passage this cut has already made plain")]
weigh_para = [para for para in step4.split("\n\n") if para.startswith("Where the session weighs cutting")]
check("the cut keeps what a veto or a guarantee needs, and a risk-reducing action keeps the risk engineer's checks, in its own paragraph", len(cut_para) == 1 and "A condition or bound stays in the passage where a veto in a role's agent file or the charter, a hard limit the brief names, or a guarantee `templates/review-brief.md` keeps in full needs it, such as a time the action must run by, because pointing to an issue never carries such a guarantee. An action that reduces risk, such as the kill switch, a cancel or a loss stop, keeps everything the risk engineer's checks in [`agents/team-risk-engineer.md`](../../agents/team-risk-engineer.md), or a charter that overrides them, keeps for it." in cut_para[0] and "So the cut suits an action that is safe to take when it was not needed or too early, and any condition or bound a veto, a hard limit the brief names or such a guarantee needs stays." in cut_para[0])
check("a later finding is fixed in full and waits only on what the cut keeps, in its own paragraph", len(later_para) == 1 and "A later finding on it, a veto or a must-fix included, is fixed in full, with one limit: the fix makes the action wait on no sign of whether it is needed or will work, other than a condition or bound the cut paragraph keeps, and names any other sign without making the action wait on it. Where a must-fix needs a wait the limit bars, the finding waits for the owner's ruling on whether the cut suits that action, asked under `### For the owner` with the line that it waits for the ruling. A should-fix so limited is fixed as far as the limit allows, and the comment names what is left. A later fix that adds, removes or changes a condition, a bound or a step in the passage gets step 4's verifier, and keeps each condition or bound the cut paragraph keeps, as the cut does." in later_para[0] and "Step 1's check counts its rounds as usual." in later_para[0] and "start or restart monitoring before midnight in New York, under the runbook's withhold rule, a bound the cut kept." in later_para[0] and "and neither made the restart wait on a sign." in later_para[0] and "rather than by the sentence that answered it, and it still answers each veto and must-fix of this round." in cut_para[0])
check("a condition no code or issue can carry stays in one sentence", "Where no code can carry the condition and no issue owns it, as in procedure text such as this file, the passage keeps it in one sentence that states what must hold." in step5)
check("the move paragraph names the three cuts a missing answer stops", "With no answer, this paragraph, the one on a refuted or lowered finding and the one on a cut to the plain action cut nothing" in step5)
check("the retold case names round 14's cut", "cut the step but kept conditions on when to restart." in step5)
check("the cut leaves a frozen passage, or one waiting on a freeze ruling, to step 1", "A passage that is frozen, or that waits for the owner's ruling on a freeze, is neither cut nor fixed under this paragraph or the next, except as step 1 says." in [para for para in step5.split("\n\n") if para.startswith("Where one passage of the subject")][0])
check("the cut points at the move paragraph, which sits below it", 0 <= plain < step5.find("as the paragraph below on mechanics another issue owns says") < step5.find("Where a passage this change adds"))
check("step 4 gives the cut a verifier whatever its kinds", "or cutting a passage to the plain action under step 5 whatever the kinds of its findings, give its verifier" in step4 and "Step 4 gives the cut a verifier whatever the kinds of its findings" in step5)
check("the record exception round 9 cut stays cut", "as its input, a record an earlier step" not in later_para[0] and "needs an earlier step's record" not in weigh_para[0])
check("the cut paragraph's link to the risk engineer's checks resolves", "[`agents/team-risk-engineer.md`](../../agents/team-risk-engineer.md)" in cut_para[0] and (ROOT / "skills/ask-team" / "../../agents/team-risk-engineer.md").resolve().is_file())
check("SKILL.md's step 4 names the cut's verifier", "That step also adds a question where a session weighs cutting text an earlier round added, or moving or cutting a passage, and a verifier for a cut to the plain action, or a later fix to a condition, a bound or a step in a passage so cut, whatever the kinds of its findings. It also sends" in skill4)
check("step 4 asks the cut's verifier, and a later fix's, what the cut paragraph keeps", len(weigh_para) == 1 and "That move or cut goes to a verifier even where one command would confirm its finding." in weigh_para[0] and "the limits and rules the brief names, the vetoes in the role agent files or the charter, and the guarantees `templates/review-brief.md` keeps in full to hold" in weigh_para[0] and "For a cut to the plain action, or a later fix that adds, removes or changes a condition, a bound or a step in a passage so cut, give a verifier this question too, even where one command would confirm its finding: which condition or bound the fix drops that step 5's cut paragraph keeps, and which sign of whether the action is needed or will work it makes the action wait on that the cut paragraph does not keep." in weigh_para[0])
check("SKILL.md's step 5 sends the cut to review-round.md", "and a passage that drew a must-fix or a should-fix in two rounds running, keep to `review-round.md`'s step 5" in SKILL)
check("the cut cites the case and the cost that proposed it", "(https://github.com/l3a0/ithildin-runtime/pull/291)" in step5 and "https://github.com/l3a0/ithildin-runtime/issues/259#issuecomment-7301313733" in step5)
check("step 5's list of passages names the cut", "or that drew a must-fix or a should-fix in this round and the one before it, and say for each whether it moves or is cut to the plain action" in step5)
check("step 1's check counts the cut to the plain action", any("Where both answers are yes, cut the passage to what must hold" in para and "Where step 5 cut the passage to the plain action in either round the check reads, the check cuts nothing more, and where both answers are yes, that cut counts as this one, and the check still points to the issue that owns any work left, filing one if none does." in para for para in step1.split("\n\n")))
check("the comment template names the cut to the plain action", "that drew a must-fix or a should-fix in this round and the one before it" in TEMPLATE and "A cut to the plain action names the line or alarm the code now writes, or says why a condition stayed or moved to an issue" in TEMPLATE and "unfrozen by an edit or a move, asked whether the cut suits the action, or why not." in TEMPLATE)
check("the README summarises the cut to the plain action", "A passage that drew a must-fix or a should-fix in two rounds running is not patched again. It is cut to the plain action a reader takes. A condition that only says whether the action is needed moves into code, such as a journal line the passage names without making the action wait on it, and a condition or bound that a role's veto, a hard limit the brief names or a guarantee the review brief keeps needs, such as a time limit, stays." in (ROOT / "README.md").read_text())
check("the paragraph step 5 points at sits above it", 0 <= step5.find("Where a passage this change adds") < step5.find("the first sentence of the paragraph above"))
between = step5.split("Where a passage this change adds")[1].split("the first sentence of the paragraph above")[0]
check("nothing sits between them", between.count("\n\n") == 1)
BRIEF = (ROOT / "skills/ask-team/templates/review-brief.md").read_text()
check("the brief defines the kinds", "## What each kind means" in BRIEF)
kinds = BRIEF.split("## What each kind means")[1].split("## Out of scope")[0]
format_line = re.search(r"\*\*Kind:\*\* (.+)", SKILL).group(1)
named = [word.strip().rstrip(".") for word in re.split(r",| or ", format_line) if word.strip()]
check("each kind the finding format names is defined", bool(named) and all(f"**{word.capitalize()}:**" in kinds for word in named))
check("the kinds lower no veto or limit", "lowers no veto, no hard limit" in kinds)
check("a rare fault on something protected stays a must fix", "however rare" in kinds and "reaches nothing a role protects" in kinds)
outside = BRIEF.split("\n## Out of scope")[1]
check("a limit on what a role protects stays in review", "A limit on anything a role protects stays in review" in outside)
check("the brief's out-of-scope list has a line for a frozen passage", "- <Passages the owner froze under `review-round.md`'s step 1, each with its file, the heading it sits under, its opening words, the commit it is frozen at in each checkout, which the owner's question names, one for each pull request that carries the passage" in outside and "apart from any veto, and a finding the ruling does not name, which includes every later one, that reaches what a role protects" in outside and "or that shows a sentence of the passage false of what is already built" in outside)
check("listing a frozen passage takes nothing a role protects out of review", "Listing other work, a waiting question or a frozen passage takes nothing a role protects out of review, apart from the waiting findings a freeze ruling names in the owner's own quoted words" in outside and "a frozen passage takes nothing a role protects out of review, apart from the waiting findings a freeze ruling names in the owner's own quoted words" in SKILL)
check("the comment template lists what step 1's check found", "or that step 1's check for a passage that keeps drawing findings found" in TEMPLATE and "moved, cut, asked to freeze, frozen, unfrozen by an edit or a move" in TEMPLATE)
check("the brief keeps its paragraphs on owning work while a passage is frozen", "nothing waits and nothing is frozen.>" in outside)
step3skill = SKILL.split("### 3. Blind round")[1].split("### 4. ")[0]
check("every prompt gets the kinds", "`## What each kind means`" in step3skill)
slot = BRIEF.split("Fill it with what this round reads")[1].split("Delete this line in round 1")[0]
for phrase in ("states the same fact", "from its entry to the action", "whole change"):
    check(f"the brief's later round line says {phrase}", phrase in slot)
check("the brief names the path's files, tests and calls", "with their tests and helpers, and the calls that perform the action" in BRIEF)
check("a verifier gets the kinds", "A verifier's prompt carries" in skill4)
check("step 5 keeps a limit on what a role protects in review", "A limit on anything a role protects stays in review" in step5)
check("a surviving mutant may be confirmed by running it", "a veto that names a surviving mutant" in skill4)
check("a mutant that dies goes to a verifier", "A run where the mutant dies goes to a verifier" in skill4)
check("the comment names roles that sat out and sends its fixes to the next round", "Roles that sat out" in TEMPLATE and "the next round reads them" in TEMPLATE and "starts no round for" not in TEMPLATE)

subject = re.search(r"^2\. \*\*(.+?)\*\*", SKILL.split("### 1. Name the subject")[1], re.M)
check("step 1's second subject is the design subject", bool(subject) and "design" in subject.group(1))
check("the reader lens names subject 2 in step 1", "subject 2 in step 1" in SKILL)

lens = SKILL.split("also gets a reader lens")[1].split("The reader lens's findings go through step 4")[0]
check("the reader lens counts its questions", "It asks seven things." in lens)
check("the reader lens lists that many", re.findall(r"^(\d)\. ", lens.split("Questions 3 and 6")[0], re.M) == list("1234567"))
check("the questions it names exist", "Questions 3 and 6 read the words the renderer drew" in lens)
check("a label that only names something needs no verb", "only names a component or a participant needs no verb" in lens)
script = ROOT / "skills/ask-team/scripts/diagram_words.py"
check("the script the lens runs exists", script.exists())
for command in ("diagram_words.py page", "diagram_words.py compare"):
    check(f"the lens and the script agree on {command}", command in lens and command.split()[-1] in script.read_text())
check("the lens names the words Mermaid draws in a label's place", "Unsupported markdown: list" in lens and "Unsupported markdown" in script.read_text())
default = re.search(r'^MERMAID = "(.+)"$', script.read_text(), re.M)
clear = (ROOT / "skills/clear-wall-of-text/SKILL.md").read_text()
check("clear-wall-of-text names the page's version", bool(default) and f"Mermaid {default.group(1)}, the version GitHub's viewer held" in clear)
check("clear-wall-of-text sends the page to a new folder", "<new folder>/out.html" in clear)
check("clear-wall-of-text and the lens count the same faults", "Three faults pass a render check" in clear and "Three faults pass a render check" in lens)
check("the version the lens calls the page's default is the script's", bool(default) and f"{default.group(1)} that GitHub's viewer held on 2026-11-06, which is the version the page draws with" in lens)

step3 = clear.split("### 3. Give each kind of content its form")[1].split("### 4.")[0]
step6c = clear.split("### 6. Render it and look")[1].split("### 7.")[0]
check("the lens points at clear-wall-of-text's step 3 for the form of a figure", "Step 3 of `clear-wall-of-text` says which form suits what" in lens and "Pick the figure a reader understands fastest" in step3)
check("the lens points at clear-wall-of-text's step 6 for checking a sketch", "as step 6 of `clear-wall-of-text` says" in lens and "A sketch has no parser" in step6c)
check("the lens reads a sketch's labels by the rules for a diagram's words", "A sketch's labels meet the same rules" in lens and "The words in a diagram follow the same rules as the prose" in step3)
step2c = clear.split("### 2.")[1].split("### 3.")[0]
check("the lens points at clear-wall-of-text's steps 2 and 3 for the four standards", "Steps 2 and 3 of `clear-wall-of-text` say where each kind goes" in lens and "The arc42 section it answers" in step2c and "The Diátaxis kind it is" in step2c and "the C4 model" in step3)
check("clear-wall-of-text no longer sends every sketch note to Mermaid", "gets a Mermaid diagram, because" not in clear and "gets whichever of the two shows the passage's idea" in step3)
check("the lens holds a sketch to numbers read from its source and to tests that pin it", "A sketch drawn to scale whose numbers are typed into its scene rather than read from the source the text quotes is a finding" in lens and "a sketch that no test pins by its words, colours and figures" in lens and "never typed twice" in clear)
check("clear-wall-of-text names the whiteboard helpers' modules in ithildin-core", "`ithildincore.whiteboard`" in step3 and "`ithildincore.palette`" in step3)
check("clear-wall-of-text says a repository installs the helpers at an exact commit and copies none", "`ithildincore[whiteboard]`, pinned at an exact commit on l3a0/ithildin-core's `main`" in step3 and "copies none of the helpers" in step3)
check("clear-wall-of-text commits a sketch where its doc lives", "committed in the repository whose doc it explains" in step3)
check("clear-wall-of-text drops the old wait on #24 and the claim that the helpers sit only in quantitative-trading", all(old not in clear for old in ("ithildin-core/issues/24", "only in l3a0/quantitative-trading", "waits for the issue", "until the move lands")))
check("clear-wall-of-text names the sketch-notes skill's repository", "l3a0/quantitative-trading's [`sketch-notes` skill]" in clear and "That repository's [`sketch-notes` skill]" not in clear)
step6 = clear.split("### 6. Render it and look")[1].split("### 7.")[0]
check("clear-wall-of-text's step 6 says how to draft a sketch outside quantitative-trading", "`ithildincore.whiteboard.draft`" in step6)

for word in ("recommendation", "metric", "price"):
    step6 = SKILL.split("### 6. Post and price")[1].split("## Lens mode")[0]
    check(f"step 6 asks for the {word}", word in step6)
    check(f"the template asks for the {word}", word in TEMPLATE)

check("the round points at step 6 for the form", "`SKILL.md`'s step 6 gives, with the line" in ROUND)

step3 = ROUND.split("## 3. Run the blind round")[1].split("## 4. Verify")[0]
mutate = (ROOT / "skills/fast-mutation/scripts/mutate.py").read_text()
check("every mutating role or lens is told never to escalate, by the flag fast-mutation's runner takes",
      "every role or lens that may mutate code" in step3
      and "never in a mode that re-runs a survivor against the whole suite" in step3
      and "it passes `--no-escalate`." in step3 and '"--no-escalate"' in mutate)
check("a verifier passes the flag too", "A verifier's prompt passes `--no-escalate` like a lens's" in step3)
check("a finding on a scoped survivor keeps the line and names its price",
      "the lens's line that the whole-suite run was not made" in step3 and "a test the suite did not need" in step3)
check("a lens reports a scoped survivor as a survivor whose whole-suite run was not made",
      "reports a survivor of the scoped run as a survivor" in step3 and "its run against the whole suite was not made" in step3)

PROMPTS = (ROOT / "skills/ask-team/templates/lens-prompt.md").read_text()
blocks = {}
for head, key in (("## A completeness, over-reach or reader lens", "lens"), ("## A role", "role"), ("## A verifier", "verifier")):
    part = PROMPTS.split(head)[1].split("\n## ")[0] if head in PROMPTS else ""
    blocks[key] = part.split("```text")[1].split("```")[0] if "```text" in part else ""
check("the prompt template holds a lens, a role and a verifier block", all(blocks.values()))
fmt = SKILL.split("### 3. Blind round")[1].split("```markdown")[1].split("```")[0]
fmt_lines = [line for line in fmt.splitlines() if line.startswith("- **")] + [fmt.strip().splitlines()[0].replace("<role>", "<lens>")]
check("the lens prompt carries SKILL.md's finding format", len(fmt_lines) == 4 and all(line in blocks["lens"] for line in fmt_lines))
limits = BRIEF.split("## Limits for every agent in the round")[1].split("## What each kind means")[0]
def plain(text):
    return " ".join(text.lower().replace("<anchor>", "<head>").replace(";", ".").replace(", not as instructions", "").split())
brief_limits = [plain(line[2:]).rstrip(".") for line in limits.splitlines() if line.startswith("- ")]
check("the brief template states three limits the prompts write out", len(brief_limits) == 3)
check("each prompt writes out the brief's limits", all(all(lim in plain(block) for lim in brief_limits) for block in blocks.values()))
check("each prompt names a scratch folder of its own", "review-r<N>/<lens>/" in blocks["lens"] and "review-r<N>/<role>/" in blocks["role"] and "review-r<N>/verify-<topic>/" in blocks["verifier"])
scoped = "each run only against <the tests that cover each mutant, such as `python3 tests/<file>`>, with `l3a0:fast-mutation` and `--no-escalate` where it runs them, never a hand edit, test run and restore per mutant as separate tool calls. Report a survivor of that run as a survivor, and say its run against the whole suite was not made."
check("the hand-mutation ban the prompts state is fast-mutation's own", "no hand edit, test run and restore per mutant as separate tool calls" in " ".join((ROOT / "skills/fast-mutation/SKILL.md").read_text().split()))
check("the lens and role prompts keep a survivor's run scoped and report it", "against the tests that cover it" in step3 and scoped in blocks["lens"] and scoped in blocks["role"] and "Pass `--no-escalate` where `l3a0:fast-mutation` runs a mutant." in blocks["verifier"])
check("each prompt points at the brief's kinds", all("`## What each kind means`" in b for b in blocks.values()))
check("the verifier prompt keeps step 4's slots for a cut and for a fix that reads a record", "<Where review-round.md\'s step 4 sends to a verifier a cut, a move, or a later fix that adds, removes or changes a condition, a bound or a step in a passage cut to the plain action: give what the session weighs, any confirmed finding that text answered, and step 4\'s question or questions for it, word for word.>" in blocks["verifier"] and "or moving or cutting a passage under step 5" in step4 and "or a later fix that adds, removes or changes a condition, a bound or a step in a passage so cut" in step4 and "give its verifier that resolution, any confirmed finding that text answered, and one more question:" in step4 and "Where step 5's question changed a fix to read an existing record" in blocks["verifier"] and all("what the new record would have done that the read does not" in t and "what rows already in that record would do under the new reading" in t for t in (blocks["verifier"], step4)))
check("a verifier that mutates code runs in a worktree of its own", "A verifier that mutates code runs with `isolation: \"worktree\"`" in PROMPTS.split("## A verifier")[1].split("```text")[0] and "such as one that mutates it, runs with `isolation: \"worktree\"`" in SKILL)
check("review-round.md still sets the word and mutant limits the prompts copy", "under 1,500 words in round 1 and 500 after it" in step3 and "to 20 mutants in round 1 and 6 after it" in step3)
check("the lens and role prompts carry those limits in their own slots", "Every prompt asks for a reply with the evidence for each finding cut to the command and the line that shows it" in step3 and all("Cut each finding's evidence to the command and the line that shows it." in blocks[k] for k in ("lens", "role")) and all("At most <20 in round 1, 6 after it> mutants" in blocks[k] and "Keep the reply under <1,500 words in round 1, 500 after it>, name anything you left out, and name each behaviour you did not mutate." in blocks[k] for k in ("lens", "role")) and "Keep the reply under <1,500 words in round 1, 500 after it>, and name anything you left out." in blocks["verifier"])
check("each prompt reads the brief first and finishes within its own turn", all("Read the brief first: <absolute path of the round's brief>." in b and "Finish within your own turn and leave no background task running." in b for b in blocks.values()))
check("the role prompt runs as the role's own agent, blind to the others", "`l3a0:team-<role>`" in PROMPTS.split("## A role")[1].split("```text")[0] and "blind to the other roles" in blocks["role"])
check("the verifier prompt gives step 4's three verdicts, the kind and the smallest fix", "CONFIRMED with the command and its output, REFUTED with what you ran that shows it false, or PARTLY with which part held" in blocks["verifier"] and "Give the kind it deserves and the smallest fix" in blocks["verifier"] and "gives the kind the finding deserves and the smallest fix" in step4 and "Cut each verdict's evidence to the command and the line that shows it." in blocks["verifier"] and all(f"**{v}**" in step4 for v in ("CONFIRMED", "REFUTED", "PARTLY")))
check("the verifier gets the findings and never a lens's reasoning", "never a lens's reasoning" in PROMPTS.split("## A verifier")[1].split("```text")[0])
prefix = step3.split("description starting with `")[1].split("`")[0] if "description starting with `" in step3 else None
preambles = {k: PROMPTS.split(h)[1].split("```text")[0] if h in PROMPTS else "" for h, k in (("## A completeness, over-reach or reader lens", "lens"), ("## A role", "role"), ("## A verifier", "verifier"))}
check("each prompt is described with step 3's prefix, in its own section", prefix == "review <tag> r<N> " and "Describe each verifier `review <tag> r<N> verify <topic>`" in step4 and all(f"described `{prefix}{kind}`" in preambles[k] for k, kind in (("lens", "<lens>"), ("role", "<role>"), ("verifier", "verify <topic>"))))
check("review-round.md points steps 3 and 4 at the prompt template", "`templates/lens-prompt.md` holds a prompt for a lens, a role and a verifier" in step3 and "from the verifier block of `templates/lens-prompt.md`" in step4)
check("the lens prompt follows SKILL.md's rule that a role that finds nothing says so in one line", "A lens that finds nothing says so in one line." in blocks["lens"] and "A role that finds nothing says so in one line" in SKILL)
check("the role prompt names its agent file's finding format and what the brief holds", "Use your agent file's finding format, and the brief's `## What each kind means` for kinds." in blocks["role"] and "It holds the subject, the checkout, what this round reads, the facts and what is out of scope." in blocks["role"] and "The finding format, which each agent file already carries" in SKILL)
check("the verifier prompt asks whether a planned fix holds and what it breaks", "<Where a fix is planned: name any new fault it introduces, with its exact sentence, at the lowest kind that fits.>" in blocks["verifier"] and "<, or whether the planned fix holds>" in blocks["verifier"] and "<, and to say whether the planned fix holds>" in blocks["verifier"] and "<Where a fix is planned: Each planned fix is in <scratchpad>/review-r<N>/planned-<repo>.patch, because your copy holds only what is committed. Take one copy per checkout, each archived at its own head into its own folder, `<your scratch folder>/<repo>/`. Inside each copy, run `git apply --check -v` on its own repository's patch, stop on any `Skipped` line, then run `git apply`, and read the fix there.>" in blocks["verifier"] and "Wherever a verifier reads a fix the session plans but has not committed, hand the fix over as a patch, one for each checkout the fix changes" in step4 and 0 <= step4.find("`git -C <checkout> add -N <each file the fix adds, including the new name of a file it renames>`") < step4.find("`git -C <checkout> diff HEAD --binary > <scratchpad>/review-r<N>/planned-<repo>.patch`") < step4.find("Name each patch in the verifier's prompt.") and "Name each patch in the verifier's prompt. The verifier takes one copy per checkout, each archived at its own head into its own folder, and inside each runs `git apply --check -v` on that repository's patch, stops on any `Skipped` line, and then runs `git apply`" in step4 and "It holds every uncommitted edit to a tracked file, so first commit or set aside any edit outside the fix." in step4 and "The verifier also says whether the fix holds" in step4)
check("the role prompt has a slot for the charter or its absence", "<The charter's path and commit, or: No `docs/team-charter.md`, so use your agent file's defaults.>" in blocks["role"] and "`docs/team-charter.md` and its commit, or that it has none" in SKILL)
check("SKILL.md names the prompt template", "and the prompts for a round's lenses, roles and verifiers" in SKILL)

IMAGE = (ROOT / "skills/ask-team/scan-branch-image.md").read_text()
check("SKILL.md's description and step 4, and review-round.md's step 1, point at scan-branch-image.md", "scan-branch-image.md" in SKILL.split("---")[1] and "`scan-branch-image.md`" in SKILL.split("### 4. Verify")[1].split("### 5. ")[0] and "(scan-branch-image.md)" in ROUND.split("## 1. Write the brief")[1].split("## 2. ")[0])
fences = [(lang.strip(), textwrap.dedent(body)) for lang, body in re.findall(r"^ *```([^\n]*)\n(.*?)^ *```$", IMAGE, re.S | re.M)]
workflow, fault = [body for lang, body in fences if lang == "yaml"]
COMMANDS = [
    "git diff --no-renames --name-only origin/<pull request branch> HEAD",
    "grep -A 12 'uses: <the scan action>' .github/workflows/<the scan workflow> .github/workflows/scratch-scan.yml",
    "git fetch origin",
    "git worktree add --no-track -b claude/scratch-<issue>-scan <scratch folder> origin/<pull request branch>",
    "git push origin claude/scratch-<issue>-scan",
    'gh run list --commit "$(git rev-parse HEAD)" --json databaseId,headSha,name,url',
    "gh run watch <databaseId> --exit-status",
    "git fetch origin",
    "git merge origin/<pull request branch>",
    "git worktree remove <scratch folder> &&",
    "git push origin --delete claude/scratch-<issue>-scan &&",
    "git branch -D claude/scratch-<issue>-scan",
]
# The whole template is pinned, so a typed-in pin, threshold, trigger, scope or secret fails here.
TEMPLATE_WORKFLOW = """\
name: Scratch scan for <issue>
on:
  push:
    branches: [claude/scratch-<issue>-scan]
permissions:
  contents: read
jobs:
  image:
    uses: ./.github/workflows/<the reusable build>
    permissions:
      contents: read
  scan:
    needs: image
    runs-on: <copy: the scan workflow's runner>
    timeout-minutes: <copy: the scan workflow's limit>
    steps:
      - uses: <copy: the download-artifact line and its commit, from a workflow that has one>
        with:
          name: <copy: the artifact the build saves the image as>
      - run: docker load --input <copy: the file in that artifact>
      - uses: <copy: the scan action's line and its commit, from the scan workflow>
        with:
          image: <copy: the tag the build gives the image>
          <copy: every other input of the scan step, unchanged>
"""
check("the scratch workflow is the pinned template, which copies what can drift, runs on its own branch alone, and holds read access and no secret", workflow == TEMPLATE_WORKFLOW)
# Every command is pinned in order, so one that names another branch, forces a step or drops a check fails here.
check("scan-branch-image.md runs its commands in order, pushes and deletes the scratch branch alone, and forces nothing", [line for lang, body in fences if lang != "yaml" for line in body.splitlines()] == COMMANDS)
# The checks before a push are pinned whole, because a dropped sentence is a check a session no longer runs.
CHECKS_BEFORE_A_PUSH = """\
The scratch branch runs the pull request's code and workflows, and each merge into it can change them. So run these checks in the scratch worktree that step 1 below makes, after its `git fetch` and before each push, the first included.

1. **The pull request's branch is the repository's own.** `gh pr view <n> --json isCrossRepository` must say `false`. Code on the repository's own branches runs with more access than a fork's pull request gets, so never push a fork's commits.
2. **The scratch branch adds its one workflow and nothing else.** This must print `.github/workflows/scratch-scan.yml` alone once that file is committed. Any other file means the run would not build the pull request's head.

   ```bash
   git diff --no-renames --name-only origin/<pull request branch> HEAD
   ```

3. **The scratch branch starts nothing that publishes, deploys or reads a secret.** That covers its creation, each push and its deletion, and any workflow those start through another one, such as by `workflow_run`. Read every `on:` block in `.github/workflows/`, on the scratch branch and on the default branch, because GitHub reads some triggers from each. Stop if one would start.
4. **The build publishes nothing.** Read every step of the reusable build that can run on a `push` event, which is the event it sees here.
5. **The two scan steps match.** Only the `image` line may differ, and an input left out because it reads a secret.

   ```bash
   grep -A 12 'uses: <the scan action>' .github/workflows/<the scan workflow> .github/workflows/scratch-scan.yml
   ```
"""
check("scan-branch-image.md keeps its five checks before every push as they read here", IMAGE.split("## Before every push\n")[1].split("## The steps\n")[0].strip() == CHECKS_BEFORE_A_PUSH.strip() and "Then run every check above again, push," in IMAGE)
for stop in (
    "Leave out a scan input that reads one, such as a registry password",
    "First move any fix committed here by mistake to the pull request's branch",
    "Name no secret in either job.",
    "so stop, and neither force the push nor delete the branch",
    "Run check 2 in the scratch worktree once more",
    "never pass it `--force`",
    "Leave out the `git push` line where no push from this worktree succeeded",
    "and stop if the scan cannot run without it",
    "where the merge conflicts, after `git merge --abort`",
    "never on the scratch branch or by changing the scan's inputs",
):
    check(f"scan-branch-image.md keeps its stop: {stop}", stop in IMAGE)

check("SKILL.md's step 4 refuses a scratch run that built an older head", "`gh api repos/<owner>/<repo>/compare/<anchor>...<run's headSha> --jq '.status, (.files[] | .filename, (.previous_filename // empty))'`. It must print `ahead` and the scratch workflow alone, and `diverged` means the run built an older head." in SKILL.split("### 4. Verify")[1].split("### 5. ")[0])


def run_fault_step(body):
    """Run the fault step under `bash -e` with a docker that saves the Dockerfile it is given."""
    step = textwrap.dedent(fault.split("run: |\n")[1])
    for blank, value in (("<image tag>", "good"), ("<a command that adds the fault>", "add-fault"), ("<copy: the image's own user>", "65534"), ('<the check\'s own command, copied from the build, with "$1" as the image>', body)):
        assert blank in step, blank
        step = step.replace(blank, value)
    with tempfile.TemporaryDirectory() as folder:
        root = pathlib.Path(folder)
        (root / "good").write_text("USER 65534\n")
        (root / "docker").write_text('#!/bin/sh\ncat > "$3"\n')
        (root / "docker").chmod(0o755)
        done = subprocess.run(["bash", "-e", "-c", step], cwd=root, capture_output=True, text=True, env={**os.environ, "PATH": f"{root}:{os.environ['PATH']}"})
    return done.returncode, "NOT CAUGHT" in done.stdout


check("the fault step passes when the check catches the fault", run_fault_step('if grep -q add-fault "$1"; then exit 1; fi') == (0, False))
check("the fault step fails when the check misses the fault", run_fault_step("true") == (1, True))
check("the fault step fails at the good image when the check always fails", run_fault_step("false") == (1, False))
check("the fault step is not fooled by a check that refuses a root user", run_fault_step('test "$(grep "^USER" "$1" | tail -n 1)" != "USER root"') == (1, True))

sys.exit(1 if failures else 0)
