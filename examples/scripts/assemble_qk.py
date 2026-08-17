import sys, io, os, json, re, difflib
import fitz
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ROOT = r'<项目根目录>'
PDF = os.path.join(ROOT, '辽代社会史 - 节选.pdf')
API = os.path.join(ROOT, 'work', 'api_qk')
OUT = os.path.join(ROOT, 'work', 'src')
os.makedirs(OUT, exist_ok=True)
OFFSET = 627

YEAR_RE = re.compile(r'^\[?\d{3,4}\]?[!?]?\d?$|^N\.?\s?D\.?$|^\d{3,4}/\d{1,2}$')
MONTH_RE = re.compile(r'^\d{1,2}(-\d{1,2})?[!?]?\d?$')
MARK = re.compile(r'\$\s*\^\s*\{\s*(\d+)\s*\}\s*\$')
TL_FN = re.compile(r'^[^A-Za-z0-9]*\s*(\d{1,3})\s*[A-Za-z“]')

def textlayer_lines(page):
    d = fitz.open(PDF)
    lines = []
    for b in d[page].get_text('dict')['blocks']:
        for l in b.get('lines', []):
            t = ''.join(s['text'] for s in l['spans']).strip()
            if t:
                lines.append((l['bbox'][1], l['bbox'][0], t))
    lines.sort()
    return lines

def api_md(page):
    fp = os.path.join(API, f'p{page}_L.json')
    if not os.path.exists(fp):
        return None
    return json.load(open(fp, encoding='utf-8'))[0].get('md', '')

def api_layout(page):
    fp = os.path.join(API, f'p{page}_L.json')
    if not os.path.exists(fp):
        return None
    js = json.load(open(fp, encoding='utf-8'))
    lay = js[0].get('layout') or {}
    return lay.get('prunedResult') or lay

def api_titles(page):
    lay = api_layout(page)
    titles = []
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] in ('paragraph_title', 'figure_title'):
                c = (b.get('block_content') or '').strip().replace('\n', ' ')
                if 'continued' in c.lower():
                    continue
                c = re.sub(r'^QAR[ĀA]-KHIT[ĀA]Y\.?\s*', '', c)
                titles.append(c)
    return titles

def api_table_rows(page):
    md = api_md(page) or ''
    m = re.search(r'<table.*?</table>', md, re.S)
    if not m:
        return []
    rows = []
    for tr in re.findall(r'<tr.*?</tr>', m.group(0), re.S):
        cells = [re.sub(r'<[^>]+>', '', c).strip() for c in re.findall(r'<td.*?</td>', tr, re.S)]
        rows.append([re.sub(r'\s+', ' ', c) for c in cells])
    if rows and 'YEAR' in rows[0][0].upper():
        rows = rows[1:]
    return rows

def align_api(rows, api_rows):
    used = set()
    out = []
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

def tbl_bottom_pt(page):
    lay = api_layout(page)
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] == 'table':
                return b['block_bbox'][3] * 72 / 300
    return None

def header_bottom_pt(lines):
    for y, x0, t in lines:
        if t == 'YEAR':
            return max(y2 for y2, x2, t2 in lines if abs(y2 - y) < 8)
    return None

def clean(t):
    return re.sub(r'\s+', ' ', t).strip()

def assign_col(x0, t):
    if x0 < 82:
        return 'YEAR'
    if x0 < 115 and MONTH_RE.match(t.replace('!', '').replace('?', '')):
        return 'MONTH'
    if x0 < 255:
        return 'LS'
    if x0 < 400:
        return 'ADD'
    return 'NON'

def merge_fragments(lines):
    """同一印刷行被拆成多个片段：按 y 带（Δy<1.0）合并同列相邻片段"""
    out = []
    i = 0
    while i < len(lines):
        y, x0, t = lines[i]
        col = assign_col(x0, t)
        j = i + 1
        while j < len(lines) and lines[j][0] - y < 1.0:
            y2, x2, t2 = lines[j]
            if assign_col(x2, t2) == col:
                t += ' ' + t2
            else:
                break
            j += 1
        out.append((y, x0, t))
        i = j
    return out

def build_rows(page):
    lines = textlayer_lines(page)
    bottom = tbl_bottom_pt(page)
    titles = api_titles(page)
    hb = header_bottom_pt(lines)
    rows = []
    for y, x0, t in merge_fragments(lines):
        if hb and y <= hb + 2:
            continue
        if bottom and y > bottom - 3:
            continue
        if re.fullmatch(r'[\s eE]*', t):
            continue
        if any(t.startswith(tt[:12]) for tt in titles if tt):
            continue
        col = assign_col(x0, t)
        starts = False
        if col == 'YEAR' and YEAR_RE.match(t.replace('!', '').replace('?', '')):
            starts = True
        elif col == 'MONTH':
            starts = True
        if starts and (not rows or y - rows[-1][0] > 14):
            rows.append([y, {'YEAR': '', 'MONTH': '', 'LS': '', 'ADD': '', 'NON': ''}])
        if not rows:
            rows.append([y, {'YEAR': '', 'MONTH': '', 'LS': '', 'ADD': '', 'NON': ''}])
        rows[-1][1][col] = clean(rows[-1][1][col] + ' ' + t)
    return [r[1] for r in rows]

def api_footnote_text(page):
    """md post-table paragraphs with markers -> dict num: text"""
    md = api_md(page) or ''
    i = md.find('</table>')
    tail = md[i + 8:] if i >= 0 else ''
    out = {}
    cur = None
    for para in tail.split('\n'):
        p = clean(para)
        if not p:
            continue
        m = MARK.search(p)
        if m:
            num = int(m.group(1))
            out[num] = p
            cur = num
        elif cur is not None:
            out[cur] += ' ' + p
    return out

def layout_bottom_blocks(page):
    lay = api_layout(page)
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
            t = (b.get('block_content') or '').strip()
            blocks.append((y0, x0, y1, t))
    if page == 30:
        blocks = [b for b in blocks if b[0] > 1860]
    return blocks

def crop_bottom_blocks(page, tag):
    d = {'bl': os.path.join(ROOT, 'work', 'api_qk_bl'),
         'br': os.path.join(ROOT, 'work', 'api_qk_br')}[tag]
    fp = os.path.join(d, f'p{page}_{tag.upper()}.json')
    if not os.path.exists(fp):
        return []
    js = json.load(open(fp, encoding='utf-8'))
    lay = js[0].get('layout') or {}
    pr = lay.get('prunedResult') or lay
    tbl_bottom = tbl_bottom_px(page)
    out = []
    for b in pr.get('parsing_res_list', []):
        if b['block_label'] in ('footnote', 'text'):
            py0 = b['block_bbox'][1] + 2167
            py1 = b['block_bbox'][3] + 2167
            if tbl_bottom and py0 < tbl_bottom + 2:
                continue
            t = (b.get('block_content') or '').strip()
            out.append((py0, b['block_bbox'][0], py1, t))
    return out

def tbl_bottom_px(page):
    lay = api_layout(page)
    if lay:
        for b in lay.get('parsing_res_list', []):
            if b['block_label'] == 'table':
                return b['block_bbox'][3]
    return None

def build_footnotes(page, carry):
    blocks = layout_bottom_blocks(page)
    crop_bl = crop_bottom_blocks(page, 'bl')
    crop_br = crop_bottom_blocks(page, 'br')

    def dedupe(base, extras):
        out = list(base)
        for c in extras:
            dup = False
            for b in out:
                if abs(b[0] - c[0]) < 30:
                    a = clean(b[3])[:40].lower()
                    d = clean(c[3])[:40].lower()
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
        api = api_footnote_text(page)
        if api:
            foots = [[n, t] for n, t in sorted(api.items())]
            return foots, foots[-1] if foots else carry
        left = sorted(crop_bl, key=lambda b: b[0])
        right = sorted(crop_br, key=lambda b: b[0])
        if not left and not right:
            return [], carry
    foots = []
    cur = carry
    for y, x, y1, t in left:
        m = MARK.search(t[:30])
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
        m = MARK.search(t[:30])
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

def main():
    chunks = {}
    carry = None
    for p in range(31):
        if p >= 28:
            continue
        k = 0 if p <= 4 else (1 if p <= 15 else 2)
        out = chunks.setdefault(k, [])
        titles = api_titles(p)
        rows = build_rows(p)
        api_rows = api_table_rows(p)
        api_cells = align_api(rows, api_rows)
        for i, r in enumerate(rows):
            ac = api_cells[i]
            if ac is not None:
                tl_nz = [c for c in ('YEAR', 'MONTH', 'LS', 'ADD', 'NON') if r[c]]
                ac_nz = [c for c in ac if c]
                if len(tl_nz) == len(ac_nz):
                    used = set()
                    for col in ('YEAR', 'MONTH', 'LS', 'ADD', 'NON'):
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
        out.append(f'<!-- p.{p + OFFSET} -->')
        for t in titles:
            out.append(f'## {t}')
        out.append('')
        if rows:
            out.append('| YEAR | MONTH | LS 30 | ADDITIONAL CHINESE SOURCES | NON-CHINESE SOURCES |')
            out.append('|---|---|---|---|---|')
            for r in rows:
                cells = [r[c].replace('|', '/') for c in ('YEAR', 'MONTH', 'LS', 'ADD', 'NON')]
                out.append('| ' + ' | '.join(cells) + ' |')
        out.append('')
        foots, carry = build_footnotes(p, carry)
        if foots:
            out.append('')
            for n, t in foots:
                out.append(f'**{n}.** {t}')
            out.append('')
    for k in range(3):
        fp = os.path.join(OUT, f'chunk{k}.md')
        open(fp, 'w', encoding='utf-8').write('\n'.join(chunks[k]))
        print('written', fp, len(chunks[k]), 'lines')

if __name__ == '__main__':
    main()
