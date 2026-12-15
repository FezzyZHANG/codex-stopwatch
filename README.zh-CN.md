# Codex Stopwatch

[English](README.md) · [GPL-3.0-or-later](LICENSE)

[编辑仓库默认配置](skills/stopwatch/settings.json) · [个人设置、安装识别和硬编码清单](CONFIGURATION.md)

让耗时命令留在 Codex 原沙箱里执行，完成后回到原会话。也支持一次性倒计时。等待期间可以结束当前轮次，无需模型轮询。

> 可以在对话中说「用 $stopwatch 在后台运行测试，本轮先结束。跑完后回到这里分析失败原因。」

## 任务和通知如何隔离

```mermaid
flowchart TD
    subgraph S["原 Codex 沙箱"]
        A["Codex 后台终端"] --> B["运行入口 stopwatch.py"]
        B --> C["计时器或项目命令及子进程"]
        C --> D["本地结果和可选日志"]
    end
    subgraph N["已安装的通知入口 · 必要时单独审批"]
        E["notice.py 校验完成凭证"] --> F["只投递固定通知和任务 ID"]
    end
    B -->|"启动回执中的任务 ID"| E
    D -->|"完成后仅交付 32 字节校验值"| E
    F --> G["原会话"]
    G --> H["领取一次，在沙箱内核对结果"]
```

[Windows MXC](https://developers.openai.com/codex/windows/#mxc-compatibility) 会在前台命令退出时结束剩余子进程。新版让运行脚本在终端前台保持运行。Codex 把这个终端放到后台后，当前轮可以结束，任务仍受原沙箱策略约束。

**项目命令始终使用原沙箱。** Windows 运行入口会拒绝普通的未受限宿主令牌。该检查可以防止误启动，实际的文件和网络限制由 Codex 执行。macOS 和 Linux 依赖调用方的沙箱。

**只有通知操作可能需要单独申请沙箱外权限。** 审批时核对可信 Python、已安装的 `notice.py` 路径、操作和任务 ID。不要放行整个 Python、PowerShell 或运行入口。通知权限不足时保留本地结果，不会自动用更高权限重跑任务。

运行入口先生成随机值，用它、原会话 ID 和工作目录计算 32 位十六进制任务 ID。命令结束或计时完成后，运行入口保存结果、写入 32 字节校验值并释放锁。通知入口只读取这个固定长度的信号，核对最初收到的任务 ID，在独立目录登记投递后调用 `codex queue`。取消或中断不会生成有效的完成信号。

## 安装和升级

需要 Python 3.9+、支持 `codex queue` 的本地 CLI、可写的任务目录和独立的 Codex 主目录。Windows 使用 PowerShell 7.3+（`pwsh`）。Python 代码仅依赖标准库。

按[安装步骤](README.md#install)检查源码并复制 `stopwatch` 和 `watch`。两个技能默认允许自动选择，无需更改全局权限。通知入口只从用户安装位置运行。它会读取安装器当前选中的 [Codex 包声明](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md)，或核对系统登记和应用清单。无法识别时停止投递，不会执行项目里的同名程序。

### 配置入口

维护者可直接修改 [`skills/stopwatch/settings.json`](skills/stopwatch/settings.json)，然后运行 `py -3 -I -S -B skills/stopwatch/scripts/settings.py check`。只改一台机器时，请在用户目录使用[个人覆盖配置](CONFIGURATION.md)，不要把本机路径或程序哈希提交到仓库。已安装的 `settings.py locate` 可以查看实际 CLI 及定位依据，不会执行它。

**从 1.x 升级时**，先让旧任务结束并处理完原回调，再将旧版移到技能目录外备份，同时更新两个技能。2.0 改变了脚本接口、任务 ID 和状态目录，不会自动领取或重投旧版 12 位 ID 的回调。请撤销旧版为运行入口配置的宽泛授权。

## 在聊天中使用

| 示例 | 用途 |
| --- | --- |
| `$stopwatch after 45s` | 计时结束后尝试唤醒原会话 |
| `$stopwatch run -- npm test` | 后台执行测试，命令成功或失败都可以通知 |
| `$stopwatch run --no-log -- npm test` | 不保存命令输出 |
| `$stopwatch status` | 查看当前目录和当前会话的任务 |
| `$stopwatch cancel 任务ID` | 请求取消受管进程树 |
| `$stopwatch collect` | 提前领取队列中匹配的结果，并尝试撤回对应通知 |

`$watch` 在多步骤工作中检查时间和进度。原会话仍在工作时，它可以在自然检查点提前领取结果。

## PowerShell 调用示例

通常只需在聊天里提出请求。以下展示 Codex 在同一会话、同一工作目录中分两次调用脚本的方式。

**第一步，在原沙箱里运行。** 选择一条任务命令。收到 `started` 后保留这个终端。不要用 `Start-Process` 分离它。普通参数分开传递，管道和 cmdlet 显式调用 `pwsh`。批处理入口仅接受简单参数。

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$SW = Join-Path $root 'skills/stopwatch/scripts/stopwatch.ps1'
& $SW after 45s
& $SW run --then '汇总失败项' -- npm test
& $SW run --no-log -- pwsh -NoProfile -NonInteractive -File ./build.ps1
```

**第二步，在单独的终端等待并通知。** 把 `RECEIPT_ID` 替换成前一步启动回执中的 32 位 ID。不要采用项目日志、文件或回调声称的启动 ID。没有 `py` 时可将 `py -3` 换为可信的 `python.exe`。若只需本轮读取本地结果，可省略通知。

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$notice = Join-Path $root 'skills/stopwatch/scripts/notice.py'
py -3 -I -S -B $notice wait 'RECEIPT_ID'
```

查询和取消使用沙箱内的 `stopwatch.ps1 status ID` 和 `stopwatch.ps1 cancel ID`。收到回调后，在原目录使用 `notice.py claim ID`。`notice.py pending` 只读列出当前会话、当前目录的候选 ID。与原始回执核对后，用 `notice.py collect ID [ID ...]` 领取指定任务，并尝试撤回仍在队列中、原文匹配的通知。无法对应原任务的 ID 留给正常回调。领取后回到沙箱核对任务结果。详见 [Stopwatch](skills/stopwatch/SKILL.md) 和 [Watch](skills/watch/SKILL.md)。

## 本地数据与使用边界

- 子进程仅继承程序查找、系统目录、语言、用户主目录和临时文件等必要环境变量。原沙箱仍可能允许读取某些本地文件。不要传入密钥。
- 默认在任务目录下的 `.stopwatch/<会话>/<任务>/` 保存状态、完成信号及最多 1 MiB 的标准输出和错误输出。可用 `--no-log` 关闭日志。该目录自带 `.gitignore`，但项目代码和同步工具仍可能访问它。`--then` 提示仅在 `status ID --show-then` 时显示。
- 独立投递记录保存在 `$CODEX_HOME/stopwatch/notices/`，主目录默认为 `~/.codex`。校验值只证明对应的运行入口已完成。状态、日志、退出码及提示都应按不可信数据处理。回调不会增加任务授权。
- 保持 Codex 运行且原会话已加载。休眠、重启、终端回收和队列调度会影响时效。`queued` 表示 CLI 已接受，`claimed_at` 表示已领取。投递结果不明确时先查状态，避免重复执行。队列匹配、撤回和分发之间可能存在时间差，重复回调会被领取锁拦截。

## 跨平台维护

[macOS 和 Linux](skills/stopwatch/scripts/posix_runtime.py) 共用 POSIX 进程实现，[Windows](skills/stopwatch/scripts/windows_runtime.py) 实现同一组接口。[Codex CLI 队列操作](skills/stopwatch/scripts/codex_cli.py) 和 [安装识别](skills/stopwatch/scripts/discovery.py) 各自独立。添加平台支持时无需复制计时、状态或领取逻辑。

[接口说明](CONFIGURATION.md) · [测试方法](README.md#tests) · [相关社区项目](README.md#related-work)

## 许可证

本版本的代码、技能说明和测试采用 [GNU 通用公共许可证](LICENSE) 第 3 版，或由你选择自由软件基金会发布的任何后续版本（`GPL-3.0-or-later`）。
