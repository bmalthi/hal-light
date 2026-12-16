#!/usr/bin/env python3
"""Rasterise a document brief into PNG tiles so its layout can be looked at.

verify_brief.py checks what the HTML contains and layout_check.py measures overflow,
collisions and clipping; neither can judge whether a chart shows its claim, an axis
misleads, or the page reads well. This writes the page as a sequence of screen-sized
images, top to bottom, to look at once, last, before shipping.

It uses macOS Quick Look (`qlmanage`), which needs no browser. Quick Look draws only
the first 1024 x 1024 CSS pixels of a page, so each tile is a copy of the brief with
the body shifted up by that tile's offset. Tiles overlap slightly so nothing is lost
at a seam. The copies are deleted afterwards; only the PNGs stay.

Limits: the viewport is always 1024 px wide, so the narrow-screen (phone) layout and
the print layout are not exercised. On other platforms, screenshot the page with a
headless browser instead.

Usage:
  uv run preview_brief.py <run>/brief.html
  uv run preview_brief.py <run>/brief.html --out-dir <run>/scratch/preview --zoom 0.6

Output goes to <brief folder>/scratch/preview/ by default: brief-01.png, brief-02.png …
"""

from __future__ import annotations

import argparse
import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

VIEWPORT = 1024  # CSS px Quick Look renders, both ways
OVERLAP = 120  # CSS px repeated between consecutive tiles
MAX_TILES = 80
HEAD_END = re.compile(r"</head\s*>", re.I)


def tile_offsets(count: int, zoom: float = 1.0) -> list[int]:
    """Top edge of each tile, in page pixels. Zooming out shows more page per tile."""
    step = max(int((VIEWPORT - OVERLAP) / zoom), 1)
    return [index * step for index in range(count)]


def shifted_copy(html: str, offset: int, zoom: float, base_url: str) -> str:
    """The brief with its body moved up by offset px (and optionally zoomed out)."""
    rules = []
    if zoom != 1.0:
        rules.append(f"html{{zoom:{zoom:g}}}")
    if offset:
        rules.append(f"body{{transform:translateY(-{offset}px)}}")
    extra = f'<base href="{base_url}"><style>{"".join(rules)}</style>'
    if HEAD_END.search(html):
        return HEAD_END.sub(lambda match: extra + match.group(0), html, count=1)
    return extra + html


def trim_repeats(paths: list[Path]) -> tuple[list[Path], bool]:
    """Drop the run of identical tiles at the end.

    Past the end of the page every tile is the same empty canvas, so two or more
    equal images at the end mark where the brief stopped; none of them shows any
    content. Returns the tiles to keep and whether the end was reached (False means
    the page is longer than the tiles made).
    """
    digests = [hashlib.sha256(path.read_bytes()).hexdigest() for path in paths]
    end = len(paths)
    while end >= 2 and digests[end - 1] == digests[end - 2]:
        end -= 1
    reached_end = end < len(paths)
    if reached_end:
        end = max(end - 1, 1)  # the first tile of the run is blank canvas as well
    return paths[:end], reached_end


def render(pages: list[Path], out_dir: Path, size: int) -> None:
    command = ["qlmanage", "-t", "-s", str(size), "-o", str(out_dir)]
    result = subprocess.run(
        command + [str(page) for page in pages],
        capture_output=True,
        text=True,
        timeout=60 + 20 * len(pages),
    )
    if result.returncode != 0:
        raise RuntimeError(result.stderr.strip() or "qlmanage failed")


def main() -> int:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("brief", type=Path, help="path to brief.html")
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=None,
        help="folder for the PNG tiles (default: <brief folder>/scratch/preview)",
    )
    parser.add_argument(
        "--zoom",
        type=float,
        default=0.65,
        help="page zoom; below 1 fits more of the page in each tile (default 0.65)",
    )
    parser.add_argument(
        "--size",
        type=int,
        default=1600,
        help="tile edge in image pixels (default 1600)",
    )
    args = parser.parse_args()

    brief = args.brief.resolve()
    if not brief.is_file():
        print(f"error: brief does not exist: {brief}", file=sys.stderr)
        return 1
    if not 0.2 <= args.zoom <= 2:
        print("error: --zoom must be between 0.2 and 2", file=sys.stderr)
        return 1
    if shutil.which("qlmanage") is None:
        print(
            "error: qlmanage not found — this helper needs macOS Quick Look. On other "
            "platforms take a full-page screenshot with a headless browser instead.",
            file=sys.stderr,
        )
        return 1

    out_dir = (args.out_dir or brief.parent / "scratch" / "preview").resolve()
    out_dir.mkdir(parents=True, exist_ok=True)
    for stale in out_dir.glob(f"{brief.stem}-[0-9][0-9].png"):
        stale.unlink()

    html = brief.read_text(encoding="utf-8")
    base_url = brief.parent.as_uri() + "/"
    count, done, tiles = 8, 0, []
    reached_end = False
    try:
        while True:
            offsets = tile_offsets(count, args.zoom)
            pages = []
            for index in range(done, count):
                page = out_dir / f"{brief.stem}-{index + 1:02d}.html"
                page.write_text(
                    shifted_copy(html, offsets[index], args.zoom, base_url),
                    encoding="utf-8",
                )
                pages.append(page)
            render(pages, out_dir, args.size)
            for page in pages:
                made = out_dir / f"{page.name}.png"
                page.unlink()
                if not made.exists():
                    raise RuntimeError(f"Quick Look produced no image for {page.name}")
                tiles.append(made.rename(out_dir / f"{page.stem}.png"))
            done = count
            kept, reached_end = trim_repeats(tiles)
            if reached_end or count >= MAX_TILES:
                break
            count = min(count * 2, MAX_TILES)
    except (RuntimeError, subprocess.TimeoutExpired, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    finally:
        for leftover in out_dir.glob(f"{brief.stem}-[0-9][0-9].html"):
            leftover.unlink()

    for extra in tiles[len(kept) :]:
        extra.unlink()
    for tile in kept:
        print(tile)
    if not reached_end:
        print(
            f"warning: the page is longer than {MAX_TILES} tiles; the end is not shown "
            "(try --zoom 0.5)"
        )
    print(
        f"ok: {len(kept)} tile(s). Open each one once and judge what layout_check.py "
        "cannot: does each chart show its claim with honest axes, do colours keep "
        "their meaning, is the emphasis and balance right, and does anything read "
        "differently from what you intended."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
