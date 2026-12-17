# 研迹 1.2 源代码

Windows x64 桌面应用。双击成品 EXE 即可使用，以下步骤仅供修改源码和自行打包。随附使用指南见 work/app/guide.md。

## 准备环境

使用 64 位 Python 3.12。在解压后的根目录用 PowerShell 运行以下命令。

    python -m venv work\venv
    work\venv\Scripts\python -m pip install -r work\requirements.txt
    work\venv\Scripts\python work\app\desk.py

## 测试与构建

    New-Item -ItemType Directory -Force -Path work\tmp
    $env:QT_QPA_PLATFORM = "offscreen"
    Get-ChildItem work\test_*.py | ForEach-Object { work\venv\Scripts\python $_.FullName }
    work\venv\Scripts\python work\app\desk.py --self-test
    Remove-Item Env:\QT_QPA_PLATFORM
    work\venv\Scripts\python -m PyInstaller --noconfirm --workpath work\build --distpath work\dist work\研迹.spec

打包生成 work\dist\研迹 1.2.exe。使用参数 --self-test 可在临时目录内离屏测试启动、示例文档、内部编辑、标注定位和导出。成功时程序返回 0。运行应用本身无需安装上述 Python 依赖。python-docx 仅用于测试。

参数 --self-test-ocr 另外检查 Windows OCR 离线识别，需要可用的系统 OCR 语言包。test_recognize.py 的测试样本包含中文和英文，需要中文识别支持。

## 模块

- composer.py 和 formatbar.py 提供图文想法编辑和格式设置。richnote.py 负责结构化读写。notepreview.py 提供图文预览和大图查看。

- finder.py 管理快速查看、浏览列表和标签栏的交互。recognize.py 使用 Windows 文字识别引擎，在后台处理当前 PDF 页。

- desk.py 负责主窗口、标签页、标注、备份和启动逻辑。
- catalog.py 和 actions.py 管理项目目录、文件操作和文件编辑会话。
- library.py 负责本地 SQLite 存储、独立的标注记录、版本保护和原子保存。
- editor.py、wordio.py 和 paper.py 分别实现文本与代码编辑器、DOCX 文档编辑以及 PDF 与图片阅读。
- lookup.py 负责搜索、Markdown 及 DOCX 导出。
- look.py、margins.py 和 examples.py 分别实现样式图标、标注界面和初次使用示例项目。

本地运行不需要服务器。资料库位置见使用指南。依赖组件的许可文本见 third-party 目录。

