"""Apply the Chinese UI catalog and generate the embedded Fusion Pixel subset."""
from pathlib import Path
import argparse
import json
import os
import re
import tempfile
import urllib.request
import zipfile

ROOT = Path(__file__).resolve().parents[1]
UI_FILES = ["render.c", "setup.c", "update.c", "advanced.c", "notice.c", "boot_show.c", "backgrounds.c", "progression.c", "battery.c"]
TOKENS = re.compile(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*[\s\S]*?\*/')


def catalog():
    pairs = {}
    for line in (ROOT / "localization/zh_CN.tsv").read_text(encoding="utf-8").splitlines():
        english, chinese = line.split("\t", 1)
        conversions = r"%(?:[-+ #0]*\d*(?:\.\d+)?[hlzjtL]*[diuoxXfFeEgGcs]|%)"
        if re.findall(conversions, english) != re.findall(conversions, chinese):
            raise ValueError(f"Printf arguments changed in {english!r}")
        if not english or english in pairs:
            raise ValueError(f"Duplicate or empty key: {english!r}")
        pairs[english] = chinese
    return pairs


def store_text(file, text):
    if not file.exists() or file.read_text(encoding="utf-8") != text:
        file.write_text(text, encoding="utf-8", newline="\n")


def translate(source, pairs):
    # Restrict replacement to complete C string literals in the UI units.
    # Leave comments, identifiers, model vocabulary, names and unknown strings alone.
    def replace(m):
        token = m[0]
        if token.startswith('"') and token[1:-1] in pairs:
            return json.dumps(pairs[token[1:-1]], ensure_ascii=False)
        return token
    return TOKENS.sub(replace, source)


def export_table(pairs, file):
    # PR #34 uses strcmp order, including leading/trailing spaces.
    lines = ['/* Generated from localization/zh_CN.tsv. UTF-8, sorted by English key. */',
             '#include "lang.h"', 'static const lang_pair_t W[] = {']
    for key, value in sorted(pairs.items()):
        lines.append('    { %s, %s },' % (json.dumps(key), json.dumps(value, ensure_ascii=False)))
    lines += ['};', 'const lang_table_t LANG_ZH_CN_TABLE = { W, (int)(sizeof W / sizeof *W) };']
    store_text(file, '\n'.join(lines) + '\n')


def generate(pairs, destination, full_font=False):
    destination = destination.resolve()
    common = ROOT / "common"
    if destination in (common, ROOT) or common in destination.parents:
        raise ValueError("Use a build directory outside common/")
    destination.mkdir(parents=True, exist_ok=True)
    wanted = set(range(32, 127))
    def collect(text):
        wanted.update(ord(c) for c in text if ord(c) >= 128)
    for text in pairs.values():
        collect(text)
    for name in UI_FILES + ['ui_text.c', 'passport.c', '../firmware/main/main.c']:
        text = (common / name).read_text(encoding='utf-8')
        if name in UI_FILES:
            text = translate(text, pairs)
            store_text(destination / name, text)
        for token in TOKENS.finditer(text):
            if token[0].startswith('"'):
                collect(token[0])
    # Keep the full licensed glyph source in git, prune only the build copy.
    font = (common / 'zh_font.c').read_text(encoding='utf-8')
    row = re.compile(r'^    \{0x([0-9a-fA-F]+),.*\n', re.M)
    available = {int(m[1], 16) for m in row.finditer(font)}
    missing = wanted - available
    if missing:
        raise ValueError("Missing glyphs: " + ''.join(map(chr, sorted(missing))))
    small = []
    if not full_font:
        for m in row.finditer(font):
            if int(m[1], 16) not in wanted:
                small.append(m[0].split('}, {', 1)[0] + '}},\n')
        font = row.sub(lambda m: m[0] if int(m[1], 16) in wanted else '', font)
    font += '\n#ifdef TANK_SZPI\nconst ui_small_glyph_t ui_small_glyphs[] = {\n'
    font += ''.join(small) if small else '    {0, {0}},\n'
    font += '};\nconst size_t ui_small_count = %d;\n#endif\n' % len(small)
    store_text(destination / 'zh_font.c', font)
    print(f"SZPI: {len(pairs)} translations, {len(available if full_font else wanted)} dual-size glyphs, {len(small)} small")


def read_bdf(data, size, wanted):
    text = data.decode("utf-8")
    ascent = int(re.search(r"^FONT_ASCENT (\d+)", text, re.MULTILINE)[1])
    glyphs = {}
    for block in text.split("STARTCHAR ")[1:]:
        cp = int(re.search(r"^ENCODING (\d+)", block, re.MULTILINE)[1])
        if cp not in wanted:
            continue
        width, height, xoff, yoff = map(int, re.search(r"^BBX (.+)", block, re.MULTILINE)[1].split())
        rows = [int(row, 16) for row in block.split("BITMAP\n", 1)[1].split("ENDCHAR", 1)[0].split()]
        cell = [0] * size
        top = ascent - height - yoff
        padded_width = ((width + 7) // 8) * 8
        for y, row in enumerate(rows):
            if 0 <= top + y < size:
                for x in range(width):
                    if row & (1 << (padded_width - 1 - x)) and 0 <= x + xoff < size:
                        cell[top + y] |= 1 << (size - 1 - x - xoff)
        glyphs[cp] = cell
    return glyphs


def font_archive(font_dir, size):
    name = f"fusion-pixel-font-{size}px-monospaced-bdf-v2026.11.10.zip"
    archive = font_dir / name
    if not archive.exists():
        font_dir.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/TakWolf/fusion-pixel-font/releases/download/2026.11.10/{name}"
        with tempfile.NamedTemporaryFile(dir=font_dir, suffix=".download", delete=False) as temporary:
            temporary_name = Path(temporary.name)
        try:
            urllib.request.urlretrieve(url, temporary_name)
            with zipfile.ZipFile(temporary_name) as package:
                if package.testzip() is not None:
                    raise ValueError(f"Invalid font archive: {name}")
            os.replace(temporary_name, archive)
        finally:
            temporary_name.unlink(missing_ok=True)
    return archive


def make_font(pairs, font_dir):
    wanted = {ord(ch) for value in pairs.values() for ch in value if ord(ch) >= 128}
    wanted.update(ord(ch) for ch in (ROOT / "common/ui_text.c").read_text(encoding="utf-8") if ord(ch) >= 128)
    for file in list((ROOT / "common").glob("*.c")) + list((ROOT / "firmware/main").glob("*.c")):
        if file.name != "zh_font.c":
            for token in TOKENS.finditer(file.read_text(encoding="utf-8")):
                if token[0].startswith('"'):
                    wanted.update(ord(ch) for ch in token[0] if ord(ch) >= 128)
    wanted.update(range(32, 127))
    required = wanted.copy()
    # Include available GB2312 glyphs for Chinese Wi-Fi names as well.
    for high in range(0xb0, 0xf8):
        for low in range(0xa1, 0xff):
            try:
                wanted.add(ord(bytes([high, low]).decode("gb2312")))
            except UnicodeDecodeError:
                pass
    fonts = {}
    destination = ROOT / "assets/fonts/fusion-pixel"
    destination.mkdir(parents=True, exist_ok=True)
    for size in (8, 12):
        archive = font_archive(font_dir, size)
        with zipfile.ZipFile(archive) as package:
            fonts[size] = read_bdf(package.read(f"fusion-pixel-{size}px-monospaced-zh_hans.bdf"), size, wanted)
            for name in package.namelist():
                if name.startswith("LICENSES/") or name == "OFL.txt":
                    target = destination / f"{size}px" / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(package.read(name))
    missing = required - fonts[12].keys()
    if missing:
        raise ValueError(f"Missing Chinese glyphs: {''.join(map(chr, sorted(missing)))}")
    wanted.intersection_update(fonts[12])
    lines = ['/* Generated from Fusion Pixel 2026.11.10, SIL OFL 1.1. See assets/fonts/fusion-pixel/. */',
             '#include "ui_text.h"', 'static const ui_zh_glyph_t GLYPHS[] = {']
    for cp in sorted(wanted):
        small = fonts[8].get(cp)
        if small is None:
            large = fonts[12][cp]
            small = [sum(((large[y * 12 // 8] >> (11 - x * 12 // 8)) & 1) << (7 - x) for x in range(8)) for y in range(8)]
        a = ",".join(f"0x{row:02x}" for row in small)
        b = ",".join(f"0x{row:03x}" for row in fonts[12][cp])
        lines.append(f"    {{0x{cp:04x}, {{{a}}}, {{{b}}}}},")
    lines += ['};', 'const ui_zh_glyph_t *ui_zh_find(uint32_t codepoint) {',
              '    if (codepoint >= 32 && codepoint <= 126) return &GLYPHS[codepoint - 32];',
              '    size_t left = 0, right = sizeof GLYPHS / sizeof GLYPHS[0];',
              '    while (left < right) {', '        size_t middle = left + (right - left) / 2;',
              '        if (GLYPHS[middle].codepoint < codepoint) left = middle + 1;',
              '        else right = middle;', '    }',
              '    return left < sizeof GLYPHS / sizeof GLYPHS[0] && GLYPHS[left].codepoint == codepoint ? &GLYPHS[left] : 0;', '}']
    output = ROOT / "common/zh_font.c"
    generated = "\n".join(lines) + "\n"
    if not output.exists() or output.read_text(encoding="utf-8") != generated:
        output.write_text(generated, encoding="utf-8", newline="\n")
    (destination / "README.txt").write_text(
        "Embedded GB2312 and UI subset of Fusion Pixel 2026.11.10 by TakWolf.\n"
        "https://github.com/TakWolf/fusion-pixel-font/releases/tag/2026.11.10\n"
        "The original font and upstream licenses are retained in the 8px/ and 12px/ directories.\n",
        encoding="utf-8", newline="\n")
    print(f"Generated {len(wanted)} glyphs for {len(pairs)} translated UI strings.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font-dir", type=Path, default=ROOT / ".cache/fusion-pixel/2026.11.10")
    parser.add_argument("--emit", type=Path, help="Generate translated UI files in the build directory")
    parser.add_argument("--table", type=Path, help="Export the sorted lang_pair_t table for PR #34")
    parser.add_argument("--full-font", action="store_true", help="Include GB2312 for arbitrary network names")
    parser.add_argument("--refresh-font", action="store_true", help="Refresh the licensed source glyphs")
    arguments = parser.parse_args()
    translations = catalog()
    if arguments.refresh_font:
        make_font(translations, arguments.font_dir)
    if arguments.table:
        export_table(translations, arguments.table)
    if arguments.emit:
        generate(translations, arguments.emit, arguments.full_font)
    if not (arguments.refresh_font or arguments.table or arguments.emit):
        print(f"Checked {len(translations)} translations.")
