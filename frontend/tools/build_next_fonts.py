#!/usr/bin/env python3
"""Copy the bundled fonts of the new cockpit (``/next``) out of three npm packages (LAN-255).

Nothing here runs in the cockpit, and the packages are not dependencies of ``frontend/``. In an empty folder:

    npm install --ignore-scripts @fontsource/hedvig-letters-serif@5.3.2 \\
        @fontsource-variable/host-grotesk@5.3.1 @fontsource-variable/noto-sans-sc@5.3.2
    python frontend/tools/build_next_fonts.py <that folder>/node_modules

Writes ``src/assets/fonts/`` and ``src/next/styles/noto-sans-sc.css``. The font files are the upstream ones,
only renamed, so no Reserved Font Name clause applies. All three are SIL OFL 1.1. Noto Sans SC comes in slices by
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
    faces = "".join(CSS_FACE.format(part=part, ranges=ranges) for part, ranges in parts)
    CSS_OUT.write_text(CSS_HEAD + faces, encoding="utf-8", newline="\n")
    print(f"[ok] {len(parts)} slices of Noto Sans SC, {len(SINGLE)} other files")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
