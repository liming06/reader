"""File details, independent notes and source previews."""
from look import *
from composer import ThoughtEdit
from formatbar import FormatBar
from notepreview import NotePreview
from functools import partial


def clip(text, n):
    return text if len(text) <= n else text[:n-1] + '…'


def _tone(day, night):
    return night if dark() else day


def _blue():
    return _tone('#007aff', '#479fff')


def _color(value, default='#007aff'):
    c = QColor(value or '')
    return c.name() if c.isValid() else default


def _text_button(button, color):
    button.setStyleSheet(
        'QPushButton {color:%s;min-height:18px;padding:2px 5px;border:0;border-radius:6px;}'
        'QPushButton:hover {background:%s;}' % (color, _tone('#e8edf4', '#3b3e45')))


def hint(p, lib):
    m = lib.meta(p)
    desc = m['description'].strip() or '可在右栏添加描述'
    pieces = [kind(p), m['status'] if m['status'] != '未分类' else '', str(lib.counts[p])+' 条标注']
    try:
        if os.path.isfile(p):
            pieces.append(size_str(os.path.getsize(p)))
        pieces.append(datetime.fromtimestamp(os.path.getmtime(p)).strftime('%Y-%m-%d'))
    except OSError:
        pass

    def safe(t):
        return escape(t).replace('\n', '<br>')

    dim = _tone('#666971', '#aeafb7')
    tags = (f'<tr><td style="color:{dim}">{safe(clip(m["tags"],90))}</td></tr>'
            if m['tags'] else '')
    return ('<table width="326" cellspacing="5" cellpadding="0"><tr><td><b>' +
            safe(clip(short(p), 48)) + '</b></td></tr><tr><td>' + safe(clip(desc, 680)) +
            f'</td></tr>{tags}<tr><td style="color:{dim}"><small>' +
            '　'.join(x for x in pieces if x) + '</small></td></tr></table>')


class Explorer(QTreeWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.setMouseTracking(True)
        self.setIconSize(QSize(18, 18))
        self.setUniformRowHeights(True)
        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.setTextElideMode(Qt.ElideMiddle)
        self.setSelectionBehavior(QAbstractItemView.SelectRows)

    def viewportEvent(self, e):
        if e.type() == QEvent.ToolTip:
            item = self.itemAt(e.pos())
            if item:
                p = getattr(item, 'path', None)
                n = getattr(item, 'note', None)
                if p or n:
                    rect = self.visualItemRect(item)
                    text = (hint(p, self.win.lib) if not n else
                            '<p style="white-space:pre-wrap">' + escape(clip(n['body'], 480)) + '</p>')
                    QToolTip.showText(e.globalPos(), text, self.viewport(), rect, 20000)
                    return True
        return super().viewportEvent(e)


class _Elided(QLabel):
    """Keep paths readable when dragging the splitter, including the extension."""
    def __init__(self, name='', middle=True):
        super().__init__()
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        self.full = ''
        self.mode = Qt.ElideMiddle if middle else Qt.ElideRight

    def setText(self, text):
        self.full = text
        self.refit()

    def refit(self):
        super().setText(self.fontMetrics().elidedText(self.full, self.mode, max(1, self.width()-2)))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.refit()


class _Combo(QComboBox):
    def __init__(self):
        super().__init__()
        self.setStyleSheet('QComboBox::down-arrow {width:0px;height:0px;image:none;}')
        self.setCursor(Qt.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        x, y = self.width() - 15, self.height() / 2
        p.setPen(QPen(QColor(_tone('#767a83', '#a7abb3')), 1.6, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        p.drawPolyline([QPointF(x-4, y-2), QPointF(x, y+2), QPointF(x+4, y-2)])
        p.end()

    def wheelEvent(self, event):
        # Scrolling past an inspector field should never edit its value.
        event.ignore()


class _DoneBox(QCheckBox):
    def __init__(self):
        super().__init__('已完成')
        self.setCursor(Qt.PointingHandCursor)
        self.setStyleSheet(f"""
            QCheckBox {{spacing:7px;}}
            QCheckBox::indicator {{width:14px;height:14px;border-radius:4px;
                                  border:1px solid {_tone('#bdc1c9','#73767e')};}}
            QCheckBox::indicator:hover,QCheckBox::indicator:focus {{border-color:{_blue()};}}
            QCheckBox::indicator:checked {{background:#007aff;border-color:#007aff;}}
        """)

    def paintEvent(self, event):
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            p.setPen(QPen(QColor('white'), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            y = self.height() / 2
            p.drawPolyline([QPointF(4, y), QPointF(7, y+3), QPointF(12, y-3)])
            p.end()


class _Swatch(QAbstractButton):
    def __init__(self, value, name):
        super().__init__()
        self.value = value
        self.setAccessibleName(name)
        self.setToolTip(name)
        self.setCursor(Qt.PointingHandCursor)
        self.setFixedSize(28, 28)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setCheckable(True)

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setBrush(Qt.NoBrush)
        if self.isChecked() or self.hasFocus():
            painter.setPen(QPen(QColor(_blue()), 1.6))
            painter.drawEllipse(QRectF(1.5, 1.5, 25, 25))
        painter.setBrush(QColor(self.value))
        painter.setPen(QPen(QColor(0, 0, 0, 32), 1))
        radius = 10.7 if self.underMouse() else 9.7
        painter.drawEllipse(QPointF(14, 14), radius, radius)
        if self.isChecked():
            ink = '#1d2025' if QColor(self.value).lightness() > 171 else '#ffffff'
            painter.setPen(QPen(QColor(ink), 1.9, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.drawPolyline([QPointF(10, 14), QPointF(13, 17), QPointF(18.5, 11)])
        painter.end()


class NoteDialog(QDialog):
    """A note can retain its own ink even if its category changes."""
    def __init__(self, win, path, anchor=None, n=None):
        super().__init__(win)
        self.win = win
        self.n = n or {}
        self.path = path
        self.anchor = anchor if anchor is not None else self.n.get('anchor', {})
        self.setWindowTitle('编辑想法' if n else '添加想法')
        self.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
        screen=win.screen().availableGeometry() if hasattr(win,'screen') else QApplication.primaryScreen().availableGeometry()
        self.resize(min(804,screen.width()-50),min(756 if self.anchor.get('quote') else 716,max(510,screen.height()-70)))
        self.setMinimumWidth(710)
        self.setObjectName('noteSheet')
        panel = _tone('#ffffff', '#25262a')
        surface = _tone('#f4f5f7', '#313238')
        edge = _tone('#e5e6eb', '#45464b')
        muted = _tone('#64666e', '#c1c3ca')
        self.setStyleSheet(f"""
            QDialog#noteSheet {{background:{panel};}}
            QTextEdit#thought {{border:1px solid {edge};border-radius:10px;padding:8px;background:{panel};}}
            QTextEdit#thought:focus {{border-color:{_blue()};}}
            QLineEdit#detailField,QComboBox#choice {{
                border:1px solid {surface};padding:5px 8px;border-radius:8px;background:{surface};
            }}
            QLineEdit#detailField {{min-height:30px;padding:0px 8px;}}
            QLineEdit#detailField:focus,QComboBox#choice:focus {{border-color:{_blue()};background:{panel};}}
            QPlainTextEdit#excerpt {{background:{surface};color:{muted};font-size:13px;border:none;
                                    border-radius:8px;padding:4px 8px;}}
            QPushButton#primary {{background:#007aff;border-radius:8px;color:#ffffff;padding:6px 17px;}}
            QPushButton#primary:hover {{background:#006fe8;}}
            QPushButton#primary:disabled {{background:{_tone('#b0cff7','#365475')};}}
        """)
        l = box(self, True, 9, (20, 16, 20, 14))
        heading = box(gap=8)
        badge = label()
        badge.setPixmap(fileicon(path).pixmap(23, 23))
        heading.addWidget(badge)
        name = _Elided('title')
        name.setText(short(path))
        name.setToolTip(path)
        heading.addWidget(name, 1)
        scope = '整个文件夹' if os.path.isdir(path) else '整个文件' if path else '未关联文件'
        heading.addWidget(label(self.anchor.get('label') or scope, 'small'))
        l.addLayout(heading)

        if self.anchor.get('quote'):
            q = QPlainTextEdit()
            q.setObjectName('excerpt')
            q.setReadOnly(True)
            q.setAccessibleName('原文摘录')
            q.setPlainText(self.anchor['quote'])
            q.setTabChangesFocus(True)
            q.setFixedHeight(64 if len(self.anchor['quote']) > 36 or '\n' in self.anchor['quote'] else 40)
            l.addWidget(q)

        self.body = ThoughtEdit(self.n,win.lib.images(n['id']) if self.n.get('rich') else {})
        self.tools=FormatBar(self.body)
        l.addWidget(self.tools)
        self.body.setObjectName('thought')
        self.body.setAccessibleName('想法内容')
        self.body.setPlaceholderText('记录想法，或留空仅高亮选区…' if self.anchor else '写下想法，可直接粘贴截图、网址或拖入图片…')
        self.body.setMinimumHeight(115)
        self.body.setTabChangesFocus(True)
        l.addWidget(self.body, 1)

        h = box(gap=10)
        self.cat = _Combo()
        self.cat.setAccessibleName('想法分类')
        self.cat.setObjectName('choice')
        self.cat.addItems(CATS.keys())
        self.cat.setCurrentText(self.n.get('cat', '创新想法'))
        self.stars = _Combo()
        self.stars.setAccessibleName('重要程度')
        self.stars.setObjectName('choice')
        self.stars.addItems(['重要程度'] + ['★' * x for x in range(1, 6)])
        self.stars.setCurrentIndex(self.n.get('stars', 0))
        self.donebox = _DoneBox()
        self.donebox.setChecked(bool(self.n.get('done', 0)))
        h.addWidget(self.cat, 4)
        h.addWidget(self.stars, 3)
        h.addSpacing(5)
        h.addWidget(self.donebox)
        l.addLayout(h)

        h = box(gap=3)
        h.addWidget(label('高亮颜色' if self.anchor else '标记颜色', 'small'))
        h.addSpacing(5)
        self.swatches = {}
        self.color = _color(self.n.get('color'), CATS[self.cat.currentText()])
        self._follow = not self.n.get('color')
        for category, color in CATS.items():
            swatch = _Swatch(color, category + '的默认颜色')
            swatch.clicked.connect(lambda checked=False, value=color: self.set_color(value))
            self.swatches[color] = swatch
            h.addWidget(swatch)
        self.custom = _Swatch(self.color, '修改自定义颜色')
        self.custom.clicked.connect(self.pick_color)
        h.addWidget(self.custom)
        h.addStretch()
        self.pick = btn('自定义…', self.pick_color)
        _text_button(self.pick, _blue())
        h.addWidget(self.pick)
        self.reset = btn('跟随分类', self.follow_category)
        _text_button(self.reset, _blue())
        h.addWidget(self.reset)
        l.addLayout(h)
        self.cat.currentTextChanged.connect(self.changed_category)
        self.set_color(self.color, self._follow)

        self.tags = QLineEdit(self.n.get('tag', ''))
        self.tags.setObjectName('detailField')
        self.tags.setAccessibleName('标签')
        self.tags.addAction(icon('tag'), QLineEdit.LeadingPosition)
        self.tags.setPlaceholderText('添加标签，用逗号分隔')
        self.tags.setClearButtonEnabled(True)
        l.addWidget(self.tags)
        h = box(gap=8)
        self.link = QLineEdit(self.n.get('link', ''))
        self.link.setObjectName('detailField')
        self.link.setAccessibleName('关联文件路径')
        self.link.addAction(icon('file'), QLineEdit.LeadingPosition)
        self.link.setPlaceholderText('关联论文、代码或实验结果')
        self.link.setClearButtonEnabled(True)
        self.link.textChanged.connect(self.link.setToolTip)
        self.link.setToolTip(self.link.text())
        h.addWidget(self.link, 1)
        choose = btn('选择文件…', self.choose)
        _text_button(choose, _blue())
        h.addWidget(choose)
        l.addLayout(h)
        l.addSpacing(2)
        l.addWidget(line())
        bar = box(gap=10)
        if n:
            delete = btn('删除', self.remove)
            _text_button(delete, _tone('#d93832', '#ff6961'))
            bar.addWidget(delete)
        bar.addWidget(label('Ctrl + K 插入链接     Ctrl + V 粘贴截图','small'))
        bar.addStretch()
        bar.addWidget(label('Ctrl + Enter', 'small'))
        bar.addWidget(btn('取消', self.reject))
        self.save_button = btn('保存', self.accept, style='primary')
        bar.addWidget(self.save_button)
        l.addLayout(bar)
        self.body.textChanged.connect(self.refresh_save)
        self.refresh_save()
        for key in ('Ctrl+Return', 'Ctrl+Enter'):
            QShortcut(QKeySequence(key), self, activated=self.accept)
        self.body.setFocus()

    def set_color(self, value, follow=False):
        self.color = _color(value)
        self._follow = follow
        for color, swatch in self.swatches.items():
            swatch.setChecked(self.color == color)
        self.custom.value = self.color
        self.custom.setChecked(True)
        self.custom.setVisible(self.color not in self.swatches)
        self.custom.setToolTip('自定义颜色  ' + self.color.upper())
        self.custom.update()
        self.reset.setVisible(not follow)

    def pick_color(self):
        self.custom.setChecked(True)
        color = QColorDialog.getColor(QColor(self.color), self, '自定义颜色')
        if color.isValid():
            self.set_color(color.name())

    def changed_category(self, category):
        if self._follow:
            self.follow_category()

    def follow_category(self):
        self.set_color(CATS[self.cat.currentText()], True)

    def refresh_save(self):
        filled = bool(self.body.toPlainText().strip())
        self.save_button.setEnabled(filled or bool(self.anchor))
        self.save_button.setText('仅高亮' if self.anchor and not filled else '保存')

    def choose(self):
        start = self.path if os.path.isdir(self.path) else os.path.dirname(self.path)
        p = QFileDialog.getOpenFileName(self, '关联文件', start)[0]
        if p:
            self.link.setText(norm(p))

    def remove(self):
        if self.win.ask('删除这条想法？', '将移除对应高亮，原文件保持不变。'):
            self.win.lib.remove_note(self.n)
            super().accept()

    def accept(self):
        text,rich,images = self.body.payload()
        if not text:
            if self.anchor:
                text = '重点标记'
            else:
                self.body.setFocus()
                return
        self.win.lib.save_note(self.path, text, self.cat.currentText(), self.anchor,
                               self.tags.text().strip(), self.stars.currentIndex(),
                               norm(self.link.text().strip()), self.donebox.isChecked(),
                               self.n.get('id'), color=self.color, rich=rich, images=images)
        super().accept()


class Card(QFrame):
    def __init__(self, win, n):
        super().__init__()
        self.n = n
        self.win = win
        self.setObjectName('note')
        self.setCursor(Qt.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Maximum)
        self.setFocusPolicy(Qt.StrongFocus)
        self.setAccessibleName(n['cat'] + '，' + n['body'])
        self.highlight(False)
        layout = box(self, True, 6, (13, 9, 11, 11))
        top = box(gap=6)
        marker = label()
        marker.setFixedSize(10, 10)
        color = _color(n['color'])
        marker.setStyleSheet(f'background:{color};border-radius:5px;border:1px solid rgba(0,0,0,18);')
        top.addWidget(marker)
        top.addWidget(label(n['cat'], 'heading'))
        anchor = _Elided('small', False)
        anchor.setText(n['anchor'].get('label', ''))
        anchor.setToolTip(anchor.full)
        top.addWidget(anchor, 1)
        if n['done']:
            done = label()
            done.setPixmap(icon('check', '#34ab61').pixmap(16, 16))
            done.setToolTip('已完成')
            top.addWidget(done)
        edit = btn('', lambda: win.edit_note(n), tip='编辑想法')
        edit.setAccessibleName('编辑想法')
        edit.setIcon(icon('note', _tone('#666b75', '#c5c6cd')))
        edit.setIconSize(QSize(16, 16))
        edit.setFixedSize(24, 24)
        edit.setStyleSheet('QPushButton {padding:0;border:0;min-height:20px;min-width:20px;}'
                           'QPushButton:hover {background:rgba(128,128,128,35);}')
        top.addWidget(edit)
        layout.addLayout(top)

        quote = n['anchor'].get('quote', '')
        if quote:
            q = box(gap=8)
            rule = QFrame()
            rule.setStyleSheet(f'background:{color};border-radius:1px;')
            rule.setFixedWidth(3)
            q.addWidget(rule)
            text = label(clip(' '.join(quote.split()), 87), 'small', True)
            text.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            text.setToolTip(escape(clip(quote, 560)))
            q.addWidget(text, 1)
            layout.addLayout(q)

        if n.get('rich'):
            self.preview=NotePreview(win,n)
            layout.addWidget(self.preview)
        elif n['body'] and not (quote and n['body'] in ('重点标记','文字高亮')):
            t = label(clip(n['body'], 310), '', True)
            t.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            if len(n['body']) > 310:
                t.setToolTip(escape(clip(n['body'], 720)))
            layout.addWidget(t)
        if n['tag'] or n['stars']:
            meta = box(gap=8)
            if n['stars']:
                star = label('★' * n['stars'], 'small')
                star.setStyleSheet(f"color:{_tone('#c9810a', '#ffbe3d')};")
                meta.addWidget(star)
            tag = _Elided('small', False)
            tag.setText(n['tag'])
            tag.setToolTip(n['tag'])
            meta.addWidget(tag, 1)
            layout.addLayout(meta)

        if n['link']:
            self.link = btn('', lambda: win.open_file(n['link']), tip=n['link'])
            self.link.setMinimumWidth(0)
            self.link.setMaximumWidth(16777215)
            self.link.setIcon(icon('file', _blue()))
            self.link.setIconSize(QSize(15, 15))
            self.link.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            self.link.setStyleSheet('QPushButton {color:%s;text-align:left;font-size:12px;'
                                    'min-height:18px;padding:0px;border:0;}'
                                    'QPushButton:hover {text-decoration:underline;}' % _blue())
            layout.addWidget(self.link)
        self.setToolTip('单击查看原文，右键展开操作' if n['anchor'] else '单击打开，右键展开操作')

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if self.n['link']:
            text = self.link.fontMetrics().elidedText(short(self.n['link']), Qt.ElideMiddle,
                                                      max(1, self.width() - 56))
            self.link.setText(text.replace('&', '&&'))

    def highlight(self, on):
        blue = _blue()
        bg = _tone('#edf5ff', '#203750') if on else _tone('#f6f6f8', '#303136')
        hover = _tone('#eef1f5', '#383940') if not on else bg
        border = blue if on else 'transparent'
        self.setStyleSheet(f"""
            QFrame#note {{border:1px solid {border};background:{bg};border-radius:12px;}}
            QFrame#note:hover {{background:{hover};}}
            QFrame#note:focus {{border-color:{blue};}}
        """)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.LeftButton and self.rect().contains(e.position().toPoint()):
            self.win.follow(self.n)
        else:
            super().mouseReleaseEvent(e)

    def keyPressEvent(self, e):
        if e.key() in (Qt.Key_Return, Qt.Key_Enter, Qt.Key_Space):
            self.win.follow(self.n)
        else:
            super().keyPressEvent(e)

    def contextMenuEvent(self, e):
        self.win.note_menu(self.n, e.globalPos())


class Inspector(QWidget):
    def __init__(self, win):
        super().__init__()
        self.win = win
        self.lib = win.lib
        self.cards = {}
        self.path = None
        self.setObjectName('side')
        self.setMinimumWidth(255)
        self.loading = False
        self.pending = False
        self.timer = QTimer(self, interval=280, singleShot=True)
        self.timer.timeout.connect(self.flush)
        outer = box(self, True, 0)
        header = QWidget()
        header.setObjectName('cardArea')
        header.setAttribute(Qt.WA_StyledBackground, True)
        header.setFixedHeight(54)
        h = box(header, gap=6, pad=(18, 0, 14, 0))
        h.addWidget(label('信息与标注', 'title'), 1)
        self.star = btn('', self.favorite, 'star', '收藏或取消收藏  Ctrl+D')
        self.star.setIconSize(QSize(19, 19))
        self.star.setAccessibleName('收藏或取消收藏')
        h.addWidget(self.star)
        outer.addWidget(header)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        outer.addWidget(self.scroll, 1)
        pane = QWidget()
        pane.setObjectName('cardArea')
        self.scroll.setWidget(pane)
        self.layout_ = box(pane, True, 10, (16, 16, 16, 18))
        layout = self.layout_

        h = box(gap=10)
        self.badge = label()
        self.badge.setFixedSize(34, 40)
        self.badge.setAlignment(Qt.AlignCenter)
        h.addWidget(self.badge)
        v = box(vertical=True, gap=3)
        self.title = _Elided('title')
        self.detail = _Elided('small', False)
        v.addWidget(self.title)
        v.addWidget(self.detail)
        h.addLayout(v, 1)
        layout.addLayout(h)

        self.meta_box = QWidget()
        layout.addWidget(self.meta_box)
        meta = box(self.meta_box, True, 8)
        h = box()
        self.name = label('文件描述', 'heading')
        h.addWidget(self.name)
        self.saved = label('', 'small')
        h.addStretch()
        h.addWidget(self.saved)
        meta.addSpacing(1)
        meta.addLayout(h)
        self.desc = QPlainTextEdit()
        self.desc.setObjectName('summary')
        self.desc.setAccessibleName('总体描述')
        self.desc.setPlaceholderText('写下用途或进度，悬停时可查看')
        self.desc.setFixedHeight(92)
        self.desc.setTabChangesFocus(True)
        self.desc.textChanged.connect(self.defer)
        self.desc.document().documentLayout().documentSizeChanged.connect(self.resize_summary)
        self.desc.installEventFilter(self)
        meta.addWidget(self.desc)
        h = box(gap=8)
        self.status = _Combo()
        self.status.setObjectName('fileStatus')
        self.status.addItems(STATES)
        self.status.setAccessibleName('状态')
        self.status.setToolTip('文件状态')
        self.status.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self.status.currentIndexChanged.connect(self.defer)
        self.tags = QLineEdit()
        self.tags.setObjectName('fileTags')
        self.tags.setAccessibleName('文件标签')
        self.tags.setPlaceholderText('添加标签')
        self.tags.setToolTip('可用逗号分隔多个标签')
        self.tags.textEdited.connect(self.defer)
        self.tags.returnPressed.connect(self.flush)
        self.tagIcon = self.tags.addAction(icon('tag'), QLineEdit.LeadingPosition)
        h.addWidget(self.status)
        h.addWidget(self.tags, 1)
        meta.addLayout(h)
        meta.addSpacing(6)
        meta.addWidget(line())

        bar = box(gap=7)
        bar.addWidget(label('想法', 'heading'))
        self.count = label('', 'small')
        self.count.setAlignment(Qt.AlignCenter)
        bar.addWidget(self.count)
        bar.addStretch()
        self.add = btn('添加想法', win.annotate, tip='为选区或整个文件记录想法  Ctrl+M')
        self.add.setIconSize(QSize(15, 15))
        bar.addWidget(self.add)
        layout.addLayout(bar)
        self.list = box(vertical=True, gap=10)
        layout.addLayout(self.list)
        layout.addStretch(1)
        self._night = None
        self._sync_theme()

    def _sync_theme(self):
        night = dark()
        if night == self._night:
            return
        self._night = night
        surface = _tone('#f5f5f7', '#303136')
        hover = _tone('#dedfe3', '#4f5058')
        canvas = _tone('#ffffff', '#242528')
        self.setStyleSheet(f"""
            QPlainTextEdit#summary,QComboBox#fileStatus,QLineEdit#fileTags {{
                border:1px solid {surface};background:{surface};border-radius:9px;padding:5px 7px;
            }}
            QLineEdit#fileTags {{min-height:30px;padding:0 7px;}}
            QPlainTextEdit#summary:hover,QLineEdit#fileTags:hover,QComboBox#fileStatus:hover {{
                border-color:{hover};
            }}
            QPlainTextEdit#summary:focus,QLineEdit#fileTags:focus,QComboBox#fileStatus:focus {{
                border-color:{_blue()};background:{canvas};
            }}
        """)
        self.count.setStyleSheet(f'background:{surface};border-radius:9px;padding:1px 6px;min-width:8px;')
        self.tagIcon.setIcon(icon('tag', _tone('#787a82', '#b0b3bd')))
        _text_button(self.add, _blue())
        self.add.setIcon(icon('plus', _blue()))

    def eventFilter(self, obj, event):
        if obj is self.desc:
            if event.type() == QEvent.FocusOut:
                self.flush()
            elif event.type() == QEvent.KeyPress and event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() & Qt.ControlModifier:
                self.desc.clearFocus()
                return True
        return super().eventFilter(obj, event)

    def resize_summary(self, size):
        # QPlainTextDocumentLayout reports its height in visible lines.
        target = min(146, max(92, 22 + int(size.height() * self.desc.fontMetrics().lineSpacing())))
        if target != self.desc.height():
            self.desc.setFixedHeight(target)

    def defer(self, *args):
        if not self.loading and self.path:
            self.pending = True
            self.timer.start()
            self.saved.setText('保存中…')

    def flush(self):
        if self.path and self.pending:
            self.timer.stop()
            self.lib.change(self.path, description=self.desc.toPlainText(),
                            tags=self.tags.text(), status=self.status.currentText())
            self.pending = False
            self.saved.setText('已保存')
            self.win.sync_row(self.path)
            QToolTip.hideText()

    def favorite(self):
        if not self.path:
            return
        self.flush()
        self.lib.change(self.path, fav=int(not self.lib.meta(self.path)['fav']))
        self.update_star()
        self.win.sync_row(self.path)

    def update_star(self):
        self.star.setVisible(bool(self.path))
        self.star.setEnabled(bool(self.path))
        favorite = self.lib.meta(self.path)['fav']
        self.star.setIcon(icon('star', '#f4ac17', '#ffbe32') if favorite else icon('star'))
        self.star.setToolTip(('取消收藏' if favorite else '添加到收藏') + '   Ctrl+D')

    def load(self, p, force=False):
        p = p or ''
        self._sync_theme()
        if self.path == p and not force:
            return
        self.flush()
        self.path = p
        self.loading = True
        m = self.lib.meta(p)
        self.meta_box.setVisible(bool(p))
        self.update_star()
        self.badge.setPixmap(fileicon(p).pixmap(34, 34))
        self.title.setText(short(p))
        self.title.setToolTip(p)
        isdir = os.path.isdir(p)
        self.name.setText('文件夹描述' if isdir else '文件描述')
        try:
            detail = kind(p) + ('  ·  ' + size_str(os.path.getsize(p)) if not isdir else '') if p else ''
            self.detail.setText((detail + '  ·  ' + datetime.fromtimestamp(os.path.getmtime(p)).strftime('%Y-%m-%d'))
                                if p else '未关联文件的想法')
        except OSError:
            self.detail.setText('原文件已移动，想法仍保留')
        self.desc.setPlainText(m['description'])
        self.tags.setText(m['tags'])
        self.tags.setCursorPosition(0)
        self.status.setCurrentText(m['status'])
        self.saved.setText('自动保存')
        self.loading = False
        self.draw_notes()
        self.scroll.verticalScrollBar().setValue(0)

    def draw_notes(self):
        while self.list.count():
            old = self.list.takeAt(0).widget()
            if old:
                old.hide()
                old.deleteLater()
        self.cards = {}
        notes = self.lib.notes(self.path)
        self.count.setText(str(len(notes)))
        for n in notes:
            card = Card(self.win, n)
            self.list.addWidget(card)
            self.cards[n['id']] = card
        if not notes:
            text = ('选中内容后按 Ctrl+M 添加想法' if self.path and os.path.isfile(self.path)
                    else '还没有想法')
            empty = label(text, 'small', True)
            empty.setAlignment(Qt.AlignCenter)
            empty.setContentsMargins(5, 15, 5, 15)
            self.list.addWidget(empty)

    def focus_note(self, nid):
        for i, card in self.cards.items():
            card.highlight(i == nid)
        if nid in self.cards:
            self.scroll.ensureWidgetVisible(self.cards[nid])
