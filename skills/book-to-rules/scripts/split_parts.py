#!/usr/bin/env python3
"""Split a book's text into reading parts at chapter starts, one file per reader.

    python3 split_parts.py book_pages.txt parts 1-part1-ch01-03=1 2-part1-ch04-05=73 3-part2-ch06-09=109 [--force]

Each NAME=KEY starts a part at the block KEY names (a printed page, front2 or loc487), and the part runs to the
next start. The last part runs to the end of the text. Blocks before the first start are left out and counted, so
front matter a reader should see needs a start of its own. Each part keeps its block headers, so a reader cites
from them. The word count per part is printed to balance the readers' loads. Before it writes any part, it
refuses one whose file is the book's text, two that share a file, such as two names that differ by at most their case,
and one whose file exists unless --force is given.
"""
import os
import sys
import unicodedata

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from booktext import find, header, load  # noqa: E402
from safe_output import same_file, write_text  # noqa: E402


def main(argv, force=False):
    if len(argv) < 3:
        sys.exit(__doc__)
    blocks, out, specs = load(argv[0]), argv[1], argv[2:]
    starts = []
    for spec in specs:
        name, sep, key = spec.rpartition('=')
        span = find(blocks, key) if sep else None
        if span is None:
            sys.exit(f'{spec}: no block for key {key!r}')
        starts.append((span[0], name))
    if [i for i, _ in starts] != sorted(i for i, _ in starts) or len({i for i, _ in starts}) < len(starts):
        sys.exit('part starts must be in book order with no repeats')
    paths = [os.path.join(out, f'{name}.txt') for _, name in starts]
    if len({unicodedata.normalize('NFC', os.path.realpath(path)).casefold() for path in paths}) < len(paths):
        sys.exit('two parts share a file, so one would replace the other')
    os.makedirs(out, exist_ok=True)  # before the checks, so that a path such as new/../parts resolves
    for path in paths:
        if same_file(path, argv[0]):
            sys.exit(f'refusing to write {path} over the book text it is split from')
    taken = [path for path in paths if os.path.exists(path)]
    if taken and not force:
        sys.exit(f'already there: {", ".join(taken)}. Pass --force to replace every one, or name another folder')
    if starts[0][0]:
        print(f'left out {starts[0][0]} blocks before {starts[0][1]}')
    for n, (i, name) in enumerate(starts):
        end = starts[n + 1][0] if n + 1 < len(starts) else len(blocks)
        part = blocks[i:end]
        write_text(paths[n], ''.join(header(b.source, b.label) + b.text for b in part))
        words = sum(len(b.text.split()) for b in part)
        print(f'{name}: {part[0].cite()} to {part[-1].cite()}, {len(part)} blocks, {words} words')


if __name__ == '__main__':
    main([a for a in sys.argv[1:] if a != '--force'], force='--force' in sys.argv[1:])
