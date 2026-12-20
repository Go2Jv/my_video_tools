import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db import init_db, insert_extract_audio, update_failed, update_running, update_success
from db.setting import get_output_dir
from platform_utils import clean_error_text, get_ffmpeg_binary, get_ffprobe_binary, subprocess_kwargs

WORK_DIR = PROJECT_ROOT / "extract_audios"
WORK_DIR.mkdir(parents=True, exist_ok=True)

# 常见音频编码 -> 对应的原生无损容器后缀
CODEC_TO_SUFFIX = {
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


def get_audio_codec(video_path: Path) -> str:
    """使用 ffprobe 探测第一条音频流的编码格式"""
    cmds = [
        get_ffprobe_binary(),
        "-v",
        "error",
        "-select_streams",
        "a:0",
        "-show_entries",
        "stream=codec_name",
        "-of",
        "default=noprint_wrappers=1:nokey=1",
        str(video_path),
    ]
    res = subprocess.run(cmds, check=True, **subprocess_kwargs())
    return res.stdout.strip().lower()


def extract_audio(video_path: str | Path) -> Path:
    video_path = Path(video_path)
    task_id = insert_extract_audio(video_path)
    update_running(task_id)

    try:
        if not video_path.exists():
            raise FileNotFoundError(f"找不到视频文件: {video_path}")

        # 1. 自动识别音频编码并匹配后缀（遇到冷门编码统一用万能容器 .mka 兜底）
        codec = get_audio_codec(video_path)
        if not codec:
            raise ValueError(f"该视频不包含音轨: {video_path}")

        suffix = CODEC_TO_SUFFIX.get(codec, ".mka")
        # 每次执行前从 t_setting 读取分离音频目录，未设置时回退到默认目录
        work_dir = get_output_dir("extract_audio_path")
        work_dir.mkdir(parents=True, exist_ok=True)
        output_path = work_dir / f"{video_path.stem}{suffix}"

        # 2. 纯流拷贝无损分离
        cmds = [
            get_ffmpeg_binary(),
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-c:a",
            "copy",
            str(output_path),
        ]

        subprocess.run(cmds, check=True, **subprocess_kwargs())
    except subprocess.CalledProcessError as e:
        print(f"FFmpeg 报错 (退出码 {e.returncode}):\n{clean_error_text(e.stderr)}")
        update_failed(task_id, (e.stderr or str(e)).strip())
        raise e
    except Exception as e:
        update_failed(task_id, str(e))
        raise

    print(f"无损分离成功 [{codec} -> {suffix}]: {output_path}")
    update_success(task_id)
    return output_path


# must input a list !
def extract_audios(video_paths: list[str | Path]) -> list[Path]:
    outputs = []
    for video_path in video_paths:
        try:
            outputs.append(extract_audio(video_path))
        except Exception as e:
            print(f"分离音频失败: {video_path}\n{e}")
    return outputs


if __name__ == "__main__":
    init_db().join()

    base_dir = Path(__file__).resolve().parent
    sample_video = (
        base_dir
        / "../videos/California Crime Spree Ends In Wild Police Shootout [nYPIeVxBJrk].webm"
    )

    extract_audio(sample_video)
    print("done")
