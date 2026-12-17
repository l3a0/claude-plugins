"""Write an output file without losing an input or an earlier output.

The `kindle-highlights` and `book-to-rules` skills each keep a copy of this file, because a skill's scripts run from
its own folder. `tests/test_book_to_rules.py` fails when the two copies differ.
"""
import errno
import os
import shutil


def same_file(a, b):
    """Whether two paths name one file. Where both exist the disk decides, because macOS ignores case in a name and
    a hard link gives one file two names. Where one is missing the resolved paths are compared. Any other error from
    the disk stops the script, because it does not show that the file is absent."""
    try:
        return os.path.samefile(a, b)
    except FileNotFoundError:
        return os.path.realpath(a) == os.path.realpath(b)


def write_text(path, text):
    """Write text to path as UTF-8, whole or not at all.

    The text goes to a temporary file beside the output, which then replaces the output in one step. A write that
    fails part way raises, removes the temporary file and leaves the earlier output as it was. A symlink stays a
    symlink and its target is replaced. An output the user may not write to is refused, as open() refuses it, and a
    pipe or a device is written directly, because it cannot be replaced.
    """
    target = os.path.realpath(path)
    exists = os.path.exists(target)
    if exists and not os.path.isfile(target):
        with open(target, 'w', encoding='utf-8') as f:
            f.write(text)
        return
    if exists and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
    tmp = f'{target}.{os.getpid()}.tmp'
    f = open(tmp, 'x', encoding='utf-8')  # 'x' stops on a file that is already there rather than replace it
    try:
        with f:
            f.write(text)
        if exists:
            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    except BaseException:
        os.unlink(tmp)
        raise
