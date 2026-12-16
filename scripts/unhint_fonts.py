"""Strip TrueType hinting from the web fonts in web/fonts/.

Hinting (the fpgm, prep and cvt tables, and hdmx, VDMX and LTSH) tells old
rasterizers how to snap outlines to pixels. Browsers on phones, Macs and
current Windows antialias without it, which is why Google Fonts serves
unhinted files to most of them. It was a third of Gentium's weight. Every
glyph, character and OpenType feature is kept; only those tables go.

    python3 scripts/unhint_fonts.py            # rewrite the hinted files
    python3 scripts/unhint_fonts.py --check    # fail if any is still hinted

Run it after adding a font. Needs fontTools and brotli (pip install fonttools
brotli).
"""
import argparse
import pathlib
import sys

from fontTools import subset
from fontTools.ttLib import TTFont

FONTS = pathlib.Path(__file__).resolve().parent.parent / "web" / "fonts"
HINTS = ("fpgm", "prep", "cvt ", "hdmx", "VDMX", "LTSH")


def hinted(font):
    return any(tag in font for tag in HINTS)


def unhint(path):
    font = TTFont(path)
    if not hinted(font):
        return False
    opts = subset.Options()
    opts.hinting = False
    opts.flavor = "woff2"
    opts.layout_features = ["*"]
    opts.name_IDs = ["*"]
    opts.name_languages = ["*"]
    opts.notdef_outline = True
    opts.legacy_kern = True
    opts.drop_tables = ["hdmx", "VDMX", "LTSH", "DSIG"]
    sub = subset.Subsetter(opts)
    sub.populate(glyphs=font.getGlyphOrder())
    sub.subset(font)
    subset.save_font(font, str(path), opts)
    return True


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--check", action="store_true", help="only report hinted files")
    args = ap.parse_args()
    paths = sorted(FONTS.glob("*.woff2"))
    if args.check:
        left = [p.name for p in paths if hinted(TTFont(p))]
        for name in left:
            print(f"{name}: still hinted (python3 scripts/unhint_fonts.py)")
        return 1 if left else 0
    done = [p.name for p in paths if unhint(p)]
    print(f"unhinted {len(done)} of {len(paths)} fonts")
    return 0


if __name__ == "__main__":
    sys.exit(main())
