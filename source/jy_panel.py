"""极域助手：内置 JiYuTrainer 1.7.6 的一键入口 + 极域学生端状态与快捷操作。

取代了旧版「软件工具箱」里那套自研极域对抗页面（MythwareToolkit 1.2.1 那堆按钮）。
现在真正干活的注入/广播窗口化/反控制全部交给 JiYuTrainer，本页只负责：
  * 释放并启动内置的 JiYuTrainer.exe（带管理员提权）
  * 显示极域学生端进程与安装路径
  * 结束/启动极域学生端
  * 读取极域卸载密码（4.0 注册表明文 + 6.0 之后 Knock1 二进制解密）
"""

import os
import shutil
import subprocess
import sys
import tempfile

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtWidgets import (
    QFormLayout,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

TRAINER_VERSION = "1.7.6"
TRAINER_EXE = "JiYuTrainer.exe"

_STUDENT_NAMES = ("StudentMain.exe", "StudentMain64.exe")

_KEY_STANDARD = r"SOFTWARE\TopDomain\e-Learning Class Standard\1.00"
_KEY_STANDARD_WOW = r"SOFTWARE\Wow6432Node\TopDomain\e-Learning Class Standard\1.00"
_KEY_STUDENT = r"SOFTWARE\TopDomain\e-Learning Class\Student"
_KEY_STUDENT_WOW = r"SOFTWARE\Wow6432Node\TopDomain\e-Learning Class\Student"


# --------------------------------------------------------------------------
# 路径
# --------------------------------------------------------------------------
def bundle_dir():
    if getattr(sys, "frozen", False):
        return getattr(sys, "_MEIPASS", os.path.dirname(os.path.abspath(sys.executable)))
    return os.path.dirname(os.path.abspath(__file__))


def app_dir():
    """工具箱自身所在目录：打包后是 exe 目录，源码运行是 src 目录。"""
    if getattr(sys, "frozen", False):
        return os.path.dirname(os.path.abspath(sys.executable))
    return os.path.dirname(os.path.abspath(__file__))


def _writable(directory):
    try:
        os.makedirs(directory, exist_ok=True)
        probe = os.path.join(directory, ".wtest")
        with open(probe, "wb") as handle:
            handle.write(b"1")
        os.remove(probe)
        return True
    except OSError:
        return False


def trainer_cache_dir():
    """优先放在工具箱旁边的 JiYuTrainer 目录（便携、好加白名单），
    不可写时退回 %LOCALAPPDATA%\\QiYuanToolbox。"""
    portable = os.path.join(app_dir(), "JiYuTrainer")
    if _writable(portable):
        return portable
    base = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return os.path.join(base, "QiYuanToolbox")


# --------------------------------------------------------------------------
# 注册表
# --------------------------------------------------------------------------
def _reg_read(path, value_name):
    try:
        import winreg
    except ImportError:
        return None
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | view
            ) as key:
                data, _kind = winreg.QueryValueEx(key, value_name)
                if data:
                    return data
        except OSError:
            continue
    return None


def _reg_read_any(value_name, *paths):
    for path in paths:
        data = _reg_read(path, value_name)
        if data:
            return data
    return None


def _reg_read_binary(path, value_name):
    try:
        import winreg
    except ImportError:
        return None
    for view in (winreg.KEY_WOW64_64KEY, winreg.KEY_WOW64_32KEY):
        try:
            with winreg.OpenKey(
                winreg.HKEY_LOCAL_MACHINE, path, 0, winreg.KEY_READ | view
            ) as key:
                data, _kind = winreg.QueryValueEx(key, value_name)
                if isinstance(data, (bytes, bytearray)) and data:
                    return bytes(data)
        except OSError:
            continue
    return None


def undecrypt_jiyu_knock(raw):
    """按极域客户端里的算法还原 Knock1 二进制口令。"""
    buf = bytearray(raw)
    words = len(buf) >> 2
    for i in range(words):
        off = i * 4
        value = int.from_bytes(buf[off:off + 4], "little") ^ 0x50434C45
        buf[off:off + 4] = value.to_bytes(4, "little")
    for i in range(words):
        off = i * 4
        value = int.from_bytes(buf[off:off + 4], "little") ^ 0x454C4350
        buf[off:off + 4] = value.to_bytes(4, "little")

    out = bytearray()
    index = buf[0] if buf else 0
    while 0 <= index < len(buf) - 1:
        word = buf[index] | (buf[index + 1] << 8)
        out += word.to_bytes(2, "little")
        index += 2
        if word == 0:
            break
    return out.decode("utf-16-le", "ignore").rstrip("\x00")


def read_uninstall_password():
    """返回 (密码, 说明)。密码为空表示没读到。"""
    plain = _reg_read_any("UninstallPasswd", _KEY_STANDARD, _KEY_STANDARD_WOW)
    if isinstance(plain, str) and plain:
        text = plain
        if text.lower().startswith("passwd["):
            text = text[7:]
        text = text.rstrip("]")
        if text and text != "123456":
            return text, "注册表明文（极域 4.0 及部分旧版）"
        # 6.0 之后统一写成 Passwd[123456]，真口令要走 Knock1
    raw = _reg_read_binary(_KEY_STUDENT_WOW, "Knock1") or _reg_read_binary(
        _KEY_STUDENT, "Knock1"
    )
    if raw:
        try:
            text = undecrypt_jiyu_knock(raw)
        except Exception:
            text = ""
        if text:
            return text, "Knock1 二进制解密（极域 6.0+）"
    if isinstance(plain, str) and plain:
        return "", "注册表里是占位值，需要先让极域客户端写过一次口令"
    return "", "未找到极域口令记录（可能未安装或从未设置）"


# --------------------------------------------------------------------------
# 进程
# --------------------------------------------------------------------------
def find_student_main():
    """返回 (pid, exe_path) 或 (0, '')。"""
    try:
        import psutil
    except ImportError:
        return 0, ""
    for proc in psutil.process_iter(["pid", "name", "exe"]):
        try:
            name = (proc.info.get("name") or "").lower()
            if name in (n.lower() for n in _STUDENT_NAMES):
                return proc.info.get("pid") or proc.pid, proc.info.get("exe") or ""
        except Exception:
            continue
    return 0, ""


def kill_student_main():
    killed = 0
    try:
        import psutil
    except ImportError:
        return 0
    for proc in psutil.process_iter(["pid", "name"]):
        try:
            if (proc.info.get("name") or "").lower() in (
                n.lower() for n in _STUDENT_NAMES
            ):
                proc.kill()
                killed += 1
        except Exception:
            continue
    return killed


def start_student_main(path):
    if not path or not os.path.isfile(path):
        return False
    try:
        subprocess.Popen([path], cwd=os.path.dirname(path), close_fds=True)
        return True
    except OSError:
        return False


# --------------------------------------------------------------------------
# JiYuTrainer 释放与启动
# --------------------------------------------------------------------------
def release_trainer():
    """把内置 JiYuTrainer.exe 释放到用户目录，返回可执行路径（失败返回 ''）。"""
    target_dir = trainer_cache_dir()
    target = os.path.join(target_dir, TRAINER_EXE)
    source = os.path.join(bundle_dir(), TRAINER_EXE)
    if not os.path.isfile(source):
        return target if os.path.isfile(target) else ""
    try:
        os.makedirs(target_dir, exist_ok=True)
        need_copy = True
        if os.path.isfile(target):
            need_copy = os.path.getsize(target) != os.path.getsize(source)
        if need_copy:
            shutil.copyfile(source, target)
        return target
    except OSError:
        return target if os.path.isfile(target) else ""


def launch_trainer(path, admin=True):
    """返回 (成功, 提示)。admin=True 走 UAC 提权。"""
    if not path or not os.path.isfile(path):
        return False, "内置程序未释放，先点「重新释放内置程序」"
    workdir = os.path.dirname(path)
    if admin:
        try:
            import ctypes

            rc = ctypes.windll.shell32.ShellExecuteW(
                None, "runas", path, None, workdir, 1
            )
        except (AttributeError, OSError):
            rc = 0
        if rc and rc > 32:
            return True, "已请求管理员权限启动"
        if rc == 5:
            return False, "提权被取消，可用「普通权限启动」再试"
        return False, f"启动失败（ShellExecuteW 返回 {rc}）"
    try:
        subprocess.Popen([path], cwd=workdir, close_fds=True)
        return True, "已以当前权限启动"
    except OSError as exc:
        return False, f"启动失败：{exc}"


def open_folder(path):
    folder = os.path.dirname(path) if os.path.isfile(path) else path
    if folder and os.path.isdir(folder):
        try:
            os.startfile(folder)
            return True
        except OSError:
            return False
    return False


# --------------------------------------------------------------------------
# 面板
# --------------------------------------------------------------------------
class JiYuTrainerPanel(QWidget):
    """极域助手页面。"""

    def __init__(self, window=None, parent=None):
        super().__init__(parent or (window if isinstance(window, QWidget) else None))
        self.window_ref = window
        self._install_path = ""

        root = QVBoxLayout(self)
        root.setContentsMargins(26, 18, 26, 18)
        root.setSpacing(12)

        title = QLabel("极域助手")
        title.setObjectName("pageTitle")
        headline = QLabel(
            f"内置 JiYuTrainer {TRAINER_VERSION}：广播窗口化、反监视、反控制、一键接管极域"
        )
        headline.setObjectName("pageSubtitle")
        headline.setWordWrap(True)
        root.addWidget(title)
        root.addWidget(headline)

        # ---- 环境状态 ----
        status_group = QGroupBox("环境状态")
        status_grid = QGridLayout(status_group)
        status_grid.setContentsMargins(18, 20, 18, 16)
        status_grid.setHorizontalSpacing(16)
        status_grid.setVerticalSpacing(10)
        status_grid.setColumnStretch(1, 1)
        self.student_label = QLabel("检测中…")
        self.path_label = QLabel("检测中…")
        self.path_label.setWordWrap(True)
        self.trainer_label = QLabel("检测中…")
        self.trainer_label.setWordWrap(True)
        for row, (caption, widget) in enumerate(
            (("极域学生端", self.student_label), ("安装路径", self.path_label), ("内置程序", self.trainer_label))
        ):
            label = QLabel(caption)
            label.setObjectName("pageSubtitle")
            label.setAlignment(Qt.AlignLeft | Qt.AlignVCenter)
            status_grid.addWidget(label, row, 0)
            status_grid.addWidget(widget, row, 1)

        status_actions = QHBoxLayout()
        status_actions.setSpacing(10)
        refresh = QPushButton("刷新状态")
        refresh.clicked.connect(self.refresh)
        status_actions.addWidget(refresh)
        open_dir = QPushButton("打开程序目录")
        open_dir.clicked.connect(self.on_open_dir)
        status_actions.addWidget(open_dir)
        status_actions.addStretch(1)
        status_grid.addWidget(self._wrap(status_actions), 3, 0, 1, 2)
        root.addWidget(status_group)

        # ---- 启动 ----
        launch_group = QGroupBox("JiYuTrainer")
        launch_layout = QVBoxLayout(launch_group)
        launch_layout.setContentsMargins(18, 22, 18, 16)
        launch_layout.setSpacing(12)

        launch_row = QHBoxLayout()
        launch_row.setSpacing(10)
        self.launch_btn = QPushButton("启动 JiYuTrainer（管理员）")
        self.launch_btn.setObjectName("primaryAction")
        self.launch_btn.clicked.connect(self.on_launch_admin)
        launch_row.addWidget(self.launch_btn)

        normal_btn = QPushButton("普通权限启动")
        normal_btn.clicked.connect(self.on_launch_normal)
        launch_row.addWidget(normal_btn)

        redo_btn = QPushButton("重新释放内置程序")
        redo_btn.clicked.connect(self.on_release)
        launch_row.addWidget(redo_btn)
        launch_row.addStretch(1)
        launch_layout.addLayout(launch_row)

        self.launch_hint = QLabel("就绪")
        self.launch_hint.setObjectName("pageSubtitle")
        self.launch_hint.setWordWrap(True)
        launch_layout.addWidget(self.launch_hint)
        root.addWidget(launch_group)

        # ---- 快捷操作 ----
        quick_group = QGroupBox("快捷操作")
        quick_layout = QVBoxLayout(quick_group)
        quick_layout.setContentsMargins(18, 22, 18, 16)
        quick_layout.setSpacing(12)

        quick_row = QHBoxLayout()
        quick_row.setSpacing(10)
        kill_btn = QPushButton("结束极域学生端")
        kill_btn.clicked.connect(self.on_kill_student)
        quick_row.addWidget(kill_btn)
        start_btn = QPushButton("启动极域学生端")
        start_btn.clicked.connect(self.on_start_student)
        quick_row.addWidget(start_btn)
        pwd_btn = QPushButton("读取卸载密码")
        pwd_btn.clicked.connect(self.on_read_password)
        quick_row.addWidget(pwd_btn)
        quick_row.addStretch(1)
        quick_layout.addLayout(quick_row)

        self.password_label = QLabel("卸载密码：—")
        self.password_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        quick_layout.addWidget(self.password_label)
        root.addWidget(quick_group)

        # ---- 说明 ----
        hint = QLabel(
            "使用说明\n"
            "1. 以管理员身份启动 JiYuTrainer，它会自动定位并注入 StudentMain.exe。\n"
            "2. 注入成功后托盘会出现 JiYuTrainer 图标，右键开关广播窗口化、反监视、\n"
            "   防控制，以及解除 U 盘 / 网络 / 键盘限制。\n"
            "3. 「广播窗口化」依赖 uiAccess 权限。无效时把整个工具箱目录搬到\n"
            "   C:\\Program Files 下再以管理员运行（内置程序会释放到同级的\n"
            f"   JiYuTrainer 目录：{trainer_cache_dir()}）\n"
            "4. 退出 JiYuTrainer 会撤销注入，极域恢复正常受控状态。"
        )
        hint.setObjectName("hintPanel")
        hint.setWordWrap(True)
        root.addWidget(hint)
        root.addStretch(1)

        QTimer.singleShot(0, self.refresh)

    @staticmethod
    def _wrap(layout):
        holder = QWidget()
        holder.setLayout(layout)
        layout.setContentsMargins(0, 0, 0, 0)
        return holder

    # ---------- 状态 ----------
    def refresh(self):
        pid, exe = find_student_main()
        if pid:
            self.student_label.setText(f"运行中  ·  PID {pid}")
        else:
            self.student_label.setText("未运行")

        self._install_path = (
            _reg_read_any("TargetDirectory", _KEY_STUDENT_WOW, _KEY_STUDENT) or exe or ""
        )
        if self._install_path:
            if os.path.isdir(self._install_path):
                candidate = os.path.join(self._install_path, "StudentMain.exe")
                if os.path.isfile(candidate) and not exe:
                    exe = candidate
            self.path_label.setText(str(self._install_path))
        else:
            self.path_label.setText(exe or "未检测到安装记录")

        target = os.path.join(trainer_cache_dir(), TRAINER_EXE)
        source = os.path.join(bundle_dir(), TRAINER_EXE)
        if os.path.isfile(target):
            self.trainer_label.setText(
                f"已释放  ·  {target}  ·  {os.path.getsize(target) // 1024} KB"
            )
        elif os.path.isfile(source):
            self.trainer_label.setText("待释放（点「启动」时自动释放到本地缓存）")
        else:
            self.trainer_label.setText("缺失：安装包内没有 JiYuTrainer.exe")

        self._student_exe = exe

    # ---------- 动作 ----------
    def on_launch_admin(self):
        path = release_trainer()
        ok, msg = launch_trainer(path, admin=True)
        self.launch_hint.setText(msg)

    def on_launch_normal(self):
        path = release_trainer()
        ok, msg = launch_trainer(path, admin=False)
        self.launch_hint.setText(msg)

    def on_release(self):
        path = release_trainer()
        if path and os.path.isfile(path):
            self.launch_hint.setText(f"已释放到 {path}")
        else:
            self.launch_hint.setText("释放失败：安装包内缺少 JiYuTrainer.exe")
        self.refresh()

    def on_open_dir(self):
        path = release_trainer()
        if not open_folder(path or trainer_cache_dir()):
            self.launch_hint.setText("目录不存在，先释放内置程序")

    def on_kill_student(self):
        pid, _exe = find_student_main()
        if not pid:
            self.launch_hint.setText("极域学生端没在运行")
            return
        killed = kill_student_main()
        self.launch_hint.setText(
            f"已结束 {killed} 个极域进程" if killed else "结束失败，检查权限"
        )
        self.refresh()

    def on_start_student(self):
        exe = getattr(self, "_student_exe", "") or find_student_main()[1]
        if not exe:
            self.refresh()
            exe = getattr(self, "_student_exe", "")
        if start_student_main(exe):
            self.launch_hint.setText("已启动极域学生端")
        else:
            self.launch_hint.setText("启动失败：没找到 StudentMain.exe 路径")
        self.refresh()

    def on_read_password(self):
        password, note = read_uninstall_password()
        if password:
            self.password_label.setText(f"卸载密码：{password}    （{note}）")
        else:
            self.password_label.setText(f"卸载密码：—    （{note}）")
