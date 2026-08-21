import sys, io, os, re, json, argparse

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

ANCHOR = re.compile(r'<!-- p\.([0-9]+|[ivxlcdm]+) -->')
NOTE = re.compile(r'^\[\^(\d+)\]:\s*(.*)$', re.M)
TERM_HEAD = re.compile(r'^##\s*新增术语登记', re.M)


def merge_chunks(part_files, outfile, expect_anchors=None, expect_notes=None):
    bodies = []
    notes = {}
    terms = []
    issues = []
    for fp in part_files:
        t = io.open(fp, encoding='utf-8').read()
        note_hits = list(NOTE.finditer(t))
        if not note_hits:
            bodies.append(t.rstrip())
            continue
        body = t[:note_hits[0].start()].rstrip()
        tail = t[note_hits[-1].end():]
        bodies.append(body)
        for m in note_hits:
            n = int(m.group(1))
            if n in notes:
                issues.append('%s: 注释 %d 重复' % (os.path.basename(fp), n))
            notes[n] = m.group(0).strip()
        m2 = TERM_HEAD.search(tail)
        if m2:
            terms.append(tail[m2.end():].strip())
    full = '\n\n'.join(x for x in bodies if x.strip())
    anchors = [a.lower() for a in ANCHOR.findall(full)]
    nondec = [anchors[i] for i in range(1, len(anchors))
              if _val(anchors[i]) < _val(anchors[i - 1])]
    if nondec:
        issues.append('锚点非递增: %s' % nondec[:8])
    if expect_anchors is not None and len(anchors) != expect_anchors:
        issues.append('锚点数 %d != 预期 %d' % (len(anchors), expect_anchors))
    missing = [n for n in range(1, (max(notes) + 1) if notes else 1) if n not in notes]
    if missing:
        issues.append('缺号注释: %s' % missing[:15])
    if expect_notes is not None and len(notes) != expect_notes:
        issues.append('注释数 %d != 预期 %d' % (len(notes), expect_notes))
    out = io.open(outfile, 'w', encoding='utf-8')
    out.write(full.rstrip() + '\n\n## 注释\n\n')
    for n in sorted(notes):
        out.write(notes[n] + '\n')
    if terms:
        out.write('\n## 新增术语登记\n\n')
        for sec in terms:
            out.write(sec.rstrip() + '\n\n')
    out.close()
    print('merged -> %s | 锚点 %d | 注释 %d | 问题 %d'
          % (outfile, len(anchors), len(notes), len(issues)))
    for i in issues:
        print('  ', i)
    return issues


def _val(a):
    return int(a) if a.isdigit() else _roman(a)


def _roman(a):
    m = {'i': 1, 'v': 5, 'x': 10, 'l': 50, 'c': 100}
    total, prev = 0, 0
    for c in reversed(a):
        v = m[c]
        total += -v if v < prev else v
        prev = v
    return total


if __name__ == '__main__':
    ap = argparse.ArgumentParser(description='合并逐块翻译结果并做锚点/注释验收')
    ap.add_argument('--parts', required=True, help='逗号分隔的译文分块文件')
    ap.add_argument('--out', required=True)
    ap.add_argument('--expect-anchors', type=int, default=None)
    ap.add_argument('--expect-notes', type=int, default=None)
    args = ap.parse_args()
    merge_chunks(args.parts.split(','), args.out, args.expect_anchors, args.expect_notes)
