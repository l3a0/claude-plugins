#!/usr/bin/env python3
"""Price one or more Claude Code agent transcripts in tokens and dollars.

Usage:
    agent-cost.py [--dir DIR] [AGENT ...] [--ids-file FILE] [--match REGEX]
    agent-cost.py [--dir DIR] --group NAME=SPEC [--group NAME=SPEC ...]

An AGENT is a transcript path, such as the `output_file` an Agent spawn
returns or any session or subagent `.jsonl` under ~/.claude/projects, or an
agent id (`a1b2...`, `agent-a1b2...` or `agent-a1b2....jsonl`) resolved to
DIR/agent-<id>.jsonl. DIR defaults to the current directory and is normally
~/.claude/projects/<project>/<session>/subagents. An argument that is not an
existing file is split on spaces and commas, so a list of ids passed as one
word (a zsh variable, which zsh does not split) still works. A token holding
a folder separator is a path and is never looked up in DIR. An id or path
with no transcript is an error that names it.

The word `session` names the transcript of the session running the script,
the one Claude Code names in CLAUDE_CODE_SESSION_ID, and `session:ID` names
the session ID. Each is found as projects/*/ID.jsonl under CLAUDE_CONFIG_DIR,
or ~/.claude when that is unset, so a build prices its own thread without
knowing its project folder: `--group build=session`. A session that is still
running is priced as of now. A missing variable, no such transcript, or one
ID in two project folders is an error. An agent's shell holds the session's
id too, so there `session` still names the session's main thread, and an
agent prices itself by its own `agent-<id>`. An existing file named `session` or
`session:<id>` and a token holding a folder separator stay paths, as before.

--ids-file FILE reads ids from FILE, one or more per line, `#` starting a
comment; `-` reads standard input. --match REGEX selects every agent in DIR
whose `agent-<id>.meta.json` description matches REGEX (Python re.search), so
a loop can be priced by its agents' descriptions after a context compaction.
The matched agents are listed on standard error. Matching nothing is an error.

--group NAME=SPEC prices one group of agents, and repeating it prints one
total per group and then a combined total. SPEC is a list of agents as above,
`@FILE` for a file of ids, or `match:REGEX` for a description match. An agent
in two groups counts in each group's total but once in the combined total.

Pass every agent a loop ran (the builder, each review lens, each verifier) to
price the loop as a whole.

Streaming writes several records per message, one per content block, so the
last usage record per message id is the one counted. A message id seen in two
files (a forked transcript) counts once.

Input and cache figures are exact. Output is a lower bound. A subagent
transcript often keeps the usage from the start of the stream, so a turn that
wrote a long tool call can record single-digit output_tokens. Each message's
output is therefore the larger of that figure and its visible content (text,
tool inputs, thinking) at four characters a token. Thinking that the API
omitted is not in the transcript and cannot be counted.

The figure an Agent completion notice reports as subagent_tokens is the size
of the agent's context at its last turn, not its spend. Do not quote it as a
cost.

Prices are Anthropic first-party list prices per million tokens, from
https://platform.claude.com/docs/en/about-claude/pricing as read on 2026-12-23.
They are list prices: on a subscription plan the bill does not change per
token, and the figure measures usage instead. A cache read costs 0.05 times
input on Opus 5.6, Opus 5.5, Sonnet 5.6 and Sonnet 5.5, 0.025 on Fable 5.2 and
Fable 5.1, and 0.1 on Haiku 5.5. Haiku 5.5 charges five times as much for every
kind of token in a request whose prompt, cache reads and writes included, is
over 100,000 tokens, so each of its messages is priced by its own prompt. A
model missing from PRICES is reported in tokens and flagged.
"""

import argparse
import glob
import json
import os
import re
import sys
from collections import defaultdict

if sys.stdout:  # it is None where a caller closed it
    sys.stdout.reconfigure(errors="backslashreplace")  # a character the terminal lacks prints as an escape

# input, 5-minute cache write, 1-hour cache write, cache read, output
PRICES = {
    "claude-opus-5-6": (4.00, 5.00, 8.00, 0.20, 20.00),
    "claude-opus-5-5": (4.00, 5.00, 8.00, 0.20, 20.00),
    "claude-sonnet-5-6": (2.00, 2.50, 4.00, 0.10, 10.00),
    "claude-sonnet-5-5": (2.00, 2.50, 4.00, 0.10, 10.00),
    "claude-fable-5-2": (8.00, 10.00, 16.00, 0.20, 40.00),
    "claude-fable-5-1": (10.00, 12.50, 20.00, 0.25, 50.00),
    "claude-haiku-5-5": (0.10, 0.125, 0.20, 0.01, 0.50),
}
# A model that charges more for a long prompt: the most prompt tokens a request
# holds at the prices above, and the prices of a request that holds more.
LONG_PROMPT_PRICES = {
    "claude-haiku-5-5": (100_000, (0.50, 0.625, 1.00, 0.05, 2.50)),
}
FIELDS = ("input", "write_5m", "write_1h", "read", "output")


def visible_chars(content):
    chars = 0
    for block in content if isinstance(content, list) else []:
        kind = block.get("type")
        if kind == "text":
            chars += len(block.get("text", ""))
        elif kind == "thinking":
            chars += len(block.get("thinking", ""))
        elif kind == "tool_use":
            chars += len(json.dumps(block.get("input", {})))
    return chars


def last_usage_per_message(paths):
    usage, chars, seen = {}, defaultdict(int), set()
    for path in paths:
        with open(path, encoding="utf-8") as f:
            for line in f:
                try:
                    record = json.loads(line)
                except json.JSONDecodeError:
                    continue
                message = record.get("message") or {}
                mid = message.get("id")
                if not mid or message.get("role") != "assistant":
                    continue
                # Count each content block once, even when a forked
                # transcript repeats the record.
                key = record.get("uuid") or (path, line)
                if key not in seen:
                    seen.add(key)
                    chars[mid] += visible_chars(message.get("content"))
                if message.get("usage"):
                    usage[mid] = (message.get("model"), message["usage"])
    return {mid: (model, u, chars[mid] // 4) for mid, (model, u) in usage.items()}


def split(u, visible_output):
    created = u.get("cache_creation") or {}
    w5 = created.get("ephemeral_5m_input_tokens")
    w1 = created.get("ephemeral_1h_input_tokens")
    if w5 is None and w1 is None:
        # No TTL breakdown: price every cache write at the 5-minute rate.
        w5, w1 = u.get("cache_creation_input_tokens") or 0, 0
    return (
        u.get("input_tokens") or 0,
        w5 or 0,
        w1 or 0,
        u.get("cache_read_input_tokens") or 0,
        max(u.get("output_tokens") or 0, visible_output),
    )


def message_dollars(model, counts):
    """What one message cost, or None when its model has no price."""
    price = PRICES.get(model)
    if price is None:
        return None
    limit, long_price = LONG_PROMPT_PRICES.get(model, (None, None))
    if limit is not None and sum(counts[:-1]) > limit:  # every kind but output
        price = long_price
    return sum(n * p for n, p in zip(counts, price)) / 1e6


def fail(message):
    sys.exit(f"agent-cost.py: {message}")


def agent_path(token, folder):
    """Resolve an agent id, in any of its spellings, to its transcript."""
    name = os.path.basename(token)
    for suffix in (".jsonl", ".meta.json"):
        if name.endswith(suffix):
            name = name[: -len(suffix)]
    if not name.startswith("agent-"):
        name = "agent-" + name
    return os.path.join(folder, name + ".jsonl")


SESSION_ID = re.compile(r"^[\w-]+$")


def session_path(token):
    """The transcript of the session `session` or `session:ID` names."""
    sid = token.partition(":")[2] if ":" in token else os.environ.get("CLAUDE_CODE_SESSION_ID", "")
    if not sid:
        fail("`session` needs CLAUDE_CODE_SESSION_ID, which Claude Code sets in a session's shell, "
             "or name one as session:ID")
    if not SESSION_ID.match(sid):
        fail(f"{token!r}: a session id holds only letters, digits, - and _")
    config = os.environ.get("CLAUDE_CONFIG_DIR") or os.path.join(os.path.expanduser("~"), ".claude")
    found = sorted(glob.glob(os.path.join(glob.escape(config), "projects", "*", sid + ".jsonl")))
    if not found:
        fail(f"no transcript for session {sid} under {os.path.join(config, 'projects')}")
    if len(found) > 1:
        fail(f"session {sid} has a transcript in {len(found)} project folders: " + ", ".join(found))
    return found[0]


def resolve(tokens, folder):
    """Turn paths and ids into transcript paths, failing on any not found."""
    paths, missing = [], []
    for arg in tokens:
        if os.path.isfile(arg):
            paths.append(arg)
            continue
        if re.fullmatch(r"session(:[^\s,]*)?", arg) and os.sep not in arg:
            paths.append(session_path(arg))
            continue
        found, lost = [], []
        for token in re.split(r"[\s,]+", arg.strip()):
            if not token:
                continue
            # A file comes before the word `session`, so a transcript saved under that name still prices as before.
            if (token == "session" or token.startswith("session:")) and os.sep not in token \
                    and not os.path.isfile(token):
                found.append(session_path(token))
                continue
            # A token with a folder in it is a path, never an id, so a path
            # that does not exist is reported rather than looked up in DIR.
            if os.sep in token or os.path.isfile(token):
                path = token
            else:
                path = agent_path(token, folder)
            if os.path.isfile(path):
                found.append(path)
            else:
                lost.append(token)
        if lost and not found and os.sep in arg:
            # Report a missing path whole, even when it holds a space.
            lost = [arg]
        paths += found
        missing += lost
    if missing:
        fail(f"no transcript in {folder} for {len(missing)} agent(s): "
             + ", ".join(missing))
    return paths


def read_ids(source):
    try:
        if source == "-":
            sys.stdin.reconfigure(encoding="utf-8")
        f = sys.stdin if source == "-" else open(source, encoding="utf-8")
    except OSError as e:
        fail(f"cannot read ids file: {e}")
    with f:
        return [line.split("#", 1)[0] for line in f]


def match_description(pattern, folder):
    """Transcripts in folder whose agent's spawn description matches pattern."""
    try:
        regex = re.compile(pattern)
    except re.error as e:
        fail(f"bad --match pattern {pattern!r}: {e}")
    try:
        names = sorted(os.listdir(folder))
    except OSError as e:
        fail(f"cannot list {folder}: {e}")
    paths = []
    for name in names:
        if not name.endswith(".meta.json"):
            continue
        try:
            with open(os.path.join(folder, name), encoding="utf-8") as f:
                description = json.load(f).get("description") or ""
        except (OSError, ValueError, AttributeError):
            print(f"skipping unreadable {name}", file=sys.stderr)
            continue
        path = os.path.join(folder, name[: -len(".meta.json")] + ".jsonl")
        if regex.search(description) and os.path.isfile(path):
            paths.append((path, description))
    if not paths:
        fail(f"no agent in {folder} has a description matching {pattern!r}")
    print(f"match {pattern!r}: {len(paths)} agent(s)", file=sys.stderr)
    for path, description in paths:
        print(f"  {os.path.basename(path)}  {description}", file=sys.stderr)
    return [path for path, _ in paths]


def group_paths(spec, folder):
    if spec.startswith("match:"):
        return match_description(spec[len("match:"):], folder)
    if spec.startswith("@"):
        return resolve(read_ids(spec[1:]), folder)
    return resolve([spec], folder)


def report(paths):
    """Print one line per model and a total; return (tokens, dollars, unpriced)."""
    totals = defaultdict(lambda: [0] * len(FIELDS))
    turns = defaultdict(int)
    spent = defaultdict(float)
    for model, u, visible_output in last_usage_per_message(paths).values():
        turns[model] += 1
        message_counts = split(u, visible_output)
        for i, n in enumerate(message_counts):
            totals[model][i] += n
        spent[model] += message_dollars(model, message_counts) or 0

    grand_tokens, grand_dollars, unpriced = 0, 0.0, []
    for model, counts in sorted(totals.items(), key=lambda kv: str(kv[0])):
        tokens = sum(counts)
        grand_tokens += tokens
        line = f"{model}: {turns[model]} turns, {tokens:,} tokens"
        line += " (" + ", ".join(f"{k} {n:,}" for k, n in zip(FIELDS, counts)) + ")"
        if model in PRICES:
            grand_dollars += spent[model]
            line += f", ${spent[model]:,.2f}"
        else:
            unpriced.append(str(model))
            line += ", unpriced"
        print(line)
    print(f"total: {grand_tokens:,} tokens, ${grand_dollars:,.2f}"
          " (output is a lower bound: omitted thinking is not counted)"
          + (f"; excludes unpriced: {', '.join(unpriced)}" if unpriced else ""))


def unique(paths):
    seen, out = set(), []
    for path in paths:
        real = os.path.realpath(path)
        if real not in seen:
            seen.add(real)
            out.append(path)
    return out


def main(argv):
    if not argv:
        sys.exit(__doc__)
    parser = argparse.ArgumentParser(
        usage=__doc__.split("Usage:\n")[1].split("\n\n")[0].strip())
    parser.add_argument("agents", nargs="*")
    parser.add_argument("--dir", default=".")
    parser.add_argument("--ids-file", action="append", default=[])
    parser.add_argument("--match", action="append", default=[])
    parser.add_argument("--group", action="append", default=[])
    args = parser.parse_args(argv)
    if not os.path.isdir(args.dir):
        fail(f"--dir {args.dir} is not a folder")

    if not args.group:
        paths = resolve(args.agents, args.dir)
        for source in args.ids_file:
            paths += resolve(read_ids(source), args.dir)
        for pattern in args.match:
            paths += match_description(pattern, args.dir)
        if not paths:
            fail("no transcripts selected")
        report(unique(paths))
        return

    if args.agents or args.ids_file or args.match:
        fail("with --group, put every agent in a group")
    groups = []
    for entry in args.group:
        name, sep, spec = entry.partition("=")
        if not sep or not name or not spec:
            fail(f"--group needs NAME=SPEC, got {entry!r}")
        groups.append((name, unique(group_paths(spec, args.dir))))
    combined = []
    for name, paths in groups:
        print(f"== {name}: {len(paths)} agent(s) ==")
        report(paths)
        combined += paths
    print(f"== combined: {len(groups)} group(s) ==")
    report(unique(combined))


if __name__ == "__main__":
    main(sys.argv[1:])
