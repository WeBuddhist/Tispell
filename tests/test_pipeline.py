"""Pipeline behavior with a stand-in model: parity with the old defaults, precedence of
overrides over config, and the structured (delta) output."""
import contextlib
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from tests.stub import C, fake_model
from tibetan_spellcheck.config import ENV_VAR, Settings
from tibetan_spellcheck.results import diff_edits

TEXT = "བོད་ཀྱི་སྐད་ཡིག།ཁང་ཀྱི་ནང་ན།\nཡུལ་ཀྱི་མི་མང་།"
MANTRA_LINE = "ཨོཾ་ཧཱུྃ་བོད་ཀྱི་པདྨ་ཧཱུྃ།"


def apply_edits(original, edits):
    """Rebuild the corrected text from the original and the reported spans."""
    for e in sorted(edits, key=lambda e: -e["start"]):
        original = original[:e["start"]] + e["corrected"] + original[e["end"]:]
    return original


@mock.patch.object(C, "generate_batch", fake_model)
class TestDefaultsAreUnchanged(unittest.TestCase):
    def setUp(self):
        os.environ.pop(ENV_VAR, None)

    def test_defaults_run_no_particle_step(self):
        out = C.correct([TEXT])[0]
        self.assertEqual(out, "བོད་གྱི་སྐད་ཡིགས།ཁང་གྱི་ནང་ན།\nཡུལ་གྱི་མི་མང་།")   # the stub's wrong particles stay

    def test_fix_particles_flag_turns_step_4_on(self):
        out = C.correct([TEXT], fix_particles=True)[0]
        self.assertEqual(out, "བོད་ཀྱི་སྐད་ཡིགས།ཁང་གི་ནང་ན།\nཡུལ་གྱི་མི་མང་།")

    def test_correct_lines_returns_the_old_shape(self):
        results, failed = C.correct_lines(TEXT.split("\n"))
        self.assertEqual((len(results), failed), (2, []))
        self.assertTrue(all(isinstance(r, str) for r in results))

    def test_blank_and_whitespace_lines_pass_through(self):
        self.assertEqual(C.correct(["", "   "]), ["", "   "])


@mock.patch.object(C, "generate_batch", fake_model)
class TestPrecedence(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "c.json"
        self.path.write_text(json.dumps({"fix_particles": True}))
        os.environ[ENV_VAR] = str(self.path)

    def tearDown(self):
        os.environ.pop(ENV_VAR, None)
        self.tmp.cleanup()

    def test_config_file_turns_step_4_on(self):
        self.assertEqual(C.correct([TEXT])[0].split("\n")[1], "ཡུལ་གྱི་མི་མང་།")
        self.assertIn("ཁང་གི", C.correct([TEXT])[0])

    def test_explicit_argument_beats_the_file(self):
        self.assertIn("ཁང་གྱི", C.correct([TEXT], fix_particles=False)[0])

    def test_settings_object_beats_the_environment(self):
        self.assertIn("ཁང་གྱི", C.correct([TEXT], settings=Settings(fix_particles=False))[0])


@mock.patch.object(C, "generate_batch", fake_model)
class TestDetailedOutput(unittest.TestCase):
    def setUp(self):
        os.environ.pop(ENV_VAR, None)

    def test_shape_and_consistency_with_correct(self):
        d = C.correct_detailed([TEXT], fix_particles=True)[0]
        self.assertEqual(d["original"], TEXT)
        self.assertEqual(d["corrected"], C.correct([TEXT], fix_particles=True)[0])
        self.assertTrue(d["changed"])
        for key in ("edits", "particles", "meta"):
            self.assertIn(key, d)
        self.assertEqual({"enabled", "backend", "groups", "protect_spans", "triggered", "applied", "skipped_protected"},
                         set(d["particles"]))
        self.assertEqual({"model", "device", "tokenizer_backend", "particles_backend", "elapsed_s", "lines", "failed_lines",
                          "chunks", "settings"}, set(d["meta"]))

    def test_edits_rebuild_the_corrected_text_exactly(self):
        for fp in (False, True):
            d = C.correct_detailed([TEXT, MANTRA_LINE, ""], fix_particles=fp)
            for item in d:
                with self.subTest(fix_particles=fp, text=item["original"]):
                    self.assertEqual(apply_edits(item["original"], item["edits"]), item["corrected"])

    def test_edit_spans_slice_both_texts(self):
        d = C.correct_detailed([TEXT], fix_particles=True)[0]
        for e in d["edits"]:
            self.assertEqual(d["original"][e["start"]:e["end"]], e["original"])
            self.assertEqual(d["corrected"][e["corrected_start"]:e["corrected_end"]], e["corrected"])

    def test_step_4_trigger_flag(self):
        off = C.correct_detailed([TEXT])[0]["particles"]
        on = C.correct_detailed([TEXT], fix_particles=True)[0]["particles"]
        self.assertEqual((off["enabled"], off["triggered"], off["applied"]), (False, False, []))
        self.assertEqual((on["enabled"], on["triggered"]), (True, True))
        self.assertGreaterEqual(len(on["applied"]), 1)
        e = on["applied"][0]
        self.assertEqual({"line", "start", "end", "found", "expected"}, set(e))
        self.assertNotEqual(e["found"], e["expected"])

    def test_clean_text_does_not_trigger_step_4(self):
        d = C.correct_detailed(["ཁང་གི་ནང་ན།"], fix_particles=True)[0]
        self.assertFalse(d["particles"]["triggered"])
        self.assertFalse(d["changed"])
        self.assertEqual(d["edits"], [])

    def test_protected_mantra_line_is_reported_as_skipped_and_left_alone(self):
        d = C.correct_detailed([MANTRA_LINE + "\n" + "བོད་ཀྱི་སྐད།"], fix_particles=True)[0]
        p = d["particles"]
        self.assertTrue(p["triggered"])                          # the prose line was fixed
        self.assertTrue(all(e["line"] == 1 for e in p["applied"]))
        self.assertTrue(p["skipped_protected"])                  # the mantra line was not
        self.assertTrue(all(e["line"] == 0 for e in p["skipped_protected"]))
        self.assertIn("བོད་གྱི་པདྨ", d["corrected"].split("\n")[0])

    def test_protect_spans_can_be_turned_off(self):
        d = C.correct_detailed([MANTRA_LINE], fix_particles=True, protect_spans=False)[0]
        self.assertTrue(d["particles"]["triggered"])
        self.assertEqual(d["particles"]["skipped_protected"], [])

    def test_failed_line_is_reported_not_raised(self):
        def flaky(chunks, device, settings=None):
            if any("ཁང" in c for c in chunks):
                raise RuntimeError("boom")
            return fake_model(chunks, device, settings)
        with mock.patch.object(C, "generate_batch", flaky):
            d = C.correct_detailed([TEXT])[0]
            self.assertEqual(d["meta"]["failed_lines"], [0])
            self.assertEqual(d["corrected"].split("\n")[0], TEXT.split("\n")[0])   # unchanged
            with self.assertRaises(RuntimeError):
                C.correct([TEXT])

    def test_settings_are_echoed_in_meta(self):
        d = C.correct_detailed([TEXT], batch_size=5)[0]
        self.assertEqual(d["meta"]["settings"]["batch_size"], 5)
        self.assertEqual(d["meta"]["settings"]["num_beams"], 3)

    def test_result_is_json_serializable(self):
        json.dumps(C.correct_detailed([TEXT], fix_particles=True), ensure_ascii=False)

    def test_multiple_texts_are_independent(self):
        a, b = C.correct_detailed([TEXT, "ཁང་གི་ནང་ན།"], fix_particles=True)
        self.assertTrue(a["changed"])
        self.assertFalse(b["changed"])
        self.assertEqual(b["meta"]["lines"], 1)


class TestDiffEdits(unittest.TestCase):
    def test_offsets_with_a_base(self):
        e = diff_edits("abc", "aXc", a_offset=10, b_offset=20)
        self.assertEqual(e, [{"type": "replace", "start": 11, "end": 12, "original": "b",
                              "corrected_start": 21, "corrected_end": 22, "corrected": "X"}])

    def test_insert_and_delete(self):
        self.assertEqual([x["type"] for x in diff_edits("ab", "abc")], ["insert"])
        self.assertEqual([x["type"] for x in diff_edits("abc", "ab")], ["delete"])
        self.assertEqual(diff_edits("same", "same"), [])


@mock.patch.object(C, "generate_batch", fake_model)
class TestCli(unittest.TestCase):
    def run_cli(self, argv):
        from tibetan_spellcheck import cli
        out = io.StringIO()
        with mock.patch.object(cli, "get_model", lambda: None), contextlib.redirect_stdout(out), \
                contextlib.redirect_stderr(io.StringIO()):
            code = cli.main(argv)
        return code, out.getvalue()

    def setUp(self):
        os.environ.pop(ENV_VAR, None)
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_text_json_output(self):
        code, out = self.run_cli(["--text", TEXT.split("\n")[0], "--fix-particles", "--json"])
        d = json.loads(out)
        self.assertEqual(code, 0)
        self.assertTrue(d["particles"]["triggered"])
        self.assertEqual(d["original"], TEXT.split("\n")[0])

    def test_text_plain_output_is_unchanged_in_shape(self):
        code, out = self.run_cli(["--text", "བོད་ཀྱི་སྐད།"])
        self.assertEqual(out.strip(), "བོད་གྱི་སྐད།")

    def test_file_json_output(self):
        src = self.dir / "in.txt"
        src.write_text(TEXT, encoding="utf-8")
        code, _ = self.run_cli([str(src), "--fix-particles", "--json"])
        d = json.loads((self.dir / "in.corrected.json").read_text(encoding="utf-8"))
        self.assertEqual(code, 0)
        self.assertEqual(d["meta"]["lines"], 2)
        self.assertEqual(apply_edits(d["original"], d["edits"]), d["corrected"])

    def test_file_plain_output_still_written(self):
        src = self.dir / "in.txt"
        src.write_text(TEXT, encoding="utf-8")
        self.run_cli([str(src)])
        self.assertTrue((self.dir / "in.corrected.txt").exists())

    def test_config_flag_and_no_flag_override(self):
        cfgfile = self.dir / "c.json"
        cfgfile.write_text(json.dumps({"fix_particles": True}))
        _, on = self.run_cli(["--text", "ཁང་ཀྱི་ནང་ན།", "--config", str(cfgfile)])
        _, off = self.run_cli(["--text", "ཁང་ཀྱི་ནང་ན།", "--config", str(cfgfile), "--no-fix-particles"])
        self.assertEqual(on.strip(), "ཁང་གི་ནང་ན།")
        self.assertEqual(off.strip(), "ཁང་གྱི་ནང་ན།")


if __name__ == "__main__":
    unittest.main()
