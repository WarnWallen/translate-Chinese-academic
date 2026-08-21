import sys, io, os, re, json, argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ANCHOR = re.compile(r'(<!-- p\.(?:[0-9]+|[ivxlcdm]+) -->)')
SUP = re.compile(r'\$\s*\^\s*[\[{]?\[?(\d+)\]?[\]}]?\s*\$')
NOTE = re.compile(r'^(\^\d+)\s(.*)$')
NOTE_SECTION = re.compile(r'^【本章脚注】', re.M)


def parse_src(t):
    m = NOTE_SECTION.search(t)
    body = t[:m.start()] if m else t
    notes_section = t[m.start():] if m else ''
    notes = {}
    for l in notes_section.split('\n'):
        mm = NOTE.match(l.strip())
        if mm:
            notes[int(mm.group(1)[1:])] = l.strip()
    return body, notes


def split_chapter(srcfile, outdir, max_bytes=11000):
    t = io.open(srcfile, encoding='utf-8').read()
    body, notes = parse_src(t)
    anchors = list(ANCHOR.finditer(body))
    if not anchors:
        print('无锚点，按整块输出')
        parts = [body]
        ranges = [(None, None)]
    else:
        parts = []
        ranges = []
        cur_start = 0
        for i in range(1, len(anchors)):
            if anchors[i].start() - cur_start > max_bytes:
                parts.append(body[cur_start:anchors[i].start()])
                ranges.append((cur_start, anchors[i].start()))
                cur_start = anchors[i].start()
        parts.append(body[cur_start:])
        ranges.append((cur_start, len(body)))
    base = os.path.splitext(os.path.basename(srcfile))[0]
    os.makedirs(outdir, exist_ok=True)
    manifest = {'src': srcfile, 'parts': []}
    for idx, (part, (s0, s1)) in enumerate(zip(parts, ranges)):
        markers = sorted(set(int(x) for x in SUP.findall(part)))
        if markers and notes:
            lo, hi = markers[0], markers[-1]
        elif notes:
            lo, hi = 1, max(notes)
        else:
            lo, hi = 0, 0
        fn = '%s_part%02d.md' % (base, idx + 1)
        out = io.open(os.path.join(outdir, fn), 'w', encoding='utf-8')
        out.write(part.rstrip() + '\n\n')
        if lo:
            out.write('【本章脚注（本块仅第 %d–%d 条）】\n' % (lo, hi))
            for n in sorted(notes):
                if lo <= n <= hi:
                    out.write(notes[n] + '\n')
        out.close()
        manifest['parts'].append({
            'file': fn,
            'note_range': [lo, hi],
            'bytes': len(part.encode('utf-8')),
        })
    mfp = os.path.join(outdir, base + '_manifest.json')
    json.dump(manifest, io.open(mfp, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
    print('分块 %d 个，manifest: %s' % (len(parts), mfp))
    for p in manifest['parts']:
        print('  %s: %d bytes, 注 %s' % (p['file'], p['bytes'], p['note_range']))


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='按页锚点边界把一章源文切成安全大小的块（供 translator 子代理逐块翻译）')
    ap.add_argument('--src', required=True)
    ap.add_argument('--out', required=True)
    ap.add_argument('--max-bytes', type=int, default=11000, help='每块源文最大字节数（子代理安全阈值实测约 12KB）')
    args = ap.parse_args()
    split_chapter(args.src, args.out, args.max_bytes)
