"""Write an output file without losing an input or an earlier output.

Each skill whose scripts import this file keeps a copy of it, because a skill's scripts run from its own folder.
`tests/test_book_to_rules.py` fails when two copies differ.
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
    """Write text to path as UTF-8 with write_bytes, which says what a failed write leaves. Line endings stay as they
    are in the text."""
    write_bytes(path, text.encode('utf-8'))


def write_bytes(path, data):
    """Write data to path, so that a write that fails leaves the earlier output as it was.

    The data goes to a temporary file beside the output, which then replaces the output in one step. A write that
    fails part way raises and removes the temporary file. A symlink stays a symlink and its target is replaced. An
    output the user may not write to is refused, as open() refuses it, and a pipe is written directly, because it
    cannot be replaced.

    The output becomes a new file that keeps the earlier one's mode, which has five prices. Its folder must allow new
    files. A hard link to the earlier output keeps the earlier text. Finder tags, other extended attributes and an
    access control list are lost, and the owner and group become a new file's. A script killed part way can leave
    <output>.<process id>.tmp behind. On macOS, /dev/stdout redirected to a file fails, so name the file instead.
    """
    if os.path.exists(path) and not os.path.isfile(path):
        with open(path, 'wb') as f:
            f.write(data)
        return
    target = os.path.realpath(path)
    exists = os.path.exists(target)
    if exists and not os.path.exists(path):
        # realpath reads new/../x as x even where new does not exist, in the path or in a link's target. A caller's
        # check on the path then finds nothing there, and x would be replaced. open() refuses such a path too.
        raise FileNotFoundError(errno.ENOENT, os.strerror(errno.ENOENT), path)
    if exists and not os.access(target, os.W_OK):
        raise PermissionError(errno.EACCES, os.strerror(errno.EACCES), path)
    tmp = f'{target}.{os.getpid()}.tmp'
    # 'x' stops on a file that is already there rather than replace it. A copy of an earlier output starts out private,
    # because that output may be.
    f = open(tmp, 'xb', opener=lambda name, flags: os.open(name, flags, 0o600 if exists else 0o666))
    try:
        with f:
            f.write(data)
        if exists:
            shutil.copymode(target, tmp)
        os.replace(tmp, target)
    except BaseException:
        os.unlink(tmp)
        raise
