#!/usr/bin/env python3
"""Find a book in the Mac Kindle app's database without its ASIN, by the lengths of its highlights -> extents.json.

Run from the RUN DIRECTORY, with passages.json made from the page captures (passages.py gives its form):

    python3 passage_find.py [--db <ksdk_annotation_v1.db>]
    python3 passage_find.py --asin <ASIN>   # take a known book's positions, with no search

The database holds each highlight's start and end position under a dataset named for the book's ASIN, and no title. The
script takes the length of every passage in book order. For each dataset it counts how many of those lengths appear in the
same order, within 2% or 3 characters. Highlights that touch in the database are joined first, because a passage shows them
as one. It reads each book's store id and highlight positions, never a note or any text, and prints no book's id but the one it accepts.
On a Mac with two Kindle accounts it prints both account folders.

A long dataset matches many lengths by chance. So the script shuffles the passages 200 times and matches each shuffle too.
It accepts a dataset only where both of these hold, and exits 1 with nothing written where none does:

  1. At least half the passages match.
  2. The count is at least 8 standard deviations above the shuffles' average.

The rule was measured on 13 finished books against 25 datasets. The passages of 12 were rebuilt from the finished notes, with
touching highlights joined by the stored positions, and one book was also run from its page captures. No wrong dataset rose more
than 4 standard deviations above chance. The database held 10 of the 13, and the right dataset passed both tests for 8. The other
two are older e-books whose stored positions do not count characters, and the script refused them. About a dozen passages or fewer
cannot pass even when every one matches, and the script then says so. So a refusal says that the database lacks the book, or that
its lengths cannot show it. It never means "take the best of these".

extents.json holds the ASIN and the stored positions. passage_split.py stored uses them to split touching highlights. The
script reads a copy of the database, which covers every book on the account, in a temporary folder that it removes as it ends.
"""
import argparse
import json
import os
import random
import signal
import sqlite3
import statistics
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align_extents import copy_db, find_db  # noqa: E402
from passages import letters, load_passages, outside_git, words, write_text  # noqa: E402

SHUFFLES, BAR = 200, 8


def joined(rows):
    """Return the stored highlights as [start, end] stretches, with those that touch joined into one."""
    out = []
    for s, e in sorted(rows):
        if out and s - out[-1][1] <= 4:
            out[-1][1] = max(e, out[-1][1])
        else:
            out.append([s, e])
    return out


def close(length, stored):
    return abs(length - stored) <= max(3, 0.02 * length)


def in_order(masks, n):
    """Return how many passages match in order. Each mask holds one bit per stored stretch that fits the passage.

    This is the longest common subsequence, by the bit-parallel method of Hyyro (2004)."""
    full = (1 << n) - 1
    v = full
    for m in masks:
        u = v & m
        v = ((v + u) | (v - u)) & full
    return n - bin(v).count('1')


def score(lengths, stored):
    """Return (how many lengths match, the best shuffle, how many standard deviations the match is above the shuffles)."""
    masks = [sum(1 << j for j, y in enumerate(stored) if close(x, y)) for x in lengths]
    got, rng, chance = in_order(masks, len(stored)), random.Random(0), []
    for _ in range(SHUFFLES):
        rng.shuffle(masks)
        chance.append(in_order(masks, len(stored)))
    spread = max(statistics.pstdev(chance), 0.5)  # a few passages can give every shuffle the same count
    return got, max(chance), (got - statistics.mean(chance)) / spread


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--db')
    ap.add_argument('--asin')
    o = ap.parse_args()
    outside_git('.')
    # A passage with no letters, such as a figure, is in no database, and passage_split.py joins it to a neighbour.
    lengths = [] if o.asin else [sum(len(words(t)) for t in p['paras']) for p in load_passages()
                                 if any(letters(words(t))[0] for t in p['paras'])]
    found = {}
    for name in 'SIGTERM', 'SIGHUP':  # so that a stopped run removes its copy too
        if hasattr(signal, name) and signal.getsignal(getattr(signal, name)) != signal.SIG_IGN:  # nohup ignores one
            signal.signal(getattr(signal, name), lambda *_: sys.exit('stopped'))
    with tempfile.TemporaryDirectory() as folder:
        db = sqlite3.connect(copy_db(o.db or find_db(), folder))
        try:
            for name, s, e in db.execute(
                    "select dataset_id, json_extract(serialized_payload, '$.start_position.shortPosition'), "
                    "json_extract(serialized_payload, '$.end_position.shortPosition') from server_view "
                    "where json_extract(serialized_payload, '$.type') = 'HIGHLIGHT'"):
                if s is not None and e is not None:
                    found.setdefault(name, set()).add((int(s), int(e)))
        finally:
            db.close()
    if o.asin:
        names = [n for n in found if n[:10] == o.asin]
        if len(names) != 1:
            sys.exit(f'{len(names)} datasets in the database for {o.asin}. Check the ASIN, and open the book in the Kindle app so '
                     'that it syncs.')
        return write(names[0], found[names[0]])
    table = []
    for name, rows in found.items():
        got, best, z = score(lengths, [e - s + 1 for s, e in joined(rows)])
        table.append((z, got, best, len(rows), name))
    table.sort(reverse=True)
    print(f'{len(lengths)} passages against {len(table)} datasets')
    for k, (z, got, best, n, name) in enumerate(table[:4], 1):
        print(f'  number {k}: {got} of {len(lengths)} match, best shuffle {best}, {z:.1f} standard deviations above chance, '
              f'{n} stored highlights')
    good = [t for t in table if t[0] >= BAR and t[1] >= len(lengths) / 2]
    if len(good) != 1:
        why = ('more than one dataset clearly beats chance' if good else 'there are too few passages to tell, since even a perfect '
               'match would not clearly beat chance' if score(lengths, lengths)[2] < BAR else
               'no dataset clearly beats chance, so the database does not show this book')
        sys.exit(f'REFUSED: {why}. Ask the user for the ASIN, and pass it with --asin.')
    write(good[0][4], found[good[0][4]])


def write(name, rows):
    write_text('extents.json', json.dumps({'asin': name[:10], 'rows': sorted(rows)}) + '\n')
    print(f'wrote extents.json: {name[:10]}, {len(rows)} highlights')


if __name__ == '__main__':
    main()
