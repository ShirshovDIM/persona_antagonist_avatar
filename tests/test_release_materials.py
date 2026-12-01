"""The shareable caption fits Telegram; only the approved binary and public contact are exempted."""
import importlib.util
from pathlib import Path
import struct
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("release_check", ROOT / "tools/public_check.py")
check = importlib.util.module_from_spec(spec)
spec.loader.exec_module(check)


class ReleaseMaterialTests(unittest.TestCase):
    def test_forwardable_caption(self):
        caption = (ROOT / check.TESTER_CAPTION).read_text(encoding="utf-8")
        self.assertLessEqual(len(caption.encode("utf-16-le")) // 2, 1024)
        self.assertIn("https://t.me/" + check.PUBLIC_HANDLE, caption)
        self.assertIn("/ask@" + check.PUBLIC_HANDLE, caption)
        self.assertIn("https://github.com/ShirshovDIM/persona_antagonist_avatar", caption)
        self.assertNotIn("?start=", caption)

    def test_published_mp4_is_streamable_not_an_lfs_pointer(self):
        data = (ROOT / check.INTRO).read_bytes()
        boxes = []
        pos = 0
        while pos < len(data):
            length, name = struct.unpack_from(">I4s", data, pos)
            self.assertGreaterEqual(length, 8)
            pos += length
            boxes.append(name)
        self.assertEqual(pos, len(data))
        self.assertEqual(boxes[0], b"ftyp")
        self.assertLess(boxes.index(b"moov"), boxes.index(b"mdat"))

    def test_narrow_exception_does_not_allow_other_clips_or_group_invites(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            intro = root / check.INTRO
            intro.parent.mkdir(parents=True)
            intro.write_bytes(b"unreviewed")
            intro.with_name("guest.mp4").write_bytes(b"private")
            caption = root / check.TESTER_CAPTION
            caption.parent.mkdir(parents=True)
            caption.write_text("https://t.me/" + check.PUBLIC_HANDLE + "?start=" + "exampleticket"*2, encoding="utf-8")
            other = root / "avatar/test.py"
            other.parent.mkdir()
            other.write_text("name = " + repr(check.PUBLIC_HANDLE), encoding="utf-8")
            _, errors = check.scan(root)
            self.assertIn((check.INTRO, "unreviewed intro bytes"), errors)
            self.assertIn(("docs/media/guest.mp4", "non-release file"), errors)
            self.assertIn((check.TESTER_CAPTION, "private Telegram link"), errors)
            self.assertIn(("avatar/test.py", "original operator setting"), errors)
