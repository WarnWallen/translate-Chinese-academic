"""项目图书常数读取：work/book_config.json

字段示例：
{
  "offset": 22,              # 印刷页 = 0基页号 - offset
  "roman_front": 22,         # 0基页号 <= 此值的页用罗马数字
  "title": "书名", "subtitle": "副题",
  "docx": "中译本.docx",      # 全本 Word 文件名
  "chapters": {              # 章级页范围表（供 check_anchors 校验，可选）
    "00_前言.md": ["vii", "xxii"],
    "01_导论.md": [1, 8]
  }
}
"""
import os, json


def find(start=None):
    d = os.path.abspath(start or os.getcwd())
    while True:
        fp = os.path.join(d, 'work', 'book_config.json')
        if os.path.exists(fp):
            return fp
        parent = os.path.dirname(d)
        if parent == d:
            return None
        d = parent


def load(path=None):
    fp = path or find()
    if not fp:
        return {}
    try:
        with open(fp, encoding='utf-8') as f:
            return json.load(f)
    except Exception:
        return {}
