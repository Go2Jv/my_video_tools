import os
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    from platform_utils import clean_error_text_short, subprocess_kwargs
except ImportError:
    def subprocess_kwargs(text: bool = True) -> dict:
        return {"capture_output": True, "text": text}

    def clean_error_text_short(text, limit: int = 2000) -> str:
        return "" if text is None else str(text)


# Windows 下补充常见安装目录（双击 .py 启动时 PATH 可能不含 ffmpeg）
def _extra_windows_dirs():
    if not os.name == "nt":
        return []
    dirs = []
    for env_key in ("LOCALAPPDATA", "ProgramFiles", "ProgramFiles(x86)"):
        base = os.environ.get(env_key)
        if base:
            dirs.append(Path(base) / "Microsoft" / "WinGet" / "Links")
            dirs.append(Path(base) / "ffmpeg" / "bin")
    # uv 在 Windows 上的默认安装位置
    userprofile = os.environ.get("USERPROFILE")
    if userprofile:
        dirs.append(Path(userprofile) / ".local" / "bin")
        dirs.append(Path(userprofile) / ".cargo" / "bin")
    dirs.append(Path("C:/ffmpeg/bin"))
    return [str(d) for d in dirs if d.is_dir()]


# Windows 下用户修改系统环境变量 Path 后，已启动的进程不会自动生效。
# 这里从注册表重新读取系统/用户 Path 并并入当前进程，让「重新检测」立即生效，无需重启。
def refresh_windows_path() -> None:
    if os.name != "nt":
        return
    try:
        import winreg
    except ImportError:
        return
    entries = []
    for root, subkey in (
        (winreg.HKEY_CURRENT_USER, "Environment"),
        (winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\Session Manager\Environment"),
    ):
        try:
            with winreg.OpenKey(root, subkey) as key:
                value, _ = winreg.QueryValueEx(key, "Path")
            entries.append(os.path.expandvars(str(value)))
        except OSError:
            continue
    if not entries:
        return
    merged = []
    for chunk in [os.environ.get("PATH", "")] + entries:
        for part in chunk.split(os.pathsep):
            part = part.strip()
            if part and part not in merged:
                merged.append(part)
    os.environ["PATH"] = os.pathsep.join(merged)


# 跨平台查找可执行文件：Windows 下依次尝试 PATH、常见安装目录，并补上 .exe
def find_binary(name: str) -> str | None:
    if os.name == "nt":
        refresh_windows_path()
    found = shutil.which(name)
    if found:
        return found
    if os.name == "nt":
        for directory in _extra_windows_dirs():
            for suffix in (".exe", ".cmd", ".bat", ""):
                candidate = os.path.join(str(directory), f"{name}{suffix}")
                if os.path.isfile(candidate):
                    return candidate
    return None


DB_PATH = Path(__file__).resolve().parent.parent / "db.sqlite3"


def get_conn():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


#
# _init_t_setting 初始化表！
# table name 是 t_setting
# 这里只初始化表 t_setting
# 1.id inteer primary key 自增
# 2.ffmpeg bin可执行文件的位置-> 先试试本地ffmpeg可以使用吗？ ffmpeg_path
# 3.yt-dlp文件保存位置: download_path
# 4.压缩视频的保存位置: zap_path
# 5.音视频分离的 : 只留视频去声音的: extract_video_path 。如果是只留声音去视频的: extract_audio_path
# 6.yt-dlp version : 看看yt-dlp版本
# 7.deno version : 看看deno的版本
# 8.cookies_path text : cookies.txt / cookies.json
# 9.proxy_url text : 代理设置 ，默认为无
# 10.timeout :超时设置全局一致的！默认为10min
# 最后3个是username text和password text , updated_at t_setting更新时间。这里的username和password未来可能要用。先留着吧
# 我的t_setting必须只有1条记录！不可以有多条记录！！！
def _init_t_setting():
    conn = get_conn()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS t_setting (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            ffmpeg_path TEXT,
            download_path TEXT,
            zap_path TEXT,
            extract_video_path TEXT,
            extract_audio_path TEXT,
            yt_dlp_version TEXT,
            deno_version TEXT,
            uv_path TEXT,
            platform TEXT,
            cookies_path TEXT,
            proxy_url TEXT,
            timeout INTEGER NOT NULL DEFAULT 600,
            auto_open_output INTEGER NOT NULL DEFAULT 0,
            download_resolution TEXT NOT NULL DEFAULT '1080p',
            download_browser TEXT NOT NULL DEFAULT 'chrome',
            zap_crf INTEGER NOT NULL DEFAULT 28,
            zap_preset TEXT NOT NULL DEFAULT 'medium',
            username TEXT,
            password TEXT,
            updated_at INTEGER
        )
        """
    )
    # 兼容旧库：缺少 auto_open_output 列时自动补上
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(t_setting)").fetchall()}
    if "auto_open_output" not in columns:
        conn.execute(
            "ALTER TABLE t_setting ADD COLUMN auto_open_output INTEGER NOT NULL DEFAULT 0"
        )
    # 兼容旧库：补齐下载/压缩默认选项列
    additions = {
        "download_resolution": "TEXT NOT NULL DEFAULT '1080p'",
        "download_browser": "TEXT NOT NULL DEFAULT 'chrome'",
        "zap_crf": "INTEGER NOT NULL DEFAULT 28",
        "zap_preset": "TEXT NOT NULL DEFAULT 'medium'",
        "uv_path": "TEXT",
        "platform": "TEXT",
    }
    for name, ddl in additions.items():
        if name not in columns:
            conn.execute(f"ALTER TABLE t_setting ADD COLUMN {name} {ddl}")
    # 旧库迁移后回填 platform / uv_path（只在为空时补）
    row = conn.execute("SELECT platform, uv_path FROM t_setting WHERE id = 1").fetchone()
    if row is not None:
        if not row["platform"]:
            conn.execute(
                "UPDATE t_setting SET platform = ? WHERE id = 1", (detect_platform(),)
            )
        if not row["uv_path"]:
            uv_path = _detect_uv_path()
            if uv_path:
                conn.execute(
                    "UPDATE t_setting SET uv_path = ? WHERE id = 1", (uv_path,)
                )
    conn.commit()
    conn.close()


# 探测当前操作系统：windows / macos / linux
def detect_platform() -> str:
    if sys.platform.startswith("win"):
        return "windows"
    if sys.platform == "darwin":
        return "macos"
    return "linux"


# 探测本机 uv 路径：先查常见安装位置，再查 PATH；找不到返回空字符串
def _detect_uv_path() -> str:
    home = Path.home()
    candidates = []
    if os.name == "nt":
        candidates += [home / ".local" / "bin" / "uv.exe", home / ".cargo" / "bin" / "uv.exe"]
    else:
        candidates += [
            home / ".local" / "bin" / "uv",
            home / ".cargo" / "bin" / "uv",
            Path("/opt/homebrew/bin/uv"),
            Path("/usr/local/bin/uv"),
        ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return find_binary("uv") or ""


# 探测本机 ffmpeg 路径，找不到或不可用返回空字符串
def _detect_ffmpeg_path() -> str:
    ffmpeg_path = find_binary("ffmpeg")
    if not ffmpeg_path:
        return ""
    try:
        subprocess.run(
            [ffmpeg_path, "-version"],
            check=True,
            timeout=10,
            **subprocess_kwargs(text=False),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    return ffmpeg_path


# 探测可执行文件版本，找不到返回空字符串
def _detect_version(cmd: str, flag: str) -> str:
    try:
        res = subprocess.run(
            [cmd, flag],
            check=True,
            timeout=10,
            **subprocess_kwargs(),
        )
    except (OSError, subprocess.SubprocessError):
        return ""
    out = res.stdout.strip()
    return out.splitlines()[0] if out else ""


#
# _init_t_setting_data 初始化t_setting 的字段数据,也就是给一个默认值
#
def _init_t_setting_data():
    conn = get_conn()
    exists = conn.execute("SELECT 1 FROM t_setting WHERE id = 1").fetchone()
    if exists:
        conn.close()
        return

    base_dir = Path(__file__).resolve().parent.parent
    download_path = base_dir / "videos"
    zap_path = base_dir / "zip_videos"
    extract_video_path = base_dir / "extract_videos"
    extract_audio_path = base_dir / "extract_audios"
    for path in (download_path, zap_path, extract_video_path, extract_audio_path):
        path.mkdir(parents=True, exist_ok=True)

    conn.execute(
        """
        INSERT OR IGNORE INTO t_setting (
            id, ffmpeg_path, download_path, zap_path,
            extract_video_path, extract_audio_path,
            yt_dlp_version, deno_version,
            uv_path, platform,
            cookies_path, proxy_url, timeout,
            username, password, updated_at
        ) VALUES (1, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            _detect_ffmpeg_path(),
            str(download_path),
            str(zap_path),
            str(extract_video_path),
            str(extract_audio_path),
            _detect_version("yt-dlp", "--version"),
            _detect_version("deno", "--version"),
            _detect_uv_path(),
            detect_platform(),
            "",
            "",
            600,
            "",
            "",
            int(time.time()),
        ),
    )
    conn.commit()
    conn.close()


# 私有变量
_task_type = {1: "视频下载", 2: "视频压缩", 3: "分离视频", 4: "分离音频"}


#
# _init_t_task 初始化t_task表
# 1.id 同上
# 2.task_type int 不可以为null！
# 3.task_status text 任务状态: pending , running , failed ,success 只有这4个！没有失败马上代码重试的！而且不可以为null！默认值是pending！
# 4.download_path text :如果是视频下载，就写这个，如果不是就为None吧
# 5.zap_path text : 如果是视频压缩，是使用这个，如果不是就为None吧
# 6.extract_audio_path : 分离声音的(只留声音的),同上
# 7.extract_video_path : 分离视频的(只留视频的),同上
# 8.error_msg : 报错后的记录，我不使用log！因为我这个是本地个人项目，没有任何高并发，直接all in sqlite3 桀桀桀桀桀～去你妈的log～
# 9.start_time : 开始时间，在状态为pending不要写入，也就是不要默认值 。 过期时间去t_setting的timeout字段看,要在后台开启一个线程每30s看看有没有任务超时的，超时后task_status改为 failed ，失败原因改为 超时
#
def _init_t_task():
    conn = get_conn()
    conn.execute(
        """
        CREATE TABLE IF NOT EXISTS t_task (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            task_type INTEGER NOT NULL,
            task_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (task_status IN ('pending', 'running', 'failed', 'success')),
            download_path TEXT,
            zap_path TEXT,
            extract_audio_path TEXT,
            extract_video_path TEXT,
            error_msg TEXT,
            start_time INTEGER
        )
        """
    )
    conn.commit()
    conn.close()


# 看看有没有任务超时的！
# 这里只要看看状态为running 就ok了！
def worker_listener():
    def _loop():
        while True:
            conn = get_conn()
            try:
                row = conn.execute("SELECT timeout FROM t_setting WHERE id = 1").fetchone()
                timeout = row["timeout"] if row else 600

                running_tasks = conn.execute(
                    "SELECT id, start_time FROM t_task WHERE task_status = 'running'"
                ).fetchall()
                now = int(time.time())
                for task in running_tasks:
                    if task["start_time"] is not None and now - task["start_time"] >= timeout:
                        conn.execute(
                            "UPDATE t_task SET task_status = 'failed', error_msg = ? WHERE id = ?",
                            ("超时", task["id"]),
                        )
                conn.commit()
            except sqlite3.Error:
                pass
            finally:
                conn.close()
            time.sleep(30)

    threading.Thread(target=_loop, daemon=True).start()


# 一些常用的数据库的方法要暴露给外面！
# _task_type = {1: "视频下载", 2: "视频压缩", 3: "分离视频", 4: "分离音频"} 你自己看 桀桀桀桀桀～
# 1.insert_download_video(video_url) 使用get_conn 表是t_task , 你要在这个方法中自己写sql！这里的task_type是1
# 2.insert_zap_video(video_path : str | Path) 也是写入t_task , 你要在这个方法中自己写sql！这里的task_type是2
# 3.insert_extract_video(video_path : str | Path) 同理
# 4.insert_extract_audio(video_path : str | Path) 同理
# 5.get_all_task() 直接展示全部任务
# 6.delete_task(id :int) 通过id去删除任务
# 7.delete_all_task() 直接删除全部任务！但是要保证任务没有一个是running/pending状态的！
# 8.select_task(id:int) 通过id查看具体task信息。
# 9.update_running(id:int) 通过id去改运行状态为running ,同时现在才写入start_time 的值!!!
# 10.update_failed(id:int, error_msg :str) 通过id去改运行状态为failed ,同时写入error_msg
# 11.update_success(id:int) 通过id去改运行状态为success


def insert_download_video(video_url: str) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO t_task (task_type, download_path) VALUES (1, ?)",
        (video_url,),
    )
    conn.commit()
    task_id = cur.lastrowid
    conn.close()
    return task_id


def insert_zap_video(video_path: str | Path) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO t_task (task_type, zap_path) VALUES (2, ?)",
        (str(video_path),),
    )
    conn.commit()
    task_id = cur.lastrowid
    conn.close()
    return task_id


def insert_extract_video(video_path: str | Path) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO t_task (task_type, extract_video_path) VALUES (3, ?)",
        (str(video_path),),
    )
    conn.commit()
    task_id = cur.lastrowid
    conn.close()
    return task_id


def insert_extract_audio(video_path: str | Path) -> int:
    conn = get_conn()
    cur = conn.execute(
        "INSERT INTO t_task (task_type, extract_audio_path) VALUES (4, ?)",
        (str(video_path),),
    )
    conn.commit()
    task_id = cur.lastrowid
    conn.close()
    return task_id


def get_all_task():
    conn = get_conn()
    rows = conn.execute("SELECT * FROM t_task").fetchall()
    conn.close()
    return rows


def delete_task(id: int) -> bool:
    conn = get_conn()
    cur = conn.execute("DELETE FROM t_task WHERE id = ?", (id,))
    conn.commit()
    deleted = cur.rowcount > 0
    conn.close()
    return deleted


def delete_all_task() -> bool:
    conn = get_conn()
    row = conn.execute(
        "SELECT COUNT(*) AS cnt FROM t_task WHERE task_status IN ('pending', 'running')"
    ).fetchone()
    if row["cnt"] > 0:
        conn.close()
        return False
    conn.execute("DELETE FROM t_task")
    conn.commit()
    conn.close()
    return True


def select_task(id: int):
    conn = get_conn()
    row = conn.execute("SELECT * FROM t_task WHERE id = ?", (id,)).fetchone()
    conn.close()
    return row


def update_running(id: int) -> bool:
    conn = get_conn()
    cur = conn.execute(
        "UPDATE t_task SET task_status = 'running', start_time = ? WHERE id = ?",
        (int(time.time()), id),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


def update_failed(id: int, error_msg: str) -> bool:
    # 统一清洗终端控制字符（ANSI 颜色码、\r 进度覆盖），避免界面显示乱码
    error_msg = clean_error_text_short(error_msg)
    conn = get_conn()
    cur = conn.execute(
        "UPDATE t_task SET task_status = 'failed', error_msg = ? WHERE id = ?",
        (error_msg, id),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


def update_success(id: int) -> bool:
    conn = get_conn()
    cur = conn.execute(
        "UPDATE t_task SET task_status = 'success' WHERE id = ?",
        (id,),
    )
    conn.commit()
    updated = cur.rowcount > 0
    conn.close()
    return updated


# 总入口：依次初始化 t_setting 表、t_setting 默认数据、t_task 表
# 放到后台守护线程里执行，不阻塞主线程
def init_db():
    def _init():
        _init_t_setting()
        _init_t_setting_data()
        _init_t_task()

    thread = threading.Thread(target=_init, daemon=True)
    thread.start()
    # 返回后台线程，需要等待初始化完成时可以 .join()
    return thread
