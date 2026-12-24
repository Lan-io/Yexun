#!/usr/bin/env python3
"""Copy the bundled fonts of the new cockpit (``/next``) out of three npm packages (LAN-255).

Nothing here runs in the cockpit, and the packages are not dependencies of ``frontend/``. In an empty folder:

    npm install --ignore-scripts @fontsource/hedvig-letters-serif@5.3.2 \\
        @fontsource-variable/host-grotesk@5.3.1 @fontsource-variable/noto-sans-sc@5.3.2
    python frontend/tools/build_next_fonts.py <that folder>/node_modules

One more file is made here (LAN-262, needs ``pip install fonttools==4.69.1 brotli==1.2.1``): NotoSansSC-Interface holds
the characters the cockpit itself writes, taken out of the slices, so a first opening asks for one font file instead of
thirteen. A new character in a text needs no new file, it comes from its slice as before; run this again now and then.

Writes ``src/assets/fonts/`` and ``src/next/styles/noto-sans-sc.css``. The other font files are the upstream
ones, only renamed, so no Reserved Font Name clause applies. All three are SIL OFL 1.1. Noto Sans SC comes in slices by
``unicode-range``; the Latin, Cyrillic and Vietnamese slices are left out, Host Grotesk covers Latin.
"""

from __future__ import annotations

import argparse
import re
import shutil
import sys
from pathlib import Path

FRONTEND = Path(__file__).resolve().parent.parent
FONTS_OUT = FRONTEND / "src" / "assets" / "fonts"
CSS_OUT = FRONTEND / "src" / "next" / "styles" / "noto-sans-sc.css"
# Where the cockpit's own words come from: the pages, and what the API and the report write into them.
WORDS = (
    (FRONTEND / "src" / "next", "**/*.ts*"),
    (FRONTEND / "src" / "lib", "*.ts"),
    (FRONTEND / "src" / "api", "*.ts"),
    *((FRONTEND.parent / "src" / "aion" / name, "**/*.py") for name in ("analysis", "assist", "auth", "cockpit", "report")),
    (FRONTEND.parent / "config", "*.yaml"),
)
INTERFACE = "NotoSansSC-Interface.woff2"
HEDVIG = "@fontsource/hedvig-letters-serif"
HOST = "@fontsource-variable/host-grotesk"
NOTO = "@fontsource-variable/noto-sans-sc"
SINGLE = {
    f"{HEDVIG}/files/hedvig-letters-serif-latin-400-normal.woff2": "HedvigLettersSerif-Latin.woff2",
    f"{HOST}/files/host-grotesk-latin-wght-normal.woff2": "HostGrotesk-Latin.woff2",
    f"{HEDVIG}/LICENSE": "LICENSE-HedvigLettersSerif.txt",
    f"{HOST}/LICENSE": "LICENSE-HostGrotesk.txt",
    f"{NOTO}/LICENSE": "LICENSE-NotoSansSC.txt",
}
CSS_HEAD = """\
/* LAN-255: Noto Sans SC in slices by unicode-range; a browser loads only those it needs. Written by
   tools/build_next_fonts.py. Not used where PingFang SC is installed. */
"""
CSS_FACE = """\
@font-face {{
  font-family: "Noto Sans SC";
  src: url("../../assets/fonts/noto-sans-sc/NotoSansSC-{part}.woff2") format("woff2");
  font-weight: 100 900;
  font-display: swap;
  unicode-range: {ranges};
}}
"""


def slices(css: str) -> list[tuple[str, str]]:
    """The numbered slices of the package's style sheet: ``(number, unicode-range)``, in its order."""
    face = re.compile(r"noto-sans-sc-(\d+)-wght-normal\.woff2.*?unicode-range:\s*([^;}]+)", re.S)
    return [(m[1].zfill(3), re.sub(r"\s*,\s*", ", ", m[2].strip())) for m in face.finditer(css)]


def words() -> set[int]:
    """The Chinese characters in the source. Punctuation stays in its slice: the browser sets it by that font's tables."""
    text = "".join(file.read_text(encoding="utf-8") for folder, name in WORDS for file in folder.glob(name) if "settings" not in file.name)
    return {ord(char) for char in text if "\u4e00" <= char <= "\u9fff"}


def interface(files: list[Path], wanted: set[int], out: Path) -> set[int]:
    """One font of the ``wanted`` characters of all slices, which were one font before they were cut."""
    from fontTools.subset import Options, Subsetter
    from fontTools.ttLib import TTFont

    options = Options(layout_features=[], notdef_outline=True, hinting=True, glyph_names=False)
    options.drop_tables += ["HVAR", "vhea", "vmtx", "BASE", "GDEF", "GPOS", "GSUB"]
    whole, found = None, set()
    for file in files:
        font = TTFont(file)
        here = wanted & set(font.getBestCmap())
        if not here:
            continue
        subsetter = Subsetter(options)
        subsetter.populate(unicodes=here)
        subsetter.subset(font)
        names = {name: f"uni{code:04X}" for code, name in font.getBestCmap().items()}
        found |= here
        if whole is None:
            whole, order = font, [".notdef"]
            glyphs, metrics, moves, chars = {".notdef": font["glyf"][".notdef"]}, {".notdef": font["hmtx"][".notdef"]}, {}, {}
            moves[".notdef"] = font["gvar"].variations.get(".notdef", [])
        for old, new in names.items():
            order.append(new)
            glyphs[new], metrics[new] = font["glyf"][old], font["hmtx"][old]
            moves[new] = font["gvar"].variations.get(old, [])
        chars |= {code: names[name] for code, name in font.getBestCmap().items()}
    assert whole is not None
    whole.setGlyphOrder(order)
    whole["glyf"].glyphs, whole["glyf"].glyphOrder = glyphs, order
    whole["hmtx"].metrics, whole["gvar"].variations = metrics, moves
    whole["maxp"].numGlyphs = len(order)
    for table in whole["cmap"].tables:
        table.cmap = dict(chars)
    whole["post"].formatType, whole["post"].extraNames, whole["post"].mapping = 3.0, [], {}
    whole.flavor = "woff2"
    whole.save(out)
    return found


def codes_of(ranges: str) -> set[int]:
    runs = (part.removeprefix("U+").split("-") for part in ranges.split(", "))
    return {code for run in runs for code in range(int(run[0], 16), int(run[-1], 16) + 1)}


def ranges_of(codes: set[int]) -> str:
    runs: list[list[int]] = []
    for code in sorted(codes):
        if runs and code == runs[-1][1] + 1:
            runs[-1][1] = code
        else:
            runs.append([code, code])
    return ", ".join(f"U+{a:x}" if a == b else f"U+{a:x}-{b:x}" for a, b in runs)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Copy the bundled fonts of the new cockpit.")
    parser.add_argument("node_modules", type=Path, help="folder that holds the three packages")
    source: Path = parser.parse_args(argv).node_modules
    missing = [name for name in SINGLE if not (source / name).is_file()]
    sheet = source / NOTO / "wght.css"
    if missing or not sheet.is_file():
        print(f"[fail] not found under {source}: {', '.join(missing) or sheet.name}", file=sys.stderr)
        return 2

    for name, out in SINGLE.items():
        shutil.copyfile(source / name, FONTS_OUT / out)
    folder = FONTS_OUT / "noto-sans-sc"
    folder.mkdir(parents=True, exist_ok=True)
    parts = slices(sheet.read_text(encoding="utf-8"))
    for part, _ in parts:
        shutil.copyfile(
            source / NOTO / "files" / f"noto-sans-sc-{int(part)}-wght-normal.woff2", folder / f"NotoSansSC-{part}.woff2"
        )
    own = interface([folder / f"NotoSansSC-{part}.woff2" for part, _ in parts], words(), folder / INTERFACE)
    # Every character in one place only: ``document.fonts.load`` fetches each file that claims it.
    faces = CSS_FACE.format(part="Interface", ranges=ranges_of(own))
    faces += "".join(CSS_FACE.format(part=part, ranges=ranges_of(codes_of(ranges) - own)) for part, ranges in parts)
    CSS_OUT.write_text(CSS_HEAD + faces, encoding="utf-8", newline="\n")
    print(f"[ok] {len(parts)} slices of Noto Sans SC, {len(own)} characters of the cockpit's own, {len(SINGLE)} other files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
