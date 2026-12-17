"""Exercise offline chart output, input safety and brief validation."""

import copy
import importlib.util
import json
import os
import re
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / ".claude/skills/dataviz/scripts/render.py"
VERIFY = ROOT / ".claude/skills/analyse/scripts/verify_brief.py"
LAYOUT_CHECK = ROOT / ".claude/skills/analyse/scripts/layout_check.py"


def load_helper(name, path):
    """Load a standalone script without installing it as a package."""
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


renderer = load_helper("hal_render", RENDER)
palette = load_helper(
    "hal_palette", ROOT / ".claude/skills/dataviz/scripts/validate_palette.py"
)
verifier = load_helper("hal_verify", VERIFY)
SPECS = json.loads((ROOT / "tests/fixtures/charts.json").read_text())


class HelperTests(unittest.TestCase):
    """Check externally visible results with synthetic local fixtures."""

    def test_all_five_forms_are_svg(self):
        for spec in SPECS:
            with self.subTest(form=spec["form"]):
                tree = ET.fromstring(renderer.render_chart(spec))
                self.assertEqual(tree.tag, "{http://www.w3.org/2000/svg}svg")
                self.assertEqual(tree.attrib["aria-label"], spec["title"])
                self.assertIn(spec["title"], "".join(tree.itertext()))

    def test_label_and_unit_markup_stays_text(self):
        for spec in copy.deepcopy(SPECS):
            payload = '<script>alert("synthetic")</script>'
            spec["title"] = payload
            for key in ("unit", "bar_unit", "line_unit"):
                spec[key] = payload
            for key in ("value_format", "bar_value_format", "line_value_format"):
                spec[key] = "{:.0f}" + payload
            svg = renderer.render_chart(spec)
            tree = ET.fromstring(svg)
            self.assertNotIn("<script>", svg)
            self.assertIn(payload, "".join(tree.itertext()))

    def test_hex_colors_include_alpha(self):
        for color in ("#abc", "#abcd", "#aabbcc", "#aabbccdd"):
            spec = copy.deepcopy(SPECS[0])
            spec["series"][0]["color"] = color
            svg = renderer.render_chart(spec)
            ET.fromstring(svg)
            self.assertIn(color, svg)

    def test_css_breakout_is_rejected(self):
        spec = copy.deepcopy(SPECS[0])
        spec["series"][0]["color"] = "#fff}</style><script>alert(1)</script>"
        with self.assertRaises(ValueError):
            renderer.render_chart(spec)

    def test_dimensions_cannot_inject_attributes(self):
        for example in SPECS:
            for field in ("height", "width"):
                for bad in (
                    '96" onload="alert(1)',
                    float("nan"),
                    float("inf"),
                    0,
                    -1,
                    True,
                ):
                    spec = {**example, field: bad}
                    with self.subTest(form=spec["form"], field=field, value=bad):
                        with self.assertRaises(ValueError):
                            renderer.render_chart(spec)

    def axis_labels(self, svg, anchor="end", size="10"):
        """Value-axis tick labels, in document order."""
        tree = ET.fromstring(svg)
        return [
            node.text
            for node in tree.iter("{http://www.w3.org/2000/svg}text")
            if node.attrib.get("text-anchor") == anchor
            and node.attrib.get("font-size") == size
            and node.attrib.get("fill") == "var(--ink-muted)"
        ]

    def test_bar_axis_uses_round_ticks_from_a_zero_baseline(self):
        spec = copy.deepcopy(SPECS[0])
        self.assertEqual(
            self.axis_labels(renderer.render_chart(spec)), ["0", "50", "100"]
        )
        spec["series"][0]["values"] = [158, 97, 163, 121]
        labels = self.axis_labels(renderer.render_chart(spec))
        self.assertEqual(labels, ["0", "50", "100", "150"])
        lo, hi = renderer._domain([158, 97, 163, 121], include_zero=True)
        self.assertEqual(lo, 0)
        self.assertGreater(hi, 163)

    def test_signed_bars_keep_room_on_both_sides_of_zero(self):
        lo, hi = renderer._domain([-20, 35], include_zero=True)
        self.assertLess(lo, -20)
        self.assertGreater(hi, 35)
        lo, hi = renderer._domain([-20, -5], include_zero=True)
        self.assertLess(lo, -20)
        self.assertEqual(hi, 0)
        lo, hi = renderer._domain([0, 0], include_zero=True)
        self.assertLess(lo, hi)

    def test_ticks_are_round_and_labels_never_repeat(self):
        self.assertEqual(renderer._nice_ticks(0, 176, 4), [0, 50, 100, 150])
        self.assertEqual(renderer._nice_ticks(0.58, 0.77, 4), [0.6, 0.65, 0.7, 0.75])
        self.assertEqual(renderer._nice_ticks(-13, 173, 4), [0, 50, 100, 150])
        whole = renderer._nice_ticks(0, 1.9, 4, "{:.0f}".format)
        self.assertEqual(whole, [0, 1])
        for lo, hi in ((0, 8.4), (3, 1e6), (-0.004, 0.011), (87.6, 122.4)):
            ticks = renderer._nice_ticks(lo, hi, 4)
            with self.subTest(lo=lo, hi=hi):
                self.assertGreaterEqual(len(ticks), 3)
                self.assertLessEqual(len(ticks), 7)
                self.assertTrue(all(lo <= t <= hi for t in ticks))

    def test_explicit_domain_is_kept_and_gets_round_ticks(self):
        spec = copy.deepcopy(SPECS[0])
        spec["y_domain"] = [0, 180]
        svg = renderer.render_chart(spec)
        self.assertEqual(self.axis_labels(svg), ["0", "50", "100", "150"])

    def test_combo_right_axis_is_round_and_shares_the_gridlines(self):
        spec = copy.deepcopy(SPECS[4])
        svg = renderer.render_chart(spec)
        left = self.axis_labels(svg, "end")
        right = self.axis_labels(svg, "start")
        self.assertEqual(left, ["0", "50", "100", "150"])
        self.assertEqual(right, ["50%", "60%", "70%", "80%"])
        tree = ET.fromstring(svg)
        heights = {}
        for node in tree.iter("{http://www.w3.org/2000/svg}text"):
            if node.text in left + right:
                heights.setdefault(node.attrib["text-anchor"], []).append(
                    node.attrib["y"]
                )
        self.assertEqual(heights["end"], heights["start"])
        spec["line_y_domain"] = [0.5, 0.9]
        fixed = self.axis_labels(renderer.render_chart(spec), "start")
        self.assertEqual(fixed, ["50%", "60%", "70%", "80%", "90%"])

    def test_combo_line_points_and_labels_sit_on_their_bars(self):
        svg = renderer.render_chart(copy.deepcopy(SPECS[4]))
        tree = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        points = [float(node.attrib["cx"]) for node in tree.iter(ns + "circle")]
        labels = [
            float(node.attrib["x"])
            for node in tree.iter(ns + "text")
            if (node.text or "").startswith("Week")
        ]
        bars = []
        for node in tree.iter(ns + "path"):
            if node.attrib.get("fill") == "var(--mark-muted)":
                xs = [float(x) for x in re.findall(r"(-?[\d.]+),", node.attrib["d"])]
                bars.append((min(xs) + max(xs)) / 2)
        self.assertEqual(len(points), 3)
        for point, label, bar in zip(points, labels, bars, strict=True):
            self.assertAlmostEqual(point, label, places=1)
            self.assertAlmostEqual(point, bar, delta=0.2)

    def test_text_that_cannot_fit_is_warned_about(self):
        for spec in SPECS:
            with self.subTest(form=spec["form"]):
                self.assertEqual(renderer.layout_warnings(spec), [])
        bar = copy.deepcopy(SPECS[0])
        bar["subtitle"] = "word " * 30
        bar["categories"] = ["A category label far too long for its slot"] * 4
        messages = " ".join(renderer.layout_warnings(bar))
        self.assertIn("subtitle needs", messages)
        self.assertIn("axis label", messages)
        rows = copy.deepcopy(SPECS[2])
        rows["rows"][0]["label"] = "A row label much wider than the left margin"
        self.assertIn("pad_l", " ".join(renderer.layout_warnings(rows)))
        rows["pad_l"] = 320
        self.assertEqual(renderer.layout_warnings(rows), [])
        with tempfile.TemporaryDirectory() as temporary:
            source = Path(temporary) / "spec.json"
            source.write_text(json.dumps(bar))
            result = subprocess.run(
                [sys.executable, str(RENDER), str(source)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertIn("warning: chart 'weekly-tasks': subtitle", result.stderr)

    def test_axis_titles_are_drawn_only_when_set(self):
        ns = "{http://www.w3.org/2000/svg}"
        cases = (
            (0, ("x_title", "y_title")),
            (1, ("x_title", "y_title")),
            (3, ("y_title",)),
            (4, ("x_title", "y_title", "y2_title")),
        )
        for index, fields in cases:
            spec = copy.deepcopy(SPECS[index])
            plain = ET.fromstring(renderer.render_chart(spec))
            for field in fields:
                spec[field] = f"Synthetic {field} <b>"
            svg = renderer.render_chart(spec)
            texts = [node.text for node in ET.fromstring(svg).iter(ns + "text")]
            with self.subTest(form=spec["form"]):
                self.assertEqual(
                    len(texts), len(list(plain.iter(ns + "text"))) + len(fields)
                )
                for field in fields:
                    self.assertIn(f"Synthetic {field} <b>", texts)
                self.assertEqual(verifier.svg_warnings("", [svg]), [])

    def x_labels(self, svg):
        tree = ET.fromstring(svg)
        return [
            node.text
            for node in tree.iter("{http://www.w3.org/2000/svg}text")
            if node.attrib.get("text-anchor") == "middle"
            and node.attrib.get("fill") == "var(--ink-muted)"
        ]

    def test_long_axis_prints_every_label_that_fits_else_an_even_stride(self):
        spec = copy.deepcopy(SPECS[1])
        spec["series"][0]["values"] = list(range(13))
        spec["x"] = [f"M{i}" for i in range(1, 14)]
        self.assertEqual(self.x_labels(renderer.render_chart(spec)), spec["x"])
        spec["x"] = [f"2023-{i:02d} cohort" for i in range(1, 14)]
        printed = self.x_labels(renderer.render_chart(spec))
        positions = [spec["x"].index(label) for label in printed]
        steps = {b - a for a, b in zip(positions, positions[1:])}
        self.assertEqual(len(steps), 1)
        self.assertGreater(steps.pop(), 1)
        self.assertEqual((positions[0], positions[-1]), (0, 12))
        spec["series"][0]["values"] = list(range(14))
        spec["x"] = [f"2023-{i:02d} cohort" for i in range(1, 15)]
        printed = self.x_labels(renderer.render_chart(spec))
        self.assertEqual(printed[-1], spec["x"][-1])
        self.assertLess(len(printed), 14)

    def test_uneven_numeric_x_values_are_warned_about(self):
        spec = copy.deepcopy(SPECS[1])
        spec["x"] = ["$1", "$2", "$5"]
        self.assertIn("uneven steps", " ".join(renderer.layout_warnings(spec)))
        spec["x"] = ["2022", "2023", "2024"]
        self.assertEqual(renderer.layout_warnings(spec), [])

    def test_whole_ticks_drop_decimals_and_fractional_ticks_keep_them(self):
        tick_format = renderer._effective_tick_format
        self.assertEqual(tick_format("{:.1f}", [0, 5, 10]), "{:.0f}")
        self.assertEqual(tick_format("${:,.1f}", [0, 1000, 2000]), "${:,.0f}")
        self.assertEqual(tick_format("{:.1%}", [0, 0.02, 0.04]), "{:.0%}")
        self.assertEqual(tick_format("{:.1f}", [0, 0.5, 1]), "{:.1f}")
        self.assertEqual(tick_format("{:.0f}", [0, 0.5, 1]), "{:.1f}")
        spec = copy.deepcopy(SPECS[0])
        spec["value_format"] = "{:.1f}"
        svg = renderer.render_chart(spec)
        self.assertEqual(self.axis_labels(svg), ["0", "50", "100"])
        self.assertIn(">130.0<", svg)

    def test_series_length_mismatch_fails(self):
        spec = copy.deepcopy(SPECS[0])
        spec["series"][0]["values"].pop()
        with self.assertRaises(ValueError):
            renderer.render_chart(spec)

    def test_output_names_and_symlinks_cannot_escape(self):
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            output = folder / "charts"
            output.mkdir()
            target = folder / "unrelated.txt"
            target.write_text("keep")
            (output / "weekly-tasks.svg").symlink_to(target)
            spec = copy.deepcopy(SPECS[0])
            other = {**spec, "id": "../../escape"}
            existing = output / "existing.svg"
            existing.write_text("old")
            existing.chmod(0o640)
            source = folder / "input.json"
            source.write_text(json.dumps([spec, other, {**spec, "id": "existing"}]))
            result = subprocess.run(
                [sys.executable, str(RENDER), str(source), "--out-dir", str(output)],
                capture_output=True,
                text=True,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            self.assertEqual(target.read_text(), "keep")
            self.assertFalse((output / "weekly-tasks.svg").is_symlink())
            self.assertEqual(len(list(output.glob("*.svg"))), 3)
            self.assertFalse((folder / "escape.svg").exists())
            creation_mask = os.umask(0)
            os.umask(creation_mask)
            self.assertEqual(
                (output / "weekly-tasks.svg").stat().st_mode & 0o777,
                0o666 & ~creation_mask,
            )
            self.assertEqual(existing.stat().st_mode & 0o777, 0o640)

    def check_document(self, body, *flags):
        """Run the checker on a private temporary document."""
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "brief.html"
            path.write_text(f"<html><body><h1>Synthetic</h1>{body}</body></html>")
            return subprocess.run(
                [sys.executable, str(VERIFY), str(path), *flags],
                capture_output=True,
                text=True,
            )

    def test_external_resources_and_document_scripts_fail(self):
        bodies = [
            '<img src="https://example.invalid/image.png">',
            "<style>body{background:url(https://example.invalid/pixel)}</style>",
            "<style>@import 'https://example.invalid/font.css';</style>",
            "<script>alert(1)</script>",
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.check_document(body).returncode, 1)

    def test_local_embedded_assets_and_deck_scripts_pass(self):
        bodies = [
            '<img src="chart.png" srcset="chart.png 1x, chart-large.png 2x">',
            '<img src="data:image/png;base64,AA==">',
            "<style>@font-face{font-family:demo;src:url(data:font/woff2;base64,AA==)}</style>",
            "<style>body{background:url(data:image/png;base64,AA==)}</style>",
            '<svg><defs><linearGradient id="fill"/></defs><rect style="fill:url(#fill)"/></svg>',
        ]
        for body in bodies:
            with self.subTest(body=body):
                self.assertEqual(self.check_document(body).returncode, 0)
        self.assertEqual(
            self.check_document("<script>void 0;</script>", "--deck").returncode, 0
        )

    def test_layout_and_wording_slips_are_warned_about(self):
        wide = "<table><tr>" + "<td>1</td>" * 9 + "</tr></table>"
        tight = '<table class="bridge tight"><tr>' + "<td>1</td>" * 9 + "</tr></table>"
        cases = [
            (wide, "9 columns"),
            ("<table><tr><td colspan='9'>1</td></tr></table>", "9 columns"),
            ("<p>It ranks 22th of 40, after the 3rd and 11th.</p>", "22th"),
            (
                "<svg><style>@media (prefers-color-scheme: dark){.a{fill:#000}}"
                "</style></svg>",
                "prefers-color-scheme",
            ),
        ]
        for body, expected in cases:
            with self.subTest(expected=expected):
                result = self.check_document(body)
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn(expected, result.stdout)
                self.assertEqual(self.check_document(body, "--strict").returncode, 1)
        quiet = [
            tight,
            f'<div class="scroll">{wide}</div>',
            "<p>The 1st, 2nd, 3rd, 4th, 11th, 12th, 13th, 21st, 22nd and 103rd.</p>",
        ]
        for body in quiet:
            with self.subTest(body=body[:40]):
                out = self.check_document(body).stdout
                for phrase in ("columns", "ordinal"):
                    self.assertNotIn(phrase, out)

    def test_run_folder_root_is_checked_only_in_a_run_folder(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            brief = run / "brief.html"
            brief.write_text("<html><body><h1>Synthetic</h1></body></html>")
            (run / "export.csv").write_text("a\n1\n")

            def check(*extra_flags: str):
                return subprocess.run(
                    [sys.executable, str(VERIFY), str(brief), *extra_flags],
                    capture_output=True,
                    text=True,
                ).stdout

            self.assertNotIn("run root", check())
            (run / "run_log.md").write_text("- framing contract\n")
            (run / "scratch").mkdir()
            (run / "old_notes").mkdir()
            v4_out = check()
            self.assertIn("no prompt.md, map.md, methodology.md yet", v4_out)
            self.assertIn("missing or empty scratch/review/findings.md", v4_out)
            self.assertIn("): export.csv, old_notes/\n", v4_out)
            (run / "prompt.md").write_text("ask")
            (run / "map.md").write_text("Updated: 2026-12-05T10:00:00Z\n- [+] Clean.\n")
            (run / "methodology.md").write_text("how")
            (run / "run_log.md").write_text(
                "- extra deliverable export.csv, requested by the user\n"
                "- old_notes/ was already here; origin not established\n"
            )
            (run / "scratch" / "review").mkdir()
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:10:00Z\nDelivery-Audit: 2026-12-05T10:20:00Z\n"
            )
            out = check()
            self.assertNotIn("run root", out)
            self.assertNotIn("yet", out)
            self.assertNotIn("missing or empty", out)

    def test_preview_tiles_cover_the_page_and_stop_at_its_end(self):
        preview = load_helper(
            "hal_preview", ROOT / ".claude/skills/analyse/scripts/preview_brief.py"
        )
        offsets = preview.tile_offsets(4)
        self.assertEqual(offsets[0], 0)
        for first, second in zip(offsets, offsets[1:]):
            self.assertLess(second - first, preview.VIEWPORT)
        self.assertGreater(preview.tile_offsets(2, 0.5)[1], offsets[1])
        page = "<html><head><title>t</title></HEAD><body>b</body></html>"
        shifted = preview.shifted_copy(page, 904, 1.0, "file:///run/")
        self.assertIn("translateY(-904px)", shifted)
        self.assertLess(shifted.index("translateY"), shifted.index("</HEAD>"))
        self.assertNotIn("translateY", preview.shifted_copy(page, 0, 1.0, "file:///r/"))
        self.assertIn("zoom:0.5", preview.shifted_copy(page, 0, 0.5, "file:///r/"))
        self.assertIn("translateY", preview.shifted_copy("<p>bare</p>", 10, 1.0, "x"))
        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            tiles = []
            for index, content in enumerate(
                [b"top", b"middle", b"tail", b"", b"", b""]
            ):
                tile = folder / f"brief-{index:02d}.png"
                tile.write_bytes(content)
                tiles.append(tile)
            kept, reached_end = preview.trim_repeats(tiles)
            self.assertEqual(kept, tiles[:3])
            self.assertTrue(reached_end)
            kept, reached_end = preview.trim_repeats(tiles[:3])
            self.assertEqual(kept, tiles[:3])
            self.assertFalse(reached_end)

    def test_template_stylesheet_is_found_by_a_plain_search(self):
        template = ROOT / ".claude/skills/analyse/assets/brief_template.html"
        found = re.findall(r"<style>(.*?)</style>", template.read_text(), re.S)
        self.assertEqual(len(found), 1)
        for swallowed in ("<!--", "-->", "<title", "<head"):
            self.assertNotIn(swallowed, found[0])
        for rule in (":root", "table.bridge td.r", "table.bridge.tight", ".ext"):
            self.assertIn(rule, found[0])

    def test_brief_without_a_table_is_not_warned_about(self):
        with tempfile.TemporaryDirectory() as temporary:
            brief = Path(temporary) / "brief.html"
            brief.write_text(
                "<html><head><title>Retention Review</title></head><body>"
                "<h1>Retention held</h1><p>"
                + "Observed monthly cohorts. "
                * 20
                + "</p>"
                "</body></html>"
            )
            result = verifier.verify(brief)
            self.assertFalse([w for w in result.warnings if "table" in w])

    def test_template_is_not_a_finished_brief(self):
        template = ROOT / ".claude/skills/analyse/assets/brief_template.html"
        result = subprocess.run(
            [sys.executable, str(VERIFY), str(template)], capture_output=True, text=True
        )
        self.assertEqual(result.returncode, 1)
        self.assertIn("unfilled template", result.stderr)

    def test_contrast_endpoints(self):
        self.assertAlmostEqual(palette.contrast("#000000", "#ffffff"), 21.0)
        self.assertAlmostEqual(palette.contrast("#123456", "#123456"), 1.0)

    def test_default_palette_in_both_modes(self):
        for mode, surface in renderer.SURFACE.items():
            colors = [
                renderer.CATEGORICAL[slot][mode] for slot in renderer.DEFAULT_SLOT_ORDER
            ]
            for selected, pairs in ((colors, "adjacent"), (colors[:3], "all")):
                with self.subTest(mode=mode, pairs=pairs):
                    report, ok = palette.validate(selected, mode, surface, pairs)
                    self.assertTrue(ok, report)
            # A fourth series introduces an ambiguous pair in this default set.
            self.assertFalse(palette.validate(colors[:4], mode, surface, "all")[1])

    def test_normal_vision_can_fail_even_when_cvd_passes(self):
        report, ok = palette.validate(["#e87ba4", "#eb6834"], "light", "#fcfcfb")
        states = {name: state for name, state, _ in report}
        self.assertIn(states["CVD separation"], ("pass", "floor"))
        self.assertEqual(states["Normal-vision floor"], "fail")
        self.assertFalse(ok)

    def test_palette_cli_rejects_empty_and_malformed_colors(self):
        cases = [[value] for value in ("", ",,,", "#2a78d6junk", "#gggggg", "#abc")]
        cases += [
            ["#2a78d6", "--surface", "#ffffffjunk"],
            ["--contrast", "#000000", "#fff"],
            ["--apca", "#000000junk", "#ffffff"],
        ]
        for args in cases:
            with self.subTest(args=args):
                result = subprocess.run(
                    [sys.executable, palette.__file__, *args],
                    capture_output=True,
                    text=True,
                )
                self.assertEqual(result.returncode, 2, result.stderr)
                self.assertNotIn("Traceback", result.stderr)

    def test_apca_reference_extremes_and_polarity(self):
        self.assertAlmostEqual(palette.apca("#000000", "#ffffff"), 106.04, places=2)
        self.assertAlmostEqual(palette.apca("#ffffff", "#000000"), -107.88, places=2)
        self.assertEqual(palette.apca("#123456", "#123456"), 0)

    def test_ordinal_ramp_rejects_out_of_order_steps(self):
        ramp = ["#86b6ef", "#3987e5", "#1c5cab"]
        report, ok = palette.validate_ordinal(ramp, "light", "#fcfcfb")
        self.assertTrue(ok, report)
        report, ok = palette.validate_ordinal(
            [ramp[0], ramp[2], ramp[1]], "light", "#fcfcfb"
        )
        self.assertFalse(ok, report)

    def test_narrow_span_widens_tick_precision_instead_of_repeating(self):
        spec = copy.deepcopy(SPECS[1])
        spec["value_format"] = "{:.1f}"
        spec["series"][0]["values"] = [0.97, 0.985, 1.0]
        svg = renderer.render_chart(spec)
        labels = self.axis_labels(svg, size="10.5")
        self.assertEqual(labels, ["0.97", "0.98", "0.99", "1.00"])
        self.assertNotIn("1.0", labels)
        self.assertEqual(verifier.svg_warnings(svg), [])

    def test_waterfall_keeps_zero_baseline_unless_reaching_zero_or_negative(self):
        spec = {
            "id": "wf-above-zero",
            "form": "waterfall",
            "title": "Waterfall above zero",
            "start_label": "Start",
            "start_value": 70,
            "steps": [{"label": "A", "delta": -6}, {"label": "B", "delta": -2}],
            "end_label": "End",
            "value_format": "{:.0f}",
        }
        svg = renderer.render_chart(spec)
        ticks = self.axis_labels(svg)
        self.assertEqual(ticks[0], "0")
        self.assertTrue(all(not t.startswith("-") for t in ticks))

        reaches_zero = {
            **spec,
            "id": "wf-zero",
            "start_value": 20,
            "steps": [{"label": "A", "delta": -20}],
        }
        svg_zero = renderer.render_chart(reaches_zero)
        ns = "{http://www.w3.org/2000/svg}"

        def baseline_y(svg_str):
            tree = ET.fromstring(svg_str)
            for line in tree.iter(ns + "line"):
                if line.attrib.get(
                    "stroke"
                ) == "var(--baseline)" and not line.attrib.get("stroke-dasharray"):
                    return float(line.attrib["y1"])
            self.fail("missing baseline")

        # Default waterfall H=360, PAD_B=46 -> bottom of plot is y=314.0.
        self.assertEqual(baseline_y(svg), 314.0)
        self.assertLess(baseline_y(svg_zero), 314.0)

    def test_line_end_labels_decollide_when_ending_at_same_value(self):
        spec = {
            "id": "tied-end",
            "form": "line",
            "title": "Tied final values",
            "x": ["W1", "W2", "W3"],
            "series": [
                {"name": "Alpha", "values": [10, 20, 30]},
                {"name": "Beta", "values": [15, 25, 30]},
            ],
        }
        svg = renderer.render_chart(spec)
        tree = ET.fromstring(svg)
        ys = {
            node.text: float(node.attrib["y"])
            for node in tree.iter("{http://www.w3.org/2000/svg}text")
            if node.text in ("Alpha", "Beta")
        }
        self.assertEqual(set(ys), {"Alpha", "Beta"})
        self.assertGreaterEqual(abs(ys["Beta"] - ys["Alpha"]), 12.0)
        self.assertEqual(verifier.svg_warnings(svg), [])

    def test_bar_long_legend_wraps_rows_within_viewbox(self):
        spec = copy.deepcopy(SPECS[0])
        spec["series"] = [
            {
                "name": f"Long Category Segment Label {i}",
                "values": [50 + i * 3, 70 + i * 3, 90 + i * 3, 110 + i * 3],
            }
            for i in range(6)
        ]
        svg = renderer.render_chart(spec)
        tree = ET.fromstring(svg)
        ns = "{http://www.w3.org/2000/svg}"
        _, _, vw, _ = (float(v) for v in tree.attrib["viewBox"].split())
        legend_ys = set()
        for node in tree.iter(ns + "text"):
            if (node.text or "").startswith("Long Category Segment Label "):
                legend_ys.add(float(node.attrib["y"]))
                self.assertLessEqual(float(node.attrib["x"]), vw)
        self.assertGreaterEqual(len(legend_ys), 2)
        self.assertEqual(verifier.svg_warnings(svg), [])

    def test_palette_allow_neutral_allows_single_muted_reference_only(self):
        with_neutral = ["#2a78d6", "#eb6834", "#898781"]
        two_greys = ["#2a78d6", "#898781", "#767676"]

        self.assertFalse(palette.validate(with_neutral, "light", "#fcfcfb")[1])
        report, ok = palette.validate(
            with_neutral, "light", "#fcfcfb", allow_neutral=True
        )
        self.assertTrue(ok, report)
        self.assertFalse(
            palette.validate(two_greys, "light", "#fcfcfb", allow_neutral=True)[1]
        )

        ok_cli = subprocess.run(
            [
                sys.executable,
                palette.__file__,
                ",".join(with_neutral),
                "--allow-neutral",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(ok_cli.returncode, 0, ok_cli.stdout + ok_cli.stderr)

        bad_cli = subprocess.run(
            [
                sys.executable,
                palette.__file__,
                ",".join(with_neutral),
                "--ordinal",
                "--allow-neutral",
            ],
            capture_output=True,
            text=True,
        )
        self.assertEqual(bad_cli.returncode, 2)

    def test_verify_brief_mjx_nested_dirs_citations_and_svg_warnings(self):
        mjx = '<svg viewBox="0 0 100 50"><mjx-container>x</mjx-container></svg>'
        for flags in ((), ("--deck",)):
            with self.subTest(flags=flags):
                res = self.check_document(mjx, *flags)
                self.assertEqual(res.returncode, 1)
                self.assertIn("<mjx-container> inside <svg>", res.stderr)

        marp_math = '<svg data-marpit-svg="" viewBox="0 0 1280 720"><foreignObject><section><mjx-container><svg viewBox="0 -500 500 500"><path d="M0 0"/></svg></mjx-container></section></foreignObject></svg>'
        marp_math_res = self.check_document(marp_math, "--deck")
        self.assertEqual(marp_math_res.returncode, 0, marp_math_res.stderr)
        self.assertNotIn("<mjx-container> inside <svg>", marp_math_res.stderr)
        self.assertEqual(verifier.extract_chart_svgs(marp_math), [])

        # Nested run or repo directory fails even when logged in run_log.md.
        for subname, marker in (
            ("sub_base", "brief.html"),
            ("cloned", "pyproject.toml"),
        ):
            with self.subTest(subname=subname):
                with tempfile.TemporaryDirectory() as temporary:
                    run = Path(temporary)
                    (run / "brief.html").write_text(
                        "<html><body><h1>Synthetic</h1></body></html>"
                    )
                    (run / "prompt.md").write_text("ask")
                    (run / "methodology.md").write_text("method")
                    (run / "run_log.md").write_text(f"- {subname}/ logged\n")
                    nested = run / subname
                    nested.mkdir()
                    (nested / marker).write_text("nested")
                    res = subprocess.run(
                        [sys.executable, str(VERIFY), str(run / "brief.html")],
                        capture_output=True,
                        text=True,
                    )
                    self.assertEqual(res.returncode, 1)
                    self.assertIn(f"'{subname}/'", res.stderr)

        # External citation link passes --strict when brief is otherwise complete.
        chart_svg = renderer.render_chart(
            {**copy.deepcopy(SPECS[0]), "single_mode": "light"}
        )
        complete_body = (
            "<p>" + ("Methodology details and findings summary. " * 12) + "</p>"
            '<p>Source: <a href="https://example.org/cite">citation</a>.</p>'
            + chart_svg
            + "<table><tr><th>Metric</th><th>Value</th></tr><tr><td>A</td><td>1</td></tr></table>"
        )
        cite_res = self.check_document(complete_body, "--strict")
        self.assertEqual(cite_res.returncode, 0, cite_res.stdout + cite_res.stderr)
        self.assertIn("note: brief has external <a> links", cite_res.stdout)

        # svg_warnings returns [] on all 5 rendered SPECS.
        for spec in SPECS:
            with self.subTest(spec=spec["id"]):
                rendered = renderer.render_chart(spec)
                self.assertEqual(len(verifier.extract_chart_svgs(rendered)), 1)
                self.assertEqual(verifier.svg_warnings(rendered), [])

        clipped = (
            '<svg viewBox="0 0 100 50"><text x="95" y="20">TooLongLabel</text></svg>'
        )
        self.assertTrue(
            any("may clip viewBox" in w for w in verifier.svg_warnings(clipped))
        )
        overlap = (
            '<svg viewBox="0 0 200 100">'
            '<text x="20" y="30" font-size="11">FirstLabel</text>'
            '<text x="25" y="32" font-size="11">SecondLabel</text>'
            "</svg>"
        )
        self.assertTrue(any("may overlap" in w for w in verifier.svg_warnings(overlap)))
        repeated = (
            '<svg viewBox="0 0 200 200">'
            '<text x="40" y="40" text-anchor="end">1.0</text>'
            '<text x="40" y="80" text-anchor="end">1.0</text>'
            '<text x="40" y="120" text-anchor="end">1.5</text>'
            "</svg>"
        )
        self.assertTrue(
            any(
                "repeated axis tick label '1.0'" in w
                for w in verifier.svg_warnings(repeated)
            )
        )

    def test_verify_brief_marp_deck_svg_wrappers_and_script_templates(self):
        filler = "<p>" + ("Methodology details and findings summary. " * 12) + "</p>"
        table = "<table><tr><th>Metric</th><th>Value</th></tr><tr><td>A</td><td>1</td></tr></table>"
        marp_script = "<script>const tpl = `<svg ${x}></svg>`;</script>"

        with tempfile.TemporaryDirectory() as temporary:
            folder = Path(temporary)
            slide = (
                '<svg data-marpit-svg="" viewBox="0 0 1280 720">'
                "<foreignObject><section>"
                '<svg viewBox="0 0 400 200"><rect width="100" height="50"/></svg><br>'
                "</section></foreignObject></svg>"
            )

            with_chart = folder / "deck_with_chart.html"
            with_chart.write_text(
                "<html><body><h1>Deck</h1>"
                + filler
                + table
                + slide
                + marp_script
                + "</body></html>"
            )
            res = verifier.verify(with_chart, deck=True)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.warnings, [])
            self.assertEqual(res.svg_count, 1)
            cli_ok = subprocess.run(
                [sys.executable, str(VERIFY), str(with_chart), "--deck", "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli_ok.returncode, 0, cli_ok.stdout + cli_ok.stderr)

            broken_chart = folder / "deck_broken_chart.html"
            broken_chart.write_text(
                "<html><body><h1>Deck</h1>"
                + filler
                + table
                + slide.replace('<rect width="100" height="50"/>', "<g><text>open</g>")
                + marp_script
                + "</body></html>"
            )
            res_broken = verifier.verify(broken_chart, deck=True)
            self.assertIn("malformed inline <svg> XML", res_broken.warnings)

            two_slides = folder / "deck_two_slides.html"
            two_slides.write_text(
                "<html><body><h1>Deck</h1>"
                + filler
                + table
                + slide * 2
                + marp_script
                + "</body></html>"
            )
            res_two = verifier.verify(two_slides, deck=True)
            self.assertEqual((res_two.svg_count, res_two.warnings), (2, []))

            without_chart = folder / "deck_without_chart.html"
            without_chart.write_text(
                "<html><body><h1>Deck</h1>"
                + filler
                + table
                + '<svg data-marpit-svg="" viewBox="0 0 1280 720">'
                + "<foreignObject><section><h2>Slide</h2><p>Text only.</p><br>"
                + "</section></foreignObject></svg>"
                + marp_script
                + "</body></html>"
            )
            res_empty = verifier.verify(without_chart, deck=True)
            self.assertEqual(res_empty.errors, [])
            self.assertEqual(res_empty.svg_count, 0)
            self.assertEqual(res_empty.warnings, ["brief has no inline SVG chart"])
            cli_fail = subprocess.run(
                [
                    sys.executable,
                    str(VERIFY),
                    str(without_chart),
                    "--deck",
                    "--strict",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli_fail.returncode, 1)
            self.assertIn("brief has no inline SVG chart", cli_fail.stdout)
            self.assertNotIn("malformed inline <svg> XML", cli_fail.stdout)

    def test_verify_brief_executive_style_checks(self):
        filler = "<p>" + ("Methodology details and findings summary. " * 12) + "</p>"
        table = "<table><tr><th>Metric</th><th>Value</th></tr><tr><td>A</td><td>1</td></tr></table>"
        neutral_svg = (
            '<svg viewBox="0 0 400 200">'
            '<text x="20" y="24">90-day cumulative churn rate by cohort (%)</text>'
            '<rect width="100" height="50"/></svg>'
        )

        # 1. Meta-leaks, domain false-positive guard, and prompt.md initial-ask allowlist.
        meta_body = (
            filler
            + "<p>Per the follow-up steer, numbers match.</p>"
            + neutral_svg
            + table
        )
        meta_res = self.check_document(meta_body, "--strict")
        self.assertEqual(meta_res.returncode, 1)
        self.assertIn("workflow/session meta-text", meta_res.stdout)

        domain_body = (
            filler
            + "<p>Cost per prompt fell 18% on user-directed transfers for an "
            + "AI-native vendor; feed margin per steer held.</p>"
            + neutral_svg
            + table
        )
        domain_res = self.check_document(domain_body, "--strict")
        self.assertEqual(
            domain_res.returncode, 0, domain_res.stdout + domain_res.stderr
        )
        self.assertNotIn("warning:", domain_res.stdout)

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "prompt.md").write_text(
                "Check synthetic RNG seed stability across cohorts.\n\n"
                "## Steer — 2026-12-05T12:00:00Z\nFollow-up steer: also check retention.\n"
            )
            (run / "methodology.md").write_text("Computed from local cohort table.")
            (run / "run_log.md").write_text("- independent review completed\n")
            (run / "map.md").write_text(
                "Updated: 2026-12-05T12:15:00Z\n- [+] Seed stability verified.\n"
            )
            (run / "scratch" / "review").mkdir(parents=True)
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T12:20:00Z\n"
                "Delivery-Audit: 2026-12-05T12:30:00Z\n"
                "1. [minor] Checked seed invariance.\n"
            )

            allowed_brief = run / "brief.html"
            allowed_brief.write_text(
                "<html><head><title>RNG Stability Check</title></head>"
                "<body><h1>RNG Check</h1>"
                + filler
                + "<p>The synthetic RNG seed remained stable across runs.</p>"
                + neutral_svg
                + table
                + "</body></html>"
            )
            allow_res = subprocess.run(
                [sys.executable, str(VERIFY), str(allowed_brief), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(
                allow_res.returncode, 0, allow_res.stdout + allow_res.stderr
            )

            steer_brief = run / "brief.html"
            steer_brief.write_text(
                "<html><head><title>RNG Stability Check</title></head>"
                "<body><h1>RNG Check</h1>"
                + filler
                + "<p>After the follow-up steer, retention was checked.</p>"
                + neutral_svg
                + table
                + "</body></html>"
            )
            steer_res = subprocess.run(
                [sys.executable, str(VERIFY), str(steer_brief), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(steer_res.returncode, 1)
            self.assertIn("workflow/session meta-text", steer_res.stdout)

        # 2. Marp deck chrome: pagination & multi-footer fail --strict; single Note footer is a note.
        paginated_slide = (
            '<svg data-marpit-svg="" viewBox="0 0 1280 720">'
            "<foreignObject><section>"
            + neutral_svg
            + '<div data-marpit-pagination="1">1</div>'
            + "</section></foreignObject></svg>"
        )
        pag_res = self.check_document(
            filler + table + paginated_slide, "--deck", "--strict"
        )
        self.assertEqual(pag_res.returncode, 1)
        self.assertIn("persistent slide chrome", pag_res.stdout)

        multi_footer_slide = (
            '<svg data-marpit-svg="" viewBox="0 0 1280 720">'
            "<foreignObject><section>"
            + neutral_svg
            + "<footer>Note: First note.</footer><footer>Note: Second note.</footer>"
            + "</section></foreignObject></svg>"
        )
        mf_res = self.check_document(
            filler + table + multi_footer_slide, "--deck", "--strict"
        )
        self.assertEqual(mf_res.returncode, 1)
        self.assertIn("persistent slide chrome", mf_res.stdout)

        note_footer_slide = (
            '<svg data-marpit-svg="" viewBox="0 0 1280 720">'
            "<foreignObject><section>"
            + neutral_svg
            + "<footer>Note: Excludes 42 migrated accounts.</footer>"
            + "</section></foreignObject></svg>"
        )
        nf_res = self.check_document(
            filler + table + note_footer_slide, "--deck", "--strict"
        )
        self.assertEqual(nf_res.returncode, 0, nf_res.stdout + nf_res.stderr)
        self.assertIn("note: slide uses <footer>", nf_res.stdout)

        # 3. Filled brief_template.html passes --strict with zero warnings.
        template_path = ROOT / ".claude/skills/analyse/assets/brief_template.html"
        raw_template = template_path.read_text(encoding="utf-8")
        # Strip leading header comment before <html
        filled = re.sub(
            r"<!DOCTYPE html>\s*<!--.*?-->",
            "<!DOCTYPE html>",
            raw_template,
            count=1,
            flags=re.S,
        )
        light_svg = renderer.render_chart(
            {**copy.deepcopy(SPECS[0]), "single_mode": "light"}
        )
        filled = re.sub(
            r"<!--\s*Inline light-mode SVG chart.*?-->",
            light_svg,
            filled,
            count=1,
            flags=re.S,
        )
        counter = [0]

        def _fill_comment(_match: re.Match[str]) -> str:
            counter[0] += 1
            return f"Verified section copy item {counter[0]} with observed metrics and limits."

        filled = re.sub(r"<!--.*?-->", _fill_comment, filled, flags=re.S)

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            brief_path = run / "brief.html"
            (run / "prompt.md").write_text("Evaluate weekly task output by cohort.")
            (run / "methodology.md").write_text("Aggregated from weekly task records.")
            (run / "run_log.md").write_text("- independent review completed\n")
            (run / "map.md").write_text(
                "Updated: 2026-12-05T09:50:00Z\n- [+] Cohort metrics verified.\n"
            )
            brief_path.write_text(filled, encoding="utf-8")
            (run / "scratch" / "review").mkdir(parents=True)
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "Delivery-Audit: 2026-12-05T10:15:00Z\n"
                "1. [minor] Template smoke test checked.\n"
            )
            res = verifier.verify(brief_path)
            self.assertEqual(res.errors, [])
            self.assertEqual(res.warnings, [])
            cli = subprocess.run(
                [sys.executable, str(VERIFY), str(brief_path), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(cli.returncode, 0, cli.stdout + cli.stderr)

            # Cutting optional section.appendix leaves valid section.backmatter.
            lean_filled = re.sub(
                r'<section class="appendix">.*?(?=<section class="backmatter">)',
                "",
                filled,
                flags=re.S,
            )
            self.assertIn('<section class="backmatter">', lean_filled)
            self.assertNotIn('<section class="appendix">', lean_filled)
            brief_path.write_text(lean_filled, encoding="utf-8")
            lean_res = verifier.verify(brief_path)
            self.assertEqual(lean_res.errors, [])
            self.assertEqual(lean_res.warnings, [])

    def test_verify_brief_v3_gates_and_claims(self):
        filler = "<p>" + ("Observed monthly cohorts and metrics. " * 12) + "</p>"
        table = "<table><tr><th>Metric</th><th>Value</th></tr><tr><td>A</td><td>1</td></tr></table>"
        neutral_svg = (
            '<svg viewBox="0 0 400 200">'
            '<text x="20" y="24">90-day cohort retention (%)</text>'
            '<rect width="100" height="50"/></svg>'
        )

        # 1. Path leaks never allowlisted from prompt.md; URL & slash prose safe; scratch notes.
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "prompt.md").write_text(
                "Read /Users/alice/data.csv and save in workspaces/demo-run."
            )
            (run / "methodology.md").write_text("Computed from data.csv.")
            (run / "run_log.md").write_text("- independent review completed\n")
            (run / "map.md").write_text(
                "Updated: 2026-12-05T09:50:00Z\n"
                "## Theories ([?] open · [+] confirmed)\n"
                "- `[?]` inline legend token\n"
                "- [+] Cohorts verified.\n"
            )
            (run / "scratch" / "review").mkdir(parents=True)
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "Delivery-Audit: 2026-12-05T10:15:00Z\n"
                "1. [minor] Checked numbers.\n"
            )
            brief = run / "brief.html"
            clean_html = (
                "<html><head><title>Retention Review</title></head>"
                "<body><h1>Cohort retention rose 3.2pp to $4.52M across cohorts</h1>"
                + filler
                + '<p>Source <a href="https://example.com/home/pricing">docs</a>; '
                + "Active/Users/Cohort ratio and CR1/CR2 metrics held.</p>"
                + "<h2>Watch Items</h2><ul><li>Reverse if churn exceeds 5%.</li></ul>"
                + neutral_svg
                + table
                + '<section class="backmatter"><h2>Methodology &amp; Technical Details</h2>'
                + "<p>Used Welch ANOVA on <code>fct_user_state</code> and scratch/fit.py.</p>"
                + "</section></body></html>"
            )
            brief.write_text(clean_html, encoding="utf-8")

            # Empty findings.md fails --strict; full split-review headers pass --strict.
            (run / "scratch" / "review" / "findings.md").write_text("   \n")
            missing_rev = verifier.verify(brief)
            self.assertTrue(
                any(
                    "missing or empty scratch/review/findings.md" in w
                    for w in missing_rev.warnings
                )
            )
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "Delivery-Audit: 2026-12-05T10:15:00Z\n"
                "1. [minor] Checked numbers.\n"
            )
            reviewed = verifier.verify(brief)
            self.assertEqual(reviewed.warnings, [], reviewed.warnings)

            # Screen-1 fallback passes --strict with a note when review artifacts absent.
            fallback_run = run / "fallback"
            fallback_run.mkdir()
            (fallback_run / "prompt.md").write_text("Evaluate retention.")
            (fallback_run / "methodology.md").write_text("Aggregated table.")
            (fallback_run / "run_log.md").write_text("- quota failure\n")
            (fallback_run / "map.md").write_text(
                "Updated: 2026-12-05T10:00:00Z\n- [+] Evaluated retention.\n"
            )
            fb_brief = fallback_run / "brief.html"
            fb_brief.write_text(
                "<html><head><title>Fallback Test</title></head><body><h1>Retention Test</h1>"
                '<section class="bottomline">Independent review not completed (quota).</section>'
                + filler
                + neutral_svg
                + table
                + "</body></html>"
            )
            fb_res = verifier.verify(fb_brief)
            self.assertEqual(fb_res.warnings, [], fb_res.warnings)
            self.assertTrue(
                any("Independent review not completed" in n for n in fb_res.notes)
            )

            # Child sub-run under analyse/<sub-slug>/ skips root map/review requirement.
            child_dir = run / "analyse" / "subcheck"
            child_dir.mkdir(parents=True)
            child_brief = child_dir / "brief.html"
            child_brief.write_text(clean_html, encoding="utf-8")
            self.assertEqual(verifier.verify(child_brief).warnings, [])

            # map.md open [?] (including **[?]**), missing Updated:, and missing map.md checks.
            (run / "map.md").write_text("- **[?]** Unsettled rival check.\n")
            open_q = verifier.verify(brief)
            self.assertTrue(any("open [?] item(s)" in w for w in open_q.warnings))
            self.assertTrue(any("missing 'Updated:" in w for w in open_q.warnings))

            (run / "map.md").write_text("Updated: 2026-12-05T09:50:00Z\n- [+] Clean.\n")

            map_missing_run = run / "no_map"
            map_missing_run.mkdir()
            (map_missing_run / "prompt.md").write_text("Ask.")
            (map_missing_run / "run_log.md").write_text(
                "- independent review completed\n"
            )
            (map_missing_run / "methodology.md").write_text("Method.")
            (map_missing_run / "scratch" / "review").mkdir(parents=True)
            (map_missing_run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\nDelivery-Audit: 2026-12-05T10:15:00Z\n"
            )
            mm_brief = map_missing_run / "brief.html"
            mm_brief.write_text(clean_html, encoding="utf-8")
            self.assertTrue(
                any("no map.md yet" in w for w in verifier.verify(mm_brief).warnings)
            )

            # Unclosed [blocker], missing Delivery-Audit:, and future dataset dates cannot spoof timestamps.
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "1. [blocker] Cutoff date 2029-12-31 is wrong.\n"
            )
            blocker_res = verifier.verify(brief)
            self.assertTrue(
                any("no 'Delivery-Audit:" in w for w in blocker_res.warnings)
            )
            self.assertTrue(
                any("unclosed [blocker]/[major]" in w for w in blocker_res.warnings)
            )
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "### 1. [blocker] Cutoff date 2029-12-31 is wrong.\n"
                "> Disposition: Fixed cutoff filter in scratch/01.sql.\n"
                "Delivery-Audit: 2026-12-05T10:15:00Z\n"
                "0 [blocker], 0 [major].\n"
            )
            self.assertEqual(verifier.verify(brief).warnings, [])

            # Screen-1 fallback must NOT silence unclosed [blocker].
            (fallback_run / "scratch" / "review").mkdir(parents=True)
            (fallback_run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n1. [blocker] Unresolved grain bug.\n"
            )
            fb_blocked = verifier.verify(fb_brief)
            self.assertTrue(
                any("unclosed [blocker]/[major]" in w for w in fb_blocked.warnings)
            )

            # Delivery-Audit older than Reviewed warns; space/precision-normalized timestamps match cleanly.
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05 10:30:30\nDelivery-Audit: 2026-12-05T10:30Z\n"
            )
            order_res = verifier.verify(brief)
            self.assertTrue(
                any("predates latest Reviewed:" in w for w in order_res.warnings)
            )

            # Post-steer causal ordering: steer -> map.md -> rebuilt brief -> Delivery-Audit (packaging steer skips Reviewed bump).
            (run / "prompt.md").write_text(
                "Read /Users/alice/data.csv and save in workspaces/demo-run.\n\n"
                "## Steer — 2026-12-05T12:00:00Z\nAlso check pricing tier (and dataset date 2029-12-31).\n"
            )
            (run / "run_log.md").write_text("- started analysis\n")
            stale_res = verifier.verify(brief)
            self.assertTrue(
                any("steer after map.md 'Updated:'" in w for w in stale_res.warnings)
            )
            self.assertTrue(
                any(
                    "steer after the latest Delivery-Audit" in w
                    for w in stale_res.warnings
                )
            )
            (run / "map.md").write_text("Updated: 2026-12-05 12:15\n- [+] Updated.\n")
            brief.write_text(clean_html, encoding="utf-8")
            (run / "scratch" / "review" / "findings.md").write_text(
                "Reviewed: 2026-12-05T10:00:00Z\n"
                "1. [minor] Pricing unchanged; future date 2029-12-31 noted.\n"
                "Delivery-Audit: 2026-12-05T12:30:00Z\n"
            )
            fresh_res = verifier.verify(brief)
            self.assertEqual(fresh_res.warnings, [], fresh_res.warnings)

            # Verify path leaks bypass prompt allowlist.
            leaked_html = clean_html.replace(
                "across cohorts",
                "from /Users/alice/data.csv in workspaces/demo-run",
            )
            brief.write_text(leaked_html, encoding="utf-8")
            leak_res = verifier.verify(brief)
            self.assertTrue(
                any("filesystem or workspace path" in w for w in leak_res.warnings)
            )

        # 2. --claims number containment (K/M/B/% vs sign mismatch, scratch .md exclusion, rec & watch blocks).
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            scratch.mkdir()
            (scratch / "summary.json").write_text(
                '{"rev": 4520000.0, "old": 14.8, "new": 11.6, "delta_pp": -12.4, "small": -3.2, "pos_only": 77.7}'
            )
            (scratch / "notes.md").write_text(
                "Fabricated figure 999.9 should be ignored.\n"
            )
            (scratch / "chart_specs.json").write_text('{"bogus": 888.8}')
            brief = run / "brief.html"
            brief.write_text(
                "<html><head><title>Claims Test</title></head><body>"
                "<h1>Every region grew to $4.52M (-12.4pp main, -3.2pp sub vs -3.4pp wrong, -77.7pp signflip, 999.9 fake, 888.8 chart)</h1>"
                + '<section class="rec"><h2>Recommendation</h2><table><tr><td>Trigger</td><td>55.5%</td></tr></table></section>'
                + "<h2>Watch Items</h2><ul><li>Stop if defect hits 88.8%.</li></ul>"
                + filler
                + neutral_svg
                + table
                + "</body></html>"
            )
            claims_cli = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(claims_cli.returncode, 0)
            self.assertNotIn("ok: verified brief", claims_cli.stdout)
            self.assertIn("$4.52M [matched scratch]", claims_cli.stdout)
            self.assertIn("-12.4pp [matched scratch]", claims_cli.stdout)
            self.assertIn("-3.2pp [weak match (<3 sig figs)]", claims_cli.stdout)
            self.assertIn("-3.4pp [unmatched/derived", claims_cli.stdout)
            self.assertIn("-77.7pp [magnitude match (check sign)]", claims_cli.stdout)
            self.assertIn("999.9 [unmatched/derived", claims_cli.stdout)
            self.assertIn("888.8 [unmatched/derived", claims_cli.stdout)
            self.assertIn("[Document rec]", claims_cli.stdout)
            self.assertIn("[Document watch]", claims_cli.stdout)
            self.assertIn("quantifiers: Every", claims_cli.stdout)

        leak_meta_res = self.check_document(
            "<h1>Script scratch/01.sql drove results</h1>"
            + "<p>Updated per map.md with [+] confirmed and [?] open.</p>"
            + filler
            + neutral_svg
            + table,
            "--strict",
        )
        self.assertEqual(leak_meta_res.returncode, 1)
        self.assertIn(
            "headline layer names scratch/script filenames", leak_meta_res.stdout
        )
        self.assertIn("workflow/session meta-text", leak_meta_res.stdout)

        # 3. data-no-chart opt-out, heatmap svg_warnings fix, <head><title> vs <svg><title>, jargon, deck tags/tables.
        no_chart_ok = self.check_document(
            filler + table,
            "--strict",
        )
        self.assertEqual(no_chart_ok.returncode, 1)

        with tempfile.TemporaryDirectory() as temporary:
            p = Path(temporary) / "standalone.html"
            p.write_text(
                "<html><head><title>Table Only Audit</title></head>"
                '<body data-no-chart="Pure two-source bridge">'
                "<h1>Audit reconciled</h1>" + filler + table + "</body></html>"
            )
            opt = subprocess.run(
                [sys.executable, str(VERIFY), str(p), "--strict"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(opt.returncode, 0, opt.stdout + opt.stderr)
            self.assertIn("data-no-chart", opt.stdout)

        heatmap_svg = (
            '<svg viewBox="0 0 300 200">'
            '<text x="80" y="40" text-anchor="middle">0%</text>'
            '<text x="140" y="40" text-anchor="middle">0%</text>'
            '<text x="200" y="40" text-anchor="middle">8/81</text>'
            '<text x="80" y="80" text-anchor="middle">10%</text>'
            '<text x="140" y="80" text-anchor="middle">10%</text>'
            '<text x="200" y="80" text-anchor="middle">5%*</text>'
            '<text x="80" y="160" text-anchor="middle">M1</text>'
            '<text x="140" y="160" text-anchor="middle">M2</text>'
            '<text x="200" y="160" text-anchor="middle">M3</text>'
            "</svg>"
        )
        self.assertEqual(verifier.svg_warnings(heatmap_svg), [])

        with tempfile.TemporaryDirectory() as temporary:
            p = Path(temporary) / "jargon.html"
            p.write_text(
                "<html><head><title>- brief</title></head><body>"
                "<h1>Bonferroni adjustment on <code>fct_orders</code> with HC1 standard errors</h1>"
                + filler
                + '<svg viewBox="0 0 200 100"><title>-3.2pp</title><rect width="50" height="30"/></svg>'
                + table
                + "</body></html>"
            )
            jres = verifier.verify(p)
            self.assertTrue(
                any(
                    "<head><title> is missing or incomplete" in w for w in jres.warnings
                )
            )
            self.assertTrue(any("SQL identifiers" in w for w in jres.warnings))

        wide_cells = "<td>1</td>" * 9
        wide_tbl = f'<div class="scroll"><table class="tight"><tr>{wide_cells}</tr></table></div>'
        deck_html = (
            '<svg data-marpit-svg="" viewBox="0 0 1280 720"><foreignObject><section>'
            "<h1>Main Slide</h1><p>Rests on data: tested. Else the call reverses if turnover jumps.</p>"
            '<div class="note"><span>Note:</span> <code>fct_orders</code> filtered.</div>'
            + wide_tbl
            + neutral_svg
            + "</section></foreignObject></svg>"
            '<svg data-marpit-svg="" viewBox="0 0 1280 720"><foreignObject><section class="divider">'
            "<h1>Appendix</h1></section></foreignObject></svg>"
            '<svg data-marpit-svg="" viewBox="0 0 1280 720"><foreignObject><section>'
            "<h1>Appendix Table</h1>"
            + f"<table><tr>{wide_cells}<td>10</td></tr></table>"
            + "</section></foreignObject></svg>"
        )
        dres = self.check_document(deck_html, "--deck", "--strict")
        self.assertEqual(dres.returncode, 1)
        self.assertIn("internal decision-table tags", dres.stdout)
        self.assertIn("table on a main slide has 9 columns", dres.stdout)
        self.assertNotIn("Appendix slide", dres.stdout)
        self.assertNotIn("headline layer contains SQL identifiers", dres.stdout)
        self.assertIn("note: body or Appendix names SQL/estimator terms", dres.stdout)

        # 4. Marp auto-detection without --deck (and plain <script> still fails) + soft sprawl notes.
        auto_deck_html = (
            '<div class="marpit"><svg data-marpit-svg="" viewBox="0 0 1280 720">'
            "<foreignObject><section>"
            "<h1>"
            + " ".join(["word"] * 26)
            + "</h1>"
            + filler
            + neutral_svg
            + table
            + "</section></foreignObject></svg></div><script>/* marp runtime */</script>"
        )
        auto_res = self.check_document(auto_deck_html, "--strict")
        self.assertEqual(auto_res.returncode, 0, auto_res.stdout + auto_res.stderr)
        self.assertIn("note: auto-detected Marp slide deck", auto_res.stdout)
        self.assertIn("exceeds 25 words (26 words)", auto_res.stdout)

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "scratch").mkdir()
            (run / "scratch" / "s.json").write_text('{"x": 42}')
            deck_path = run / "brief.html"
            deck_path.write_text(
                "<html><head><title>Marp Claims</title></head><body>"
                + auto_deck_html.replace("</h1>", " reached 42%</h1>")
                + "</body></html>"
            )
            c_res = subprocess.run(
                [sys.executable, str(VERIFY), str(deck_path), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(c_res.returncode, 0, c_res.stdout + c_res.stderr)
            self.assertIn("[Slide 1 h1]", c_res.stdout)
            self.assertIn("42% [weak match (<3 sig figs)]", c_res.stdout)

        plain_script_res = self.check_document(
            "<h1>Plain HTML</h1>"
            + filler
            + neutral_svg
            + table
            + "<script>alert(1)</script>",
            "--strict",
        )
        self.assertEqual(plain_script_res.returncode, 1)
        self.assertIn("brief contains <script>", plain_script_res.stderr)

        sprawl_body = (
            "<h1>"
            + " ".join(["headline"] * 36)
            + "</h1>"
            + filler
            + neutral_svg
            + '<section class="rec">'
            + table
            + "</section>"
            + (table * 9)
        )
        sprawl_res = self.check_document(sprawl_body, "--strict")
        self.assertEqual(
            sprawl_res.returncode, 0, sprawl_res.stdout + sprawl_res.stderr
        )
        self.assertIn("exceeds 35 words (36 words)", sprawl_res.stdout)
        self.assertIn(
            "9 main-body content tables and 0 Appendix tables left open "
            "(Appendix counted at half: 9 > 8)",
            sprawl_res.stdout,
        )

        # Appendix tables count half towards the same budget of 8; a table collapsed
        # inside <details> is not a visible table and is not counted at all.
        def appendix_body(appendix_tables: int, one_table: str = table) -> str:
            return (
                "<h1>Plain HTML</h1>"
                + filler
                + neutral_svg
                + (one_table * 5)
                + '<section class="appendix"><h2>Appendix: Supporting Results</h2>'
                + (one_table * appendix_tables)
                + "</section>"
            )

        over_res = self.check_document(appendix_body(8), "--strict")
        self.assertEqual(over_res.returncode, 0, over_res.stdout + over_res.stderr)
        self.assertIn(
            "5 main-body content tables and 8 Appendix tables left open "
            "(Appendix counted at half: 9 > 8)",
            over_res.stdout,
        )
        # one chart, no collapsed data table under it
        self.assertIn("inline charts: 1, collapsed data tables: 0", over_res.stdout)
        at_budget_res = self.check_document(appendix_body(6), "--strict")
        self.assertEqual(
            at_budget_res.returncode, 0, at_budget_res.stdout + at_budget_res.stderr
        )
        self.assertNotIn("Appendix counted at half", at_budget_res.stdout)
        collapsed = (
            '<details class="data"><summary>Chart data</summary>' + table + "</details>"
        )
        collapsed_res = self.check_document(appendix_body(8, collapsed), "--strict")
        self.assertEqual(
            collapsed_res.returncode, 0, collapsed_res.stdout + collapsed_res.stderr
        )
        self.assertNotIn("Appendix counted at half", collapsed_res.stdout)
        self.assertNotIn("collapsed data tables", collapsed_res.stdout)

        # Decks: a slide of tables is a bad slide.
        def slide(body: str) -> str:
            return (
                '<svg data-marpit-svg="" viewBox="0 0 1280 720"><foreignObject><section>'
                + body
                + "</section></foreignObject></svg>"
            )

        table_deck = (
            slide("<h1>Chart slide</h1>" + filler + neutral_svg)
            + slide("<h1>Two tables</h1>" + table + table)
            + slide("<h1>Chart and table</h1>" + neutral_svg + table)
        )
        table_deck_res = self.check_document(table_deck, "--deck", "--strict")
        table_deck_out = table_deck_res.stdout + table_deck_res.stderr
        self.assertEqual(table_deck_res.returncode, 1, table_deck_out)
        self.assertIn("Slide 2 holds 2 tables", table_deck_out)
        self.assertNotIn("Slide 3 holds", table_deck_out)
        self.assertIn("main slides with a table: Slide 2, Slide 3", table_deck_out)
        self.assertIn(
            "main slides with both a chart and a table: Slide 3", table_deck_out
        )
        chart_deck_res = self.check_document(
            slide("<h1>Chart slide</h1>" + filler + neutral_svg), "--deck", "--strict"
        )
        self.assertNotIn(
            "main slides with a table", chart_deck_res.stdout + chart_deck_res.stderr
        )

    def test_verify_brief_notes_do_not_hide_later_claims(self):
        def parse(body):
            parser = verifier.BriefParser()
            parser.feed(f"<html><body><main>{body}</main></body></html>")
            parser.close()
            return parser

        def texts(parser):
            return [text for _label, text in parser.claim_blocks]

        # 1. A note element closes, so every later heading and lead is still read.
        for cls in ("note", "caveat", "slide-note"):
            with self.subTest(cls=cls):
                parser = parse(
                    f'<h1>Title of the brief</h1><p class="{cls}">Excludes tests.</p>'
                    '<section><h2>First finding holds</h2><p class="lead">Up 12.5%</p>'
                    "</section><section><h2>Second finding holds</h2></section>"
                    "<section><h2>Third finding holds</h2></section>"
                )
                found = texts(parser)
                for expected in (
                    "First finding holds",
                    "Up 12.5%",
                    "Second finding holds",
                    "Third finding holds",
                ):
                    self.assertIn(expected, found)
                self.assertIn(("Document note", "Excludes tests."), parser.claim_blocks)
                headline_texts = [
                    text for _label, text in parser.strict_headline_blocks
                ] + parser.soft_headline_texts
                self.assertNotIn("Excludes tests.", headline_texts)
                self.assertEqual(parser._doc_h2_count, 3)
                self.assertIsNone(parser.unclosed_capture())

        # 2. Same-name tags nested in a note are still counted, then the note closes.
        parser = parse(
            '<div class="note"><div>inner</div> tail</div><h2>After nested note</h2>'
        )
        self.assertEqual(texts(parser), ["inner tail", "After nested note"])
        self.assertIsNone(parser.unclosed_capture())

        # 3. An element with no end tag never starts a capture.
        parser = parse('<hr class="note"><img class="lead"><h2>After the rule</h2>')
        self.assertEqual(texts(parser), ["After the rule"])
        self.assertIsNone(parser.unclosed_capture())

        # 4. An omitted </p> ends at the next block tag or the container's end tag.
        parser = parse(
            '<section><p class="lead">Lead with 40% share<h2>Heading after lead</h2>'
            '</section><section><p class="note">Open note</section>'
            "<h2>Heading after open note</h2>"
        )
        self.assertEqual(
            texts(parser),
            [
                "Lead with 40% share",
                "Heading after lead",
                "Open note",
                "Heading after open note",
            ],
        )
        self.assertIsNone(parser.unclosed_capture())

        # 5. A capture left open is an error, with the line it opened on.
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            brief = run / "brief.html"
            brief.write_text(
                "<html><body>\n<h1>Title of the brief</h1>\n<h2>Never closed\n"
                "<section><p>Body text.</p></section>\n</body></html>",
                encoding="utf-8",
            )
            message = "parser lost its place inside <h2> opened at line 3"
            self.assertTrue(
                any(message in error for error in verifier.verify(brief).errors)
            )
            c_res = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(c_res.returncode, 1, c_res.stdout + c_res.stderr)
            self.assertIn(message, c_res.stderr)

        # 6. --claims says how much it read, and names scratch files it left out.
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            scratch.mkdir()
            (scratch / "summary.json").write_text('{"share": 41.25}')
            (scratch / "rows.csv").write_text("a,b\n1,2\n3,4\n")
            brief = run / "brief.html"
            brief.write_text(
                "<html><body><h1>Share reached 41.25% in 2024</h1>"
                '<p class="note">Excludes tests.</p><h2>Second heading is read</h2>'
                "</body></html>",
                encoding="utf-8",
            )
            c_res = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(c_res.returncode, 0, c_res.stdout + c_res.stderr)
            self.assertIn("41.25% [matched scratch]", c_res.stdout)
            self.assertIn(
                "coverage: 3 claim blocks read, 1 listed above; 1 numbers checked, "
                "1 skipped",
                c_res.stdout,
            )
            self.assertIn("scratch files: 2 read", c_res.stdout)

            cap = verifier.SCRATCH_FILE_BYTES_CAP
            verifier.SCRATCH_FILE_BYTES_CAP = 5
            try:
                capped = verifier._scratch_pool(run)
            finally:
                verifier.SCRATCH_FILE_BYTES_CAP = cap
            self.assertEqual(capped.files_read, [])
            self.assertEqual(capped.files_skipped, ["rows.csv", "summary.json"])

    def test_verify_brief_claim_pool_sign_notes_and_stale_previews(self):
        def claims(run, body):
            brief = run / "brief.html"
            brief.write_text(
                f"<html><body><main>{body}</main></body></html>", encoding="utf-8"
            )
            res = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            return res.stdout

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            (scratch / "data").mkdir(parents=True)
            (scratch / "results.json").write_text(
                '{"gap_usd": -245600.0, "excluded_accounts": 1234}'
            )
            # none of these are results, so none may back a claim
            (scratch / "claims_check.txt").write_text("777.7 [matched scratch]")
            (scratch / "deck_chart_specs.json").write_text('{"y": [666.6]}')
            (scratch / "data" / "input.csv").write_text("x\n555.5\n")
            out = claims(
                run,
                "<h1>Shortfall reached $245.6K against 777.7, 666.6 and 555.5</h1>"
                '<p class="note">Excludes 1,234 test accounts.</p>',
            )
            # 1. A positive display that only matches a negative output asks for a sign check.
            self.assertIn("$245.6K [magnitude match (check sign)]", out)
            # 2. Saved claims output, chart specs and input copies are not in the pool.
            for token in ("777.7", "666.6", "555.5"):
                self.assertIn(f"{token} [unmatched/derived", out)
            self.assertIn("scratch files: 1 read", out)
            # 3. Numbers inside a note are read back under their own label.
            self.assertIn("[Document note] Excludes 1,234 test accounts.", out)
            self.assertIn("1,234 [matched scratch]", out)

        # 4. The sorted lookup agrees with a plain scan of every value and scale.
        def plain_scan(display, unit, values):
            cleaned = re.sub(r"[\s,$€£]", "", display.replace("−", "-"))
            d = float(cleaned)
            k = len(cleaned.split(".", 1)[1]) if "." in cleaned else 0
            scales = {"K": (1e-3, 1.0), "M": (1e-6, 1.0), "B": (1e-9, 1.0)}.get(
                unit, verifier._SCRATCH_SCALES
            )
            tol = 0.51 * (10.0 ** (-k))
            weak = len(cleaned.lstrip("-0").replace(".", "")) < 3
            if any(abs(v * s - d) <= tol for v in values for s in scales):
                return "weak match (<3 sig figs)" if weak else "matched scratch"
            if d != 0 and any(
                abs(abs(v * s) - abs(d)) <= tol for v in values for s in scales
            ):
                return "magnitude match (check sign)"
            return "unmatched/derived — check instrument"

        pool = sorted(
            {
                round(sign * base * 10**exp, 6)
                for sign in (1, -1)
                for base in (0.1163, 0.4125, 2.456, 7.3, 9.9949, 9.995)
                for exp in range(-2, 10)
            }
            | {0.0, 51.35, 51.349, 51.351, -6.25, 1400.0, 1500.0}
        )
        displays = [
            ("11.6", "%"),
            ("11.63", "%"),
            ("11.7", "%"),
            ("−11.6", "%"),
            ("41.25", ""),
            ("245.6", "K"),
            ("2.46", "M"),
            ("2.5", "B"),
            ("51.35", ""),
            ("51.4", ""),
            ("-6.25", "M"),
            ("6.25", ""),
            ("1,400", ""),
            ("1,501", ""),
            ("0", ""),
            ("0.0", "%"),
            ("9.99", ""),
            ("10.0", ""),
            ("999", ""),
            ("12345.678", ""),
        ]
        for display, unit in displays:
            with self.subTest(display=display, unit=unit):
                self.assertEqual(
                    verifier._match_scratch_number(display, unit, pool),
                    plain_scan(display, unit, pool),
                )

        # 5. Previews that predate their own deliverable get a note; others do not.
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            (run / "prompt.md").write_text("Ask.")
            preview = run / "scratch" / "preview"
            preview.mkdir(parents=True)
            brief = run / "brief.html"
            brief.write_text("<html><body><h1>Title</h1></body></html>")
            now = brief.stat().st_mtime
            tile = preview / "brief-01.png"
            tile.write_bytes(b"png")
            other = preview / "deck.001.png"
            other.write_bytes(b"png")
            os.utime(other, (now - 900, now - 900))

            def preview_notes():
                _errors, _warnings, notes = verifier.run_folder_checks(brief)
                return [note for note in notes if "preview images" in note]

            os.utime(tile, (now + 5, now + 5))
            self.assertEqual(preview_notes(), [])
            os.utime(tile, (now - 300, now - 300))
            found = preview_notes()
            self.assertEqual(len(found), 1)
            self.assertIn("preview images for brief.html are 300s older", found[0])

    def test_verify_brief_scripts_missing_from_the_run_log_are_warned_about(self):
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            for folder in ("sql", "review", "__pycache__"):
                (scratch / folder).mkdir(parents=True)
            for name in (
                "01_profile.py",
                "sql/02_pull.sql",
                "data.py",
                "build_brief.py",
                "review/recheck.py",
                "__pycache__/cached.py",
            ):
                (scratch / name).write_text("pass\n")
            (scratch / "results.json").write_text("{}")
            (run / "prompt.md").write_text("Ask.")
            brief = run / "brief.html"
            brief.write_text("<html><body><h1>Title</h1></body></html>")
            log = run / "run_log.md"

            def script_warnings():
                _errors, warnings, _notes = verifier.run_folder_checks(brief)
                return [w for w in warnings if "never names these scratch/" in w]

            # no log yet: the missing-file warning covers it
            self.assertEqual(script_warnings(), [])

            log.write_text(
                "Source sensitivity: sensitive.\n"
                "- `2026-12-08T10:00:00Z` `scratch/01_profile.py` -> `scratch/results.json`\n"
                "- `2026-12-08T10:05:00Z` scratch/sql/02_pull.sql -> 3 tables read\n"
                "- loaded mydata.py and metadata.py helpers\n"
            )
            found = script_warnings()
            self.assertEqual(len(found), 1)
            self.assertIn("build_brief.py, data.py", found[0])
            for logged_or_exempt in (
                "01_profile.py",
                "02_pull.sql",
                "recheck.py",
                "cached",
            ):
                self.assertNotIn(logged_or_exempt, found[0])

            log.write_text(
                log.read_text()
                + "- `2026-12-08T10:20:00Z` scratch/data.py -> scratch/results.json\n"
                "- `2026-12-08T10:40:00Z` scratch/build_brief.py -> brief.html\n"
            )
            self.assertEqual(script_warnings(), [])

    def test_verify_brief_claims_name_the_json_key_behind_each_number(self):
        doc = {
            "h2": {"avg_rev_usd": 4520000.0, "delta_pct": -12.38},
            "months": [{"rev": 4.4}, {"rev": 4.64}],
            "flag": True,
            "label": "94.5%",
        }
        self.assertEqual(
            sorted(verifier._json_number_leaves(doc)),
            [
                (-12.38, "h2.delta_pct"),
                (4.4, "months[0].rev"),
                (4.64, "months[1].rev"),
                (4520000.0, "h2.avg_rev_usd"),
            ],
        )
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            scratch.mkdir()
            (scratch / "funnel.json").write_text(json.dumps(doc))
            (scratch / "dupes.json").write_text('{"copy_of_avg": 4520000.0}')
            (scratch / "broken.json").write_text('{"half": 42.42')
            (scratch / "monthly.csv").write_text("month,rate\nJuly,94.25\n")
            brief = run / "brief.html"
            brief.write_text(
                "<html><body><h1>Revenue fell 12.4% to $4.52M a month, with "
                "renewal at 94.25% and 61.61% elsewhere</h1></body></html>",
                encoding="utf-8",
            )
            res = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            out = res.stdout
            # two keys hold the same value: the first by name is shown, the rest counted
            self.assertIn(
                "$4.52M [matched scratch] ← dupes.json:copy_of_avg (+1 more)", out
            )
            # a sign-only match still names the key it came from
            self.assertIn(
                "12.4% [magnitude match (check sign)] ← funnel.json:h2.delta_pct", out
            )
            # a number found only in a CSV, or in a JSON file that does not parse
            self.assertIn("94.25% [matched scratch] ← no JSON key", out)
            self.assertIn("61.61% [unmatched/derived", out)
            self.assertIn(
                "sources: 2 numbers matched a JSON key, 1 matched no JSON key, "
                "1 unmatched",
                out,
            )

    def test_verify_brief_notes_results_written_after_the_stage_one_review(self):
        self.assertEqual(
            verifier._ts_epoch("2026-12-08T10:00:00Z"),
            datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc).timestamp(),
        )
        self.assertEqual(
            verifier._ts_epoch("2026-12-08 10:00"),
            verifier._ts_epoch("2026-12-08T10:00:00Z"),
        )
        self.assertIsNone(verifier._ts_epoch("2026-12-08"))

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            review = run / "scratch" / "review"
            review.mkdir(parents=True)
            (run / "prompt.md").write_text("Ask.")
            brief = run / "brief.html"
            brief.write_text("<html><body><h1>Title</h1></body></html>")
            findings = review / "findings.md"
            reviewed = datetime(2026, 12, 8, 10, 0, tzinfo=timezone.utc).timestamp()
            for name, minutes in (
                ("results.json", -10),
                ("late.json", 30),
                ("chart_data.json", 30),
                ("claims_out.txt", 30),
                ("review/recheck.json", 30),
            ):
                path = run / "scratch" / name
                path.write_text("{}")
                os.utime(path, (reviewed + 60 * minutes,) * 2)

            def late_notes():
                _errors, _warnings, notes = verifier.run_folder_checks(brief)
                return [
                    note for note in notes if "after the last Stage 1 review" in note
                ]

            findings.write_text("Reviewed: 2026-12-08T10:00:00Z\n\nNo findings.\n")
            found = late_notes()
            self.assertEqual(len(found), 1)
            self.assertIn("1 result file(s)", found[0])
            self.assertIn("late.json", found[0])
            for other in ("results.json", "chart_data", "claims_out", "recheck"):
                self.assertNotIn(other, found[0])

            # a delta pass after the late file clears it; a bare date cannot be compared
            findings.write_text(
                "Reviewed: 2026-12-08T10:00:00Z\n\nReviewed: 2026-12-08T10:45:00Z\n"
            )
            self.assertEqual(late_notes(), [])
            findings.write_text("Reviewed: 2026-12-08\n\nNo findings.\n")
            self.assertEqual(late_notes(), [])

    def test_disposition_formats_claims_fixes_and_multipanel_svg(self):
        # 1. _unclosed_findings handles parenthetical, inline, and ## Dispositions formats.
        parenthetical_findings = (
            "Reviewed: 2026-12-07T00:00:00Z\n"
            "1. [major] Sample split mismatch.\n"
            "- **Disposition (Exit 1 — Closed):** Fixed split.\n"
            "2. [blocker] Cutoff error.\n"
            "   **Disposition (Closed):** Fixed cutoff.\n"
        )
        self.assertEqual(verifier._unclosed_findings(parenthetical_findings), [])

        inline_findings = (
            "Reviewed: 2026-12-07T00:00:00Z\n"
            "1. [major] Headline not scoped to month 1 — Disposition: FIXED.\n"
            "2. [blocker] Missing cohort filter — Closed: Added filter.\n"
        )
        self.assertEqual(verifier._unclosed_findings(inline_findings), [])

        section_findings = (
            "Reviewed: 2026-12-07T00:00:00Z\n"
            "1. [major] Trigger 3 threshold inside noise.\n"
            "2. [blocker] Stale table reference.\n\n"
            "## Dispositions\n"
            "1. [major] Closed by changing trigger threshold.\n"
            "2. [blocker] Closed by refreshing table.\n"
            "   - **Disposition:** Re-verified.\n"
        )
        self.assertEqual(verifier._unclosed_findings(section_findings), [])

        still_open = (
            "Reviewed: 2026-12-07T00:00:00Z\n"
            "1. [major] First issue.\n"
            "2. [blocker] Second issue.\n\n"
            "## Dispositions\n"
            "1. [major] Closed first issue.\n"
        )
        self.assertEqual(
            verifier._unclosed_findings(still_open), ["2. [blocker] Second issue."]
        )

        # 2. --claims negative currency, pre-scaled M/K/B, 95% range, bare ints, and Marp SVG ticks.
        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            scratch = run / "scratch"
            scratch.mkdir()
            (scratch / "summary.json").write_text(
                '{"drop_m": -6.25, "delta_usd": -1.50, "profit_m": 18.40, "hit": 55.5}'
            )
            brief = run / "brief.html"
            deck_svg = (
                '<div class="marpit"><svg data-marpit-svg="" viewBox="0 0 1280 720">'
                "<foreignObject><section>"
                "<h1>Drop reached −$6.25M (delta −$1.50) and profit hit $18.40M "
                "over 5 cohorts in the 95% range of 55.5%</h1>"
                '<svg viewBox="0 0 200 100"><text x="10" y="20">80</text>'
                '<rect width="50" height="30"/></svg>'
                "</section></foreignObject></svg></div>"
            )
            brief.write_text(
                f"<html><head><title>Claims</title></head><body>{deck_svg}</body></html>",
                encoding="utf-8",
            )
            c_res = subprocess.run(
                [sys.executable, str(VERIFY), str(brief), "--claims"],
                capture_output=True,
                text=True,
            )
            self.assertEqual(c_res.returncode, 0, c_res.stdout + c_res.stderr)
            out = c_res.stdout
            self.assertNotIn("[unparsed]", out)
            self.assertIn("−$6.25M [matched scratch]", out)
            self.assertIn("−$1.50 [matched scratch]", out)
            self.assertIn("$18.40M [matched scratch]", out)
            self.assertIn("55.5% [matched scratch]", out)
            self.assertNotIn("95% [", out)
            self.assertNotIn(" 5 [", out)
            self.assertNotIn("80 [", out)

        # 3. svg_warnings catches consecutive repeated ticks and allows multi-panel repeats.
        two_panel = (
            '<svg viewBox="0 0 600 200">'
            '<text x="80" y="160" text-anchor="middle">Mar 2020</text>'
            '<text x="140" y="160" text-anchor="middle">Apr 2020</text>'
            '<text x="200" y="160" text-anchor="middle">May 2020</text>'
            '<text x="380" y="160" text-anchor="middle">Mar 2020</text>'
            '<text x="440" y="160" text-anchor="middle">Apr 2020</text>'
            '<text x="500" y="160" text-anchor="middle">May 2020</text>'
            "</svg>"
        )
        self.assertEqual(verifier.svg_warnings(two_panel), [])

        consec_repeat = (
            '<svg viewBox="0 0 400 200">'
            '<text x="80" y="160" text-anchor="middle">Mar 2020</text>'
            '<text x="140" y="160" text-anchor="middle">Mar 2020</text>'
            '<text x="200" y="160" text-anchor="middle">Apr 2020</text>'
            "</svg>"
        )
        self.assertTrue(
            any(
                "repeated axis tick label 'Mar 2020'" in w
                for w in verifier.svg_warnings(consec_repeat)
            )
        )

    def test_layout_check_injects_probe_and_handles_missing_chrome(self):
        layout_check = load_helper("hal_layout_check", LAYOUT_CHECK)

        doc_html = "<html><head></head><body><h1>Doc</h1></body></html>"
        doc_copy = layout_check.build_copy(doc_html, deck=False)
        self.assertIn("layout-check-result", doc_copy)
        self.assertIn("var DECK = false;", doc_copy)
        self.assertNotIn("svg[data-marpit-svg]{display:block", doc_copy)

        deck_html = (
            '<html><head></head><body><div class="marpit">'
            '<svg data-marpit-svg=""></svg></div>'
            "<script>marp()</script></body></html>"
        )
        deck_copy = layout_check.build_copy(deck_html, deck=True)
        self.assertNotIn("marp()", deck_copy)
        self.assertIn("svg[data-marpit-svg]{display:block", deck_copy)
        self.assertIn("var DECK = true;", deck_copy)

        with tempfile.TemporaryDirectory() as temporary:
            run = Path(temporary)
            brief = run / "brief.html"
            brief.write_text(doc_html, encoding="utf-8")
            res = subprocess.run(
                [
                    sys.executable,
                    str(LAYOUT_CHECK),
                    str(brief),
                    "--chrome",
                    "/nonexistent/chrome",
                ],
                capture_output=True,
                text=True,
            )
            self.assertEqual(res.returncode, 2, res.stdout + res.stderr)
            self.assertIn("skipped: Chrome not found", res.stdout)
            self.assertEqual(list(run.rglob(".layout_check_*")), [])


if __name__ == "__main__":
    unittest.main()
