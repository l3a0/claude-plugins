#!/usr/bin/env python3
"""Find a book in the Mac Kindle app's database without its ASIN, by the lengths of its highlights -> extents.json.

Run from the RUN DIRECTORY, with passages.json made from the page captures (passages.py gives its form):

    python3 passage_find.py [--db <ksdk_annotation_v1.db>]

The database holds each highlight's start and end position under a dataset named for the book's ASIN, and no title. The
script takes the length of every passage in book order. For each dataset it counts how many of those lengths appear in the
same order, within 2% or 3 characters. Highlights that touch in the database are joined first, because a passage shows them
as one. It reads positions alone, never a note or any text.

A long dataset matches many lengths by chance. So the script shuffles the passages 200 times and matches each shuffle too.
It accepts a dataset only where both of these hold, and exits 1 with nothing written where none does:

  1. At least half the passages match.
  2. The count is at least 8 standard deviations above the shuffles' average.

Measured on 13 finished books against 25 datasets, no wrong dataset rose more than 4 standard deviations above chance. The
database held 10 of the 13, and the right dataset passed both tests for 8. The other two are older e-books whose stored
positions do not count characters, and the script refused them. So a refusal says that the database lacks the book, or that
its lengths cannot show it. It never means "take the best of these".

extents.json holds the ASIN and the stored positions. passage_split.py stored uses them to split touching highlights. The
copy of the database goes in db/. It holds every book's highlights for the account, so delete it when the run is done.
"""
import argparse
import json
import os
import random
import sqlite3
import statistics
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from align_extents import copy_db, find_db  # noqa: E402
from passages import load_passages, outside_git, words, write_text  # noqa: E402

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
    o = ap.parse_args()
    outside_git('.')
    lengths = [sum(len(words(t)) for t in p['paras']) for p in load_passages()]
    found = {}
    db = sqlite3.connect(copy_db(o.db or find_db()))
    for name, s, e in db.execute(
            "select dataset_id, json_extract(serialized_payload, '$.start_position.shortPosition'), "
            "json_extract(serialized_payload, '$.end_position.shortPosition') from server_view "
            "where json_extract(serialized_payload, '$.type') = 'HIGHLIGHT'"):
        if s is not None and e is not None:
            found.setdefault(name, set()).add((int(s), int(e)))
    db.close()
    table = []
    for name, rows in found.items():
        got, best, z = score(lengths, [e - s + 1 for s, e in joined(rows)])
        table.append((z, got, best, len(rows), name))
    table.sort(reverse=True)
    print(f'{len(lengths)} passages against {len(table)} datasets')
    for z, got, best, n, name in table[:4]:
        print(f'  {name[:10]}: {got} of {len(lengths)} match, best shuffle {best}, {z:.1f} standard deviations above chance, '
              f'{n} stored highlights')
    good = [t for t in table if t[0] >= BAR and t[1] >= len(lengths) / 2]
    if len(good) != 1:
        sys.exit('REFUSED: ' + ('no dataset clearly beats chance, so the database does not show this book. Ask the user for '
                                'the ASIN or a notebook export.' if not good else
                                'more than one dataset clearly beats chance. Ask the user for the ASIN.'))
    name = good[0][4]
    write_text('extents.json', json.dumps({'asin': name[:10], 'rows': sorted(found[name])}) + '\n')
    print(f'wrote extents.json: {name[:10]}, {len(found[name])} highlights')
    print("note: db/ now holds a copy of the account's annotation database, which covers every book. Delete it when the run "
          'is done.')


if __name__ == '__main__':
    main()
