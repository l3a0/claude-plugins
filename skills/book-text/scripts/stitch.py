#!/usr/bin/env python3
"""Assemble a scanned book's column-split OCR into page-numbered text and reading parts.

    python3 stitch.py PAGE_DIR OCR_DIR RUN_DIR [--crops DIR] [--offset N] [--first-pass DIR] [--pages N]
                      [--part NAME:FIRST-LAST ...]

PAGE_DIR holds one image per PDF page, named the way pdfimages names them: p-001-000.png from `pdfimages -p -png`,
or p-000.png from `pdfimages -png`, both PDF page 1. --pages, the page count from pdfinfo, catches missing pages at
the end. OCR_DIR holds <stem>_body.ocr.tsv and, where the page has a margin crop, <stem>_margin.ocr.tsv. The script
stops when a crop's .tsv is missing or older than the crop, since that crop has not been read. The .tsv files alone do
not show that a page has a margin crop, so it looks for the crops in --crops, the folder prep.py wrote, or
RUN_DIR/clean without it. It stops when that folder lacks any page's body crop, since it then cannot tell which pages
have a margin, or lacks the margin crop of a margin .tsv. Each page block holds the body lines in reading order, with
a hyphen at a line end joined to a lowercase continuation, then one `[margin]` line carrying the margin column.
Without --offset, the offset comes from the page numbers in the first-pass OCR of whole pages, which --first-pass
names. Writes RUN_DIR/book_pages.txt and RUN_DIR/parts/NAME.txt, and lists the pages with no text and the pages whose
body is empty.
"""
import argparse, pathlib, re, sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import booktext  # noqa: E402


def tsv_lines(path):
    if not path.exists():
        return []
    # split, not splitlines, which also breaks a row at characters such as U+2028 and loses the rest of it.
    return [row.split('\t', 2)[2] for row in path.read_text(encoding='utf-8').split('\n') if row.count('\t') >= 2]


def page_text(body, margin):
    text = re.sub(r'-\n(?=[a-z])', '', '\n'.join(body))
    if margin:
        text += '\n[margin] ' + ' '.join(margin)
    return text


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('page_dir')
    ap.add_argument('ocr_dir')
    ap.add_argument('run_dir')
    ap.add_argument('--glob', default='p-*.png')
    ap.add_argument('--crops', help='folder of crops prep.py wrote, RUN_DIR/clean without this')
    ap.add_argument('--offset', type=int, help='PDF page number minus printed page number')
    ap.add_argument('--first-pass', help='folder of whole-page OCR, used to find the offset')
    ap.add_argument('--pages', type=int, help="the PDF's page count, from pdfinfo")
    ap.add_argument('--part', action='append', default=[], type=booktext.parse_part, metavar='NAME:FIRST-LAST')
    a = ap.parse_args(argv)

    pages = booktext.image_pages([p.stem for p in pathlib.Path(a.page_dir).glob(a.glob)])
    if a.pages is not None and len(pages) != a.pages:
        sys.exit(f'{a.page_dir} has images for {len(pages)} pages, not the {a.pages} the PDF holds')
    stems = list(pages.values())
    ocr = pathlib.Path(a.ocr_dir)
    crops = pathlib.Path(a.crops) if a.crops else pathlib.Path(a.run_dir) / 'clean'
    # prep.py writes every page a body crop, so a folder without one is not the folder it wrote, or not all of it,
    # and a margin crop missing there proves nothing.
    uncropped = [n for n, s in pages.items() if not (crops / f'{s}_body.png').exists()]
    if uncropped:
        sys.exit(f'{crops} has no body crop for {"any page" if len(uncropped) == len(pages) else f"PDF pages {uncropped}"}, so it cannot show which pages have a margin. '
                 'Pass --crops with the folder prep.py wrote, or rerun prep.py')
    other = [n for n, s in pages.items()
             if (ocr / f'{s}_margin.ocr.tsv').exists() and not (crops / f'{s}_margin.png').exists()]
    if other:
        sys.exit(f'{crops} has no margin crop for PDF pages {other}, but {ocr} holds OCR of one. If that OCR read '
                 'another folder, pass --crops with it. Otherwise empty both folders, then rerun prep.py '
                 'and ocr_pages.py')

    def unread(crop, text):
        # A .tsv older than its crop read an earlier cut. ocr_pages.py makes the same comparison.
        return crop.exists() and (not text.exists() or text.stat().st_mtime < crop.stat().st_mtime)

    failed = {name: [n for n, s in pages.items() if unread(crops / f'{s}_{name}.png', ocr / f'{s}_{name}.ocr.tsv')]
              for name in ('body', 'margin')}
    if any(failed.values()):
        sys.exit(' and '.join(f'no {name} OCR for PDF pages {ns}' for name, ns in failed.items() if ns)
                 + f', or it is older than the crop in {crops}. If the last OCR into {ocr} read another folder, pass '
                 '--crops with that folder. Otherwise rerun ocr_pages.py on these crops')

    offset = a.offset
    if offset is None:
        if not a.first_pass:
            sys.exit('pass --offset, or --first-pass so the offset can be found from page numbers')
        fp = pathlib.Path(a.first_pass)
        offset, agree, votes = booktext.find_offset([tsv_lines(fp / f'{s}.ocr.tsv') for s in stems])
        if offset is None:
            sys.exit('no page carries a header or footer number, so pass --offset')
        print(f'offset {offset} agrees with {agree} of {len(stems)} pages, votes {votes.most_common(3)}')

    blocks, blank, no_body = [], [], []
    for n, s in pages.items():
        body, margin = tsv_lines(ocr / f'{s}_body.ocr.tsv'), tsv_lines(ocr / f'{s}_margin.ocr.tsv')
        if not body:
            (no_body if margin else blank).append(n)
        blocks.append(booktext.block(n, offset, page_text(body, margin)))
    print(f'{len(blocks)} pages, {len(blank)} with no text: PDF pages {blank}')
    print(f'{len(no_body)} with margin text but an empty body: PDF pages {no_body}')
    booktext.write_book(a.run_dir, blocks, a.part)


if __name__ == '__main__':
    main()
