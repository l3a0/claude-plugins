# Security Policy

## Supported Versions

Only the latest release of the `l3a0` plugin is supported. Update with
`claude plugin update l3a0@l3a0` before reporting an issue.

**Table:** Supported versions

| Version | Supported |
| ------- | --------- |
| 0.6.x (latest) | ✅ |
| < 0.6 | ❌ |

## Reporting a Vulnerability

Please report vulnerabilities privately via
[GitHub's private vulnerability reporting](https://github.com/l3a0/claude-plugins/security/advisories/new)
for this repository. If that page is unavailable, open a
[GitHub issue](https://github.com/l3a0/claude-plugins/issues/new) asking for a
private contact channel — do not include exploit details in the public issue.

You can expect an acknowledgement within a week. Please allow a fix to land
before public disclosure.

## Scope

The skills in this repo run locally and drive the user's own logged-in
browser session and local app data (see each skill's README/SKILL.md for its
exact access). Reports of particular interest:

- Anything that could exfiltrate highlight data or credentials off-machine
  (the pipeline is designed to be local-only; the capture receiver binds
  `127.0.0.1`, validates paths, refuses any request whose `Origin` is not
  `https://read.amazon.com`, and never replaces a file it already saved).
- `kindle-highlights` shows page images to the model, which is the limit of
  local-only. The Cloud Reader route shows it the crops it inspects, and
  whole captured screens on its small-scale path. The screenshot route shows
  it every highlighted part of the page screenshots,
  and whole screens where a check calls for one. Those reach the model
  provider as anything a session views does. The screenshot route's
  `strip-reader` agents have Read and Write and no shell, so they cannot run
  a command themselves. That they read only in the run directory and write
  only their batch files is an instruction, not an enforced boundary. The run
  directory also holds the packages that later steps load, so a file written
  over one of those would run. The session that checks their work views some
  pages with its own permissions. The route's scripts make no network call
  themselves, though one starts Chrome to draw the formulas. They refuse to
  cut pages or write notes inside a git repository. The export route's
  scripts read page text and a notebook export the user supplies, and refuse
  to run inside a git repository. They read the captures on the Mac, with
  Apple Vision, through a small Swift program that the route compiles into
  the run directory's `bin/` and runs there. That route shows the model the page captures it checks and
  excerpts of the highlights. `align_extents.py` and
  `passage_find.py` read a temporary copy of the Kindle app's annotation
  database, which covers every book on the account. They refuse to make it
  inside a git repository, and remove it when they end or are stopped. Only
  a forced kill or a crash of the Mac leaves it in the temporary folder.
  `passage_find.py` reads each book's store id and highlight positions from
  it, and prints no book's id but the one it accepts. On a Mac with two
  Kindle accounts both print the account folders' names. In scope is
  any path where a page's text steers an agent, or where the route sends
  pages or text anywhere else.
- Path injection or command injection via scraped page content or filenames.
- Prompt-injection vectors in skill instructions that could cause unintended
  actions.
- The `ask-board` agents advise on a venture whose brief and minutes under
  `~/.config/board/` hold personal finances, and some seats search the web.
  The boundary is the PreToolUse hook in `hooks/board-guard.sh`. It limits a
  board agent to a short list of tools, confines its reads to the working
  directory and its own memory folder, excludes secret names from its
  recursive searches, confines its writes to that memory folder, keeps the
  brief's figures out of its web searches, and lets only the counsel and
  accountant seats fetch pages, from a primary-source domain allowlist. In scope are any way past that hook, a fetched page that
  steers an agent, and anything that moves the brief, the minutes, the
  ledgers or a seat's notes off the machine. Out of scope by design: an
  injected line landing in a seat's own `MEMORY.md`, which the minutes list
  under `## Memory changes`, and injected text on a page from an allowed
  domain, since the domain list rather than the page is the boundary.
- The `ask-team` role agents have Read, Grep, Glob and Bash, and no hook
  confines them. That they edit nothing is an instruction in each agent file,
  not an enforced boundary, so a role agent runs with the session's own
  permissions. In scope is any way the plugin itself grants them more than
  that, such as a hook that loosens the session's permissions for them. A
  role agent that ignores its instruction under the session's own
  permissions is out of scope, since the session's permission mode is the
  boundary there.
- `review_post.py`, in `ask-team`, posts review comments on pull requests,
  posts a round's cost comment on an issue, reads a pull request's head or a
  branch's tip to check a comment posted by hand, and edits pull request bodies as
  the user's `gh` login, sending back a body it read from GitHub. It reads
  every comment on those pull requests and issues, which anyone can write on
  a public repository. In scope is any path where text in a pull request or an
  issue steers what it posts, or where it writes outside the body's
  `## Revision` section, the one section its `section` command names or the
  one passage its `reword` command names, or where an edit changes which issues
  GitHub reads the body as closing, other than as `reword`'s `--closes` names,
  and the script reports success. `section` and `revision` read GitHub's answer
  once and rely on their checks before sending, and `reword` waits. A lag in
  GitHub's re-read past that is a limit the docstring names.
- `close_round.py`, in `ask-team`, closes a review round through
  `review_post.py` and `brief_anchors.py`, as the user's `gh` login. It copies
  into the public comment the count of a commit's checks and the score and
  finding counts from the plugin scanner's log. On a pull request that changes
  a workflow, those say only what that branch's own jobs reported. In scope is
  any path where a check's name or a job's log puts other text there, or where a
  rerun posts again what GitHub already shows or what a mark in its scratch
  folder records.
- `diagram_words.py`, in `ask-team`, writes a local page that draws a
  repository's diagrams, whoever wrote them, with Mermaid loaded from
  `cdn.jsdelivr.net`. A content security policy on the page confines it. In
  scope is any way a diagram runs a script there or sends data off the machine,
  or any way the script reads a file outside the repository.
- `scan-branch-image.md`, in `ask-team`, tells a session to push a scratch
  branch that builds and scans a pull request's image in GitHub Actions, and
  to delete that branch afterwards. Its workflow has read access and names no
  secret. In scope is any way its steps run a fork's code on the repository's
  own branches, start a workflow that publishes, deploys or reads a secret, or
  push to or delete any other branch.
- `update-build-board` and `sync-prune-next` act on GitHub as the user's
  `gh` login, setting labels, posting comments, dispatching a workflow, and
  deleting local worktrees and branches. To tell whether a session is still
  using a worktree, the pruning loop reads the names and working folders of
  the user's running processes, and the modification times of transcripts
  under `~/.claude/projects`, or under `projects` in `CLAUDE_CONFIG_DIR`
  where that is set, never what a transcript says. In scope is any path
  where text in an issue, a comment or a page steers one of those actions,
  where the pruning loop calls unpushed work safe, or where it prints
  `live=[]` for a worktree that shows one of the signs of a session.
- `book-text` reads a book PDF the user supplies with poppler's command-line
  tools and Apple Vision, and its scripts make no network call. Its output
  is a copyrighted book's full text, and each script refuses an output
  folder inside a git repository. In scope is any way its scripts send that
  text off the machine, or write it outside the folders they are given.
- `loop-cost` reads Claude Code session transcripts under
  `~/.claude/projects`, or under `projects` in `CLAUDE_CONFIG_DIR` where
  that is set, which hold anything a session read or wrote, and
  prints only token counts and dollars. Its skill then posts those figures as
  a `## Cost` comment through the user's `gh` login, with a skill proposal in
  the session's own words. In scope is any path that puts transcript content,
  rather than its totals, into the output or a comment.
- `book-to-rules` reads a copyrighted book's full text, which is untrusted
  input, and opens pull requests and posts comments on public repositories
  as the user's `gh` login. The book's text, its OCR output and the reader
  notes belong only in the run directory, `~/Documents/Claude/kindle/<book>/`.
  Its `book-reader` agents have Read, Grep, Glob and Write and no shell, so
  a line of the book cannot run a command. That they write only their notes
  file is an instruction, not an enforced boundary. In scope are any path
  where book text or a reader's notes steer a `gh` action, and any path that
  carries more than a short phrase of the book into a tracked file or a
  comment. `scripts/overlap.py` is the check for the second.
- `find-free-cash` reads the user's brokerage balances, positions and orders
  through the SnapTrade tools, which expose reads only, and writes them to an
  input file in the session's scratchpad. Its scripts make no network call
  and place no order. In scope is any path that carries an account's figures
  into a tracked file, an issue or a comment, and any way the skill could
  lead a session to place, change or cancel an order.
- `fast-mutation` writes mutated copies of a repository's files into the
  worktree its spec names, runs that repository's tests or the commands the
  spec lists, and restores each file from a byte copy. It also writes its
  backups and results into its `--out` folder, and probes the spec's
  interpreter. Where that interpreter keeps bytecode under a
  `sys.pycache_prefix`, it deletes the bytecode of the worktree's `.py` files there.
  In scope is any way it leaves a file mutated after an exit it could catch,
  writes outside that worktree and its `--out` folder, deletes any other file
  outside them, or runs a program other than the spec's interpreter. Each command inherits the
  runner's whole environment, so a command such as `tofu test` against a real
  provider can reach a cloud API with whatever credentials that environment
  holds. In scope too is any guidance in the skill that would let a mutation
  run act with the owner's cloud credentials, write to an outside system or
  run a program through a provider the guidance leaves real. Out of scope is
  what a repository's own tests read or start with the runner's file access,
  such as a `file()` call in an OpenTofu module, a mocked provider's program
  and the provider-defined functions it runs, or a provider the repository
  ships, since the skill drives only tests the owner would run as they stand,
  with mutants that add or change no path a module reads.
- `rewrite-calls` rewrites Python files in place. `rewrite_calls.py` and
  `reflow_strings.py` write only the files named on their command line, each
  through a temporary file beside it that then replaces it, and
  `reflow_strings.py` and `check_strings.py` run only `git diff`, `git
  rev-parse`, `git cat-file` and `git show`. None of them makes a network call.
  In scope is any way a script writes outside the files it is given, runs a
  program other than git, or reports a rewrite as unchanged when it changed
  the program or a string.
- `compaction_diff.py`, in `decompose-problem`, reads the two issue bodies it
  is given, from files or standard input, and prints what one lost against the
  other. It writes no file, runs no program and makes no network call. In
  scope is any way it reports nothing lost when the after side lost a code
  span, a reference, a link, a heading or a word holding a digit, in a form its
  docstring does not list as unread or a case it does not name as passing, any way it exits 1 without listing what
  was lost, any character it sends to the terminal unescaped that its
  docstring's list of escaped characters names, and any input of up to
  262,144 characters a side that makes it run for minutes.
- `push_body.py`, in `decompose-problem`, reads the issue folder's
  `before.md`, `after.md` and `comment.md`, refusing a folder that is a link
  and any file that is a link, has a second hard link or is not a plain
  file, and writes to one issue through `gh`: an edit of its body and one
  comment. It writes no file, runs no program other than `gh`, with an
  argument list and no shell, and sends every body and comment it checked on
  `gh`'s standard input, through `--body-file -`. It does not check the
  folders above the issue's folder, and no check can tell a plain file the
  pass wrote from one something else wrote there. In scope is any way text
  from a body, a comment or the folder's path reaches a command line or an
  option, any way it writes to an issue or repository other than the ones it
  is given, pushes while the live body does not match `before.md`, posts a
  comment before the new body reads back, counts a comment by another login
  as its own, exits 0 when the body or the comment did not land, exits
  anything but 6 for a write that may still land, or exits 2 after it sent a
  write.
- `todo-to-reminders` reads the owner's tasks from the signed-in To Do page
  and writes them to a run folder and to Apple Reminders. `read_todo.js` opens
  tasks and unfolds the Completed section, sends nothing anywhere, and hands
  the export over as a browser download. `plan.py` reads and writes only the
  run folder it is given. `reminders.swift` also reads the name and account of
  every Reminders list, to find a clash, and writes only to
  lists and reminders it created. Its `pages` command touches no reminder. It
  opens each PDF in the run folder's `files/`, which a shared list may have
  supplied, with Apple's PDFKit library, and writes an image of each page
  beside it. It moves older page images into a new folder in the run folder.
  None of the three makes a network call of its own, though Reminders syncs an
  iCloud list to Apple. Claude nests steps, pastes images and makes the group
  by controlling the screen, where an instruction and a screenshot guard the
  owner's other reminders and no code does. In scope is any way
  a task's text or an attached file runs as code or steers Claude, any way a
  script changes To Do, changes or deletes a reminder it did not create, or writes outside the run
  folder, and any way `compare` reports no differences when a field it checks
  differs.
- `held-out-test` ships no script. It tells a session how to load a data
  vendor's prices once, under an account the owner signs in to, and how to
  keep the saved run private. That agents stay off those prices is an
  instruction in the skill and in each prompt, not an enforced boundary, so an
  agent runs with the session's own permissions. In scope is any guidance that
  could lead a session to load the window without a merge that approves it, or
  where step 6 of the skill bars that, to read a price of a listed window by
  any other route, to sign in or run a cloud command from a review, or to put
  a price, a store's name or an account's id in a tracked file, an issue, a
  pull request or a comment.
