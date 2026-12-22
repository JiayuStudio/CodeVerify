"""Opt-in, static frame arithmetic and per-channel PCM checks through portable.run."""
import json
import struct
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import portable as cv


class ContractPlus(unittest.TestCase):
    def setUp(self):
        local = tempfile.TemporaryDirectory()
        self.addCleanup(local.cleanup)
        self.root = Path(local.name)

    def verify(self, name, data, rules, status):
        path = self.root/name
        path.write_bytes(data)
        report = cv.run([str(path)], rules)
        self.assertEqual(report["status"], status, report)
        self.assertEqual(path.read_bytes(), data)
        self.assertEqual(report["rules"], rules)
        return report["items"][0]

    def check_python(self, expression, status, signature="ms, *, rate", prefix="", **extra):
        expected = {"name": "cue_frame", "args": ["ms"], "kwonly": ["rate"], **extra}
        source = f'{prefix}def cue_frame({signature}):\n    return {expression}\n'
        return self.verify("cue.py", source.encode(), {"python_signature": expected}, status)

    def test_frames_static_equivalents(self):
        for expression in ("(ms * rate + 500) // 1000",
                           "divmod(ms * rate + 500, 1000)[0]",
                           "(ms * rate * 2 + 1000) // 2000",
                           "int(ms * rate / 1000 + 0.5)"):
            with self.subTest(expression=expression):
                result = self.check_python(expression, "pass", prefix='"Standalone."\n',
                                           half_up_rates=[44100, 48000])
                self.assertIn("600000", result["summary"])

    def test_frames_counterexamples(self):
        expression = "round(ms * rate / 1000)"
        self.check_python(expression, "pass")  # signature only
        self.check_python(expression, "pass", half_up_rates=[48000])
        item = self.check_python(expression, "fail", half_up_rates=[44100, 48000])
        self.assertIn("ms=5, rate=44100", item["summary"])
        self.assertIn("221", item["summary"])
        self.assertIn("220", item["summary"])
        item = self.check_python("ms * rate / 1000", "fail", half_up_rates=[48000])
        self.assertIn("float", item["summary"])
        item = self.check_python("(ms*rate+500)//1000 + ms//600000", "fail", half_up_rates=[48000])
        self.assertIn("ms=600000", item["summary"])
        for signature in ("ms, *, rate=44100", "ms, /, *, rate"):
            self.check_python("0", "fail", signature=signature, half_up_rates=[44100])
        self.check_python("rate // ms", "fail", half_up_rates=[48000])

    def test_frames_uncovered_and_invalid(self):
        marker = self.root / "never"
        for prefix, expression in (("", f"open({str(marker)!r},'w')"), ("@intercept\n", "0"),
                                   ("round = 0\n", "round(ms)"), ("", "2**32"),
                                   ("", "0 if ms > 5 else 1")):
            self.check_python(expression, "unsupported", prefix=prefix, half_up_rates=[44100])
        self.assertFalse(marker.exists())
        for invalid in (None, True, [True], [1.5], [], [44100, 44100], [0], [384001], [1,2,3,4,5]):
            self.check_python("0", "unsupported", half_up_rates=invalid)
        self.check_python("0", "unsupported", args=["x"], half_up_rates=[44100])

    def check_wave(self, width, samples, status, **extra):
        step = width * 3
        fmt = struct.pack("<HHIIHH", 1, 3, 48000, 48000*step, step, width*8)
        body = (b"WAVEfmt " + struct.pack("<I", len(fmt)) + fmt + b"JUNK\x01\0\0\0x\0" +
                b"data" + struct.pack("<I", len(samples)) + samples + b"\0"*(len(samples)%2))
        raw = b"RIFF" + struct.pack("<I", len(body)) + body
        spec = dict(rate=48000, channels=3, bits=width*8, frames=len(samples)//step, **extra)
        return self.verify("loop.wav", raw, {"pcm_wave": spec}, status)

    def test_signal_all_depths_and_chunk_edges(self):
        for width in (1, 2, 3, 4):
            with self.subTest(bits=width*8):
                silent = bytes([128]) if width == 1 else bytes(width)
                # Nonzero high byte only. For unsigned 8 bit, zero is signal.
                audible = bytes(1) if width == 1 else bytes(width-1)+b"\x01"
                data = (audible + silent + audible) * 100000
                self.check_wave(width, data, "review")
                self.check_wave(width, data, "review", require_signal=False)
                item = self.check_wave(width, data, "fail", require_signal=True)
                self.assertIn("[2]", item["summary"])
                item = self.check_wave(width, data + silent + audible + silent,
                                       "review", require_signal=True)
                self.assertTrue(item["details"]["technical_pass"])
                self.assertIn("3 个声道", item["summary"])
        self.check_wave(1, bytes(3), "unsupported", require_signal=1)
        self.check_wave(1, bytes(3), "unsupported", require_signals=True)


if __name__ == "__main__":
    unittest.main()
