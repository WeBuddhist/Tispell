"""Request checks, the bearer token, and diff rendering. No model and no Modal."""
import unittest

from tibetan_particles import fix_particles, fix_with_report

from tibetan_spellcheck.service import (EXAMPLES, MAX_TEXT_CHARS, RequestError, bearer_ok,
                                        example_by_title, format_status, load_txt,
                                        render_diff_html, validate_correct_request, with_runtime)


class TestValidate(unittest.TestCase):
    def test_text_only_uses_server_defaults(self):
        text, overrides = validate_correct_request({"text": "བོད།"})
        self.assertEqual(text, "བོད།")
        self.assertEqual(overrides, {})

    def test_null_optional_means_not_given(self):
        _, overrides = validate_correct_request({
            "text": "བོད།", "fix_particles": None, "guards": None,
            "particle_groups": None, "add_shad_space": None,
        })
        self.assertEqual(overrides, {})

    def test_explicit_fields(self):
        _, overrides = validate_correct_request({
            "text": "ཁ།", "fix_particles": True, "guards": "balanced",
            "particle_groups": ["genitive", "quote"], "add_shad_space": False,
        })
        self.assertEqual(overrides["fix_particles"], True)
        self.assertEqual(overrides["guards"], "balanced")
        self.assertEqual(overrides["particle_groups"], ["genitive", "quote"])
        self.assertEqual(overrides["add_shad_space"], False)

    def test_empty_text_is_allowed(self):
        text, _ = validate_correct_request({"text": ""})
        self.assertEqual(text, "")

    def test_rejects_a_non_object(self):
        for bad in (None, ["text"], "བོད།", 3):
            with self.subTest(bad=bad):
                with self.assertRaises(RequestError):
                    validate_correct_request(bad)

    def test_rejects_missing_or_non_string_text(self):
        for payload in ({}, {"text": None}, {"text": 1}, {"fix_particles": True}):
            with self.subTest(payload=payload):
                with self.assertRaises(RequestError) as cm:
                    validate_correct_request(payload)
                self.assertIn("text", str(cm.exception))

    def test_rejects_unknown_fields(self):
        with self.assertRaises(RequestError) as cm:
            validate_correct_request({"text": "ཁ།", "detailed": True})
        self.assertIn("detailed", str(cm.exception))

    def test_rejects_bad_guards_and_groups(self):
        for payload in (
            {"text": "ཁ།", "guards": "strictest"},
            {"text": "ཁ།", "guards": "Off"},
            {"text": "ཁ།", "particle_groups": []},
            {"text": "ཁ།", "particle_groups": ["nope"]},
            {"text": "ཁ།", "particle_groups": "genitive"},
            {"text": "ཁ།", "fix_particles": "yes"},
            {"text": "ཁ།", "add_shad_space": 1},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(RequestError):
                    validate_correct_request(payload)

    def test_rejects_text_over_the_cap(self):
        with self.assertRaises(RequestError) as cm:
            validate_correct_request({"text": "ཀ" * (MAX_TEXT_CHARS + 1)})
        self.assertIn(str(MAX_TEXT_CHARS), str(cm.exception))


class TestBearer(unittest.TestCase):
    def test_matching_token(self):
        self.assertTrue(bearer_ok("Bearer secret-token", "secret-token"))
        self.assertTrue(bearer_ok("bearer secret-token", "secret-token"))

    def test_rejects_wrong_missing_and_empty(self):
        for header, expected in (
            ("Bearer no", "secret-token"),
            ("Bearer secret-token", "other"),
            ("secret-token", "secret-token"),
            ("Bearer", "secret-token"),
            ("Bearer ", "secret-token"),
            ("Bearer secret token", "secret token"),
            ("", "secret-token"),
            (None, "secret-token"),
            ("Bearer secret-token", ""),
            ("Bearer secret-token", None),
            ("Basic secret-token", "secret-token"),
        ):
            with self.subTest(header=header, expected=expected):
                self.assertFalse(bearer_ok(header, expected))

    def test_length_difference_does_not_raise(self):
        self.assertFalse(bearer_ok("Bearer abc", "abcd"))


class TestDiff(unittest.TestCase):
    def test_no_changes(self):
        out = render_diff_html("ཁང་གི་ནང་ན།", "ཁང་གི་ནང་ན།")
        self.assertIn("No changes.", out)
        self.assertNotIn("<del", out)
        self.assertNotIn("<ins", out)
        self.assertIn("ཁང་གི་ནང་ན།", out)

    def test_replace_shows_both_sides(self):
        out = render_diff_html("abc", "aXc")
        self.assertIn('<del class="diff-del">b</del>', out)
        self.assertIn('<ins class="diff-ins">X</ins>', out)
        self.assertNotIn("No changes.", out)

    def test_insert_and_delete(self):
        self.assertIn('<ins class="diff-ins">c</ins>', render_diff_html("ab", "abc"))
        self.assertIn('<del class="diff-del">c</del>', render_diff_html("abc", "ab"))

    def test_escapes_html(self):
        out = render_diff_html("<script>alert(1)</script>", "ok")
        visible = out
        for tag in ('<div class="diff">', "</div>", '<del class="diff-del">', "</del>",
                    '<ins class="diff-ins">', "</ins>", '<p class="diff-same">', "</p>"):
            visible = visible.replace(tag, "")
        self.assertNotIn("<script>", visible)
        self.assertNotIn("<", visible)
        self.assertIn("&lt;", out)
        self.assertIn("ok", out)

    def test_keeps_newlines(self):
        out = render_diff_html("a\nb", "a\nc")
        self.assertIn("a\n", out)
        self.assertIn('<del class="diff-del">b</del>', out)
        self.assertIn('<ins class="diff-ins">c</ins>', out)


class TestRuntimeFields(unittest.TestCase):
    def test_adds_latency_device_and_cold_without_dropping_the_result(self):
        detail = {"corrected": "ཁ།", "original": "ཀ།", "meta": {"settings": {"fix_particles": True,
                                                                              "guards": "strict",
                                                                              "add_shad_space": False}}}
        out = with_runtime(detail, 12.34, "cuda", True)
        self.assertEqual(out["corrected"], "ཁ།")
        self.assertEqual(out["latency_ms"], 12.3)
        self.assertEqual(out["device"], "cuda")
        self.assertTrue(out["cold"])
        self.assertNotIn("latency_ms", detail)

    def test_status_line(self):
        result = with_runtime(
            {"meta": {"settings": {"fix_particles": False, "guards": "off", "add_shad_space": True}}},
            842, "cuda", False)
        self.assertEqual(format_status(result),
                         "842 ms inference · cuda · warm · particles off · guards off · shad space on")
        cold = with_runtime({"meta": {"settings": {}}}, 3.2, "cpu", True)
        self.assertIn("3.2 ms inference", format_status(cold))
        self.assertIn("cold container", format_status(cold))


class TestUpload(unittest.TestCase):
    def test_reads_utf8(self):
        self.assertEqual(load_txt("notes.TXT", "བོད།".encode()), "བོད།")

    def test_replaces_bad_bytes(self):
        self.assertIn("\ufffd", load_txt("a.txt", b"\xff"))

    def test_rejects_other_types(self):
        with self.assertRaises(RequestError):
            load_txt("notes.md", b"hello")
        with self.assertRaises(RequestError):
            load_txt("noext", b"hello")


class TestExamples(unittest.TestCase):
    def test_titles_are_unique(self):
        titles = [e["title"] for e in EXAMPLES]
        self.assertEqual(len(titles), len(set(titles)))

    def test_particle_examples_change_and_unchanged_ones_do_not(self):
        self.assertGreaterEqual(sum(e["kind"] == "particle" for e in EXAMPLES), 1)
        self.assertGreaterEqual(sum(e["kind"] == "unchanged" for e in EXAMPLES), 1)
        for example in EXAMPLES:
            fixed = fix_particles(example["text"])
            protected = fix_with_report(example["text"], protect=True).text
            with self.subTest(title=example["title"]):
                if example["kind"] == "particle":
                    self.assertNotEqual(fixed, example["text"])
                    self.assertTrue(example["fix_particles"])
                elif example["kind"] == "unchanged":
                    self.assertEqual(protected, example["text"])
                    self.assertTrue(example["fix_particles"])
                else:
                    self.assertFalse(example["fix_particles"])

    def test_lookup(self):
        self.assertEqual(example_by_title("Already correct")["kind"], "unchanged")
        with self.assertRaises(RequestError):
            example_by_title("missing")
