import time
from pathlib import Path

from db.db import _detect_ffmpeg_path, _detect_uv_path, _detect_version, detect_platform, get_conn


# 查询全局设置（t_setting 只有 id = 1 这一条记录），未初始化时返回 None
def get_setting():
    conn = get_conn()
    row = conn.execute("SELECT * FROM t_setting WHERE id = 1").fetchone()
    conn.close()
    return dict(row) if row else None


# 读取某个输出目录设置，每次执行时调用；未设置或不存在时回退到默认目录
def get_output_dir(key: str) -> Path:
    defaults = {
        "download_path": "videos",
        "zap_path": "zip_videos",
        "extract_video_path": "extract_videos",
        "extract_audio_path": "extract_audios",
    }
    base_dir = Path(__file__).resolve().parent.parent
    fallback = base_dir / defaults[key]
    if key not in defaults:
        return fallback

    try:
        setting = get_setting() or {}
    except Exception:
        return fallback
    raw = setting.get(key)
    if not raw:
        return fallback
    path = Path(str(raw)).expanduser()
    if not path.exists() or not path.is_dir():
        return fallback
    return path


# 每个可更新字段对应的原生 SQL
_FIELD_UPDATE_SQL = {
    "ffmpeg_path": "UPDATE t_setting SET ffmpeg_path = ?, updated_at = ? WHERE id = 1",
    "download_path": "UPDATE t_setting SET download_path = ?, updated_at = ? WHERE id = 1",
    "zap_path": "UPDATE t_setting SET zap_path = ?, updated_at = ? WHERE id = 1",
    "extract_video_path": "UPDATE t_setting SET extract_video_path = ?, updated_at = ? WHERE id = 1",
    "extract_audio_path": "UPDATE t_setting SET extract_audio_path = ?, updated_at = ? WHERE id = 1",
    "cookies_path": "UPDATE t_setting SET cookies_path = ?, updated_at = ? WHERE id = 1",
    "proxy_url": "UPDATE t_setting SET proxy_url = ?, updated_at = ? WHERE id = 1",
    "timeout": "UPDATE t_setting SET timeout = ?, updated_at = ? WHERE id = 1",
    "username": "UPDATE t_setting SET username = ?, updated_at = ? WHERE id = 1",
    "password": "UPDATE t_setting SET password = ?, updated_at = ? WHERE id = 1",
    "auto_open_output": "UPDATE t_setting SET auto_open_output = ?, updated_at = ? WHERE id = 1",
    "download_resolution": "UPDATE t_setting SET download_resolution = ?, updated_at = ? WHERE id = 1",
    "download_browser": "UPDATE t_setting SET download_browser = ?, updated_at = ? WHERE id = 1",
    "zap_crf": "UPDATE t_setting SET zap_crf = ?, updated_at = ? WHERE id = 1",
    "zap_preset": "UPDATE t_setting SET zap_preset = ?, updated_at = ? WHERE id = 1",
    "uv_path": "UPDATE t_setting SET uv_path = ?, updated_at = ? WHERE id = 1",
    "platform": "UPDATE t_setting SET platform = ?, updated_at = ? WHERE id = 1",
}


def _to_flag(value) -> int:
    if isinstance(value, bool):
        return 1 if value else 0
    if isinstance(value, (int, float)):
        return 1 if value != 0 else 0
    return 1 if str(value or "").strip().lower() in ("1", "true", "yes", "on") else 0


# 局部更新单个设置项
def set_setting_value(key: str, value) -> bool:
    sql = _FIELD_UPDATE_SQL.get(key)
    if sql is None:
        raise ValueError(f"不支持的设置项: {key}")
    if key == "auto_open_output":
        value = _to_flag(value)
    elif key == "zap_crf":
        value = int(value)

    conn = get_conn()
    cur = conn.execute(sql, (value, int(time.time())))
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


# 更新全局设置，updated_at 自动写入当前时间戳
def update_setting(
    ffmpeg_path: str,
    download_path: str,
    zap_path: str,
    extract_video_path: str,
    extract_audio_path: str,
    cookies_path: str,
    proxy_url: str,
    timeout: int,
    username: str,
    password: str,
    auto_open_output: int = 0,
    download_resolution: str = "1080p",
    download_browser: str = "chrome",
    zap_crf: int = 28,
    zap_preset: str = "medium",
) -> bool:
    timeout = int(timeout)
    if timeout < 5:
        raise ValueError("timeout 不能小于 5 秒")
    auto_open_output = _to_flag(auto_open_output)
    zap_crf = int(zap_crf)

    conn = get_conn()
    cur = conn.execute(
        """
        UPDATE t_setting SET
            ffmpeg_path = ?,
            download_path = ?,
            zap_path = ?,
            extract_video_path = ?,
            extract_audio_path = ?,
            cookies_path = ?,
            proxy_url = ?,
            timeout = ?,
            username = ?,
            password = ?,
            auto_open_output = ?,
            download_resolution = ?,
            download_browser = ?,
            zap_crf = ?,
            zap_preset = ?,
            updated_at = ?
        WHERE id = 1
        """,
        (
            ffmpeg_path,
            download_path,
            zap_path,
            extract_video_path,
            extract_audio_path,
            cookies_path,
            proxy_url,
            timeout,
            username,
            password,
            auto_open_output,
            download_resolution,
            download_browser,
            zap_crf,
            zap_preset,
            int(time.time()),
        ),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


# 更新依赖探测结果字段
def update_env_info(ffmpeg_path: str, yt_dlp_version: str, deno_version: str, uv_path: str = "") -> bool:
    conn = get_conn()
    cur = conn.execute(
        """
        UPDATE t_setting SET
            ffmpeg_path = ?,
            yt_dlp_version = ?,
            deno_version = ?,
            uv_path = ?,
            updated_at = ?
        WHERE id = 1
        """,
        (ffmpeg_path, yt_dlp_version, deno_version, uv_path, int(time.time())),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


# 计算一份默认设置（目录为项目下的默认目录，工具版本重新探测）
def get_default_setting() -> dict:
    base_dir = Path(__file__).resolve().parent.parent
    return {
        "ffmpeg_path": _detect_ffmpeg_path(),
        "download_path": str(base_dir / "videos"),
        "zap_path": str(base_dir / "zip_videos"),
        "extract_video_path": str(base_dir / "extract_videos"),
        "extract_audio_path": str(base_dir / "extract_audios"),
        "yt_dlp_version": _detect_version("yt-dlp", "--version"),
        "deno_version": _detect_version("deno", "--version"),
        "uv_path": _detect_uv_path(),
        "platform": detect_platform(),
        "cookies_path": "",
        "proxy_url": "",
        "timeout": 600,
        "username": "",
        "password": "",
        "auto_open_output": 0,
        "download_resolution": "1080p",
        "download_browser": "chrome",
        "zap_crf": 28,
        "zap_preset": "medium",
    }


# 一键还原默认设置：重置 t_setting 并确保默认目录存在
def reset_setting() -> bool:
    defaults = get_default_setting()
    for key in ("download_path", "zap_path", "extract_video_path", "extract_audio_path"):
        Path(defaults[key]).mkdir(parents=True, exist_ok=True)

    conn = get_conn()
    cur = conn.execute(
        """
        UPDATE t_setting SET
            ffmpeg_path = ?,
            download_path = ?,
            zap_path = ?,
            extract_video_path = ?,
            extract_audio_path = ?,
            yt_dlp_version = ?,
            deno_version = ?,
            uv_path = ?,
            platform = ?,
            cookies_path = ?,
            proxy_url = ?,
            timeout = ?,
            username = ?,
            password = ?,
            auto_open_output = ?,
            download_resolution = ?,
            download_browser = ?,
            zap_crf = ?,
            zap_preset = ?,
            updated_at = ?
        WHERE id = 1
        """,
        (
            defaults["ffmpeg_path"],
            defaults["download_path"],
            defaults["zap_path"],
            defaults["extract_video_path"],
            defaults["extract_audio_path"],
            defaults["yt_dlp_version"],
            defaults["deno_version"],
            defaults["uv_path"],
            defaults["platform"],
            defaults["cookies_path"],
            defaults["proxy_url"],
            defaults["timeout"],
            defaults["username"],
            defaults["password"],
            defaults["auto_open_output"],
            defaults["download_resolution"],
            defaults["download_browser"],
            defaults["zap_crf"],
            defaults["zap_preset"],
            int(time.time()),
        ),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated
