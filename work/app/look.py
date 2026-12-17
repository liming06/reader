from PySide6.QtCore import *
from PySide6.QtWidgets import *
from PySide6.QtGui import *
from PySide6.QtSvg import QSvgRenderer
from library import *
from functools import lru_cache

paths={
'library':'M3 4h4v16H3z M10 4h3v16h-3z M15 5l4-1 3 15-4 1z',
'folder':'M2 7V5q0-1 2-1h5l3 3h8q2 0 2 2v9q0 2-2 2H4q-2 0-2-2z M2 10h20',
'addfolder':'M2 8V6q0-2 2-2h5l3 3h8q2 0 2 2v10q0 1-2 1H4q-2 0-2-2z M9 14h6 M12 11v6',
'note':'M20 12v7q0 2-2 2H5q-2 0-2-2V6q0-2 2-2h8 M9 15l1-4 9-9 3 3-9 9z',
'bulb':'M9 18h6M10 21h4M9 15c0-2-3-3-3-7a6 6 0 1 1 12 0c0 4-3 5-3 7z',
'file':'M14 2H6Q4 2 4 4v16q0 2 2 2h12q2 0 2-2V8z M14 2v6h6 M8 12h8 M8 16h6',
'open':'M2 17V6q0-2 2-2h5l3 3h7v3 M2 19h17l3-9H6z',
'plus':'M5 12h14 M12 5v14','search':'M17 10a7 7 0 1 0-14 0a7 7 0 1 0 14 0M15 15l6 6',
'star':'M12 2l3 6.4 7 .9-5.1 5 1.3 7L12 18l-6.2 3.3 1.3-7-5.1-5 7-.9z',
'time':'M21 12a9 9 0 1 0-18 0a9 9 0 1 0 18 0M12 7v6l4 2',
'check':'M9 3H5q-2 0-2 2v14q0 2 2 2h14q2 0 2-2V9 M7 11l5 5 10-12',
'back':'M19 12H5l7-7M5 12l7 7','up':'M12 20V4l-7 7M12 4l7 7',
'reload':'M20 8a9 9 0 1 0 0 8M20 3v6h-6',
'panel':'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1z M14 4v16',
'leftpanel':'M4 4h16q1 0 1 1v14q0 1-1 1H4q-1 0-1-1V5q0-1 1-1z M10 4v16',
'export':'M12 3v12l-4-4M12 15l4-4M4 14v6h16v-6',
'more':'M5 12h.5M12 12h.5M19 12h.5',
'tag':'M3 4h9l9 9-8 8-10-10z M8 8h.5',
}
paths.update({
    'focus':'M3 9V5Q3 3 5 3h4M15 3h4q2 0 2 2v4M21 15v4q0 2-2 2h-4M9 21H5q-2 0-2-2v-4',
    'eye':'M1.5 12S5 4.5 12 4.5 22.5 12 22.5 12 19 19.5 12 19.5 1.5 12 1.5 12zM15.5 12a3.5 3.5 0 1 1-7 0 3.5 3.5 0 1 1 7 0',
    'moon':'M9 2.7a9.6 9.6 0 1 0 12.3 12.2A9.4 9.4 0 0 1 9 2.7z',
    'sun':'M12 1v2.5M12 20.5V23M1 12h2.5M20.5 12H23M4.1 4.1l1.8 1.8M18.1 18.1l1.8 1.8M4.1 19.9l1.8-1.8M18.1 5.9l1.8-1.8M17 12a5 5 0 1 0-10 0 5 5 0 0 0 10 0',
    'x':'M6 6l12 12M18 6L6 18','left':'M15 5l-7 7 7 7','right':'M9 5l7 7-7 7',
    'dots':'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0M8 12h.1M12 12h.1M16 12h.1',
    'drive':'M2 15l3-10h14l3 10v4H2zM2 14h20M17 16.5h2',
    'grid':'M4 3h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1V4q0-1 1-1z M15 3h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1V4q0-1 1-1z M4 14h5q1 0 1 1v5q0 1-1 1H4q-1 0-1-1v-5q0-1 1-1z M15 14h5q1 0 1 1v5q0 1-1 1h-5q-1 0-1-1v-5q0-1 1-1z',
})
brand="""<svg width="64" height="64" viewBox="0 0 64 64" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="sky" x1="0" x2=".3" y1="0" y2="1"><stop stop-color="#56c9ff"/><stop offset=".6" stop-color="#147fff"/><stop offset="1" stop-color="#2951d9"/></linearGradient></defs><rect x="1" y="1" width="62" height="62" rx="16" fill="url(#sky)"/><path fill="#b8ebff" d="M11 15q10-2 19 3v34q-7-5-19-4z"/><path fill="white" d="M14 13q9 0 16 4v31q-7-4-16-4zM34 17q8-4 17-4v13L34 43z"/><path fill="white" d="M35 48l3-6 14-14q2-2 4 0t0 4L42 46l-7 2z"/><path stroke="#82c6ff" stroke-width="2.2" stroke-linecap="round" d="M18 23l7 2M18 29l7 2M18 35l5 1.4"/></svg>"""
def render(svg,n):
    px=QPixmap(n,n)
    px.fill(Qt.transparent)
    paint=QPainter(px)
    QSvgRenderer(svg.encode()).render(paint)
    paint.end()
    return px
def dark():
    return QApplication.palette().color(QPalette.Window).lightness()<128
@lru_cache(256)
def symbol(k,c,f):
    d=paths.get(k,paths['file'])
    return QIcon(render(f'<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path stroke="{c}" stroke-width="{3.5 if k=="more" else 1.75}" fill="{f}" stroke-linejoin="round" stroke-linecap="round" d="{d}"/></svg>',64))
def icon(k,c=None,f='none'):
    return symbol(k,c or ('#c2ccda' if dark() else '#505b6a'),f)
def logo():
    return QIcon(render(brand,128))
@lru_cache(128)
def badge(suffix):
    c,txt={'.pdf':('#ff4843','PDF'),'.docx':('#2983eb','W'),'.doc':('#2983eb','W'),'.m':('#ff9235','M'),'.py':('#3679b7','Py'),'.html':('#f36d37','H'),'.htm':('#f36d37','H'),'.md':('#637c98','M'),'.tex':('#32a798','TeX'),'.csv':('#32af72','CSV'),'.xlsx':('#2bab6b','X')}.get(suffix,('#9777ec','') if suffix in PAPER else ('#8796ab',suffix[1:4].upper()))
    detail=('<text x="15" y="24" fill="white" font-size="'+str(10 if len(txt)>2 else 13)+'" font-weight="bold" font-family="Segoe UI" text-anchor="middle">'+escape(txt)+'</text>') if txt else '<path fill="white" d="M7 23l5-6 4 4 4-7 4 9z"/><circle cx="10" cy="13" r="2.4" fill="white"/>'
    return QIcon(render(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"><defs><linearGradient id="p" x1="0" x2="0" y1="0" y2="1"><stop stop-color="{QColor(c).lighter(120).name()}"/><stop offset="1" stop-color="{c}"/></linearGradient></defs><path fill="url(#p)" d="M7 1h11l9 9v18q0 3-3 3H7q-3 0-3-3V4q0-3 3-3z"/><path d="M18 1v6q0 3 3 3h6" fill="#ffffff" fill-opacity=".74"/>{detail}</svg>',96))
@lru_cache(1)
def foldericon():
    return QIcon(render('<svg viewBox="0 0 32 32" xmlns="http://www.w3.org/2000/svg"><defs><linearGradient id="f" x1="0" x2="0" y1="0" y2="1"><stop stop-color="#93ddff"/><stop offset="1" stop-color="#38a8f5"/></linearGradient></defs><path d="M1 8Q1 4 4 4h8l3 3h13q3 0 3 3v14q0 4-4 4H5q-4 0-4-4Z" fill="#319ced"/><rect x="3" y="9" width="26" height="16" fill="#d7f2ff" rx="2"/><rect x="1" y="10" width="30" height="17" rx="3" fill="url(#f)"/></svg>',96))
def fileicon(p):
    if not p:return icon('bulb','#d99424')
    return foldericon() if os.path.isdir(p) else badge(ext(p))
def box(parent=None,vertical=False,gap=6,pad=(0,0,0,0)):
    l=(QVBoxLayout if vertical else QHBoxLayout)(parent)
    l.setContentsMargins(*pad)
    l.setSpacing(gap)
    return l
def label(s='',obj='',wrap=False):
    t=QLabel(s)
    t.setObjectName(obj)
    t.setTextFormat(Qt.PlainText)
    t.setWordWrap(wrap)
    return t
def btn(s,fn=None,ico=None,tip='',style=''):
    b=QPushButton(s)
    b.setObjectName(style)
    if ico:b.setIcon(icon(ico));b.setProperty('symbol',ico)
    if not s:b.setFixedWidth(32);b.setIconSize(QSize(18,18))
    b.setCursor(Qt.PointingHandCursor)
    if tip:b.setToolTip(tip)
    if fn:b.clicked.connect(lambda _=False:fn())
    b.setAutoDefault(False)
    return b
def line(v=False):
    w=QFrame()
    w.setObjectName('rule')
    if v:w.setFixedSize(1,20)
    else:w.setFixedHeight(1)
    return w
def style(app,night):
    if night:
        paper,base,tint,fg,mut,border,hv,sel,blue,alt,field='#232426','#1b1c1e','#303135','#f1f2f5','#a5a8b1','#393a3f','#35363b','#27476c','#68adff','#292a2d','#313237'
    else:
        paper,base,tint,fg,mut,border,hv,sel,blue,alt,field='#ffffff','#f2f3f6','#eceef2','#202125','#717480','#e5e6eb','#ebedf1','#dcebff','#006bde','#f7f8fa','#f3f4f7'
    palette=QPalette()
    for role,c in [(QPalette.Window,base),(QPalette.Base,paper),(QPalette.Button,paper),(QPalette.AlternateBase,alt),(QPalette.Text,fg),(QPalette.WindowText,fg),(QPalette.ToolTipBase,paper),(QPalette.ToolTipText,fg),(QPalette.ButtonText,fg),(QPalette.Highlight,'#007aff'),(QPalette.HighlightedText,'#ffffff'),(QPalette.PlaceholderText,mut),(QPalette.Link,blue)]:palette.setColor(role,QColor(c))
    app.setPalette(palette)
    app.setStyleSheet(f"""
QMainWindow,QStatusBar,#navigator {{ background:{base}; color:{fg}; }}
QDialog,#tools,#sheet,#side,#library,#cardArea,QMenu,#workspace {{ background:{paper}; }}
QSplitter::handle,#rule {{ background:{border}; }}
QSplitter::handle:hover {{ background:{blue}; }}
QLabel#small,QLabel#dim {{ color:{mut}; }}
QLabel#small {{ font-size:12px; }}
QLabel#title {{ font-weight:600; font-size:16px; }}
QLabel#brand {{ font-size:20px; font-weight:700; }}
QLabel#heading {{ font-weight:600; }}
QLabel#section {{ font-size:12px; font-weight:600; color:{mut}; }}
QLabel#link {{ color:{blue}; }}
QMenu {{ border:1px solid {border}; padding:5px; border-radius:10px; }}
QMenu::item {{ padding:7px 24px 7px 16px; border-radius:6px; }}
QMenu::separator {{ height:1px; margin:5px; background:{border}; }}
QMenu::item:selected {{ background:#007aff; color:white; }}
QMenu::item:disabled {{ color:{mut}; }}
QPushButton,QToolButton {{ padding:5px 8px; min-height:19px; border:0; border-radius:8px; color:{fg}; background:transparent; }}
QPushButton:hover,QToolButton:hover {{ background:{hv}; }}
QPushButton:checked,QToolButton:checked,QPushButton:pressed,QToolButton:pressed {{ color:{blue}; background:{sel}; }}
QPushButton:disabled,QToolButton:disabled {{ color:{mut}; }}
QPushButton#primary,QToolButton#primary,QDialogButtonBox QPushButton:default {{color:white;background:#007aff;padding:6px 14px;border-radius:9px;font-weight:500;}}
QPushButton#primary:hover,QToolButton#primary:hover {{ background:#006ae7; }}
QPushButton#primary:disabled,QToolButton#primary:disabled {{ background:{'#304c6b' if night else '#a4c8ef'}; }}
QDialogButtonBox QPushButton,QPushButton#outline {{ background:{field}; min-width:60px; padding:6px 11px; }}
QPushButton#primary:pressed {{ background:#005cc4; }}
QPushButton::menu-indicator {{ width:0; }}
QPushButton#blue {{color:{blue};}}
QPushButton#quiet {{background:{field};}}
QPushButton#quiet:hover {{background:{hv};}}
QPushButton#quiet:checked {{background:{sel};color:{blue};}}
QPushButton#closeTab {{min-height:0; padding:0;border-radius:5px;}}
QPushButton#closeTab:hover {{background:{border};}}
QComboBox,QLineEdit,QSpinBox,QTextEdit,QPlainTextEdit {{ background:{field}; border:1px solid transparent; border-radius:8px; padding:6px 8px; color:{fg}; selection-background-color:#007aff; selection-color:white; }}
QTextEdit:focus,QPlainTextEdit:focus,QLineEdit:focus,QComboBox:focus {{ border-color:#6aafff; }}
QTextEdit#document,QPlainTextEdit#document {{ background:{paper}; border:0; border-radius:0; padding:8px; }}
QComboBox {{ min-height:19px; padding:5px 7px; }}
QComboBox::drop-down {{border:none;width:19px;}}
QComboBox QAbstractItemView {{ padding:4px; selection-background-color:{sel}; selection-color:{fg}; }}
QFrame#searchWrap {{ background:{field}; border-radius:11px; border:1px solid transparent; }}
QFrame#searchWrap[active="true"] {{ border:1px solid #66acff; }}
QFrame#searchWrap QLineEdit, QFrame#searchWrap QComboBox {{background:transparent;border:none;padding:4px 6px;}}
QFrame#searchWrap QComboBox {{font-size:12px;color:{mut};}}
QTreeWidget,QListWidget,QTreeView {{ background:{paper}; border:none; alternate-background-color:{alt}; outline:0; color:{fg}; selection-background-color:{sel}; selection-color:{fg}; }}
QTreeWidget#tree {{ background:{base}; }}
QTreeWidget#tree,QTreeWidget#files {{ selection-background-color:transparent; selection-color:{fg}; }}
QTreeWidget::item {{ height:40px; border:none; padding:0 5px; }}
QTreeWidget#tree::item {{ height:34px; padding:0 2px; }}
QTreeWidget#tree::item,QTreeWidget#files::item,QTreeWidget::branch {{background:transparent;}}
QTreeWidget::item:selected {{color:{fg};background:transparent;}}
QListWidget::item:selected {{ background:{sel}; color:{fg}; }}
QHeaderView {{ background:{paper}; }}
QHeaderView::section {{ color:{mut}; background:{paper}; border:none; padding:7px 9px; font-size:12px; font-weight:500; }}
QTabBar,#tabstrip {{ background:{base}; }}
QTabBar::tab {{ margin:4px 2px; border-radius:8px; padding:6px 12px; min-width:85px; max-width:224px; color:{mut}; font-size:13px; }}
QTabBar::tab:hover {{ background:{tint}; }}
QTabBar::tab:selected {{ background:{paper}; color:{fg}; }}
QScrollArea {{ border:none; background:transparent; }}
QScrollBar:vertical {{background:transparent;width:10px;margin:0;}}
QScrollBar:horizontal {{background:transparent;height:10px;margin:0;}}
QScrollBar::handle {{ background:{'#57585d' if night else '#c3c5ca'}; min-height:26px; min-width:26px; border:2px solid transparent; border-radius:5px; }}
QScrollBar::add-line,QScrollBar::sub-line {{height:0;width:0;}}
QScrollBar::add-page,QScrollBar::sub-page {{background:transparent;}}
QStatusBar {{border-top:1px solid {border};font-size:12px;padding:2px 10px;}}
QStatusBar::item {{border:none;}}
QToolTip {{background:{paper}; color:{fg}; padding:10px; border:1px solid {border};border-radius:10px;}}
""")
