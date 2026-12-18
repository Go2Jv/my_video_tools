from pathlib import Path

from yt_dlp import YoutubeDL
from yt_dlp.utils import DownloadError


# 默认在当前项目下场景文件夹
VIDEO_DIR = Path(__file__).resolve().parent.parent / "videos"


def download_video(urls: list[str]) -> bool:
    VIDEO_DIR.mkdir(parents=True, exist_ok=True)

    ydl_opts = {
        "format": "bestvideo[height<=1080]+bestaudio/best[height<=1080]",
        "outtmpl": str(VIDEO_DIR / "%(title)s [%(id)s].%(ext)s"),
        "cookiesfrombrowser": ("chrome",),
        "noplaylist": True,
        "retries": 3,
        "fragment_retries": 3,
        # 👇 关键新增：启用从 GitHub 获取 EJS 挑战求解脚本
        "remote_components": ["ejs:github"],
    }

    try:
        with YoutubeDL(ydl_opts) as ydl:
            result = ydl.download(urls)

        print("\n下载完成！")
        return result == 0

    except DownloadError as e:
        print(f"\n下载失败：{e}")
        return False


if __name__ == "__main__":
    # url = input("请输入视频链接：").strip()
    urls = [
        "https://www.bilibili.com/video/BV1XggH63EPZ/?spm_id_from=333.337.search-card.all.click&vd_source=573a918ce7b2a327f7f9b4a503bec272"
    ]

    if len(urls):
        download_video(urls)

