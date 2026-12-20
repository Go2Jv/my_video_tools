# my-videos-tool

一个跑在自己电脑上的视频小工具：下载、压缩、分离视频、分离音频，四件事全包了。

界面是 pywebview 套原生 HTML/CSS/JS 写的，没有 Electron 那几百兆的体重，也没有登录、会员、广告和“请升级到尊享版”的弹窗。因为就自己用，所以怎么顺手怎么来。

## 这玩意儿能干啥

- **视频下载**：粘贴链接就下（支持一次贴多行），清晰度可选 360p / 720p / 1080p / 1440p / 2160p，还能选从哪个浏览器偷 Cookies
- **视频压缩**：重新编码成 H.264 / AAC 的 MP4，画质三档（CRF 18 高画质 / 23 均衡 / 28 小体积），速度九档（ultrafast 一路到 veryslow，选 veryslow 就去泡杯茶吧）
- **分离视频**：留画面去声音，纯流拷贝，不重新编码（所以快得一批）
- **分离音频**：留声音去画面，同样无损拷贝
- **任务队列**：按状态筛选、展开看失败原因、单条重试、打开输出目录、删除、一键清理。任务列表不是纯文本 log，能看的那种
- **设置**：保存目录、默认选项、超时、FFmpeg 路径、Cookies、代理、运行环境检测 + 一键更新依赖。改完自动保存，没有「保存」按钮，不用惦记
- **CLI**：`cli/vtool.py`，给命令行和 agent 用的，一条命令搞定四件事

## 开吃之前先备料（环境要求）

- Python >= 3.12（用 [uv](https://docs.astral.sh/uv/) 管依赖，真香）
- 下面这几样得你自己装，程序不越俎代庖（只负责检查，然后可怜巴巴地告诉你“未安装”）：
  - **FFmpeg / ffprobe**：压缩、分离、下载后合并音视频全靠它，大总管
  - **yt-dlp**：下载主力，已经作为 Python 依赖装在项目里了
  - **deno**：YouTube 那帮站的 JS 挑战要用到它
  - **uv**：更新 yt-dlp 的时候用它（`uv lock --upgrade-package yt-dlp && uv sync`）

装没装？打开「设置 → 运行环境」一看便知：绿点 = 能用，红点 = 未安装。缺东西的时候对应功能顶上还会飘一条红字，想假装没看见都不行，提交也会被拦住 😌

FFmpeg 比较特殊：可以在「设置 → 高级设置 → FFmpeg 路径」里手动点选 `ffmpeg` 可执行文件；yt-dlp / deno 就老老实实装好、加进系统 PATH，回来点一下「重新检测」就行。

想要设置页一键更新依赖的话，还需要个包管理器（装了更好，不装也能用）：

- macOS：Homebrew（就是那个 `brew`）
- Windows：scoop / chocolatey / winget 任选

## 安装：其实就几步

### 0. 安装 uv

- macOS：`brew install uv`（或者看 [uv 官方安装方式](https://docs.astral.sh/uv/getting-started/installation/)）
- Windows：`powershell -c "irm https://astral.sh/uv/install.ps1 | iex"`
- Linux：`curl -LsSf https://astral.sh/uv/install.sh | sh`

### 1. 安装 FFmpeg 和 deno

这俩是外部命令，得自己动手：

**macOS（Homebrew）**

```bash
brew install ffmpeg deno
```

**Windows**

```powershell
winget install Gyan.FFmpeg
winget install DenoLand.Deno
# 或者用 scoop
scoop install ffmpeg deno
# 或者用 chocolatey
choco install ffmpeg deno
```

Windows 装完之后，命令行里能跑 `ffmpeg -version` / `deno --version` 就万事大吉。要是找不到，把那俩目录加进系统 Path。**注意**：改完 Path 回程序里点「设置 → 运行环境 → 重新检测」就行，不用重启程序（程序自己会去注册表里重新捞一遍 Path，贴心吧）。或者干脆在「设置 → 高级设置 → FFmpeg 路径」里直接指到 `ffmpeg.exe`。

### 2. 拉代码 + 安装依赖

```bash
git clone <你的仓库地址>
cd my_videos_tool
uv sync
```

`uv sync` 会变出一个 `.venv`，顺手把 `pywebview`、`yt-dlp`、`flask` 等装好（Windows 上还会多装个 `pythonnet`）。

### 3. 启动

```bash
uv run main.py
```

或者用虚拟环境直接跑：

```bash
# macOS / Linux
.venv/bin/python main.py
# Windows
.venv\Scripts\python main.py
```

第一次启动会自动在项目目录下建好数据库 `db.sqlite3`（里面有 `t_setting`、`t_task` 两张表）和四个默认目录：`videos/`、`zip_videos/`、`extract_videos/`、`extract_audios/`。你什么都不用管。

### 4. 更新 yt-dlp（这件事真的很重要）

yt-dlp 的更新频率跟我换头像差不多——站点规则一改它就得发新版。所以建议有事没事更新一下：

```bash
# 方式一：uv（推荐，顺手把 pyproject / uv.lock 和虚拟环境一起同步了）
uv lock --upgrade-package yt-dlp && uv sync

# 方式二：直接用包管理
uv pip install -U yt-dlp
```

懒人的话，直接「设置 → 运行环境」点 yt-dlp 那行的「更新」按钮：程序会先问一下 PyPI 最新版是多少，比一比，一样就告诉你「已是最新版本」，不一样才真动手（更新完记得重启程序让它生效，程序重启比人快多了）。

## 为什么不做 exe / dmg 安装包？

因为 yt-dlp 更新太勤了，打包纯粹给自己找不痛快。

- **yt-dlp 说变就变**：它靠的是各个视频网站的私有规则，网站今天改个接口，明天 yt-dlp 就得发新版。要是把它塞进 exe / dmg，用户每次更新都得把整个安装包重新下一遍，几百兆，图啥？现在用 Python 包（`yt-dlp` 装在 `.venv` 里），一条命令、或者设置页点一下「更新」就升级完了，香。
- **打包反而更麻烦**：这个项目用 pywebview，Windows 上跑的是系统自带的 Edge WebView2，macOS 上是 WKWebView，根本不用自带浏览器内核。打包成 exe / dmg 还得折腾签名、体积、权限那一堆事，纯属反向优化。
- **给 agent 用很方便**：项目自带 `cli/vtool.py`，`python cli/vtool.py ...` 直接就干，不需要安装步骤，agent 看了都说好。
- **这是本地个人项目**：不打算分发给普通用户，打包、签名、公证这些维护成本能省就省。

## 仓库里不包含视频文件

`videos/`、`zip_videos/`、`extract_videos/`、`extract_audios/` 和 `db.sqlite3` 都是本地运行产生的数据和缓存，已经写进 `.gitignore`，不会提交到仓库。
下载、压缩、分离出来的文件只存在你自己的电脑上——仓库干干净净，没有几百兆的大文件在里面蹲着。

## 桌面客户端：怎么用

### 主界面

- 顶栏四个标签页：视频下载 / 视频压缩 / 分离视频 / 分离音频
- 输入链接 / 选好文件之后，按 **回车** 直接开干；也可以先「添加」，或者一次粘多行，攒成清单了再一起批量提交
- 下方是任务队列：
  - 点文件名 → 打开文件所在位置（下载任务点链接 → 打开下载目录）
  - 失败的任务点「查看错误」展开看具体原因（错误信息已经清洗过 ANSI 颜色码，不会乱码）
  - 每行右侧：重试、打开输出目录、删除
  - 顶部：全部 / 进行中 / 已完成 / 失败 四档筛选，外加一个「一键清理」

### 设置（右上角那个「设置」）

- **运行环境**：FFmpeg / yt-dlp / deno / uv 各自版本号和路径一目了然。没装就显示「未安装」；「重新检测」按钮点一下重新探测；FFmpeg / yt-dlp / deno 每行有「更新」按钮——先比版本，已是最新就提示，有新版本才动手
- **保存目录**：分别管视频下载 / 视频压缩 / 分离视频 / 分离音频的存放位置。路径框是只读的，点「更改」用系统对话框选，旁边的小图标可以直接在文件管理器里打开该目录
- **默认选项**：下载清晰度、下载浏览器、压缩质量 CRF、压缩速度 preset（主界面里单次切的那几个选项只影响本次提交，不改默认值）
- **任务**：任务超时（秒，最小 5 秒，默认 600）、完成后自动打开输出目录
- **全局命令**：点「一键安装」，就会在 `~/.local/bin` 里生成 `vtools`（打开可视化界面）和 `vtools_cli`（命令行）两个启动脚本，并把这个目录加进 PATH——macOS 写进 shell 配置文件（`~/.zshrc` 之类），Windows 写进用户环境变量（注册表 HKCU\Environment\Path，并广播让新终端识别）。新开一个终端后，直接敲 `vtools` 就能开界面，敲 `vtools_cli` 就能用命令行，不用再 `python cli/vtool.py` 了。装好之后旁边会出现「一键卸载」，随时可以删掉脚本并把 PATH 里加的那行清理干净
- **高级设置**：FFmpeg 路径、Cookies 文件、代理地址、账号密码（预留字段，未来可能有用）
- **恢复默认设置**：要二次确认，防止手滑
- 所有设置改完自动保存；`⌘S / Ctrl+S` 会把还在防抖中的输入立刻提交

### 几个小规则

- 任务状态只有四种：`pending` / `running` / `success` / `failed`（没有「快好了」这一档，别找了）
- 运行中的任务超过「任务超时」时间，后台线程会把它标成失败，原因写「超时」
- 每个链接 / 每个文件各生成一条任务记录，互不打扰

## 命令行（CLI）

`cli/vtool.py` 给命令行和 agent 用的，结果直接打印在终端，不写任务表（不掺和那些热闹）。
在「设置 → 全局命令」里点过「一键安装」之后，可以直接用 `vtools_cli` 代替 `python cli/vtool.py`，用 `vtools` 打开桌面界面。

```bash
python cli/vtool.py -h | --help        # 看帮助
python cli/vtool.py --setting          # 看当前设置
python cli/vtool.py --type <1-4> --src <目标> [--dst <目的地>]
```

| 参数 | 说明 |
| --- | --- |
| `--type` | 任务类型：`1` 视频下载、`2` 视频压缩、`3` 分离视频、`4` 分离音频 |
| `--src` | type 1：视频链接（http/https）或每行一个链接的 `.txt` 文件；type 2/3/4：视频文件路径或包含视频文件的目录 |
| `--dst` | 保存目录（相对当前目录或绝对路径）；不填就用设置里对应类型的默认目录 |
| `--setting` | 看当前设置 |
| `-h`, `--help` | 看帮助 |

来几个例子，照抄就能用：

```bash
python cli/vtool.py --type 1 --src https://www.bilibili.com/video/BV1XggH63EPZ/
python cli/vtool.py --type 1 --src urls.txt --dst ./downloads
python cli/vtool.py --type 2 --src videos/a.mp4 --dst ./zapped
python cli/vtool.py --type 3 --src videos/
python cli/vtool.py --type 4 --src videos/a.mp4 --dst /tmp/audios
```

- 清晰度、浏览器、压缩质量、压缩预设这些选项，读的是设置里的默认值
- 成功 / 失败信息和输出文件路径都直接打印在终端；有失败时退出码 1，全部成功 0

## 目录结构

```
my_videos_tool/
├── main.py                     # 桌面客户端入口（pywebview + Api 接口）
├── ui/index.html               # 单文件界面（HTML + CSS + JS，纯原生）
├── cli/vtool.py                # 命令行入口（供 agent 使用）
├── db/
│   ├── db.py                   # t_setting / t_task 建表、任务 CRUD、超时监听
│   └── setting.py              # 设置读写（含默认选项、环境信息）
├── ffmpeg_service/
│   ├── zap_videos.py           # 视频压缩
│   ├── extract_video.py        # 分离视频
│   └── extract_audio.py        # 分离音频
├── ytdlp_service/
│   └── video_download_service.py  # 视频下载
├── platform_utils.py           # 跨平台工具（子进程参数、ffmpeg 路径、错误文本清洗、全局命令安装/卸载）
├── db.sqlite3                  # SQLite 数据库（首次运行自动创建）
├── videos/                     # 默认下载目录
├── zip_videos/                 # 默认压缩目录
├── extract_videos/             # 默认分离视频目录
└── extract_audios/             # 默认分离音频目录
```

## 数据库那点事

- `t_setting`：全局设置，永远只有 1 条记录（`id = 1`，用 `CHECK (id = 1)` 钉死了，想多放一条都没门）
  - 主要字段：`ffmpeg_path`、各类型保存目录（`download_path` / `zap_path` / `extract_video_path` / `extract_audio_path`）、`timeout`、`auto_open_output`、`download_resolution`、`download_browser`、`zap_crf`、`zap_preset`、`cookies_path`、`proxy_url`、`username`、`password`、`updated_at`、`uv_path`、`platform`
  - 旧版本的数据库启动时会自动补列（`ALTER TABLE` 自己动手，不用你操心）
- `t_task`：任务记录，字段：`id`、`task_type`(1-4)、`task_status`、`download_path`、`zap_path`、`extract_audio_path`、`extract_video_path`、`error_msg`、`start_time`

## 跨平台

- macOS / Windows / Linux 都能跑
- Windows 下：
  - FFmpeg 可以放在 `Microsoft\WinGet\Links`、`Program Files\ffmpeg\bin`、`C:\ffmpeg\bin` 这些常见位置，或者在设置里直接指定 `ffmpeg.exe`
  - 改完系统 Path，回设置里点「重新检测」就生效（不用重启，是真的）
  - 依赖更新支持 scoop / chocolatey / winget
  - 调子进程不会弹出黑乎乎的控制台窗口
- macOS 下依赖更新走 Homebrew；Safari 选项只有 macOS 能用（Windows 上选了会被请回 Chrome）

## 常见问题（附送一些唠叨）

**Q：设置里改了保存目录，怎么输出还是老地方？**
每次执行任务前都会从 `t_setting` 读最新的目录，改完当场生效。如果还是老地方……那你再检查一下是不是改错了目录？😏

**Q：下载失败，错误原因乱码？**
错误信息入库前已经把终端控制字符（ANSI 颜色码之类）洗掉了；旧任务里如果还有乱码，重新跑一遍就行。

**Q：任务一直显示进行中？**
超过「任务超时」会被后台线程标记为失败（原因：超时），之后点重试即可。后台线程每 30 秒醒一次，比打工人还准时。

**Q：怎么确认 FFmpeg 活着？**

```bash
ffmpeg -version
ffprobe -version
```

能打印版本号就活着。

**Q：这个工具会上传我什么数据吗？**
不会。全本地，SQLite 数据库就躺在你的项目目录里，没人看，也没人想偷看你下载的视频。

---

## 最后，正经的（好吧，也没那么正经）

**⚠️ 警告：请不要把这个工具用于任何违法犯罪用途。**

千万不要这样搞啊：

- 千万不要用它搬运 YouTube 视频，然后用 Subtitle Edit 的 ASR 生成字幕，再用 TTS 朗读，最后发到 B 站和抖音
- 也千万不要下载 Pornhub 的视频，然后拿 Cloudflare 的免费 CDN / S3 存储做生意，搞什么黑产
- 如果真的这样搞了，也千万不要去海外办一张 no-KYC 的 Visa，用现金充值后去 Proton Mail 注册一个匿名邮箱，再去 Tello 买一个美国手机号，然后去 Trust Wallet 搞一个钱包

**千万不要这样搞啊！嘿嘿 😏**

本项目仅供个人学习、研究与本地使用，请遵守你所在地区的法律法规以及各视频平台的服务条款。真要搞事，别用这个工具，它只是帮你压压视频、分分音频的小玩意儿。
