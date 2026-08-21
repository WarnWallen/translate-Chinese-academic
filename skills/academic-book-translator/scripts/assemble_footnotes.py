import sys, io, os, json, re, argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

# 上标标记（正文与脚注块通用）
SUP = re.compile(r'\$\s*\^\s*\{?\{?\[?(\d+)\]?\}?\}?\s*\$')
BLOCK_LEAD_DIGIT = re.compile(r'^(\d{1,3})\s')
ROMAN = {22: 'xxii', 21: 'xxi', 20: 'xx', 19: 'xix', 18: 'xviii', 17: 'xvii',
         16: 'xvi', 15: 'xv', 14: 'xiv', 13: 'xiii', 12: 'xii', 11: 'xi',
         10: 'x', 9: 'ix', 8: 'viii', 7: 'vii', 6: 'vi', 5: 'v', 4: 'iv',
         3: 'iii', 2: 'ii', 1: 'i'}


def printed(p, offset, roman_front):
    """0基页号 → 印刷页号（前 roman_front 页为罗马数字，其余 = 0idx - offset）。"""
    if roman_front and p <= roman_front:
        return ROMAN.get(p, str(p))
    v = p - offset
    return ROMAN.get(v, str(v)) if v <= 0 else str(v)


def build_truth(pdf_path, pages, y_floor):
    """文本层真值表：每页脚注注号 = 字号 ≤6.5pt 的数字 span（正文上标为 7pt，可区分）。
    y_floor 用于排除页底水印条（如 Cambridge Core 页脚）。"""
    import fitz
    d = fitz.open(pdf_path)
    truth = {}
    for p in pages:
        nums = []
        for blk in d[p].get_text('dict')['blocks']:
            if blk.get('type') != 0:
                continue
            for ln in blk['lines']:
                for s in ln['spans']:
                    if not s['text'].strip().isdigit():
                        continue
                    if s['bbox'][1] <= y_floor and s['size'] <= 6.5:
                        nums.append(int(s['text'].strip()))
        if nums:
            truth[p] = nums
    return truth


def load_page(api_dir, p, tag):
    fp = os.path.join(api_dir, 'p%d%s.json' % (p, tag))
    if not os.path.exists(fp):
        return None
    res = json.load(open(fp, encoding='utf-8'))
    md_parts, fn_blocks, number, has_image = [], [], None, False
    for b in res:
        if 'md' in b and b['md']:
            md_parts.append(b['md'])
        for fn in b.get('footnotes') or []:
            fn_blocks.append((fn.get('y', 0), fn.get('text', '').strip()))
        lay = b.get('layout') or {}
        pr = lay.get('prunedResult') or {}
        for blk in (pr.get('parsing_res_list') or []):
            label = blk.get('block_label')
            if label == 'footnote':
                y0 = (blk.get('block_bbox') or [0, 0])[1]
                fn_blocks.append((y0, blk.get('block_content', '').strip()))
            elif label == 'number' and number is None:
                number = blk.get('block_content', '').strip()
            elif label in ('image', 'table'):
                has_image = True
    fn_blocks.sort(key=lambda x: x[0])
    md = '\n\n'.join(x.strip() for x in md_parts if x.strip()).strip()
    md = SUP.sub(r'$ ^{\1} $', md)
    # md 首/尾嵌入的脚注文本（模型偶尔把脚注并入正文 markdown）→ 抽出为片段
    embedded = []
    segs = md.split('\n\n')
    if segs and SUP.match(segs[-1].strip()):
        seg = segs.pop().strip()
        parts = SUP.split(seg)
        for i in range(1, len(parts), 2):
            if i + 1 < len(parts) and parts[i].isdigit():
                t = parts[i + 1].strip()
                if t:
                    embedded.append((int(parts[i]), t))
    if segs and SUP.match(segs[0].strip()):
        seg = segs.pop(0).strip()
        parts = SUP.split(seg)
        head_txt = parts[0].strip() if parts else ''
        for i in range(1, len(parts), 2):
            if i + 1 < len(parts) and parts[i].isdigit():
                t = parts[i + 1].strip()
                if t:
                    embedded.append((int(parts[i]), t))
        if head_txt:
            segs.insert(0, head_txt)
    md = '\n\n'.join(segs).strip()
    return md, fn_blocks, embedded, number, has_image


def split_pieces(fn_blocks):
    """脚注块 → (注号或 None, 文本) 片段：
    按上标标记切分；块首裸数字（≤300）视为注号；块内换行+裸数字（≤300）视为粘连注。"""
    pieces = []
    for y0, text in fn_blocks:
        parts = SUP.split(text)
        i = 0
        while i < len(parts):
            if parts[i].isdigit():
                n = int(parts[i])
                t = parts[i + 1].strip() if i + 1 < len(parts) else ''
                if t:
                    pieces.append((n, t))
                i += 2
            else:
                s = parts[i].strip()
                if s:
                    m = BLOCK_LEAD_DIGIT.match(s)
                    if m and int(m.group(1)) <= 300:
                        pieces.append((int(m.group(1)), s[m.end():].strip()))
                    else:
                        pieces.append((None, s))
                i += 1
    # 块内换行粘连：如 "...第31注文本\n32 Secret History..." → 拆为 31 / 32 两片
    out = []
    for pm, t in pieces:
        segs = re.split(r'\n(?=\d{1,3}\s)', t)
        if len(segs) == 1:
            out.append((pm, t))
            continue
        first = segs[0].rstrip()
        out.append((pm, first) if first else (pm, ''))
        for seg in segs[1:]:
            m = BLOCK_LEAD_DIGIT.match(seg.lstrip())
            if m and int(m.group(1)) <= 300:
                out.append((int(m.group(1)), seg.lstrip()[m.end():].strip()))
            else:
                out.append((None, seg.strip()))
    return [x for x in out if x[1]]


def assign(pieces, tset, notes, p, issues):
    """章级分配：先按号处理带标记片段，再按 y 序处理无标记片段。"""
    marked = sorted([x for x in pieces if x[0] is not None], key=lambda x: x[0])
    nomarks = [x for x in pieces if x[0] is None]
    for pm, text in marked:
        if pm in notes:
            notes[pm] = notes[pm] + ' ' + text
            continue
        if not tset or pm in tset:
            notes[pm] = text
            continue
        free = [t for t in tset if t not in notes]
        if free:
            notes[free[0]] = text
            issues.append('p%d: 标记 %d 与真值不符，按真值 %d 分配' % (p, pm, free[0]))
        else:
            notes[pm] = text
            issues.append('p%d: 标记 %d 不在真值且无空位，保留原号' % (p, pm))
    for pm, text in nomarks:
        free = [t for t in tset if t not in notes]
        if free:
            notes[free[0]] = text
        else:
            prev = (min(tset) - 1) if tset else None
            if prev is not None and prev in notes:
                notes[prev] = notes[prev] + ' ' + text
            elif notes:
                last = max(notes)
                notes[last] = notes[last] + ' ' + text
            else:
                issues.append('p%d: 无法分配脚注块 %r' % (p, text[:40]))


def load_page_aux(aux_dir, p, aux_tag):
    """页底补扫缓存（_B）：只取带注号的段（正文渗入的无标记段丢弃）。"""
    fp = os.path.join(aux_dir, 'p%d%s.json' % (p, aux_tag))
    if not aux_dir or not os.path.exists(fp):
        return None
    res = json.load(open(fp, encoding='utf-8'))
    pieces = []
    for b in res:
        if 'md' in b and b['md']:
            for seg in b['md'].split('\n\n'):
                seg = seg.strip()
                if not seg:
                    continue
                m2 = BLOCK_LEAD_DIGIT.match(seg)
                if m2 and int(m2.group(1)) <= 300 and not SUP.search(seg):
                    pieces.append((int(m2.group(1)), seg[m2.end():].strip()))
                    continue
                if SUP.match(seg):
                    parts = SUP.split(seg)
                    for i in range(1, len(parts), 2):
                        if i + 1 < len(parts) and parts[i].isdigit():
                            t = parts[i + 1].strip()
                            if t:
                                pieces.append((int(parts[i]), t))
        for fn in b.get('footnotes') or []:
            pieces.extend(split_pieces([(fn.get('y', 0), fn.get('text', '').strip())]))
        lay = b.get('layout') or {}
        pr = lay.get('prunedResult') or {}
        for blk in (pr.get('parsing_res_list') or []):
            if blk.get('block_label') == 'footnote':
                y0 = (blk.get('block_bbox') or [0, 0])[1]
                pieces.extend(split_pieces([(y0, blk.get('block_content', '').strip())]))
    seen = set()
    uniq = []
    for pm, t in pieces:
        if (pm, t[:60]) in seen:
            continue
        seen.add((pm, t[:60]))
        uniq.append((pm, t))
    return uniq


def assemble(pdf_path, api_dir, pages, offset, outfile, roman_front=0, tag='_L',
             aux_dir=None, aux_tag='_B'):
    page_h = None
    try:
        import fitz
        d = fitz.open(pdf_path)
        page_h = d[0].rect.height
        d.close()
    except Exception:
        page_h = None
    y_floor = (page_h or 648) - 32 if page_h else 616
    truth = build_truth(pdf_path, pages, y_floor)
    issues = []
    out = []
    notes = {}
    for p in pages:
        got = load_page(api_dir, p, tag)
        if got is None:
            out.append('<!-- p.%s [MISSING OCR] -->' % printed(p, offset, roman_front))
            issues.append('p%d: 缺缓存' % p)
            continue
        md, fn_blocks, embedded, number, has_image = got
        out.append('<!-- p.%s -->' % printed(p, offset, roman_front))
        if md:
            out.append(md)
        elif has_image:
            out.append('[图表页，正文见原书 p.%s]' % printed(p, offset, roman_front))
        tset = sorted(set(truth.get(p, [])))
        if tset and min(tset) == 0 and max(tset) >= 500:
            tset = []
        pieces = split_pieces(fn_blocks) if fn_blocks else []
        if embedded:
            base_nums = set(pm for pm, _ in pieces if pm is not None)
            pieces.extend((pm, t) for pm, t in embedded if pm not in base_nums)
        aux = load_page_aux(aux_dir, p, aux_tag)
        if aux:
            base_nums = set(pm for pm, _ in pieces if pm is not None)
            pieces.extend((pm, t) for pm, t in aux if pm is None or pm not in base_nums)
        if pieces:
            assign(pieces, tset, notes, p, issues)
        if number is not None and str(printed(p, offset, roman_front)).upper() != number.upper():
            issues.append('p%d: 页码块 %r != 预期 %r' % (p, number, printed(p, offset, roman_front)))
        out.append('')
    # 真值锚定的粘连收尾：缺失注号若恰好嵌在某条已分配注释的中部（"…did. 78 Hope…"），
    # 且全文仅此一处，则按该处拆分
    for n in sorted(t for t in set().union(*[set(x) for x in truth.values()]) if t not in notes):
        pat = re.compile(r'(?<=[.\s])%d\s+(?=[A-Z(])' % n)
        hits = []
        for k, v in notes.items():
            m = pat.search(v)
            if m:
                hits.append((k, m.start()))
        if len(hits) == 1:
            k, pos = hits[0]
            head, tail = notes[k][:pos].rstrip(), notes[k][pos:].strip()
            notes[k] = head
            notes[n] = tail
            issues.append('粘连拆分: 注 %d 从注 %d 中分出' % (n, k))
        elif len(hits) > 1:
            issues.append('注 %d 粘连于多处，需人工判断: %s' % (n, [k for k, _ in hits]))
    out.append('【本章脚注】')
    for n in sorted(notes):
        out.append('^%d %s' % (n, notes[n]))
    out.append('')
    io.open(outfile, 'w', encoding='utf-8').write('\n'.join(out))
    gaps = [n for n in range(1, (max(notes) + 1) if notes else 1) if n not in notes]
    if gaps:
        issues.append('缺号注释: %s' % gaps[:20])
    print('written', outfile, '| 脚注 %d（1-%d）| 问题 %d'
          % (len(notes), max(notes) if notes else 0, len(issues)))
    for i in issues:
        print('  ', i)


if __name__ == '__main__':
    ap = argparse.ArgumentParser(
        description='脚注重建组装：以文本层真值表（≤6.5pt 注号）为基准，'
                    '从 OCR 缓存的正文 md 与 footnote 块重建逐页脚注并写章级源文')
    ap.add_argument('--pdf', required=True, help='原书 PDF（生成真值表）')
    ap.add_argument('--api', required=True, help='本章 OCR 缓存目录')
    ap.add_argument('--pages', required=True, help='0基页号范围，如 95-122')
    ap.add_argument('--offset', type=int, required=True,
                    help='印刷页 = 0基页号 - offset（先抽2-3页用页眉核对）')
    ap.add_argument('--out', required=True)
    ap.add_argument('--roman-front', type=int, default=0,
                    help='0基页号 ≤ 此值的页用罗马数字（如 22 表示 1-22 页为 i-xxii）')
    ap.add_argument('--tag', default='_L', help='缓存文件后缀（缺省 _L）')
    ap.add_argument('--api-aux', default=None,
                    help='页底补扫缓存目录（报告"真值注未找到文本"的页可重扫 _B 后补入）')
    ap.add_argument('--aux-tag', default='_B', help='补扫缓存文件后缀（缺省 _B）')
    args = ap.parse_args()
    pages = []
    for part in args.pages.split(','):
        if '-' in part:
            a, b = part.split('-')
            pages.extend(range(int(a), int(b) + 1))
        else:
            pages.append(int(part))
    assemble(args.pdf, args.api, pages, args.offset, args.out,
             roman_front=args.roman_front, tag=args.tag,
             aux_dir=args.api_aux, aux_tag=args.aux_tag)
