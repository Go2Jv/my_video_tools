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
