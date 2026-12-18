import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).resolve().parent.parent / "db.sqlite3"


def get_conn():
    return sqlite3.connect(DB_PATH)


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
    pass


#
# _init_t_setting_data 初始化t_setting 的字段数据,也就是给一个默认值
#
def _init_t_setting_data():
    pass


# 私有变量
_task_type = {1: "视频下载", 2: "视频压缩", 3: "分离视频", 4: "分离音频"}

import sqlite3
from pathlib import Path


DB_PATH = Path(__file__).resolve().parent.parent / "db.sqlite3"


def get_conn():
    return sqlite3.connect(DB_PATH)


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
    pass


#
# _init_t_setting_data 初始化t_setting 的字段数据,也就是给一个默认值
#
def _init_t_setting_data():
    pass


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
    pass


# 看看有没有任务超时的！
# 这里只要看看状态为running 就ok了！
def worker_listener():
    pass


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
# 9.update_runing(id:int) 通过id去改运行状态为runing
# 10.update_failed(id:int, error_msg :str) 通过id去改运行状态为failed ,同时写入error_msg
# 11.update_success(id:int) 通过id去改运行状态为success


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
# 9.start_time : 开始时间，过期时间去t_setting的timeout字段看,要在后台开启一个线程每30s看看有没有任务超时的，超时后tast_type 改为 failed ，失败原因改为 超时
#
def _init_t_task():
    pass


# 看看有没有任务超时的！
def worker_listener():
    pass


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
