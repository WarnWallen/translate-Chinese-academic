"""全书锚点与一致性自检（交付前回归工具）

用法：
  python scripts/check_anchors.py [--docx FILE] [--pdf FILE]

检查项：
  1. 每章锚点数量/范围（按内置页表）、序号非递减；
  2. 正文/尾注上标字母 ⊆ 该章词汇表字母；
  3. 锚点 ↔ PDF 页眉交叉校验（文本层质量参差，只报告不阻断）；
  4. DOCX 自检（页边码框数 == 锚点数、无残留注释、页码序列与 MD 一致）。
退出码：全部通过为 0，发现硬错误为 1。
"""
import sys, io, os, re, glob, json, zipfile, argparse
from lxml import etree

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import bookcfg

BASE = os.getcwd()

# 旧版内置页表（仅当项目没有 work/book_config.json 时兜底，勿用于新书）
LEGACY_CHAPTER_PAGES = [
    ('00_前言.md', ('vii', 'viii')),
    ('01_导论.md', (1, 26)),
    ('02_第一章_马端临.md', (27, 88)),
    ('03_第二章_法与春秋.md', (89, 151)),
    ('04_第三章_王恽.md', (152, 196)),
    ('05_第四章_朱熹与元代新儒学.md', (197, 231)),
    ('06_第五章_刘因.md', (232, 277)),
    ('07_第六章_吴澄.md', (278, 325)),
    ('08_第七章_浙东改革.md', (326, 374)),
    ('09_第八章_大都佛教.md', (375, 417)),
    ('10_第九章_中峰明本.md', (418, 477)),
    ('11_第十章_三教.md', (475, 512)),
    ('12_索引原文.md', (513, 546)),
]

ANCHOR = re.compile(r'<!-- p\.([0-9ivxlcdmIVXLCDM]+) -->')
ROMAN = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100, 'd': 500, 'm': 1000}


def roman_to_int(s):
    s = s.lower()
    total = 0
    for i, c in enumerate(s):
        v = ROMAN[c]
        if i + 1 < len(s) and ROMAN[s[i + 1]] > v:
            total -= v
        else:
            total += v
    return total


def page_val(p):
    return roman_to_int(p) if re.fullmatch(r'[ivxlcdm]+', p, re.I) else int(p)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--docx', default=None, help='合成 DOCX 路径（可选自检）')
    ap.add_argument('--pdf', default=None, help='原书 PDF 路径（可选页眉交叉）')
    ap.add_argument('--dir', default=None, help='译文 MD 目录（缺省 <cwd>/译文）')
    ap.add_argument('--config', default=None, help='book_config.json 路径（缺省自动找 work/）')
    ap.add_argument('--offset', type=int, default=None, help='页眉交叉的页偏移（缺省读配置，再缺省 19）')
    args = ap.parse_args()

    md_dir = args.dir or os.path.join(BASE, '译文')
    cfg = bookcfg.load(args.config)
    if cfg:
        known = {k: tuple(v) for k, v in (cfg.get('chapters') or {}).items()}
        offset = args.offset if args.offset is not None else cfg.get('offset', 19)
    else:
        known = dict(LEGACY_CHAPTER_PAGES)
        offset = args.offset if args.offset is not None else 19
        print('  [注意] 未找到 work/book_config.json，使用旧版内置页表（可能误报）')
    errors = 0
    anchor_seq = []   # (file, page_str) 全书顺序

    print('== 1. 锚点范围/数量 ==')
    for fn in sorted(os.listdir(md_dir)):
        if not fn.endswith('.md'):
            continue
        fp = os.path.join(md_dir, fn)
        t = open(fp, encoding='utf-8').read()
        pages = [m.group(1) for m in ANCHOR.finditer(t)]
        if not pages:
            print('  [注意] %s 没有任何锚点' % fn)
            continue
        vals = [page_val(p) for p in pages]
        status = []
        if fn in known:
            lo, hi = known[fn]
            lo_v = roman_to_int(lo) if isinstance(lo, str) else lo
            hi_v = roman_to_int(hi) if isinstance(hi, str) else hi
            out_of_range = [p for p, v in zip(pages, vals) if v < lo_v or v > hi_v]
            if out_of_range:
                status.append('超范围:%s' % out_of_range[:6])
                errors += 1
        nondec = [pages[i] for i in range(1, len(vals)) if vals[i] < vals[i - 1]]
        if nondec:
            status.append('非递增:%s' % nondec[:6])
            errors += 1
        print('  [%s] %s 锚点%d 首末 %s-%s %s'
              % ('通过' if not status else '错误', fn, len(pages), pages[0], pages[-1],
                 '; '.join(status)))
        anchor_seq.extend((fn, p) for p in pages)

    print('== 2. 正文上标 ⊆ 词汇表字母 ==')
    for fn in sorted(os.listdir(md_dir)):
        if not fn.endswith('.md'):
            continue
        fp = os.path.join(md_dir, fn)
        t = open(fp, encoding='utf-8').read()
        gi = t.find('词汇表')
        if gi < 0:
            continue
        body = t[:gi]
        gloss = t[gi:]
        body_letters = set(re.findall(r'<sup>([a-z]{1,3})</sup>', body))
        gloss_letters = set(re.findall(r'^- ([a-z]{1,3})\.', gloss, re.M))
        missing = sorted(body_letters - gloss_letters)
        if missing:
            print('  [错误] %s 正文用了词汇表没有的字母: %s' % (fn, missing))
            errors += 1
        else:
            print('  [通过] %s' % fn)

    print('== 3. 锚点 ↔ PDF 页眉交叉（仅报告） ==')
    pdf_path = args.pdf
    if not pdf_path:
        cand = glob.glob(os.path.join(BASE, '*.pdf'))
        pdf_path = cand[0] if cand else None
    if pdf_path and os.path.exists(pdf_path):
        import fitz
        doc = fitz.open(pdf_path)
        checked = 0
        unreadable = 0
        for fn, p in anchor_seq:
            v = page_val(p)
            if v < 1:
                continue
            idx = v + offset
            if idx >= len(doc):
                print('  [注意] %s p.%s 超出 PDF 页数' % (fn, p))
                continue
            txt = doc[idx].get_text()
            if str(v) not in txt:
                unreadable += 1
                if unreadable <= 10:
                    print('  [注意] %s p.%s 页眉未见页码（文本层可能残缺）' % (fn, p))
            checked += 1
        print('  交叉校验 %d 页，其中 %d 页文本层未含页码（多为扫描残缺，供人工抽查）'
              % (checked, unreadable))
    else:
        print('  [跳过] 未找到 PDF')

    print('== 4. DOCX 自检 ==')
    docx_path = args.docx or os.path.join(BASE, cfg.get('docx', '中译本.docx'))
    if os.path.exists(docx_path):
        z = zipfile.ZipFile(docx_path)
        xml = z.read('word/document.xml').decode('utf-8')
        root = etree.fromstring(xml.encode('utf-8'))
        W = '{http://schemas.openxmlformats.org/wordprocessingml/2006/main}'
        box_nums = []
        for tb in root.findall('.//' + W + 'txbxContent'):
            box_nums.append(''.join(t.text or '' for t in tb.iter(W + 't')).strip())
        md_pages = [p for _, p in anchor_seq]
        problems = []
        if len(box_nums) != len(md_pages):
            problems.append('页边码数 %d != 锚点数 %d' % (len(box_nums), len(md_pages)))
        if xml.count('&lt;!--') > 0:
            problems.append('残留注释文本 %d 处' % xml.count('&lt;!--'))
        if box_nums != md_pages:
            problems.append('页边码序列与 MD 锚点序列不一致')
        if problems:
            print('  [错误]', '; '.join(problems))
            errors += 1
        else:
            print('  [通过] %d 处页边码与锚点一一对应，无残留注释' % len(box_nums))
    else:
        print('  [跳过] 未找到', docx_path)

    print()
    if errors:
        print('结果：发现 %d 项硬错误。' % errors)
        sys.exit(1)
    print('结果：全部通过。')


if __name__ == '__main__':
    main()
