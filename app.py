"""
人脸识别上班下班打卡系统
功能：
  1. 注册人脸（采集样本 → 编码 → 存入本地数据库）
  2. 实时摄像头人脸识别打卡（上班/下班自动判断）
  3. 打卡记录查询与导出
  4. 图形化界面（tkinter + OpenCV）
  5. 开机自启 + 系统托盘驻留 + 自动更新检查

依赖：
  pip install opencv-python face-recognition numpy Pillow

注意：
  face_recognition 依赖 dlib，Windows 用户建议先安装 CMake 和 Visual Studio Build Tools，
  或使用预编译 wheel：pip install dlib-19.24.0-cpXXX-cpXXX-win_amd64.whl

打包安装到 Program Files 后，data 目录自动改用 %LOCALAPPDATA%\\FaceAttendance\\data，
避免只读目录写入失败；旧数据会自动迁移。
"""

import os
import sys
import csv
import json
import time
import pickle
import threading
from datetime import datetime, date
from pathlib import Path

import cv2
import numpy as np

try:
    import face_recognition
except ImportError:
    print("请先安装 face_recognition：pip install face-recognition")
    sys.exit(1)

# ─────────────────────── 路径配置 ───────────────────────
BASE_DIR = Path(__file__).resolve().parent
DATA_DIR = BASE_DIR / "data"
FACES_DIR = DATA_DIR / "faces"          # 人脸图片
ENCODINGS_FILE = DATA_DIR / "encodings.pkl"  # 人脸编码库
ATTENDANCE_FILE = DATA_DIR / "attendance.csv"  # 打卡记录
CONFIG_FILE = DATA_DIR / "config.json"  # 系统配置

DATA_DIR.mkdir(parents=True, exist_ok=True)
FACES_DIR.mkdir(parents=True, exist_ok=True)

# ─────────────────────── 默认配置 ───────────────────────
DEFAULT_CONFIG = {
    "work_start": "09:00",       # 上班时间
    "work_end": "18:00",         # 下班时间
    "late_threshold": "09:30",   # 迟到阈值
    "early_threshold": "17:30",  # 早退阈值（此前下班算早退）
    "camera_index": 0,           # 摄像头索引
    "recognition_tolerance": 0.45,  # 人脸识别容差（越小越严格）
    "min_samples": 5,            # 注册最少采集样本数
    "cooldown_seconds": 30,      # 同一人两次打卡最小间隔（秒）
    "auto_start": False,         # 开机自启（Windows 注册表 / 启动文件夹）
    "minimize_to_tray": True,    # 关闭窗口时最小化到托盘而非退出
    "check_update": True,        # 启动时静默检查更新
}


# ─────────────────────── 资源路径（兼容 PyInstaller） ───────────────────────
def resource_path(rel: str) -> "Path":
    """获取资源绝对路径，兼容源码运行与 PyInstaller 打包后的临时目录。"""
    base = getattr(sys, "_MEIPASS", None)
    if base:  # 打包后：资源被解压到 _MEIPASS
        return Path(base) / rel
    return BASE_DIR / rel


APP_ICON = resource_path("app.ico")  # 应用图标（不存在则跳过）

# ─────────────────────── 版本信息（自动更新比对用） ───────────────────────
APP_VERSION = "1.1.0"
APP_NAME = "FaceAttendance"
APP_NAME_CN = "人脸识别考勤打卡系统"
# 更新检查地址：放置一个 JSON 文件，格式见 README「自动更新」章节
UPDATE_URL = "https://raw.githubusercontent.com/dumingzhou/FaceAttendance/main/version.json"
# 更新包下载页（浏览器打开，用户自行下载安装包）
DOWNLOAD_PAGE = "https://github.com/dumingzhou/FaceAttendance/releases/latest"

# 安装到 Program Files 后目录只读，数据需落到用户可写目录
if getattr(sys, "frozen", False):
    _writable = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / APP_NAME / "data"
else:
    _writable = DATA_DIR
_writable.mkdir(parents=True, exist_ok=True)
DATA_DIR = _writable
FACES_DIR = DATA_DIR / "faces"
ENCODINGS_FILE = DATA_DIR / "encodings.pkl"
ATTENDANCE_FILE = DATA_DIR / "attendance.csv"
CONFIG_FILE = DATA_DIR / "config.json"
FACES_DIR.mkdir(parents=True, exist_ok=True)

# 老版本数据迁移：把 exe 旁边 data 目录里的旧数据搬到可写目录
def _migrate_legacy_data():
    if not getattr(sys, "frozen", False):
        return
    old = Path(sys.executable).parent / "data"
    if old == DATA_DIR or not old.exists():
        return
    for item in old.rglob("*"):
        if item.is_file():
            rel = item.relative_to(old)
            dst = DATA_DIR / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            if not dst.exists():
                try:
                    item.replace(dst)
                except Exception:
                    pass

_migrate_legacy_data()


# ─────────────────────── 自动更新检查 ───────────────────────
def _version_tuple(v: str):
    try:
        return tuple(int(x) for x in str(v).strip().replace("v", "").split("."))
    except Exception:
        return (0,)


def check_update(timeout: int = 8) -> dict:
    """检查远端 version.json，返回 {'ok':bool,'latest':str,'has_update':bool,'notes':str,'error':str}"""
    import urllib.request
    result = {"ok": False, "latest": "", "has_update": False, "notes": "", "error": ""}
    try:
        req = urllib.request.Request(
            UPDATE_URL, headers={"User-Agent": f"{APP_NAME}/{APP_VERSION}"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            info = json.loads(resp.read().decode("utf-8"))
        latest = str(info.get("version", ""))
        result.update(
            ok=True,
            latest=latest,
            has_update=_version_tuple(latest) > _version_tuple(APP_VERSION),
            notes=str(info.get("notes", "") or info.get("changelog", "")),
        )
    except Exception as e:
        result["error"] = f"{type(e).__name__}: {e}"
    return result


# ─────────────────────── 开机自启管理（Windows） ───────────────────────
RUN_KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"


def _exe_path() -> str:
    """返回当前可执行文件路径（打包后为 exe，源码运行为 pythonw + 脚本）。"""
    if getattr(sys, "frozen", False):
        return sys.executable
    # 源码运行：用 pythonw 启动，避免黑框
    pyw = Path(sys.executable).with_name("pythonw.exe")
    return f'"{pyw if pyw.exists() else sys.executable}" "{Path(__file__).resolve()}"'


def set_autostart(enable: bool) -> bool:
    """设置/取消开机自启。优先写注册表 HKCU（无需管理员权限），失败回退启动文件夹。"""
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_SET_VALUE) as key:
            if enable:
                winreg.SetValueEx(key, APP_NAME, 0, winreg.REG_SZ, _exe_path())
            else:
                try:
                    winreg.DeleteValue(key, APP_NAME)
                except FileNotFoundError:
                    pass
        return True
    except Exception:
        # 回退：启动文件夹快捷方式
        try:
            startup = Path(os.environ.get("APPDATA", "")) / \
                r"Microsoft\Windows\Start Menu\Programs\Startup"
            lnk = startup / f"{APP_NAME}.bat"
            if enable:
                startup.mkdir(parents=True, exist_ok=True)
                lnk.write_text(f'@echo off\r\nstart "" {_exe_path()}\r\n',
                               encoding="utf-8")
            elif lnk.exists():
                lnk.unlink()
            return True
        except Exception:
            return False


def is_autostart() -> bool:
    """检测当前是否已开启开机自启。"""
    if not sys.platform.startswith("win"):
        return False
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, RUN_KEY, 0,
                            winreg.KEY_READ) as key:
            winreg.QueryValueEx(key, APP_NAME)
        return True
    except Exception:
        startup = Path(os.environ.get("APPDATA", "")) / \
            r"Microsoft\Windows\Start Menu\Programs\Startup"
        return (startup / f"{APP_NAME}.bat").exists()


def load_config() -> dict:
    if CONFIG_FILE.exists():
        with open(CONFIG_FILE, "r", encoding="utf-8") as f:
            cfg = json.load(f)
        # 合并默认值（防止新增字段缺失）
        merged = {**DEFAULT_CONFIG, **cfg}
        return merged
    save_config(DEFAULT_CONFIG)
    return dict(DEFAULT_CONFIG)


def save_config(cfg: dict):
    with open(CONFIG_FILE, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)


# ─────────────────────── 人脸编码库管理 ───────────────────────
class FaceDatabase:
    """管理已注册人脸的编码数据"""

    def __init__(self):
        self.encodings: list[np.ndarray] = []
        self.names: list[str] = []
        self._load()

    def _load(self):
        if ENCODINGS_FILE.exists():
            with open(ENCODINGS_FILE, "rb") as f:
                data = pickle.load(f)
            self.encodings = data.get("encodings", [])
            self.names = data.get("names", [])
            print(f"[FaceDB] 已加载 {len(set(self.names))} 人，共 {len(self.encodings)} 条编码")

    def save(self):
        with open(ENCODINGS_FILE, "wb") as f:
            pickle.dump({"encodings": self.encodings, "names": self.names}, f)

    def add(self, encoding: np.ndarray, name: str):
        self.encodings.append(encoding)
        self.names.append(name)
        self.save()

    def add_batch(self, encodings: list, name: str):
        for enc in encodings:
            self.encodings.append(enc)
            self.names.append(name)
        self.save()

    def delete_person(self, name: str):
        """删除某人的所有人脸数据"""
        indices = [i for i, n in enumerate(self.names) if n == name]
        for i in sorted(indices, reverse=True):
            self.encodings.pop(i)
            self.names.pop(i)
        self.save()
        # 删除图片
        person_dir = FACES_DIR / name
        if person_dir.exists():
            for f in person_dir.iterdir():
                f.unlink()
            person_dir.rmdir()

    def list_persons(self) -> list[str]:
        return sorted(set(self.names))

    def recognize(self, frame: np.ndarray, tolerance: float = 0.45):
        """
        识别帧中的人脸
        返回: list of (name, confidence, location)
        """
        # 缩小帧加速检测
        small = cv2.resize(frame, (0, 0), fx=0.5, fy=0.5)
        rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)

        locations = face_recognition.face_locations(rgb_small, model="hog")
        encodings = face_recognition.face_encodings(rgb_small, locations)

        results = []
        if not self.encodings:
            return results

        for loc, enc in zip(locations, encodings):
            distances = face_recognition.face_distance(self.encodings, enc)
            best_idx = np.argmin(distances)
            best_dist = distances[best_idx]
            confidence = max(0.0, 1.0 - best_dist)

            if best_dist <= tolerance:
                name = self.names[best_idx]
            else:
                name = "陌生人"

            # 坐标还原到原始尺寸
            top, right, bottom, left = loc
            results.append((name, confidence, (top * 2, right * 2, bottom * 2, left * 2)))

        return results


# ─────────────────────── 打卡记录管理 ───────────────────────
class AttendanceManager:
    """管理打卡记录的读写"""

    CSV_HEADER = ["姓名", "日期", "上班时间", "下班时间", "上班状态", "下班状态", "备注"]

    def __init__(self):
        self._ensure_file()

    def _ensure_file(self):
        if not ATTENDANCE_FILE.exists():
            with open(ATTENDANCE_FILE, "w", newline="", encoding="utf-8-sig") as f:
                writer = csv.writer(f)
                writer.writerow(self.CSV_HEADER)

    def _read_all(self) -> list[dict]:
        records = []
        with open(ATTENDANCE_FILE, "r", encoding="utf-8-sig") as f:
            reader = csv.DictReader(f)
            for row in reader:
                records.append(dict(row))
        return records

    def _write_all(self, records: list[dict]):
        with open(ATTENDANCE_FILE, "w", newline="", encoding="utf-8-sig") as f:
            writer = csv.DictWriter(f, fieldnames=self.CSV_HEADER)
            writer.writeheader()
            for r in records:
                writer.writerow(r)

    def get_today_record(self, name: str) -> dict | None:
        """获取某人今天的打卡记录"""
        today = date.today().isoformat()
        records = self._read_all()
        for r in records:
            if r["姓名"] == name and r["日期"] == today:
                return r
        return None

    def check_in(self, name: str, cfg: dict) -> dict:
        """
        上班打卡
        返回: {"action": "check_in", "status": "正常/迟到", "time": "..."}
        """
        now = datetime.now()
        today = now.date().isoformat()
        time_str = now.strftime("%H:%M:%S")
        work_start = datetime.strptime(cfg["work_start"], "%H:%M").time()
        late_threshold = datetime.strptime(cfg["late_threshold"], "%H:%M").time()

        records = self._read_all()

        # 查找今日记录
        existing = None
        for r in records:
            if r["姓名"] == name and r["日期"] == today:
                existing = r
                break

        if existing and existing.get("上班时间"):
            return {"action": "check_in", "status": "已打卡", "time": existing["上班时间"],
                    "message": f"今天已上班打卡（{existing['上班时间']}）", "duplicate": True}

        current_time = now.time()
        if current_time <= work_start:
            status = "正常"
        elif current_time <= late_threshold:
            status = "正常"
        else:
            status = "迟到"

        if existing:
            existing["上班时间"] = time_str
            existing["上班状态"] = status
        else:
            records.append({
                "姓名": name, "日期": today,
                "上班时间": time_str, "下班时间": "",
                "上班状态": status, "下班状态": "", "备注": ""
            })

        self._write_all(records)
        return {"action": "check_in", "status": status, "time": time_str,
                "message": f"上班打卡成功 - {status}", "duplicate": False}

    def check_out(self, name: str, cfg: dict) -> dict:
        """
        下班打卡
        """
        now = datetime.now()
        today = now.date().isoformat()
        time_str = now.strftime("%H:%M:%S")
        work_end = datetime.strptime(cfg["work_end"], "%H:%M").time()
        early_threshold = datetime.strptime(cfg["early_threshold"], "%H:%M").time()

        records = self._read_all()

        existing = None
        for r in records:
            if r["姓名"] == name and r["日期"] == today:
                existing = r
                break

        if not existing or not existing.get("上班时间"):
            return {"action": "check_out", "status": "未上班打卡",
                    "time": time_str, "message": "请先上班打卡！", "duplicate": True}

        if existing.get("下班时间"):
            return {"action": "check_out", "status": "已打卡", "time": existing["下班时间"],
                    "message": f"今天已下班打卡（{existing['下班时间']}）", "duplicate": True}

        current_time = now.time()
        if current_time >= work_end:
            status = "正常"
        elif current_time >= early_threshold:
            status = "正常"
        else:
            status = "早退"

        existing["下班时间"] = time_str
        existing["下班状态"] = status
        self._write_all(records)
        return {"action": "check_out", "status": status, "time": time_str,
                "message": f"下班打卡成功 - {status}", "duplicate": False}

    def auto_check(self, name: str, cfg: dict) -> dict:
        """自动判断上班还是下班打卡"""
        record = self.get_today_record(name)
        if record and record.get("上班时间") and not record.get("下班时间"):
            return self.check_out(name, cfg)
        else:
            return self.check_in(name, cfg)

    def get_records(self, name: str = None, start_date: str = None, end_date: str = None) -> list[dict]:
        """查询记录"""
        records = self._read_all()
        if name:
            records = [r for r in records if r["姓名"] == name]
        if start_date:
            records = [r for r in records if r["日期"] >= start_date]
        if end_date:
            records = [r for r in records if r["日期"] <= end_date]
        return records

    def export_excel(self, output_path: str = None):
        """导出为 Excel"""
        try:
            import openpyxl
            from openpyxl.styles import Font, Alignment, PatternFill, Border, Side
        except ImportError:
            return None

        if output_path is None:
            output_path = str(DATA_DIR / f"attendance_{date.today().isoformat()}.xlsx")

        records = self._read_all()
        wb = openpyxl.Workbook()
        ws = wb.active
        ws.title = "考勤记录"

        # 样式
        header_font = Font(name="微软雅黑", bold=True, size=12, color="FFFFFF")
        header_fill = PatternFill(start_color="4472C4", end_color="4472C4", fill_type="solid")
        cell_font = Font(name="微软雅黑", size=11)
        center = Alignment(horizontal="center", vertical="center")
        thin_border = Border(
            left=Side(style="thin"), right=Side(style="thin"),
            top=Side(style="thin"), bottom=Side(style="thin")
        )

        # 写表头
        ws.append(self.CSV_HEADER)
        for col in range(1, len(self.CSV_HEADER) + 1):
            cell = ws.cell(row=1, column=col)
            cell.font = header_font
            cell.fill = header_fill
            cell.alignment = center
            cell.border = thin_border

        # 写数据
        for r in records:
            row = [r.get(h, "") for h in self.CSV_HEADER]
            ws.append(row)
            row_idx = ws.max_row
            for col in range(1, len(self.CSV_HEADER) + 1):
                cell = ws.cell(row=row_idx, column=col)
                cell.font = cell_font
                cell.alignment = center
                cell.border = thin_border
                # 迟到/早退标红
                if col in (5, 6) and cell.value in ("迟到", "早退"):
                    cell.font = Font(name="微软雅黑", size=11, color="FF0000", bold=True)

        # 列宽
        widths = [12, 14, 14, 14, 10, 10, 12]
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[openpyxl.utils.get_column_letter(i)].width = w

        wb.save(output_path)
        return output_path


# ─────────────────────── 图形界面 ───────────────────────
import tkinter as tk
from tkinter import ttk, messagebox, filedialog


class AttendanceApp:
    def __init__(self, root: tk.Tk):
        self.root = root
        self.root.title("🤖 人脸识别考勤打卡系统")
        self.root.geometry("1100x750")
        self.root.configure(bg="#1e1e2e")
        self.root.minsize(900, 650)
        self._set_window_icon(self.root)

        self.cfg = load_config()
        self.face_db = FaceDatabase()
        self.att_mgr = AttendanceManager()

        self._camera = None
        self._camera_running = False
        self._last_check_time = {}  # 防重复打卡
        self._tray = None
        self._really_quit = False

        self._build_ui()
        self._refresh_person_list()
        self._refresh_records()

        # 同步开机自启实际状态（可能被安装程序设置过）
        self.cfg["auto_start"] = is_autostart()
        self._init_tray()

        self.root.protocol("WM_DELETE_WINDOW", self._on_close)

        # 启动后 3 秒静默检查更新（不打断用户操作）
        if self.cfg.get("check_update", True):
            self.root.after(3000, self._check_update_silent)

    # ═══════════ UI 构建 ═══════════
    def _build_ui(self):
        # 顶部标题栏
        header = tk.Frame(self.root, bg="#2a2a4a", height=60)
        header.pack(fill=tk.X)
        header.pack_propagate(False)
        tk.Label(header, text="🤖 人脸识别考勤打卡系统", font=("微软雅黑", 18, "bold"),
                 fg="#ffffff", bg="#2a2a4a").pack(side=tk.LEFT, padx=20)
        self._clock_label = tk.Label(header, text="", font=("Consolas", 14),
                                     fg="#89b4fa", bg="#2a2a4a")
        self._clock_label.pack(side=tk.RIGHT, padx=20)
        self._tick_clock()

        # 主体区域
        body = tk.Frame(self.root, bg="#1e1e2e")
        body.pack(fill=tk.BOTH, expand=True, padx=10, pady=10)

        # 左侧面板
        left = tk.Frame(body, bg="#25253a", width=280)
        left.pack(side=tk.LEFT, fill=tk.Y, padx=(0, 8))
        left.pack_propagate(False)
        self._build_left_panel(left)

        # 右侧面板
        right = tk.Frame(body, bg="#25253a")
        right.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        self._build_right_panel(right)

        # 底部状态栏
        self._status_var = tk.StringVar(value="就绪")
        status_bar = tk.Label(self.root, textvariable=self._status_var,
                              font=("微软雅黑", 9), fg="#a6adc8",
                              bg="#181825", anchor=tk.W, padx=10)
        status_bar.pack(fill=tk.X, side=tk.BOTTOM)

    def _build_left_panel(self, parent):
        # ── 摄像头画面 ──
        cam_frame = tk.LabelFrame(parent, text=" 📷 摄像头 ", font=("微软雅黑", 11, "bold"),
                                  fg="#cdd6f4", bg="#25253a", bd=0)
        cam_frame.pack(fill=tk.X, padx=8, pady=8)

        self._canvas = tk.Canvas(cam_frame, width=260, height=200,
                                 bg="#11111b", highlightthickness=0)
        self._canvas.pack(padx=8, pady=8)

        # 摄像头控制按钮
        btn_frame = tk.Frame(cam_frame, bg="#25253a")
        btn_frame.pack(fill=tk.X, padx=8, pady=(0, 8))

        self._btn_cam = tk.Button(btn_frame, text="▶ 开启摄像头", font=("微软雅黑", 10),
                                  bg="#89b4fa", fg="#1e1e2e", bd=0, cursor="hand2",
                                  command=self._toggle_camera)
        self._btn_cam.pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        self._btn_check = tk.Button(btn_frame, text="🕐 打卡", font=("微软雅黑", 10),
                                    bg="#a6e3a1", fg="#1e1e2e", bd=0, cursor="hand2",
                                    command=self._manual_check, state=tk.DISABLED)
        self._btn_check.pack(side=tk.RIGHT, fill=tk.X, expand=True, padx=(4, 0))

        # 识别结果
        self._result_var = tk.StringVar(value="")
        result_label = tk.Label(cam_frame, textvariable=self._result_var,
                                font=("微软雅黑", 11, "bold"), fg="#f38ba8",
                                bg="#25253a", wraplength=250)
        result_label.pack(padx=8, pady=(0, 8))

        # ── 人员管理 ──
        person_frame = tk.LabelFrame(parent, text=" 👤 人员管理 ", font=("微软雅黑", 11, "bold"),
                                     fg="#cdd6f4", bg="#25253a", bd=0)
        person_frame.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # 注册区
        reg_frame = tk.Frame(person_frame, bg="#25253a")
        reg_frame.pack(fill=tk.X, padx=8, pady=4)

        self._name_var = tk.StringVar()
        tk.Entry(reg_frame, textvariable=self._name_var, font=("微软雅黑", 11),
                 bg="#313155", fg="#cdd6f4", insertbackground="#cdd6f4",
                 bd=0, width=14).pack(side=tk.LEFT, fill=tk.X, expand=True, padx=(0, 4))

        tk.Button(reg_frame, text="＋ 注册", font=("微软雅黑", 10),
                  bg="#cba6f7", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._register_person).pack(side=tk.RIGHT)

        # 人员列表
        list_container = tk.Frame(person_frame, bg="#25253a")
        list_container.pack(fill=tk.BOTH, expand=True, padx=8, pady=4)

        scrollbar = ttk.Scrollbar(list_container)
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y)

        self._person_listbox = tk.Listbox(list_container, font=("微软雅黑", 11),
                                          bg="#313155", fg="#cdd6f4",
                                          selectbackground="#89b4fa", selectforeground="#1e1e2e",
                                          bd=0, yscrollcommand=scrollbar.set)
        self._person_listbox.pack(fill=tk.BOTH, expand=True)
        scrollbar.config(command=self._person_listbox.yview)

        tk.Button(person_frame, text="🗑 删除选中人员", font=("微软雅黑", 9),
                  bg="#f38ba8", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._delete_person).pack(fill=tk.X, padx=8, pady=(0, 8))

    def _build_right_panel(self, parent):
        # 使用 Notebook 切换视图
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TNotebook", background="#25253a", borderwidth=0)
        style.configure("TNotebook.Tab", font=("微软雅黑", 11, "bold"),
                        padding=[15, 8], background="#313155", foreground="#cdd6f4")
        style.map("TNotebook.Tab", background=[("selected", "#89b4fa")],
                  foreground=[("selected", "#1e1e2e")])
        style.configure("Treeview", font=("微软雅黑", 10), rowheight=28,
                        background="#313155", foreground="#cdd6f4",
                        fieldbackground="#313155")
        style.configure("Treeview.Heading", font=("微软雅黑", 10, "bold"),
                        background="#45475a", foreground="#cdd6f4")
        style.map("Treeview", background=[("selected", "#585b70")])

        notebook = ttk.Notebook(parent)
        notebook.pack(fill=tk.BOTH, expand=True, padx=8, pady=8)

        # Tab 1: 今日打卡
        tab_today = tk.Frame(notebook, bg="#25253a")
        notebook.add(tab_today, text=" 📋 今日考勤 ")
        self._build_today_tab(tab_today)

        # Tab 2: 历史记录
        tab_history = tk.Frame(notebook, bg="#25253a")
        notebook.add(tab_history, text=" 📊 历史记录 ")
        self._build_history_tab(tab_history)

        # Tab 3: 系统设置
        tab_settings = tk.Frame(notebook, bg="#25253a")
        notebook.add(tab_settings, text=" ⚙️ 系统设置 ")
        self._build_settings_tab(tab_settings)

    def _build_today_tab(self, parent):
        toolbar = tk.Frame(parent, bg="#25253a")
        toolbar.pack(fill=tk.X, padx=8, pady=8)

        tk.Button(toolbar, text="🔄 刷新", font=("微软雅黑", 10),
                  bg="#89b4fa", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._refresh_records).pack(side=tk.LEFT, padx=(0, 8))

        tk.Button(toolbar, text="📥 导出Excel", font=("微软雅黑", 10),
                  bg="#a6e3a1", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._export_excel).pack(side=tk.LEFT)

        columns = ("姓名", "日期", "上班时间", "下班时间", "上班状态", "下班状态")
        self._today_tree = ttk.Treeview(parent, columns=columns, show="headings", height=15)
        for col in columns:
            self._today_tree.heading(col, text=col)
            self._today_tree.column(col, width=120, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self._today_tree.yview)
        self._today_tree.configure(yscrollcommand=scrollbar.set)
        self._today_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(0, 8))

    def _build_history_tab(self, parent):
        toolbar = tk.Frame(parent, bg="#25253a")
        toolbar.pack(fill=tk.X, padx=8, pady=8)

        tk.Label(toolbar, text="姓名:", font=("微软雅黑", 10),
                 fg="#cdd6f4", bg="#25253a").pack(side=tk.LEFT)
        self._filter_name = tk.StringVar()
        tk.Entry(toolbar, textvariable=self._filter_name, font=("微软雅黑", 10),
                 bg="#313155", fg="#cdd6f4", bd=0, width=10).pack(side=tk.LEFT, padx=4)

        tk.Label(toolbar, text="从:", font=("微软雅黑", 10),
                 fg="#cdd6f4", bg="#25253a").pack(side=tk.LEFT, padx=(10, 0))
        self._filter_start = tk.StringVar(value=date.today().replace(day=1).isoformat())
        tk.Entry(toolbar, textvariable=self._filter_start, font=("微软雅黑", 10),
                 bg="#313155", fg="#cdd6f4", bd=0, width=12).pack(side=tk.LEFT, padx=4)

        tk.Label(toolbar, text="到:", font=("微软雅黑", 10),
                 fg="#cdd6f4", bg="#25253a").pack(side=tk.LEFT)
        self._filter_end = tk.StringVar(value=date.today().isoformat())
        tk.Entry(toolbar, textvariable=self._filter_end, font=("微软雅黑", 10),
                 bg="#313155", fg="#cdd6f4", bd=0, width=12).pack(side=tk.LEFT, padx=4)

        tk.Button(toolbar, text="🔍 查询", font=("微软雅黑", 10),
                  bg="#89b4fa", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._query_history).pack(side=tk.LEFT, padx=10)

        columns = ("姓名", "日期", "上班时间", "下班时间", "上班状态", "下班状态")
        self._history_tree = ttk.Treeview(parent, columns=columns, show="headings", height=15)
        for col in columns:
            self._history_tree.heading(col, text=col)
            self._history_tree.column(col, width=120, anchor=tk.CENTER)

        scrollbar = ttk.Scrollbar(parent, orient=tk.VERTICAL, command=self._history_tree.yview)
        self._history_tree.configure(yscrollcommand=scrollbar.set)
        self._history_tree.pack(fill=tk.BOTH, expand=True, padx=8, pady=(0, 8))
        scrollbar.pack(side=tk.RIGHT, fill=tk.Y, padx=(0, 8), pady=(0, 8))

    def _build_settings_tab(self, parent):
        frame = tk.Frame(parent, bg="#25253a")
        frame.pack(fill=tk.BOTH, expand=True, padx=20, pady=20)

        settings = [
            ("上班时间", "work_start", "如 09:00"),
            ("下班时间", "work_end", "如 18:00"),
            ("迟到阈值", "late_threshold", "如 09:30"),
            ("早退阈值", "early_threshold", "如 17:30"),
            ("识别容差", "recognition_tolerance", "0.3~0.6，越小越严格"),
            ("最小采集数", "min_samples", "注册时最少采集样本"),
            ("打卡冷却(秒)", "cooldown_seconds", "同一人两次打卡间隔"),
        ]

        self._setting_vars = {}
        for i, (label, key, hint) in enumerate(settings):
            row = tk.Frame(frame, bg="#25253a")
            row.pack(fill=tk.X, pady=6)

            tk.Label(row, text=label + ":", font=("微软雅黑", 11),
                     fg="#cdd6f4", bg="#25253a", width=12, anchor=tk.W).pack(side=tk.LEFT)

            var = tk.StringVar(value=str(self.cfg.get(key, "")))
            self._setting_vars[key] = var
            tk.Entry(row, textvariable=var, font=("微软雅黑", 11),
                     bg="#313155", fg="#cdd6f4", bd=0, width=15).pack(side=tk.LEFT, padx=8)

            tk.Label(row, text=hint, font=("微软雅黑", 9),
                     fg="#6c7086", bg="#25253a").pack(side=tk.LEFT)

        # ── 系统相关开关（布尔，单独处理） ──
        tk.Frame(frame, bg="#45475a", height=1).pack(fill=tk.X, pady=12)
        self._auto_start_var = tk.BooleanVar(value=bool(self.cfg.get("auto_start")))
        self._tray_var = tk.BooleanVar(value=bool(self.cfg.get("minimize_to_tray", True)))

        for text, var, tip in [
            ("🚀 开机自动启动", self._auto_start_var, "登录后自动运行（写入当前用户注册表）"),
            ("📌 关闭时最小化到托盘", self._tray_var, "点关闭按钮不退出，驻留托盘后台运行"),
        ]:
            row = tk.Frame(frame, bg="#25253a")
            row.pack(fill=tk.X, pady=4)
            tk.Checkbutton(row, text=text, variable=var, font=("微软雅黑", 11),
                           fg="#cdd6f4", bg="#25253a", selectcolor="#313155",
                           activebackground="#25253a", activeforeground="#cdd6f4",
                           bd=0, cursor="hand2").pack(side=tk.LEFT)
            tk.Label(row, text=tip, font=("微软雅黑", 9),
                     fg="#6c7086", bg="#25253a").pack(side=tk.LEFT, padx=10)

        # ── 自动更新 ──
        tk.Frame(frame, bg="#45475a", height=1).pack(fill=tk.X, pady=12)

        upd_row = tk.Frame(frame, bg="#25253a")
        upd_row.pack(fill=tk.X, pady=4)

        self._update_var = tk.BooleanVar(value=bool(self.cfg.get("check_update", True)))
        tk.Checkbutton(upd_row, text="🔄 启动时自动检查更新", variable=self._update_var,
                       font=("微软雅黑", 11), fg="#cdd6f4", bg="#25253a",
                       selectcolor="#313155", activebackground="#25253a",
                       activeforeground="#cdd6f4", bd=0, cursor="hand2").pack(side=tk.LEFT)

        tk.Button(upd_row, text="立即检查", font=("微软雅黑", 10),
                  bg="#45475a", fg="#cdd6f4", bd=0, cursor="hand2",
                  command=self._check_update_now).pack(side=tk.RIGHT)

        self._update_label = tk.Label(
            frame, text=f"当前版本 v{APP_VERSION}", font=("微软雅黑", 9),
            fg="#6c7086", bg="#25253a", anchor=tk.W, justify=tk.LEFT)
        self._update_label.pack(fill=tk.X, pady=2)

        tk.Button(frame, text="💾 保存设置", font=("微软雅黑", 12, "bold"),
                  bg="#a6e3a1", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._save_settings).pack(pady=20)

    # ═══════════ 时钟 ═══════════
    def _tick_clock(self):
        now = datetime.now()
        self._clock_label.config(text=now.strftime("%Y-%m-%d  %H:%M:%S"))
        self.root.after(1000, self._tick_clock)

    # ═══════════ 摄像头 ═══════════
    def _toggle_camera(self):
        if self._camera_running:
            self._stop_camera()
        else:
            self._start_camera()

    def _start_camera(self):
        self._camera = cv2.VideoCapture(self.cfg.get("camera_index", 0))
        if not self._camera.isOpened():
            messagebox.showerror("错误", "无法打开摄像头，请检查设备连接！")
            return

        self._camera_running = True
        self._btn_cam.config(text="⏹ 关闭摄像头", bg="#f38ba8")
        self._btn_check.config(state=tk.NORMAL)
        self._status_var.set("摄像头已开启 - 正在识别...")
        self._camera_loop()

    def _stop_camera(self):
        self._camera_running = False
        if self._camera:
            self._camera.release()
            self._camera = None
        self._btn_cam.config(text="▶ 开启摄像头", bg="#89b4fa")
        self._btn_check.config(state=tk.DISABLED)
        self._canvas.delete("all")
        self._status_var.set("摄像头已关闭")

    def _camera_loop(self):
        if not self._camera_running or not self._camera:
            return

        ret, frame = self._camera.read()
        if not ret:
            self._status_var.set("摄像头读取失败")
            self._stop_camera()
            return

        # 识别
        tolerance = self.cfg.get("recognition_tolerance", 0.45)
        results = self.face_db.recognize(frame, tolerance)

        # 绘制结果
        for name, confidence, (top, right, bottom, left) in results:
            if name == "陌生人":
                color = (0, 0, 255)
                label = "陌生人"
            else:
                color = (0, 255, 0)
                label = f"{name} ({confidence:.0%})"

            cv2.rectangle(frame, (left, top), (right, bottom), color, 2)
            cv2.putText(frame, label, (left, top - 10),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.6, color, 2)

            # 自动打卡（非陌生人 + 冷却时间内不重复）
            if name != "陌生人":
                self._auto_check(name, confidence)

        # 显示到Canvas
        self._show_frame(frame)

        self.root.after(30, self._camera_loop)

    def _show_frame(self, frame):
        """将 OpenCV 帧显示到 tkinter Canvas"""
        canvas_w = self._canvas.winfo_width() or 260
        canvas_h = self._canvas.winfo_height() or 200

        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w = frame_rgb.shape[:2]
        scale = min(canvas_w / w, canvas_h / h)
        new_w, new_h = int(w * scale), int(h * scale)
        frame_resized = cv2.resize(frame_rgb, (new_w, new_h))

        from PIL import Image, ImageTk
        img = Image.fromarray(frame_resized)
        self._photo = ImageTk.PhotoImage(img)
        self._canvas.delete("all")
        self._canvas.create_image(canvas_w // 2, canvas_h // 2, image=self._photo, anchor=tk.CENTER)

    def _auto_check(self, name: str, confidence: float):
        """自动打卡（带冷却）"""
        now = time.time()
        cooldown = self.cfg.get("cooldown_seconds", 30)

        if name in self._last_check_time:
            if now - self._last_check_time[name] < cooldown:
                return

        # 置信度不够高不自动打卡
        if confidence < 0.6:
            return

        self._last_check_time[name] = now
        result = self.att_mgr.auto_check(name, self.cfg)

        if not result.get("duplicate"):
            status_color = "#f38ba8" if result["status"] in ("迟到", "早退") else "#a6e3a1"
            self._result_var.set(f"{name} - {result['message']}")
            self._status_var.set(f"[自动打卡] {name}: {result['message']}")
            self._refresh_records()
            # 弹窗提示
            self.root.after(100, lambda: messagebox.showinfo(
                "打卡成功",
                f"👤 {name}\n🕐 {result['time']}\n📌 {result['message']}"
            ))

    def _manual_check(self):
        """手动点击打卡按钮"""
        if not self._camera_running:
            return

        ret, frame = self._camera.read()
        if not ret:
            return

        tolerance = self.cfg.get("recognition_tolerance", 0.45)
        results = self.face_db.recognize(frame, tolerance)

        # 找置信度最高的人脸
        known = [(n, c) for n, c, _ in results if n != "陌生人"]
        if not known:
            self._result_var.set("未识别到已注册人员")
            messagebox.showwarning("提示", "未识别到已注册人员，请先注册或调整位置")
            return

        known.sort(key=lambda x: x[1], reverse=True)
        name, confidence = known[0]

        result = self.att_mgr.auto_check(name, self.cfg)
        self._result_var.set(f"{name} - {result['message']}")
        self._status_var.set(f"[手动打卡] {name}: {result['message']}")

        if result.get("duplicate"):
            messagebox.showinfo("提示", result["message"])
        else:
            messagebox.showinfo("打卡成功",
                                f"👤 {name}\n🕐 {result['time']}\n📌 {result['message']}")
            self._refresh_records()

    # ═══════════ 人员管理 ═══════════
    def _register_person(self):
        name = self._name_var.get().strip()
        if not name:
            messagebox.showwarning("提示", "请输入姓名")
            return

        if name in self.face_db.list_persons():
            if not messagebox.askyesno("确认", f"'{name}' 已存在，是否追加采集？"):
                return

        # 打开注册窗口
        RegisterWindow(self.root, name, self.face_db, self.cfg, self._on_register_done)

    def _on_register_done(self, name: str, count: int):
        self._refresh_person_list()
        self._name_var.set("")
        self._status_var.set(f"注册完成: {name}，采集了 {count} 张样本")
        messagebox.showinfo("注册成功", f"✅ {name} 注册完成！\n采集样本: {count} 张")

    def _delete_person(self):
        selection = self._person_listbox.curselection()
        if not selection:
            messagebox.showwarning("提示", "请先选择要删除的人员")
            return

        name = self._person_listbox.get(selection[0])
        if not messagebox.askyesno("确认删除", f"确定删除 '{name}' 的所有人脸数据和记录？"):
            return

        self.face_db.delete_person(name)
        self._refresh_person_list()
        self._status_var.set(f"已删除: {name}")

    def _refresh_person_list(self):
        self._person_listbox.delete(0, tk.END)
        for name in self.face_db.list_persons():
            self._person_listbox.insert(tk.END, name)

    # ═══════════ 记录管理 ═══════════
    def _refresh_records(self):
        # 清空
        for item in self._today_tree.get_children():
            self._today_tree.delete(item)

        today = date.today().isoformat()
        records = self.att_mgr.get_records(start_date=today, end_date=today)
        for r in records:
            self._today_tree.insert("", tk.END, values=(
                r["姓名"], r["日期"], r.get("上班时间", ""),
                r.get("下班时间", ""), r.get("上班状态", ""), r.get("下班状态", "")
            ))

    def _query_history(self):
        for item in self._history_tree.get_children():
            self._history_tree.delete(item)

        name = self._filter_name.get().strip() or None
        start = self._filter_start.get().strip() or None
        end = self._filter_end.get().strip() or None

        records = self.att_mgr.get_records(name=name, start_date=start, end_date=end)
        for r in records:
            self._history_tree.insert("", tk.END, values=(
                r["姓名"], r["日期"], r.get("上班时间", ""),
                r.get("下班时间", ""), r.get("上班状态", ""), r.get("下班状态", "")
            ))

        self._status_var.set(f"查询到 {len(records)} 条记录")

    def _export_excel(self):
        path = self.att_mgr.export_excel()
        if path:
            messagebox.showinfo("导出成功", f"已导出到:\n{path}")
            self._status_var.set(f"已导出: {path}")
        else:
            messagebox.showwarning("提示", "导出失败，请安装 openpyxl：pip install openpyxl")

    # ═══════════ 设置 ═══════════
    def _save_settings(self):
        for key, var in self._setting_vars.items():
            val = var.get().strip()
            if key in ("recognition_tolerance",):
                try:
                    self.cfg[key] = float(val)
                except ValueError:
                    messagebox.showerror("错误", f"'{key}' 必须是数字")
                    return
            elif key in ("min_samples", "cooldown_seconds", "camera_index"):
                try:
                    self.cfg[key] = int(val)
                except ValueError:
                    messagebox.showerror("错误", f"'{key}' 必须是整数")
                    return
            else:
                self.cfg[key] = val

        # 布尔开关
        if hasattr(self, "_auto_start_var"):
            self.cfg["auto_start"] = bool(self._auto_start_var.get())
            self.cfg["minimize_to_tray"] = bool(self._tray_var.get())

        save_config(self.cfg)

        # 应用开机自启设置
        want = bool(self.cfg.get("auto_start"))
        if set_autostart(want):
            actual = is_autostart()
            if want and not actual:
                messagebox.showwarning("提示", "开机自启设置失败，请检查系统权限。")
            self.cfg["auto_start"] = actual
            save_config(self.cfg)

        self._status_var.set("设置已保存")
        messagebox.showinfo("成功", "设置已保存！")

    # ═══════════ 自动更新 ═══════════
    def _check_update_silent(self):
        """启动时后台静默检查，仅在有更新时提示。"""

        def worker():
            res = check_update()
            self.root.after(0, lambda: self._on_update_result(res, silent=True))

        threading.Thread(target=worker, daemon=True).start()

    def _check_update_now(self):
        """手动点击「立即检查」，无论结果都给出反馈。"""
        self._update_label.config(text="正在检查更新…", fg="#f9e2af")
        self._status_var.set("正在检查更新…")

        def worker():
            res = check_update()
            self.root.after(0, lambda: self._on_update_result(res, silent=False))

        threading.Thread(target=worker, daemon=True).start()

    def _on_update_result(self, res: dict, silent: bool = False):
        if not res.get("ok"):
            err = res.get("error", "未知错误")
            self._update_label.config(text=f"检查失败：{err[:60]}", fg="#f38ba8")
            if not silent:
                messagebox.showwarning(
                    "检查更新失败",
                    f"无法连接更新服务器。\n\n{err}\n\n"
                    f"可手动前往下载页：\n{DOWNLOAD_PAGE}",
                )
            self._status_var.set("更新检查失败")
            return

        latest = res.get("latest", "")
        if res.get("has_update"):
            self._update_label.config(
                text=f"发现新版本 v{latest}（当前 v{APP_VERSION}）", fg="#a6e3a1"
            )
            notes = (res.get("notes") or "").strip()
            msg = (
                f"发现新版本：v{latest}\n当前版本：v{APP_VERSION}\n\n"
                f"{('更新内容：\n' + notes) if notes else ''}\n"
                f"是否前往下载最新安装包？"
            )
            if messagebox.askyesno("发现新版本", msg.strip()):
                self._open_download_page()
            self._status_var.set(f"发现新版本 v{latest}")
        else:
            self._update_label.config(
                text=f"已是最新版本 v{APP_VERSION}", fg="#6c7086"
            )
            if not silent:
                messagebox.showinfo("检查更新", f"当前已是最新版本（v{APP_VERSION}）")
            self._status_var.set("已是最新版本")

    @staticmethod
    def _open_download_page():
        import webbrowser
        try:
            webbrowser.open(DOWNLOAD_PAGE)
        except Exception:
            pass

    # ═══════════ 图标 / 系统托盘 ═══════════
    @staticmethod
    def _set_window_icon(win):
        """为窗口设置 ico 图标（文件存在时才设置，避免报错）。"""
        if APP_ICON.exists():
            try:
                win.iconbitmap(str(APP_ICON))
            except Exception:
                pass

    def _init_tray(self):
        """初始化系统托盘图标（pystray 不可用时静默跳过）。"""
        if not self.cfg.get("minimize_to_tray", True):
            return
        try:
            import pystray
            from PIL import Image
        except Exception:
            return
        try:
            img = Image.open(str(APP_ICON)) if APP_ICON.exists() else \
                Image.new("RGB", (64, 64), (30, 30, 46))
            menu = pystray.Menu(
                pystray.MenuItem("显示主界面", self._tray_show, default=True),
                pystray.MenuItem("打开摄像头", self._tray_start_camera),
                pystray.MenuItem("退出", self._tray_quit),
            )
            self._tray = pystray.Icon(APP_NAME, img, "人脸识别考勤", menu)
            threading.Thread(target=self._tray.run, daemon=True).start()
        except Exception:
            self._tray = None

    def _tray_show(self, icon=None, item=None):
        self.root.after(0, self._restore_window)

    def _tray_start_camera(self, icon=None, item=None):
        self.root.after(0, self._start_camera)

    def _tray_quit(self, icon=None, item=None):
        self._really_quit = True
        self.root.after(0, self._quit_app)

    def _restore_window(self):
        self.root.deiconify()
        self.root.lift()
        self.root.focus_force()

    # ═══════════ 关闭 ═══════════
    def _on_close(self):
        # 配置了托盘且非强制退出 → 最小化到托盘
        if (self._tray is not None and not self._really_quit
                and self.cfg.get("minimize_to_tray", True)):
            self.root.withdraw()
            self._status_var.set("已最小化到托盘，双击图标可恢复")
            return
        self._quit_app()

    def _quit_app(self):
        self._stop_camera()
        if self._tray is not None:
            try:
                self._tray.stop()
            except Exception:
                pass
            self._tray = None
        self.root.destroy()


# ─────────────────────── 注册窗口 ───────────────────────
class RegisterWindow:
    """人脸注册窗口"""

    def __init__(self, parent, name: str, face_db: FaceDatabase, cfg: dict, callback):
        self.name = name
        self.face_db = face_db
        self.cfg = cfg
        self.callback = callback
        self.samples: list[np.ndarray] = []
        self._running = True

        self.win = tk.Toplevel(parent)
        self.win.title(f"注册 - {name}")
        self.win.geometry("560x520")
        self.win.configure(bg="#1e1e2e")
        self.win.grab_set()
        self.win.protocol("WM_DELETE_WINDOW", self._cancel)

        # 标题
        tk.Label(self.win, text=f"📸 正在注册: {name}", font=("微软雅黑", 16, "bold"),
                 fg="#cba6f7", bg="#1e1e2e").pack(pady=10)

        # 摄像头画面
        self._canvas = tk.Canvas(self.win, width=520, height=360,
                                 bg="#11111b", highlightthickness=0)
        self._canvas.pack(padx=20, pady=8)

        # 进度
        self._progress_var = tk.StringVar(value="样本: 0 / 5")
        tk.Label(self.win, textvariable=self._progress_var, font=("微软雅黑", 13),
                 fg="#a6e3a1", bg="#1e1e2e").pack()

        self._hint_var = tk.StringVar(value="请将人脸对准摄像头，保持自然表情")
        tk.Label(self.win, textvariable=self._hint_var, font=("微软雅黑", 10),
                 fg="#6c7086", bg="#1e1e2e").pack()

        # 按钮
        btn_frame = tk.Frame(self.win, bg="#1e1e2e")
        btn_frame.pack(pady=10)

        self._btn_capture = tk.Button(btn_frame, text="📷 采集一张", font=("微软雅黑", 11),
                                      bg="#89b4fa", fg="#1e1e2e", bd=0, cursor="hand2",
                                      command=self._capture)
        self._btn_capture.pack(side=tk.LEFT, padx=8)

        tk.Button(btn_frame, text="✅ 完成注册", font=("微软雅黑", 11),
                  bg="#a6e3a1", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._finish).pack(side=tk.LEFT, padx=8)

        tk.Button(btn_frame, text="❌ 取消", font=("微软雅黑", 11),
                  bg="#f38ba8", fg="#1e1e2e", bd=0, cursor="hand2",
                  command=self._cancel).pack(side=tk.LEFT, padx=8)

        # 启动摄像头
        self._cap = cv2.VideoCapture(cfg.get("camera_index", 0))
        self._preview_loop()

    def _preview_loop(self):
        if not self._running:
            return
        ret, frame = self._cap.read()
        if not ret:
            return

        # 检测人脸并画框
        small = cv2.resize(frame, (0, 0), fx=0.5, fy=0.5)
        rgb_small = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
        locations = face_recognition.face_locations(rgb_small, model="hog")

        for top, right, bottom, left in locations:
            cv2.rectangle(frame, (left * 2, top * 2), (right * 2, bottom * 2), (0, 255, 0), 2)

        if not locations:
            self._hint_var.set("⚠️ 未检测到人脸，请调整位置")
        else:
            self._hint_var.set("✅ 检测到人脸，点击「采集一张」")

        self._show_frame(frame)
        self.win.after(30, self._preview_loop)

    def _show_frame(self, frame):
        canvas_w = self._canvas.winfo_width() or 520
        canvas_h = self._canvas.winfo_height() or 360
        frame_rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        h, w = frame_rgb.shape[:2]
        scale = min(canvas_w / w, canvas_h / h)
        new_w, new_h = int(w * scale), int(h * scale)
        frame_resized = cv2.resize(frame_rgb, (new_w, new_h))

        from PIL import Image, ImageTk
        img = Image.fromarray(frame_resized)
        self._photo = ImageTk.PhotoImage(img)
        self._canvas.delete("all")
        self._canvas.create_image(canvas_w // 2, canvas_h // 2, image=self._photo, anchor=tk.CENTER)

    def _capture(self):
        ret, frame = self._cap.read()
        if not ret:
            return

        rgb = cv2.cvtColor(frame, cv2.COLOR_BGR2RGB)
        locations = face_recognition.face_locations(rgb, model="hog")
        encodings = face_recognition.face_encodings(rgb, locations)

        if not encodings:
            self._hint_var.set("⚠️ 未检测到人脸，请重试")
            return

        if len(locations) > 1:
            self._hint_var.set("⚠️ 检测到多张人脸，请保持一人")
            return

        self.samples.append(encodings[0])

        # 保存图片
        person_dir = FACES_DIR / self.name
        person_dir.mkdir(exist_ok=True)
        timestamp = int(time.time())
        img_path = person_dir / f"{self.name}_{timestamp}.jpg"
        cv2.imwrite(str(img_path), frame)

        min_samples = self.cfg.get("min_samples", 5)
        self._progress_var.set(f"样本: {len(self.samples)} / {min_samples}")
        self._hint_var.set(f"✅ 已采集第 {len(self.samples)} 张，可继续采集或点击完成")

    def _finish(self):
        min_samples = self.cfg.get("min_samples", 5)
        if len(self.samples) < min_samples:
            if not messagebox.askyesno(
                "样本不足",
                f"最少需要 {min_samples} 张样本，当前仅 {len(self.samples)} 张。\n是否仍要完成注册？"
            ):
                return

        # 存入数据库
        self.face_db.add_batch(self.samples, self.name)
        self._cleanup()
        self.callback(self.name, len(self.samples))

    def _cancel(self):
        self._cleanup()

    def _cleanup(self):
        self._running = False
        if self._cap:
            self._cap.release()
        self.win.destroy()


# ─────────────────────── 入口 ───────────────────────
def main():
    try:
        root = tk.Tk()
    except tk.TclError as e:
        # 无图形环境（如远程会话/服务模式）时给出可读提示而非静默闪退
        sys.stderr.write(f"[启动失败] 无法初始化图形界面: {e}\n")
        return 1

    try:
        app = AttendanceApp(root)  # noqa: F841
        root.mainloop()
    except Exception as e:
        import traceback
        err = "".join(traceback.format_exception(type(e), e, e.__traceback__))
        sys.stderr.write(err)
        try:
            messagebox.showerror(
                "启动失败",
                f"程序启动时发生错误：\n\n{e}\n\n"
                f"常见原因：\n"
                f"• 缺少 Visual C++ 运行库（请安装 VC_redist.x64.exe）\n"
                f"• 摄像头被其他程序占用\n"
                f"• dlib / opencv 版本不匹配\n\n"
                f"详细信息已写入日志文件。",
            )
        except Exception:
            pass
        try:
            log = DATA_DIR / "crash.log"
            log.write_text(err, encoding="utf-8")
        except Exception:
            pass
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
