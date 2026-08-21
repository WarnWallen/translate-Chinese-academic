"""按页组装正文（自动插入 <!-- p.N --> 锚点），散文书用；脚注书请用 assemble_footnotes.py。

- 页码映射从 work/book_config.json 读（offset / roman_front），也可用 --offset/--roman-front 覆盖；
- OCR 缓存里的 <table> HTML 自动转成 markdown 管道表；图片 div 转 [图表页] 占位。
"""
import sys, io, os, json, re, argparse, html

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bookcfg

ROMAN_DICT = {22: 'xxii', 21: 'xxi', 20: 'xx', 19: 'xix', 18: 'xviii', 17: 'xvii',
              16: 'xvi', 15: 'xv', 14: 'xiv', 13: 'xiii', 12: 'xii', 11: 'xi',
              10: 'x', 9: 'ix', 8: 'viii', 7: 'vii', 6: 'vi', 5: 'v', 4: 'iv',
              3: 'iii', 2: 'ii', 1: 'i'}
WORK = os.path.join(os.getcwd(), 'work')

TABLE_RE = re.compile(r'<table.*?</table>', re.S)
ROW_RE = re.compile(r'<tr>(.*?)</tr>', re.S)
CELL_RE = re.compile(r'<td[^>]*>(.*?)</td>', re.S)
IMG_DIV_RE = re.compile(r'<div[^>]*>\s*<img[^>]*/>\s*</div>', re.S)
DIV_RE = re.compile(r'<div[^>]*>(.*?)</div>', re.S)


def clean_cell(x):
    return html.unescape(re.sub(r'<[^>]+>', '', x)).strip().replace('\n', ' ')


def table_to_md(t):
    rows = []
    for tr in ROW_RE.finditer(t):
        cells = [clean_cell(c) for c in CELL_RE.findall(tr.group(1), re.S)]
        if cells:
            rows.append(cells)
    if not rows:
        return ''
    width = max(len(r) for r in rows)
    out = []
    for i, r in enumerate(rows):
        r = r + [''] * (width - len(r))
        out.append('| ' + ' | '.join(r) + ' |')
        if i == 0:
            out.append('|' + '---|' * width)
    return '\n'.join(out)


def normalize_md(md, cfg):
    md = TABLE_RE.sub(lambda m: table_to_md(m.group(0)), md)
    md = IMG_DIV_RE.sub('[图表页：见原书对应页]', md)
    md = DIV_RE.sub(lambda m: m.group(1).strip(), md)
    md = re.sub(r'\n{3,}', '\n\n', md)
    return md.strip()


def printed(p, offset, roman_front):
    if roman_front and p <= roman_front:
        return ROMAN_DICT.get(p, str(p))
    v = p - offset
    return ROMAN_DICT.get(v, str(v)) if v <= 0 else str(v)


def load_api_text(api_root, pdfpage, crop=None):
    tag = f'p{pdfpage}' + ('_R' if crop and crop[0] > 200 else '_L')
    fp = os.path.join(api_root, f'{tag}.json')
    if not os.path.exists(fp):
        return None
    with open(fp, encoding='utf-8') as f:
        res = json.load(f)
    parts = []
    for b in res:
        if 'md' in b:
            parts.append(b['md'])
    return '\n\n'.join(parts).strip()


def assemble(name, pages, outfile, cfg, offset, roman_front, api_root):
    out = []
    for p in pages:
        t = load_api_text(api_root, p)
        if t is None:
            out.append(f'<!-- p.{printed(p, offset, roman_front)} [MISSING API OCR] -->')
            continue
        out.append(f'<!-- p.{printed(p, offset, roman_front)} -->')
        out.append(normalize_md(t, cfg))
        out.append('')
    with open(outfile, 'w', encoding='utf-8') as f:
        f.write('\n'.join(out))
    print('written', outfile)


if __name__ == '__main__':
    ap = argparse.ArgumentParser()
    ap.add_argument('--name', required=True)
    ap.add_argument('--pages', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--work', default=None, help='work 根目录（缺省 <cwd>/work）')
    ap.add_argument('--api-dir', default=None, help='缓存目录（缺省 <work>/api/<name>）')
    ap.add_argument('--offset', type=int, default=None, help='印刷页 = 0基页号 - offset（缺省读 book_config）')
    ap.add_argument('--roman-front', type=int, default=None, help='0基页号 ≤ 此值的页用罗马数字')
    args = ap.parse_args()
    if args.work:
        WORK = args.work
    cfg = bookcfg.load()
    offset = args.offset if args.offset is not None else cfg.get('offset', 19)
    roman_front = args.roman_front if args.roman_front is not None else cfg.get('roman_front', 0)
    api_root = args.api_dir or os.path.join(WORK, 'api', args.name)
    pages = []
    for part in args.pages.split(','):
        if '-' in part:
            a, b = part.split('-')
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    assemble(args.name, pages, args.out, cfg, offset, roman_front, api_root)
