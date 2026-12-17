#!/usr/bin/env bash
# Print what the sync-prune-next skill's checks 2 to 5 need for every worktree,
# or what check 3 needs for one commit.
#
#     worktrees.sh <scratch>           one line for every worktree
#     worktrees.sh <scratch> <path>    one line for that worktree, and exit 0
#                                      only when the line clears it
#     worktrees.sh <scratch> --safe <commit>
#                                      safe=[...] for that commit's full hash,
#                                      and exit 0 only when it is not empty.
#                                      Exit 1 means the tests found nothing on
#                                      GitHub that holds it, and 2 that the
#                                      script refused what it was given
#
# <scratch> holds merged-commits.txt and merged-prs.txt, which the skill's two
# fetch blocks write. `live=[...]` holds the signs that a session is using the
# worktree or one inside it, and SKILL.md's table says what each word means.
# With a path, the exit code is 0 only when live is empty, safe is not, and
# dirty is 0, so a removal can be chained to it. The exit code does not cover
# the list_sessions tool, a lock, which a whole run prints at the end, or the
# count in `ignored=`. The script changes nothing but the index files
# `git status` refreshes. Set HOURS to look back further than 24 hours. It
# reads only the remote named origin. The branch loop in SKILL.md uses --safe,
# so a worktree and a branch at one commit are judged by the same tests.

HOURS=${HOURS:-24}
# Any other value would switch the timed signs off and clear a worktree in use.
case "$HOURS" in
  0* | *[!0-9]* | ?????*) echo "HOURS must be a whole number from 1 to 9999" >&2; exit 2 ;;
esac
# An exported GIT_DIR, GIT_INDEX_FILE or the like would override `git -C`.
unset $(git rev-parse --local-env-vars)
# So `[a-z]` holds no capital, and tools word a refusal one way.
export LC_ALL=C
scratch="$1"
only="$2"
[ -d "$scratch" ] || { echo "usage: worktrees.sh <scratch> [<path> | --safe <commit>]" >&2; exit 2; }

merged="$scratch/merged-commits.txt"
merged_prs="$scratch/merged-prs.txt"
projects="${CLAUDE_CONFIG_DIR:-$HOME/.claude}/projects"
since=$(( $(date +%s) - HOURS * 3600 ))

# Set `safe` to what on GitHub holds the commit $1, or to nothing.
find_safe() {
  safe=$( { git merge-base --is-ancestor "$1" refs/remotes/origin/main && echo main; } || git branch -r --no-column --no-color --contains "$1" | grep -e '^ *origin/' | head -1 | tr -d ' ')
  grep -qxF "$1" "$merged" && safe="$safe merged-pr"
  pr=$(git for-each-ref --contains "$1" --format='%(refname:lstrip=2)' refs/pr-heads/ | grep -xF -f "$merged_prs" | head -1)
  [ -n "$pr" ] && safe="$safe merged-pr/$pr"
}

# This runs once for each branch, so it ends before the slow calls below. It
# takes a full hash alone, because git can read a branch's name as another commit.
if [ "$only" = --safe ]; then
  [ -n "$3" ] && [ "$(git rev-parse --verify --quiet "$3^{commit}")" = "$3" ] || { echo "--safe needs the full hash of a commit here, not '$3'" >&2; exit 2; }
  find_safe "$3"
  echo "safe=[$safe]"
  [ -n "$safe" ]
  exit
fi

# One line for each open pull request: head commit, branch, number. A fork's
# branch prints as `-`, because it shares no name with a branch here.
repo="$(gh repo view --json nameWithOwner --jq .nameWithOwner)"
open="$(gh pr list --repo "$repo" --state open --limit 1000 \
  --json number,headRefOid,headRefName,isCrossRepository \
  --jq '.[] | "\(.headRefOid) \(if .isCrossRepository then "-" else .headRefName end) \(.number)"')" || open=failed

# One line for each of the user's processes: name, a tab, working folder.
blind=""
listed="$(lsof -a -d cwd -u "$(id -un)" -Fcn 2>/dev/null)" || blind=yes
cwds="$(printf '%s\n' "$listed" |
  awk '/^c/ {c = substr($0, 2); gsub(/[ \t]/, "-", c)} /^n/ {print c "\t" substr($0, 2)}')"

# This script's own process is in any full list, so a list without it is short.
printf '%s\n' "$listed" | grep -qxF "p$$" || blind=yes
[ "$open" = failed ] && blind=yes
ls "$projects" >/dev/null 2>&1 || blind=yes
# Only -z shows an inner worktree's path whole when it holds a line break. The
# list at the end reads lines, so it prints such a path cut short, as unreadable.
git worktree list --porcelain -z >/dev/null 2>&1 || blind=yes

reftable=$(git rev-parse --show-ref-format 2>/dev/null | grep -x reftable)

# Whether a ref last moved within HOURS, read from the entry inside its log.
recent() {
  moved=$(git -C "$1" log -g -1 --date=unix --format=%gd "$2" -- 2>/dev/null | sed -n 's/.*@{\([0-9]*\)}$/\1/p')
  [ "${moved:-0}" -ge "$since" ]
}

# Whether a log that gave no time holds something, or sits where it cannot be
# read. A log that is missing or empty is neither.
closed() {
  [ -s "$1" ] || ls -d "$1" 2>&1 | grep -q 'Permission denied'
}

line() {
  w="$1"
  if ! h=$(git -C "$w" rev-parse HEAD 2>/dev/null) || [ "$(git -C "$w" rev-parse --show-toplevel 2>/dev/null)" != "$w" ]; then
    printf '%s unreadable, skipped\n' "$w"
    return 1
  fi
  b=$(git -C "$w" branch --show-current)

  find_safe "$h"

  live=""
  unread="$blind"
  # lsof writes such a path another way, so the process test cannot match it.
  [ "$(printf '%s' "$w" | tr -d '\040-\133\135-\176' | wc -c)" -gt 0 ] && unread=yes

  # With git's logs off, a push or a commit leaves no time to read.
  [ "$(git -C "$w" config --type=bool core.logAllRefUpdates 2>/dev/null)" = false ] && unread=yes

  upstream=$(git -C "$w" rev-parse --abbrev-ref '@{upstream}' 2>/dev/null)
  pr=$(printf '%s\n' "$open" | H="$h" B="$b" U="${upstream#origin/}" awk '
    $1 == ENVIRON["H"] {head = $3}
    $2 != "" && ($2 == ENVIRON["B"] || $2 == ENVIRON["U"]) {name = $3}
    END {print head ? head : name}')
  [ -n "$pr" ] && live="$live open-pr/$pr"

  # A branch `git clone` copied has no log, and an old log can be empty. Neither
  # is a recent push. A log that holds something and gave no time is unread.
  pushed=$(git for-each-ref --points-at "$h" --format='%(refname)' refs/remotes/origin/ |
    grep -vxE 'refs/remotes/origin/(HEAD|main)' |
    while read -r r; do if recent "$w" "$r"; then echo yes; elif [ -z "$moved" ] && closed "$(git rev-parse --git-path "logs/$r")"; then echo unread; fi; done)
  case "$pushed" in *yes*) live="$live pushed" ;; *unread*) unread=yes ;; esac

  gitdir=$(git -C "$w" rev-parse --absolute-git-dir)
  { recent "$w" HEAD || [ -n "$(find "$gitdir/HEAD" -mmin -$((HOURS * 60)))" ]; } && live="$live head-moved"
  [ -z "$moved" ] && closed "$gitdir/logs/HEAD" && unread=yes

  # Claude Code shortens a longer name and adds a hash, so it cannot be matched.
  [ ${#w} -gt 200 ] && unread=yes
  folder="$projects/$(printf '%s' "$w" | sed 's/[^A-Za-z0-9]/-/g')"
  if [ -e "$folder" ]; then
    written=$(find "$folder/" -name '*.jsonl' -mmin -$((HOURS * 60)) 2>/dev/null) || unread=yes
    [ -n "$written" ] && live="$live transcript"
  fi

  names=$(printf '%s\n' "$cwds" | W="$w" awk -F'\t' '($2 == ENVIRON["W"] || index($2, ENVIRON["W"] "/") == 1) && !seen[$1]++ {o = o "," $1} END {print substr(o, 2)}')
  [ -n "$names" ] && live="$live process:$names"
  inner=$(git worktree list --porcelain -z | while IFS= read -r -d '' i; do
    case "$i" in ("worktree $w"/*) [ -e "${i#worktree }" ] && echo yes ;; esac; done)
  [ -n "$inner" ] && live="$live holds-worktree"
  # An unfinished rebase or merge can hold edits git set aside, in this folder
  # alone, and a removal deletes the folder.
  paused="MERGE_HEAD MERGE_AUTOSTASH CHERRY_PICK_HEAD REVERT_HEAD NOTES_MERGE_PARTIAL"
  unfinished=""
  for f in rebase-merge rebase-apply sequencer BISECT_LOG $paused; do
    [ -e "$gitdir/$f" ] && unfinished=yes
  done
  # git's reftable storage keeps most of the last five as refs, with no file.
  # show-ref takes the exact name, so a branch named like one does not match.
  [ -n "$reftable" ] && for f in $paused; do
    git -C "$w" show-ref -q --verify "$f" && unfinished=yes
  done
  [ -n "$unfinished" ] && live="$live unfinished"
  [ -n "$unread" ] && live="$live unchecked"

  # A warning counts as a change, because git then skipped part of the folder.
  if changes=$(git -C "$w" status --porcelain --untracked-files=normal 2>&1); then dirty=$(printf '%s' "$changes" | grep -c ''); else dirty=unread; fi
  # git hides edits to a file marked skip-worktree or assume-unchanged, and a
  # removal deletes them, so each such file that is there counts as a change.
  hidden=0
  if git -C "$w" ls-files -v | grep -q '^[a-zS] '; then
    hidden=$(git -C "$w" ls-files -vz | while IFS= read -r -d '' f; do
      case "$f" in ([a-zS]" "*) { [ -e "$w/${f:2}" ] || [ -L "$w/${f:2}" ]; } && echo yes ;; esac; done | grep -c '')
  fi
  [ "$dirty" = unread ] || dirty=$((dirty + hidden))
  if ignored=$(git -C "$w" status --porcelain --untracked-files=normal --ignored); then
    ignored=$(printf '%s\n' "$ignored" | grep -c '^!!')
  else ignored=unread; fi
  printf '%s head=%s branch=%s live=[%s] safe=[%s] dirty=%s ignored=%s\n' "$w" "${h:0:7}" "$b" "${live# }" "${safe# }" "$dirty" "$ignored"
  [ -z "$live" ] && [ -n "$safe" ] && [ "$dirty" = 0 ]
}

if [ $# -gt 1 ]; then
  line "$only"
  exit
fi
git worktree list --porcelain | sed -n 's/^worktree //p' | while read -r w; do line "$w"; done
git worktree list --porcelain | grep -B3 '^locked'
exit 0
