import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from db.db import init_db, insert_zap_video, update_failed, update_running, update_success
from db.setting import get_output_dir, get_setting
from platform_utils import clean_error_text, get_ffmpeg_binary, subprocess_kwargs

WORKDIR = PROJECT_ROOT / "zip_videos"
WORKDIR.mkdir(parents=True, exist_ok=True)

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
DEFAULT_CRF = 28
DEFAULT_PRESET = "medium"


def get_zap_options(crf: int | None = None, preset: str | None = None) -> tuple[int, str]:
    """读取压缩选项；传入的按次选项优先，否则用 t_setting 中的默认值"""
    try:
        setting = get_setting() or {}
    except Exception:
        setting = {}
    if crf not in CRF_OPTIONS:
        try:
            crf = int(setting.get("zap_crf"))
        except (TypeError, ValueError):
            crf = DEFAULT_CRF
    if crf not in CRF_OPTIONS:
        crf = DEFAULT_CRF
    if preset not in PRESET_OPTIONS:
        preset = str(setting.get("zap_preset") or DEFAULT_PRESET).strip().lower()
    if preset not in PRESET_OPTIONS:
        preset = DEFAULT_PRESET
    return crf, preset


def zap_video(video_path: str | Path, crf: int | None = None, preset: str | None = None) -> Path:
    video_path = Path(video_path)
    task_id = insert_zap_video(video_path)
    update_running(task_id)

    try:
        if not video_path.exists():
            raise FileNotFoundError(f"找不到视频文件: {video_path}")

        # 每次执行前从 t_setting 读取压缩目录，未设置时回退到默认目录
        work_dir = get_output_dir("zap_path")
        work_dir.mkdir(parents=True, exist_ok=True)
        output_path = work_dir / f"{video_path.stem}.mp4"
        crf_value, preset_value = get_zap_options(crf, preset)

        # 重新编码为 H.264 + AAC，压缩体积同时保证 mp4 容器兼容
        cmds = [
            get_ffmpeg_binary(),
            "-y",
            "-i",
            str(video_path),
            "-c:v",
            "libx264",
            "-crf",
            str(crf_value),
            "-preset",
            preset_value,
            "-c:a",
            "aac",
            "-b:a",
            "128k",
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

    print(f"压缩成功: {output_path}")
    update_success(task_id)
    return output_path


# must input a list !
def zap_videos(video_paths: list[str | Path], crf: int | None = None, preset: str | None = None) -> list[Path]:
    outputs = []
    for video_path in video_paths:
        try:
            outputs.append(zap_video(video_path, crf=crf, preset=preset))
        except Exception as e:
            print(f"压缩视频失败: {video_path}\n{e}")
    return outputs


if __name__ == "__main__":
    init_db().join()

    sample_video = PROJECT_ROOT / "videos/火箭浣熊跳舞绿幕素材 [BV1XggH63EPZ].mp4"
    zap_video(sample_video)
    print("done")
