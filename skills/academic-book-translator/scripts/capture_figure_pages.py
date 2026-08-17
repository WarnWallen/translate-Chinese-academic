"""插图 / 版式页候选整页截图（笨办法：整页截图交用户手动裁图）

用法：
  python scripts/capture_figure_pages.py --mode auto     # 自适应：字数 < 中位数×0.5
  python scripts/capture_figure_pages.py --mode blank --min-len 0
  python scripts/capture_figure_pages.py --mode layout   # 新 OCR 缓存带 layout 块时用

模式说明：
  auto   扫全书 OCR 缓存，统计每页字数，挑 < 全书每页字数中位数 × ratio 的页
         （--ratio 默认 0.5；供 Agent/用户按分布报告调整）
  blank  固定阈值：字数 <= --min-len（默认 0），专找整页无字页
  layout 挑缓存中含 image/figure/chart 类版面块的页（排除疑似整页背景的大块）

输出（纯本地，不调 API）：
  <out>/p{0基页}_printed{N}.png  整页截图（N = 0基页 - offset）
  <out>/figure_pages.md          清单：页号、印刷页、字数、原因、备注
--dry-run 只出清单不渲染截图；--pdf 指定原书（缺省当前目录 *.pdf）。
"""
import sys, io, os, re, json, glob, argparse, statistics

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

API_GLOB = os.path.join('work', 'api', '**', 'p*.json')
PDF_GLOB = '*.pdf'
IMAGE_LABEL = re.compile(r'image|figure|picture|chart|photo|illustration', re.I)
FULL_PAGE = 0.92


def collect_pages():
    """返回 {0基页号: {'chars': 字数, 'layout_hits': [备注,...], 'files': [..]}}"""
    pages = {}
    for fp in glob.glob(API_GLOB, recursive=True):
        m = re.match(r'p(\d+)(_[LR])?\.json', os.path.basename(fp))
        if not m:
            continue
        p = int(m.group(1))
        rec = pages.setdefault(p, {'chars': 0, 'layout_hits': [], 'files': []})
        rec['files'].append(fp)
        try:
            data = json.load(open(fp, encoding='utf-8'))
        except Exception:
            continue
        for b in data:
            if 'md' in b:
                rec['chars'] += len(b['md'])
            if 'layout' in b:
                hit, note = scan_layout(b['layout'])
                if hit:
                    rec['layout_hits'].append(note)
    return pages


def _walk(obj, path='', keyname=''):
    """递归遍历 dict/list，yield (keypath, value)。bbox 类键下的数字列表整体产出。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from _walk(v, path + '.' + k if path else k, k)
    elif isinstance(obj, list):
        if re.search(r'bbox|poly|position|bound', keyname, re.I):
            try:
                nums = [float(x) for x in obj]
                yield path, ('numlist', nums)
                return
            except (TypeError, ValueError):
                pass
        for i, v in enumerate(obj):
            yield from _walk(v, '%s[%d]' % (path, i), keyname)
    else:
        yield path, obj


def scan_layout(layout):
    """在未知结构的 layout 块中找 image 类标签；返回 (是否命中, 备注)。"""
    labels = []
    bboxes = []
    for path, v in _walk(layout):
        if isinstance(v, str) and IMAGE_LABEL.search(v):
            labels.append('%s=%s' % (path, v[:40]))
        if isinstance(v, tuple) and v[0] == 'numlist' and 4 <= len(v[1]) <= 8:
            nums = v[1]
            if all(0 <= x <= 1.01 for x in nums[:4]):
                bboxes.append(nums[:4])
    if not labels:
        return False, ''
    if bboxes:
        for b in bboxes:
            w = abs(b[2] - b[0])
            h = abs(b[3] - b[1])
            if w < FULL_PAGE and h < FULL_PAGE:
                return True, '；'.join(labels[:3]) + ' bbox=%s' % [round(x, 2) for x in b]
        return True, '；'.join(labels[:3]) + '（疑似整页背景块）'
    return True, '；'.join(labels[:3])


def main():
    ap = argparse.ArgumentParser(description='插图/版式页候选整页截图')
    ap.add_argument('--mode', required=True, choices=['auto', 'blank', 'layout'])
    ap.add_argument('--out', default=os.path.join('work', 'figure_pages'))
    ap.add_argument('--dpi', type=int, default=300)
    ap.add_argument('--pdf', default=None)
    ap.add_argument('--offset', type=int, default=19, help='印刷页 = 0基页 - offset')
    ap.add_argument('--ratio', type=float, default=0.5, help='auto 模式：字数 < 中位数×ratio')
    ap.add_argument('--min-len', type=int, default=0, help='blank 模式阈值')
    ap.add_argument('--dry-run', action='store_true', help='只出清单，不渲染截图')
    args = ap.parse_args()

    pages = collect_pages()
    if not pages:
        print('未找到 OCR 缓存（%s）。' % API_GLOB)
        sys.exit(1)

    counts = [r['chars'] for r in pages.values()]
    med = statistics.median(counts)
    mean = statistics.mean(counts)

    cands = []
    for p in sorted(pages):
        r = pages[p]
        reason = ''
        note = ''
        if args.mode == 'auto':
            if r['chars'] < med * args.ratio:
                reason = 'auto'
        elif args.mode == 'blank':
            if r['chars'] <= args.min_len:
                reason = 'blank'
        else:
            if r['layout_hits']:
                reason = 'layout'
                note = r['layout_hits'][0]
        if reason:
            cands.append((p, r['chars'], reason, note))

    print('全书缓存页数 %d；字数均值 %.0f、中位数 %.0f。' % (len(pages), mean, med))
    print('候选页 %d 页（mode=%s）：' % (len(cands), args.mode))
    lines = ['# 插图/版式页候选清单（mode=%s）' % args.mode,
             '',
             '全书缓存页数 %d；字数均值 %.0f、中位数 %.0f。' % (len(pages), mean, med),
             '',
             '| 0基页 | 印刷页 | 字数 | 原因 | 备注 |',
             '|---|---|---|---|---|']
    for p, chars, reason, note in cands:
        printed = p - args.offset
        lines.append('| %d | %d | %d | %s | %s |' % (p, printed, chars, reason, note))
        print('  p%d (印刷 %d)  字数 %d  [%s] %s' % (p, printed, chars, reason, note))
    lines.append('')
    lines.append('使用：打开同目录 PNG 手动裁出插图；auto 模式噪声较多时把 --ratio 调小重跑。')
    manifest = '\n'.join(lines)

    if args.dry_run:
        print('--dry-run：未渲染截图、未写清单。')
        return

    os.makedirs(args.out, exist_ok=True)
    with open(os.path.join(args.out, 'figure_pages.md'), 'w', encoding='utf-8') as f:
        f.write(manifest)

    import fitz
    pdf_path = args.pdf
    if not pdf_path:
        cand = glob.glob(PDF_GLOB)
        pdf_path = cand[0] if cand else None
    if not pdf_path or not os.path.exists(pdf_path):
        print('未找到 PDF（--pdf 指定），只写了清单，未渲染截图。')
        return
    doc = fitz.open(pdf_path)
    for p, chars, reason, note in cands:
        if p >= len(doc):
            print('页号越界：', p)
            continue
        fp = os.path.join(args.out, 'p%d_printed%d.png' % (p, p - args.offset))
        pix = doc[p].get_pixmap(dpi=args.dpi)
        pix.save(fp)
        print('rendered', fp)
    print('完成：清单与截图写入 %s' % args.out)


if __name__ == '__main__':
    main()
