import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError

from db.db import init_db, insert_download_video, update_failed, update_running, update_success
from db.setting import get_output_dir, get_setting


# 默认在当前项目下场景文件夹
VIDEO_DIR = PROJECT_ROOT / "videos"

RESOLUTION_HEIGHTS = {
    "360p": 360,
    "720p": 720,
    "1080p": 1080,
    "1440p": 1440,
    "2160p": 2160,
}
DEFAULT_RESOLUTION = "1080p"
DEFAULT_BROWSER = "chrome"
SUPPORTED_BROWSERS = {"chrome", "safari", "firefox", "edge", "brave", "chromium", "opera", "vivaldi"}


def get_download_options(resolution: str | None = None, browser: str | None = None) -> tuple[int, str]:
    """读取下载选项；传入的按次选项优先，否则用 t_setting 中的默认值"""
    try:
        setting = get_setting() or {}
    except Exception:
        setting = {}
    if resolution not in RESOLUTION_HEIGHTS:
        resolution = str(setting.get("download_resolution") or DEFAULT_RESOLUTION).strip().lower()
    if resolution not in RESOLUTION_HEIGHTS:
        resolution = DEFAULT_RESOLUTION
    if browser not in SUPPORTED_BROWSERS:
        browser = str(setting.get("download_browser") or DEFAULT_BROWSER).strip().lower()
    if browser not in SUPPORTED_BROWSERS:
        browser = DEFAULT_BROWSER
    return RESOLUTION_HEIGHTS[resolution], browser


def download_video(urls: list[str], resolution: str | None = None, browser: str | None = None) -> bool:
    # 每次执行前从 t_setting 读取下载目录，未设置时回退到默认目录
    video_dir = get_output_dir("download_path")
    video_dir.mkdir(parents=True, exist_ok=True)
    height, browser_name = get_download_options(resolution, browser)

    ydl_opts = {
        "format": f"bestvideo[height<={height}]+bestaudio/best[height<={height}]",
        "outtmpl": str(video_dir / "%(title)s [%(id)s].%(ext)s"),
        "cookiesfrombrowser": (browser_name,),
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        # 禁用 ANSI 颜色，避免报错信息里夹带控制序列在界面中显示成乱码
        "color": "no_color",
        # 👇 关键新增：启用从 GitHub 获取 EJS 挑战求解脚本
        "remote_components": ["ejs:github"],
    }

    all_success = True
    for url in urls:
        task_id = insert_download_video(url)
        update_running(task_id)

        try:
            # 每个 url 单独创建 YoutubeDL，避免互相污染下载返回码
            with YoutubeDL(ydl_opts) as ydl:
                result = ydl.download([url])
        except DownloadError as e:
            print(f"\n下载失败：{e}")
            update_failed(task_id, str(e))
            all_success = False
            continue
        except Exception as e:
            update_failed(task_id, str(e))
            raise

        if result == 0:
            update_success(task_id)
        else:
            print(f"\n下载失败（返回码 {result}）：{url}")
            update_failed(task_id, f"下载失败（返回码 {result}）")
            all_success = False

    if all_success:
        print("\n下载完成！")
    return all_success


if __name__ == "__main__":
    init_db().join()

    # url = input("请输入视频链接：").strip()
    urls = [
        "https://www.bilibili.com/video/BV1XggH63EPZ/?spm_id_from=333.337.search-card.all.click&vd_source=573a918ce7b2a327f7f9b4a503bec272"
    ]

    if len(urls):
        download_video(urls)

