"""Create a small, local, reproducible example library on first run."""
from __future__ import annotations

import hashlib
import math
import re

import pymupdf as pdf
from PySide6.QtGui import QFont, QTextCharFormat
from PySide6.QtWidgets import QTextEdit

from wordio import WordModel


PY = '''"""生成两组演示用衰减信号，单位为秒。仅使用 Python 标准库。"""
from math import cos, exp, log, pi


def displacement(t, rate, frequency=1.0):
    """返回给定时刻的归一化位移。"""
    return exp(-rate * t) * cos(2 * pi * frequency * t)


def samples(rate):
    for i in range(601):
        t = i / 100
        yield t, displacement(t, rate)


if __name__ == "__main__":
    rates = (0.2, 0.6)
    for rate in rates:
        trace = list(samples(rate))
        print(f"衰减系数 {rate:.1f}，半衰期 {log(2) / rate:.2f} 秒")
        print(f"第 3 秒的位移 {trace[300][1]:.4f}")
'''

MATLAB = '''% 两组衰减振动的对比（模拟数据）
t = 0 : 0.01 : 6;
rates = [0.2, 0.6];
colors = [0.16 0.38 0.66; 0.80 0.32 0.22];

figure('Color', 'w');
hold on
for k = 1:numel(rates)
    rate = rates(k);
    x = exp(-rate .* t) .* cos(2 * pi .* t);
    plot(t, x, 'LineWidth', 1.5, 'Color', colors(k, :));
    fprintf('rate = %.1f, t_half = %.2f s, x(3) = %.4f\\n', ...
            rate, log(2) / rate, x(301));
end
hold off
grid on
xlabel('t (s)');
ylabel('x(t)');
legend('rate = 0.2', 'rate = 0.6');
title('Damped oscillations');
'''

HTML = '''<!doctype html>
<html lang="zh-CN">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>演示数据 · 衰减振动</title>
  <style>
    body { max-width: 780px; margin: 4rem auto; padding: 0 6%;
           font: 16px/1.8 "Microsoft YaHei", sans-serif; color: #26394c }
    small { color: #a83c40; letter-spacing: .1em }
    img { width: 100%; height: auto }
    figure { margin: 1.5rem 0 }
    figcaption { font-size: .9rem; color: #556778 }
  </style>
</head>
<body>
  <small>振动分析 / 模拟数据</small>
  <h1>哪组振动衰减得更快？</h1>
  <p>保持初始位移和频率不变，将衰减系数从每秒 0.2 提高至 0.6。</p>
  <figure>
    <img src="振动曲线.png" alt="红色曲线的振幅比蓝色曲线更快接近零">
    <figcaption>图 1　采样间隔为 0.01 秒，两组信号均由公式生成。</figcaption>
  </figure>
  <p>在第 3 秒，两组位移分别为 0.5488 和 0.1653。这个对比仅适用于演示模型。</p>
</body>
</html>
'''

TEMPLATE = '''# 阅读摘录

## 文献
- 题目、作者和年份
- 期刊与 DOI

## 问题与方法
- 作者要解决的问题
- 采用的模型和假设

## 证据
- 页码、图号与原文摘录
- 哪些参数会影响结论

## 下一步
- 与当前模型的差别
- 适合补做的对照实验
'''


def _word():
    model = WordModel()
    editor = QTextEdit()
    model.load(editor)
    cursor = editor.textCursor()

    def line(text, size=12, strong=False):
        fmt = QTextCharFormat()
        fmt.setFontPointSize(size)
        fmt.setFontWeight(QFont.Bold if strong else QFont.Normal)
        if not cursor.atStart():
            cursor.insertBlock()
        cursor.insertText(text, fmt)

    line('衰减系数对振动包络的影响', 20, True)
    line('论文初稿　·　演示数据', 11)
    line('摘要', 14, True)
    line('本文用两组模拟信号比较振幅的衰减速度。保持初始位移与振动频率不变，将衰减系数提高到原来的三倍后，包络的半衰期由 3.47 秒缩短至 1.16 秒。')
    line('1　模型与采样', 14, True)
    line('设归一化位移 x(t) = exp(−bt) cos(2πt)，其中 t 以秒计。令 b 分别取 0.2 和 0.6，每隔 0.01 秒采样一次，记录从第 0 秒到第 6 秒的 601 个样本。')
    line('2　结果', 14, True)
    line('第 3 秒时，两组振动处于相同相位，归一化位移分别为 0.5488 和 0.1653。对包络 exp(−bt) 求解可得半衰期 ln(2)/b，因此半衰期与衰减系数成反比。')
    line('3　讨论', 14, True)
    line('以上比较只涉及理想模型。下一步可以在信号中加入噪声，比较峰值法与曲线拟合法估计半衰期时的偏差。')
    line('说明　本文仅用于演示论文编辑和标注，数据均由公式生成。', 10.5)
    raw = model.dump(editor)
    editor.deleteLater()
    return raw


def _data():
    for i in range(601):
        t = i / 100
        x = math.cos(2 * math.pi * t)
        yield (t, math.exp(-0.2 * t) * x, math.exp(-0.6 * t) * x)


def _paper():
    """One vector page and its figure. No external fonts or network."""
    navy = (0.11, 0.20, 0.30)
    muted = (0.30, 0.38, 0.47)
    blue = (0.16, 0.38, 0.66)
    red = (0.80, 0.32, 0.22)
    rule = (0.82, 0.86, 0.90)
    quote = '半衰期与衰减系数成反比'
    with pdf.open() as doc:
        p = doc.new_page(width=595, height=842)

        def txt(x, y, s, size=12, color=navy, face='china-s'):
            # The CJK built-in font gives Latin digits full Han character widths.
            # Typeset number groups in Helvetica so decimals remain legible.
            pieces = re.findall(r'[ -~]+|[^ -~]+', s) if face == 'china-s' else [s]
            for part in pieces:
                font = 'helv' if face == 'china-s' and part.isascii() else face
                p.insert_text((x, y), part, fontsize=size, fontname=font, color=color)
                x += pdf.get_text_length(part, fontname=font, fontsize=size)

        def line(x1, y1, x2, y2, color=rule, width=0.7):
            p.draw_line((x1, y1), (x2, y2), color=color, width=width)

        txt(49, 50, '振动分析   /   研究简报', 11, red)
        txt(439, 50, '示例项目   ·   模拟数据', 10, muted)
        line(49, 64, 546, 64)
        txt(49, 109, '衰减系数如何影响振幅？', 25)
        txt(49, 143, '两组振动的初始位移和频率相同，衰减系数分别为每秒 0.2 和 0.6。')
        txt(49, 166, '以下曲线由公式生成，用于演示如何对照阅读论文、图表和代码。')
        txt(49, 206, '01    ', 12, red, 'hebo')
        txt(76, 206, '构造两组信号', 15)
        txt(49, 234, 'x(t) = exp(-bt) cos(2πt)             b = 0.2, 0.6             0 ≤ t ≤ 6 s', 13, muted)

        txt(66, 278, '归一化位移', 11, navy)
        for i, c in enumerate((blue, red)):
            x = 338 + 100 * i
            line(x, 274, x + 18, 274, c, 2.2)
            txt(x + 26, 278, ['b = 0.2', 'b = 0.6'][i], 11, c, 'hebo')
        for i, v in enumerate(('1', '0.5', '0', '-0.5', '-1')):
            y = 298 + i * 45
            line(91, y, 523, y, muted if i == 2 else rule)
            txt(80 - 5 * len(v), y + 3, v, 10, muted, 'helv')
        for i in range(7):
            x = 91 + i * 72
            line(x, 298, x, 478)
            txt(x - 3, 496, str(i), 10, muted, 'helv')
        txt(279, 515, '时间（秒）', 10, muted)
        for col, c in ((1, blue), (2, red)):
            points = [(91 + a[0] * 72, 388 - a[col] * 90) for a in _data()]
            p.draw_polyline(points, color=c, width=1.8, lineJoin=1, lineCap=1)
            p.draw_circle(points[300], 3.4, color=c, fill=(1, 1, 1), width=1.7)
        txt(49, 549, '图 1   归一化位移随时间变化。空心圆标出了第 3 秒时的位移。', 10.5, muted)
        txt(49, 591, '02', 12, red, 'hebo')
        txt(76, 591, '比较衰减速度', 15)
        txt(49, 623, '在第 3 秒，蓝色曲线与红色曲线的位移分别为 0.5488 和 0.1653。')
        txt(49, 647, '根据指数包络，半衰期与衰减系数成反比。两组半衰期分别为 3.47 秒和 1.16 秒。')
        line(49, 682, 49, 741, blue, 2)
        txt(66, 701, '可复现性说明', 11, blue)
        txt(66, 727, '每隔 0.01 秒采样一次。用项目内的两个同名脚本可以复算上述数值。', 11)
        line(49, 776, 546, 776)
        txt(49, 799, '演示数据均由数学模型生成，未使用实测记录。', 10, muted)
        txt(521, 799, '1 / 1', 10, muted, 'helv')
        png = p.get_pixmap(clip=pdf.Rect(46, 251, 548, 532), matrix=pdf.Matrix(3, 3)).tobytes('png')
        boxes = [[r.x0 / 595, r.y0 / 842, r.x1 / 595, r.y1 / 842] for r in p.search_for(quote)]
        raw = doc.tobytes(deflate=True)
    anchor = dict(kind='pdf', page=1, quote=quote, label='第 1 页', rects=boxes,
                  source=hashlib.sha256(raw).hexdigest()[:20])
    return raw, png, anchor


def _code_anchor():
    quote = 'rates = (0.2, 0.6)'
    start = PY.index(quote)
    end = start + len(quote)
    first = PY.count('\n', 0, start) + 1
    return dict(kind='text', quote=quote, label=f'第 {first} 行', start=start, end=end,
                line=first, version=hashlib.blake2s(PY.encode(), digest_size=12).hexdigest(),
                before=PY[max(0, start-64):start], after=PY[end:end+64])


def seed(lib):
    """Populate a new library only, using exclusive creation for every file."""
    root = lib.home / '示例项目 · 振动分析'
    if lib.get('roots') is not None or root.exists():
        return
    paper, figure, anchor = _paper()
    word = _word()
    csv = 't_seconds,x_b02,x_b06\n' + ''.join(
        f'{t:.2f},{a:.8f},{b:.8f}\n' for t, a, b in _data())
    root.mkdir()

    def put(name, content, description, tags, status, fav=False):
        path = root / name
        if content is None:
            path.mkdir()
        else:
            with path.open('xb') as f:
                f.write(content if isinstance(content, bytes) else content.encode('utf-8'))
        lib.change(str(path), description=description, tags=tags, status=status, fav=int(fav))
        return str(path)

    lib.change(str(root), description='用两组模拟信号研究振动衰减。悬停可查看文件描述，双击打开文件，选中文字或框选图表即可记录想法。',
               tags='示例, 振动分析', status='进行中')
    put('实验数据', None, '每隔 0.01 秒采样，保存两个衰减系数对应的归一化位移。', '模拟数据', '已完成')
    put('阅读笔记', None, '整理阅读时遇到的模型、关键假设和待复现实验。', '阅读, 摘录', '进行中')
    brief = put('01 衰减振动研究简报.pdf', paper, '单页研究简报。可选择正文，也可框选图中第 3 秒的两个数据点添加想法。', '振动分析, 文献', '阅读中', True)
    draft = put('02 衰减系数与振幅.docx', word, '可编辑的论文初稿。包含摘要、模型、结果和讨论，全部采用演示数据。', '论文, 初稿', '待修改', True)
    py = put('compare_decay.py', PY, '用 Python 标准库生成两组衰减信号，比较半衰期和第 3 秒的位移。', 'Python, 衰减模型', '已完成')
    mat = put('compare_decay.m', MATLAB, '在 MATLAB 中绘制位移曲线，数值可与同名 Python 脚本相互核对。', 'MATLAB, 仿真', '已完成')
    put('实验摘要.html', HTML, '本地网页源文件。展示模拟振动结果，引用同目录下的振动曲线图。', 'HTML, 展示', '待修改')
    put('振动曲线.png', figure, '蓝线与红线分别对应衰减系数 0.2 和 0.6。可在曲线上框选区域记录观察。', '图表, 仿真', '已完成')
    put('实验数据/response.csv', csv, '601 个采样点。三列依次是时间、慢衰减位移、快衰减位移。', 'CSV, 模拟数据', '已完成')
    put('阅读笔记/文献摘录模板.md', TEMPLATE, '复制这份模板记录论文出处、关键证据和下一步实验。', '模板, 笔记', '未读')
    lib.save_note(str(root), '把初稿中的半衰期和图中的取样值分别核对一遍，避免把包络振幅写成瞬时位移。',
                  '待办事项', tag='论文核对', stars=3, link=draft)
    lib.save_note(str(root), '如果加入测量噪声，峰值法和曲线拟合法对半衰期的估计会相差多少？',
                  '创新想法', tag='实验设计', stars=4, link=mat)
    lib.save_note(py, '可以补一组系数 0.4，检查半衰期是否恰好是第一组的一半。',
                  '待解决问题', anchor=_code_anchor(), tag='参数对照', stars=3, link=mat)
    lib.save_note(brief, '包络降至一半时满足 exp(−bt) = 0.5，因此半衰期为 ln(2)/b。可在初稿中补一行推导。',
                  '理论知识', anchor=anchor if anchor['rects'] else None, tag='半衰期', stars=4, link=draft)
    lib.put('roots', [str(root)])
    return str(root)
