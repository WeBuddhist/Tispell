"""The command line: fix a text file line by line."""
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from tibetan_particles.cli import main  # noqa: E402
from tibetan_particles.segment import active_backend  # noqa: E402

BOOK = "བོད་གྱི་སྐད་ཡིག།\r\n\r\nཁྱིམ་ཀྱིས་ལས་ཀ་བྱས།\nཨོཾ་ཧཱུྃ་བོད་གྱི་པདྨ་ཧཱུྃ། བོད་གྱི་སྐད།\n"
FIXED = "བོད་ཀྱི་སྐད་ཡིག།\r\n\r\nཁྱིམ་གྱིས་ལས་ཀ་བྱས།\nཨོཾ་ཧཱུྃ་བོད་གྱི་པདྨ་ཧཱུྃ། བོད་ཀྱི་སྐད།\n"


class TestCli(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.src = self.dir / "book.txt"
        self.src.write_bytes(BOOK.encode("utf-8"))

    def run_cli(self, *args):
        return main([str(self.src), *map(str, args)])

    def test_default_output_name_and_line_endings_are_kept(self):
        self.assertEqual(self.run_cli("--no-botok"), 0)
        out = self.dir / "book.fixed.txt"
        self.assertEqual(out.read_bytes().decode("utf-8"), FIXED)
        self.assertEqual(self.src.read_bytes().decode("utf-8"), BOOK)       # the input is never touched

    def test_report_lists_swaps_and_protected_skips(self):
        out, rep = self.dir / "o.txt", self.dir / "r.tsv"
        self.assertEqual(self.run_cli("--no-botok", "-o", out, "--report", rep), 0)
        rows = [l.split("\t") for l in rep.read_text(encoding="utf-8").splitlines()]
        self.assertEqual(rows[0], ["line", "offset", "found", "expected", "status"])
        statuses = sorted(r[4] for r in rows[1:])
        self.assertEqual(statuses, ["applied", "applied", "applied", "skipped_protected"])

    def test_no_protect_changes_the_mantra_clause_too(self):
        out = self.dir / "o.txt"
        self.assertEqual(self.run_cli("--no-botok", "--no-protect", "-o", out), 0)
        self.assertIn("ཨོཾ་ཧཱུྃ་བོད་ཀྱི་པདྨ་ཧཱུྃ།", out.read_text(encoding="utf-8"))

    def test_will_not_overwrite_the_input(self):
        with self.assertRaises(SystemExit):
            self.run_cli("-o", self.src)

    def test_missing_file_is_an_error(self):
        with self.assertRaises(SystemExit):
            main([str(self.dir / "nope.txt")])

    @unittest.skipUnless(active_backend(), "needs Botok")
    def test_botok_run_matches(self):
        out = self.dir / "o.txt"
        self.assertEqual(self.run_cli("-o", out), 0)
        self.assertEqual(out.read_bytes().decode("utf-8"), FIXED)


if __name__ == "__main__":
    unittest.main()
