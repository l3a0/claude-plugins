---
name: fast-mutation
description: Run a mutation review fast, by scripting every mutant into one call scoped to the tests that reach it, instead of one tool round trip per edit. Drives pytest, a suite of plain test scripts that exit non-zero on a failure, or another program that exits non-zero when a test fails, such as an OpenTofu module's tofu test. Use for a mutation lens on a pull request, for confirming that a new test catches the bug it claims to, or whenever a mutation run is taking far longer than its tests do.
---

# Fast mutation

A mutation run asks whether the tests notice when the code is broken. Its cost should be the
tests' run time, and usually it is not. On marketlake's [PR #713](https://github.com/l3a0/marketlake/pull/713) the entitlement tests took
0.98 s per mutant, while a lens that broke the code by hand ran for over an hour. The time went
to model round trips, about four tool calls per mutant, and to full-suite runs on survivors.
This skill moves the whole loop into one script call, and spends model time only on choosing
mutants and judging survivors.

## The runner

`scripts/mutate.py` takes a JSON spec and runs every mutant in it, in one process. Its
docstring gives the spec format. For each mutant it does five things.

1. It applies exact `[old, new]` string edits. Each `old` must occur exactly once, or the mutant
   is reported NOT-APPLIED and nothing is written.
2. It deletes old bytecode, because a same-length edit can leave a module's bytecode file looking
   current, and the tests would then run the old code and fake a survivor. That covers each
   `__pycache__` folder under root, and the bytecode of root's `.py` files in the folder named by the
   interpreter's `sys.pycache_prefix`, where `PYTHONPYCACHEPREFIX` or macOS's own `/usr/bin/python3`
   puts it instead.
3. It runs pytest, or the spec's commands for a suite of plain scripts, on the mutant's own selection, or on the spec's default selection.
4. It restores the file from a byte copy taken before the run, never from git, and checks the
   restore byte for byte. `git checkout --` would also discard uncommitted work.
5. It records CAUGHT, SURVIVED, TIMEOUT or NO-TESTS, with the first failing test.

Before any mutant, it refuses a mutated file that resolves outside `root`. It stops with exit
code 5 when a mutated file's old bytecode is still there after the first deletion. Then it runs
the baseline and stops with exit code 2 if the baseline is not green. A baseline
that already fails, for example a wall-clock test under load, makes every mutant read as
caught. After a green baseline it runs one setup mutant per mutated Python file, and stops with
exit code 4 if the baseline does not catch it, as `## An archive copy and an editable install`
says.

After the loop, the runner re-runs each scoped survivor on its own against the tests in the
`escalate` selection that reach its code. Survivors cannot share one run: two applied together
can mask each other, and a failure could not be pinned on either.

```bash
python3 <this skill>/scripts/mutate.py spec.json --out /path/to/scratch/run1
```

Use `--only NAME ...` to re-run chosen mutants after adding a test, `--no-escalate` to skip
the wide runs, `--no-setup` to skip the setup mutants, `--escalate-full` to re-run each survivor against the whole `escalate`
selection, and `--workers N` to spread the wide runs over pytest-xdist workers.

## An archive copy and an editable install

A lens runs the runner in an archive copy of the repository, with the checkout's interpreter,
because a copy holds no `.venv`. Where that virtualenv holds an editable install of the
repository's own package, a `.pth` line in it puts the checkout's `src` on the path. Python then
imports the checkout's code, the mutated copy never runs, and every mutant reads as survived.
In round 8 of the review of [l3a0/ithildin-runtime PR #684](https://github.com/l3a0/ithildin-runtime/pull/684#issuecomment-7686090901), two lenses
reported test gaps that did not exist this way, and reran with `PYTHONPATH=<copy>/src:<copy>`.

The runner does two things about it.

1. **It puts the copy first.** Every test run gets root's `src`, when it exists, and root itself
   first on `PYTHONPATH`, ahead of any `PYTHONPATH` the runner inherited. `PYTHONPATH` comes
   before the `.pth` line, so the tests import the copy. Root is there for test helpers, such as
   `tests.support`, that a plain script imports by package.
2. **It checks with a setup mutant.** After a green baseline, each mutated `.py` file gets one
   mutant that raises on its first line, and the baseline must fail on it. The first line, because
   a script that ends in `sys.exit(main())` would never reach a raise at its end. When the baseline
   still passes, the tests import that file from somewhere other than root, or never import it,
   and every mutant of it would read as survived. So the runner restores the file, prints a
   `SETUP` line and a message, and stops with exit code 4 before any mutant runs. `results.txt`
   in `--out` holds the same lines. A setup run that times out or collects no tests stops with
   that reason instead. A timeout means the tests hang when the file cannot be imported, so raise
   the spec's `timeout`, or its `escalate_timeout` for the script runner, or pass `--no-setup`.

When the interpreter finds the module outside root, the message names where, and says to put the
copy's folder that holds its top package first on `PYTHONPATH`. That happens for a package outside `src` and
root, such as one under `lib/`: run the command as `PYTHONPATH=<copy>/lib python3 ...`, since the
runner keeps an inherited `PYTHONPATH` after its own entries. Passing `--no-setup` there would only
hide the trap. The runner finds the module with the import system's finders and never imports
it. It tries each dotted name the file's path could carry, longest first, passes over a name it
finds inside root, and leaves out the standard library, apart from any `site-packages` or
`dist-packages` folder, which holds installed copies. So a `pkg/json.py` that no test imports
reads as never imported rather than as the library's `json`. A file named like an installed
third-party module, such as `pkg/requests.py`, can still be read as that module, and the run
stops all the same. It runs that search from `--out`, so a module in root or its `src` named like
a standard library module cannot run in its place. A module in `--out` itself, or a `.pth` file or a `sitecustomize`
on the interpreter's own path or on an inherited `PYTHONPATH`, still runs, as it does in the
tests. The advice works for an editable install whose finder setuptools appends to
`sys.meta_path`, behind `PYTHONPATH`. A finder put at the front would still win.

When the module is not found outside root, the baseline never imports root's copy of the file.
A baseline whose tests only read a mutated Python file as text takes `--no-setup`, at the price
of this check for every file in the run, so such a file is best mutated in a spec of its own.

The check has two limits.

1. **It can pass when the tests still miss the copy.** A baseline that reads the file as text
   fails on the raise line without importing anything. A test that starts a child process with
   an emptied environment drops `PYTHONPATH`, so the child imports the checkout again while the
   test's own import caught the raise.
2. **It checks the baseline, not each mutant's selection.** A selection narrower than the
   baseline can still miss the mutated function, which a hand-written mutant that must fail, such
   as a `raise` at the top of the changed function, still shows.

Putting root on `PYTHONPATH` has a price too. A module at root named like a library, such as a
`secrets.py`, now shadows that library in every plain script test and in every Python process a
test starts. Before, a script test saw only its own folder. A run this breaks fails safe: its
baseline goes red and it stops with exit code 2. The setup mutants cost one baseline run per
mutated Python file.

The tests also run with `PYTHONDONTWRITEBYTECODE=1`, so a run leaves no bytecode for the next one to
read. A test's child process that drops that variable still writes some, and the docstring says which
bytecode can still fake a survivor. The setting has three prices.

1. An interpreter whose installed packages have no bytecode yet compiles them again on every run.
   Eleven pytest runs took about 4.5 s instead of 2.1 s there, and 1.8 s either way once the packages
   had bytecode. Running the tests once by hand first writes it. A virtualenv under root keeps its bytecode only when its folder is named `.venv`.
2. A test that starts several Python processes compiles root's own modules in each one, and a run by
   hand does not avoid that. A script that started 30 processes, each importing one 12,000-line
   module, took 2.6 s instead of 0.7 s.
3. A test that asserts Python writes a bytecode file fails under the runner, and a red baseline stops
   the run.

## Plain test scripts

A suite of plain scripts, each run as `python3 tests/<file>` and exiting non-zero on a failure, has no pytest to drive. l3a0/claude-plugins is one: most of its test files print an `ok` or `FAIL` line per check, and two use `unittest`. On l3a0/claude-plugins [PR #100](https://github.com/l3a0/claude-plugins/pull/100), the test engineer in each of seven review rounds wrote its own loop to apply a mutant, run the script and restore the file, because this runner only drove pytest.

Set `"runner": "script"` in the spec for such a suite. Each selection is then a command the spec's interpreter runs, such as `["tests/test_brief_anchors.py"]`, or a list of such commands that must all pass. Each command reads an empty stdin, so a test that waits for input fails rather than hangs. A run is green when every command exits 0. Its failures are the output lines that match `fail_pattern`, which defaults to lines starting `FAIL`, `FAILED` or `ERROR`, the last being what `unittest` prints for a test that raises. A command that fails without such a line is reported by its last output line.

The baseline and each mutant run the same way as with pytest, including the byte-copy restore and the cleared bytecode. Four things differ in this mode.

1. `timeout` is one budget for all the commands of a selection. A run that has already failed when the budget runs out reads red, so a mutant one command caught is not reported as a timeout.
2. A survivor escalates against the full `escalate` selection, because the coverage map is a pytest plugin. Its line says `scope=full (script runner, no coverage map)`, unless `--escalate-full` was given. The baseline and escalation run under `escalate_timeout`, which defaults to twice `timeout`, because the whole suite takes longer than one script. When `escalate` names the same command as `select`, a survivor learns nothing from it, so name the whole suite there or pass `--no-escalate`.
3. Workers are not used, and asking for them prints a line that says so.
4. Every command runs through the interpreter, so a shell test such as `tests/test_board_guard.sh` goes in as `["-c", "import subprocess, sys; sys.exit(subprocess.call(['sh', 'tests/test_board_guard.sh']))"]`.

```json
{
  "runner": "script",
  "root": "/path/to/worktree",
  "python": "/usr/bin/python3",
  "baseline": ["tests/test_brief_anchors.py"],
  "select": ["tests/test_brief_anchors.py"],
  "escalate": [["tests/test_brief_anchors.py"], ["tests/test_review_post.py"]],
  "mutants": [
    {"name": "refuse no overwrite", "file": "skills/ask-team/scripts/brief_anchors.py",
     "edits": [["if os.path.exists(out):", "if False:"]]}
  ]
}
```

## An OpenTofu module's tests

The script runner drives any test tool that exits non-zero on a failure, because the spec's `python` key names the program every command runs under, and nothing requires that program to be Python. Over twenty review rounds of [l3a0/ithildin-runtime PR #671](https://github.com/l3a0/ithildin-runtime/pull/671), the test engineer in at least seven wrote its own loop to mutate `infra/modules/drift/main.tf`, run `tofu test` in the module's folder and restore the file. The spec below does that loop in one call.

```json
{
  "runner": "script",
  "root": "/path/to/scratch/copy",
  "python": "/path/to/tofu",
  "fail_pattern": "^\\s*run \"[^\"]+\"\\.\\.\\. fail$|^Error: .*",
  "baseline": [["-chdir=infra/modules/drift", "test", "-no-color"],
               ["-chdir=infra/modules/bootstrap", "test", "-no-color"],
               ["-chdir=infra/test/bootstrap", "test", "-no-color"]],
  "select": ["-chdir=infra/modules/drift", "test", "-no-color"],
  "escalate": [["-chdir=infra/modules/bootstrap", "test", "-no-color"],
               ["-chdir=infra/test/bootstrap", "test", "-no-color"]],
  "mutants": [
    {"name": "the role trusts any audience", "file": "infra/modules/drift/main.tf",
     "edits": [["= \"sts.amazonaws.com\"", "= \"sts.example.com\""]]},
    {"name": "the dead-letter queue keeps a page one day", "file": "infra/modules/drift/main.tf",
     "edits": [["message_retention_seconds = 1209600", "message_retention_seconds = 86400"]]}
  ]
}
```

Five settings make it work, and each was found by running it.

1. **`python` holds the absolute path of `tofu`**, as `command -v tofu` prints it. The runner reads a relative value from `root`, so `"python": "tofu"` sends it looking for `<root>/tofu`, and the baseline stops on a `FileNotFoundError` traceback before any mutant is written. [#162](https://github.com/l3a0/claude-plugins/issues/162) tracks replacing that traceback with a line.
2. **Each command starts with `-chdir=<module folder>`.** Every command runs from `root`, and `-chdir` moves `tofu` into the module's folder for that one command. The mutated `file` stays relative to `root`, so a mutant can also change a file the module reads, such as `infra/drift.json`. A mutant of a `.py` file the module reads needs `--no-setup`, because `tofu` imports no Python, so the runner's setup mutant would stop the run with exit code 4.
3. **Each command passes `-no-color`.** `tofu test` colours `pass` and `fail` even when its output goes to a pipe, and the colour codes stop `fail_pattern` from matching.
4. **The exit code decides each verdict, and `fail_pattern` only names the failure.** `tofu test` prints no line starting `FAIL`, so without the pattern a caught mutant is named by the last line of its output. The runner reads stderr after stdout, and `tofu test` writes each failed assertion to stderr, so that line is the end of the last failing assertion's `error_message` as `tofu` wraps it, such as `environment alone.` for the drift role. The pattern above names the failing `run` block instead, and also the `Error:` line of a mutant that breaks the module so it no longer parses. Its `Error:` branch also matches the `Error: Test assertion failed` line of each failed assertion, so a failed `run` block counts once in the summary, plus once for each of its failed assertions.
5. **Each module the spec runs is initialised first.** An archive copy holds no `.terraform` folder, and `tofu test` then exits 1 with `there is no package for registry.opentofu.org/hashicorp/aws 6.73.0 cached in .terraform/providers`. The baseline reads red and the run stops with exit code 2. Pointing `TF_PLUGIN_CACHE_DIR` at a provider cache, where one exists, saves the download, and under `env -i` the setting goes on the same line.

```bash
mkdir -p /path/to/scratch/copy /path/to/scratch/home
git -C <checkout> archive <head> | tar -x -C /path/to/scratch/copy
for m in infra/modules/drift infra/modules/bootstrap infra/test/bootstrap; do
  env -i PATH="$PATH" HOME=/path/to/scratch/home AWS_EC2_METADATA_DISABLED=true \
    AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \
    tofu -chdir=/path/to/scratch/copy/$m init -backend=false -input=false
done
env -i PATH="$PATH" HOME=/path/to/scratch/home AWS_EC2_METADATA_DISABLED=true \
  AWS_CONFIG_FILE=/dev/null AWS_SHARED_CREDENTIALS_FILE=/dev/null \
  python3 <this skill>/scripts/mutate.py spec.json --out /path/to/scratch/run1
```

Between the `init` loop and `mutate.py`, add `mock_provider "terraform" {}` to each test file in the copy that lacks one, as the second check below says.

**Mutate a suite only when every `run` block plans, every provider is mocked and every command runs under `env -i`.** A mutation run repeats every test once for each mutant and again for each escalation, so whatever a test does outside the copy, it does many times. Check three things first, for every module the spec's baseline and `escalate` commands run.

1. **Every `run` block in every test file says `command = plan`.** A block with no `command` line applies. A plan creates no resource and runs no provisioner, and an apply can do both. Read every test file the module runs to confirm it. `rg --files -uu -L --max-depth 1 <module folder> <module folder>/tests | rg '\.(tftest|tofutest)\.(hcl|json)$'` lists them, since `tofu test` reads both folders and both kinds of file, and no command here passes `-test-directory`. Where the module has no `tests` folder, it prints an error for that folder and still lists the rest. A suite whose blocks apply, even against mocks, is not mutated this way.
2. **Every provider a run uses is mocked.** A plan still reads every data source, and a data source through a real provider can write or run a program, such as an `http` one that posts or an `external` one. Mutate a suite only when it meets all six rules below, read after `init`.
   1. **Every configuration file is a plain `.tf` file.** `jq -r '.Modules[] | "<module folder>/" + .Dir' <module folder>/.terraform/modules/modules.json` lists the folder of every module a run reaches: the module itself and its children, with a registry module under the hidden `.terraform/modules` folder. Where `init` wrote no such file, read the module's own folder. In each of those folders, `rg --files -uu -L --max-depth 1 <folder> | rg '\.tofu$|\.(tf|tofu)\.json$|(^|[/_])override\.tf$'` has to print nothing. OpenTofu ignores `versions.tf` when `versions.tofu` sits beside it, and an override file replaces entries of the others, so a reader could check a block that OpenTofu does not use. A `.tofu` file with no `.tf` file beside it is refused too, so that the searches below read one kind of file. A JSON file can write a key in a form that no search of its text matches.
   2. **No child module declares a provider block of its own**, because a test file cannot mock it. In each of those folders, `rg -n -a -uu -L --max-depth 1 -g '*.tf' -w 'provider|alias|required_providers' <folder>` prints every line that holds a provider block, an alias or a `required_providers` block, since HCL has no escape for a block type or an argument name. `--max-depth 1` keeps the search to the files OpenTofu reads in that folder, and `-a` reads a file that holds a zero byte, which `rg` otherwise skips.
   3. **The module under test names every provider the lock file lists.** `rg -a -w provider <module folder>/.terraform.lock.hcl` prints the full source address of every provider the module and its child modules use, including one no block declares, such as `registry.opentofu.org/hashicorp/http`. The module under test's own `required_providers` block has to name every one of them, compared in full. Where it lacks one, add the entry to the copy and run `init` again. Where `init` succeeded and wrote no lock file, the module uses no provider but the built-in one. A `source` that leaves out the host means `registry.opentofu.org`, so `hashicorp/http` names that address and not `registry.terraform.io/hashicorp/http`, which the lock file lists as a provider of its own. A `required_providers` entry with no `source` means `hashicorp/<name>` on that same host, except `terraform`, which means the built-in provider. No two entries of the block give one address, each written out in full. OpenTofu only warns `Duplicate required provider`, and an alias under either name then stays real in some runs and not in others, so a clean baseline does not show it. A provider the module under test does not name, such as one only a child module uses, can stay real under every mock.
   4. **Every test file mocks each of those names.** A `mock_provider` replaces a provider by the name the module under test gives it, and a child module takes that mock whatever name the child gives the same source address. So a module that declares `web = { source = "hashicorp/http" }` needs `mock_provider "web"`, and a mock named `http` leaves that provider real. Every test file declares a `mock_provider` with each name and no alias, and one more for each alias the module under test declares, used or not. Where a test file lacks one, add it in the copy. Every `provider` block in the module under test is labelled with a name its `required_providers` block gives, or `terraform`, and the mock of its alias takes that same name. OpenTofu treats any other label as a second name for a provider, which can stay real under these mocks. An alias nothing uses still needs its mock, so that this check does not depend on finding every use of an alias.
   5. **No test file brings in a provider another way.** It declares no `provider` block of its own. No `run` block sets `providers`, because a provider its map leaves out runs for real under its mock. No `run` block names a setup module in a `module` block, because a setup module's providers take their mocks by the setup module's own names, which this check does not read.
   6. **Every test file mocks the built-in `terraform` provider too.** A `terraform_remote_state` data source reads through it, the lock file leaves it out, and no search finds every way to spell such a read. So every test file in the copy declares `mock_provider "terraform" {}` with no alias, added in the copy where the repository's file lacks one, and one more for each alias the module under test gives a `provider "terraform"` block. The mock replaces whatever the module under test names `terraform`, so that module's own `required_providers` block gives the name `terraform` no other source. Every other name in that block has a source the lock file lists, compared in full. The lock file never lists the built-in provider, so this refuses a second name for it however its address is spelled, and a read through a second name stays real, a child module's included. A child module may use any names, because it takes the mocks by source address. The mock is harmless where no module reads remote state. It gives a read no `outputs`, so a run that reads them fails until a `mock_data "terraform_remote_state"` block gives them, and a red baseline stops the runner before any mutant. A read wrapped in `try()` or a null check takes its fallback instead, and the baseline stays green, so a mutant of code behind that read is judged against the fallback unless `mock_data` gives the read its outputs.
3. **Every `tofu` and `mutate.py` command runs under the `env -i` settings in the bash block**, `init` and a baseline rerun by hand included.

The checks read the files as they stand before any mutant, so a mutant edits no test file and adds no data source. It also adds or changes no `required_providers` block, module `source`, `providers` map of a `module` block, `provider` block, `provider` argument, `command` line or call to a provider-defined function. It adds no call to a function that reads a file, such as `file()`, and changes no path or pattern that such a function reads.

No check stops the code of a module or its tests from reading a file, or a provider's program from running. The `env -i` settings keep credentials out of the environment, not out of reach, and `tofu test`, like every suite this skill drives, runs with the reader's own file access. A `file()` or `fileset()` call, a symbolic link or a module `source` that climbs out of the copy can read any file the reader can, a credentials file included, and a failed assertion or an error prints what it read. No search bounds this, since a path built from `path.module` and `..` reaches the same files. A mock does not stop a provider's program from starting. `tofu test` starts every provider the lock file lists on every run, and a mock only keeps it from being configured, so it is given no credentials. A call to a provider-defined function, such as `provider::aws::arn_parse`, runs that program's own code as well. A provider the repository ships starts the same way, whether from a `terraform.d/plugins` folder, which `init` marks `(unauthenticated)`, or from a tracked `.terraform` folder whose hash the lock file holds, which `init` reuses with no mark, and either can be a symbolic link. `git -C <checkout> ls-tree -rz --name-only <head> | LC_ALL=C tr '\0' '\n' | rg -i '(^|/)(\.terraform|terraform\.d)(/|$)'` lists every such path in the commit the copy is taken from, a link included, in any letter case, since macOS opens `Terraform.D` as `terraform.d`. So mutate only a module whose tests the reader would run as they stand.

A run that times out is killed outright. That run, or one that crashes `tofu`, such as a test that reaches an `import` block, can leave provider processes running, which `pgrep -fl terraform-provider` lists. For the drift module and both callers, every `run` block in the four test files says `command = plan`, and each lock file lists `registry.opentofu.org/hashicorp/aws` alone. Every `required_providers` block of the modules those runs reach names it `aws`, and each test file mocks `aws`. No child module declares a provider block, no module declares an alias or has a `.tofu`, JSON or override file, and no test file declares a `provider` block, a setup module or a `providers` map. No module reads a `terraform_remote_state` data source, calls a provider-defined function or ships a provider, and each suite stays green with `mock_provider "terraform" {}` added to its test files.

`env -i` starts each command from an empty environment, so no credential the shell holds, such as `AWS_ACCESS_KEY_ID` or `AWS_PROFILE`, reaches `tofu`. The scratch `HOME` hides `~/.aws` from the AWS provider. `AWS_EC2_METADATA_DISABLED=true` stops the AWS provider from asking a cloud host's metadata service for the machine's own role. The settings cover AWS alone. Another cloud's provider still asks its own host's metadata service, `git` still asks the macOS keychain, and `ssh` still reads the account's own `~/.ssh`, so `init` can still fetch a private module source. A provider block that names its own credentials, such as a literal `access_key`, wins over the environment.

**Escalation runs the modules that call the mutated one.** The coverage map is a pytest plugin, so a survivor re-runs against every command in `escalate`. The tests that can notice a change to a module beside its own are its callers' tests. Find them by searching for the module's folder name in `source` lines, such as `rg -l 'source *= *".*drift"' infra`, and repeat the search for each caller's own folder, because a module two levels up reaches the mutated one too. Where no caller has tests, pass `--no-escalate`. `tofu test` has no filter by `run` block. `-filter=tests/<file>.tftest.hcl` narrows a selection to one test file, which is the closest match to pytest's `-k`.

Measured on [l3a0/ithildin-runtime PR #671](https://github.com/l3a0/ithildin-runtime/pull/671) at commit 433c3ba, with OpenTofu v1.13.1, in 81 s end to end.

1. The baseline ran the drift module's 12 `run` blocks and its callers' 53 and 7, green in 37.57 s.
2. `the role trusts any audience` was caught in 6.34 s, named as the drift module's `run` block that pins the role's trust policy.
3. `the dead-letter queue keeps a page one day` survived the drift module's tests in 6.34 s and both callers' tests in 30.78 s, so it reads `SURVIVED-ALL`. No test pins how long a page waits in the dead-letter queue.
4. `main.tf` matched its original byte for byte afterwards.

## A sentence a test pins in a document

A runbook or design doc whose sentences a test asserts is mutated the same way as code. The
`file` can be any UTF-8 text file, such as `docs/what-a-person-runs.md`, and each edit swaps
the pinned sentence for a false one. The runner reads and writes the file as bytes with no
newline translation, so a file with CR or CRLF line endings keeps them, and a test that compares
the file's bytes fails only on the edit. An edit that spans lines names `\r\n` in its `old` where the
file has it, because the runner matches bytes. An `old` with a bare `\n` after other text, where the file has
`\r\n`, reads NOT-APPLIED. One whose only `\n` is its first character still matches, at the `\n` of a `\r\n`. A file that is not
UTF-8 reads NOT-APPLIED too.

In 16 review rounds of [l3a0/ithildin-runtime PR #493](https://github.com/l3a0/ithildin-runtime/pull/493),
a lens mutated pinned runbook sentences with `sed -i` and restored them by copying a backup
back. When a run moved to the background, the runbook stayed mutated for minutes. The runner
restores the file on Ctrl-C, SIGTERM and SIGHUP, and on any failure inside the loop, before it
exits. While a mutant's tests run, though, the mutant sits in the file under `root`. So point
`root` at an archive copy, `git -C <checkout> archive <head> | tar -x -C <scratch>/copy`, never
at a checkout someone reads, and pass `--no-escalate`. The coverage map records Python
functions, so a mutant of a text file would otherwise escalate against the whole `escalate`
selection. `python` stays an absolute path into the checkout, because an archive copy holds
no untracked `.venv`, and a relative path is read from `root`. `## An archive copy and an
editable install` says how the runner keeps that interpreter importing the copy. A setting the tests need, such as `AWS_CONFIG_FILE=/dev/null`, goes before the
command, because every run inherits the runner's environment.

```json
{
  "root": "/path/to/scratch/copy",
  "python": "/path/to/checkout/.venv/bin/python",
  "baseline": ["tests/test_vm_rollout.py"],
  "select": ["tests/test_vm_rollout.py", "-k", "refusal"],
  "mutants": [
    {"name": "stops at the wrong step", "file": "docs/what-a-person-runs.md",
     "edits": [["its job stops at `Refuse a plan`", "its job stops at `Read what the plan does`"]]}
  ]
}
```

```bash
AWS_CONFIG_FILE=/dev/null python3 <this skill>/scripts/mutate.py spec.json --no-escalate --out /path/to/scratch/run1
```

## Escalation scoped by coverage

The wide run exists to catch a test far from the mutated code that still reaches it. Running
the whole suite per survivor is an expensive way to find that test. On marketlake's [PR #738](https://github.com/l3a0/marketlake/pull/738)
each full run took about 250 s on a loaded laptop, which put 48 survivors at more than 3 hours,
and every one that finished survived the full suite anyway. Coverage answers the same question
exactly, so escalation runs only the tests that execute the mutated function. It takes three
steps.

1. The runner runs the `escalate` selection once, unmutated, with `scripts/cover_map.py`
   loaded as a pytest plugin. The plugin uses `sys.monitoring` from Python 3.12 to record
   which tests start each function in the mutated files, and it needs no third-party package.
   This run doubles as the full-suite run of workflow step 6. If it is red, escalation is
   skipped and the runner exits with code 3, because every wide verdict would read as caught.
2. The runner maps each survivor's edits to the outermost function whose body holds the
   bytes they change. Context that `old` and `new` share, added only to make `old` unique, does not
   count. Code nested inside a function, such as an inner function or a generator
   expression, counts as that function.
3. The runner re-runs the survivor against exactly the tests that started its function. When
   no test did, it reports the survivor UNREACHED and runs nothing.

The method rests on one assumption: a test that never starts the mutated function cannot
observe the mutation. The runner cannot rely on it in three cases, and each falls back to the
full `escalate` run for that mutant.

1. The edit sits outside every function body. That covers module level, a decorator, a
   signature or its defaults, and a class body outside its methods. Such code runs at import.
2. The function runs outside any test, for example when a `parametrize` argument calls it
   during collection.
3. The map run never imported the file. The runner also prints a warning, because the
   virtualenv may import a different copy of the source.

Every survivor falls back to the full run when the target interpreter is older than 3.12, or
when another tool already holds the `sys.monitoring` coverage slot.

Two other routes reach code without starting it in the test's own run, and the map covers
both. A fixture wider than function scope is set up once, inside the first test that asks for
it, so the map credits code it starts to every test that uses the fixture. A test that spawns a
process can run the code in a child the plugin cannot see, so every such test joins every
scoped selection. State carried between tests, such as a memoized result, is not covered.
Use `--escalate-full` when a suite relies on it.

Each escalated line ends with `scope=coverage (N tests)` or `scope=full (<reason>)`.
`results.jsonl` records the map's path in its MAP row and each mutant's scope in its row.

Measured on [PR #738](https://github.com/l3a0/marketlake/pull/738) at commit 7d817c6, on a laptop that other sessions kept at a load average
between 5 and 30, so every time here is rough.

1. The 48 survivors took 81 min end to end: a 6 s baseline, about 5 min of scoped runs, a
   274 s map run, and 72 min of escalation at a median of 82 s per survivor. The old full
   escalation ran at a median of 253 s per survivor over the 32 it finished, which puts all 48
   at about 3.4 hours.
2. All 48 survived again. The 32 survivors both runs finished got the same verdict.
3. The map gave each survivor 131 or 330 of the suite's 6,705 tests. Of those, 120 spawn
   processes and so join every selection. Back to back, the 210 in-process tests for one
   function ran in 6 s, the same tests plus the 120 spawning ones in 79 s, and the whole suite
   in 262 s. The spawning tests are most of what a scoped run costs on this suite.
4. Every one of the 295 test failures that caught a function-body mutant in the lens's narrow
   run fell inside the scope the map gave that mutant.

## Workers for the wide runs

The map run and every full-suite fallback each cost one full-suite run. pytest-xdist splits a
run across worker processes. On marketlake a trial for [issue #746](https://github.com/l3a0/marketlake/issues/746) measured the full suite at a
median of 246.7 s serially and 75.0 s with 8 workers. The runner can pass `-n N` to the wide
runs, and it never passes it anywhere else.

Ask for workers with `"workers": 8` in the spec, or with `--workers 8`, which wins over the
spec. `--workers 0` turns them off. Without either, nothing changes. The runner then adds
`-n N` to three kinds of run.

1. The map run.
2. Every full escalation, including a fallback from a coverage-scoped run.
3. A coverage-scoped escalation whose tests took at least `workers_min_secs` in the map run.
   The default is 10 s. The map records each test's run time for this decision.

The baseline and the per-mutant runs stay serial. Starting workers costs 2 to 3 s, and a narrow
run takes about 5 s, so workers there would slow the loop down. For the same reason, keep `-n`
out of the `escalate` selection itself, or every scoped escalation pays the startup.

When the target interpreter cannot import xdist, the runner prints that pytest-xdist is
missing and runs everything serially.

Under xdist each worker is its own process with its own `sys.monitoring` state, so each worker
maps only the tests it ran. It writes that map next to `cover_map.json`, as
`cover_map.gw0.json` and so on. The controller, the process that starts the workers and runs no
test itself, merges them into `cover_map.json` at the end of the run. The merge unions the
tests per function, `outside_tests` and the files seen, and it refuses maps that disagree on the
root directory. The rules above still hold inside each worker. Collection runs in every worker,
so a function a `parametrize` argument calls still counts as running outside tests. A worker sets
up its own copy of each wider fixture, so the fixture rule credits the tests in that worker. A
test that spawns a process is caught in whichever worker ran it. A process that xdist starts
for itself does not count as a spawn. That covers each worker, and on macOS the `uname` and
`file` calls a worker makes to report its platform.

A worker that crashes leaves no map. The controller then writes no merged map and prints a
`cover_map:` line. The crash also fails a test, so the runner treats the map run as red and
skips escalation with exit code 3.

The coverage-scoped runs work under xdist too. Every worker reads the same list of test IDs and
so collects the same filtered set, which xdist requires. Only the controller writes the report
of which IDs matched.

Measured on [PR #738](https://github.com/l3a0/marketlake/pull/738) at commit 8abb35f, with six survivors known to be equivalent, run serially
and then with `"workers": 8` on a laptop other sessions kept loaded, so every time is rough.

1. The map run took 224 s serially at a load average of 4 to 6, and 88 s with 8 workers at a
   load average of 8 to 11.
2. Five scoped escalations ran about 350 tests each, 120 of them tests that spawn processes.
   They took 75 to 81 s serially and 45 to 48 s with workers. The sixth ran 144 tests, in 70 s
   serially and 42 s with workers.
3. The whole run took 11 min 55 s serially and 6 min 40 s with workers.
4. The merged map equalled the serial map apart from ordering: 6,727 tests, 120 spawning tests
   and the same six functions running outside tests. All six survivors survived both runs.

## Workflow

1. **Commit first.** The runner restores from its own backup, but a mutation session that
   also edits tests needs a commit to return to.
2. **Measure the selections before choosing them.** Time the baseline files, then a `-k` or
   node-ID selection that reaches the mutated code, or in script mode the one script that
   does. On [PR #713](https://github.com/l3a0/marketlake/pull/713) the two whole files took 7.79 s,
   and the 17 entitlement tests took 0.98 s. Use the narrow selection per mutant, and the whole
   files as the baseline and for escalation.
3. **Write the mutants as guarantees.** Name each mutant after the guarantee it breaks, such as
   "count rows before the data-row filter". Start from the changed lines, then the helpers they
   call, then the test oracles. Ask whether an expected value shares code with the code under
   test, because an oracle built from the code's own constant cannot fail.
4. **Run the spec once.** Read the BASE line first. If it is not green, fix the baseline before
   trusting anything.
5. **Judge each survivor.** It is either equivalent or a real gap.
   - **Equivalent:** prove by executing that the mutant cannot change any answer, such as
     comparing outputs over random inputs.
   - **Real gap:** name the input it gets wrong, add the assertion that closes it, and re-run
     that mutant with `--only` to show it is now caught.
6. **Run the tests step 5 touched once at the end**, unmutated: the test files it edited, and
   every test file that imports a helper it edited or sits under a `conftest.py` it edited. Leave
   the whole suite to CI's run on the push that carries the new assertions, which is where a
   far-away break surfaces, since a whole-suite run on the laptop repeats it and takes cores from
   the other lenses. Where no CI job runs the suite, run it here once. Check that `clean` sits
   beside `backup/` in `--out`, as `## Safety` says, since a restore that missed a surviving
   mutant leaves a change the whole suite also passes.

## Running it from a lens

A lens prompt should name this skill and give the lens the scoped selection and the target
commit. The lens writes the spec, runs it once, and spends its turns on survivors.
The prompt should also forbid the slow pattern outright: no hand edit, test run and restore
per mutant as separate tool calls, and no full-suite run per mutant.

A run that outlasts the shell's ten-minute foreground limit goes in the background with
`run_in_background`, and its own completion notice says when it is done. Do not watch it with
`until ! pgrep -f "<spec file>"`. `pgrep -f` matches the loop's own command line, which
contains the spec file's name, so the loop never exits. On 2026-10-10 one lens left six such
loops running for up to two hours. The lens stops any background task it started before it
reports. The global `CLAUDE.md` rule "Leave no background job waiting on itself" carries the
full reasoning.

## Safety

The runner restores every file when it ends, including on Ctrl-C, SIGTERM or SIGHUP, which it
turns into an ordinary exit. SIGKILL cannot be caught, so a run killed that way leaves the current mutant in
place. Copy each file back from `backup/` in the `--out` folder, where the runner wrote a byte copy
of every file under its own path, such as `backup/a/b.py`, before the first mutant, and
nothing else. A file `clean` beside `backup/` in `--out` marks that the worktree matches
`backup/`: applying a mutant removes it and each restore writes it again. So a run that finds `backup/` without it, holding other bytes than the
worktree, comes after one killed with a mutant applied, and it refuses to start rather than
overwrite the only copy of an original. Compare each file it names with `backup/` before
copying anything back, since an edit made on purpose differs too. A run that finds the marker
empties `backup/` and takes fresh backups, so editing a file between runs is fine. Without
`--out` the folder is `~/.cache/fast-mutation/<hash of root>`, created for the user alone, so a
rerun finds the earlier backups and no other user can plant one. Each mutated `file` must be a
plain path relative to `root`, with no `..` part, because its backup is kept under that path. The
runner prints the `--out` path before the baseline runs, so a killed run still shows where it is. Any of those
signals arriving during the last restore is ignored, so it cannot cut the restore short. After
a normal run they work again once it is done. After a stop signal they stay ignored until the
runner exits, and when a signal stops the last restore before it has finished, the runner
calls it again, so the restore still runs. Python runs a signal handler only between bytecodes, so these steps narrow the window in
which a signal can skip a restore, and cannot close it. After any exit code other than 0, 2, 3,
4 or 5, compare the worktree with `backup/`. A restore that hangs can still be stopped with Ctrl-\ or
`kill -9`, after which `backup/` holds the copy. The runner also refuses a file with
a second hard link, because the root check cannot see where the other link sits.

The runner executes code only through pytest, or through the commands a script spec names, in the given worktree, apart from short questions it asks the interpreter itself, such as where it keeps bytecode. A `tofu test` suite is safe to mutate only when every `run` block plans, every provider is mocked and every command runs under the `env -i` settings, as `## An OpenTofu module's tests` says. Like any suite the runner drives, it reads files and starts programs with the reader's own access, so mutate only a module whose tests the reader would run as they stand. A repository whose
default paths point at live configuration must redirect them in its test setup. Marketlake's
conftest redirects the config directory. A standalone probe that imports the package before
redirecting can write to live configuration, which happened on 2026-10-06. Keep every
mutation run inside the test runner, and point `root` at a worktree, never at a main checkout that
another session uses.

## What it does not do

It does not generate mutants. That is deliberate. Generated mutants come in bulk and need
triage: `mutmut` ran 243 mutants in 29.7 s on marketlake, but 15 of its 19 survivors were
equivalent. Hand-written mutants aimed at stated guarantees find the gaps that matter. For
breadth, run `mutmut` with `only_mutate` scoped to the changed file, separately.

It does not run mutants in parallel. Workers split the tests of one wide run, but the mutants
still run one at a time against one source tree. Parallel mutants would need one source copy
per worker. A copied virtualenv can still import the original source, so verify
`module.__file__` points inside the copy. Parallelism also pays only when cores are idle.
