import sys, io, os, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
ROOT = r'<项目根目录>'
T = os.path.join(ROOT, '译文')
ANCHOR = re.compile(r'^<!-- p\.(\d+) -->\s*$', re.M)
SUP = re.compile(r'<sup>(\d+)</sup>')
NOTE = re.compile(r'^\[\^(\d+)\]:\s*(.*)$')

for fn in sorted(os.listdir(T)):
    if not fn.endswith('.md'):
        continue
    fp = os.path.join(T, fn)
    t = open(fp, encoding='utf-8').read()
    lines = t.split('\n')

    # 1) 收集注释块（去重：同号同文只留首条）
    notes = []  # (num, text)
    seen = set()
    i = 0
    while i < len(lines):
        m = NOTE.match(lines[i])
        if m:
            n, first = m.group(1), m.group(2).strip()
            buf = [first]
            j = i + 1
            while j < len(lines):
                s = lines[j].strip()
                if not s or NOTE.match(lines[j]) or s.startswith('## '):
                    break
                buf.append(s)
                j += 1
            text = ' '.join(x for x in buf if x)
            if (n, text) not in seen:
                seen.add((n, text))
                notes.append([n, text])
            i = j
        else:
            i += 1

    # 2) 剥离注释行、'---' 行、残留 '## 注释…' 标题
    out_lines = []
    for line in lines:
        s = line.strip()
        if NOTE.match(line) or s == '---' or s.startswith('## 注释'):
            continue
        out_lines.append(line)
    t = '\n'.join(out_lines)

    # 3) 特殊处理
    for nt in notes:
        if fn.startswith('03') and nt[1].startswith('据 CS 121，韩奴'):
            nt[0] = '3'
        if fn.startswith('03') and nt[1].startswith('志费尼显然将耶律大石之遗孀'):
            nt[0] = '__P646__'

    # 4) 切页段、扫上标、分配
    parts = ANCHOR.split(t)
    pre = parts[0]
    segs = [(parts[i], parts[i + 1]) for i in range(1, len(parts), 2)]
    sups = []
    for idx, (page, seg) in enumerate(segs):
        for m in SUP.finditer(seg):
            sups.append((idx, m.group(1)))
    assign = {}
    occ = {}
    leftover = []
    for n, txt in notes:
        if n == '__P646__':
            assign.setdefault(5, []).append(('16', txt))  # p.646 为 03 的第 6 段
            continue
        o = occ.get(n, 0)
        idx, cnt = None, 0
        for pi, num in sups:
            if num == n:
                if cnt == o:
                    idx = pi
                    break
                cnt += 1
        if idx is None:
            leftover.append((n, txt))
        else:
            assign.setdefault(idx, []).append((n, txt))
        occ[n] = o + 1

    # 5) 重建
    out = [pre.rstrip()]
    for idx, (page, seg) in enumerate(segs):
        out.append(f'<!-- p.{page} -->')
        out.append(seg.rstrip())
        if idx in assign:
            out.append('')
            out.append('---')
            for n, txt in assign[idx]:
                out.append(f'[^{n}]: {txt}')
        out.append('')
    if leftover:
        out.append('## 注释（正文无对应上标，附后）')
        for n, txt in leftover:
            out.append(f'[^{n}]: {txt}')
        out.append('')
    new = '\n'.join(out).replace('\n\n\n\n', '\n\n\n').replace('\n\n\n\n', '\n\n\n')
    open(fp, 'w', encoding='utf-8').write(new)

    print(fn, '| notes', len(notes), '| leftover', [n for n, _ in leftover],
          '| anchors', len(segs), '| sups', len(sups))
    for idx, (page, seg) in enumerate(segs):
        sn = sorted(set(SUP.findall(seg)))
        nn = sorted(set(x[0] for x in assign.get(idx, [])))
        if sn != nn:
            print('   p.' + page, 'sups', sn, 'notes', nn)
