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
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RENDER = ROOT / ".claude/skills/dataviz/scripts/render.py"
VERIFY = ROOT / ".claude/skills/analyse/scripts/verify_brief.py"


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


if __name__ == "__main__":
    unittest.main()
