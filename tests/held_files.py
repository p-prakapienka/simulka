"""Files held by another program, as on Windows (antivirus, OneDrive): opening them or putting
another file in their place fails with PermissionError. So does deleting them, and renaming or
deleting a folder they are in."""
import os
import shutil
from unittest import mock


class Held(object):
    """with Held("notes.json"): every path with this text in it is held.

    times: only that many tries fail. kinds: what fails ("read", "write", "replace"); temporary
    files (.tmp) are never held. "replace" is also deleting the file and renaming its folder. but: paths with this text are left alone."""

    def __init__(self, part, times=None, kinds=("read", "write", "replace"), but=None):
        self.part, self.left, self.kinds, self.but = part, times, kinds, but
        real_open, real_replace = open, os.replace
        real_rename, real_remove, real_rmtree = os.rename, os.remove, shutil.rmtree

        def fake_open(file, mode="r", *args, **kwargs):
            self.check(file, "read" if "r" in mode and "+" not in mode else "write")
            return real_open(file, mode, *args, **kwargs)

        def fake_replace(src, dst, **kwargs):
            self.check(dst, "replace")
            return real_replace(src, dst, **kwargs)

        def fake_rename(src, dst, **kwargs):
            self.check_all(src)
            return real_rename(src, dst, **kwargs)

        def fake_remove(path, **kwargs):
            self.check(path, "replace")
            return real_remove(path, **kwargs)

        def fake_rmtree(path, *args, **kwargs):
            self.check_all(path)
            return real_rmtree(path, *args, **kwargs)
        self.patches = [mock.patch("builtins.open", fake_open), mock.patch("os.replace", fake_replace),
                        mock.patch("os.rename", fake_rename), mock.patch("os.remove", fake_remove),
                        mock.patch("shutil.rmtree", fake_rmtree)]

    def check_all(self, path):
        """A file, or a folder: every file in it."""
        if not os.path.isdir(path):
            self.check(path, "replace")
        for folder, _, names in os.walk(path):
            for name in names:
                self.check(os.path.join(folder, name), "replace")

    def check(self, path, kind):
        path = str(path)
        if (kind not in self.kinds or self.part not in path or path.endswith(".tmp")
                or self.but and self.but in path or self.left == 0):
            return
        if self.left is not None:
            self.left -= 1
        raise PermissionError(13, "The process cannot access the file", path)

    def __enter__(self):
        for p in self.patches:
            p.start()
        return self

    def __exit__(self, *exc):
        for p in self.patches:
            p.stop()
