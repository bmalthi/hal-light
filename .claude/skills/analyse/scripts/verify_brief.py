#!/usr/bin/env python3
"""Static checks for a HAL HTML brief.

Errors (exit 1) enforce the analyse skill's hard rules: no placeholders or
leftover template markers, html/body structure, self-contained (no external
scripts/styles/images/fonts), and no JS in a document brief. Warnings flag
things worth a look (no chart, very short text, a chart that would
turn dark for dark-mode readers, a table with more columns than the page
holds, a malformed ordinal such as "22th", and — when the brief sits in a
run folder — missing deliverables or files at the run root that the run
log never mentions); --strict promotes them to failures.
For the Marp deck variant pass --deck: it allows the <script> tags Marp
emits, while the placeholder and external-asset checks still apply.

This is document lint, not a sanitizer for untrusted HTML, and it reads only
the markup: layout faults (overflow, collisions, clipping) are measured by
layout_check.py; its SVG label estimates here are notes, never --strict failures.

Usage:
  uv run verify_brief.py <run>/brief.html
  uv run verify_brief.py <run>/brief.html --deck            # force Marp deck variant (auto-detected)
  uv run verify_brief.py <run>/brief.html --strict          # warnings fail too
  uv run verify_brief.py <run>/brief.html --claims          # list headline claims & match scratch/
"""

from __future__ import annotations

import argparse
import bisect
import json
import math
import re
import sys
import xml.etree.ElementTree as ET
from collections import namedtuple
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path

PLACEHOLDERS = re.compile(r"\b(TODO|FIXME|lorem ipsum|placeholder)\b|{{|}}", re.I)
COMMENT = re.compile(r"<!--(.*?)-->", re.S)
# external CSS pulls: url(http...), url(//...), @import — data: URIs are fine
CSS_EXTERNAL = re.compile(r"url\(\s*['\"]?\s*(?:https?:)?//|@import\b", re.I)
TEMPLATE = Path(__file__).resolve().parent.parent / "assets" / "brief_template.html"
ORDINAL = re.compile(r"(?<![\w.,])(\d+)(st|nd|rd|th)\b")
# what a run root may hold without explanation (analyse skill: "Root stays clean")
RUN_ROOT = {
    "prompt.md",
    "map.md",
    "run_log.md",
    "methodology.md",
    "brief.html",
    "brief.md",
    "brief.pdf",
    "live_prep.md",
    "scratch",
    "analyse",
}
MAP_RUN_REQUIRED = ("prompt.md", "map.md", "run_log.md", "methodology.md")
NESTED_RUN_MARKERS = (
    "brief.html",
    "run_log.md",
    "prompt.md",
    "pyproject.toml",
    ".git",
)
SCRIPT_OR_STYLE_RE = re.compile(
    r"<script\b[^>]*>.*?</script>|<style\b[^>]*>.*?</style>",
    re.I | re.S,
)
MJX_BLOCK_RE = re.compile(r"<mjx-container\b[^>]*>.*?</mjx-container>", re.I | re.S)
CHART_SVG_BLOCK_RE = re.compile(
    r"<svg\b(?![^>]*\bdata-marpit-svg\b)(?:(?!</?svg\b).)*?</svg>",
    re.I | re.S,
)
META_LEAK_RE = re.compile(
    r"\bfollow[- ]up steers?\b|\bkey steers applied\b|"
    r"\bper the (?:user'?s? )?steers?\b|\bprompt\.md\b|"
    r"\bmap\.md\b|\brun_log\.md\b|\bmap challenger\b|\bdelivery[- ]audit\b|"
    r"\bas an ai (?:assistant|language model|model)\b|"
    r"\bsynthetic rng\b",
    re.I,
)
MAP_MARKER_RE = re.compile(r"(?<!\w)\[(?:\?|\+|x|~)\](?!\w)")
PATH_LEAK_RE = re.compile(
    r"(?<![:\w/])/(?:Users|home)/[A-Za-z0-9_.-]+/[^\s<>'\")]+|"
    r"(?<![:\w/])/(?:private/)?var/folders/[^\s<>'\")]+|"
    r"\b[A-Za-z]:\\[^\s<>'\")]+|"
    r"\bworkspaces/[a-z0-9_-]+",
)
SCRATCH_REF_RE = re.compile(
    r"\bscratch/[a-z0-9_./-]+|\b[a-z0-9_]+\.(?:sql|py|duckdb)\b",
    re.I,
)
DECK_TAG_NAMES = (
    "Rests on data",
    "Rests on judgment",
    "Reverses if",
    "Next evidence",
    "Data settles",
)
DECK_TAG_RE = re.compile(
    r"(?<!\w)(?:Rests on data|Rests on judgment|Reverses if|Next evidence|Data settles)"
    r"\s*[:—–-]"
)
SQL_IDENT_RE = re.compile(r"\b(?:fct|dim|rpt|stg|mart|int)_[a-z0-9_]+\b", re.I)
SNAKE_CODE_RE = re.compile(r"\b[a-z][a-z0-9]*_[a-z0-9_]+\b")
ESTIMATOR_JARGON_RE = re.compile(
    r"\b(?:bonferroni|holm[- ]bonferroni|welch(?:'s)?|mann[- ]whitney|wilcoxon|"
    r"kolmogorov[- ]smirnov|kruskal[- ]wallis|shapley|tost|wls|2sls|lmdi|"
    r"cuped|ipcw|coxph|sup[- ]f|cgm|cqr|pava|dersimonian[- ]laird|"
    r"heteros[ck]edastic\w*)\b",
    re.I,
)
HC_CONTEXT_RE = re.compile(
    r"\b(?:(?:robust|cluster|standard\s+errors?|SEs?)\b[^.!?\n]{0,25}\bHC[0-3]|"
    r"HC[0-3]\b[^.!?\n]{0,25}\b(?:robust|standard\s+errors?|SEs?))\b"
)
REVIEW_FALLBACK_RE = re.compile(
    r"independent review (?:not completed|unavailable)",
    re.I,
)
ACTIVE_REVIEW_LOG_RE = re.compile(
    r"independent\s+(?:fresh-context\s+|model\s+|report\s+)?review|map\s+challenger|delivery[- ]audit|scratch/review",
    re.I,
)
MAP_UPDATED_RE = re.compile(
    r"^\s*(?:#+\s*|\*{0,2})Updated\*{0,2}\s*:\s*(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)",
    re.I | re.M,
)
FINDINGS_REVIEWED_RE = re.compile(
    r"^\s*(?:#+\s*|\*{0,2})Reviewed\*{0,2}\s*:\s*(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)",
    re.I | re.M,
)
FINDINGS_DELIVERY_RE = re.compile(
    r"^\s*(?:#+\s*|\*{0,2})Delivery[- ]Audit\*{0,2}\s*:\s*(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)",
    re.I | re.M,
)
OPEN_MAP_ITEM_RE = re.compile(r"(?<!\w)\[\?\](?!\w)")
FINDING_HEADER_RE = re.compile(
    r"^\s*(?:#{1,4}\s+(?:\d+[.)]\s*)?|[-*+]\s+|\d+[.)]\s+)\*{0,2}\[(blocker|major)\]",
    re.I | re.M,
)
DISPOSITION_LINE_RE = re.compile(
    r"^\s*(?:>\s*)?(?:[-*+]\s*)?\*{0,2}"
    r"(?:author\s+disposition|disposition|status|resolved|closed|fixed)"
    r"(?:\s*\([^)\n]{1,80}\))?"
    r"(?:\*{0,2}\s*[:—–-]|\s*[:—–-]\*{0,2})",
    re.I | re.M,
)
INLINE_DISPOSITION_RE = re.compile(
    r"(?:[—–-]\s*|\b)\*{0,2}(?:author\s+disposition|disposition|resolved|closed|fixed)"
    r"(?:\s*\([^)\n]{1,80}\))?\*{0,2}\s*[:—–-]",
    re.I,
)
DISPOSITIONS_SECTION_RE = re.compile(r"^\s*#{1,4}\s+.*\bdispositions?\b", re.I)
DISPOSITION_ITEM_RE = re.compile(r"^\s*(?:[-*+]|\d+[.)])\s+\S")
HEADING_HASHES_RE = re.compile(r"^\s*(#{1,6})\s+\S")
MARP_DECK_RE = re.compile(r'<div\s+class="marpit"|<svg[^>]*\bdata-marpit-svg\b', re.I)
CLAIMS_QUANT_RE = re.compile(
    r"\b(?:every|all|always|never|none|zero|only|sole|entirely|proves?|"
    r"identical|exact(?:ly)?|halves?|doubles?|triples?|largest|smallest|"
    r"highest|lowest|most|majority|firm|robust)\b",
    re.I,
)
CLAIMS_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])"
    r"([−-]?\s*(?:\$|\€|\£)?\s*(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?)"
    r"(?:\s*(%|(?:pp|bps|x|k|K|M|B)\b))?"
)
_APPENDIX_HEADING_RE = re.compile(r"^appendix\b", re.I)
_BACKMATTER_HEADING_RE = re.compile(
    r"^(?:methodology\b|question\s*(?:&|and)\s*framing\b)", re.I
)
_CELL_LABEL_RE = re.compile(r"^[-+−–—$€£¥.,/\d%\s()*<>±~kKmMbB]+$")
_SCRATCH_SCALES = (1.0, 100.0, 1e-3, 1e-6, 1e-9)
# scratch files larger than this are left out of the claim pool, and named
SCRATCH_FILE_BYTES_CAP = 25_000_000
# elements with no end tag: a block capture started on one would never close
_VOID_TAGS = frozenset(
    "area base br col embed hr img input link meta source track wbr".split()
)
# HTML lets </p> be omitted before these start tags and before these end tags
_P_CLOSING_STARTS = frozenset(
    "address article aside blockquote details div dl fieldset figcaption figure "
    "footer form h1 h2 h3 h4 h5 h6 header hgroup hr main menu nav ol p pre "
    "section table ul".split()
)
_P_CLOSING_ENDS = frozenset(
    "address article aside blockquote body dd details div dt fieldset figure "
    "footer form header html li main nav section td th".split()
)
SKIP_TRANSFORM_RE = re.compile(r"\b(?:rotate|scale|matrix|skew)", re.I)
TRANSLATE_RE = re.compile(r"translate\(\s*([^)]+)\)", re.I)
WIDE_TABLE = 9  # columns that no longer fit the text column at the default size
WIDE_TIGHT_TABLE = 11  # the same limit for table.tight (ten columns fit, rendered)
TABLE_BUDGET = 8  # main-body content tables a document may hold before a note
TABLE_APPENDIX_WEIGHT = 0.5  # an Appendix table counts half towards that budget


def _norm(comment_text: str) -> str:
    return " ".join(comment_text.split())


def template_markers() -> set[str]:
    """Every comment in the brief template is a fill-me marker; any of them
    surviving verbatim in a shipped brief means a section was never filled."""
    if not TEMPLATE.exists():
        return set()
    return {
        _norm(m)
        for m in COMMENT.findall(TEMPLATE.read_text(encoding="utf-8"))
        if _norm(m)
    }


def _prompt_text(brief: Path, *, initial_only: bool) -> str:
    """Return lowercased ask text from sibling prompt.md."""
    prompt_file = brief.parent / "prompt.md"
    if not prompt_file.is_file():
        return ""
    raw = prompt_file.read_text(encoding="utf-8", errors="replace")
    if initial_only:
        raw = re.split(
            r"\r?\n(?:#+\s*)?(?:\d{4}-\d{2}-\d{2}\b|(?:user\s+)?(?:follow[- ]?up|steer)\b)",
            raw,
            maxsplit=1,
            flags=re.I,
        )[0]
    return raw.lower()


def _in_child_subrun(folder: Path) -> bool:
    return (
        folder.parent.name == "analyse"
        and (folder.parent.parent / "prompt.md").exists()
    )


class BriefParser(HTMLParser):
    def __init__(self, *, deck: bool = False) -> None:
        super().__init__()
        self.deck = deck
        self.tags: set[str] = set()
        self.text_parts: list[str] = []
        self.asset_refs: list[str] = []  # src/srcset anywhere, href on <link>
        self.anchor_links: list[str] = []  # href on <a>
        self.style_chunks: list[str] = []  # <style>...</style> contents only
        self.inline_styles: list[str] = []  # element style="..." attributes
        self.mjx_in_svg = False
        self.no_chart_reason = ""
        self.head_titles: list[str] = []
        self.has_marp_pagination = False
        self.header_count = 0
        self.footers: list[str] = []
        # one entry per finished table: (most cells in a row, classes, inside .scroll, zone)
        self.tables: list[tuple[int, set[str], bool, str]] = []
        self.h1_blocks: list[tuple[str, str]] = []
        self.main_content_table_count = 0
        self.appendix_table_count = 0
        self.collapsed_table_count = 0
        # decks: tables per slide, the main slides that hold one, slides with a chart
        self.slide_table_counts: dict[int, int] = {}
        self.main_table_slides: list[int] = []
        self.chart_slides: set[int] = set()
        # Headline vs body text containers for reader-layer & claims extraction
        self.strict_headline_blocks: list[tuple[str, str]] = []  # (label, text)
        self.claim_blocks: list[tuple[str, str]] = []  # (label, text)
        self.soft_headline_texts: list[str] = []
        self.body_prose_texts: list[str] = []
        self.appendix_texts: list[str] = []
        self.non_backmatter_texts: list[str] = []
        self.code_items: list[tuple[str, str]] = []  # (tier: strict|soft|exempt, text)
        self.screen1_parts: list[str] = []
        self.non_svg_text_parts: list[str] = []
        self._open_tables: list[dict] = []
        self._divs: list[bool] = []  # per open <div>: is it a .scroll wrapper
        self._in_style = False
        self._in_script = False
        self._in_head = False
        self._in_head_title = False
        self._head_title_parts: list[str] = []
        self._chart_svgs: list[bool] = []
        self._chart_title_seen: list[bool] = []
        self._svg_depth = 0
        self._in_svg_text = False
        self._svg_text_parts: list[str] = []
        self._tag_stack: list[
            tuple[str, str, bool]
        ] = []  # (tag, zone_override, is_note)
        self._fallback_zone = "main"
        self._slide_index = 0
        self._deck_appendix_started = False
        self._in_slide_section = False
        self._current_slide_parts: list[str] = []
        self._current_slide_appendix = False
        self._block_tag: str | None = None
        self._block_open_line = 0
        self._block_kind: str | None = None
        self._block_zone = "main"
        self._block_depth = 0
        self._block_parts: list[str] = []
        self._in_code = False
        self._code_zone = "main"
        self._code_tier = "soft"
        self._code_parts: list[str] = []
        self._in_footer = False
        self._footer_parts: list[str] = []
        self._doc_h2_count = 0
        self._in_rec_depth = 0
        self._rec_parts: list[str] = []
        self._in_watch_sec = False
        self._in_watch_li = False
        self._watch_li_parts: list[str] = []

    def _current_zone(self) -> str:
        for _tag, z, _is_note in reversed(self._tag_stack):
            if z in ("appendix", "backmatter"):
                return z
        if self.deck and self._deck_appendix_started:
            return "appendix"
        return self._fallback_zone

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        tag = tag.lower()
        self.tags.add(tag)
        attr_map = {key.lower(): value or "" for key, value in attrs}
        classes = set(attr_map.get("class", "").split())
        if self._block_tag == "p" and tag in _P_CLOSING_STARTS:
            # </p> was omitted: the open paragraph ends here
            self._finish_block()
            if self._tag_stack and self._tag_stack[-1][0] == "p":
                self._tag_stack.pop()
        if tag == "head":
            self._in_head = True
        if tag == "style":
            self._in_style = True
        if tag == "script":
            self._in_script = True
        if tag == "title" and self._in_head:
            self._in_head_title = True
            self._head_title_parts = []
        if tag in ("main", "body") and attr_map.get("data-no-chart", "").strip():
            self.no_chart_reason = attr_map["data-no-chart"].strip()
        if tag == "section":
            if (
                self.deck
                and not self._in_slide_section
                and not (
                    classes & {"finding", "bottomline", "rec", "appendix", "backmatter"}
                )
            ):
                self._slide_index += 1
                self._in_slide_section = True
                self._current_slide_parts = []
                self._current_slide_appendix = self._deck_appendix_started or (
                    "appendix" in classes
                )
            if not self.deck and (self._in_rec_depth > 0 or "rec" in classes):
                self._in_rec_depth += 1
        zone_override = ""
        if "appendix" in classes:
            zone_override = "appendix"
        elif "backmatter" in classes:
            zone_override = "backmatter"
        elif "rec" in classes:
            zone_override = "rec"
        is_note = tag not in _VOID_TAGS and bool(
            classes & {"caveat", "note", "slide-note"}
        )
        started_capture = False
        if is_note and self._block_tag is None:
            self._start_capture(tag, "note_el", self._current_zone())
            started_capture = True
        self._tag_stack.append((tag, zone_override, is_note))
        cur_zone = self._current_zone()
        if tag == "svg":
            self._svg_depth += 1
            self._chart_svgs.append("data-marpit-svg" not in attr_map)
            self._chart_title_seen.append(False)
            if (
                self.deck
                and self._in_slide_section
                and "data-marpit-svg" not in attr_map
            ):
                self.chart_slides.add(self._slide_index)
        elif tag == "mjx-container" and any(self._chart_svgs):
            self.mjx_in_svg = True
        elif (
            tag == "text"
            and self._chart_svgs
            and self._chart_svgs[-1]
            and not self._chart_title_seen[-1]
            and not self._in_svg_text
        ):
            self._in_svg_text = True
            self._svg_text_parts = []
        if "data-marpit-pagination" in attr_map:
            self.has_marp_pagination = True
        if tag == "header":
            self.header_count += 1
        if tag == "footer":
            self._in_footer = True
            self._footer_parts = []
        if not self.deck and self._in_watch_sec and tag == "li":
            self._in_watch_li = True
            self._watch_li_parts = []
        if tag == "code":
            self._in_code = True
            self._code_zone = cur_zone
            self._code_parts = []
            if self._block_kind in ("h1", "h2", "bottomline") or self._in_head_title:
                self._code_tier = "strict" if cur_zone == "main" else "soft"
            elif (
                self.deck
                and cur_zone == "main"
                and not any(nf for _t, _z, nf in self._tag_stack)
                and not self._in_footer
            ):
                self._code_tier = "strict"
            elif cur_zone == "backmatter" or (self.deck and cur_zone == "appendix"):
                self._code_tier = "exempt"
            else:
                self._code_tier = "soft"
        if self._block_tag is None:
            kind: str | None = None
            if tag in ("h1", "h2", "h3"):
                kind = tag
            elif "bottomline" in classes:
                kind = "bottomline"
            elif tag == "figcaption" or bool(classes & {"cap", "tbl-title"}):
                kind = "caption"
            elif classes & {"lead", "subtitle", "subclaim", "clarifier"}:
                kind = "subclaim"
            if kind is not None and tag not in _VOID_TAGS:
                self._start_capture(tag, kind, cur_zone)
        elif tag == self._block_tag and not started_capture:
            self._block_depth += 1
        if tag == "div":
            self._divs.append("scroll" in classes)
        elif tag == "table":
            self._open_tables.append(
                {
                    "classes": classes,
                    "widest": 0,
                    "row": 0,
                    "scroll": any(self._divs),
                    "zone": cur_zone,
                    "in_rec": any(z == "rec" for _t, z, _n in self._tag_stack),
                    "collapsed": any(t == "details" for t, _z, _n in self._tag_stack),
                }
            )
        elif tag == "tr":
            if self._open_tables:
                self._close_row()
        elif tag in ("td", "th"):
            if self._open_tables:
                span = attr_map.get("colspan", "1")
                self._open_tables[-1]["row"] += int(span) if span.isdigit() else 1
        for attr in ("src", "srcset"):
            if attr in attr_map:
                self.asset_refs.append(attr_map[attr])
        if "href" in attr_map:
            (self.anchor_links if tag == "a" else self.asset_refs).append(
                attr_map["href"]
            )
        if "style" in attr_map:
            self.inline_styles.append(attr_map["style"])

    def _start_capture(self, tag: str, kind: str, zone: str) -> None:
        self._block_tag = tag
        self._block_kind = kind
        self._block_zone = zone
        self._block_depth = 1
        self._block_parts = []
        self._block_open_line = self.getpos()[0]

    def unclosed_capture(self) -> tuple[str, int] | None:
        """The (tag, line) of a block capture still open, or None."""
        if self._block_tag is None:
            return None
        return self._block_tag, self._block_open_line

    def _close_row(self) -> None:
        table = self._open_tables[-1]
        table["widest"] = max(table["widest"], table["row"])
        table["row"] = 0

    def _deck_label(self) -> str:
        return f"Slide {self._slide_index}" if self.deck else "Document"

    def _finish_block(self) -> None:
        """Close the open block capture and file its text."""
        text = " ".join(self._block_parts).strip()
        kind = self._block_kind
        zone = self._block_zone
        if text and kind is not None and kind != "note_el":
            if kind == "h2":
                self._doc_h2_count += 1
                if not self.deck:
                    self._in_watch_sec = text.lower().strip() == "watch items"
            # Fallback outline inference when section wrappers are omitted
            if kind in ("h2", "h3") and zone == "main":
                if _APPENDIX_HEADING_RE.match(text):
                    self._fallback_zone = "appendix"
                    zone = "appendix"
                elif _BACKMATTER_HEADING_RE.match(text):
                    self._fallback_zone = "backmatter"
                    zone = "backmatter"
            if self.deck and kind in ("h1", "h2") and _APPENDIX_HEADING_RE.match(text):
                self._deck_appendix_started = True
                self._current_slide_appendix = True
                zone = "appendix"
            if zone == "main":
                if kind == "h1":
                    self.h1_blocks.append((f"{self._deck_label()} h1", text))
                if kind in ("h1", "h2", "bottomline"):
                    self.strict_headline_blocks.append(
                        (f"{self._deck_label()} {kind}", text)
                    )
                    self.claim_blocks.append((f"{self._deck_label()} {kind}", text))
                elif kind in ("h3", "subclaim", "caption"):
                    self.soft_headline_texts.append(text)
                    self.claim_blocks.append((f"{self._deck_label()} {kind}", text))
            elif zone == "appendix" and not self.deck:
                self.appendix_texts.append(text)
        elif text and kind == "note_el" and zone == "main":
            # read back by --claims only; notes stay out of headline lint
            self.claim_blocks.append((f"{self._deck_label()} note", text))
        self._block_tag = None
        self._block_kind = None
        self._block_depth = 0
        self._block_parts = []

    def handle_endtag(self, tag: str) -> None:
        tag = tag.lower()
        if tag == "head":
            self._in_head = False
        if tag == "style":
            self._in_style = False
        if tag == "script":
            self._in_script = False
        if tag == "title" and self._in_head_title:
            ht = " ".join(self._head_title_parts).strip()
            self.head_titles.append(ht)
            if ht:
                self.strict_headline_blocks.append(("<head><title>", ht))
                self.claim_blocks.append(("<head><title>", ht))
            self._in_head_title = False
            self._head_title_parts = []
        if tag == "code" and self._in_code:
            code_txt = " ".join(self._code_parts).strip()
            if code_txt:
                self.code_items.append((self._code_tier, code_txt))
            self._in_code = False
            self._code_parts = []
        if tag == "text" and self._in_svg_text:
            title = " ".join(self._svg_text_parts).strip()
            self._in_svg_text = False
            self._svg_text_parts = []
            if title and self._chart_title_seen:
                self._chart_title_seen[-1] = True
                zone = self._current_zone()
                if zone == "main":
                    self.soft_headline_texts.append(title)
                    self.claim_blocks.append((f"{self._deck_label()} chart", title))
                elif zone == "appendix" and not self.deck:
                    self.appendix_texts.append(title)
        if tag == "svg" and self._chart_svgs:
            self._svg_depth = max(0, self._svg_depth - 1)
            self._chart_svgs.pop()
            if self._chart_title_seen:
                self._chart_title_seen.pop()
            self._in_svg_text = False
            self._svg_text_parts = []
        if tag == "footer" and self._in_footer:
            ft = " ".join(self._footer_parts).strip()
            self.footers.append(ft)
            self._in_footer = False
            self._footer_parts = []
        if self._block_tag == "p" and tag in _P_CLOSING_ENDS:
            # the container closed with its <p> still open (</p> omitted)
            self._finish_block()
        if tag == self._block_tag:
            self._block_depth -= 1
            if self._block_depth <= 0:
                self._finish_block()
        if tag == "li" and self._in_watch_li:
            li_txt = " ".join(self._watch_li_parts).strip()
            if li_txt:
                self.claim_blocks.append(("Document watch", li_txt))
            self._in_watch_li = False
            self._watch_li_parts = []
        if tag == "section":
            if not self.deck:
                self._in_watch_sec = False
                if self._in_rec_depth > 0:
                    self._in_rec_depth -= 1
                    if self._in_rec_depth == 0:
                        rec_txt = " ".join(self._rec_parts).strip()
                        if rec_txt:
                            self.claim_blocks.append(("Document rec", rec_txt))
                        self._rec_parts = []
            if self.deck and self._in_slide_section:
                slide_text = " ".join(self._current_slide_parts).strip()
                is_app = self._current_slide_appendix or bool(
                    _APPENDIX_HEADING_RE.match(slide_text)
                    or _BACKMATTER_HEADING_RE.match(slide_text)
                )
                if is_app:
                    self._deck_appendix_started = True
                elif slide_text:
                    self.strict_headline_blocks.append(
                        (f"Slide {self._slide_index}", slide_text)
                    )
                    self.claim_blocks.append((f"Slide {self._slide_index}", slide_text))
                self._in_slide_section = False
                self._current_slide_parts = []
        while self._tag_stack:
            popped, _z, _nf = self._tag_stack.pop()
            if popped == "div" and self._divs:
                self._divs.pop()
            if popped == tag:
                break
        if tag == "table" and self._open_tables:
            self._close_row()
            table = self._open_tables.pop()
            if table["collapsed"]:
                # a table inside <details> is closed by default: not a visible table
                self.collapsed_table_count += 1
            elif table["zone"] == "main" and not table["in_rec"]:
                self.main_content_table_count += 1
            elif table["zone"] == "appendix":
                self.appendix_table_count += 1
            if self.deck and self._in_slide_section:
                slide = self._slide_index
                self.slide_table_counts[slide] = (
                    self.slide_table_counts.get(slide, 0) + 1
                )
                if table["zone"] == "main" and slide not in self.main_table_slides:
                    self.main_table_slides.append(slide)
            self.tables.append(
                (table["widest"], table["classes"], table["scroll"], table["zone"])
            )

    def handle_data(self, data: str) -> None:
        if self._in_style:
            self.style_chunks.append(data)
            return
        if self._in_script:
            return  # JS internals are not reader-facing content
        cleaned = data.strip()
        if not cleaned:
            return
        self.text_parts.append(cleaned)
        zone = self._current_zone()
        if self._in_head_title:
            self._head_title_parts.append(cleaned)
        if not any(self._chart_svgs):
            self.non_svg_text_parts.append(cleaned)
        if self._in_code:
            self._code_parts.append(cleaned)
        if self._block_tag is not None:
            self._block_parts.append(cleaned)
        if self._in_svg_text:
            self._svg_text_parts.append(cleaned)
        if self._in_footer:
            self._footer_parts.append(cleaned)
        if self._in_rec_depth > 0:
            self._rec_parts.append(cleaned)
        if self._in_watch_li:
            self._watch_li_parts.append(cleaned)
        if (
            self._in_slide_section
            and not any(self._chart_svgs)
            and not any(nf for _t, _z, nf in self._tag_stack)
            and not self._in_footer
        ):
            self._current_slide_parts.append(cleaned)
        if zone != "backmatter":
            self.non_backmatter_texts.append(cleaned)
        if zone == "main" and self._block_tag is None and not any(self._chart_svgs):
            self.body_prose_texts.append(cleaned)
        if zone == "appendix" and not self.deck and self._block_tag is None:
            self.appendix_texts.append(cleaned)
        if (not self.deck and self._doc_h2_count < 2) or (
            self.deck and self._slide_index <= 3
        ):
            self.screen1_parts.append(cleaned)


def is_external(url: str) -> bool:
    return url.startswith(("http://", "https://", "//"))


def bad_ordinals(text: str) -> list[str]:
    """Ordinals whose suffix does not match the number: 22th, 1th, 13rd."""
    found = []
    for digits, suffix in ORDINAL.findall(text):
        number = int(digits)
        if 10 <= number % 100 <= 20:
            expected = "th"
        else:
            expected = {1: "st", 2: "nd", 3: "rd"}.get(number % 10, "th")
        if suffix != expected and f"{digits}{suffix}" not in found:
            found.append(f"{digits}{suffix}")
    return found


def table_warnings(
    tables: list[tuple[int, set[str], bool, str]], *, deck: bool = False
) -> list[str]:
    """Tables with more columns than the slide or text column holds."""
    out = []
    for columns, classes, in_scroll, zone in tables:
        if deck:
            limit = 13 if zone == "appendix" else WIDE_TABLE
            if columns >= limit:
                where = "an Appendix slide" if zone == "appendix" else "a main slide"
                out.append(
                    f"table on {where} has {columns} columns (deck limit <= {limit - 1})"
                )
            continue
        if in_scroll:
            continue
        if "tight" in classes:
            if columns >= WIDE_TIGHT_TABLE:
                out.append(
                    f"a table.tight has {columns} columns — wrap it in "
                    '<div class="scroll">, split it, or turn it on its side (.across)'
                )
        elif columns >= WIDE_TABLE:
            out.append(
                f"a table has {columns} columns at the default size — use the "
                "template's .tight or .across class, or split it, and look at it "
                "in preview_brief.py output"
            )
    return out


def deck_table_slide_checks(
    slide_table_counts: dict[int, int],
    main_table_slides: list[int],
    chart_slides: set[int],
) -> tuple[list[str], list[str]]:
    """A slide of tables is a bad slide: warn on stacked tables, note table slides."""
    warnings = []
    notes = []
    for slide, count in sorted(slide_table_counts.items()):
        if count > 1:
            warnings.append(
                f"Slide {slide} holds {count} tables — a slide of tables is a bad "
                "slide; keep at most one table on a slide and show the rest as a "
                "chart or in sentences"
            )
    if main_table_slides:
        listed = ", ".join(f"Slide {slide}" for slide in main_table_slides)
        notes.append(
            f"main slides with a table: {listed} — confirm each is table-shaped "
            "(rows of one kind, one measure per column, exact values the audience "
            "needs), not a grab bag of mixed figures"
        )
    both = [slide for slide in main_table_slides if slide in chart_slides]
    if both:
        listed = ", ".join(f"Slide {slide}" for slide in both)
        notes.append(
            f"main slides with both a chart and a table: {listed} — never a chart "
            "and a table of its values on the same slide"
        )
    return warnings, notes


_SvgLabel = namedtuple("_SvgLabel", "s fs anchor ax ay x0 x1 y0 y1")


def _single_float(raw: str | None) -> float | None:
    if raw is None:
        return None
    val = raw.strip()
    if not val or any(ch.isspace() or ch == "," for ch in val):
        return None
    try:
        num = float(val)
    except ValueError:
        return None
    return num if math.isfinite(num) else None


def _parse_font_size(el: ET.Element) -> float:
    for raw in (
        el.attrib.get("font-size", ""),
        (
            m.group(1)
            if (
                m := re.search(
                    r"font-size:\s*([\d.]+)", el.attrib.get("style", ""), re.I
                )
            )
            else ""
        ),
    ):
        if raw:
            m = re.match(r"^\s*([\d.]+)(?:px)?\s*$", raw, re.I)
            if m:
                val = float(m.group(1))
                if math.isfinite(val) and val > 0:
                    return val
    return 11.0


def _collect_svg_labels(
    el: ET.Element, tx: float, ty: float, skip_geom: bool, out: list[_SvgLabel]
) -> None:
    tattr = el.attrib.get("transform", "")
    if tattr:
        if SKIP_TRANSFORM_RE.search(tattr):
            skip_geom = True
        for m in TRANSLATE_RE.finditer(tattr):
            parts = [p for p in re.split(r"[\s,]+", m.group(1).strip()) if p]
            if parts:
                try:
                    dx = float(parts[0])
                    dy = float(parts[1]) if len(parts) > 1 else 0.0
                except ValueError:
                    continue
                if math.isfinite(dx) and math.isfinite(dy):
                    tx += dx
                    ty += dy

    tag = el.tag.split("}", 1)[-1].lower()
    if tag == "text" and not skip_geom:
        x = _single_float(el.attrib.get("x"))
        y = _single_float(el.attrib.get("y"))
        s = "".join(el.itertext()).strip()
        if x is not None and y is not None and s:
            fs = _parse_font_size(el)
            w = len(s) * fs * 0.52
            anchor = el.attrib.get("text-anchor", "start").strip()
            ax, ay = tx + x, ty + y
            if anchor == "end":
                x0, x1 = ax - w, ax
            elif anchor == "middle":
                x0, x1 = ax - w / 2, ax + w / 2
            else:
                x0, x1 = ax, ax + w
            y0, y1 = ay - fs * 0.85, ay + fs * 0.20
            out.append(_SvgLabel(s, fs, anchor, ax, ay, x0, x1, y0, y1))

    for child in el:
        _collect_svg_labels(child, tx, ty, skip_geom, out)


def extract_chart_svgs(text: str) -> list[str]:
    """Return innermost non-Marpit <svg> blocks, ignoring <script>/<style> and MathJax blocks. A chart that nests another <svg> is linted on its inner block only."""
    stripped = SCRIPT_OR_STYLE_RE.sub("", text)
    stripped = MJX_BLOCK_RE.sub("", stripped)
    return CHART_SVG_BLOCK_RE.findall(stripped)


def svg_warnings(text: str, chart_svgs: list[str] | None = None) -> list[str]:
    """Browser-free static geometry lint on inline <svg> charts."""
    warnings: list[str] = []
    blocks = extract_chart_svgs(text) if chart_svgs is None else chart_svgs
    for svg_src in blocks:
        try:
            root = ET.fromstring(svg_src)
        except ET.ParseError:
            warnings.append("malformed inline <svg> XML")
            continue
        vb_raw = root.attrib.get("viewBox") or root.attrib.get("viewbox")
        if not vb_raw:
            continue
        parts = [p for p in re.split(r"[\s,]+", vb_raw.strip()) if p]
        if len(parts) != 4:
            continue
        try:
            minx, miny, vw, vh = (float(p) for p in parts)
        except ValueError:
            continue
        if not (
            all(math.isfinite(v) for v in (minx, miny, vw, vh)) and vw > 0 and vh > 0
        ):
            continue

        labels: list[_SvgLabel] = []
        _collect_svg_labels(root, 0.0, 0.0, False, labels)

        for lbl in labels:
            if (
                lbl.x0 < minx - 8
                or lbl.x1 > minx + vw + 12
                or lbl.y0 < miny - 8
                or lbl.y1 > miny + vh + 8
            ):
                warnings.append(f"inline SVG text may clip viewBox: {lbl.s[:40]!r}")

        for i in range(len(labels)):
            a = labels[i]
            for j in range(i + 1, len(labels)):
                b = labels[j]
                if (
                    min(a.x1, b.x1) - max(a.x0, b.x0) > 8
                    and min(a.y1, b.y1) - max(a.y0, b.y0) > min(a.fs, b.fs) * 0.55
                ):
                    warnings.append(
                        f"inline SVG labels may overlap: {a.s[:30]!r} and {b.s[:30]!r}"
                    )

        groups: dict[tuple, list[_SvgLabel]] = {}
        for lbl in labels:
            if lbl.anchor in ("end", "start"):
                key: tuple = ("v", lbl.anchor, round(lbl.ax, 1))
            elif lbl.anchor == "middle":
                key = ("h", round(lbl.ay, 1))
            else:
                continue
            groups.setdefault(key, []).append(lbl)
        h_ays = sorted(k[1] for k in groups if k[0] == "h")
        for key, group in groups.items():
            if len(group) < 3:
                continue
            if key[0] == "h":
                if len(h_ays) == 2 and key[1] != max(h_ays):
                    continue
                if len(h_ays) >= 3 and all(
                    _CELL_LABEL_RE.match(lbl.s) for lbl in group
                ):
                    continue
                ordered = sorted(group, key=lambda lbl: lbl.ax)
            else:
                ordered = sorted(group, key=lambda lbl: lbl.ay)
            for prev, cur in zip(ordered, ordered[1:]):
                if cur.s == prev.s:
                    warnings.append(
                        f"inline SVG has repeated axis tick label {cur.s!r}"
                    )

    return list(dict.fromkeys(warnings))


def _latest_steer_date_and_line(prompt_raw: str, log_raw: str) -> tuple[str, int]:
    """Return (latest ISO-like date/timestamp from prompt/log steers, log steer line)."""
    best_ts = ""
    for text in (prompt_raw, log_raw):
        for line in text.splitlines():
            low = line.lower()
            is_steer = bool(
                re.match(r"^(?:#+\s*)?(?:user\s+)?(?:follow[- ]?up|steer)\b", low)
                or re.match(
                    r"^#+\s*\d{4}-\d{2}-\d{2}\S*\s*[—–-]\s*(?:steer|follow)", low
                )
                or re.search(r"\*\*user steer|\bsteer applied\b", low)
            )
            if not is_steer:
                continue
            m = re.search(r"(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)", line)
            if m and m.group(1) > best_ts:
                best_ts = m.group(1)
    steer_line = 0
    for idx, line in enumerate(log_raw.splitlines(), 1):
        low = line.lower()
        if re.match(r"^#+\s*.*steer", low) or re.search(
            r"\*\*user steer|\*\*steer|\bsteer applied\b", low
        ):
            steer_line = idx
    return best_ts, steer_line


def _latest_review_date_and_line(log_raw: str) -> tuple[str, int]:
    best_ts = ""
    rev_line = 0
    for idx, line in enumerate(log_raw.splitlines(), 1):
        if ACTIVE_REVIEW_LOG_RE.search(line):
            rev_line = idx
            m = re.search(r"(\d{4}-\d{2}-\d{2}(?:[T ]\d{2}:\d{2}(?::\d{2})?Z?)?)", line)
            if m and m.group(1) > best_ts:
                best_ts = m.group(1)
    return best_ts, rev_line


def _norm_ts(ts: str) -> str:
    """Normalize ISO-like timestamp for chronological string comparison."""
    s = ts.strip().rstrip("Z").replace(" ", "T")
    if len(s) == 16:  # YYYY-MM-DDTHH:MM
        s += ":00"
    return s


def _ts_after(ts_a: str, ts_b: str) -> bool:
    """Return True if timestamp ts_a is strictly later than ts_b."""
    na, nb = _norm_ts(ts_a), _norm_ts(ts_b)
    if len(na) > 10 and len(nb) > 10:
        return na > nb
    return na[:10] > nb[:10]


def _unclosed_findings(findings_raw: str) -> list[str]:
    """Return [blocker]/[major] headers lacking a Disposition."""
    unclosed: list[str] = []
    pass_findings: list[list] = []
    in_disp_section = False
    disp_level = 0
    disp_item_closed = False

    def _flush_pass() -> None:
        for hdr, closed in pass_findings:
            if not closed:
                unclosed.append(hdr)
        pass_findings.clear()

    def _close_earliest() -> None:
        for entry in pass_findings:
            if not entry[1]:
                entry[1] = True
                return

    for line in findings_raw.splitlines():
        if FINDINGS_REVIEWED_RE.match(line) or FINDINGS_DELIVERY_RE.match(line):
            _flush_pass()
            in_disp_section = False
            disp_item_closed = False
            continue

        if DISPOSITIONS_SECTION_RE.match(line):
            in_disp_section = True
            hm = HEADING_HASHES_RE.match(line)
            disp_level = len(hm.group(1)) if hm else 2
            disp_item_closed = False
            continue

        hm = HEADING_HASHES_RE.match(line)
        if in_disp_section and hm and len(hm.group(1)) <= disp_level:
            in_disp_section = False
            disp_item_closed = False

        if in_disp_section:
            if not line.strip():
                continue
            indent = len(line) - len(line.lstrip())
            if (DISPOSITION_ITEM_RE.match(line) and indent <= 1) or hm:
                _close_earliest()
                disp_item_closed = True
            elif DISPOSITION_LINE_RE.match(line):
                if not disp_item_closed:
                    _close_earliest()
                    disp_item_closed = True
            continue

        if FINDING_HEADER_RE.match(line):
            closed = bool(INLINE_DISPOSITION_RE.search(line))
            pass_findings.append([line.strip(), closed])
        elif (
            pass_findings
            and not pass_findings[-1][1]
            and DISPOSITION_LINE_RE.match(line)
        ):
            pass_findings[-1][1] = True

    _flush_pass()
    return unclosed


def _ts_epoch(ts: str) -> float | None:
    """Epoch seconds of a UTC stamp that has a time part; None for a bare date."""
    m = re.match(r"(\d{4}-\d{2}-\d{2})[T ](\d{2}:\d{2})(?::(\d{2}))?", ts)
    if not m:
        return None
    try:
        moment = datetime.strptime(
            f"{m.group(1)}T{m.group(2)}:{m.group(3) or '00'}", "%Y-%m-%dT%H:%M:%S"
        )
    except ValueError:
        return None
    return moment.replace(tzinfo=timezone.utc).timestamp()


def _late_result_files(folder: Path, reviewed_ts: str) -> list[str]:
    """Result files written more than a minute after the last Stage 1 review."""
    reviewed = _ts_epoch(reviewed_ts)
    scratch = folder / "scratch"
    if reviewed is None or not scratch.is_dir():
        return []
    return [
        str(path.relative_to(scratch))
        for path in _result_files(scratch)
        if "chart" not in path.name.lower() and path.stat().st_mtime > reviewed + 60
    ]


def _check_review(
    folder: Path,
    logged: str,
    screen1_text: str,
) -> tuple[list[str], list[str]]:
    warns: list[str] = []
    notes: list[str] = []

    map_file = folder / "map.md"
    map_ts = ""
    if map_file.is_file():
        map_raw = map_file.read_text(encoding="utf-8", errors="replace")
        if not map_raw.strip():
            warns.append("map.md is empty — populate the problem map before packaging")
        else:
            cleaned_lines = [
                re.sub(r"`[^`\n]*`", "", line)
                for line in map_raw.splitlines()
                if not line.lstrip().startswith("#")
            ]
            if OPEN_MAP_ITEM_RE.search("\n".join(cleaned_lines)):
                warns.append(
                    "map.md still has open [?] item(s) — settle to [+], [x], or [~] before shipping"
                )
            map_ts = max(MAP_UPDATED_RE.findall(map_raw), default="")
            if not map_ts:
                warns.append("map.md is missing 'Updated: YYYY-MM-DDTHH:MM:SSZ' header")

    has_fallback = bool(REVIEW_FALLBACK_RE.search(screen1_text))
    if has_fallback:
        notes.append(
            "deliverable declares 'Independent review not completed' on screen 1"
        )
    findings_file = folder / "scratch" / "review" / "findings.md"
    findings_raw = (
        findings_file.read_text(encoding="utf-8", errors="replace")
        if findings_file.is_file()
        else ""
    )
    if not findings_raw.strip() and not has_fallback:
        warns.append(
            f"missing or empty {findings_file.relative_to(folder)} — run independent review "
            "(or state 'Independent review not completed' on screen 1)"
        )

    rev_ts = max(FINDINGS_REVIEWED_RE.findall(findings_raw), default="")
    deliv_ts = max(FINDINGS_DELIVERY_RE.findall(findings_raw), default="")
    late = _late_result_files(folder, rev_ts) if rev_ts else []
    if late:
        more = f" and {len(late) - 4} more" if len(late) > 4 else ""
        notes.append(
            f"{len(late)} result file(s) were written after the last Stage 1 review "
            f"(Reviewed: {rev_ts}): " + ", ".join(late[:4]) + more + " — a number "
            "first computed during packaging skips the analytical review; if it "
            "bears on the call or a trigger, run a Stage 1 delta pass"
        )
    if findings_raw.strip() and not has_fallback:
        if not rev_ts:
            warns.append(
                "scratch/review/findings.md has no 'Reviewed: YYYY-MM-DDTHH:MM:SSZ' "
                "header from the pre-HTML Map Challenger"
            )
        if not deliv_ts:
            warns.append(
                "scratch/review/findings.md has no 'Delivery-Audit: YYYY-MM-DDTHH:MM:SSZ' "
                "header from the post-HTML Delivery Audit"
            )
    if findings_raw.strip():
        unclosed = _unclosed_findings(findings_raw)
        if unclosed:
            warns.append(
                "scratch/review/findings.md has unclosed [blocker]/[major] finding(s) — "
                "resolve and record Disposition: "
                + "; ".join(f[:50] for f in unclosed[:2])
            )

    prompt_file = folder / "prompt.md"
    prompt_raw = (
        prompt_file.read_text(encoding="utf-8", errors="replace")
        if prompt_file.is_file()
        else ""
    )
    steer_ts, steer_line = _latest_steer_date_and_line(prompt_raw, logged)
    _log_rev_ts, rev_line = _latest_review_date_and_line(logged)
    if steer_ts and map_ts and _ts_after(steer_ts, map_ts):
        warns.append(
            "run has a steer after map.md 'Updated:' timestamp — update map.md before editing brief.html"
        )
    if not has_fallback and findings_raw.strip():
        if rev_ts and deliv_ts and _ts_after(rev_ts, deliv_ts):
            warns.append(
                "Delivery-Audit predates latest Reviewed: pass — re-run Stage 2 Delivery Audit"
            )
        if map_ts and deliv_ts and _ts_after(map_ts, deliv_ts):
            warns.append(
                "Delivery-Audit predates latest map.md update — run Delivery Audit on the rebuilt brief"
            )
        if steer_ts or steer_line:
            stale_deliv = False
            if steer_ts and deliv_ts:
                stale_deliv = _ts_after(steer_ts, deliv_ts)
            elif not steer_ts and steer_line and rev_line:
                stale_deliv = steer_line > rev_line
            elif steer_ts and not deliv_ts:
                stale_deliv = True
            if stale_deliv:
                warns.append(
                    "run has a steer after the latest Delivery-Audit — re-run post-HTML Delivery Audit on post-steer changes"
                )
    return warns, notes


def _unlogged_scripts(scratch_dir: Path, logged: str) -> list[str]:
    """Scripts under scratch/ whose file name the run log never mentions."""
    missing: list[str] = []
    for path in sorted(scratch_dir.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in (".py", ".sql"):
            continue
        rel = path.relative_to(scratch_dir)
        if "review" in rel.parts or "__pycache__" in rel.parts:
            continue
        # the whole file name, not a fragment of a longer one
        if not re.search(rf"(?<![\w.-]){re.escape(path.name)}(?![\w-])", logged):
            missing.append(str(rel))
    return missing


def _stale_preview_note(deliverable: Path, scratch_dir: Path) -> str:
    """A note when this deliverable's own preview images predate it."""
    named = re.compile(rf"{re.escape(deliverable.stem)}[-.]\d")
    tiles = [
        tile
        for preview_dir in scratch_dir.glob("preview*")
        if preview_dir.is_dir()
        for tile in preview_dir.glob("*.png")
        if named.match(tile.name)
    ]
    if not tiles or not deliverable.is_file():
        return ""
    lag = deliverable.stat().st_mtime - max(t.stat().st_mtime for t in tiles)
    if lag <= 1.0:
        return ""
    return (
        f"preview images for {deliverable.name} are {lag:.0f}s older than it — "
        "re-render and look again before shipping"
    )


def run_folder_checks(
    brief: Path,
    *,
    screen1_text: str = "",
) -> tuple[list[str], list[str], list[str]]:
    """Checks that apply only when the deliverable sits at the root of a run folder."""
    resolved = brief.resolve()
    folder = resolved.parent
    log = folder / "run_log.md"
    if not (log.exists() or (folder / "prompt.md").exists()) or _in_child_subrun(
        folder
    ):
        return [], [], []
    folder_errors: list[str] = []
    folder_warnings: list[str] = []
    folder_notes: list[str] = []
    missing = [name for name in MAP_RUN_REQUIRED if not (folder / name).exists()]
    if missing:
        folder_warnings.append("run folder has no " + ", ".join(missing) + " yet")
    logged = log.read_text(encoding="utf-8", errors="replace") if log.exists() else ""
    r_warns, r_notes = _check_review(folder, logged, screen1_text)
    folder_warnings.extend(r_warns)
    folder_notes.extend(r_notes)

    scratch_dir = folder / "scratch"
    if scratch_dir.is_dir():
        unlogged = _unlogged_scripts(scratch_dir, logged) if log.exists() else []
        if unlogged:
            more = f" and {len(unlogged) - 6} more" if len(unlogged) > 6 else ""
            folder_warnings.append(
                "run_log.md never names these scratch/ scripts — add one step entry "
                "each (script -> output, and what it established): "
                + ", ".join(unlogged[:6])
                + more
            )
        stale_preview = _stale_preview_note(resolved, scratch_dir)
        if stale_preview:
            folder_notes.append(stale_preview)

    nested_names: set[str] = set()
    for entry in sorted(folder.iterdir(), key=lambda p: p.name):
        if (
            entry.is_dir()
            and entry.name not in RUN_ROOT
            and not entry.name.startswith(".")
            and any((entry / marker).exists() for marker in NESTED_RUN_MARKERS)
        ):
            nested_names.add(entry.name)
            folder_errors.append(
                f"run root contains nested run or repo directory '{entry.name}/' "
                "— remove it or move working files into scratch/"
            )
    stray = sorted(
        entry.name + ("/" if entry.is_dir() else "")
        for entry in folder.iterdir()
        if entry.name not in RUN_ROOT
        and entry.name not in nested_names
        and not entry.name.startswith(".")
        and entry.name not in logged
    )
    if stray:
        folder_warnings.append(
            "run root holds files the run log never mentions (working files belong "
            "in scratch/; name extra deliverables in run_log.md): " + ", ".join(stray)
        )
    return folder_errors, folder_warnings, folder_notes


ScratchPool = namedtuple(
    "ScratchPool", "values files_read files_skipped keyed_values keyed_labels"
)
_SCRATCH_NUM_RE = re.compile(
    r"(?<![A-Za-z0-9_])[-+]?(?:\d{1,3}(?:,\d{3})+|\d+)(?:\.\d+)?"
)


def _json_number_leaves(doc: object) -> list[tuple[float, str]]:
    """Every numeric leaf of a parsed JSON document, with its dotted key path."""
    leaves: list[tuple[float, str]] = []
    stack: list[tuple[object, str]] = [(doc, "")]
    while stack:
        node, where = stack.pop()
        if isinstance(node, dict):
            for key, child in node.items():
                stack.append((child, f"{where}.{key}" if where else str(key)))
        elif isinstance(node, list):
            for index, child in enumerate(node):
                stack.append((child, f"{where}[{index}]"))
        elif isinstance(node, (int, float)) and not isinstance(node, bool):
            try:
                value = float(node)
            except OverflowError:
                continue
            if math.isfinite(value):
                leaves.append((value, where))
    return leaves


_RESULT_SUFFIXES = (".json", ".csv", ".tsv", ".txt", ".out")


def _result_files(scratch: Path) -> list[Path]:
    """Files under scratch/ that hold results, in name order."""
    found: list[Path] = []
    for path in sorted(scratch.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in _RESULT_SUFFIXES:
            continue
        rel = path.relative_to(scratch)
        name = path.name.lower()
        # not results: reviewer notes, input copies, chart specs, saved --claims output
        if (
            "review" in rel.parts
            or rel.parts[0] == "data"
            or "chart_specs" in name
            or "claims" in name
        ):
            continue
        found.append(path)
    return found


def _scratch_pool(folder: Path) -> ScratchPool:
    """Numbers in scratch/ result files: all of them, and those under a JSON key.

    values is sorted and distinct. keyed_values (sorted) and keyed_labels run in
    parallel, one entry per numeric JSON leaf, labelled "file:key.path".
    """
    scratch = folder / "scratch"
    if not scratch.is_dir():
        return ScratchPool([], [], [], [], [])
    values: list[float] = []
    keyed: list[tuple[float, str]] = []
    files_read: list[str] = []
    files_skipped: list[str] = []
    for path in _result_files(scratch):
        rel = path.relative_to(scratch)
        if path.stat().st_size > SCRATCH_FILE_BYTES_CAP:
            files_skipped.append(str(rel))
            continue
        files_read.append(str(rel))
        raw = path.read_text(encoding="utf-8", errors="replace")
        for m in _SCRATCH_NUM_RE.finditer(raw):
            try:
                v = float(m.group(0).replace(",", ""))
            except ValueError:
                continue
            if math.isfinite(v):
                values.append(v)
        if path.suffix.lower() == ".json":
            try:
                doc = json.loads(raw)
            except ValueError:
                continue
            for value, where in _json_number_leaves(doc):
                values.append(value)
                keyed.append((value, f"{rel}:{where}" if where else str(rel)))
    keyed.sort()
    return ScratchPool(
        sorted(set(values)),
        files_read,
        files_skipped,
        [value for value, _label in keyed],
        [label for _value, label in keyed],
    )


def _skip_claim_number(
    token: str, context: str, start: int, end: int, unit: str = ""
) -> bool:
    before = context[max(0, start - 16) : start]
    after = context[end : end + 16]
    if re.search(r"\b(?:19|20)\d{2}$", token):
        return True
    if re.search(r"(?:19|20)\d{2}-$", before) or re.match(r"^-\d{2}-\d{2}\b", after):
        return True
    if re.search(
        r"\b(?:Day|Week|Month|Quarter|Tier|Step|Part|Q)\s*[-#]?\s*$", before, re.I
    ):
        return True
    if re.match(r"^\s*-\s*(?:day|week|month|year|hour|hr)s?\b", after, re.I):
        return True
    if re.match(
        r"^\s*(?:CI|confidence|range|interval|band)\b", after, re.I
    ) and token.rstrip("%") in (
        "90",
        "95",
        "99",
    ):
        return True
    if ORDINAL.match(context[start : end + 3]):
        return True
    stripped = token.strip()
    if (
        not unit
        and "." not in stripped
        and not any(sym in stripped for sym in ("$", "€", "£"))
    ):
        digits = re.sub(r"\D", "", stripped)
        if len(digits) <= 2:
            return True
    return False


def _pool_has(
    sorted_vals: list[float], d: float, tol: float, scales: tuple[float, ...]
) -> bool:
    """True if some pool value, at one of the scales, is within tol of d."""
    for s in scales:
        lo, hi = (d - tol) / s, (d + tol) / s
        # start one below the window and stop one above it, so rounding at either
        # edge cannot hide a value the exact test would accept
        i = max(0, bisect.bisect_left(sorted_vals, lo) - 1)
        while i < len(sorted_vals):
            v = sorted_vals[i]
            if abs(v * s - d) <= tol:
                return True
            if v > hi:
                break
            i += 1
    return False


def _parse_display(
    display: str, unit: str
) -> tuple[float, float, tuple[float, ...], int] | None:
    """(value, tolerance, scales, significant digits) of a displayed number."""
    cleaned = re.sub(r"[\s,$€£]", "", display.replace("−", "-"))
    try:
        d = float(cleaned)
    except ValueError:
        return None
    if "." in cleaned:
        k = len(cleaned.split(".", 1)[1])
    else:
        k = 0
    scales = (
        (1e-3, 1.0)
        if unit in ("K", "k")
        else (1e-6, 1.0)
        if unit == "M"
        else (1e-9, 1.0)
        if unit == "B"
        else _SCRATCH_SCALES
    )
    tol = 0.51 * (10.0 ** (-k))
    sig_digits = len(cleaned.lstrip("-0").replace(".", ""))
    return d, tol, scales, sig_digits


def _match_scratch_number(display: str, unit: str, scratch_vals: list[float]) -> str:
    """Match one displayed number against the sorted scratch pool."""
    if not scratch_vals:
        return "no scratch files"
    parsed = _parse_display(display, unit)
    if parsed is None:
        return "unparsed"
    d, tol, scales, sig_digits = parsed
    if _pool_has(scratch_vals, d, tol, scales):
        return "weak match (<3 sig figs)" if sig_digits < 3 else "matched scratch"
    if d != 0 and _pool_has(scratch_vals, -d, tol, scales):
        return "magnitude match (check sign)"
    return "unmatched/derived — check instrument"


def _keyed_source(
    display: str, unit: str, status: str, pool: ScratchPool
) -> tuple[str, int]:
    """The closest JSON key behind a matched number, and how many keys match it."""
    parsed = _parse_display(display, unit)
    if parsed is None or not pool.keyed_values:
        return "", 0
    d, tol, scales, _sig_digits = parsed
    if status.startswith("magnitude"):
        d = -d
    vals = pool.keyed_values
    best: tuple[float, str] | None = None
    total = 0
    for s in scales:
        # widen the window by one each side, then trim with the exact test
        lo_i = max(0, bisect.bisect_left(vals, (d - tol) / s) - 1)
        hi_i = min(len(vals), bisect.bisect_right(vals, (d + tol) / s) + 1)
        while lo_i < hi_i and abs(vals[lo_i] * s - d) > tol:
            lo_i += 1
        while hi_i > lo_i and abs(vals[hi_i - 1] * s - d) > tol:
            hi_i -= 1
        if hi_i <= lo_i:
            continue
        total += hi_i - lo_i
        nearest = bisect.bisect_left(vals, d / s, lo_i, hi_i)
        for index in (nearest - 1, nearest):
            if lo_i <= index < hi_i:
                # several keys can hold the same value: name the first of them
                first = bisect.bisect_left(vals, vals[index], lo_i, hi_i)
                candidate = (abs(vals[index] * s - d), pool.keyed_labels[first])
                if best is None or candidate < best:
                    best = candidate
    return (best[1] if best else ""), total


def print_claims(brief: Path, *, deck: bool = False) -> int:
    """Print every headline-layer numeral and strong quantifier/superlative."""
    if not brief.exists():
        print(f"error: brief does not exist: {brief}", file=sys.stderr)
        return 1
    raw_text = brief.read_text(encoding="utf-8")
    if not deck and MARP_DECK_RE.search(raw_text):
        deck = True
    parser_state = BriefParser(deck=deck)
    parser_state.feed(raw_text)
    parser_state.close()
    pool = _scratch_pool(brief.resolve().parent)
    listed = checked = skipped = 0
    with_key = without_key = unmatched = 0
    for label, text in parser_state.claim_blocks:
        nums: list[str] = []
        for m in CLAIMS_NUM_RE.finditer(text):
            raw_num, unit = m.group(1), m.group(2) or ""
            if _skip_claim_number(raw_num, text, m.start(), m.end(), unit=unit):
                skipped += 1
                continue
            status = _match_scratch_number(raw_num, unit, pool.values)
            entry = f"{m.group(0).strip()} [{status}]"
            if status.startswith(("matched", "weak", "magnitude")):
                where, count = _keyed_source(raw_num, unit, status, pool)
                if where:
                    with_key += 1
                    more = f" (+{count - 1} more)" if count > 1 else ""
                    entry += f" ← {where}{more}"
                else:
                    without_key += 1
                    entry += " ← no JSON key"
            elif status.startswith("unmatched"):
                unmatched += 1
            nums.append(entry)
        checked += len(nums)
        quants = sorted(
            {m.group(0) for m in CLAIMS_QUANT_RE.finditer(text)}, key=str.lower
        )
        if nums or quants:
            listed += 1
            print(f"[{label}] {text[:120]}")
            if nums:
                print("  numbers: " + "; ".join(nums))
            if quants:
                print("  quantifiers: " + ", ".join(quants))
    print(
        f"coverage: {len(parser_state.claim_blocks)} claim blocks read, {listed} "
        f"listed above; {checked} numbers checked, {skipped} skipped as dates, "
        "labels or short counts"
    )
    print(
        f"sources: {with_key} numbers matched a JSON key, {without_key} matched no "
        f"JSON key, {unmatched} unmatched"
    )
    files_line = f"scratch files: {len(pool.files_read)} read"
    if pool.files_skipped:
        files_line += f", {len(pool.files_skipped)} skipped as too large: " + ", ".join(
            pool.files_skipped
        )
    print(files_line)
    stuck = parser_state.unclosed_capture()
    if stuck:
        print(
            f"error: parser lost its place inside <{stuck[0]}> opened at line "
            f"{stuck[1]} — claims after it are missing from this list; close that "
            "element",
            file=sys.stderr,
        )
        return 1
    return 0


def _collect_jargon_hits(text: str, full_prompt: str) -> list[str]:
    hits: set[str] = set()
    for pat in (SQL_IDENT_RE, ESTIMATOR_JARGON_RE, HC_CONTEXT_RE):
        for m in pat.finditer(text):
            tok = m.group(0)
            if tok.lower() not in full_prompt:
                hits.add(tok)
    return sorted(hits)


VerifyResult = namedtuple("VerifyResult", "errors warnings notes svg_count")


def verify(brief: Path, *, deck: bool = False) -> VerifyResult:
    """Run all static checks on a brief file and return findings plus chart count."""
    errors: list[str] = []
    warnings: list[str] = []
    notes: list[str] = []
    svg_count = 0

    if not brief.exists():
        errors.append(f"brief does not exist: {brief}")
    elif brief.stat().st_size == 0:
        errors.append(f"brief is empty: {brief}")

    text = brief.read_text(encoding="utf-8") if brief.exists() else ""

    if text:
        if not deck and MARP_DECK_RE.search(text):
            deck = True
            notes.append("auto-detected Marp slide deck")
        markers = template_markers()
        comments = COMMENT.findall(text)
        leftover = sorted({_norm(m) for m in comments} & markers)
        if leftover:
            shown = "; ".join(
                f"<!-- {m[:60]}{'…' if len(m) > 60 else ''} -->" for m in leftover[:4]
            )
            errors.append(
                f"{len(leftover)} unfilled template marker(s) left in the brief: {shown}"
            )

        parser_state = BriefParser(deck=deck)
        parser_state.feed(text)
        parser_state.close()
        stuck = parser_state.unclosed_capture()
        if stuck:
            errors.append(
                f"parser lost its place inside <{stuck[0]}> opened at line "
                f"{stuck[1]} — headings and claims after it were not checked; "
                "close that element"
            )
        plain_text = " ".join(parser_state.text_parts)
        non_svg_text = " ".join(parser_state.non_svg_text_parts)
        # reader-facing text and comments only — style/script internals (e.g. a
        # ::placeholder CSS rule, Marp's runtime JS) are not shipped placeholders
        if PLACEHOLDERS.search(plain_text) or any(
            PLACEHOLDERS.search(c) for c in comments
        ):
            errors.append("brief contains placeholder-like text")
        if "html" not in parser_state.tags or "body" not in parser_state.tags:
            errors.append("brief is missing html/body structure")
        if "script" in parser_state.tags and not deck:
            errors.append(
                "brief contains <script> — a document brief is static HTML, "
                "no JS (pass --deck only for the Marp deck variant)"
            )

        external_assets = [u for u in parser_state.asset_refs if is_external(u)]
        if external_assets:
            errors.append(
                "brief loads external assets (must be self-contained): "
                + ", ".join(external_assets[:5])
            )
        css = "\n".join(parser_state.style_chunks)
        inline_css = "\n".join(parser_state.inline_styles)
        if CSS_EXTERNAL.search(css) or CSS_EXTERNAL.search(inline_css):
            errors.append(
                "brief CSS pulls external resources (url(http…)/url(//…)/@import) "
                "— inline fonts/images as data: URIs or drop them"
            )

        if parser_state.mjx_in_svg:
            errors.append(
                "brief has <mjx-container> inside <svg> — Marp MathJax corrupted "
                "inline SVG (set math: false in frontmatter or wrap single-line <svg> in a <div>)"
            )

        external_links = [u for u in parser_state.anchor_links if is_external(u)]
        if external_links:
            notes.append(
                "brief has external <a> links (fine for citations, verify intended): "
                + ", ".join(external_links[:5])
            )
        if not ({"h1", "h2"} & parser_state.tags):
            warnings.append("brief has no h1/h2 heading")
        if parser_state.head_titles:
            head_title = parser_state.head_titles[0].strip()
            if (
                not head_title
                or head_title.lower() == "brief"
                or head_title[0] in "-–—"
            ):
                warnings.append(
                    f"<head><title> is missing or incomplete ({head_title!r})"
                )
        elif not deck and "head" in parser_state.tags:
            warnings.append("<head> is missing <title>")
        if len(plain_text) < 300:
            warnings.append(f"brief text is short ({len(plain_text)} characters)")
        chart_svgs = extract_chart_svgs(text)
        svg_count = len(chart_svgs)
        if svg_count == 0:
            if parser_state.no_chart_reason:
                notes.append(
                    f"brief opts out of chart (data-no-chart): {parser_state.no_chart_reason}"
                )
            else:
                warnings.append("brief has no inline SVG chart")
        if "prefers-color-scheme" in css and not deck:
            warnings.append(
                "brief CSS switches on prefers-color-scheme — a chart rendered "
                "without `render.py --single-mode light` turns dark on this "
                "light-only page for dark-mode readers"
            )
        warnings.extend(table_warnings(parser_state.tables, deck=deck))
        if deck:
            slide_warnings, slide_notes = deck_table_slide_checks(
                parser_state.slide_table_counts,
                parser_state.main_table_slides,
                parser_state.chart_slides,
            )
            warnings.extend(slide_warnings)
            notes.extend(slide_notes)
        ordinals = bad_ordinals(plain_text)
        if ordinals:
            warnings.append("malformed ordinal(s) in the text: " + ", ".join(ordinals))
        # geometry here is a character-count estimate; layout_check.py measures it,
        # so only malformed SVG can fail --strict
        for svg_msg in svg_warnings(text, chart_svgs):
            (warnings if svg_msg.startswith("malformed") else notes).append(svg_msg)
        initial_prompt = _prompt_text(brief, initial_only=True)
        full_prompt = _prompt_text(brief, initial_only=False)
        path_leaks = sorted({m.group(0) for m in PATH_LEAK_RE.finditer(non_svg_text)})
        if path_leaks:
            warnings.append(
                "brief leaks local filesystem or workspace path(s): "
                + ", ".join(path_leaks[:4])
            )
        scratch_refs = sorted(
            {
                m.group(0)
                for m in SCRATCH_REF_RE.finditer(
                    " ".join(parser_state.non_backmatter_texts)
                )
            }
        )
        if scratch_refs:
            notes.append(
                "brief names scratch/script filenames outside backmatter (move to Methodology): "
                + ", ".join(scratch_refs[:4])
            )
        headline_scratch_refs = sorted(
            {
                m.group(0)
                for _lbl, txt in parser_state.strict_headline_blocks
                for m in SCRATCH_REF_RE.finditer(txt)
            }
        )
        if headline_scratch_refs:
            warnings.append(
                "headline layer names scratch/script filenames (keep in Methodology): "
                + ", ".join(headline_scratch_refs[:4])
            )
        leaks = sorted(
            {
                m.group(0)
                for pat in (META_LEAK_RE, MAP_MARKER_RE)
                for m in pat.finditer(plain_text)
                if m.group(0).lower() not in initial_prompt
            }
        )
        if leaks:
            warnings.append(
                "brief contains workflow/session meta-text (keep client-facing copy "
                "free of prompt/steer mechanics): " + ", ".join(leaks[:4])
            )
        strict_jargon = _collect_jargon_hits(
            " ".join(t for _lbl, t in parser_state.strict_headline_blocks), full_prompt
        )
        for tier, code_txt in parser_state.code_items:
            if tier == "strict":
                for m in SNAKE_CODE_RE.finditer(code_txt):
                    if (
                        m.group(0).lower() not in full_prompt
                        and m.group(0) not in strict_jargon
                    ):
                        strict_jargon.append(m.group(0))
        if strict_jargon:
            warnings.append(
                "headline layer contains SQL identifiers or statistical estimator jargon "
                "(keep in Methodology / Appendix): " + ", ".join(strict_jargon[:4])
            )
        soft_text = " ".join(
            parser_state.soft_headline_texts
            + parser_state.body_prose_texts
            + parser_state.appendix_texts
        )
        soft_jargon = _collect_jargon_hits(soft_text, full_prompt)
        for tier, code_txt in parser_state.code_items:
            if tier == "soft":
                for m in SNAKE_CODE_RE.finditer(code_txt):
                    if (
                        m.group(0).lower() not in full_prompt
                        and m.group(0) not in soft_jargon
                    ):
                        soft_jargon.append(m.group(0))
        if soft_jargon:
            notes.append(
                "body or Appendix names SQL/estimator terms (verify audience needs them): "
                + ", ".join(soft_jargon[:4])
            )
        if deck:
            deck_tags = sorted(
                {m.group(0).strip() for m in DECK_TAG_RE.finditer(non_svg_text)}
                | {
                    part.strip()
                    for part in parser_state.non_svg_text_parts
                    if part.strip() in DECK_TAG_NAMES
                }
            )
            if deck_tags:
                warnings.append(
                    "deck copies internal decision-table tags ("
                    + ", ".join(deck_tags[:4])
                    + ") — use plain sentences on slides"
                )
            chrome: list[str] = []
            if parser_state.has_marp_pagination:
                chrome.append("pagination")
            if parser_state.header_count > 0:
                chrome.append("header")
            if len(parser_state.footers) >= 2 or (
                len(parser_state.footers) == 1
                and not parser_state.footers[0].lstrip().lower().startswith("note:")
            ):
                chrome.append("footer")
            if chrome:
                warnings.append(
                    "deck has persistent slide chrome ("
                    + ", ".join(chrome)
                    + ") — omit paginate/header/footer in Marp frontmatter and use "
                    "<p class='slide-note'>Note: …</p> instead of <header>/<footer> tags"
                )
            elif len(parser_state.footers) == 1:
                notes.append(
                    "slide uses <footer> for Note: — prefer <p class='slide-note'>Note: …</p>"
                )
        h1_word_limit = 25 if deck else 35
        for lbl, h1_text in parser_state.h1_blocks:
            words = len(h1_text.split())
            if words > h1_word_limit:
                notes.append(
                    f"{lbl} exceeds {h1_word_limit} words ({words} words) — tighten headline"
                )
        # Visible tables only: a table collapsed inside <details> is not counted.
        # Appendix tables count half: the Appendix is where supporting tables belong,
        # but it is not a free place to pile them up.
        main_tables = parser_state.main_content_table_count
        appendix_tables = parser_state.appendix_table_count
        weighted_tables = main_tables + TABLE_APPENDIX_WEIGHT * appendix_tables
        if not deck and weighted_tables > TABLE_BUDGET:
            notes.append(
                f"document has {main_tables} main-body content tables and "
                f"{appendix_tables} Appendix tables left open (Appendix counted at half: "
                f"{weighted_tables:g} > {TABLE_BUDGET}) — keep the ones that are "
                "table-shaped (rows of one kind, one measure per column) and cut, "
                "chart or collapse any grab bag of mixed figures"
            )
        collapsed_tables = parser_state.collapsed_table_count
        if not deck and svg_count > collapsed_tables:
            notes.append(
                f"inline charts: {svg_count}, collapsed data tables: {collapsed_tables} "
                "— put each chart's plotted values in a details.data table under its "
                "figure"
            )
        folder_errors, folder_warnings, folder_notes = run_folder_checks(
            brief,
            screen1_text=" ".join(parser_state.screen1_parts),
        )
        errors.extend(folder_errors)
        warnings.extend(folder_warnings)
        notes.extend(folder_notes)

    return VerifyResult(errors, warnings, notes, svg_count)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("brief", type=Path, help="path to brief.html")
    parser.add_argument(
        "--strict", action="store_true", help="treat warnings as failures"
    )
    parser.add_argument(
        "--deck",
        action="store_true",
        help="Marp deck variant (also auto-detected): allow the <script> tags Marp emits",
    )
    parser.add_argument(
        "--claims",
        action="store_true",
        help="print headline-layer numerals (matched against scratch/) and strong quantifiers",
    )
    args = parser.parse_args()

    if args.claims:
        return print_claims(args.brief, deck=args.deck)

    result = verify(args.brief, deck=args.deck)

    for note in result.notes:
        print(f"note: {note}")
    for warning in result.warnings:
        print(f"warning: {warning}")
    for error in result.errors:
        print(f"error: {error}", file=sys.stderr)

    if result.errors or (args.strict and result.warnings):
        return 1
    print(f"ok: verified brief {args.brief}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
