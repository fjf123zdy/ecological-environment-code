# -*- coding: utf-8 -*-
"""
将生态环境法典全文文本转换为 lawdata.js 格式
用法：将法典全文保存为 law_full.txt，然后运行 python convert.py

v2 修复：
1. 自动跳过原文开头的"目录"部分（目录只有结构、无法条，原脚本会解析出
   两份重复的编/章结构，导致目录树中出现无法条的空壳节点）；
2. 修复中文数字转阿拉伯数字，支持含"零"的编号
   （如"第一百零一条" -> 101、"第一千零一十条" -> 1010），
   原脚本会把 101-109 等全部误解析为 100，造成编号重复与缺失。
"""
import re

# 标题与正文之间的分隔符：允许 ASCII 空格、制表符、全角空格（U+3000）
SEP = r'[ \t\u3000]*'


def cn_num_to_int(cn):
    """中文数字转阿拉伯数字，支持含"零"的写法。

    例：一百零二 -> 102，一千零一十 -> 1010，二百五十六 -> 256，十二 -> 12。
    """
    digits = {'零': 0, '一': 1, '二': 2, '三': 3, '四': 4,
              '五': 5, '六': 6, '七': 7, '八': 8, '九': 9}
    units = {'千': 1000, '百': 100, '十': 10}
    total = 0
    num = 0  # 当前尚未与单位相乘的数字
    for ch in cn:
        if ch in digits:
            num = digits[ch]
        elif ch in units:
            # "十二"的"十"前面无数，按 1*10 计
            total += (num if num else 1) * units[ch]
            num = 0
        # "零"仅作占位，忽略
    return total + num


def find_body_start(lines):
    """定位正文起始行号：跳过"目录"。

    策略：找到正文第一条条文（"第X条"）所在行，再向上回溯到最近的
    "第X编"行，正文结构即从该行开始（目录中没有条文，故第一条条文
    必然位于正文；即使原文没有目录，此逻辑也能正确工作）。
    """
    first_art = None
    for i, line in enumerate(lines):
        if re.match(r'^第[零一二三四五六七八九十百千]+条', line.strip()):
            first_art = i
            break
    if first_art is None:
        return 0
    for j in range(first_art - 1, -1, -1):
        if re.match(r'^第[一二三四五六七八九十]+编', lines[j].strip()):
            return j
    return 0


def parse_law_text(text):
    """解析法典全文，生成数据结构"""
    lines = text.strip().split('\n')
    start = find_body_start(lines)
    if start > 0:
        print(f'ℹ️  已跳过开头 {start} 行（标题 + 目录），从第 {start + 1} 行开始解析正文')
    lines = lines[start:]

    data = []
    current_bian = None
    current_fenbian = None
    current_zhang = None
    current_jie = None
    current_articles = []

    def flush_articles():
        nonlocal current_articles
        target = None
        if current_jie is not None:
            target = current_jie
        elif current_zhang is not None:
            target = current_zhang
        elif current_fenbian is not None:
            target = current_fenbian
        elif current_bian is not None:
            target = current_bian

        if target is not None and current_articles:
            if 'a' not in target:
                target['a'] = []
            target['a'].extend(current_articles)
            current_articles = []

    for raw in lines:
        line = raw.strip()
        if not line:
            continue

        # 匹配"第X分编"（须在"第X编"之前判断，二者前缀不同不会误伤）
        m = re.match(r'^第([一二三四五六七八九十]+)分编' + SEP + r'(.*)$', line)
        if m:
            flush_articles()
            title = m.group(2).strip()
            current_fenbian = {'t': 'f', 'n': f'第{m.group(1)}分编 {title}'.strip(), 'c': []}
            if current_bian:
                current_bian.setdefault('c', []).append(current_fenbian)
            current_zhang = None
            current_jie = None
            continue

        # 匹配"第X编"
        m = re.match(r'^第([一二三四五六七八九十]+)编' + SEP + r'(.*)$', line)
        if m:
            flush_articles()
            title = m.group(2).strip()
            current_bian = {'t': 'b', 'n': f'第{m.group(1)}编 {title}'.strip(), 'c': []}
            data.append(current_bian)
            current_fenbian = None
            current_zhang = None
            current_jie = None
            continue

        # 匹配"第X章"
        m = re.match(r'^第([一二三四五六七八九十百]+)章' + SEP + r'(.*)$', line)
        if m:
            flush_articles()
            title = m.group(2).strip()
            current_zhang = {'t': 'z', 'n': f'第{m.group(1)}章 {title}'.strip(), 'c': [], 'a': []}
            parent = current_fenbian if current_fenbian else current_bian
            if parent:
                parent.setdefault('c', []).append(current_zhang)
            current_jie = None
            continue

        # 匹配"第X节"
        m = re.match(r'^第([一二三四五六七八九十]+)节' + SEP + r'(.*)$', line)
        if m:
            flush_articles()
            title = m.group(2).strip()
            current_jie = {'t': 'j', 'n': f'第{m.group(1)}节 {title}'.strip(), 'a': []}
            if current_zhang:
                current_zhang.setdefault('c', []).append(current_jie)
            continue

        # 匹配条文 "第X条"
        m = re.match(r'^第([零一二三四五六七八九十百千]+)条' + SEP + r'(.*)$', line)
        if m:
            num = cn_num_to_int(m.group(1))
            content = m.group(2).strip()
            current_articles.append([num, content])
            continue

        # 续行（属于上一条的内容）
        if current_articles:
            current_articles[-1][1] += '\n' + line

    flush_articles()
    return data


def to_js(data):
    """将数据结构转为 lawdata.js 格式"""
    def node_to_js(nd):
        s = '{t:"' + nd['t'] + '",n:"' + nd['n'].replace('"', '\\"') + '"'
        if 'c' in nd and nd['c']:
            s += ',c:[' + ','.join(node_to_js(c) for c in nd['c']) + ']'
        if 'a' in nd and nd['a']:
            arts = []
            for num, content in nd['a']:
                c_escaped = content.replace('\\', '\\\\').replace('"', '\\"').replace('\n', '\\n')
                arts.append(f'[{num},"{c_escaped}"]')
            s += ',a:[' + ','.join(arts) + ']'
        s += '}'
        return s

    return 'const DATA=[' + ','.join(node_to_js(d) for d in data) + '];\n'


def validate(data):
    """校验：法条编号必须为 1..N 连续且无重复，结构层级计数正确"""
    arts = []

    def walk(nds):
        for nd in nds:
            if 'a' in nd:
                arts.extend(a[0] for a in nd['a'])
            if 'c' in nd:
                walk(nd['c'])

    walk(data)
    n = len(arts)
    dup = sorted({x for x in arts if arts.count(x) > 1})
    missing = [x for x in range(1, n + 1) if x not in arts]
    if dup:
        print(f'⚠️  法条编号重复: {dup}')
    if missing:
        print(f'⚠️  法条编号缺失: {missing[:20]}...' if len(missing) > 20 else f'⚠️  法条编号缺失: {missing}')
    if not dup and not missing:
        print(f'✅ 法条编号 1..{n} 连续无重复')
    return n


if __name__ == '__main__':
    with open('law_full.txt', 'r', encoding='utf-8') as f:
        text = f.read()

    data = parse_law_text(text)
    js = to_js(data)

    with open('lawdata.js', 'w', encoding='utf-8') as f:
        f.write(js)

    # 统计
    total = validate(data)
    bian = sum(1 for d in data)
    fenbian = sum(1 for d in data for f in d.get('c', []) if f['t'] == 'f')
    zhang = sum(1 for d in data for f in d.get('c', [])
                for z in (f['c'] if f['t'] == 'f' else [f]) if z['t'] == 'z')
    print(f'✅ 转换完成！共 {bian} 编 · {fenbian} 分编 · {zhang} 章 · {total} 条法条')
    print(f'📁 已生成 lawdata.js（{len(js.encode("utf-8")) // 1024} KB）')
