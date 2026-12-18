"""Offline tests for anonymous benchmarks/ and recorded public examples/ workspaces."""

from __future__ import annotations

import importlib.util
import re
import subprocess
import sys
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BENCH = ROOT / "benchmarks"
EXAMPLES = ROOT / "examples"
VALIDATE_PALETTE = ROOT / ".claude/skills/dataviz/scripts/validate_palette.py"
VERIFY_BRIEF = ROOT / ".claude/skills/analyse/scripts/verify_brief.py"


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class BenchmarkAndExampleTests(unittest.TestCase):
    """Verify Pareto chart integrity, anonymity, leak guards, and recorded examples."""

    def test_pareto_svg_is_valid_and_in_sync(self) -> None:
        pareto_mod = load_module("bench_render_pareto", BENCH / "render_pareto.py")
        rendered_svg, boxes = pareto_mod.render_svg()
        self.assertEqual(pareto_mod.check_no_overlaps(boxes), [])

        svg_path = BENCH / "assets" / "pareto_analytical.svg"
        self.assertTrue(
            svg_path.exists(),
            "benchmarks/assets/pareto_analytical.svg is missing",
        )
        disk_svg = svg_path.read_text(encoding="utf-8")
        self.assertEqual(
            disk_svg,
            rendered_svg,
            "pareto_analytical.svg is out of sync with render_pareto.py",
        )

        tree = ET.fromstring(disk_svg)
        self.assertEqual(tree.tag, "{http://www.w3.org/2000/svg}svg")
        self.assertIn("Analytical Score", "".join(tree.itertext()))

        proc = subprocess.run(
            [
                sys.executable,
                str(VALIDATE_PALETTE),
                "#2a78d6,#52514e",
                "--mode",
                "light",
                "--pairs",
                "all",
                "--allow-neutral",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_no_private_path_or_codename_leaks(self) -> None:
        # Reversed tokens keep this test readable without containing literal disallowed strings.
        reversed_word_tokens = (
            "ianepo",
            "tpgtahc",
            "tratspu",
            "eippu",
            "abn",
            "tpmorp_etadidnac",
            "tnemngissa_krowemoh",
            "skrowtset",
            "pukoolknattsu",
            "4v-thgil-lah",
            "war-lah",
            "negordyh",
            "noen",
            "nobrac",
            "elbaf",
            "5-5-tennos",
            "5-5-supo",
            "3-roirp",
            "3-wen",
            "hgihx-noen",
            "hgih-supo",
        )
        word_pattern = re.compile(
            r"\b(?:" + "|".join(re.escape(tok[::-1]) for tok in reversed_word_tokens) + r")\b",
            re.IGNORECASE,
        )
        local_home_prefix = "ihtlamb/sresU/"[::-1]

        files_to_scan = [ROOT / "README.md"]
        for base in (BENCH, EXAMPLES):
            files_to_scan.extend(
                p
                for p in sorted(base.rglob("*"))
                if p.is_file()
                and "__pycache__" not in p.parts
                and p.suffix.lower() != ".pyc"
            )

        for path in files_to_scan:
            text = path.read_text(encoding="utf-8", errors="replace")
            self.assertNotIn(
                local_home_prefix,
                text,
                f"Found local filesystem path leak in {path.relative_to(ROOT)}",
            )
            match = word_pattern.search(text)
            self.assertIsNone(
                match,
                f"Found disallowed private/codename token {match.group(0)!r} in {path.relative_to(ROOT)}"
                if match
                else "",
            )

    def test_benchmarks_directory_is_completely_anonymous(self) -> None:
        bench_files = sorted(
            p.relative_to(BENCH).as_posix()
            for p in BENCH.rglob("*")
            if p.is_file()
            and "__pycache__" not in p.parts
            and p.suffix.lower() != ".pyc"
        )
        self.assertEqual(
            bench_files,
            ["README.md", "assets/pareto_analytical.svg", "render_pareto.py"],
            "benchmarks/ must contain only the anonymous summary and Pareto chart",
        )

        # Ensure zero company or dataset names appear anywhere inside benchmarks/.
        dataset_name_pattern = re.compile(
            r"\b(?:capital\s+one|capitalone|wolt|seoul|uci|tracksuit|telecom|iranian)\b",
            re.IGNORECASE,
        )
        for rel in bench_files:
            text = (BENCH / rel).read_text(encoding="utf-8")
            match = dataset_name_pattern.search(text)
            self.assertIsNone(
                match,
                f"Found company/dataset name {match.group(0)!r} in benchmarks/{rel}"
                if match
                else "",
            )

    def test_examples_workspaces_pass_verify_brief_strict(self) -> None:
        self.assertTrue((EXAMPLES / "README.md").is_file())
        self.assertTrue((EXAMPLES / "wolt-customer-retention" / "retention_cohorts.sql").is_file())

        expected_briefs = (
            EXAMPLES / "capital-one-airline" / "brief.html",
            EXAMPLES / "wolt-customer-retention" / "brief.html",
            EXAMPLES / "seoul-bike-demand" / "brief.html",
        )
        for brief in expected_briefs:
            self.assertTrue(brief.is_file(), f"Missing recorded example brief: {brief}")
            proc = subprocess.run(
                [sys.executable, str(VERIFY_BRIEF), "--strict", str(brief)],
                capture_output=True,
                text=True,
                check=False,
            )
            self.assertEqual(
                proc.returncode,
                0,
                f"verify_brief.py --strict failed on {brief.relative_to(ROOT)}:\n"
                + proc.stdout
                + proc.stderr,
            )


if __name__ == "__main__":
    unittest.main()
