#!/bin/sh
# Installs Ubuntu packages on a GitHub-hosted runner, and tries again when apt cannot see them yet (#165).
#
#   sh .github/scripts/apt-install.sh ripgrep
#
# A runner sometimes starts a job with no Ubuntu package source, so apt-get update fetches only Microsoft's
# archive, exits 0, and the install fails with "Unable to locate package". The likely cause is cloud-init, which
# sets a virtual machine up at its first boot. On 12 runners probed on 2026-12-16 it wrote
# /etc/apt/sources.list.d/ubuntu.sources 10 to 20 seconds after boot, so a job that starts sooner finds no source.
#
# So each try updates the package lists, checks that apt-cache policy shows a version to install for every
# package, and installs them. A failed update does not end a try by itself, because an archive these packages do
# not come from can fail alone, as Microsoft's did with a 403 on 2026-11-27 and 2026-12-14. It prints a warning on
# the run instead. The price is that a failed Ubuntu archive can leave an older version of the package installed.
#
# Six tries ten seconds apart wait 50 seconds in all. After the last one the step fails, says why, and lists apt's
# source files with the time each was written, which shows whether the Ubuntu source was missing or late. Nothing
# here limits how long one apt call takes, so the workflow's timeout-minutes does.
set -eu

tries=6
pause=10

if [ $# -eq 0 ]; then
  echo "usage: apt-install.sh <package>..." >&2
  exit 2
fi

try=1
while :; do
  sudo apt-get update || echo "::warning title=apt-get update failed::This try uses the package lists apt already has."

  missing=
  for package in "$@"; do
    # A package apt does not know prints nothing, and one it knows but cannot install prints "Candidate: (none)".
    apt-cache policy "$package" | grep -q 'Candidate: [^(]' || missing="$missing $package"
  done

  if [ -n "$missing" ]; then
    problem="apt has no version to install of:$missing"
  elif sudo apt-get install -y --no-install-recommends "$@"; then
    exit 0
  else
    problem="apt-get install failed for: $*"
  fi

  echo "Try $try of $tries: $problem"
  [ "$try" -lt "$tries" ] || break
  try=$((try + 1))
  sleep "$pause"
done

ls -l --time-style=full-iso /etc/apt/sources.list.d || true
echo "::error title=apt install failed::After $tries tries, $problem. The log above lists apt's source files."
exit 1
