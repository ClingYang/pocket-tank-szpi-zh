"""Check the SZPI single-language build and the portable Chinese table."""
from pathlib import Path
import re
import tempfile

from localize_ui import ROOT, catalog, export_table, generate, translate, UI_FILES


def check(condition, reason):
    if not condition:
        raise ValueError(reason)


def width(text, scale):
    # Mirror ui_text_advance and ui_text_width (common/ui_text.c).
    scale = min(scale, 2)
    return sum(6 * scale if ord(c) < 128 else (12 if scale == 1 else 9 * scale) + scale
               for c in text) - (scale if text else 0)


def main():
    pairs = catalog()
    probe = '/* "BACK" */ "UNLISTED_STRING" "BACK"'
    check(translate(probe, pairs) == '/* "BACK" */ "UNLISTED_STRING" "返回"', 'literal/fallback')
    groups = {'adjective': {}, 'place': {}, 'fallback': {}}
    for row in (ROOT / 'localization/zh_CN_home.tsv').read_text(encoding='utf-8').splitlines()[1:]:
        group, en, zh = row.split('\t')
        check(en not in groups[group], en)
        groups[group][en] = zh
    check([len(g) for g in groups.values()] == [64, 64, 1], 'incomplete home-name catalog')
    for a in groups['adjective'].values():
        for b in groups['place'].values():
            check(len((a + b).encode('utf-8')) < 16, a + b)
    with tempfile.TemporaryDirectory() as tmp:
        folder = Path(tmp)
        table = folder / 'lang_zh_cn.c'
        export_table(pairs, table)
        check(table.read_text(encoding='utf-8') == (ROOT / 'localization/lang_zh_cn.c').read_text(encoding='utf-8'),
              'Regenerate the portable table with --table localization/lang_zh_cn.c')
        generate(pairs, folder)
        button = re.compile(r'\bbutton\([^,\n]+,[^,\n]+,[^,\n]+,\s*(\d+),[^,\n]+,[^,\n]+,[^,\n]+,\s*"([^"]*)",\s*(\d+)\)')
        label_call = re.compile(r'\b(?:draw_text|render_text)\([^\n;]*?,\s*([1234]),\s*[^,\n]+,\s*"([^"]+)"\);')
        labels = 0
        tested = 0
        for name in UI_FILES:
            text = (folder / name).read_text(encoding='utf-8')
            for scale, label in label_call.findall(text):
                labels += 1
                check(width(label, int(scale)) <= 448, f'{name}: {label} wider than SZPI page')
            for w, label, scale in button.findall(text):
                tested += 1
                check(any(width(label, n) <= int(w) - 4 for n in range(1, int(scale) + 1)),
                      f'{name}: {label} exceeds {w} px')
        check(labels > 0 and tested > 0, 'No literal button widths checked')
        print(f'OK: {labels} page labels, {tested} fixed-width buttons, 4096 home names, exported table, fallback and glyphs')


if __name__ == '__main__':
    main()
