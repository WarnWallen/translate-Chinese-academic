import sys, io, os, re
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
ROOT = r'<项目根目录>'
T = os.path.join(ROOT, '译文')

def read(fn):
    return open(os.path.join(T, fn), encoding='utf-8').read()

def write(fn, t):
    open(os.path.join(T, fn), 'w', encoding='utf-8').write(t)

# 1) 合并 04 中注 35/38 续文到 03，并从 04 删除
t3 = read('03_1144至1211年间之西辽.md')
t4 = read('04_起儿漫王朝与西辽社会.md')

def note_block(t, n):
    m = re.search(r'^\[\^' + str(n) + r'\]:(.*?)(?=^\[\^|\n## |\Z)', t, re.M | re.S)
    return m.group(1).strip() if m else None

c35 = note_block(t4, 35)
c38 = note_block(t4, 38)
for c, n in ((c35, 35), (c38, 38)):
    if not c:
        continue
    c = re.sub(r'^〔接 0?3 篇注 \d+ 之末〕', '', c).strip()
    m = re.search(r'^(\[\^' + str(n) + r'\]:.*?〔注文未完，下续原书第 655 页〕)', t3, re.M | re.S)
    if m:
        old = m.group(1)
        new = re.sub(r'〔注文未完，下续原书第 655 页〕$', c, old)
        t3 = t3.replace(old, new)
    else:
        t3 = t3.rstrip() + '\n\n[^' + str(n) + ']: ' + c + '\n'
for n in (35, 38):
    t4 = re.sub(r'^\[\^' + str(n) + r'\]:.*?(?=^\[\^|\n## |\Z)', '', t4, flags=re.M | re.S)
write('03_1144至1211年间之西辽.md', t3)
write('04_起儿漫王朝与西辽社会.md', t4)

# 2) 术语登记汇总并删除小节
acc = ['# 术语登记汇总（各分块译文提取）\n']
for fn in sorted(os.listdir(T)):
    if not fn.endswith('.md'):
        continue
    p = os.path.join(T, fn)
    t = open(p, encoding='utf-8').read()
    m = re.search(r'\n## 新增术语登记.*$', t, re.S)
    if m:
        acc.append('\n## ' + fn + '\n')
        acc.append(m.group(0).strip())
        t = t[:m.start()].rstrip() + '\n'
        open(p, 'w', encoding='utf-8').write(t)
open(os.path.join(ROOT, 'work', '术语登记_汇总.md'), 'w', encoding='utf-8').write('\n'.join(acc))

print('merged notes 35/38; stripped terminology sections')
for fn in sorted(os.listdir(T)):
    t = open(os.path.join(T, fn), encoding='utf-8').read()
    print(fn, 'anchors', len(re.findall(r'<!-- p\.\d+ -->', t)),
          'sups', len(re.findall(r'<sup>(\d+)</sup>', t)),
          'notes', len(re.findall(r'^\[\^(\d+)\]:', t, re.M)))
