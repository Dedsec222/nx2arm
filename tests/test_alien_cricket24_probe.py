import importlib.util
from pathlib import Path
import unittest

PATH = Path(__file__).resolve().parents[1] / "nxnative/dm/gfx/tools/alien_cricket24_probe.py"
spec = importlib.util.spec_from_file_location("alien_cricket24_probe", PATH)
probe = importlib.util.module_from_spec(spec)
spec.loader.exec_module(probe)

def raw_frame(payload, checksum=False):
    # Single-segment frame, one raw last block, optional dummy checksum.
    # These tests check structural boundaries, not checksum validity.
    return (probe.MAGIC + bytes([0x20 | (4 if checksum else 0), len(payload)])
            + ((len(payload) << 3) | 1).to_bytes(3, "little") + payload
            + (b"\x00" * 4 if checksum else b""))

def wrapped(prefix, frame, tail=b""):
    return prefix.to_bytes(4, "little") + frame + tail

class Cricket24ProbeTests(unittest.TestCase):
    def test_decompressed_prefix(self):
        f = raw_frame(b"abc")
        d = probe.describe(wrapped(3, f))
        self.assertEqual(d["status"], "structural-ok")
        self.assertTrue(d["prefix_is_content_size"])
        self.assertFalse(d["prefix_is_frame_bytes"])
        self.assertEqual(d["trailing_bytes"], 0)

    def test_compressed_prefix_and_next_frame(self):
        f = raw_frame(b"abc")
        d = probe.describe(wrapped(len(f), f, f))
        self.assertTrue(d["prefix_is_frame_bytes"])
        self.assertTrue(d["next_frame"])
        self.assertEqual(d["trailing_bytes"], len(f))

    def test_prefixed_next_frame(self):
        f = raw_frame(b"abc")
        d = probe.describe(wrapped(3, f, wrapped(3, f)))
        self.assertTrue(d["next_prefixed_frame"])
        self.assertFalse(d["next_frame"])

    def test_truncated_and_checksum(self):
        f = raw_frame(b"abc", checksum=True)
        self.assertEqual(probe.describe(wrapped(3, f[:-1]))["status"], "truncated-checksum")
        self.assertEqual(probe.describe(wrapped(3, f))["trailing_bytes"], 0)
        self.assertEqual(probe.describe(wrapped(3, raw_frame(b"abc")[:-1]))["status"], "truncated-block")

    def test_invalid_header(self):
        self.assertEqual(probe.frame_info(b"1234" + probe.MAGIC + b"\x28")["status"], "reserved-header-bit")
        self.assertEqual(probe.frame_info(b"1234")["status"], "no-frame")

if __name__ == "__main__":
    unittest.main()
