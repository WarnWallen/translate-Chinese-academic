"""表格类学术书 OCR 源文组装器（样板探测 + 批量组装）

样板先行：先用 --probe 对 1-2 页生成体例卡 work/probe/probe.json，
再按体例卡批量组装。组装迭代应交给 assembler 子代理，主模型只看最终报告。

用法：
  python assemble_table_book.py --pdf 书.pdf --pages 0-1 --probe
  python assemble_table_book.py --pdf 书.pdf --pages 0-30 --offset 627 \
      --api work/api_qk --out work/src --chunks 0-4,5-15,16-27 \
      [--spec work/probe/probe.json] [--crop-y0 520] [--note-marker 'mark'|'leadnum']

约定：
- API 缓存：<api>/p{i}_L.json，json[0].md = 干净 OCR（HTML 表+$ ^{n} $ 上标），
  json[0].layout.prunedResult.parsing_res_list = 版面块（含 footnote/text/title 块及 bbox）
- 页底裁剪缓存：<api>_bl/p{i}_BL.json、<api>_br/p{i}_BR.json（左/右栏，用于脚注补缺）
- 锚点 printed = pdf_idx + offset（offset 由 probe 推定）
"""
import sys, io, os, json, re, argparse, difflib
import fitz

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ANCHOR = re.compile(r'^<!-- p\.(\d+) -->\s*$', re.M)
SUP = re.compile(r'<sup>(\d+)</sup>')
NOTE = re.compile(r'^\[\^(\d+)\]:', re.M)
MARK = re.compile(r'\$\s*\^\s*\{\s*(\d+)\s*\}\s*\$')
LEADNUM = re.compile(r'^[^A-Za-z0-9]*\s*(\d{1,3})\s*[A-Za-z\u201c]')

DEFAULT_COLS = [
    # (name, lo, hi, rowstart, pattern_or_None)
    ('YEAR', 0, 82, True, r'^\[?\d{3,4}\]?[!?]?\d?$|^N\.?\s?D\.?$|^\d{3,4}/\d{1,2}$'),
    ('MONTH', 82, 115, True, r'^\d{1,2}(-\d{1,2})?[!?]?\d?$'),
    ('LS 30', 82, 255, False, None),
    ('ADD', 255, 400, False, None),
    ('NON', 400, 10 ** 9, False, None),
]


# ---------- 文本层 ----------
def textlayer_lines(pdf, page):
    d = fitz.open(pdf)
    lines = []
    for b in d[page].get_text('dict')['blocks']:
        for l in b.get('lines', []):
            t = ''.join(s['text'] for s in l['spans']).strip()
            if t:
                lines.append((l['bbox'][1], l['bbox'][0], t))
    lines.sort()
    return lines


def clean(t):
    return re.sub(r'\s+', ' ', t).strip()


# ---------- API 缓存 ----------
def api_md(api, page):
    fp = os.path.join(api, f'p{page}_L.json')
    if not os.path.exists(fp):
        return None
    return json.load(open(fp, encoding='utf-8'))[0].get('md', '')


def api_layout(api, page):
    fp = os.path.join(api, f'p{page}_L.json')
    if not os.path.exists(fp):
        return None
    js = json.load(open(fp, encoding='utf-8'))
    lay = js[0].get('layout') or {}
    return lay.get('prunedResult') or lay


def api_tables(api, page):
    """md 中所有 HTML 表 → [行[单元格]]（含表头行）"""
    md = api_md(api, page) or ''
    out = []
    for m in re.finditer(r'<table.*?</table>', md, re.S):
        rows = []
        for tr in re.findall(r'<tr.*?</tr>', m.group(0), re.S):
            cells = [re.sub(r'<[^>]+>', '', c).strip() for c in re.findall(r'<td.*?</td>', tr, re.S)]
            rows.append([clean(c) for c in cells])
        out.append(rows)
    return out


def api_titles(api, page, skip_pat=r'continued'):
    lay = api_layout(api, page)
    titles = []
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] in ('paragraph_title', 'figure_title'):
                c = clean((b.get('block_content') or '').replace('\n', ' '))
                if skip_pat and re.search(skip_pat, c, re.I):
                    continue
                c = re.sub(r'^QAR[A-Z\u0100-\u017F]*-KHIT[A-Z\u0100-\u017F]*\.?\s*', '', c)  # 去页眉前缀
                titles.append(c)
    return titles


def table_bottom_px(api, page):
    lay = api_layout(api, page)
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] == 'table':
                return b['block_bbox'][3]
    return None


def header_bottom_pt(pdf, page):
    lines = textlayer_lines(pdf, page)
    for y, x0, t in lines:
        if t == 'YEAR' or (t == 'DATE' and x0 < 120):
            return max(y2 for y2, x2, t2 in lines if abs(y2 - y) < 8)
    return None


# ---------- 主表行重建 ----------
def merge_fragments(lines, cols):
    """同一印刷行的片段按 y 带（Δy<1.0）合并（同列才并）"""
    def col_of(x0, t):
        for name, lo, hi, rs, pat in cols:
            if lo <= x0 < hi:
                if pat and re.match(pat, t.replace('!', '').replace('?', '')):
                    return name
                if pat is None:
                    return name
        for name, lo, hi, rs, pat in cols:  # 兜底：最后一个无 pattern 的区间
            if pat is None and lo <= x0 < hi:
                return name
        return cols[-1][0]

    out = []
    i = 0
    while i < len(lines):
        y, x0, t = lines[i]
        col = col_of(x0, t)
        j = i + 1
        while j < len(lines) and lines[j][0] - y < 1.0:
            if col_of(lines[j][1], lines[j][2]) == col:
                t += ' ' + lines[j][2]
            else:
                break
            j += 1
        out.append((y, x0, t))
        i = j
    return out


def build_rows(pdf, page, cols, header_bottom, t_bottom_pt, titles=()):
    lines = merge_fragments(textlayer_lines(pdf, page), cols)
    rows = []
    for y, x0, t in lines:
        if header_bottom is not None and y <= header_bottom + 2:
            continue
        if t_bottom_pt is not None and y > t_bottom_pt - 3:
            continue
        if re.fullmatch(r'[\s eE]*', t):
            continue
        if any(t.startswith(tt[:12]) for tt in titles if tt):
            continue
        col = None
        for name, lo, hi, rs, pat in cols:
            if lo <= x0 < hi:
                if pat and re.match(pat, t.replace('!', '').replace('?', '')):
                    col = name
                    break
                if pat is None:
                    col = name
                    break
        if col is None:
            col = cols[-1][0]
        starts = any(name == col and rs for name, lo, hi, rs, pat in cols)
        if starts and (not rows or y - rows[-1][0] > 14):
            rows.append([y, {c[0]: '' for c in cols}])
        if not rows:
            rows.append([y, {c[0]: '' for c in cols}])
        rows[-1][1][col] = clean(rows[-1][1][col] + ' ' + t)
    return [r[1] for r in rows]


def align_api(rows, api_rows):
    """行序对齐（窗口匹配），返回与 rows 等长的 api 行列表（可为 None）"""
    used, out = set(), []
    for i, r in enumerate(rows):
        text = ' '.join(v for v in r.values() if v)[:90].lower()
        best, best_s = None, 0.35
        for j in range(max(0, i - 1), min(len(api_rows), i + 3)):
            if j in used:
                continue
            atext = ' '.join(c for c in api_rows[j] if c)[:90].lower()
            if not atext:
                continue
            s = difflib.SequenceMatcher(None, text, atext).ratio()
            if s > best_s:
                best, best_s = j, s
        if best is not None:
            used.add(best)
            out.append(api_rows[best])
        else:
            out.append(None)
    return out


def merge_same_shape(rows, api_cells, issues, page):
    """非空单元格数相同 → 贪心按相似度以 API 文本替换（修乱码/列错位）"""
    for i, r in enumerate(rows):
        ac = api_cells[i]
        if ac is None:
            continue
        tl_nz = [c for c in r if r[c]]
        ac_nz = [c for c in ac if c]
        if len(tl_nz) != len(ac_nz):
            issues.append(('row-shape-diff', page, i, 'tl=%d api=%d' % (len(tl_nz), len(ac_nz)),
                           ' | '.join(tl_nz)[:60], ' | '.join(ac_nz)[:60]))
            continue
        used = set()
        for col in r:
            if not r[col]:
                continue
            best_s, best_ci = -1, -1
            for ci, c in enumerate(ac_nz):
                if ci in used:
                    continue
                s = difflib.SequenceMatcher(None, r[col][:60].lower(), c[:60].lower()).ratio()
                if s > best_s:
                    best_s, best_ci = s, ci
            if best_ci >= 0:
                r[col] = ac_nz[best_ci]
                used.add(best_ci)


# ---------- 页底注重建 ----------
def layout_bottom_blocks(api, page, y_cut_px=None):
    lay = api_layout(api, page)
    tbl_bottom = None
    for b in lay.get('parsing_res_list', []):
        if b['block_label'] == 'table':
            tbl_bottom = b['block_bbox'][3]
    blocks = []
    for b in lay.get('parsing_res_list', []):
        if b['block_label'] in ('footnote', 'text'):
            x0, y0, x1, y1 = b['block_bbox']
            if tbl_bottom and y0 < tbl_bottom + 2:
                continue
            if y_cut_px and y0 < y_cut_px:
                continue
            blocks.append((y0, x0, y1, (b.get('block_content') or '').strip()))
    return blocks


def crop_bottom_blocks(api, page, tag, crop_y0_pt=520):
    d = api + ('_bl' if tag == 'bl' else '_br')
    fp = os.path.join(d, f'p{page}_{tag.upper()}.json')
    if not os.path.exists(fp):
        return []
    js = json.load(open(fp, encoding='utf-8'))
    lay = js[0].get('layout') or {}
    pr = lay.get('prunedResult') or lay
    off = int(crop_y0_pt * 300 / 72)
    tbl_bottom = table_bottom_px(api, page)
    out = []
    for b in pr.get('parsing_res_list', []):
        if b['block_label'] in ('footnote', 'text'):
            py0 = b['block_bbox'][1] + off
            py1 = b['block_bbox'][3] + off
            if tbl_bottom and py0 < tbl_bottom + 2:
                continue
            out.append((py0, b['block_bbox'][0], py1, (b.get('block_content') or '').strip()))
    return out


def api_footnote_text(api, page, marker):
    md = api_md(api, page) or ''
    i = md.find('</table>')
    tail = md[i + 8:] if i >= 0 else ''
    out, cur = {}, None
    for para in tail.split('\n'):
        p = clean(para)
        if not p:
            continue
        m = (MARK if marker == 'mark' else LEADNUM).search(p)
        if m:
            cur = int(m.group(1))
            out[cur] = p
        elif cur is not None:
            out[cur] += ' ' + p
    return out


def build_footnotes(api, page, carry, marker='mark', crop_y0_pt=520):
    blocks = layout_bottom_blocks(api, page)
    crop_bl = crop_bottom_blocks(api, page, 'bl', crop_y0_pt)
    crop_br = crop_bottom_blocks(api, page, 'br', crop_y0_pt)

    def dedupe(base, extras):
        out = list(base)
        for c in extras:
            dup = False
            for b in out:
                if abs(b[0] - c[0]) < 30:
                    a, d = clean(b[3])[:40].lower(), clean(c[3])[:40].lower()
                    if a and d and difflib.SequenceMatcher(None, a, d).ratio() > 0.6:
                        dup = True
                        break
                ov = min(b[2], c[2]) - max(b[0], c[0])
                span = max(b[2] - b[0], c[2] - c[0])
                if span > 0 and ov > span * 0.25:
                    dup = True
                    break
            if not dup:
                out.append(c)
        return out

    if blocks:
        xs = sorted(set(b[1] for b in blocks))
        groups = []
        for x in xs:
            if groups and x - groups[-1][-1] <= 40:
                groups[-1].append(x)
            else:
                groups.append([x])
        centers = [sum(g) / len(g) for g in groups]
        split = (centers[0] + centers[1]) / 2 if len(centers) > 1 else 1240
        left = sorted(dedupe([b for b in blocks if b[1] < split], crop_bl), key=lambda b: b[0])
        right = sorted(dedupe([b for b in blocks if b[1] >= split], crop_br), key=lambda b: b[0])
    else:
        api_txt = api_footnote_text(api, page, marker)
        if api_txt:
            foots = [[n, t] for n, t in sorted(api_txt.items())]
            return foots, foots[-1] if foots else carry
        left = sorted(crop_bl, key=lambda b: b[0])
        right = sorted(crop_br, key=lambda b: b[0])
        if not left and not right:
            return [], carry

    regex = MARK if marker == 'mark' else LEADNUM
    foots, cur = [], carry
    for y, x, y1, t in left:
        m = regex.search(t[:30])
        if m:
            cur = [int(m.group(1)), t, [y, y1]]
            foots.append(cur)
        elif cur:
            cur[1] += ' ' + t
            if len(cur) == 2:
                cur.append([y, y1])
            else:
                cur[2][1] = y1
    for y, x, y1, t in right:
        m = regex.search(t[:30])
        if m:
            cur = [int(m.group(1)), t, [y, y1]]
            foots.append(cur)
            continue
        target = None
        for f in foots:
            if f[2] and f[2][0] - 4 <= y <= f[2][1] + 4:
                target = f
                break
        if target is None:
            target = cur
        if target:
            target[1] += ' ' + t
    return [[f[0], f[1]] for f in foots], cur


# ---------- 样板探测 ----------
def probe(pdf, pages, api):
    info = {}
    p0 = pages[0]
    lines = textlayer_lines(pdf, p0)
    # 页偏移：版面 number 块
    lay = api_layout(api, p0)
    offset = None
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] == 'number':
                try:
                    offset = int(b['block_content']) - p0
                except ValueError:
                    pass
                break
    info['offset'] = offset
    # 表头底
    hb = None
    for y, x0, t in lines:
        if t == 'YEAR' or ('DATE' in t and x0 < 120):
            hb = max(y2 for y2, x2, t2 in lines if abs(y2 - y) < 8)
            break
    info['header_bottom_pt'] = round(hb, 1) if hb else None
    # 表底
    tbp = table_bottom_px(api, p0)
    info['table_bottom_px'] = tbp
    # 栏聚类
    tbl = [l for l in lines if (hb is None or l[0] > hb + 2) and (tbp is None or l[0] <= tbp * 72 / 300 - 3)
           and not re.fullmatch(r'[\s eE]*', l[2])]
    xs = sorted(set(round(x0) for _, x0, _ in tbl))
    groups = []
    for x in xs:
        if groups and x - groups[-1][-1] <= 22:
            groups[-1].append(x)
        else:
            groups.append([x])
    centers = [round(sum(g) / len(g)) for g in groups]
    info['x0_clusters'] = centers
    # 上标方案
    md = api_md(api, p0) or ''
    info['sup'] = 'mark' if MARK.search(md) else 'leadnum'
    return info


def probe_card(info, pages):
    lines = ['# 体例卡（样板探测）', '']
    lines.append('- 探测页：%s' % pages)
    lines.append('- 页偏移 offset（printed = idx + offset）：%s' % info.get('offset'))
    lines.append('- 表头底 y：%s pt；表底 y1：%s px（API 版面块）' % (info.get('header_bottom_pt'), info.get('table_bottom_px')))
    lines.append('- 栏 x0 聚类：%s' % info.get('x0_clusters'))
    lines.append('- 上标方案：%s' % info.get('sup'))
    lines.append('- 默认五栏推断（请按实际页面校对）：')
    for name, lo, hi, rs, pat in DEFAULT_COLS:
        lines.append('  - %-6s x0 ∈ [%s, %s) %s' % (name, lo, hi, '（行首，pattern=%s）' % pat if rs else ''))
    lines.append('')
    lines.append('## 使用（批量组装）')
    lines.append('python scripts/assemble_table_book.py --pdf 书.pdf --pages 起-止 --offset N '
                 '--api work/api_qk --out work/src --chunks 0-4,5-15,... [--note-marker mark|leadnum]')
    return '\n'.join(lines)


# ---------- 批量 ----------
def parse_chunks(s):
    out = []
    for part in s.split(','):
        a, _, b = part.partition('-')
        out.append((int(a), int(b) if b else int(a)))
    return out


def batch(pdf, pages, offset, api, out_dir, chunks, marker, crop_y0_pt, skip_pages=()):
    os.makedirs(out_dir, exist_ok=True)
    acc = {k: [] for k in range(len(chunks))}
    issues = []
    selfcheck = []
    carry = None
    for p in pages:
        if p in skip_pages:
            issues.append(('skipped-page', p, '(手工组装的页面)'))
            continue
        k = next((i for i, (a, b) in enumerate(chunks) if a <= p <= b), len(chunks) - 1)
        out = acc[k]
        titles = api_titles(api, p)
        hb = header_bottom_pt(pdf, p)
        tbp = table_bottom_px(api, p)
        rows = build_rows(pdf, p, DEFAULT_COLS, hb, tbp * 72 / 300 if tbp else None, titles)
        api_rs = api_tables(api, p)
        api_rows = []
        for tab in api_rs:
            if tab and 'YEAR' in tab[0][0].upper():
                api_rows = tab[1:]
            elif tab:
                api_rows = tab
        api_cells = align_api(rows, api_rows)
        merge_same_shape(rows, api_cells, issues, p)
        out.append('<!-- p.%d -->' % (p + offset))
        for t in titles:
            out.append('## ' + t)
        out.append('')
        if rows:
            cols = [c[0] for c in DEFAULT_COLS]
            out.append('| ' + ' | '.join(cols) + ' |')
            out.append('|' + '---|' * len(cols))
            for r in rows:
                out.append('| ' + ' | '.join(r[c].replace('|', '/') for c in cols) + ' |')
        out.append('')
        foots, carry = build_footnotes(api, p, carry, marker, crop_y0_pt)
        if foots:
            out.append('')
            for n, t in foots:
                out.append('**[%d]** %s' % (n, t))
            out.append('')
        # 自检：本页上标 vs 本页注号（脚注不按页配，此处只记录）
        seg = '\n'.join(out[-12:])
        selfcheck.append((p, len(rows), len(api_rows), foots and foots[-1][0]))
        if len(api_rows) != len(rows):
            issues.append(('api-row-count-diff', p, 'tl=%d api=%d' % (len(rows), len(api_rows))))
    for k in range(len(chunks)):
        fp = os.path.join(out_dir, 'chunk%d.md' % k)
        open(fp, 'w', encoding='utf-8').write('\n'.join(acc[k]))
        print('written', fp, len(acc[k]), 'lines')
    with open(os.path.join(out_dir, 'issues.md'), 'w', encoding='utf-8') as f:
        f.write('# 组装问题清单\n\n')
        for it in issues:
            f.write('- %s\n' % (it,))
    with open(os.path.join(out_dir, 'selfcheck.md'), 'w', encoding='utf-8') as f:
        f.write('# 自检报告\n\n| 页 | 重建行数 | API 行数 | 页底注末号 |\n|---|---|---|---|\n')
        for p, nr, na, fn in selfcheck:
            f.write('| %d | %d | %d | %s |\n' % (p, nr, na, fn))
    print('issues:', len(issues), '->', os.path.join(out_dir, 'issues.md'))


def main():
    ap = argparse.ArgumentParser(description='表格类学术书 OCR 源文组装器')
    ap.add_argument('--pdf', required=True)
    ap.add_argument('--pages', required=True)
    ap.add_argument('--probe', action='store_true')
    ap.add_argument('--offset', type=int, default=0)
    ap.add_argument('--api', default='work/api_qk')
    ap.add_argument('--out', default='work/src')
    ap.add_argument('--chunks', default='0-999')
    ap.add_argument('--note-marker', default='mark', choices=['mark', 'leadnum'])
    ap.add_argument('--crop-y0', type=float, default=520.0)
    ap.add_argument('--skip-pages', default='', help='逗号分隔的 0 基页号，跳过（手工组装页）')
    args = ap.parse_args()

    pages = []
    for part in args.pages.split(','):
        a, _, b = part.partition('-')
        pages.extend(range(int(a), int(b) + 1) if b else [int(a)])
    skip = {int(x) for x in args.skip_pages.split(',') if x}

    if args.probe:
        info = probe(args.pdf, pages, args.api)
        os.makedirs(os.path.join(args.out, '..', 'probe'), exist_ok=True)
        fp = os.path.join(args.out, '..', 'probe', 'probe.json')
        json.dump(info, open(fp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        open(os.path.join(args.out, '..', 'probe', 'probe.md'), 'w', encoding='utf-8') \
            .write(probe_card(info, pages))
        print('体例卡 ->', os.path.abspath(fp))
        print(probe_card(info, pages))
    else:
        batch(args.pdf, pages, args.offset, args.api, args.out,
              parse_chunks(args.chunks), args.note_marker, args.crop_y0, skip)


if __name__ == '__main__':
    main()
