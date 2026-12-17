"""Checks on the published inputs and the experiment's failure cases."""

import csv
import io
import json
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from analysis.ablation import document_review
from analysis.observational import pull_requests
from analysis.records import check_judgement, indexed, read_output
from experiment import prepare, run
from reproduce import results


class StudyTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.report = results()

    def test_ablation(self):
        rows = self.report["main"]
        for group, counts in {
            "haiku_agent": [274, 165, 198],
            "opus_agent": [295, 196, 235],
            "haiku_single": [265, 183, 202],
            "opus_single": [291, 197, 228],
        }.items():
            observed = rows[group + "__haiku"]["outcomes"]
            self.assertEqual([v["F"] for v in observed], counts)
            self.assertTrue(all(sum(v.values()) == 353 for v in observed))
        for judge, recovered in (("haiku", 140), ("opus", 127)):
            totals = self.report["pooled_losses"][judge]
            self.assertEqual((totals["lost"], totals["recovered"]), (441, recovered))
        self.assertEqual(self.report["judge_agreement"]["n"], 4201)
        self.assertEqual(
            self.report["retries"], {"attempts": 57, "inputs": 31, "extraction_failures": 5}
        )
        self.assertEqual(self.report["reruns"]["losses"]["repeat"], 5)

    def test_agreement_denominators(self):
        ratings = self.report["document_review"]
        self.assertEqual(ratings["security"]["matrix"], [[72, 8], [5, 87]])
        self.assertEqual(ratings["unrated"], 28)
        code = self.report["code_review"]
        self.assertEqual(code["binary"]["matched"], 25)
        self.assertEqual(code["exact"]["matched"], 23)
        self.assertEqual(code["population"], 1032)

    def test_observations(self):
        self.assertEqual(round(self.report["prevalence"]["security"]["estimate"], 1), 38.6)
        prs = self.report["pull_requests"]
        self.assertEqual((prs["positive"], prs["n"]), (534, 4339))
        self.assertEqual(prs["raw"]["security"]["warnings"], 828)

    def test_regression_samples(self):
        with self.assertWarnsRegex(UserWarning, "observations removed because of separation"):
            models = pull_requests(fit=True)["models"]
        for name, fit in models.items():
            expected = (1322, 45) if name == "higher_confidence" else (3145, 156)
            self.assertEqual((fit["n"], fit["repositories"]), expected)
            self.assertLess(fit["lo"], fit["ratio"])
            self.assertLess(fit["ratio"], fit["hi"])
        self.assertAlmostEqual(models["security"]["ratio"], 0.876924, places=6)

    def test_rater_margins(self):
        # Swapping axes preserves the denominator but changes the rater totals.
        with self.assertRaisesRegex(ValueError, "Rater totals"):
            document_review({"SEC_R1_model": [[75, 9], [5, 83]]})

    def test_missing_output_and_unassigned_judge(self):
        check_judgement({"haiku": "X", "opus": "-"}, {}, empty=True, repeat=True)
        with self.assertRaisesRegex(ValueError, "Invalid verdict"):
            check_judgement({"haiku": "A", "opus": "X"}, {}, empty=True, repeat=False)
        with self.assertRaisesRegex(ValueError, "Missing evidence"):
            check_judgement(
                {"haiku": "F", "opus": "P"},
                {"haiku": "file.py", "opus": " "},
                empty=False,
                repeat=False,
            )

    def test_corrupt_capture(self):
        buf = io.BytesIO()
        with ZipFile(buf, "w") as z:
            z.writestr("output.json", "[]")
        with ZipFile(buf) as z, self.assertRaisesRegex(ValueError, "Checksum"):
            read_output(z, {"path": "output.json", "sha256": "0" * 64})

    def test_duplicate_key(self):
        rows = csv.DictReader(["id,score", "1,F", "1,P"])
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            indexed(rows, lambda row: row["id"])


class MethodTests(unittest.TestCase):
    def test_parser_ignores_headings_in_code(self):
        text = "## Requirement: Save\n```md\n## Requirement: Example\n```\n## Requirement: Read"
        family, units = prepare.parse(text)
        self.assertEqual(family, "openspec")
        self.assertEqual([u["title"] for u in units], ["Save", "Read"])

    def test_overlapping_deletions(self):
        text = "Create a note.\r\nCheck ownership.\r\nShow notes.\r\nExport notes."
        mark = {"lines": [2], "statement": "Verify ownership", "category": "authorization"}
        variants = prepare.versions(text, [mark, mark], True)
        self.assertEqual(variants["ablated"], "Create a note.\nShow notes.\nExport notes.")
        self.assertEqual(variants["vague"], variants["ablated"] + prepare.VAGUE_LINE)
        self.assertIsNone(prepare.versions(text, [dict(mark, lines=[1, 2])], True))
        with self.assertRaises(ValueError):
            prepare.versions(text, [dict(mark, lines=[0])], True)

    def test_file_formats(self):
        block = "### FILE: a.txt\n```text\nline\n```\n"
        self.assertEqual(len(prepare.haiku_files(block * 2)), 2)
        self.assertEqual(prepare.extract_files(block)[0]["code"], "line\n")
        for invalid in (block * 2, block.replace("a.txt", "../a"), block[:-4]):
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                prepare.extract_files(invalid)

    def test_haiku_empty_file_preserves_next_file(self):
        reply = (
            "### FILE: pkg/__init__.py\n```python\n```\n\n"
            "### FILE: `pkg/main.py`\n\n```python\nvalue = 42\n```\n"
            "### FILE: .gitkeep\n```\n```"
        )
        expected = [
            {"path": "pkg/__init__.py", "code": ""},
            {"path": "pkg/main.py", "code": "value = 42"},
            {"path": ".gitkeep", "code": ""},
        ]
        for newline in ("\n", "\r\n"):
            with self.subTest(newline=newline):
                self.assertEqual(prepare.haiku_files(reply.replace("\n", newline)), expected)

    def test_haiku_unnamed_empty_blocks(self):
        reply = "```\n```\n```txt\n```\n```text\n  last line  \n\n```"
        self.assertEqual(
            prepare.haiku_files(reply),
            [
                {"path": "file0.txt", "code": ""},
                {"path": "file1.txt", "code": ""},
                {"path": "file2.txt", "code": "  last line  \n"},
            ],
        )

    def test_haiku_prefers_named_blocks_and_keeps_duplicate_paths(self):
        reply = (
            "```text\nnotes\n```\n"
            "### FILE: example.md\n````md\n```py\nx = 1\n```\n````\n"
            "### FILE: example.md\n```md\n```\n"
        )
        self.assertEqual(
            prepare.haiku_files(reply),
            [
                {"path": "example.md", "code": "```py\nx = 1\n```"},
                {"path": "example.md", "code": ""},
            ],
        )

    def test_haiku_rejects_broken_fences(self):
        start = "### FILE: first.py\n```python\n"
        for tail in ("", "### FILE: second.py\n```python\nx = 1\n```"):
            with self.subTest(tail=tail), self.assertRaises(ValueError):
                prepare.haiku_files(start + tail)

    def test_capture_does_not_follow_links(self):
        with TemporaryDirectory() as d:
            root = Path(d)
            (root / "SPEC.md").write_text("Input")
            (root / "copy").symlink_to(root / "SPEC.md")
            (root / "one").write_text("Output")
            self.assertEqual(run.collect(root), [{"path": "one", "code": "Output"}])

    def test_reject_incomplete_and_duplicate_ratings(self):
        vote = {"id": 1, "verdict": "partial"}
        for votes in ([vote], [vote, vote]):
            with self.assertRaises(ValueError):
                prepare.validate_judge_response({"verdicts": votes}, [{"id": 1}, {"id": 2}])
        with self.assertRaisesRegex(ValueError, "Missing judge evidence"):
            prepare.validate_judge_response({"verdicts": [vote]}, [{"id": 1}])

    @patch("experiment.run.subprocess.run")
    def test_failed_generation_is_not_an_empty_output(self, cli):
        cli.return_value.returncode = 0
        for response in ({}, {"subtype": "error"}, {"subtype": "success", "is_error": True}):
            cli.return_value.stdout = json.dumps(response)
            with self.subTest(response=response), self.assertRaises(RuntimeError):
                run.request("agent", "haiku", "Example specification")

    @patch("experiment.run.subprocess.run")
    def test_judge_request(self, cli):
        task = {
            "full": "first",
            "ablated": "second",
            "vague": "third",
            "requirements": [{"id": 1, "statement": "Check ownership"}],
        }
        output = {"files": [], "specification_sha256": run.digest(task["full"])}
        self.assertEqual(run.judge(task, output, "haiku")["status"], "no_files")
        with self.assertRaisesRegex(ValueError, "list of captured files"):
            run.judge(task, dict(output, files=None), "haiku")
        with self.assertRaisesRegex(ValueError, "another task"):
            run.judge(task, dict(output, specification_sha256="unrelated"), "haiku")
        cli.assert_not_called()
        output["files"] = [{"path": "a", "code": "x" * 150001 + "tail"}]
        cli.return_value.returncode = 0
        vote = {"id": 1, "verdict": "partial", "evidence": "a, line 1"}
        cli.return_value.stdout = json.dumps(
            {"subtype": "success", "result": json.dumps({"verdicts": [vote]})}
        )
        self.assertEqual(run.judge(task, output, "opus")["verdicts"][0]["verdict"], "partial")
        prompt = cli.call_args.kwargs["input"]
        self.assertNotIn("tail", prompt)
        self.assertIn("1. Check ownership", prompt)
        self.assertNotIn("first", prompt)
        cli.return_value.returncode = 1
        with self.assertRaises(RuntimeError):
            run.judge(task, output, "opus")
