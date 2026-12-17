# Scan a branch's container image before its pull request merges

A repository's scheduled scan reads only images already published from its default branch. So a pull request that means to clear that scan cannot show that it does until it has merged. This procedure builds the branch's image in GitHub Actions and runs the same scan on it first, which also serves a machine with no Docker.

A session runs it on purpose, for a pull request that changes its image so that a scan passes. It is not a check to add to every pull request, because a hole published that day would then block merges that have nothing to do with it.

It needs two things in the repository.

1. A reusable build: a workflow with `on: workflow_call` that saves the image as an artifact. The worked example's is `.github/workflows/image.yml`.
2. A scan workflow that reads the published image. The worked example's is `.github/workflows/rescan.yml`.

## Before every push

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

## The steps

1. **Make the scratch branch in a worktree of its own,** so the pull request's checkout stays as it is. `--no-track` leaves the scratch branch with no upstream, so under git's default settings a plain `git push` refuses rather than reach the pull request's branch. Run steps 2 to 5 in that worktree.

   ```bash
   git fetch origin
   git worktree add --no-track -b claude/scratch-<issue>-scan <scratch folder> origin/<pull request branch>
   ```

2. **Add one workflow,** `.github/workflows/scratch-scan.yml`, and change nothing else. Copy each `<copy: ...>` field from the repository's own files, so the scan matches the one the repository runs. Copy anything else in the scan's job that the scan reads too, such as an `env:` value or a checkout that brings an ignore file.

   ```yaml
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
   ```

   The runner matters because the image is built for one architecture. Name no secret in either job. Leave out a scan input that reads one, such as a registry password, and stop if the scan cannot run without it.

3. **Commit, run the checks above, and push by name.** If GitHub refuses the push, another session may hold that branch, so stop, and neither force the push nor delete the branch.

   ```bash
   git push origin claude/scratch-<issue>-scan
   ```

4. **Pick the run by its commit,** the one named `Scratch scan for <issue>`. The newest run listed may be the last push's, and a run can take a few seconds to appear, so an empty list means ask again.

   ```bash
   gh run list --commit "$(git rev-parse HEAD)" --json databaseId,headSha,name,url
   gh run watch <databaseId> --exit-status
   ```

5. **Read the scan step's log,** and link the run in the pull request's body, with the scan's result and the pull request's head it built. The run lists the scratch branch's commit rather than that head. Where the change upgrades packages, the build job's log says which ones moved. Link the scheduled scan's failed run beside it, so a reader sees the same scan fail on the published image. A failed scan is a finding about the pull request. Fix it on the pull request's branch, never on the scratch branch or by changing the scan's inputs.

## After each push to the pull request

A scan speaks only for the commit it built. So after each push, and each merge of the base, bring the scratch branch up to date from its worktree.

```bash
git fetch origin
git merge origin/<pull request branch>
```

Then run every check above again, push, pick the run and update the link, as steps 3 to 5 say.

Start again from step 1 where the merge conflicts, after `git merge --abort`, or where check 2 prints another file. First move any fix committed here by mistake to the pull request's branch, and delete the scratch branch as [At handover](#at-handover) says.

## Show that a check catches a fault

This part is optional. Where the pull request adds a check on the image, a step after the scan can put the fault in a copy of the image and fail the job when the check misses it.

```yaml
- name: <The check> fails an image that holds <the fault>
  run: |
    docker build --tag with-fault - <<'EOF'
    FROM <image tag>
    USER root
    RUN <a command that adds the fault>
    USER <copy: the image's own user>
    EOF
    check() ( <the check's own command, copied from the build, with "$1" as the image> )
    check <image tag>
    if check with-fault; then echo "NOT CAUGHT"; exit 1; fi
```

1. The last `USER` line puts the image's own user back, so the fault is the only difference. Without it, a check that refuses a root user fails the copy and looks as if it caught the fault.
2. The good image is checked first, so a check that always fails stops the job there.
3. Read the log for the check's own message about the fault, because the copy can still fail for another reason.

A check that runs a script from the repository needs the build's checkout step before it.

## At handover

Run check 2 in the scratch worktree once more, because a commit made there by mistake goes with the branch. Then, in the pull request's checkout, delete the scratch worktree and the scratch branch. If `git worktree remove` refuses, run `git status` in the scratch worktree to see what it would lose, and never pass it `--force`. Leave out the `git push` line where no push from this worktree succeeded, because the branch on GitHub is then missing or another session's.

```bash
git worktree remove <scratch folder> &&
git push origin --delete claude/scratch-<issue>-scan &&
git branch -D claude/scratch-<issue>-scan
```

The runs stay after the branch is gone, and their logs last until the repository's log retention ends, 90 days in the worked example. That is why step 5 puts the result in the body beside the link.

A pass covers the vulnerabilities known that day, under that scan's own threshold. It says nothing of a hole published later, which the scheduled scan is there to find. The price is one full build and scan for each push.

## The worked example

[l3a0/ithildin-runtime PR #800](https://github.com/l3a0/ithildin-runtime/pull/800), which closed [l3a0/ithildin-runtime #799](https://github.com/l3a0/ithildin-runtime/issues/799), had to clear a daily scan that had failed since 2026-12-10. Its scratch branch ran five times, and the last was [run 49937630328](https://github.com/l3a0/ithildin-runtime/actions/runs/49937630328), on the pull request's final head. That run also injected two faults.

1. It put a program at `/usr/bin/pebble`, which the pull request deletes, and `scripts/image_check.py` failed the image.
2. It pointed the security package list at an address nothing answers. A plain `apt-get update` passed, and `apt-get update --error-on=any`, which the pull request uses, failed.
