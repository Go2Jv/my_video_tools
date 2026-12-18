import subprocess
from pathlib import Path

WORK_DIR = Path(__file__).resolve().parent.parent / "extract_audios"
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
        "ffprobe",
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
    res = subprocess.run(cmds, capture_output=True, check=True, text=True)
    return res.stdout.strip().lower()


def extract_audio(video_path: str | Path) -> Path:
    video_path = Path(video_path)
    if not video_path.exists():
        raise FileNotFoundError(f"找不到视频文件: {video_path}")

    # 1. 自动识别音频编码并匹配后缀（遇到冷门编码统一用万能容器 .mka 兜底）
    codec = get_audio_codec(video_path)
    if not codec:
        raise ValueError(f"该视频不包含音轨: {video_path}")

    suffix = CODEC_TO_SUFFIX.get(codec, ".mka")
    output_path = WORK_DIR / f"{video_path.stem}{suffix}"

    # 2. 纯流拷贝无损分离
    cmds = [
        "ffmpeg",
        "-y",
        "-i",
        str(video_path),
        "-vn",
        "-c:a",
        "copy",
        str(output_path),
    ]

    try:
        subprocess.run(cmds, capture_output=True, check=True, text=True)
        print(f"无损分离成功 [{codec} -> {suffix}]: {output_path}")
        return output_path
    except subprocess.CalledProcessError as e:
        print(f"FFmpeg 报错 (退出码 {e.returncode}):\n{e.stderr}")
        raise e


# must input a list !
def extract_audios():
    pass


if __name__ == "__main__":
    base_dir = Path(__file__).resolve().parent
    sample_video = (
        base_dir
        / "../videos/California Crime Spree Ends In Wild Police Shootout [nYPIeVxBJrk].webm"
    )

    extract_audio(sample_video)
    print("done")
