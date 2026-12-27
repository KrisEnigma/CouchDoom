"""Folder priority in PK3 lookups and corrupt WAD directories."""
import struct
import zipfile

import pytest

from couch_doom.archive import Zip, open_archive


def test_lump_and_lump_source_follow_folder_order(tmp_path):
    path = tmp_path / "a.pk3"
    with zipfile.ZipFile(path, "w") as z:
        z.writestr("sounds/x.ogg", b"second")
        z.writestr("music/x.ogg", b"first")
    archive = Zip(path)
    folders = ("music/", "sounds/")
    assert archive.lump("x", folders) == b"first"
    assert archive.lump_source("x", folders).member == "music/x.ogg"
    archive.close()


@pytest.mark.parametrize("count, offset", [(-1, 12), (2**31 - 1, 12), (0, -1)])
def test_corrupt_wad_directory_is_refused(tmp_path, count, offset):
    path = tmp_path / "bad.wad"
    path.write_bytes(struct.pack("<4sii", b"PWAD", count, offset))
    assert open_archive(path) is None
