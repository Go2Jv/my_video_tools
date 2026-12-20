import os
import subprocess
import sys
from pathlib import Path


# 跨平台子进程参数：Windows 下隐藏控制台窗口、统一 UTF-8 输出、避免 GBK 解码报错
def subprocess_kwargs(text: bool = True) -> dict:
    kwargs: dict = {
        "capture_output": True,
        "text": text,
    }
    if text:
        kwargs["encoding"] = "utf-8"
        kwargs["errors"] = "replace"
    if sys.platform.startswith("win"):
        # 防止每次调用 ffmpeg 等命令行工具时弹出黑色控制台窗口
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return kwargs


# ffmpeg 同目录下对应的 ffprobe 路径（Windows 带 .exe），找不到时回退为 'ffprobe'
def sibling_ffprobe(ffmpeg_path: str | None) -> str:
    if not ffmpeg_path:
        return "ffprobe"
    candidate = Path(ffmpeg_path).expanduser()
    name = "ffprobe.exe" if sys.platform.startswith("win") else "ffprobe"
    probe = candidate.with_name(name)
    return str(probe) if probe.is_file() else "ffprobe"


# 根据 t_setting 读取 ffmpeg 可执行文件，未配置时回退为 PATH 中的 'ffmpeg'
def get_ffmpeg_binary() -> str:
    try:
        from db.setting import get_setting

        ffmpeg_path = str((get_setting() or {}).get("ffmpeg_path") or "").strip()
        if ffmpeg_path and Path(ffmpeg_path).expanduser().is_file():
            return str(Path(ffmpeg_path).expanduser())
    except Exception:
        pass
    return "ffmpeg"


# 根据 ffmpeg 路径推导 ffprobe（同目录优先，否则回退 PATH）
def get_ffprobe_binary() -> str:
    return sibling_ffprobe(get_ffmpeg_binary())


# 去掉终端控制字符：ANSI 颜色转义（\x1b[..m 等 CSI 序列）、\r 进度覆盖行、其它 ESC 序列
# yt-dlp / ffmpeg 在终端（tty）下报错会夹带这些序列，直接显示在界面里就是乱码
_ANSI_RE = __import__("re").compile(r"\x1b\[[0-9;?]*[a-zA-Z]|\x1b\][^\x07]*(?:\x07|\x1b\\)|\x1b[()][0-9A-Za-z]|\x1b[=>]")
# 除 \t \n 之外的 C0 控制字符（含 \r），以及 DEL
_CTRL_RE = __import__("re").compile(r"[\x00-\x08\x0b-\x1f\x7f]")


def clean_error_text(text) -> str:
    """把子进程/第三方库的报错文本清洗成可直接展示的纯文本"""
    if text is None:
        return ""
    s = str(text)
    s = _ANSI_RE.sub("", s)
    # 终端里 \r 用于进度覆盖；在文本展示场景统一当作换行，避免覆盖丢失前半段内容
    s = s.replace("\r\n", "\n").replace("\r", "\n")
    s = _CTRL_RE.sub("", s)
    # 折叠 \r 进度产生的连续空行
    lines = [line.rstrip() for line in s.split("\n")]
    cleaned = []
    for line in lines:
        if line or (cleaned and cleaned[-1]):
            cleaned.append(line)
    return "\n".join(cleaned).strip()


# 清洗后截断过长的错误信息，避免一条错误占满任务列表
def clean_error_text_short(text, limit: int = 2000) -> str:
    cleaned = clean_error_text(text)
    if len(cleaned) > limit:
        cleaned = cleaned[:limit].rstrip() + "…"
    return cleaned


# ---------------------------------------------------------------------------
# 「添加到全局环境」：生成 vtools / vtools_cli 启动脚本并确保目录在 PATH 中
# ---------------------------------------------------------------------------

ROOT_DIR = Path(__file__).resolve().parent
MARKER = "# my_videos_tool global commands"


def _global_bin_dir() -> Path:
    """统一放到 ~/.local/bin（和 uv 等工具一致），由 PATH 逻辑负责把它加进全局路径"""
    return Path.home() / ".local" / "bin"


def _wrapper_content(command: str) -> str:
    """包装脚本内容：用运行本程序的那个 Python 解释器执行入口文件"""
    python_exe = sys.executable
    if sys.platform.startswith("win"):
        # Windows 用 .cmd 批处理；pythonw 不弹黑框（可视化界面用）
        if command == "vtools":
            py = python_exe
            pw = str(Path(python_exe).with_name("pythonw.exe"))
            if Path(pw).is_file():
                py = pw
        else:
            py = python_exe
        target = "main.py" if command == "vtools" else "cli/vtool.py"
        return (
            "@echo off\r\n"
            f"\"{py}\" \"{ROOT_DIR / target}\" %*\r\n"
        )
    target = "main.py" if command == "vtools" else "cli/vtool.py"
    return (
        "#!/bin/sh\n"
        f"exec \"{python_exe}\" \"{ROOT_DIR / target}\" \"$@\"\n"
    )


def _path_line(bin_dir: Path) -> str:
    return f'export PATH="{bin_dir}:$PATH"  {MARKER}'


def _shell_rc_files():
    """需要写入 PATH 的 shell 配置文件"""
    home = Path.home()
    if sys.platform.startswith("win"):
        return []
    shell = os.environ.get("SHELL", "")
    files = []
    if "zsh" in shell:
        files.append(home / ".zshrc")
    elif "bash" in shell:
        files.append(home / ".bash_profile")
        files.append(home / ".bashrc")
    else:
        files.append(home / ".profile")
    return files


def _ensure_posix_path(bin_dir: Path):
    """确保 shell 配置文件里有 bin_dir 的 PATH 行；返回改了的配置文件列表"""
    changed = []
    line = _path_line(bin_dir)
    for rc in _shell_rc_files():
        try:
            content = rc.read_text(encoding="utf-8") if rc.is_file() else ""
        except OSError:
            content = ""
        if MARKER in content and str(bin_dir) in content:
            continue
        try:
            rc.parent.mkdir(parents=True, exist_ok=True)
            if content and not content.endswith("\n"):
                content += "\n"
            rc.write_text(content + ("\n" if content else "") + line + "\n", encoding="utf-8")
            changed.append(str(rc))
        except OSError:
            continue
    # 当前进程的 PATH 也加上（虽然只对当前进程有效）
    env_path = os.environ.get("PATH", "")
    if str(bin_dir) not in env_path.split(os.pathsep):
        os.environ["PATH"] = str(bin_dir) + os.pathsep + env_path
    return changed


def _ensure_windows_path(bin_dir: Path):
    """把目录写入 Windows 用户 PATH（注册表 HKCU\\Environment\\Path），并广播环境变量变更"""
    import winreg

    changed = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
        ) as key:
            try:
                old_value, value_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                old_value, value_type = "", winreg.REG_EXPAND_SZ
            parts = [p for p in str(old_value).split(";") if p]
            if not any(Path(p).resolve() == bin_dir.resolve() for p in parts if p):
                parts.append(str(bin_dir))
                winreg.SetValueEx(key, "Path", 0, value_type or winreg.REG_EXPAND_SZ, ";".join(parts))
                changed.append("HKCU\\Environment\\Path")
    except OSError:
        pass

    # 广播 WM_SETTINGCHANGE，让之后新开的终端能读到新的 PATH
    try:
        import ctypes

        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 5000, ctypes.byref(result)
        )
    except Exception:
        pass
    return changed


def install_global_commands() -> dict:
    """在全局环境安装 vtools / vtools_cli 命令。
    返回 {"ok", "message", "bin_dir", "commands": [...], "path_changed": [...]}"""
    try:
        bin_dir = _global_bin_dir()
        bin_dir.mkdir(parents=True, exist_ok=True)

        created = []
        for name in ("vtools", "vtools_cli"):
            filename = f"{name}.cmd" if sys.platform.startswith("win") else name
            target = bin_dir / filename
            content = _wrapper_content(name)
            try:
                target.write_text(content, encoding="utf-8", newline="")
                if not sys.platform.startswith("win"):
                    target.chmod(target.stat().st_mode | 0o111)
                created.append(str(target))
            except OSError as e:
                return {"ok": False, "message": f"写入 {target} 失败：{e}", "bin_dir": str(bin_dir)}

        path_changed = []
        if sys.platform.startswith("win"):
            path_changed = _ensure_windows_path(bin_dir)
        else:
            path_changed = _ensure_posix_path(bin_dir)

        return {
            "ok": True,
            "message": "已添加到全局环境",
            "bin_dir": str(bin_dir),
            "commands": created,
            "path_changed": path_changed,
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"添加失败：{e}", "bin_dir": ""}


# 从 shell 配置文件里移除我们自己加的 PATH 行（只删带 MARKER 的行）
def _remove_posix_path(bin_dir: Path):
    changed = []
    for rc in _shell_rc_files():
        try:
            content = rc.read_text(encoding="utf-8") if rc.is_file() else None
        except OSError:
            content = None
        if content is None or MARKER not in content:
            continue
        lines = content.splitlines()
        kept = [line for line in lines if MARKER not in line]
        if len(kept) == len(lines):
            continue
        try:
            new_content = "\n".join(kept)
            if new_content and not new_content.endswith("\n"):
                new_content += "\n"
            rc.write_text(new_content, encoding="utf-8")
            changed.append(str(rc))
        except OSError:
            continue
    # 当前进程 PATH 里也尽量去掉
    env_path = os.environ.get("PATH", "")
    parts = [p for p in env_path.split(os.pathsep) if p]
    new_parts = [p for p in parts if p != str(bin_dir)]
    if new_parts != parts:
        os.environ["PATH"] = os.pathsep.join(new_parts)
    return changed


# 从 Windows 用户 PATH（注册表 HKCU\Environment\Path）里移除目录，并广播变更
def _remove_windows_path(bin_dir: Path):
    import winreg

    changed = []
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_READ | winreg.KEY_SET_VALUE
        ) as key:
            try:
                old_value, value_type = winreg.QueryValueEx(key, "Path")
            except FileNotFoundError:
                return []
            parts = [p for p in str(old_value).split(";") if p]

            def same(p):
                try:
                    return Path(p).resolve() == bin_dir.resolve()
                except OSError:
                    return p == str(bin_dir)

            kept = [p for p in parts if not same(p)]
            if len(kept) != len(parts):
                winreg.SetValueEx(key, "Path", 0, value_type or winreg.REG_EXPAND_SZ, ";".join(kept))
                changed.append("HKCU\\Environment\\Path")
    except OSError:
        pass

    try:
        import ctypes

        HWND_BROADCAST = 0xFFFF
        WM_SETTINGCHANGE = 0x001A
        SMTO_ABORTIFHUNG = 0x0002
        result = ctypes.c_ulong()
        ctypes.windll.user32.SendMessageTimeoutW(
            HWND_BROADCAST, WM_SETTINGCHANGE, 0, "Environment", SMTO_ABORTIFHUNG, 5000, ctypes.byref(result)
        )
    except Exception:
        pass
    return changed


def uninstall_global_commands() -> dict:
    """卸载 vtools / vtools_cli：删除启动脚本，并把 PATH 里我们加的那行/那项去掉。
    返回 {"ok", "message", "bin_dir", "removed": [...], "path_changed": [...]}"""
    try:
        bin_dir = _global_bin_dir()
        names = ("vtools.cmd", "vtools_cli.cmd") if sys.platform.startswith("win") else ("vtools", "vtools_cli")
        removed = []
        for filename in names:
            target = bin_dir / filename
            if target.exists():
                try:
                    target.unlink()
                    removed.append(str(target))
                except OSError as e:
                    return {"ok": False, "message": f"删除 {target} 失败：{e}", "bin_dir": str(bin_dir), "removed": removed}

        if sys.platform.startswith("win"):
            path_changed = _remove_windows_path(bin_dir)
        else:
            path_changed = _remove_posix_path(bin_dir)

        if not removed and not path_changed:
            return {"ok": True, "message": "没有可卸载的全局命令", "bin_dir": str(bin_dir), "removed": [], "path_changed": []}
        return {
            "ok": True,
            "message": "已卸载全局命令",
            "bin_dir": str(bin_dir),
            "removed": removed,
            "path_changed": path_changed,
        }
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "message": f"卸载失败：{e}", "bin_dir": "", "removed": [], "path_changed": []}
