import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

import webview

from db.db import (
    _detect_uv_path,
    delete_all_task as _delete_all_task,
    delete_task as _delete_task,
    detect_platform,
    find_binary,
    get_all_task,
    init_db,
    refresh_windows_path,
    select_task as _select_task,
    worker_listener,
)
from db.setting import (
    get_setting,
    reset_setting,
    set_setting_value,
    update_env_info,
    update_setting as update_full_setting,
)
from ffmpeg_service.extract_audio import extract_audio as _extract_audio
from ffmpeg_service.extract_video import extract_video as _extract_video
from ffmpeg_service.zap_videos import zap_video as _zap_video
from ytdlp_service.video_download_service import download_video as _download_video
from platform_utils import install_global_commands, subprocess_kwargs, uninstall_global_commands


ROOT_DIR = Path(__file__).resolve().parent
UI_INDEX = ROOT_DIR / "ui" / "index.html"

IS_WINDOWS = sys.platform.startswith("win")
IS_MAC = sys.platform == "darwin"

VIDEO_FILE_TYPES = (
    "视频文件 (*.mp4;*.mkv;*.webm;*.mov;*.avi;*.flv;*.m4v;*.ts)",
    "所有文件 (*.*)",
)

FILE_TYPES = {
    "video": VIDEO_FILE_TYPES,
    "cookies": ("Cookies 文件 (*.txt;*.json)", "所有文件 (*.*)"),
    "executable": ("所有文件 (*.*)",),
}

DIR_SETTING_KEYS = {
    "download_path",
    "zap_path",
    "extract_video_path",
    "extract_audio_path",
}
FILE_SETTING_KEYS = {"ffmpeg_path", "cookies_path", "uv_path"}
TEXT_SETTING_KEYS = {"proxy_url", "username", "password"}

# 下载清晰度 / 浏览器 / 压缩质量 / 压缩速度的可选项
RESOLUTION_OPTIONS = {"360p", "720p", "1080p", "1440p", "2160p"}
BROWSER_OPTIONS = {"chrome", "safari", "firefox", "edge", "brave", "chromium", "opera", "vivaldi"}
CRF_OPTIONS = {18, 23, 28}
PRESET_OPTIONS = {
    "ultrafast",
    "superfast",
    "veryfast",
    "faster",
    "fast",
    "medium",
    "slow",
    "slower",
    "veryslow",
}
DEFAULT_DOWNLOAD_RESOLUTION = "1080p"
DEFAULT_DOWNLOAD_BROWSER = "chrome"
DEFAULT_ZAP_CRF = 28
DEFAULT_ZAP_PRESET = "medium"

# 依赖缺失时给前端的统一提示（用户自行安装，程序不自动安装）
DEPENDENCY_HINTS = {
    "ffmpeg": "未安装 FFmpeg，请在设置 → 高级设置中指定 ffmpeg 可执行文件路径，或将其加入系统 PATH",
    "yt_dlp": "未安装 yt-dlp，请执行 pip install yt-dlp 或将其加入系统 PATH",
    "deno": "未安装 deno，请安装后将其加入系统 PATH（YouTube 等站点的 JS 挑战需要）",
    "uv": "未安装 uv，无法更新 yt-dlp，请先安装 uv：https://docs.astral.sh/uv/",
}


class Api:
    def __init__(self):
        self.window = None

    @staticmethod
    def _default_dialog_directory():
        # Windows 下 pywebview 在未指定目录时会用 HOMEPATH（缺盘符），这里统一给用户主目录
        try:
            home = Path.home()
            return str(home) if home.is_dir() else ""
        except Exception:
            return ""

    def choose_file(self, kind="video"):
        if self.window is None:
            return ""
        result = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=self._default_dialog_directory(),
            allow_multiple=False,
            file_types=FILE_TYPES.get(kind, VIDEO_FILE_TYPES),
        )
        return result[0] if result else ""

    def choose_files(self, kind="video"):
        if self.window is None:
            return []
        result = self.window.create_file_dialog(
            webview.FileDialog.OPEN,
            directory=self._default_dialog_directory(),
            allow_multiple=True,
            file_types=FILE_TYPES.get(kind, VIDEO_FILE_TYPES),
        )
        return list(result) if result else []

    def choose_directory(self):
        if self.window is None:
            return ""
        result = self.window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=self._default_dialog_directory(),
            allow_multiple=False,
        )
        return result[0] if result else ""

    def select_folder(self, current=""):
        if self.window is None:
            return ""
        directory = str(current or "").strip()
        if directory:
            path = Path(directory).expanduser()
            directory = str(path) if path.is_dir() else ""
        else:
            directory = self._default_dialog_directory()
        result = self.window.create_file_dialog(
            webview.FileDialog.FOLDER,
            directory=directory,
            allow_multiple=False,
        )
        return result[0] if result else ""

    def open_folder(self, path):
        raw = str(path or "").strip()
        if not raw:
            return {"ok": False, "msg": "路径为空"}
        target = Path(raw).expanduser()
        if not target.exists():
            return {"ok": False, "msg": "路径不存在"}
        folder = target if target.is_dir() else target.parent
        try:
            if IS_MAC:
                subprocess.run(["open", str(folder)], check=False, **subprocess_kwargs(text=False))
            elif IS_WINDOWS:
                # Windows 下用系统默认方式打开文件夹，explorer 作为兜底
                try:
                    os.startfile(str(folder))
                except OSError:
                    subprocess.run(["explorer", str(folder)], check=False)
            else:
                subprocess.run(["xdg-open", str(folder)], check=False, **subprocess_kwargs(text=False))
        except OSError as e:
            return {"ok": False, "msg": f"无法打开文件夹：{e}"}
        return {"ok": True}

    def reveal_path(self, path):
        path = str(path or "").strip()
        if not path:
            return {"ok": False, "message": "没有可打开的路径"}

        if path.startswith(("http://", "https://")):
            setting = get_setting() or {}
            target_text = setting.get("download_path") or str(ROOT_DIR / "videos")
            target = Path(target_text).expanduser()
            try:
                target.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                return {"ok": False, "message": f"无法打开文件夹：{e}"}
            return self._open_path(target, reveal=False)

        target = Path(path).expanduser()
        if not target.exists():
            if target.parent.exists() and target.parent.is_dir():
                return self._open_path(target.parent, reveal=False)
            return {"ok": False, "message": f"路径不存在：{path}"}
        return self._open_path(target, reveal=target.is_file())

    @staticmethod
    def _open_path(target: Path, reveal: bool):
        try:
            if IS_MAC:
                cmd = ["open", "-R", str(target)] if reveal else ["open", str(target)]
                subprocess.Popen(cmd)
            elif IS_WINDOWS:
                if reveal:
                    subprocess.Popen(f'explorer /select,"{target}"')
                else:
                    os.startfile(str(target))
            else:
                open_target = target.parent if reveal else target
                subprocess.Popen(["xdg-open", str(open_target)])
        except OSError as e:
            return {"ok": False, "message": f"无法打开文件夹：{e}"}
        return {"ok": True}

    def get_settings(self):
        return get_setting() or {}

    def get_platform(self):
        return {"ok": True, "platform": sys.platform, "is_mac": IS_MAC, "is_windows": IS_WINDOWS}

    def install_global_commands(self):
        """把 vtools / vtools_cli 两个命令加到全局环境（生成启动脚本 + 写入 PATH）"""
        return install_global_commands()

    def uninstall_global_commands(self):
        """卸载全局的 vtools / vtools_cli（删除启动脚本 + 清理 PATH）"""
        return uninstall_global_commands()

    def get_global_commands_status(self):
        """查看 vtools / vtools_cli 是否已经安装到全局环境"""
        from platform_utils import _global_bin_dir

        bin_dir = _global_bin_dir()
        names = ("vtools.cmd", "vtools_cli.cmd") if IS_WINDOWS else ("vtools", "vtools_cli")
        installed = [n for n in names if (bin_dir / n).is_file()]
        return {
            "ok": True,
            "installed": len(installed) == len(names),
            "bin_dir": str(bin_dir),
            "commands": installed,
        }

    @staticmethod
    def _is_truthy(value):
        if isinstance(value, bool):
            return value
        if isinstance(value, (int, float)):
            return value != 0
        return str(value or "").strip().lower() in ("1", "true", "yes", "on")

    def update_setting(self, key, value):
        key = str(key or "").strip()

        if key in DIR_SETTING_KEYS:
            raw = str(value or "").strip()
            if not raw:
                return {"ok": False, "msg": "目录不能为空"}
            path = Path(raw).expanduser()
            if not path.exists() or not path.is_dir():
                return {"ok": False, "msg": "目录不存在"}
            normalized = str(path.resolve())
        elif key in FILE_SETTING_KEYS:
            raw = str(value or "").strip()
            if raw:
                path = Path(raw).expanduser()
                if not path.exists():
                    return {"ok": False, "msg": "文件不存在"}
                normalized = str(path)
            else:
                normalized = ""
        elif key == "timeout":
            raw = str(value if value is not None else "").strip()
            try:
                normalized = int(raw)
            except (TypeError, ValueError):
                return {"ok": False, "msg": "超时时间必须是整数秒数"}
            if normalized < 5:
                return {"ok": False, "msg": "超时时间不能小于 5 秒"}
        elif key in TEXT_SETTING_KEYS:
            normalized = "" if value is None else str(value)
            if key in ("proxy_url", "username"):
                normalized = normalized.strip()
        elif key == "auto_open_output":
            normalized = 1 if self._is_truthy(value) else 0
        elif key == "download_resolution":
            normalized = str(value or "").strip().lower()
            if normalized not in RESOLUTION_OPTIONS:
                return {"ok": False, "msg": "不支持的清晰度"}
        elif key == "download_browser":
            normalized = str(value or "").strip().lower()
            if normalized not in BROWSER_OPTIONS:
                return {"ok": False, "msg": "不支持的浏览器"}
            if normalized == "safari" and not IS_MAC:
                return {"ok": False, "msg": "Safari 仅在 macOS 上可用"}
        elif key == "zap_crf":
            try:
                normalized = int(value)
            except (TypeError, ValueError):
                return {"ok": False, "msg": "压缩质量必须是整数"}
            if normalized not in CRF_OPTIONS:
                return {"ok": False, "msg": "压缩质量可选 18 / 23 / 28"}
        elif key == "zap_preset":
            normalized = str(value or "").strip().lower()
            if normalized not in PRESET_OPTIONS:
                return {"ok": False, "msg": "不支持的压缩速度"}
        else:
            return {"ok": False, "msg": "不支持的设置项"}

        try:
            updated = set_setting_value(key, normalized)
        except Exception:
            return {"ok": False, "msg": "保存失败"}
        if not updated:
            return {"ok": False, "msg": "保存失败"}
        return {"ok": True, "key": key, "value": normalized, "setting": get_setting()}

    @staticmethod
    def _run_version_command(cmd):
        try:
            res = subprocess.run(cmd, timeout=5, **subprocess_kwargs())
        except (OSError, subprocess.SubprocessError):
            return None
        if res.returncode != 0:
            return None
        lines = [line.strip() for line in (res.stdout or "").splitlines() if line.strip()]
        return lines[0] if lines else ""

    # ---------- 依赖版本对比与更新 ----------

    @staticmethod
    def _version_key(version):
        """把版本号转成可比较的数字元组，如 v2.9.0 / 8.1.2_1"""
        text = str(version or "").strip().lstrip("vV").split("_")[0]
        parts = re.findall(r"\d+", text)
        return tuple(int(p) for p in parts)

    @classmethod
    def _is_newer(cls, latest, current):
        """latest 是否比 current 新"""
        kl = cls._version_key(latest)
        kc = cls._version_key(current)
        if not kl or not kc:
            return False
        size = max(len(kl), len(kc))
        kl = kl + (0,) * (size - len(kl))
        kc = kc + (0,) * (size - len(kc))
        return kl > kc

    @staticmethod
    def _read_ytdlp_version():
        """在子进程里读取 yt-dlp 模块版本（升级后也能读到最新值）"""
        try:
            res = subprocess.run(
                [sys.executable, "-c", "import yt_dlp.version as v; print(v.__version__)"],
                timeout=15,
                **subprocess_kwargs(),
            )
            if res.returncode == 0 and res.stdout.strip():
                return res.stdout.strip().splitlines()[0].strip()
        except (OSError, subprocess.SubprocessError):
            pass
        try:
            from yt_dlp.version import __version__
            return str(__version__)
        except Exception:
            return ""

    @staticmethod
    def _http_get_text(url, timeout=15):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "my-videos-tool"})
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace").strip()
        except Exception:
            return ""

    def _brew_latest_version(self, formula):
        brew = shutil.which("brew")
        if not brew:
            return "", "未找到 Homebrew，无法检查或更新"
        try:
            res = subprocess.run(
                [brew, "info", "--json=v2", formula],
                timeout=60,
                **subprocess_kwargs(),
            )
        except (OSError, subprocess.SubprocessError):
            return "", "获取最新版本失败，请检查网络"
        if res.returncode != 0:
            return "", "获取最新版本失败"
        try:
            data = json.loads(res.stdout)
            formulae = data.get("formulae") or []
            if not formulae:
                return "", "获取最新版本失败"
            return str(formulae[0].get("versions", {}).get("stable") or ""), ""
        except (ValueError, TypeError, IndexError):
            return "", "获取最新版本失败"

    def _latest_ytdlp_version(self):
        text = self._http_get_text("https://pypi.org/pypi/yt-dlp/json")
        if not text:
            return "", "获取最新版本失败，请检查网络"
        try:
            return str(json.loads(text)["info"]["version"]), ""
        except (ValueError, KeyError, TypeError):
            return "", "获取最新版本失败"

    def _latest_deno_version(self):
        text = self._http_get_text("https://dl.deno.land/release-latest.txt")
        if not text:
            return "", "获取最新版本失败，请检查网络"
        return text.strip().lstrip("vV"), ""

    @staticmethod
    def _is_brew_path(path):
        if not path:
            return False
        try:
            return "/Cellar/" in str(Path(path).expanduser().resolve())
        except OSError:
            return False

    def _uv_binary(self):
        """uv 可执行文件：优先用设置里的 uv_path，没有再查 PATH / 常见目录"""
        setting = get_setting() or {}
        stored = str(setting.get("uv_path") or "").strip()
        if stored and Path(stored).expanduser().is_file():
            return str(Path(stored).expanduser())
        return find_binary("uv") or ""

    @staticmethod
    def _ytdlp_cli_path():
        """当前 Python 环境里的 yt-dlp 可执行文件（Windows 为 Scripts\\yt-dlp.exe）"""
        scripts_dir = Path(sys.executable).parent
        candidates = [scripts_dir / "yt-dlp.exe", scripts_dir / "yt-dlp"] if IS_WINDOWS else [scripts_dir / "yt-dlp"]
        for candidate in candidates:
            if candidate.is_file():
                return str(candidate)
        return ""

    def _latest_ffmpeg_version(self):
        """macOS 用 Homebrew 查版本，其他平台从 ffmpeg.org 发布列表取最新正式版"""
        if not IS_WINDOWS and shutil.which("brew"):
            version, error = self._brew_latest_version("ffmpeg")
            if version:
                return version, ""
        html = self._http_get_text("https://ffmpeg.org/releases/")
        if not html:
            return "", "获取最新版本失败，请检查网络"
        versions = re.findall(r"ffmpeg-(\d+\.\d+(?:\.\d+)?)\.tar\.(?:xz|gz|bz2)", html)
        if not versions:
            return "", "获取最新版本失败"
        return max(set(versions), key=self._version_key), ""

    @staticmethod
    def _windows_package_manager(path):
        """Windows 下根据安装路径判断由哪个包管理器管理"""
        low = str(path or "").lower()
        if "\\scoop\\" in low and shutil.which("scoop"):
            return "scoop"
        if "\\chocolatey\\" in low and shutil.which("choco"):
            return "choco"
        if "\\winget\\" in low and shutil.which("winget"):
            return "winget"
        return None

    def _windows_upgrade_commands(self, key, path):
        manager = self._windows_package_manager(path)
        if key == "ffmpeg":
            if manager == "scoop":
                return [([shutil.which("scoop"), "update", "ffmpeg"], None)], ""
            if manager == "choco":
                return [([shutil.which("choco"), "upgrade", "ffmpeg", "-y"], None)], ""
            if manager == "winget":
                return [([shutil.which("winget"), "upgrade", "--id", "Gyan.FFmpeg", "-e",
                         "--accept-source-agreements", "--accept-package-agreements"], None)], ""
            return None, "FFmpeg 不是通过 scoop / chocolatey / winget 安装的，无法自动更新，请手动更新"
        if key == "deno":
            if manager == "scoop":
                return [([shutil.which("scoop"), "update", "deno"], None)], ""
            if manager == "choco":
                return [([shutil.which("choco"), "upgrade", "deno", "-y"], None)], ""
            if manager == "winget":
                return [([shutil.which("winget"), "upgrade", "--id", "DenoLand.Deno", "-e",
                         "--accept-source-agreements", "--accept-package-agreements"], None)], ""
            return [([path or "deno", "upgrade"], None)], ""
        return None, "不支持的依赖项"

    def _upgrade_commands(self, key, info):
        """返回 ([(cmd, cwd), ...], error_message)"""
        path = str(info.get("path") or "")
        if IS_WINDOWS:
            commands, error = self._windows_upgrade_commands(key, path)
            if commands is not None or key != "yt_dlp":
                return commands, error
        brew = shutil.which("brew")
        if key == "ffmpeg":
            if brew and self._is_brew_path(path):
                return [([brew, "upgrade", "ffmpeg"], None)], ""
            if not IS_WINDOWS:
                return None, "FFmpeg 不是通过 Homebrew 安装的，无法自动更新，请手动更新"
        if key == "deno":
            if brew and self._is_brew_path(path):
                return [([brew, "upgrade", "deno"], None)], ""
            return [([path or "deno", "upgrade"], None)], ""
        if key == "yt_dlp":
            uv = self._uv_binary()
            if not uv:
                return None, "未安装 uv，无法更新 yt-dlp。请先安装 uv：https://docs.astral.sh/uv/"
            return [
                ([uv, "lock", "--upgrade-package", "yt-dlp"], str(ROOT_DIR)),
                ([uv, "sync"], str(ROOT_DIR)),
            ], ""
        return None, "不支持的依赖项"

    @staticmethod
    def _run_upgrade_command(cmd, timeout=900, cwd=None):
        env = dict(os.environ)
        env.setdefault("HOMEBREW_NO_AUTO_UPDATE", "1")
        env.setdefault("HOMEBREW_NO_INSTALL_CLEANUP", "1")
        try:
            res = subprocess.run(
                cmd,
                timeout=timeout,
                cwd=cwd,
                env=env,
                **subprocess_kwargs(),
            )
        except subprocess.TimeoutExpired:
            return False, "更新超时"
        except OSError as e:
            return False, str(e)
        if res.returncode != 0:
            lines = (res.stderr or res.stdout or "").strip().splitlines()
            return False, (lines[-1] if lines else "更新失败")
        return True, ""

    def update_dependency(self, tool):
        key = str(tool or "").strip()
        labels = {"ffmpeg": "FFmpeg", "yt_dlp": "yt-dlp", "deno": "deno"}
        if key not in labels:
            return {"ok": False, "message": "不支持的依赖项"}
        label = labels[key]

        env_res = self.check_env()
        env = (env_res or {}).get("env") or {}
        info = env.get(key) or {}
        if not info.get("ok"):
            return {"ok": False, "message": f"{label} 未安装或无法使用，无法更新"}
        current = str(info.get("version") or "")

        if key == "ffmpeg":
            latest, error = self._latest_ffmpeg_version()
        elif key == "deno":
            latest, error = self._latest_deno_version()
        else:
            latest, error = self._latest_ytdlp_version()
        if not latest:
            return {"ok": False, "message": error or f"无法获取 {label} 最新版本信息"}

        if not self._is_newer(latest, current):
            return {
                "ok": True,
                "up_to_date": True,
                "current": current,
                "latest": latest,
                "message": f"{label} 已是最新版本（{current}）",
            }

        commands, error = self._upgrade_commands(key, info)
        if commands is None:
            return {"ok": False, "message": error}
        for cmd, cwd in commands:
            ok, detail = self._run_upgrade_command(cmd, cwd=cwd)
            if not ok:
                return {"ok": False, "message": f"{label} 更新失败：{detail}"}

        # 更新完成后重新检测，刷新数据库并返回给前端
        refreshed = self.check_env()
        new_env = (refreshed or {}).get("env") or {}
        new_version = str((new_env.get(key) or {}).get("version") or "") or latest
        message = f"{label} 已更新：{current} → {new_version}"
        if key == "yt_dlp":
            message += "（重启应用后生效）"
        return {
            "ok": True,
            "up_to_date": False,
            "current": new_version,
            "latest": latest,
            "message": message,
            "env": new_env,
            "setting": (refreshed or {}).get("setting"),
        }

    def check_env(self):
        setting = get_setting() or {}
        stored_ffmpeg = str(setting.get("ffmpeg_path") or "").strip()
        candidates = []
        if stored_ffmpeg:
            candidates.append(stored_ffmpeg)
        which_ffmpeg = find_binary("ffmpeg")
        if which_ffmpeg and which_ffmpeg not in candidates:
            candidates.append(which_ffmpeg)

        ffmpeg_info = None
        last_detail = "未安装或无法使用：请在高级设置中指定 ffmpeg 可执行文件，或将其加入系统 PATH"
        for candidate in candidates:
            path = Path(candidate).expanduser()
            if not path.is_file():
                last_detail = f"未安装或无法使用：路径不存在 {candidate}"
                continue
            output = self._run_version_command([str(path), "-version"])
            if output is None:
                last_detail = f"未安装或无法使用：无法运行 {candidate}"
                continue
            match = re.search(r"ffmpeg version\s+(\S+)", output)
            version = match.group(1) if match else "已安装"
            ffmpeg_info = {
                "ok": True,
                "path": str(path),
                "version": version,
                "detail": output,
            }
            break
        if ffmpeg_info is None:
            ffmpeg_info = {
                "ok": False,
                "path": stored_ffmpeg,
                "version": "",
                "detail": last_detail,
            }

        if os.name == "nt":
            refresh_windows_path()

        env = {"ffmpeg": ffmpeg_info}
        for key, tool in (("yt_dlp", "yt-dlp"), ("deno", "deno")):
            if key == "yt_dlp":
                # yt-dlp 以当前 Python 环境实际加载的模块版本为准，避免 PATH 指向其它安装
                module_version = self._read_ytdlp_version()
                if module_version:
                    cli_path = Path(sys.executable).parent / "yt-dlp"
                    env["yt_dlp"] = {
                        "ok": True,
                        "path": self._ytdlp_cli_path() or (find_binary("yt-dlp") or ""),
                        "version": module_version,
                        "detail": f"yt-dlp {module_version}",
                    }
                    continue
            path = find_binary(tool)
            if not path:
                env[key] = {
                    "ok": False,
                    "path": "",
                    "version": "",
                    "detail": "未安装或无法使用：请安装后将其加入系统 PATH",
                }
                continue
            output = self._run_version_command([path, "--version"])
            if output is None:
                env[key] = {
                    "ok": False,
                    "path": path,
                    "version": "",
                    "detail": f"未安装或无法使用：无法运行 {path}",
                }
                continue
            if key == "yt_dlp":
                version = output.split()[0] if output.strip() else "已安装"
            else:
                match = re.match(r"deno\s+(\S+)", output)
                version = match.group(1) if match else (output or "已安装")
            env[key] = {
                "ok": True,
                "path": path,
                "version": version,
                "detail": output,
            }

        # uv：用于更新 yt-dlp（uv lock --upgrade-package yt-dlp && uv sync）
        stored_uv = str(setting.get("uv_path") or "").strip()
        uv_path = stored_uv if stored_uv and Path(stored_uv).expanduser().is_file() else _detect_uv_path()
        if uv_path:
            uv_output = self._run_version_command([uv_path, "--version"])
            if uv_output is None:
                env["uv"] = {
                    "ok": False,
                    "path": uv_path,
                    "version": "",
                    "detail": f"未安装或无法使用：无法运行 {uv_path}",
                }
            else:
                uv_match = re.search(r"(\d+\.\d+(?:\.\d+)?)", uv_output)
                env["uv"] = {
                    "ok": True,
                    "path": uv_path,
                    "version": uv_match.group(1) if uv_match else uv_output,
                    "detail": uv_output,
                }
        else:
            env["uv"] = {
                "ok": False,
                "path": "",
                "version": "",
                "detail": "未安装或无法使用：请安装 uv 并加入系统 PATH（用于更新 yt-dlp）",
            }

        update_env_info(
            ffmpeg_path=env["ffmpeg"]["path"] if env["ffmpeg"]["ok"] else stored_ffmpeg,
            yt_dlp_version=env["yt_dlp"]["version"] if env["yt_dlp"]["ok"] else "",
            deno_version=env["deno"]["version"] if env["deno"]["ok"] else "",
            uv_path=env["uv"]["path"] if env["uv"]["ok"] else "",
        )
        missing = {
            "download": [],
            "zap": [],
            "extract_video": [],
            "extract_audio": [],
        }
        if not env["ffmpeg"]["ok"]:
            missing["download"].append("ffmpeg")  # bestvideo+bestaudio 合并需要 ffmpeg
            missing["zap"].append("ffmpeg")
            missing["extract_video"].append("ffmpeg")
            missing["extract_audio"].append("ffmpeg")
        if not env["yt_dlp"]["ok"]:
            missing["download"].append("yt_dlp")
        if not env["deno"]["ok"]:
            missing["download"].append("deno")
        return {
            "ok": True,
            "env": env,
            "setting": get_setting(),
            "missing": missing,
            "hints": DEPENDENCY_HINTS,
            "platform": detect_platform(),
            "is_windows": IS_WINDOWS,
        }

    def save_settings(self, data):
        if not isinstance(data, dict):
            return {"ok": False, "message": "设置数据格式错误"}

        timeout_text = str(data.get("timeout", "")).strip()
        if not timeout_text.isdigit() or int(timeout_text) < 5:
            return {"ok": False, "message": "超时时间不能小于 5 秒"}
        timeout = int(timeout_text)

        fields = {}
        for key in (
            "ffmpeg_path",
            "download_path",
            "zap_path",
            "extract_video_path",
            "extract_audio_path",
            "cookies_path",
            "proxy_url",
            "username",
            "password",
        ):
            fields[key] = str(data.get(key, "") or "").strip()
        fields["auto_open_output"] = 1 if self._is_truthy(data.get("auto_open_output", 0)) else 0

        resolution = str(data.get("download_resolution") or DEFAULT_DOWNLOAD_RESOLUTION).strip().lower()
        fields["download_resolution"] = resolution if resolution in RESOLUTION_OPTIONS else DEFAULT_DOWNLOAD_RESOLUTION
        browser = str(data.get("download_browser") or DEFAULT_DOWNLOAD_BROWSER).strip().lower()
        if browser == "safari" and not IS_MAC:
            browser = DEFAULT_DOWNLOAD_BROWSER
        fields["download_browser"] = browser if browser in BROWSER_OPTIONS else DEFAULT_DOWNLOAD_BROWSER
        try:
            crf = int(data.get("zap_crf", DEFAULT_ZAP_CRF))
        except (TypeError, ValueError):
            crf = DEFAULT_ZAP_CRF
        fields["zap_crf"] = crf if crf in CRF_OPTIONS else DEFAULT_ZAP_CRF
        preset = str(data.get("zap_preset") or DEFAULT_ZAP_PRESET).strip().lower()
        fields["zap_preset"] = preset if preset in PRESET_OPTIONS else DEFAULT_ZAP_PRESET

        for key in ("download_path", "zap_path", "extract_video_path", "extract_audio_path"):
            raw_path = fields[key]
            if not raw_path:
                return {"ok": False, "message": "保存目录不能为空"}
            path = Path(raw_path).expanduser().resolve()
            try:
                path.mkdir(parents=True, exist_ok=True)
            except OSError as e:
                return {"ok": False, "message": f"无法创建目录：{raw_path}（{e}）"}
            fields[key] = str(path)

        for key in ("ffmpeg_path", "cookies_path"):
            if fields[key]:
                fields[key] = str(Path(fields[key]).expanduser())

        ok = update_full_setting(timeout=timeout, **fields)
        if not ok:
            return {"ok": False, "message": "设置保存失败"}
        return {"ok": True, "message": "设置已保存", "setting": get_setting()}

    def reset_settings(self):
        try:
            ok = reset_setting()
        except OSError as e:
            return {"ok": False, "message": f"还原失败：{e}"}
        if not ok:
            return {"ok": False, "message": "还原默认设置失败"}
        return {"ok": True, "message": "已还原默认设置", "setting": get_setting()}

    def get_tasks(self):
        rows = get_all_task()
        tasks = [dict(row) for row in rows]
        tasks.reverse()  # 最新任务在前
        return tasks

    @staticmethod
    def _parse_task_id(task_id):
        try:
            return int(task_id)
        except (TypeError, ValueError):
            return None

    def retry_task(self, task_id):
        tid = self._parse_task_id(task_id)
        if tid is None:
            return {"ok": False, "message": "任务不存在"}
        task = _select_task(tid)
        if task is None:
            return {"ok": False, "message": "任务不存在"}
        if task["task_status"] in ("pending", "running"):
            return {"ok": False, "message": "任务正在进行中"}

        task_type = task["task_type"]
        if task_type == 1:
            source = task["download_path"]
            if not source:
                return {"ok": False, "message": "任务缺少原始链接"}
            return self.download([source])

        handlers = {
            2: (self.zap, task["zap_path"]),
            3: (self.extract_video, task["extract_video_path"]),
            4: (self.extract_audio, task["extract_audio_path"]),
        }
        if task_type not in handlers:
            return {"ok": False, "message": "未知的任务类型"}
        func, source = handlers[task_type]
        if not source:
            return {"ok": False, "message": "任务缺少源文件路径"}
        return func([source])

    def delete_task(self, task_id):
        tid = self._parse_task_id(task_id)
        if tid is None:
            return {"ok": False, "message": "任务不存在"}
        if not _delete_task(tid):
            return {"ok": False, "message": "任务不存在"}
        return {"ok": True, "message": "已删除任务"}

    def clear_tasks(self):
        if not _delete_all_task():
            return {"ok": False, "message": "存在进行中或等待中的任务，无法清空"}
        return {"ok": True, "message": "已清空任务列表"}

    def open_output_dir(self, task_id):
        tid = self._parse_task_id(task_id)
        if tid is None:
            return {"ok": False, "message": "任务不存在"}
        task = _select_task(tid)
        if task is None:
            return {"ok": False, "message": "任务不存在"}

        setting = get_setting() or {}
        mapping = {
            1: ("download_path", "videos"),
            2: ("zap_path", "zip_videos"),
            3: ("extract_video_path", "extract_videos"),
            4: ("extract_audio_path", "extract_audios"),
        }
        entry = mapping.get(task["task_type"])
        if entry is None:
            return {"ok": False, "message": "未知的任务类型"}
        key, fallback = entry
        target = Path(setting.get(key) or (ROOT_DIR / fallback)).expanduser()
        try:
            target.mkdir(parents=True, exist_ok=True)
        except OSError as e:
            return {"ok": False, "message": f"无法打开目录：{e}"}
        if not target.is_dir():
            return {"ok": False, "message": "输出路径不是目录"}
        return self._open_path(target, reveal=False)

    def _maybe_auto_open_output(self, task_type, result):
        if not (result and result.get("ok")):
            return
        setting = get_setting() or {}
        if not self._is_truthy(setting.get("auto_open_output")):
            return
        mapping = {
            1: ("download_path", "videos"),
            2: ("zap_path", "zip_videos"),
            3: ("extract_video_path", "extract_videos"),
            4: ("extract_audio_path", "extract_audios"),
        }
        entry = mapping.get(task_type)
        if not entry:
            return
        key, fallback = entry
        target = Path(setting.get(key) or (ROOT_DIR / fallback)).expanduser()
        if target.is_dir():
            self._open_path(target, reveal=False)

    @staticmethod
    def _sanitize_download_options(options):
        options = options if isinstance(options, dict) else {}
        resolution = str(options.get("resolution") or "").strip().lower()
        browser = str(options.get("browser") or "").strip().lower()
        if browser == "safari" and not IS_MAC:
            browser = ""
        return {
            "resolution": resolution if resolution in RESOLUTION_OPTIONS else None,
            "browser": browser if browser in BROWSER_OPTIONS else None,
        }

    @staticmethod
    def _sanitize_zap_options(options):
        options = options if isinstance(options, dict) else {}
        crf = options.get("crf")
        try:
            crf = int(crf)
        except (TypeError, ValueError):
            crf = None
        if crf not in CRF_OPTIONS:
            crf = None
        preset = str(options.get("preset") or "").strip().lower()
        if preset not in PRESET_OPTIONS:
            preset = None
        return {"crf": crf, "preset": preset}

    def download(self, urls, options=None):
        result = self._download(urls, self._sanitize_download_options(options))
        self._maybe_auto_open_output(1, result)
        return result

    def _download(self, urls, options=None):
        options = options or {}
        if isinstance(urls, str):
            urls = [urls]
        urls = [str(url).strip() for url in (urls or []) if str(url).strip()]
        if not urls:
            return {"ok": False, "message": "请先添加至少一个视频链接", "results": []}

        try:
            import yt_dlp  # noqa: F401
        except ImportError:
            return {"ok": False, "message": DEPENDENCY_HINTS["yt_dlp"], "results": []}

        last_id = max((row["id"] for row in get_all_task()), default=0)
        ok = _download_video(
            urls,
            resolution=options.get("resolution"),
            browser=options.get("browser"),
        )
        new_tasks = [
            row
            for row in get_all_task()
            if row["id"] > last_id and row["task_type"] == 1
        ]
        new_tasks.sort(key=lambda row: row["id"])

        results = []
        for index, url in enumerate(urls):
            if index < len(new_tasks):
                url_ok = new_tasks[index]["task_status"] == "success"
            else:
                url_ok = ok
            results.append({"value": url, "ok": url_ok})

        success = sum(1 for item in results if item["ok"])
        failed = len(results) - success
        if failed == 0:
            message = f"下载完成，共 {len(results)} 个链接" if len(results) > 1 else "下载完成"
            return {"ok": True, "message": message, "results": results}
        return {
            "ok": False,
            "message": f"下载完成 {success} 个，失败 {failed} 个，详情见任务记录",
            "results": results,
        }

    def zap(self, video_paths, options=None):
        result = self._run_video_tasks(
            _zap_video, video_paths, "压缩完成", kwargs=self._sanitize_zap_options(options)
        )
        self._maybe_auto_open_output(2, result)
        return result

    def extract_video(self, video_paths):
        result = self._run_video_tasks(_extract_video, video_paths, "视频分离完成")
        self._maybe_auto_open_output(3, result)
        return result

    def extract_audio(self, video_paths):
        result = self._run_video_tasks(_extract_audio, video_paths, "音频分离完成")
        self._maybe_auto_open_output(4, result)
        return result

    @staticmethod
    def _run_video_tasks(func, video_paths, ok_text, kwargs=None):
        if isinstance(video_paths, (str, Path)):
            video_paths = [video_paths]
        paths = [str(path).strip() for path in (video_paths or []) if str(path).strip()]
        if not paths:
            return {"ok": False, "message": "请先添加要处理的视频文件", "results": []}

        if not Api._ffmpeg_available():
            results = [
                {"path": path, "ok": False, "message": DEPENDENCY_HINTS["ffmpeg"], "output": None}
                for path in paths
            ]
            return {
                "ok": False,
                "message": DEPENDENCY_HINTS["ffmpeg"],
                "results": results,
            }

        results = []
        for path in paths:
            res = Api._run_video_task(func, path, ok_text, kwargs)
            results.append(
                {
                    "path": path,
                    "ok": res["ok"],
                    "message": res["message"],
                    "output": res.get("output"),
                }
            )

        failed = [item for item in results if not item["ok"]]
        if not failed:
            if len(results) == 1:
                message = results[0]["message"]
            else:
                message = f"{ok_text} {len(results)} 个文件"
            return {"ok": True, "message": message, "results": results}

        success = len(results) - len(failed)
        return {
            "ok": False,
            "message": f"{ok_text} {success} 个，失败 {len(failed)} 个，详情见任务记录",
            "results": results,
        }

    @staticmethod
    def _ffmpeg_available():
        # 轻量检查：设置里的 ffmpeg 路径存在，或系统 PATH 里能找到
        setting = get_setting() or {}
        stored = str(setting.get("ffmpeg_path") or "").strip()
        if stored and Path(stored).expanduser().is_file():
            return True
        return bool(find_binary("ffmpeg"))

    @staticmethod
    def _run_video_task(func, video_path, ok_text, kwargs=None):
        video_path = (video_path or "").strip()
        if not video_path:
            return {"ok": False, "message": "请选择视频文件"}
        if not Api._ffmpeg_available():
            return {"ok": False, "message": DEPENDENCY_HINTS["ffmpeg"]}
        try:
            output = func(video_path, **(kwargs or {}))
        except FileNotFoundError as e:
            msg = str(e)
            if "ffmpeg" in msg.lower() or "no such file" in msg.lower():
                msg = DEPENDENCY_HINTS["ffmpeg"]
            return {"ok": False, "message": msg}
        except subprocess.CalledProcessError:
            return {"ok": False, "message": "FFmpeg 处理失败，错误详情见任务记录"}
        except Exception as e:
            return {"ok": False, "message": f"处理失败：{e}"}
        return {"ok": True, "message": f"{ok_text}：{Path(output).name}", "output": str(output)}


def main():
    init_db().join()
    worker_listener()

    api = Api()
    window = webview.create_window(
        "视频工具",
        url=str(UI_INDEX),
        js_api=api,
        width=1120,
        height=760,
        min_size=(900, 620),
        background_color="#F8F9FA",
        text_select=True,
    )
    api.window = window
    webview.start()


if __name__ == "__main__":
    main()
