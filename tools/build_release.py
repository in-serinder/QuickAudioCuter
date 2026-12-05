"""一键构建发布物：便携版目录、单文件便携 exe、安装程序。

    python tools/build_release.py            # 全部构建
    python tools/build_release.py app        # 只构建 onedir 便携目录
    python tools/build_release.py portable   # 只构建单文件 exe
    python tools/build_release.py installer  # 只构建安装包（需要先有 onedir 产物）

产物：
    release/QuickAudioCuter/                    可直接运行的文件夹版
    release/QuickAudioCuter-Portable-1.0.0.exe  单文件便携版
    release/QuickAudioCuter-1.0.0-portable.zip  便携版压缩包
    release/QuickAudioCuter_Setup_1.0.0.exe     安装程序
"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BUILD = ROOT / "build"
RELEASE = ROOT / "release"
SPEC_DIR = BUILD / "spec"
PYI_WORK = BUILD / "pyi"

VERSION = "1.0.0"
APP_NAME = "QuickAudioCuter"
DISPLAY_NAME = "快录音频 QuickAudioCuter"


# --------------------------------------------------------------------------- 资源
def ensure_icon() -> Path:
    """用程序内的矢量图标渲染出多尺寸 .ico，PyInstaller 需要真实文件。"""
    ico_path = BUILD / "app.ico"
    if ico_path.exists():
        return ico_path

    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    sys.path.insert(0, str(ROOT))
    from PySide6.QtWidgets import QApplication

    from qac import theme

    _app = QApplication.instance() or QApplication([])
    icon = theme.make_icon()
    BUILD.mkdir(parents=True, exist_ok=True)

    sizes = (16, 24, 32, 48, 64, 128, 256)
    blobs: list[tuple[int, bytes]] = []
    for size in sizes:
        pix = icon.pixmap(size, size)
        tmp = BUILD / f"icon_{size}.png"
        pix.save(str(tmp), "PNG")
        blobs.append((size, tmp.read_bytes()))

    header = struct.pack("<HHH", 0, 1, len(blobs))
    offset = 6 + 16 * len(blobs)
    entries = b""
    for size, data in blobs:
        dimension = 0 if size >= 256 else size
        entries += struct.pack("<BBBBHHII", dimension, dimension, 0, 0, 1, 32,
                              len(data), offset)
        offset += len(data)
    ico_path.write_bytes(header + entries + b"".join(d for _s, d in blobs))
    for size, _data in blobs:
        (BUILD / f"icon_{size}.png").unlink(missing_ok=True)
    return ico_path


def ensure_version_info() -> Path:
    path = BUILD / "version_info.txt"
    if path.exists():
        return path
    major, minor, patch = (int(v) for v in VERSION.split("."))
    content = f"""# UTF-8
VSVersionInfo(
  ffi=FixedFileInfo(
    filevers=({major}, {minor}, {patch}, 0),
    prodvers=({major}, {minor}, {patch}, 0),
    mask=0x3f,
    flags=0x0,
    OS=0x40004,
    fileType=0x1,
    subtype=0x0,
    date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('080404b0', [
        StringStruct('CompanyName', 'QuickAudioCuter'),
        StringStruct('FileDescription', '{DISPLAY_NAME}'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', '{APP_NAME}'),
        StringStruct('LegalCopyright', 'MIT License'),
        StringStruct('OriginalFilename', '{APP_NAME}.exe'),
        StringStruct('ProductName', 'QuickAudioCuter'),
        StringStruct('ProductVersion', '{VERSION}')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [2052, 1200])])
  ]
)
"""
    BUILD.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8")
    return path


# --------------------------------------------------------------------------- 构建
def run(cmd: list[str], title: str) -> None:
    print(f"\n=== {title} ===")
    print("  " + " ".join(cmd))
    started = time.monotonic()
    result = subprocess.run(cmd, cwd=str(ROOT))
    if result.returncode != 0:
        raise SystemExit(f"[失败] {title}（exit={result.returncode}）")
    print(f"  用时 {time.monotonic() - started:.1f}s")


def pyinstaller_args(
    name: str, *, onefile: bool, extra: list[str] | None = None, lean: bool = False
) -> list[str]:
    icon = ensure_icon()
    version_file = ensure_version_info()
    args = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean",
        "--windowed",
        "--onefile" if onefile else "--onedir",
        "--name", name,
        "--icon", str(icon),
        "--version-file", str(version_file),
        "--distpath", str(RELEASE),
        "--workpath", str(PYI_WORK / name),
        "--specpath", str(SPEC_DIR),
        "--paths", str(ROOT),
        "--exclude-module", "tkinter",
        "--exclude-module", "unittest",
        "--exclude-module", "pydoc",
    ]
    if lean:
        # 安装程序只需要 Qt Widgets，把音频/科学计算相关的东西全排除，能省约 30MB
        args += [
            "--exclude-module", "soundcard",
            "--exclude-module", "numpy",
            "--exclude-module", "lameenc",
            "--exclude-module", "PySide6.QtMultimedia",
            "--exclude-module", "PySide6.QtPdf",
        ]
    else:
        args += ["--collect-submodules", "soundcard", "--hidden-import", "lameenc"]
    if extra:
        args.extend(extra)
    return args


def build_app() -> Path:
    target = RELEASE / APP_NAME
    if target.exists():
        shutil.rmtree(target, ignore_errors=True)
    run(pyinstaller_args(APP_NAME, onefile=False, extra=[str(ROOT / "main.py")]), "构建目录版")
    return target


def build_portable() -> Path:
    name = f"{APP_NAME}-Portable-{VERSION}"
    exe = RELEASE / f"{name}.exe"
    exe.unlink(missing_ok=True)
    run(pyinstaller_args(name, onefile=True, extra=[str(ROOT / "main.py")]), "构建单文件便携版")
    return exe


SETUP_NOTE = """QuickAudioCuter 安装说明
=========================

1. 解压本压缩包到任意位置（不要在压缩包里直接双击运行）。
2. 双击 QuickAudioCuter_Setup_1.0.0.exe 打开安装向导：
   · 选择安装位置（默认 %LOCALAPPDATA%\\Programs\\QuickAudioCuter）
   · 可选：创建桌面快捷方式、开机自动启动、安装完成后立即启动
   · 装到当前用户目录，不需要管理员权限
3. 安装完成后，托盘会出现图标；按 Ctrl+Alt+S 开始/结束录音。

卸载：开始菜单里的“卸载 QuickAudioCuter”，或 Windows 设置 → 应用 → 已安装的应用。

静默安装（可选）：
   QuickAudioCuter_Setup_1.0.0.exe --silent --dir "D:\\Apps\\QuickAudioCuter" [--no-desktop] [--no-autostart]

说明：
· 程序本体是未签名的个人工具，部分杀毒软件可能对“大体积自解压 exe”敏感。
  本安装包是文件夹形式（exe + payload 目录），比单文件自解压版更容易通过扫描。
· “payload” 目录是待安装的程序文件，安装完成后可以删除整个安装包目录。
"""


def build_installer() -> list[Path]:
    """安装程序用 onedir 形态（exe + payload 目录），最后打包成 zip 分发。

    不用单文件自解压 exe：160MB+ 的自解压包很容易被卡巴斯基等杀软直接隔离。
    """
    payload = RELEASE / APP_NAME
    if not (payload / f"{APP_NAME}.exe").exists():
        raise SystemExit("缺少目录版产物，请先执行：python tools/build_release.py app")

    name = f"{APP_NAME}_Setup_{VERSION}"
    stage = RELEASE / name
    if stage.exists():
        shutil.rmtree(stage, ignore_errors=True)

    run(pyinstaller_args(name, onefile=False, lean=True,
                         extra=[str(ROOT / "installer" / "installer_main.py")]),
        "构建安装程序主程序")

    stage.mkdir(parents=True, exist_ok=True)
    shutil.copytree(payload, stage / "payload")
    (stage / "安装说明.txt").write_text(SETUP_NOTE.replace("1.0.0", VERSION), encoding="utf-8-sig")

    zip_path = RELEASE / f"{name}.zip"
    zip_path.unlink(missing_ok=True)
    shutil.make_archive(str(RELEASE / name), "zip", root_dir=str(RELEASE), base_dir=name)
    return [stage, zip_path]


def zip_portable() -> Path:
    source = RELEASE / APP_NAME
    archive = RELEASE / f"{APP_NAME}-{VERSION}-portable"
    for suffix in (".zip",):
        Path(str(archive) + suffix).unlink(missing_ok=True)
    shutil.make_archive(str(archive), "zip", root_dir=str(RELEASE), base_dir=APP_NAME)
    return Path(str(archive) + ".zip")


def human_size(path: Path) -> str:
    if path.is_file():
        size = path.stat().st_size
    else:
        size = sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    value = float(size)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1024 or unit == "GB":
            return f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.1f} GB"


def main(argv: list[str]) -> int:
    tasks = [a for a in argv[1:] if not a.startswith("-")] or ["all"]
    RELEASE.mkdir(parents=True, exist_ok=True)
    SPEC_DIR.mkdir(parents=True, exist_ok=True)

    built: list[Path] = []
    want_all = "all" in tasks

    if want_all or "app" in tasks:
        built.append(build_app())
    if want_all or "zip" in tasks:
        if not (RELEASE / APP_NAME).exists():
            built.append(build_app())
        built.append(zip_portable())
    if want_all or "portable" in tasks:
        built.append(build_portable())
    if want_all or "installer" in tasks:
        built.extend(build_installer())

    print("\n=== 产物 ===")
    for path in built:
        print(f"  {path}  ({human_size(path)})")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
