#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
vtool.py - 命令行版视频工具（供用户 / agent 使用，自包含，不依赖 ffmpeg_service / ytdlp_service）

用法：
    python cli/vtool.py -h | --help
    python cli/vtool.py --setting
    python cli/vtool.py --type <1-4> --src <目标> [--dst <目的地>]

参数：
    --type <数字>   1=视频下载 2=视频压缩 3=分离视频 4=分离音频
    --src  <路径>   视频下载：url，或每行一个 url 的 .txt 文件
                    其它类型：视频文件路径，或包含视频的目录（处理目录下全部视频）
    --dst  <路径>   保存目录（相对路径相对当前目录，或绝对路径）
                    不填时按设置里的默认目录保存
    --setting       查看当前设置
    -h, --help      显示帮助

退出码：0 成功；1 失败
"""

import sys
from pathlib import Path

# 项目根目录加入 sys.path，才能 import db / platform_utils
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from db.db import init_db
from db.setting import get_setting
from platform_utils import clean_error_text

TASK_TYPES = {1: "视频下载", 2: "视频压缩", 3: "分离视频", 4: "分离音频"}

# 各类型在 t_setting 里对应的保存目录字段
TYPE_PATH_KEY = {
    1: "download_path",
    2: "zap_path",
    3: "extract_video_path",
    4: "extract_audio_path",
}

# 设置里没有目录时的兜底目录（项目根目录下）
TYPE_FALLBACK_DIR = {
    1: "videos",
    2: "zip_videos",
    3: "extract_videos",
    4: "extract_audios",
}

VIDEO_SUFFIXES = (
    ".mp4", ".mkv", ".webm", ".mov", ".avi", ".flv", ".m4v",
    ".ts", ".wmv", ".mpg", ".mpeg",
)

AUDIO_CODEC_SUFFIX = {
    "aac": ".m4a",
    "opus": ".opus",
    "vorbis": ".ogg",
    "mp3": ".mp3",
    "flac": ".flac",
    "ac3": ".ac3",
    "eac3": ".eac3",
    "pcm_s16le": ".wav",
    "pcm_s24le": ".wav",
}

VIDEO_CODEC_SUFFIX = {
    "h264": ".mp4",
    "hevc": ".mp4",
    "vp8": ".webm",
    "vp9": ".webm",
    "av1": ".mkv",
    "mpeg4": ".mp4",
    "mpeg2video": ".mkv",
}

RESOLUTION_HEIGHTS = {
    "360p": 360,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
}

HELP_TEXT = """vtool.py - 命令行版视频工具

用法:
  python cli/vtool.py --type <1-4> --src <目标> [--dst <目的地>]
  python cli/vtool.py --setting
  python cli/vtool.py -h | --help

参数:
  --type <数字>   任务类型:
                    1 = 视频下载
                    2 = 视频压缩
                    3 = 分离视频（保留画面，去掉声音）
                    4 = 分离音频（保留声音，去掉画面）
  --src <路径>    目标:
                    type 1: 视频链接（http/https），或每行一个链接的 .txt 文件
                    type 2/3/4: 视频文件路径，或包含视频文件的目录
  --dst <路径>    保存目录，相对路径或绝对路径都可以。
                    不填时按设置里的默认目录保存（可在 --setting 中查看）:
                      type 1 -> download_path
                      type 2 -> zap_path
                      type 3 -> extract_video_path
                      type 4 -> extract_audio_path
  --setting       查看当前设置（包括默认清晰度、浏览器、压缩质量、压缩速度等）
  -h, --help      显示本帮助

示例:
  python cli/vtool.py --type 1 --src https://www.bilibili.com/video/BV1xx
  python cli/vtool.py --type 1 --src urls.txt --dst ./downloads
  python cli/vtool.py --type 2 --src videos/a.mp4 --dst ./zapped
  python cli/vtool.py --type 3 --src videos/
  python cli/vtool.py --type 4 --src videos/a.mp4 --dst /tmp/audios

说明:
  - 成功/失败信息、输出文件路径都直接打印在终端，失败时退出码为 1
  - 任务选项（清晰度、浏览器、压缩质量、压缩预设）使用 --setting 中的设置值
"""


class CliError(Exception):
    """可预期的参数 / 输入错误"""


def print_help():
    print(HELP_TEXT)


def parse_args(argv):
    """解析 --type / --src / --dst / --setting / -h / --help，支持 --key=value 写法"""
    result = {"type": None, "src": None, "dst": None, "setting": False, "help": False}
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg in ("-h", "--help"):
            result["help"] = True
        elif arg == "--setting":
            result["setting"] = True
        elif arg.startswith("--"):
            if "=" in arg:
                key, _, value = arg.partition("=")
            else:
                key = arg
                value = None
            name = key[2:]
            if name not in ("type", "src", "dst"):
                raise CliError(f"未知参数: {key}")
            if value is None:
                if i + 1 >= len(argv):
                    raise CliError(f"{key} 缺少参数值")
                i += 1
                value = argv[i]
            result[name] = value
        else:
            raise CliError(f"无法识别的参数: {arg}")
        i += 1
    return result


def wait_init():
    """等数据库初始化完成（init_db 是后台线程）"""
    thread = init_db()
    if thread is not None:
        thread.join()


def is_url(text: str) -> bool:
    return text.startswith("http://") or text.startswith("https://")


def resolve_dst(task_type: int, dst_arg):
    """确定保存目录：有 --dst 用 --dst，否则用设置里的目录，保证目录存在"""
    if dst_arg:
        dst = Path(dst_arg).expanduser()
        if not dst.is_absolute():
            dst = Path.cwd() / dst
        dst = dst.resolve()
    else:
        setting = get_setting() or {}
        raw = str(setting.get(TYPE_PATH_KEY[task_type]) or "").strip()
        if raw:
            dst = Path(raw).expanduser().resolve()
        else:
            dst = (ROOT_DIR / TYPE_FALLBACK_DIR[task_type]).resolve()
    try:
        dst.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        raise CliError(f"无法创建保存目录 {dst}: {e}")
    return dst


def collect_urls(src_arg: str):
    """--src 是 url 或包含 url 的 txt 文件"""
    text = src_arg.strip()
    if is_url(text):
        return [text]
    path = Path(text).expanduser()
    if path.is_file():
        urls = []
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and is_url(line):
                urls.append(line)
        if not urls:
            raise CliError(f"文件中没有有效的链接: {path}")
        return urls
    raise CliError(f"--src 既不是链接也不是存在的文件: {src_arg}")


def collect_videos(src_arg: str):
    """--src 是视频文件或包含视频文件的目录"""
    src = Path(src_arg).expanduser()
    if not src.exists():
        raise CliError(f"源路径不存在: {src}")
    if src.is_file():
        return [src]
    videos = sorted(
        p for p in src.iterdir()
        if p.is_file() and p.suffix.lower() in VIDEO_SUFFIXES
    )
    if not videos:
        raise CliError(f"目录中没有视频文件: {src}")
    return videos


# ---------------------------------------------------------------------------
# 具体任务（自己实现，不复用 ffmpeg_service / ytdlp_service）
# ---------------------------------------------------------------------------

def run_download(urls, dst: Path):
    """返回 (成功列表 [(url, 输出路径)], 失败列表 [(url, 错误信息)])"""
    try:
        import yt_dlp
        from yt_dlp.utils import DownloadError
    except ImportError:
        raise CliError(
            "未安装 yt-dlp，请执行 pip install yt-dlp 或将其加入 PATH"
        )

    setting = get_setting() or {}
    resolution = str(setting.get("download_resolution") or "1080p").lower()
    height = RESOLUTION_HEIGHTS.get(resolution, 1080)
    browser = str(setting.get("download_browser") or "chrome").lower()

    ok_list, fail_list = [], []
    for url in urls:
        ydl_opts = {
            "format": f"bestvideo[height<={height}]+bestaudio/best[height<={height}]",
            "outtmpl": str(dst / "%(title)s [%(id)s].%(ext)s"),
            "cookiesfrombrowser": (browser,),
            "noplaylist": True,
            "retries": 3,
            "fragment_retries": 3,
            "color": "no_color",
            "remote_components": ["ejs:github"],
        }
        try:
            with yt_dlp.YoutubeDL(ydl_opts) as ydl:
                info = ydl.extract_info(url, download=True)
            filepath = ""
            if isinstance(info, dict):
                filepath = info.get("filepath") or ""
                requested = info.get("requested_downloads") or []
                if not filepath and requested and isinstance(requested[0], dict):
                    filepath = requested[0].get("filepath") or ""
            ok_list.append((url, filepath))
        except DownloadError as e:
            fail_list.append((url, clean_error_text(str(e))))
        except Exception as e:  # noqa: BLE001
            fail_list.append((url, clean_error_text(str(e))))
    return ok_list, fail_list


def _ffmpeg_binary() -> str:
    """按设置里的 ffmpeg_path 取 ffmpeg；没配置就交给 PATH"""
    setting = get_setting() or {}
    ffmpeg_path = str(setting.get("ffmpeg_path") or "").strip()
    if ffmpeg_path and Path(ffmpeg_path).expanduser().is_file():
        return str(Path(ffmpeg_path).expanduser())
    return "ffmpeg"


def _ffprobe_binary(ffmpeg_binary: str) -> str:
    """同目录下的 ffprobe（Windows 带 .exe），没有就回退 PATH 里的 ffprobe"""
    candidate = Path(ffmpeg_binary).expanduser()
    for name in ("ffprobe.exe", "ffprobe"):
        probe = candidate.with_name(name)
        if probe.is_file():
            return str(probe)
    return "ffprobe"


def _run_cmd(cmds):
    """跑 ffmpeg/ffprobe，失败抛出带可读 stderr 的异常"""
    import subprocess

    kwargs = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace"}
    if sys.platform.startswith("win"):
        kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    res = subprocess.run(cmds, **kwargs)
    if res.returncode != 0:
        raise RuntimeError(clean_error_text(res.stderr or res.stdout or "命令执行失败"))
    return res


def _probe_stream(video_path: Path, selector: str) -> str:
    ffmpeg_binary = _ffmpeg_binary()
    ffprobe_binary = _ffprobe_binary(ffmpeg_binary)
    res = _run_cmd([
        ffprobe_binary,
        "-v", "error",
        "-select_streams", selector,
        "-show_entries", "stream=codec_name",
        "-of", "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ])
    return res.stdout.strip().lower()


def run_zap(video_path: Path, dst: Path) -> Path:
    """视频压缩：按设置里的 zap_crf / zap_preset 压到 dst"""
    setting = get_setting() or {}
    crf = setting.get("zap_crf", 28)
    preset = setting.get("zap_preset", "medium")
    output_path = dst / f"{video_path.stem}.mp4"
    _run_cmd([
        _ffmpeg_binary(),
        "-y",
        "-i", str(video_path),
        "-c:v", "libx264",
        "-crf", str(crf),
        "-preset", str(preset),
        "-c:a", "aac",
        "-b:a", "128k",
        str(output_path),
    ])
    return output_path


def run_extract_video(video_path: Path, dst: Path) -> Path:
    """分离视频（去声音，无损流拷贝）"""
    codec = _probe_stream(video_path, "v:0")
    if not codec:
        raise RuntimeError(f"该视频不包含视频流: {video_path}")
    suffix = VIDEO_CODEC_SUFFIX.get(codec, ".mkv")
    output_path = dst / f"{video_path.stem}{suffix}"
    _run_cmd([
        _ffmpeg_binary(),
        "-y",
        "-i", str(video_path),
        "-an",
        "-c:v", "copy",
        str(output_path),
    ])
    return output_path


def run_extract_audio(video_path: Path, dst: Path) -> Path:
    """分离音频（去画面，无损流拷贝）"""
    codec = _probe_stream(video_path, "a:0")
    if not codec:
        raise RuntimeError(f"该视频不包含音轨: {video_path}")
    suffix = AUDIO_CODEC_SUFFIX.get(codec, ".mka")
    output_path = dst / f"{video_path.stem}{suffix}"
    _run_cmd([
        _ffmpeg_binary(),
        "-y",
        "-i", str(video_path),
        "-vn",
        "-c:a", "copy",
        str(output_path),
    ])
    return output_path


def format_error(exc) -> str:
    if isinstance(exc, FileNotFoundError):
        name = getattr(exc, "filename", None) or str(exc)
        return f"找不到可执行文件: {name}（请确认已安装并加入 PATH，或在设置里指定 ffmpeg 路径）"
    return clean_error_text(str(exc)) or repr(exc)


def print_setting() -> int:
    wait_init()
    setting = get_setting()
    if not setting:
        print("读取设置失败：数据库中没有设置记录")
        return 1
    print("当前设置：")
    for key, value in setting.items():
        print(f"  {key}: {value}")
    return 0


def main(argv=None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if not argv:
        print_help()
        return 1

    try:
        args = parse_args(argv)
    except CliError as e:
        print(f"参数错误: {e}")
        print_help()
        return 1

    if args["help"]:
        print_help()
        return 0

    if args["setting"]:
        return print_setting()

    if args["type"] is None:
        print("参数错误: 缺少 --type")
        print_help()
        return 1
    try:
        task_type = int(args["type"])
    except ValueError:
        print(f"参数错误: --type 必须是数字 1-4，收到: {args['type']}")
        return 1
    if task_type not in TASK_TYPES:
        print(f"参数错误: --type 必须是 1-4，收到: {args['type']}")
        return 1

    if args["src"] is None:
        print("参数错误: 缺少 --src")
        print_help()
        return 1

    wait_init()
    print(f"任务类型: {TASK_TYPES[task_type]}")

    try:
        dst = resolve_dst(task_type, args["dst"])
    except CliError as e:
        print(f"错误: {e}")
        return 1
    print(f"保存目录: {dst}")

    # ---------- 视频下载 ----------
    if task_type == 1:
        try:
            urls = collect_urls(args["src"])
        except CliError as e:
            print(f"错误: {e}")
            return 1
        print(f"待下载: {len(urls)} 个链接")
        try:
            ok_list, fail_list = run_download(urls, dst)
        except CliError as e:
            print(f"错误: {e}")
            return 1
        for url, filepath in ok_list:
            print(f"下载成功: {url}")
            if filepath:
                print(f"  输出: {filepath}")
        for url, err in fail_list:
            print(f"下载失败: {url}")
            print(f"  错误: {err}")
        print(f"完成：成功 {len(ok_list)} 个，失败 {len(fail_list)} 个")
        return 0 if not fail_list else 1

    # ---------- 视频压缩 / 分离视频 / 分离音频 ----------
    try:
        videos = collect_videos(args["src"])
    except CliError as e:
        print(f"错误: {e}")
        return 1
    print(f"待处理: {len(videos)} 个视频")

    ok_count = 0
    fail_count = 0
    for video in videos:
        try:
            if task_type == 2:
                output = run_zap(video, dst)
            elif task_type == 3:
                output = run_extract_video(video, dst)
            else:
                output = run_extract_audio(video, dst)
            ok_count += 1
            print(f"成功: {video.name} -> {output}")
        except Exception as e:  # noqa: BLE001
            fail_count += 1
            print(f"失败: {video.name}")
            print(f"  错误: {format_error(e)}")
    print(f"完成：成功 {ok_count} 个，失败 {fail_count} 个")
    return 0 if fail_count == 0 else 1


if __name__ == "__main__":
    # Windows 控制台中文输出兜底
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except Exception:
            pass
    sys.exit(main())
