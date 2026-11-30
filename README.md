# 🤖 人脸识别考勤打卡系统

基于 Python + OpenCV + face_recognition 的桌面端人脸识别考勤系统，支持实时摄像头打卡、人脸注册、考勤记录管理。

---

## 功能特性

- 📷 **实时人脸识别** — 调用本地摄像头，实时检测并识别人脸
- ✅ **自动上下班判断** — 首次识别自动打上班卡，再次识别打下班卡
- ⏰ **迟到/早退标记** — 可配置时间阈值，自动标记异常状态
- 👤 **人脸注册管理** — 采集多角度样本，128维特征编码本地存储
- 📊 **考勤记录查询** — 按姓名/日期范围筛选历史记录
- 📥 **Excel 导出** — 一键导出带样式的考勤报表
- 🎨 **深色主题 GUI** — tkinter 现代化深色界面
- 🖥️ **系统托盘驻留** — 关闭窗口最小化到托盘，后台持续运行，托盘菜单可快速开关摄像头
- 🚀 **开机自启动** — 一键写入当前用户启动项（注册表，无需管理员）
- 🎁 **安装包分发** — Inno Setup 生成 `.exe` 安装向导，含桌面图标/开始菜单/卸载

---

## 快速开始

### 1. 安装依赖

```bash
pip install -r requirements.txt
```

> **Windows 用户注意**：`face_recognition` 依赖 `dlib`，推荐安装方式：
> ```bash
> # 方式一：使用预编译 wheel（推荐）
> pip install dlib-19.24.0-cp312-cp312-win_amd64.whl
> # 方式二：源码编译（需 CMake + Visual Studio Build Tools）
> pip install dlib
> 
> pip install face-recognition
> ```

### 2. 运行程序

```bash
python app.py
```

---

## 📦 打包成 Windows .exe

### 方法一：目录模式（推荐，启动快）

双击运行 **`build.bat`**，脚本会自动：
1. 安装 PyInstaller 和所有依赖
2. 执行打包
3. 输出到 `dist/FaceAttendance/` 目录

打包完成后，将整个 `dist/FaceAttendance/` 文件夹拷贝到目标电脑，双击 `FaceAttendance.exe` 即可运行。

### 方法二：单文件模式

双击运行 **`build_onefile.bat`**，生成单个 `dist/FaceAttendance.exe` 文件。

> 单文件模式启动稍慢（每次需解压临时文件），但分发更方便。

### 手动打包命令

```bash
# 安装 PyInstaller
pip install pyinstaller

# 目录模式（推荐）
pyinstaller FaceAttendance.spec --clean

# 单文件模式
pyinstaller --onefile --windowed --name FaceAttendance ^
    --hidden-import face_recognition ^
    --hidden-import dlib ^
    --hidden-import cv2 ^
    --hidden-import PIL._tkinter_finder ^
    --exclude-module matplotlib ^
    --exclude-module scipy ^
    --exclude-module pandas ^
    app.py
```

### 打包注意事项

| 问题 | 解决方案 |
|------|----------|
| 找不到 dlib | 确保 dlib 已正确安装，可手动指定 `--hidden-import dlib` |
| OpenCV 报错 | 添加 `--hidden-import cv2.data` |
| 缺少 tk 组件 | 添加 `--hidden-import PIL._tkinter_finder` |
| exe 体积过大 | 在 `excludes` 中排除 matplotlib/scipy/pandas 等 |
| 杀毒软件误报 | PyInstaller 打包的 exe 可能被误报，添加白名单即可 |
| 运行闪退 | 去掉 `--windowed` 改为 `--console` 查看报错信息 |

### 方法三：一键生成安装包（推荐分发用）

用 **Inno Setup** 把 exe 包成一个安装向导，最终用户双击 → 下一步 → 装好，自动创建桌面/开始菜单图标。

1. 安装 [Inno Setup 6](https://jrsoftware.org/isdl.php)（免费，只需装一次）
2. **双击 `package_all.bat`** — 自动完成：装依赖 → 清理旧产物 → PyInstaller 打包 → 组件检查 → Inno Setup 生成安装包
3. 产物在 `installer_output/FaceAttendance_Setup_1.1.0.exe`

安装向导可选任务：
- ☑ 创建桌面快捷方式（默认勾选）
- ☐ **开机自动启动**（勾选后写入当前用户「启动」文件夹）

> 只想要免安装版？跳过 Inno Setup，直接分发 `dist/FaceAttendance/` 整个文件夹即可。

---

## 🛡️ 三大分发增强

### 1. VC++ 运行库自动检测安装

PyInstaller 打包的程序在**没装过开发环境的电脑**上常因缺 VC++ 运行库直接闪退。

- 安装包**安装前**自动读注册表检测 VC++ 2015-2022 x64，缺失才装，已装则跳过
- 把 `VC_redist.x64.exe` 放进 `redist/` 目录即可随包携带、静默安装（`/quiet /norestart`）
- 未携带时降级为提示用户自行下载，**不阻断**主程序安装

下载：https://learn.microsoft.com/cpp/windows/latest-supported-vc-redist → X64

> 正确处理了退出码：`0`/`3010`（需重启）/`1638`（已装更高版本）都视为成功。

### 2. 数字签名（消除「未知发布者」警告）

1. 把代码签名证书 `mycert.pfx` 放进 `cert/` 目录
2. 打开 `installer.iss` 顶部，取消这几行注释并改实际路径：

```pascal
#define SignTool      "C:\Program Files (x86)\Windows Kits\10\bin\10.0.22621.0\x64\signtool.exe"
#define CertPfx       "cert\mycert.pfx"
#define CertPwd       "你的证书密码"
#define CertTimestamp "http://timestamp.digicert.com"
```

3. 重跑 `package_all.bat` — **安装包与卸载程序都会自动签名**（`SignedUninstaller=yes`）

加了 RFC3161 时间戳，证书过期后已签名的包依然有效。无证书也能正常打包，只是首次运行会提示「未知发布者」。

### 3. 自动更新检查

程序**启动 3 秒后静默检查**（不打断操作），设置页另有「立即检查」按钮。

**服务端**：把一个 JSON 放到公网可访问地址，然后改 `app.py` 顶部的 `UPDATE_URL`：

```json
{
  "version": "1.2.0",
  "notes": "1. 优化弱光识别率\n2. 修复 Excel 中文乱码",
  "download_url": "https://github.com/dumingzhou/FaceAttendance/releases/latest/download/FaceAttendance_Setup_1.2.0.exe",
  "published_at": "2026-12-01"
}
```

样例见 `data/version.json.example`。有新版时弹窗展示更新内容，确认后打开下载页。

> 版本号比较按数字段逐段比（`1.2.3 < 1.10.0`），不是字符串比较，已通过单元测试。检查失败只静默记录，绝不影响正常打卡。

---

## 📂 数据目录与权限

安装到 `C:\Program Files\` 后目录**只读**，程序会自动把数据改放到**用户可写目录**：

| 运行方式 | 数据目录 |
|---------|---------|
| 源码运行 | `项目目录/data/` |
| 打包安装 | `%LOCALAPPDATA%\FaceAttendance\data\` |

首次运行会**自动迁移** exe 旁边的旧数据，老用户不会丢记录。

---

## 项目结构

```
face_attendance/
├── app.py                  # 主程序（含自动更新、托盘、自启）
├── app.ico                 # 应用图标（多尺寸）
├── app_icon.png            # 图标 PNG 版（256px）
├── FaceAttendance.spec     # PyInstaller 打包配置
├── build.bat               # Windows 一键打包（目录模式）
├── build_onefile.bat       # Windows 一键打包（单文件模式）
├── package_all.bat         # ★ 一键完整打包（依赖+打包+安装包）
├── installer.iss           # ★ Inno Setup 脚本（VC++检测 + 签名）
├── requirements.txt        # Python 依赖
├── redist/                 # ★ 放 VC_redist.x64.exe（可选）
│   └── README.txt
├── cert/                   # ★ 放代码签名证书（可选）
│   └── README.txt
├── data/                   # 运行时生成
│   ├── config.json
│   ├── version.json.example # ★ 自动更新 JSON 样例
│   ├── encodings.pkl       # 人脸编码数据库
│   ├── attendance.csv      # 打卡记录
│   └── faces/
└── installer_output/       # 打包产物：FaceAttendance_Setup_1.1.0.exe
```

---

## 使用说明

1. **注册人员**：输入姓名 → 点击「＋ 注册」→ 对准摄像头采集 5+ 张 → 点击「完成注册」
2. **开启打卡**：点击「▶ 开启摄像头」→ 系统自动识别并打卡
3. **查看记录**：「今日考勤」/「历史记录」标签页查看
4. **导出报表**：点击「📥 导出Excel」

---

## 系统配置

在「⚙️ 系统设置」标签页可调整：

| 配置项 | 默认值 | 说明 |
|--------|--------|------|
| 上班时间 | 09:00 | 此时间之后打卡算迟到 |
| 下班时间 | 18:00 | 此时间之前打卡算早退 |
| 迟到阈值 | 09:30 | 超过此时间标记迟到 |
| 早退阈值 | 17:30 | 早于此时间标记早退 |
| 识别容差 | 0.45 | 0.3~0.6，越小越严格 |
| 打卡冷却 | 30秒 | 同一人两次打卡最小间隔 |
| 🚀 开机自动启动 | 关 | 写入当前用户注册表 Run 项 |
| 📌 关闭时最小化到托盘 | 开 | 点×不退出，驻留托盘后台运行 |
| 🔄 启动时自动检查更新 | 开 | 静默检查，有新版才提示 |

---

## 技术栈

- **GUI**: tkinter + ttkbootstrap 风格
- **人脸识别**: face_recognition (dlib)
- **图像处理**: OpenCV
- **数据存储**: CSV + Pickle（纯本地，无需数据库）
- **Excel 导出**: openpyxl
- **打包**: PyInstaller
