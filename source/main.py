"""柒悁工具箱 1.3.2 新入口。

与旧入口的区别：
  * 主窗口换成重构后的 tool.ToolBox —— 只保留侧栏外壳，
    旧的「自动点击 / 进程管理 / 压缩包工具 / 局域网传输 / EXE 打包」五个废弃页
    连同它们的线程类一起不再编译进包里。
  * 点小球换成 src/launcher.py（修掉 paintEvent 里 QRect/QPainterPath 的崩溃）。
  * 新增「极域助手」（src/jy_panel.py），接管原来「软件工具箱」的位置，
    实际功能由内置 JiYuTrainer 1.7.6 提供。
  * 关于页、AI 助手、反应力测试、嘉豪专区、磁盘清理全部复用旧实现：
    这些代码在 legacy_main.pyc / ai_panel.raw / reaction_test.raw /
    jihao_panel.pyc / updater.pyc 里原样保留，按 code object 直接装载，
    因此行为与 1.3.1 完全一致，不必重写。
"""

import ctypes
import marshal
import os
import sys
import types
import traceback
from pathlib import Path

# 下面这组 import 不是给本文件用的，而是给「运行时 exec 的旧模块」准备依赖：
# legacy_main.pyc / updater.pyc / ai_panel.raw 等是按 code object 装载的，
# PyInstaller 的静态分析看不到它们内部的 import，不在这里显式声明就会在
# 打包版里抛 ModuleNotFoundError（开发态因为 stdlib 完整而不会暴露）。
import concurrent.futures  # noqa: F401
import dataclasses  # noqa: F401
import hashlib  # noqa: F401
import html  # noqa: F401
import json  # noqa: F401
import math  # noqa: F401
import random  # noqa: F401
import re  # noqa: F401
import shutil  # noqa: F401
import socket  # noqa: F401
import subprocess  # noqa: F401
import tempfile  # noqa: F401
import threading  # noqa: F401
import time  # noqa: F401
import urllib.error  # noqa: F401
import urllib.parse  # noqa: F401
import urllib.request  # noqa: F401
import winreg  # noqa: F401

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QIcon
from PyQt5.QtWidgets import (
    QAbstractSpinBox,
    QApplication,
    QComboBox,
    QFormLayout,
    QFrame,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QScrollArea,
    QTextEdit,
    QWidget,
)

CURRENT_VERSION = "1.3.2"
OPEN_SOURCE_URL = "https://github.com/abab120/qiyuan-tool"

PAGE_STYLE = """
QFrame#contentHeader { min-height: 44px; padding: 4px 20px; }
QLabel#headerTitle { font-size: 13px; font-weight: 600; color: #8a9a92; }
QLabel#contentTitle { font-size: 22px; font-weight: 700; color: #1d2a24; }
QLabel#pageTitle { font-size: 22px; font-weight: 700; color: #1d2a24; }
QLabel#pageSubtitle { font-size: 12px; color: #7d8f86; }
QSpinBox::up-button, QDoubleSpinBox::up-button,
QSpinBox::down-button, QDoubleSpinBox::down-button {
    width: 0; height: 0; border: 0; background: transparent;
}
QSpinBox::up-arrow, QDoubleSpinBox::up-arrow,
QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {
    image: none; width: 0; height: 0;
}
QScrollArea#pageScroll { background: transparent; border: 0; }
QScrollArea#pageScroll > QWidget > QWidget { background: transparent; }
QScrollArea#pageScroll QScrollBar:vertical {
    background: transparent; width: 10px; margin: 4px 2px 4px 0;
}
QScrollArea#pageScroll QScrollBar::handle:vertical {
    background: #ccd8d2; border-radius: 4px; min-height: 40px;
}
QScrollArea#pageScroll QScrollBar::handle:vertical:hover { background: #b3c3bb; }
QScrollArea#pageScroll QScrollBar::add-line:vertical,
QScrollArea#pageScroll QScrollBar::sub-line:vertical { height: 0; }
QScrollArea#pageScroll QScrollBar:horizontal {
    background: transparent; height: 10px; margin: 0 4px 2px 4px;
}
QScrollArea#pageScroll QScrollBar::handle:horizontal {
    background: #ccd8d2; border-radius: 4px; min-width: 40px;
}
QScrollArea#pageScroll QScrollBar::handle:horizontal:hover { background: #b3c3bb; }
QScrollArea#pageScroll QScrollBar::add-line:horizontal,
QScrollArea#pageScroll QScrollBar::sub-line:horizontal { width: 0; }
QScrollArea#pageScroll QScrollBar::add-page,
QScrollArea#pageScroll QScrollBar::sub-page { background: transparent; }
"""

import launcher  # noqa: E402
import tool  # noqa: E402
from jy_panel import JiYuTrainerPanel  # noqa: E402


# --------------------------------------------------------------------------
# 打包资源定位
# --------------------------------------------------------------------------
def bundle_dir():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def asset(name):
    return Path(bundle_dir()) / name


def _read_code(path):
    data = path.read_bytes()
    if data[:4] == b"\xcb\x0d\x0d\x0a":  # 带 pyc 头的 3.7+ 格式
        data = data[16:]
    return marshal.loads(data)


def _load_code_module(module_name, filename):
    path = asset(filename)
    if not path.is_file():
        raise FileNotFoundError(path)
    module = types.ModuleType(module_name)
    module.__file__ = str(path)
    module.__package__ = ""
    sys.modules[module_name] = module
    exec(_read_code(path), module.__dict__)
    return module


def _load_legacy():
    """装载旧 main.pyc，只借用它的面板类，不执行它的启动流程。"""
    updater = _load_code_module("updater", "updater.pyc")
    jihao = _load_code_module("jihao_panel", "jihao_panel.pyc")
    legacy = _load_code_module("qiyuan_legacy_main", "legacy_main.pyc")
    # 这两个旧模块各自硬编码了 CURRENT_VERSION = "1.3.1"：legacy 用它画「关于」页的
    # 当前版本行，updater 用它和远端 tag 比大小。不改就会一直在界面上显示 1.3.1，
    # 而且永远认为自己是旧版、反复提示更新。
    for module in (legacy, updater):
        module.CURRENT_VERSION = CURRENT_VERSION
    return legacy, updater, jihao.JihaoPanel


legacy, updater, JihaoPanel = _load_legacy()
AboutPanel = legacy.AboutPanel
ProDiskCleanupPanel = legacy.ProDiskCleanupPanel
_acquire_instance_guard = legacy._acquire_instance_guard
_polish_panel_spacing = legacy._polish_panel_spacing
_load_raw = legacy.load_raw


# --------------------------------------------------------------------------
# 崩溃日志
# --------------------------------------------------------------------------
def log_path():
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    folder = Path(base) / "QiYuanToolbox"
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError:
        folder = Path(tempfile.gettempdir())
    return folder / "error.log"


def log_exception(exc_type, exc_value, exc_tb, where=""):
    """把异常写进 %LOCALAPPDATA%\\QiYuanToolbox\\error.log。

    PyQt5 5.5 之后，槽函数里没人接的异常会让 Qt 直接 qFatal 掉整个进程
    （表现就是「窗口突然消失」，Windows 事件日志里是 Qt5Core.dll / 0xc0000409）。
    所以所有装配代码都先落日志再继续，宁可有页面缺一块，也不要整个程序消失。
    """
    try:
        text = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        with open(log_path(), "a", encoding="utf-8") as fp:
            fp.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} {where} =====\n")
            fp.write(text)
    except Exception:  # 日志本身失败就放弃，不要连锁崩溃
        pass
    try:
        if sys.__stderr__ is not None:
            sys.__stderr__.write(text)
    except Exception:
        pass


def _install_excepthook():
    sys.excepthook = lambda t, v, tb: log_exception(t, v, tb, "uncaught")


# --------------------------------------------------------------------------
# 页面装配
# --------------------------------------------------------------------------
def _load_panels(window):
    """逐个页面装配，任何一个页面炸掉都不影响其他页面和主窗口。"""
    tabs = window.tab_widget
    builders = (
        ("updater", lambda: _init_updater(window)),
        ("AI 助手", lambda: _add_panel(window, tabs, "ai_panel", "AIPanel", "AI 助手")),
        ("点小球", lambda: _add_widget(window, tabs, launcher.AimTrainerPanel(window), "aim_panel", "点小球")),
        ("反应力测试", lambda: _add_panel(window, tabs, "reaction_test", "ReactionTestPanel", "反应力测试")),
        ("极域助手", lambda: _add_widget(window, tabs, JiYuTrainerPanel(window), "jy_panel", "极域助手")),
        ("嘉豪专区", lambda: _add_widget(window, tabs, JihaoPanel(window), "jihao_panel", "嘉豪专区")),
        ("磁盘清理", lambda: _add_widget(window, tabs, ProDiskCleanupPanel(window), "cleanup_panel", "磁盘清理")),
        ("关于", lambda: _add_widget(window, tabs, window.about_panel, "about_panel", "关于")),
    )
    for name, build in builders:
        try:
            build()
        except Exception:
            log_exception(*sys.exc_info(), where=f"panel:{name}")

    if getattr(window, "ai_panel", None) is not None:
        tabs.setCurrentWidget(window.ai_panel)
    try:
        _polish_panel_spacing(window)
    except Exception:
        log_exception(*sys.exc_info(), where="polish")
    QTimer.singleShot(0, lambda: _safe_polish(window))
    try:
        tabs.pages.currentChanged.connect(lambda _i: _schedule_fit(window))
    except Exception:
        log_exception(*sys.exc_info(), where="fit-connect")


def _safe_polish(window):
    try:
        _polish_panel_spacing(window)
    except Exception:
        log_exception(*sys.exc_info(), where="polish-later")


def _safe_fit(window):
    try:
        _fit_pages(window)
    except Exception:
        log_exception(*sys.exc_info(), where="fit-pages")


def _safe_verify(window):
    try:
        _verify_pages(window)
    except Exception:
        log_exception(*sys.exc_info(), where="verify-pages")


def _init_updater(window):
    window._updater = updater.Updater(window)
    about = AboutPanel(window._updater, window)
    window.about_panel = about
    _prepend_changelog(about)
    try:
        window._updater.check()
    except Exception:
        log_exception(*sys.exc_info(), where="updater-check")


CHANGELOG_ENTRY = (
    "v1.3.2\n"
    "• 修复点小球点击后未响应（paintEvent 里 QRect 传给 QPainterPath.addRoundedRect 抛 TypeError）\n"
    "• 移除旧的自动点击 / 进程管理 / 压缩包工具 / 局域网传输 / EXE 打包五个页面\n"
    "• 新增「极域助手」页，内置 JiYuTrainer 1.7.6，释放到工具箱旁边的 JiYuTrainer 目录\n"
    "• 全部页面改为可滚动容器，修复 AI 助手 / 极域助手分组框重叠与底部按钮被裁\n"
    "• 统一页内标题字号与输入框宽度，版本号改为按 CURRENT_VERSION 显示\n\n"
)


def _prepend_changelog(about):
    """「关于」页的更新日志是旧模块里写死的，这里在最前面补一条本版说明。"""
    try:
        for editor in about.findChildren(QTextEdit):
            text = editor.toPlainText()
            if "v1.3.2" not in text:
                editor.setPlainText(CHANGELOG_ENTRY + text)
            break
    except Exception:
        log_exception(*sys.exc_info(), where="changelog")


def _tune_page(page):
    """把页面里的输入控件从「横向拉满」收回来。

    旧页面大量使用 QFormLayout 默认的 AllNonFixedFieldsGrow 策略，结果一个
    数字框能横跨 700px，看着很怪；这里统一改成按 sizeHint 宽度排列，并给
    输入控件设一个上限。只调宽度，不动旧页面的其他设定。
    """
    layout = page.layout()
    if layout is not None:
        # 旧页面上下各留 24px，叠上内容区标题后首屏就被顶到折叠线以下
        margins = layout.contentsMargins()
        layout.setContentsMargins(
            margins.left(), min(margins.top(), 14), margins.right(), min(margins.bottom(), 14)
        )
    for form in page.findChildren(QFormLayout):
        try:
            form.setFieldGrowthPolicy(QFormLayout.FieldsStayAtSizeHint)
            form.setRowWrapPolicy(QFormLayout.DontWrapRows)
            form.setFormAlignment(Qt.AlignLeft | Qt.AlignTop)
        except Exception:
            pass
    for widget in page.findChildren(QLineEdit):
        widget.setMaximumWidth(360)
    for widget in page.findChildren(QComboBox):
        widget.setMaximumWidth(360)
    for widget in page.findChildren(QAbstractSpinBox):
        widget.setMaximumWidth(220)
        if widget.minimumWidth() < 120:
            widget.setMinimumWidth(120)


def _wrap_page(page):
    """页面套滚动容器：旧页面的最小高度常常超过视口，不套就会把
    QGroupBox 挤压重叠（1.3.1 之前 AI 助手 / 极域助手 的错位就是这么来的）。"""
    page.setAutoFillBackground(False)
    scroll = QScrollArea()
    scroll.setObjectName("pageScroll")
    scroll.setFrameShape(QFrame.NoFrame)
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
    scroll.viewport().setAutoFillBackground(False)
    scroll.setWidget(page)
    return scroll


def _add_panel(window, tabs, raw_name, class_name, label):
    module = _load_raw(raw_name)
    panel = getattr(module, class_name)(window)
    _add_widget(window, tabs, panel, raw_name.replace("_panel", "") + "_panel", label)
    return panel


def _add_widget(window, tabs, panel, attr, label):
    setattr(window, attr, panel)
    try:
        _tune_page(panel)
    except Exception:
        log_exception(*sys.exc_info(), where=f"tune:{label}")
    tabs.addTab(_wrap_page(panel), label)
    return panel


def _content_height(page):
    """页面内容真正需要的高度（取可见子控件的最大下边界与布局最小高度的较大者）。"""
    try:
        page.layout().activate()
    except Exception:
        pass
    bottom = 0
    for child in page.findChildren(QWidget):
        if child is page or not child.isVisible():
            continue
        try:
            top = child.mapTo(page, child.rect().topLeft()).y()
        except Exception:
            continue
        bottom = max(bottom, top + child.height())
    try:
        layout_min = page.layout().minimumSize().height()
    except Exception:
        layout_min = 0
    return max(bottom, layout_min)


def _shrink_once(page, excess):
    """按超出量从「可压缩的东西」上省下高度，返回是否真的压缩成功。"""
    for editor in page.findChildren((QTextEdit, QPlainTextEdit)):
        if excess <= 2:
            break
        current = editor.minimumHeight()
        if current <= 90:
            continue
        cut = min(excess, current - 90)
        editor.setMinimumHeight(current - cut)
        excess -= cut
        return True

    # 页里自带的滚动区（AI 助手右侧对话区就是）本身可滚动，
    # 少几像素不影响使用，正好用来抹平这点溢出。
    for inner in page.findChildren(QScrollArea):
        if excess <= 2:
            break
        current = inner.minimumHeight()
        if current <= 120:
            continue
        cut = min(excess, current - 120)
        inner.setMinimumHeight(current - cut)
        excess -= cut
        return True

    layout = page.layout()
    if layout is not None:
        margins = layout.contentsMargins()
        if margins.top() > 4 or margins.bottom() > 4:
            layout.setContentsMargins(
                margins.left(),
                min(margins.top(), 4),
                margins.right(),
                min(margins.bottom(), 4),
            )
            return True
    return False


def _fit_pages(window):
    """让默认视口里的页面尽量不用滚动，且绝不裁切。

    旧页面的内容动不动就比视口高一截：套上滚动容器后，QStackedWidget 里
    看起来是页脚按钮被切掉（其实是布局压不动、直接溢出画布）。这里反复
    从可压缩的地方（多行文本框 → 页内滚动区 → 页面上下边距）各收一点；
    真压不下去时再让页面比自己高一点、老实出滚动条，而不是把内容画到
    窗口外面去。

    只处理当前页：QStackedWidget 里非当前页不参与布局，量出来的视口高
    是假的（实测 478），据此压高度会把页面压成错的尺寸。
    """
    tabs = getattr(window, "tab_widget", None)
    if tabs is None:
        return
    index = tabs.pages.currentIndex()
    scroll = tabs.pages.widget(index)
    if not isinstance(scroll, QScrollArea):
        return
    page = scroll.widget()
    if page is None:
        return
    try:
        for _ in range(6):
            viewport = scroll.viewport().height() - 2
            excess = _content_height(page) - viewport
            if os.environ.get("QIYUAN_FIT_DEBUG") == "1":
                print(f"[fit] {index} viewport={viewport} required={_content_height(page)} excess={excess}")
            if excess <= 2:
                break
            if not _shrink_once(page, excess):
                break
        viewport = scroll.viewport().height() - 2
        page.setMinimumHeight(max(_content_height(page) + 2, viewport))
        if os.environ.get("QIYUAN_FIT_DEBUG") == "1":
            print(
                f"[fit] {index} final pageH={page.height()} minH={page.minimumHeight()} "
                f"required={_content_height(page)} viewport={viewport}"
            )
    except Exception:
        log_exception(*sys.exc_info(), where=f"fit:{index}")


def _verify_pages(window):
    """兜底：布局稳定后内容仍高过页面，就把页面撑到内容高度。

    这样最多是「多出一条滚动条」，而不是把页脚按钮画到窗口外面去。
    """
    tabs = getattr(window, "tab_widget", None)
    if tabs is None:
        return
    index = tabs.pages.currentIndex()
    scroll = tabs.pages.widget(index)
    if not isinstance(scroll, QScrollArea):
        return
    page = scroll.widget()
    if page is None:
        return
    try:
        required = _content_height(page)
        if required > page.height() + 2:
            page.setMinimumHeight(required + 2)
    except Exception:
        log_exception(*sys.exc_info(), where=f"verify:{index}")


def _schedule_fit(window):
    QTimer.singleShot(30, lambda: _safe_fit(window))
    QTimer.singleShot(240, lambda: _safe_verify(window))


# --------------------------------------------------------------------------
# 启动
# --------------------------------------------------------------------------
def _enable_high_dpi():
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(1)
    except (AttributeError, OSError):
        pass


def main():
    _install_excepthook()
    try:
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Qiyuan.Toolbox")
    except (AttributeError, OSError):
        pass

    _enable_high_dpi()

    app = QApplication(sys.argv)

    if os.environ.get("QIYUAN_ALLOW_RELAUNCH") == "1":
        app._instance_guard = None
    else:
        instance_guard, instance_error = _acquire_instance_guard()
        if instance_guard is None:
            QMessageBox.warning(None, "柒悁工具箱", instance_error)
            return 1
        app._instance_guard = instance_guard

    app.setApplicationName("柒悁工具箱")
    app.setStyle("Fusion")

    icon_path = asset("favicon.ico")
    if icon_path.is_file():
        app.setWindowIcon(QIcon(str(icon_path)))

    window = tool.ToolBox(version_text=f"v{CURRENT_VERSION} · 64 位")
    window.setWindowTitle("柒悁工具箱")
    window.setStyleSheet(tool.WORKSPACE_STYLE + legacy.APP_STYLE + PAGE_STYLE)

    # 侧栏底部那行版本号只要是以 v数字.数字 开头就改成当前版本，
    # 这样以后 bump CURRENT_VERSION 不用再回来改字符串。
    version_re = re.compile(r"^v\d+\.\d+")
    for label in window.findChildren(QLabel):
        if version_re.match(label.text()):
            label.setText(f"v{CURRENT_VERSION} · 64 位")

    if icon_path.is_file():
        window.setWindowIcon(QIcon(str(icon_path)))

    window.show()
    QTimer.singleShot(0, lambda: _load_panels(window))
    QTimer.singleShot(300, lambda: _safe_fit(window))
    QTimer.singleShot(1200, lambda: _safe_verify(window))
    return app.exec_()


if __name__ == "__main__":
    raise SystemExit(main())
