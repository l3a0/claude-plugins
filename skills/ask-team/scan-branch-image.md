# Scan a branch's container image before its pull request merges

A repository's scheduled scan reads only images already published from its default branch. So a pull request that means to clear that scan cannot show that it does until it has merged. This procedure builds the branch's image in GitHub Actions and runs the same scan on it first, which also serves a machine with no Docker.

A session runs it on purpose, for a pull request that changes what its image holds or claims that a scan passes. It is not a check to add to every pull request, because a hole published that day would then block merges that have nothing to do with it.

It needs two things in the repository.

1. A reusable build: a workflow with `on: workflow_call` that saves the image as an artifact. The worked example's is `.github/workflows/image.yml`.
2. A scan workflow that reads the published image. The worked example's is `.github/workflows/rescan.yml`.

## Before the first push

The scratch branch runs the pull request's code with the repository's own workflows, so check three things.

1. **The branch is the repository's own.** Never push a fork's commits to a scratch branch, because code in the repository's own branches runs with more access than a fork's pull request gets.
2. **No other workflow acts on the push.** Read the `on:` block of each file in `.github/workflows/`. Stop if one that publishes, deploys or reads a secret would run on a push to any branch, or on `workflow_run` after this one.
3. **The build publishes nothing on a push.** The called workflow sees a `push` event, so read each step it runs only on `push`.

## The steps

1. **Make the scratch branch in a worktree of its own,** so the pull request's checkout stays as it is. `--no-track` leaves the scratch branch with no upstream, so no plain `git push` can reach the pull request's branch.

   ```bash
   git fetch origin
   git worktree add --no-track -b claude/scratch-<issue>-scan <scratch folder> origin/<pull request branch>
   ```

2. **Add one workflow,** `.github/workflows/scratch-scan.yml`, and change nothing else. Copy each `<copy: ...>` field from the repository's own files, so the scan cannot differ from the one the repository runs.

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
     scan:
       needs: image
       runs-on: <copy: the scan workflow's runner>
       timeout-minutes: <copy: the scan workflow's limit>
       steps:
         - uses: <copy: the download-artifact line and its commit, from the build>
           with:
             name: <copy: the artifact the build saves the image as>
         - run: docker load --input <copy: the file in that artifact>
         - uses: <copy: the scan action's line and its commit, from the scan workflow>
           with:
             image: <copy: the tag the build gives the image>
             <copy: every other input of the scan step, unchanged>
   ```

   The runner matters because the image is built for one architecture. Pass the build no secrets.

3. **Compare the two scan steps.** Only the `image` line may differ.

   ```bash
   grep -A 8 'uses: <the scan action>' .github/workflows/<the scan workflow> .github/workflows/scratch-scan.yml
   ```

4. **Commit and push by name,** because the branch has no upstream.

   ```bash
   git push origin claude/scratch-<issue>-scan
   ```

5. **Pick the run by its commit.** The newest run listed may be the last push's, and a run can take a few seconds to appear, so an empty list means ask again.

   ```bash
   gh run list --commit "$(git rev-parse HEAD)" --json databaseId,headSha,name,url
   gh run watch <databaseId> --exit-status
   ```

6. **Read the scan step's log,** and link the run in the pull request's body, with the pull request's head it built and the packages that changed. Link the scheduled scan's failed run beside it, so a reader sees the same scan fail on the published image. A failed scan is a finding about the branch. Fix it there, never by changing the scratch workflow's inputs.

## After each push to the pull request

A scan speaks only for the commit it built. So after each push, and each merge of the base, bring the scratch branch up to date from its worktree.

```bash
git fetch origin
git merge origin/<pull request branch>
git diff --name-only origin/<pull request branch> HEAD
```

The last command must print `.github/workflows/scratch-scan.yml` and nothing else, which shows the run builds the pull request's head. Run step 3's comparison again, because the merge can move the scan workflow. Then push, pick the run and update the link, as steps 4 to 6 say.

## Show that a check catches a fault

A check that passes on a good image may pass on a bad one too. Where the pull request adds or relies on such a check, add a step after the scan that puts the fault in a copy of the image and fails the job when the check misses it.

```yaml
- name: <The check> fails an image that holds <the fault>
  run: |
    printf 'FROM <image tag>\nUSER root\nRUN <a command that adds the fault>\n' | docker build --tag with-fault -
    check() { <the check's own command, copied from the build, with "$1" as the image>; }
    check <image tag>
    if check with-fault; then echo "NOT CAUGHT"; exit 1; fi
```

The good image is checked first, so a check that always fails stops the job there. Read the log for the check's own message too, because a step can fail for a reason other than the fault. A check that runs a script from the repository needs the build's checkout step before it.

## At handover

Delete the scratch branch and its worktree. The runs and their logs stay readable after the branch is gone.

```bash
git push origin --delete claude/scratch-<issue>-scan
git worktree remove <scratch folder>
git branch -D claude/scratch-<issue>-scan
```

A pass covers the vulnerabilities known that day, under that scan's own threshold. It says nothing of a hole published later, which the scheduled scan is there to find. The price is one full build and scan for each push.

## The worked example

[l3a0/ithildin-runtime PR #800](https://github.com/l3a0/ithildin-runtime/pull/800), which closed [l3a0/ithildin-runtime #799](https://github.com/l3a0/ithildin-runtime/issues/799), had to clear a daily scan that had failed since 2026-12-10. Its scratch branch ran five times, and the last was [run 49937630328](https://github.com/l3a0/ithildin-runtime/actions/runs/49937630328), on the pull request's final head. That run also injected two faults.

1. It put a program at `/usr/bin/pebble`, which the pull request deletes, and `scripts/image_check.py` failed the image.
2. It pointed the security package list at an address nothing answers. A plain `apt-get update` passed, and `apt-get update --error-on=any`, which the pull request uses, failed.
