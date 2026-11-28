# Colab CLI Windows 版：中文使用说明

[English README](../README.md)

这是 Google 官方 [Colab CLI](https://github.com/googlecolab/google-colab-cli) 的 Windows 移植版（`windows-port` 分支）。装好以后，你可以在自己的 Windows 10/11 电脑上用命令行申请 Colab 的 CPU、GPU（T4、L4、A100、H100 等）和 TPU，把本地脚本放到云端运行，传文件，用完再释放。

官方版只支持 Linux 和 macOS。这个分支修好了 Windows 上的凭据存储、中文编码、ssh 和自动更新等问题，所有改动见下面的[和官方版的区别](#和官方版的区别)。

---

## 1. 安装

需要先装 [uv](https://docs.astral.sh/uv/)。如果还没装，在 PowerShell 里运行：

```powershell
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
```

然后从 GitHub 安装本分支：

```powershell
uv tool install --force git+https://github.com/shangguannihuan/google-colab-cli@windows-port
colab version
```

`colab version` 能打印出版本号就说明装好了。版本号末尾的 `g` 加 7 位字符是对应的 commit，可以用来确认装的是哪一版。

**更新**：再运行一次上面的 `uv tool install --force ...` 即可。Windows 上不能用 `colab update --install`，因为正在运行的 `colab.exe` 会被系统锁住。

**卸载**：`uv tool uninstall google-colab-cli`。

## 2. 第一次登录

在**你自己的** PowerShell 窗口里运行任意一个需要联网的命令，比如：

```powershell
colab sessions
```

它会打印一个以 `To authorize colab-cli, visit this URL` 开头的链接：

1. 在浏览器打开这个链接，登录你的 Google 账号并同意授权；
2. 把页面上显示的授权码复制回终端，按回车。

登录信息保存在 Windows 凭据管理器里（名称为 `google-colab-cli`），以后不用再登录。想换账号或退出时运行 `colab logout`。

> [!NOTE]
> 登录这一步需要你手动粘贴授权码，Claude 等 AI 代理没法替你完成。请在自己的终端里做完，再让 AI 接着操作。

## 3. 快速上手

### 用免费的 CPU 试一下

```powershell
colab new -s test                 # 申请一台 CPU 机器，取名 test
"print('Hello from Colab')" | colab exec -s test
colab stop -s test                # 用完释放
```

### 用 GPU 跑脚本

```powershell
colab new -s gpu1 --gpu T4                        # 申请 T4（消耗计算单元）
colab ssh -s gpu1 -- nvidia-smi                   # 看一眼显卡
colab install -s gpu1 torch transformers          # 在云端装依赖
colab exec -s gpu1 -f train.py                    # 把本地 train.py 发到云端运行
colab download -s gpu1 /content/model.pt .\model.pt
colab stop -s gpu1
```

`colab exec -f` 会读取本地文件内容直接发给云端执行，不需要先上传。云端的工作目录是 `/content`。脚本按 UTF-8 读取，里面写中文没问题。如果要运行带中文的代码，用 `-f` 传文件，不要用管道传字符串，因为 Windows PowerShell 5.1 会把管道里的中文变成问号。

`colab ssh` 需要本机有 SSH 密钥。没有的话先运行一次 `ssh-keygen -t ed25519`，一路回车即可。

### 一条命令跑完就释放

```powershell
colab run --gpu T4 train.py --epochs 3
```

`colab run` 会自动申请机器、运行脚本、把参数传给脚本，结束后自动释放。加 `--keep` 可以保留机器。

> [!TIP]
> 只开着一个会话时，`-s` 可以省略。但同时开多个会话时，最好每条命令都写上 `-s 名字`，避免操作错机器。

## 4. 计费提醒

- CPU 会话消耗很少，免费账号也能用。GPU、TPU 和 `--high-mem` 会**按小时消耗计算单元**（compute units），从申请成功开始计费，直到 `colab stop`。
- `colab usage` 查看计算单元余额和当前消耗速度，`colab pay` 打开购买页面。
- 用完一定要 `colab stop -s 名字`。不确定有没有忘关的机器，就运行 `colab sessions` 看一下。
- `colab stop` 之后，云端的文件全部删除。需要保留的结果请先 `colab download`。

## 5. 常用命令

完整参数用 `colab <命令> --help` 查看。

### 会话管理

| 命令 | 作用 |
| --- | --- |
| `colab new -s 名字 [--gpu T4/L4/A100/H100] [--tpu v5e1/v6e1] [--high-mem]` | 申请一台云端机器 |
| `colab sessions` | 列出账号下所有正在运行的会话 |
| `colab status -s 名字` | 查看机器型号、状态等信息 |
| `colab restart-kernel -s 名字` | 重启 Python 内核（机器和文件保留） |
| `colab stop -s 名字` | 释放机器 |
| `colab url -s 名字 --open` | 在浏览器里打开这个会话 |

### 运行代码

| 命令 | 作用 |
| --- | --- |
| `colab exec -s 名字 -f 脚本.py` | 运行本地 `.py` 文件 |
| `colab exec -s 名字 -f 笔记本.ipynb` | 运行 Jupyter 笔记本，结果写回本地 `笔记本_output.ipynb` |
| `colab exec -s 名字 --timeout 0 -f 脚本.py` | 关闭“30 秒无输出就超时”的限制，适合安装、下载等慢步骤 |
| `colab run [--gpu T4] 脚本.py 参数...` | 新开机器跑完脚本后自动释放 |
| `colab repl -s 名字` | 交互式 Python |
| `colab ssh -s 名字` | 交互式 shell；`colab ssh -s 名字 -- 命令` 只运行一条命令 |

同一个会话里多次 `colab exec`，变量和 import 会保留，跟在 Colab 网页里连续运行单元格一样。

### 文件

| 命令 | 作用 |
| --- | --- |
| `colab upload -s 名字 本地文件 /content/远程路径` | 上传 |
| `colab download -s 名字 /content/远程路径 本地文件` | 下载 |
| `colab ls -s 名字 /content` | 列出云端文件 |
| `colab rm -s 名字 /content/路径` | 删除云端文件 |
| `colab edit -s 名字 /content/路径` | 用本地编辑器（`$EDITOR`）直接改云端文件 |

### 其他

| 命令 | 作用 |
| --- | --- |
| `colab install -s 名字 包名...` 或 `-r requirements.txt` | 在云端装依赖（优先用 uv） |
| `colab drivemount -s 名字` | 把 Google Drive 挂到 `/content/drive`（需要在浏览器里授权） |
| `colab auth -s 名字` | 让云端机器获得你的 GCP 权限（BigQuery、GCS 等） |
| `colab log -s 名字 -o 记录.md` | 导出这个会话的执行记录（`.ipynb`、`.md`、`.txt`、`.jsonl`） |
| `colab logout` | 退出登录 |

## 6. 在 Claude Code 里使用

仓库里附带了一个 Claude Code skill，位于 `claude/skills/colab/`。装上后可以直接用中文让 Claude 帮你申请 GPU、跑训练、取回结果。它会：

- 申请 GPU/TPU 前先问你，CPU 不问；
- 先看有没有能复用的会话，用完提醒释放；
- 用 `colab_job.py` 在云端**后台**运行长任务（训练几个小时也不会因为命令超时中断），并定期查看进度和日志。

**安装 skill**（PowerShell，在任意目录运行）：

```powershell
git clone -b windows-port https://github.com/shangguannihuan/google-colab-cli.git
Copy-Item -Recurse .\google-colab-cli\claude\skills\colab "$HOME\.claude\skills\colab"
```

**可选：会话提醒 hook**。在 `~/.claude/settings.json` 的 `hooks` 里加上下面两项后：

- 新开 Claude 会话时，Claude 会知道有哪些 Colab 机器还开着；
- 每轮对话结束时，如果有 GPU/TPU 机器还在计费，会提醒你。

把示例里的 `<用户名>` 换成你的 Windows 用户名。`python` 也可以换成你本机 Python 的完整路径，这样更稳妥：

```json
{
  "hooks": {
    "SessionStart": [
      {
        "matcher": "^(startup|resume|clear|compact)$",
        "hooks": [{ "type": "command", "command": "python \"C:/Users/<用户名>/.claude/skills/colab/scripts/session_guard.py\" start", "timeout": 10 }]
      }
    ],
    "Stop": [
      {
        "hooks": [{ "type": "command", "command": "python \"C:/Users/<用户名>/.claude/skills/colab/scripts/session_guard.py\" stop", "timeout": 10 }]
      }
    ]
  }
}
```

如果 `settings.json` 里已经有别的 hooks，要把这两项合并进去，不要整段覆盖。

**后台任务脚本**也可以自己手动用：

```bash
J="python $HOME/.claude/skills/colab/scripts/colab_job.py"
$J start -s gpu1 -j train1 --upload ./train.py -- python train.py --epochs 3
$J wait  -s gpu1 -j train1 --timeout 540 --tail 30   # 退出码 124 表示还在跑
$J logs  -s gpu1 -j train1                           # 查看日志
$J kill  -s gpu1 -j train1                           # 停止任务
```

## 7. 网络与代理

这一版在申请机器时，如果遇到 SSL 断开、连接被重置、读取超时或 502/503/504，会自动重试。重试前会先确认机器是否已经分配成功，不会重复申请、重复扣费。可以用环境变量调整重试：

| 环境变量 | 默认值 | 作用 |
| --- | --- | --- |
| `COLAB_CLI_ASSIGN_RETRIES` | `3` | 重试次数 |
| `COLAB_CLI_RETRY_BACKOFF` | `10` | 第一次重试前等待的秒数，之后每次翻倍 |
| `COLAB_CLI_REQUEST_TIMEOUT` | — | 单个请求的超时秒数 |

如果你用 Clash Verge 等代理工具的 TUN 模式，并且仍然频繁断连，可以让 colab 直接走代理端口（端口号以你的代理设置为准）：

```powershell
$env:HTTPS_PROXY = "http://127.0.0.1:7897"
colab new -s gpu1 --gpu L4
```

这只对当前 PowerShell 窗口有效。想一直生效，就把 `HTTPS_PROXY` 加到系统的用户环境变量里。

## 8. 常见问题

| 现象 | 原因和处理 |
| --- | --- |
| 命令打印 `To authorize colab-cli, visit this URL` | 还没登录或登录已失效，按[第 2 节](#2-第一次登录)重新登录 |
| `colab new --gpu X` 返回 400 | 账号没有这种 GPU 的额度或权限，换 `--gpu T4` 或先用 CPU |
| 401 / 403 | 登录失效或权限不足：`colab logout` 后重新 `colab sessions` 登录。和 `colab auth` 无关 |
| `Session not found` / 404 | 云端机器已被回收，`colab sessions` 确认后重新 `colab new`，原来的文件已经没了 |
| `colab exec` 30 秒后超时 | 代码超过 30 秒没有输出。加 `--timeout 0`，或改用后台任务 |
| 内核卡死 | `colab restart-kernel -s 名字`，机器和文件都会保留 |
| 输出里中文是乱码 | 本版在输出被管道或重定向时统一用 UTF-8；如需其他编码，设置 `PYTHONIOENCODING` |
| `colab ssh` 报找不到 ssh | 在“设置 → 系统 → 可选功能”里安装 **OpenSSH 客户端** |
| 脚本里的 shebang（`#!/usr/bin/env -S colab run`）不生效 | Windows 不支持 shebang，直接运行 `colab run 脚本.py` |

## 和官方版的区别

| 问题 | 本分支的处理 |
| --- | --- |
| Windows 凭据管理器单条只能存 1280 个字符，OAuth token 存不下 | 自动拆成多条存储（`oauth_token`、`oauth_token.0`、`oauth_token.1`……），`colab logout` 会一并删除 |
| 默认按 GBK 读写文件，中文脚本和配置出错 | 脚本、配置、会话文件统一按 UTF-8 读写，脚本带 BOM 也能读 |
| 输出被管道捕获时按 GBK 编码，AI 代理读到乱码 | 输出被重定向时改用 UTF-8 |
| Git Bash 里会调用 Git 自带的 ssh，导致 `colab ssh` 失败 | 优先使用 Windows 自带的 `%SystemRoot%\System32\OpenSSH\ssh.exe` |
| `colab edit` 的临时文件在 Windows 上打不开 | 改为使用临时目录 |
| `colab update` 识别不出 uv 安装路径 | 已修复；但升级仍需手动运行 `uv tool install` |
| 申请 GPU 时网络断开直接失败 | 自动重试，并先确认是否已分配，避免重复申请 |

设置、会话记录和日志保存在 `%USERPROFILE%\.config\colab-cli\`。

本分支会持续维护，官方有重大更新时再合并过来。

## 许可与隐私

代码沿用官方的 Apache 2.0 许可。使用本工具即表示同意 Colab 的[服务条款](https://research.google.com/colaboratory/tos_v6.html)和 [Google 隐私权政策](https://policies.google.com/privacy)。
