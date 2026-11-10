import json
import os
import tempfile
import unittest
from pathlib import Path

from tests import stub  # noqa: F401  (sets sys.path)
from tibetan_spellcheck import config as cfg
from tibetan_spellcheck.config import Settings, load_settings


class TestSettings(unittest.TestCase):
    def test_defaults_are_the_old_hardcoded_values(self):
        s = Settings()
        self.assertEqual((s.num_beams, s.repetition_penalty, s.early_stopping), (3, 1.1, True))
        self.assertEqual((s.max_new_tokens_ratio, s.max_chunk_chars, s.batch_size), (1.5, 160, 32))
        self.assertEqual((s.normalize_output, s.fix_particles, s.add_shad_space), (True, False, False))

    def test_replace_ignores_none(self):
        s = Settings().replace(fix_particles=True, batch_size=None)
        self.assertTrue(s.fix_particles)
        self.assertEqual(s.batch_size, 32)

    def test_bad_values_are_rejected(self):
        for bad in ({"num_beams": 0}, {"batch_size": "8"}, {"fix_particles": 1}, {"repetition_penalty": -1},
                    {"num_beams": True}):
            with self.subTest(bad=bad):
                with self.assertRaises(ValueError):
                    Settings(**bad)

    def test_unknown_key_is_rejected_by_name(self):
        with self.assertRaises(ValueError) as cm:
            Settings.from_dict({"num_beam": 5})
        self.assertIn("num_beam", str(cm.exception))

    def test_int_is_accepted_for_a_float_setting(self):
        self.assertEqual(Settings(repetition_penalty=2).repetition_penalty, 2.0)


class TestLoading(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self._env = os.environ.pop(cfg.ENV_VAR, None)

    def tearDown(self):
        os.environ.pop(cfg.ENV_VAR, None)
        if self._env is not None:
            os.environ[cfg.ENV_VAR] = self._env
        self.tmp.cleanup()

    def test_no_file_gives_defaults(self):
        self.assertEqual(load_settings(), Settings())

    def test_json_file(self):
        p = self.dir / "c.json"
        p.write_text(json.dumps({"num_beams": 5, "fix_particles": True}))
        s = load_settings(p)
        self.assertEqual((s.num_beams, s.fix_particles, s.batch_size), (5, True, 32))

    def test_yaml_file(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("pyyaml not installed")
        p = self.dir / "c.yaml"
        p.write_text("num_beams: 4\nadd_shad_space: true\n")
        s = load_settings(p)
        self.assertEqual((s.num_beams, s.add_shad_space), (4, True))

    def test_empty_file_gives_defaults(self):
        p = self.dir / "c.json"
        p.write_text("")
        self.assertEqual(load_settings(p), Settings())

    def test_the_shipped_config_yaml_equals_the_defaults(self):
        try:
            import yaml  # noqa: F401
        except ImportError:
            self.skipTest("pyyaml not installed")
        self.assertEqual(load_settings(Path(__file__).resolve().parents[1] / "config.yaml"), Settings())

    def test_env_var_and_cache_follow_the_file(self):
        p = self.dir / "c.json"
        p.write_text(json.dumps({"batch_size": 7}))
        os.environ[cfg.ENV_VAR] = str(p)
        self.assertEqual(cfg.get_settings().batch_size, 7)
        p.write_text(json.dumps({"batch_size": 9}))
        os.utime(p, ns=(10**18, 10**18 + 5))
        self.assertEqual(cfg.get_settings().batch_size, 9)


if __name__ == "__main__":
    unittest.main()
