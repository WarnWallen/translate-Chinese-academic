"""词汇表键位自动核对

把印刷版词汇表 OCR（各页左/右栏 JSON）与译文 MD 中的词汇表条目、
正文/尾注上标按【词条文本】对齐，找出键位错位、缺失词条，并输出
差异报告与重映射 JSON；--apply 时只应用高置信度修正。

用法：
  python scripts/verify_glossary.py --md 译文/05_第四章_朱熹与元代新儒学.md \
      --gloss work/api/ch5gloss --gloss work/api/ch5gloss2 ... \
      --pages 293-296 [--apply] [--report work/verify/05_report.md] \
      [--remap work/verify/05_remap.json]

说明：
  - --gloss 可重复；每目录内读取全部 p*.json（含 _L/_R），按字母首见合并；
  - --pages 为 0 基 PDF 页号范围（printed = 0idx - 19）；
  - 匹配置信度：精确匹配=high；模糊/子串=medium（进待核清单）；
  - --apply 只改 high 置信度项；medium 项列清单供人工/Agent 裁决。
"""
import sys, io, os, re, json, glob, argparse, difflib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')

LETTER_TERM = re.compile(r'^\s*([a-z]{1,3})\s+(.+?)\s*$')
BARE_LETTER = re.compile(r'^\s*([a-z]{1,3})\s*$')
TRAIL_LETTER = re.compile(r'\s+[a-z]{1,3}\s*$')
HEADING = re.compile(r'^#{1,6}\s')

# 常用简繁字表（兜底用，域外词靠自举字典）
S2T_CHARS = {
    '说': '說', '图': '圖', '极': '極', '门': '門', '书': '書', '义': '義', '学': '學',
    '实': '實', '体': '體', '礼': '禮', '马': '馬', '郑': '鄭', '钱': '錢', '刘': '劉',
    '张': '張', '陈': '陳', '严': '嚴', '华': '華', '龙': '龍', '国': '國', '会': '會',
    '无': '無', '为': '爲', '与': '與', '兴': '興', '汉': '漢', '长': '長', '师': '師',
    '时': '時', '后': '後', '发': '發', '见': '見', '觉': '覺', '爱': '愛', '隐': '隱',
    '贤': '賢', '圣': '聖', '齐': '齊', '伦': '倫', '论': '論', '经': '經', '统': '統',
    '亲': '親', '禅': '禪', '净': '淨', '静': '靜', '云': '雲', '庄': '莊', '观': '觀',
    '记': '記', '语': '語', '录': '錄', '传': '傳', '处': '處', '乐': '樂', '识': '識',
    '情': '情', '虑': '慮', '尔': '爾', '战': '戰', '谏': '諫', '俭': '儉', '谨': '謹',
    '选': '選', '举': '舉', '荐': '薦', '审': '審', '远': '遠', '虑': '慮', '贞': '貞',
    '纲': '綱', '闻': '聞', '阅': '閱', '单': '單', '还': '還', '归': '歸', '万': '萬',
    '东': '東', '车': '車', '军': '軍', '达': '達', '进': '進', '运': '運', '动': '動',
    '劳': '勞', '节': '節', '旧': '舊', '亏': '虧', '广': '廣', '庆': '慶', '应': '應',
    '尘': '塵', '尽': '盡', '监': '監', '盘': '盤', '罢': '罷', '罗': '羅', '罚': '罰',
    '笃': '篤', '简': '簡', '练': '練', '维': '維', '续': '續', '绳': '繩', '综': '綜',
    '纵': '縱', '绍': '紹', '给': '給', '终': '終', '约': '約', '纳': '納', '纲': '綱',
    '纯': '純', '纸': '紙', '纷': '紛', '绝': '絕', '统': '統', '缘': '緣', '绵': '綿',
    '绣': '繡', '缙': '縉', '缴': '繳', '练': '練', '网': '網', '罢': '罷', '置': '置',
    '罪': '罪', '罚': '罰', '罗': '羅', '羊': '羊', '美': '美', '群': '群', '义': '義',
    '习': '習', '声': '聲', '联': '聯', '职': '職', '聪': '聰', '听': '聽', '证': '證',
    '诗': '詩', '词': '詞', '评': '評', '诉': '訴', '话': '話', '诸': '諸', '谓': '謂',
    '谢': '謝', '谤': '謗', '谦': '謙', '识': '識', '护': '護', '让': '讓', '议': '議',
    '读': '讀', '课': '課', '调': '調', '谷': '谷', '丰': '豐', '贝': '貝', '负': '負',
    '贡': '貢', '财': '財', '责': '責', '贤': '賢', '货': '貨', '质': '質', '贱': '賤',
    '赞': '讚', '赵': '趙', '赶': '趕', '趋': '趨', '践': '踐', '跃': '躍', '车': '車',
    '转': '轉', '轻': '輕', '较': '較', '辅': '輔', '辑': '輯', '辈': '輩', '辉': '輝',
    '达': '達', '违': '違', '进': '進', '远': '遠', '逊': '遜', '道': '道', '边': '邊',
    '陆': '陸', '阴': '陰', '阶': '階', '陈': '陳', '难': '難', '雨': '雨', '雪': '雪',
    '雷': '雷', '雾': '霧', '霸': '霸', '露': '露', '灵': '靈', '静': '靜', '顾': '顧',
    '颜': '顏', '颁': '頒', '颂': '頌', '项': '項', '顺': '順', '须': '須', '顽': '頑',
    '顿': '頓', '领': '領', '频': '頻', '题': '題', '风': '風', '飨': '饗', '饭': '飯',
    '饱': '飽', '饰': '飾', '馆': '館', '马': '馬', '驳': '駁', '驾': '駕', '骄': '驕',
    '骂': '罵', '验': '驗', '骏': '駿', '腾': '騰', '骈': '駢', '发': '發', '鬓': '鬢',
    '斗': '鬥', '鱼': '魚', '鲁': '魯', '鲜': '鮮', '鲤': '鯉', '鸟': '鳥', '鸡': '雞',
    '鸣': '鳴', '鸭': '鴨', '鸦': '鴉', '鸿': '鴻', '鹏': '鵬', '鹤': '鶴', '鹄': '鵠',
    '麦': '麥', '麸': '麩', '黄': '黃', '黎': '黎', '齿': '齒', '龄': '齡', '龙': '龍',
    '庞': '龐', '龚': '龔', '龟': '龜', '术': '術', '丛': '叢', '养': '養', '兴': '興',
    '坚': '堅', '坠': '墜', '垄': '壟', '执': '執', '垫': '墊', '声': '聲', '壶': '壺',
    '处': '處', '备': '備', '复': '復', '夏': '夏', '大': '大', '夺': '奪', '奋': '奮',
    '奖': '獎', '妆': '妝', '妇': '婦', '妈': '媽', '娄': '婁', '婴': '嬰', '孙': '孫',
    '宁': '寧', '宝': '寶', '实': '實', '审': '審', '宽': '寬', '对': '對', '寻': '尋',
    '导': '導', '寿': '壽', '封': '封', '尝': '嘗', '尘': '塵', '壮': '壯', '壳': '殼',
    '灵': '靈', '犹': '猶', '状': '狀', '献': '獻', '猛': '猛', '独': '獨', '狱': '獄',
    '环': '環', '现': '現', '盏': '盞', '监': '監', '盘': '盤', '睡': '睡', '瞎': '瞎',
    '矫': '矯', '短': '短', '码': '碼', '确': '確', '碍': '礙', '礼': '禮', '祷': '禱',
    '祸': '禍', '福': '福', '离': '離', '种': '種', '积': '積', '称': '稱', '稳': '穩',
    '穷': '窮', '窃': '竊', '窝': '窩', '帘': '簾', '类': '類', '粮': '糧', '粹': '粹',
    '纠': '糾', '红': '紅', '纪': '紀', '约': '約', '级': '級', '纤': '纖', '纲': '綱',
    '纵': '縱', '纷': '紛', '纺': '紡', '纳': '納', '纽': '紐', '线': '線', '练': '練',
    '组': '組', '细': '細', '织': '織', '终': '終', '绍': '紹', '经': '經', '绑': '綁',
    '绒': '絨', '结': '結', '绕': '繞', '绘': '繪', '给': '給', '络': '絡', '绝': '絕',
    '统': '統', '继': '繼', '绩': '績', '绪': '緒', '续': '續', '绳': '繩', '维': '維',
    '绵': '綿', '综': '綜', '绿': '綠', '缀': '綴', '缔': '締', '编': '編', '缘': '緣',
    '缚': '縛', '缝': '縫', '缩': '縮', '绩': '績', '缴': '繳', '缺': '缺', '罢': '罷',
    '罚': '罰', '罗': '羅', '置': '置', '罪': '罪', '罩': '罩', '羊': '羊', '群': '群',
    '美': '美', '羞': '羞', '羹': '羹', '羽': '羽', '翁': '翁', '翅': '翅', '翔': '翔',
    '翘': '翹', '翻': '翻', '老': '老', '考': '考', '者': '者', '耄': '耄', '耳': '耳',
    '耸': '聳', '耻': '恥', '职': '職', '联': '聯', '聪': '聰', '肃': '肅', '胁': '脅',
    '胜': '勝', '能': '能', '脑': '腦', '脚': '腳', '脸': '臉', '腊': '臘', '腾': '騰',
    '臣': '臣', '卧': '臥', '临': '臨', '自': '自', '臭': '臭', '至': '至', '致': '致',
    '舆': '輿', '舍': '捨', '舒': '舒', '舔': '舔', '舞': '舞', '舟': '舟', '航': '航',
    '般': '般', '舰': '艦', '舱': '艙', '艰': '艱', '艳': '艷', '艺': '藝', '艾': '艾',
    '节': '節', '芦': '蘆', '苇': '葦', '苍': '蒼', '苏': '蘇', '范': '范', '茎': '莖',
    '药': '藥', '获': '獲', '萦': '縈', '萧': '蕭', '萨': '薩', '落': '落', '葛': '葛',
    '蒋': '蔣', '蒙': '蒙', '蓝': '藍', '蓟': '薊', '蔑': '蔑', '蔡': '蔡', '蔽': '蔽',
    '蔼': '藹', '藤': '藤', '藩': '藩', '藻': '藻', '蕴': '蘊', '虍': '虍', '虏': '虜',
    '虑': '慮', '虚': '虛', '虫': '蟲', '蚁': '蟻', '蚕': '蠶', '蜜': '蜜', '蜡': '蠟',
    '行': '行', '衍': '衍', '衔': '銜', '街': '街', '卫': '衛', '冲': '衝', '表': '錶',
    '补': '補', '衬': '襯', '袭': '襲', '裤': '褲', '西': '西', '要': '要', '覆': '覆',
    '见': '見', '观': '觀', '规': '規', '觅': '覓', '视': '視', '览': '覽', '觉': '覺',
    '角': '角', '解': '解', '触': '觸', '言': '言', '誉': '譽', '誊': '謄', '计': '計',
    '订': '訂', '认': '認', '讥': '譏', '讨': '討', '让': '讓', '训': '訓', '议': '議',
    '讯': '訊', '记': '記', '讲': '講', '讳': '諱', '讶': '訝', '许': '許', '论': '論',
    '讼': '訟', '讽': '諷', '设': '設', '访': '訪', '诀': '訣', '证': '證', '评': '評',
    '诉': '訴', '词': '詞', '译': '譯', '试': '試', '诗': '詩', '诚': '誠', '话': '話',
    '诞': '誕', '诡': '詭', '询': '詢', '该': '該', '详': '詳', '诘': '詰', '诫': '誡',
    '诬': '誣', '语': '語', '误': '誤', '诱': '誘', '诲': '誨', '说': '說', '诵': '誦',
    '请': '請', '诸': '諸', '诺': '諾', '读': '讀', '课': '課', '谁': '誰', '调': '調',
    '谅': '諒', '谈': '談', '谊': '誼', '谋': '謀', '谍': '諜', '谎': '謊', '谏': '諫',
    '谐': '諧', '谓': '謂', '谜': '謎', '谢': '謝', '谣': '謠', '谤': '謗', '谦': '謙',
    '谨': '謹', '谬': '謬', '谭': '譚', '谱': '譜', '识': '識', '誉': '譽', '象': '象',
    '贝': '貝', '贞': '貞', '负': '負', '贡': '貢', '财': '財', '责': '責', '贤': '賢',
    '败': '敗', '账': '賬', '货': '貨', '质': '質', '贪': '貪', '贫': '貧', '购': '購',
    '贯': '貫', '贱': '賤', '贴': '貼', '贵': '貴', '贷': '貸', '贸': '貿', '费': '費',
    '贺': '賀', '贾': '賈', '贿': '賄', '赁': '賃', '赂': '賂', '资': '資', '赋': '賦',
    '赌': '賭', '赏': '賞', '赐': '賜', '赔': '賠', '赖': '賴', '赘': '贅', '赠': '贈',
    '赵': '趙', '趋': '趨', '践': '踐', '跃': '躍', '转': '轉', '轮': '輪', '软': '軟',
    '轰': '轟', '轻': '輕', '载': '載', '较': '較', '辅': '輔', '辈': '輩', '辉': '輝',
    '达': '達', '迁': '遷', '过': '過', '迈': '邁', '运': '運', '还': '還', '这': '這',
    '进': '進', '远': '遠', '违': '違', '连': '連', '迟': '遲', '逊': '遜', '选': '選',
    '适': '適', '透': '透', '途': '途', '递': '遞', '通': '通', '逻': '邏', '逸': '逸',
    '逼': '逼', '遇': '遇', '遗': '遺', '遥': '遙', '遵': '遵', '避': '避', '邀': '邀',
    '邓': '鄧', '邮': '郵', '邹': '鄒', '郑': '鄭', '邻': '鄰', '郁': '鬱', '郎': '郎',
    '郓': '鄆', '都': '都', '郡': '郡', '部': '部', '郭': '郭', '酆': '酆', '释': '釋',
    '鉴': '鑒', '金': '金', '针': '針', '钉': '釘', '钆': '釓', '钙': '鈣', '钝': '鈍',
    '钞': '鈔', '钟': '鐘', '钢': '鋼', '钠': '鈉', '钥': '鑰', '钦': '欽', '钧': '鈞',
    '钩': '鉤', '钱': '錢', '铁': '鐵', '铂': '鉑', '铃': '鈴', '铅': '鉛', '铢': '銖',
    '铜': '銅', '铝': '鋁', '铭': '銘', '银': '銀', '铸': '鑄', '铺': '鋪', '链': '鏈',
    '销': '銷', '锁': '鎖', '锅': '鍋', '锈': '鏽', '锋': '鋒', '锌': '鋅', '锐': '銳',
    '错': '錯', '锡': '錫', '锣': '鑼', '锤': '錘', '锥': '錐', '锦': '錦', '键': '鍵',
    '锯': '鋸', '镇': '鎮', '镜': '鏡', '镐': '鎬', '长': '長', '门': '門', '闪': '閃',
    '闭': '閉', '问': '問', '闯': '闖', '闰': '閏', '闲': '閒', '间': '間', '闷': '悶',
    '闸': '閘', '闹': '鬧', '闻': '聞', '闽': '閩', '阀': '閥', '阁': '閣', '阅': '閱',
    '阂': '閡', '阎': '閻', '阐': '闡', '阔': '闊', '阜': '阜', '队': '隊', '阳': '陽',
    '阴': '陰', '阵': '陣', '阶': '階', '际': '際', '陆': '陸', '陈': '陳', '陕': '陝',
    '降': '降', '限': '限', '陡': '陡', '院': '院', '除': '除', '险': '險', '陪': '陪',
    '陵': '陵', '陶': '陶', '陷': '陷', '随': '隨', '隐': '隱', '隔': '隔', '隘': '隘',
    '隧': '隧', '隶': '隸', '难': '難', '雨': '雨', '雩': '雩', '雪': '雪', '雯': '雯',
    '雷': '雷', '零': '零', '雾': '霧', '需': '需', '霁': '霽', '震': '震', '霄': '霄',
    '霉': '黴', '霸': '霸', '露': '露', '霹': '霹', '青': '青', '靖': '靖', '静': '靜',
    '非': '非', '靠': '靠', '靡': '靡', '面': '麵', '革': '革', '靳': '靳', '靴': '靴',
    '鞑': '韃', '韦': '韋', '韧': '韌', '韩': '韓', '韫': '韞', '音': '音', '韵': '韻',
    '页': '頁', '顶': '頂', '顷': '頃', '项': '項', '顺': '順', '须': '須', '顽': '頑',
    '顾': '顧', '顿': '頓', '颂': '頌', '预': '預', '颅': '顱', '领': '領', '颇': '頗',
    '颈': '頸', '颊': '頰', '频': '頻', '颓': '頹', '颖': '穎', '颗': '顆', '题': '題',
    '颜': '顏', '额': '額', '颠': '顛', '颤': '顫', '风': '風', '飓': '颶', '飘': '飄',
    '飞': '飛', '食': '食', '饥': '飢', '饭': '飯', '饮': '飲', '饯': '餞', '饰': '飾',
    '饱': '飽', '饲': '飼', '饵': '餌', '饶': '饒', '饷': '餉', '饺': '餃', '饼': '餅',
    '饿': '餓', '馆': '館', '馋': '饞', '馒': '饅', '首': '首', '馗': '馗', '香': '香',
    '马': '馬', '驭': '馭', '驮': '馱', '驯': '馴', '驰': '馳', '驱': '驅', '驳': '駁',
    '驴': '驢', '驶': '駛', '驹': '駒', '驷': '駟', '骂': '罵', '骄': '驕', '骆': '駱',
    '骇': '駭', '骈': '駢', '验': '驗', '骏': '駿', '骑': '騎', '骗': '騙', '骚': '騷',
    '骛': '騖', '腾': '騰', '骡': '騾', '骤': '驟', '骧': '驤', '骨': '骨', '骰': '骰',
    '髅': '髏', '体': '體', '高': '高', '鬓': '鬢', '鬼': '鬼', '魂': '魂', '魄': '魄',
    '魏': '魏', '魔': '魔', '鱼': '魚', '鲁': '魯', '鲜': '鮮', '鲤': '鯉', '鲸': '鯨',
    '鸟': '鳥', '鸠': '鳩', '鸡': '雞', '鸣': '鳴', '鸥': '鷗', '鸦': '鴉', '鸭': '鴨',
    '鸯': '鴦', '鸳': '鴛', '鸽': '鴿', '鸿': '鴻', '鹅': '鵝', '鹃': '鵑', '鹏': '鵬',
    '鹤': '鶴', '鹰': '鷹', '鹭': '鷺', '鹿': '鹿', '麂': '麂', '麟': '麟', '麦': '麥',
    '麸': '麩', '黄': '黃', '黎': '黎', '黏': '黏', '黑': '黑', '黔': '黔', '默': '默',
    '黛': '黛', '黜': '黜', '鼓': '鼓', '鼠': '鼠', '鼻': '鼻', '齐': '齊', '齿': '齒',
    '龄': '齡', '龙': '龍', '龚': '龔', '龟': '龜',
}


def clean_letter(s):
    """字母清洗：只保留 a-z；OCR 乱码中混入的西里尔/全角字母等丢弃。"""
    s = ''.join(ch for ch in s if 'a' <= ch <= 'z')
    return s if len(s) in (1, 2, 3) else None


def plausible_term(term):
    """过滤 OCR 合并残片：超长词条/连续无逗号合并行不是词条。"""
    if len(term) > 30 and '，' not in term:
        return False
    parts = term.split('，')
    if len(parts) >= 4 and len(term) > 40:
        return False
    if len(parts) >= 2 and len(term) > 60:
        return False
    return True


def parse_ocr_md(md):
    """从 API OCR markdown 中解析条目。

    返回 (pairs, orphans)：
      pairs  - 带明确字母的 (字母, 词条) 列表；
      orphans - 无法归属字母的独立词条列表（供按序列推断字母）。
    """
    pairs = []
    orphans = []
    pend = None
    for ln in md.split('\n'):
        s = ln.strip()
        if not s or s.startswith('#') or s.startswith('<!--'):
            continue
        # TeX 式字母标记（如 " $ ^{ah} $少林"）转为普通字母前缀；数字误读 0→o、1→l
        def tex_fix(m):
            tok = m.group(1).replace('0', 'o').replace('1', 'l')
            tok = ''.join(ch for ch in tok if 'a' <= ch <= 'z')
            return tok + ' ' if tok else ''
        s = re.sub(r'\$\s*\^\{([a-z0-9]{1,3})\}\s*\$', tex_fix, s)
        s = re.sub(r'\^\{([a-z0-9]{1,3})\}', tex_fix, s)
        m = LETTER_TERM.match(s)
        if m:
            letter = clean_letter(m.group(1))
            if letter is None:
                orphans.append(s)
                pend = None
                continue
            term = m.group(2).strip()
            # 内嵌字母：行内混入右栏字母（如 "a 吴澄 am 姚樞"）
            parts = re.split(r'\s+(?=[a-z]{1,3}\s+\S)', term)
            if len(parts) > 1:
                pairs.append((letter, parts[0].strip()))
                for sub in parts[1:]:
                    mm = re.match(r'^([a-z]{1,3})\s+(.+)$', sub)
                    if mm:
                        pairs.append((mm.group(1), mm.group(2).strip()))
                pend = None
                continue
            t2 = TRAIL_LETTER.sub('', term).strip()
            if t2 and 0 < len(term) - len(t2) <= 4:
                term = t2
            pairs.append((letter, term))
            pend = None
            continue
        m = BARE_LETTER.match(s)
        if m:
            pend = clean_letter(m.group(1))
            continue
        # 数字字母混写（OCR 如 a0→ao）
        m = re.match(r'^([a-z])([0-9])\s+(.+)$', s)
        if m and m.group(2) == '0':
            pairs.append((m.group(1) + 'o', m.group(3).strip()))
            pend = None
            continue
        if pend:
            pairs.append((pend, s))
            pend = None
        elif orphans and orphans[-1].endswith('，'):
            orphans[-1] += s
        elif orphans and (len(s) == 1 or re.search(r'[ぁ-んァ-ン]', s)):
            orphans[-1] += s
        elif pairs:
            l, t = pairs[-1]
            pairs[-1] = (l, t + s)
        else:
            orphans.append(s)
    return pairs, orphans


def nth_letter(n):
    """第 n 个字母序号：1→a … 26→z, 27→aa …"""
    n -= 1
    s = ''
    while True:
        s = chr(ord('a') + n % 26) + s
        n = n // 26 - 1
        if n < 0:
            break
    return s


def letter_to_int(s):
    v = 0
    for c in s:
        v = v * 26 + (ord(c) - 96)
    return v


def load_printed(dirs, pages):
    """合并各目录的 OCR。

    两遍处理：
      1) 先登记所有带明确字母的 (字母, 词条) 对（字母/词条首见去重）；
      2) 再处理无字母词条（孤儿）：优先用【下一页首字母】下锚反推，
         无锚时按运行字母序顺推。
    """
    files = []
    for d in dirs:
        for fp in sorted(glob.glob(os.path.join(d, 'p*.json'))):
            base = os.path.basename(fp)
            m = re.match(r'p(\d+)(_[LR])?\.json', base)
            if m:
                files.append((int(m.group(1)), fp))
    files.sort(key=lambda x: (x[0], os.path.dirname(x[1]), os.path.basename(x[1])))

    parsed = []   # (page, fp, pairs, orphans)
    seen_letter = set()
    known_terms = set()
    entries = []

    def good(term):
        return (len(term) >= 1 and not re.search(r'[A-Za-z0-9]', term)
                and ' ' not in term and plausible_term(term))

    def merged_artifact(term):
        parts = [p for p in term.split('，') if p]
        return len(parts) >= 3 and any(p in known_terms for p in parts)

    first_letter_of_page = {}
    for p, fp in files:
        if pages and p not in pages:
            continue
        try:
            res = json.load(open(fp, encoding='utf-8'))
        except Exception as e:
            print('WARN 读取失败', fp, e)
            continue
        for b in res:
            if 'md' not in b:
                continue
            pairs, orphans = parse_ocr_md(b['md'])
            parsed.append((p, fp, pairs, orphans))
            for letter, term in pairs:
                term = norm_term(term)
                if not good(term):
                    continue
                first_letter_of_page.setdefault(p, letter)
                if letter in seen_letter or term in known_terms:
                    continue
                seen_letter.add(letter)
                known_terms.add(term)
                entries.append((letter, term, p))

    orphans_by_page = {}
    for p, fp, pairs, orphans in parsed:
        for term in orphans:
            term = norm_term(term)
            if good(term):
                orphans_by_page.setdefault(p, []).append(term)

    current = max(seen_letter, key=letter_to_int) if seen_letter else 'a'
    maxp = max(orphans_by_page) if orphans_by_page else 0
    for p in sorted(orphans_by_page):
        terms = orphans_by_page[p]
        anchor = None
        for q in range(p + 1, maxp + 2):
            if q in first_letter_of_page:
                anchor = first_letter_of_page[q]
                break
        if anchor:
            nxt = letter_to_int(anchor) - 1
            assigned = []
            for term in reversed(terms):
                if term in known_terms or merged_artifact(term):
                    continue
                while nxt >= 1 and nth_letter(nxt) in seen_letter:
                    nxt -= 1
                if nxt < 1:
                    break
                assigned.append((nth_letter(nxt), term, p))
                nxt -= 1
            for letter, term, pg in reversed(assigned):
                seen_letter.add(letter)
                known_terms.add(term)
                entries.append((letter, term, pg))
        else:
            for term in terms:
                if term in known_terms or merged_artifact(term):
                    continue
                current = nth_letter(letter_to_int(current) + 1)
                while current in seen_letter:
                    current = nth_letter(letter_to_int(current) + 1)
                seen_letter.add(current)
                known_terms.add(term)
                entries.append((current, term, p))
    return entries


def parse_md(fp):
    t = open(fp, encoding='utf-8').read()
    gloss = {}
    gi = t.find('词汇表')
    if gi >= 0:
        for m in re.finditer(r'^- ([a-z]{1,3})\.\s*(.+?)\s*$', t[gi:], re.M):
            gloss[m.group(1)] = m.group(2)
    sups = []
    for m in re.finditer(r'<sup>([a-z]{1,3})</sup>', t):
        ctx = t[max(0, m.start() - 60):m.start()]
        tm = re.search(r'([^（）()《》\s\d]{1,12})（[^（）()\n]{1,40}）\s*$', ctx)
        term = tm.group(1) if tm else ctx[-8:].strip()
        sups.append({'letter': m.group(1), 'term': term, 'ctx': ctx.replace('\n', ' ')[-46:]})
    return t, gloss, sups


def build_s2t(sups, gloss):
    cand = {}
    for s in sups:
        L = s['letter']
        if L in gloss and s['term'] and not s['term'].startswith('<'):
            cand.setdefault(s['term'], set()).add(gloss[L])
    return {k: next(iter(v)) for k, v in cand.items() if len(v) == 1}


def to_trad(term, s2t):
    return ''.join(s2t.get(c, S2T_CHARS.get(c, c)) for c in term)


def norm_term(s):
    """OCR 异体字归一，降低模糊匹配噪声。"""
    for a, b in VARIANT_MAP.items():
        s = s.replace(a, b)
    return s


VARIANT_MAP = {
    '靑': '青', '眞': '真', '説': '說', '為': '爲', '峯': '峰', '萬': '万',
    '恵': '惠', '徳': '德', '尙': '尚', '敎': '教', '晉': '晋', '內': '内',
    '羣': '群', '佈': '布', '線': '线', '逕': '径', '昇': '升', '輿': '與',
    '檜': '桧', '鬰': '鬱', '僞': '伪', '姦': '奸', '枘': '訥', '撲': '朴',
    '僕': '朴', '尅': '克', '錄': '录', '巖': '岩', '塩': '盐', '繪': '绘',
}


def match_term(term, printed_by_term, printed_terms):
    """返回 (printed_letter, conf, matched_term) 或 None。conf ∈ {high, medium, none}"""
    term_n = norm_term(term)
    if term_n in printed_by_term:
        return printed_by_term[term_n][0][0], 'high', term_n
    best = None
    best_ratio = 0.0
    for t in printed_terms:
        r = difflib.SequenceMatcher(None, term_n, t).ratio()
        if r > best_ratio:
            best_ratio = r
            best = t
    if best and best_ratio >= 0.7:
        return printed_by_term[best][0][0], 'medium', best
    # 子串兜底
    for t in printed_terms:
        if len(term_n) >= 2 and (term_n in t or t in term_n):
            return printed_by_term[t][0][0], 'medium', t
    return None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--md', required=True)
    ap.add_argument('--gloss', action='append', required=True)
    ap.add_argument('--pages', default=None, help='0基页号范围，如 293-296')
    ap.add_argument('--apply', action='store_true')
    ap.add_argument('--report', default=None)
    ap.add_argument('--remap', default=None)
    args = ap.parse_args()

    pages = set()
    if args.pages:
        for part in args.pages.split(','):
            if '-' in part:
                a, b = part.split('-')
                pages.update(range(int(a), int(b) + 1))
            else:
                pages.add(int(part))

    printed = load_printed(args.gloss, pages or None)
    if not printed:
        print('错误：没有读到印刷词汇表 OCR（检查 --gloss 目录与 --pages）')
        sys.exit(1)
    printed_by_term = {}
    for letter, term, p in printed:
        printed_by_term.setdefault(term, []).append((letter, p))
    printed_terms = list(printed_by_term.keys())

    t, gloss, sups = parse_md(args.md)
    s2t = build_s2t(sups, gloss)

    mismatches = []          # 译文词汇表键位错位
    missing_in_print = []    # 译文有、印刷未匹配
    missing_in_md = []       # 印刷有、译文无
    body_fixes = []          # 正文/尾注上标错位
    uncertain = []           # 低置信度待核

    md_terms = set(norm_term(T) for T in gloss.values())
    for L, T in gloss.items():
        m = match_term(T, printed_by_term, printed_terms)
        if not m:
            missing_in_print.append((L, T))
            continue
        P, conf, PT = m
        if conf == 'medium':
            uncertain.append({'type': 'glossary', 'old': L, 'new': P, 'term': T,
                              'matched': PT, 'note': 'OCR变体/模糊匹配'})
        if L != P:
            mismatches.append({'type': 'glossary', 'old': L, 'new': P, 'term': T,
                               'matched': PT, 'conf': conf})
    for PT in printed_terms:
        if not any(norm_term(T) == PT for T in md_terms):
            missing_in_md.append((printed_by_term[PT][0][0], PT))

    for s in sups:
        L = s['letter']
        tterm = s2t.get(s['term'])
        term_for_match = tterm if tterm else to_trad(s['term'], s2t)
        m = match_term(term_for_match, printed_by_term, printed_terms)
        if not m:
            continue  # 正文词条未收录进词汇表，正常跳过
        P, conf, PT = m
        if L != P:
            if conf == 'high':
                body_fixes.append({'type': 'body', 'old': L, 'new': P, 'term': s['term'],
                                   'ctx': s['ctx']})
            else:
                uncertain.append({'type': 'body', 'old': L, 'new': P, 'term': s['term'],
                                  'ctx': s['ctx'], 'matched': PT, 'note': '模糊匹配'})

    # 报告
    lines = []
    lines.append('# 词汇表键位核对：%s' % os.path.basename(args.md))
    lines.append('')
    lines.append('印刷词汇表共 %d 条（页 %s）；译文词汇表 %d 条；正文/尾注上标 %d 处。'
                 % (len(printed), args.pages or '全部', len(gloss), len(sups)))
    lines.append('')
    if mismatches:
        lines.append('## 键位错位（译文 → 印刷）%d 条' % len(mismatches))
        lines.append('')
        lines.append('| 词条 | 译文 | 印刷 | 置信 |')
        lines.append('|---|---|---|---|')
        for m in mismatches:
            lines.append('| %s | %s | %s | %s |' % (m['term'], m['old'], m['new'], m['conf']))
        lines.append('')
    if missing_in_print:
        lines.append('## 译文有、印刷未匹配 %d 条' % len(missing_in_print))
        lines.append('')
        for L, T in missing_in_print:
            lines.append('- %s. %s' % (L, T))
        lines.append('')
    if missing_in_md:
        lines.append('## 印刷有、译文缺 %d 条' % len(missing_in_md))
        lines.append('')
        for L, T in missing_in_md:
            lines.append('- %s. %s' % (L, T))
        lines.append('')
    if body_fixes:
        lines.append('## 正文/尾注上标不一致 %d 处' % len(body_fixes))
        lines.append('')
        lines.append('| 词条 | 上下文 | 译文 | 印刷 |')
        lines.append('|---|---|---|---|')
        for m in body_fixes:
            lines.append('| %s | %s | %s | %s |' % (m['term'], m['ctx'], m['old'], m['new']))
        lines.append('')
    if uncertain:
        lines.append('## 低置信度待核 %d 条' % len(uncertain))
        lines.append('')
        for m in uncertain:
            if m['type'] == 'glossary':
                lines.append('- [%s] %s.%s → 印刷 %s.%s（%s）'
                             % (m['type'], m['old'], m['term'], m['new'], m.get('matched', ''), m.get('note', '')))
            else:
                lines.append('- [%s] %s → %s（%s …）%s'
                             % (m['type'], m['old'], m['new'], m['term'], m['ctx']))
        lines.append('')
    if not (mismatches or missing_in_print or missing_in_md or body_fixes or uncertain):
        lines.append('## 结论：全部一致，无差异。')
        lines.append('')
    report = '\n'.join(lines)
    print(report)
    if args.report:
        os.makedirs(os.path.dirname(args.report), exist_ok=True)
        open(args.report, 'w', encoding='utf-8').write(report)
        print('报告已写入', args.report)

    if args.remap:
        os.makedirs(os.path.dirname(args.remap), exist_ok=True)
        json.dump({'glossary': mismatches, 'body': body_fixes, 'uncertain': uncertain},
                  open(args.remap, 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
        print('重映射已写入', args.remap)

    if args.apply:
        high = mismatches + body_fixes
        low = uncertain
        changed_g = 0
        changed_b = 0
        skipped = []
        for m in high:
            if m['type'] == 'glossary':
                old_l, new_l, T = m['old'], m['new'], m['term']
                pat = re.compile(r'^- ' + re.escape(old_l) + r'\.\s*' + re.escape(T) + r'\s*$', re.M)
                found = pat.findall(t)
                if len(found) == 1:
                    t, n = pat.subn('- %s. %s' % (new_l, T), t, count=1)
                    changed_g += 1
                else:
                    skipped.append((m, '词条行出现 %d 次，跳过' % len(found)))
            else:
                old_l, new_l, term = m['old'], m['new'], m['term']
                pat = re.compile(re.escape(term) + r'.{0,60}?<sup>' + re.escape(old_l) + r'</sup>')
                n0 = len(pat.findall(t))
                if n0 == 0:
                    skipped.append((m, '未找到上下文匹配'))
                else:
                    t = pat.sub(lambda mm: mm.group(0).replace('<sup>%s</sup>' % old_l, '<sup>%s</sup>' % new_l), t)
                    changed_b += n0
        for m, why in skipped:
            print('SKIP', why, m)
        open(args.md, 'w', encoding='utf-8').write(t)
        print('已应用：词汇表 %d 条、正文 %d 处；低置信度待核 %d 条未动。'
              % (changed_g, changed_b, len(low)))


if __name__ == '__main__':
    main()
