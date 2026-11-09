"""Package-level checks: the package stays light and its public API stays put."""
import subprocess
import sys
import unittest
from pathlib import Path

SRC = str(Path(__file__).resolve().parents[1] / "src")


class TestPackage(unittest.TestCase):
    def test_import_does_not_load_a_model_stack(self):
        code = ("import sys; sys.path.insert(0, %r); import tibetan_particles; "
                "bad = [m for m in ('torch', 'transformers') if m in sys.modules]; "
                "sys.exit(1 if bad else 0)" % SRC)
        self.assertEqual(subprocess.run([sys.executable, "-c", code]).returncode, 0)

    def test_public_api(self):
        sys.path.insert(0, SRC)
        import tibetan_particles as tp
        for name in tp.__all__:
            self.assertTrue(hasattr(tp, name), name)
        self.assertEqual(tp.fix_genitive_particles("བོད་གྱི་སྐད་ཡིག།", use_botok=False), "བོད་ཀྱི་སྐད་ཡིག།")


if __name__ == "__main__":
    unittest.main()
