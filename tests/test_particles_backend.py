"""particles_backend: 'botok' stops at once when Botok is missing; the run reports its backend."""
import unittest
from unittest import mock

from tests.stub import C, fake_model
from tibetan_spellcheck.config import Settings

SENT = "སྐད་ཡིག་ཁང་ཀྱི་ནང་ན།"


class TestParticlesBackend(unittest.TestCase):
    def test_default_is_botok(self):
        self.assertEqual(Settings().particles_backend, "botok")

    def test_must_be_a_known_name(self):
        for bad in ("auto", "", None, 1):
            with self.assertRaises(ValueError):
                Settings(particles_backend=bad)

    @mock.patch.object(C, "active_backend", lambda: None)
    @mock.patch.object(C, "generate_batch", side_effect=AssertionError("model must not run"))
    def test_botok_missing_stops_before_the_model_runs(self, _):
        with self.assertRaisesRegex(RuntimeError, "particles_backend is 'botok'"):
            C.correct_detailed([SENT], fix_particles=True)

    @mock.patch.object(C, "active_backend", lambda: None)
    @mock.patch.object(C, "generate_batch", fake_model)
    def test_regex_backend_runs_without_botok_and_says_so(self):
        d = C.correct_detailed([SENT], fix_particles=True, particles_backend="regex")[0]
        self.assertEqual(d["particles"]["backend"], "regex")
        self.assertEqual(d["meta"]["particles_backend"], "regex")
        self.assertEqual(d["corrected"], "སྐད་ཡིགས་ཁང་གི་ནང་ན།")

    @mock.patch.object(C, "active_backend", lambda: None)
    @mock.patch.object(C, "generate_batch", fake_model)
    def test_botok_is_not_checked_when_particles_are_off(self):
        d = C.correct_detailed([SENT])[0]
        self.assertEqual(d["particles"]["backend"], "off")

    @mock.patch.object(C, "active_backend", lambda: "py")
    @mock.patch.object(C, "generate_batch", fake_model)
    def test_the_report_names_the_active_backend(self):
        d = C.correct_detailed([SENT], fix_particles=True)[0]
        self.assertEqual(d["particles"]["backend"], "botok-py")
        self.assertEqual(d["meta"]["settings"]["particles_backend"], "botok")


if __name__ == "__main__":
    unittest.main()
