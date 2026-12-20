# Codex Stopwatch

[English](README.md) · [安装和升级](#安装和升级) · [配置说明](CONFIGURATION.md) · [发布版本](https://github.com/FezzyZHANG/codex-stopwatch/releases) · [GPL-3.0-or-later](LICENSE)

> **Codex原生的后台任务支持不好用？来试试Stopwatch吧！**

## 1. 测试跑两小时，回来直接看失败原因

```text
Agent  ├── 启动 ──┤.......... 模型空闲 ..........┬─── 定位失败原因 ───┤
Tests  ├────── npm test · 2h ───────┤── 已入队 ──┘
```

「用 `$stopwatch run -- npm test` 跑完整套测试，启动后就结束本轮。跑完后，结合刚才的改动，查清第一个失败用例的原因。」

后台终端继续跑，模型不用轮询。Codex 收到通知后就能在原会话接着分析，你也不用回来再问一句「跑完了吗？」

## 2. 两个任务并行跑，当前轮一次看完结果

```text
Agent  ├───────────── 审查迁移代码 ──────────────┬─── 对照 A 和 B ────┤
A      ├─ 构建 · 1h ──┤───────── 已入队 ─────────┤
B      ├─────── 集成测试 · 2h ───────┤─ 已入队 ──┘
```

如果两个任务结束时 Codex 还在审查代码，**Watch** 可以在下一个进度检查点一起领取结果，撤回对应通知。构建和测试有没有暴露同一个问题，这一轮就能分析。

## 3. 四小时后查一次部署，会话卸载了也能尝试恢复

```text
Agent  ├── 启动 ──┤......... 会话已卸载 .........┬───── 检查部署 ─────┤
Timer  ├──────── after 4h ────────┤── --resume ──┘
```

「用 `$stopwatch after 4h`，四小时后检查一次预发布环境。」计时结束时，Stopwatch 调用一次 `codex queue --resume`。如果原会话已卸载，本地守护进程会尝试恢复它。需要每天定时巡检时，用 Codex Automations。

## 4. 额度快用完了？先记下进度，重置后接着重构

```text
Agent  ├── 记录进度 ───┤....... 模型空闲 ........┬───── 继续重构 ─────┤
Timer                  ├────── after 125m ───────┘
```

「我看了下，5 小时额度还有两小时重置。先记下哪些模块已迁移、哪些测试还没过，用 `$stopwatch after 125m` 定个时，然后结束本轮。回来后，从第一个失败的测试接着查。」

趁还有额度时设好计时器。这里的 125 分钟给重置留了 5 分钟余量。Stopwatch 只按你指定的时间投递一次通知，不监控额度，到时仍受限也不会自动重试。

*以上时间均为示例，线段长度不代表实际耗时。* 请保持 Codex 运行。计时器和通知器需要持续运行，恢复会话还需要可用的本地守护进程。入队成功不保证启动新一轮。[投递与恢复](#投递与恢复) · [取消任务](#查询和取消任务)

## 任务和通知如何隔离

```mermaid
flowchart LR
    A["沙箱内运行任务"] --> B["本地保存状态和限长日志"]
    B -->|"完成凭证"| C["已安装的通知器"]
    C -->|"固定通知和任务 ID"| D["原会话队列"]
    D --> E["Watch 在当前轮提前领取"]
    D --> F["Codex 在新一轮接手"]
```

原生后台终端并行跑命令，原生队列投递消息。Stopwatch 用任务 ID 和可核验的完成信号把结果带回原会话。即使测试输出了一千行，队列里也只会收到以 `[stopwatch:任务ID]` 开头的固定通知，不夹带日志或后续提示。Codex 凭 ID 在原沙箱中查看退出码和相关日志。领取时会加锁，同一任务只能成功领取一次。

**需要沙箱外权限时，只批准已安装的通知器。** 核对 Python、脚本绝对路径、工作目录、操作和任务 ID。例如，允许 `notice.py wait 任务ID` 投递一次通知，测试命令仍然使用原来的权限。拒绝通知后，测试仍可在本地完成。不要放行整个 Python、PowerShell 或运行入口。

<details>
<summary>完成凭证如何工作</summary>

运行入口在 Codex 后台终端的前台执行，维持原有沙箱。[Windows MXC](https://developers.openai.com/codex/windows/#mxc-compatibility) 可能在前台命令退出时停止其子进程。Windows 运行入口会拒绝普通的未受限宿主令牌。macOS 和 Linux 依赖调用方的沙箱。

运行入口用 SHA-256 把 32 字节随机值、会话 ID 和规范化的工作目录绑定成任务 ID。命令成功或失败后，它先保存结果，再将随机值写入加锁的信号文件。通知器核对最初的任务 ID，记录投递尝试后才调用队列。取消或中断不会产生有效凭证。凭证能证明运行入口已完成，具体结论仍需核查原始结果。

</details>

## 安装和升级

需要 Python 3.9+、支持 `codex queue --resume` 的 **Codex CLI 0.166.0 或更高版本**、可写的任务目录和独立的 Codex 主目录。Windows 使用 PowerShell 7.3+（`pwsh`）。Python 代码仅依赖标准库。

按[安装步骤](README.md#install)检查源码并复制 `stopwatch` 和 `watch`。两个技能默认允许自动选择，无需更改全局权限。通知入口只从用户安装位置运行。它会读取安装器当前选中的 [Codex 包声明](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md)，或核对系统登记和应用清单。无法识别时停止投递，不会执行项目里的同名程序。

复制时请保留每个技能的完整目录，包括 `references/`。只需检查进度时，点名 `$watch` 即可。有匹配的任务回执时才需要[提前领取指南](skills/watch/references/pickup.md)。托管任务时，`$stopwatch` 按需读取[本地执行](skills/stopwatch/references/local.md)或[跨轮唤醒](skills/stopwatch/references/wake.md)指南。已有任务和配置分别见[任务管理](skills/stopwatch/references/manage.md)和[设置](skills/stopwatch/references/settings.md)。

### 配置入口

维护者可直接修改 [`skills/stopwatch/settings.json`](skills/stopwatch/settings.json)，然后运行 `py -3 -I -S -B skills/stopwatch/scripts/settings.py check`。只改一台机器时，请在用户目录使用[个人覆盖配置](CONFIGURATION.md)，不要把本机路径或程序哈希提交到仓库。已安装的 `settings.py locate` 可以查看实际 CLI 及定位依据，不会执行它。

**从 1.x 升级时**，先让旧任务结束并处理完原回调，再将旧版移到技能目录外备份，同时更新两个技能。2.x 改变了脚本接口、任务 ID 和状态目录，不会自动领取或重投旧版 12 位 ID 的回调。请撤销旧版为运行入口配置的宽泛授权。

## PowerShell 调用示例

通常只需在聊天里提出请求。有 Code Mode 时，Codex 可以在一次工具调用里启动两个独立终端，否则分两次调用。两个终端使用同一会话和工作目录。macOS 和 Linux 见 [Shell 示例](README.md#run-a-job)。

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

## 查询和取消任务

在聊天里用 `$stopwatch status` 找到任务，再用 `$stopwatch cancel 任务ID` 请求取消。已发送的通知无法通过取消撤回。

查询和取消使用沙箱内的 `stopwatch.ps1 status ID` 和 `stopwatch.ps1 cancel ID`。收到回调后，在原目录使用 `notice.py claim ID`。`notice.py pending` 只读列出当前会话、当前目录的候选 ID。与原始回执核对后，用 `notice.py collect ID [ID ...]` 领取指定任务，并尝试撤回仍在队列中、原文匹配的通知。无法对应原任务的 ID 留给正常回调。领取后回到沙箱核对任务结果。详见 [Stopwatch](skills/stopwatch/SKILL.md) 和 [Watch](skills/watch/SKILL.md)。

## 投递与恢复

每个通过校验的任务只调用一次 `codex queue --resume`。通知器不探测版本，不回退到旧命令，失败或结果不明时也不重发。原会话已卸载时，[恢复操作](https://github.com/openai/codex/pull/57232)依赖能访问该会话的本地守护进程。休眠、重启、终端回收和队列调度都可能影响投递，退出应用后无法保证收到消息。

| `status ID` 字段 | 含义 |
| --- | --- |
| `resume_requested=true` | 此次投递请求了恢复会话。 |
| `delivery=queued` | CLI 已接受消息，原会话可能还没有读取。 |
| `active_writer=true` | 消息已入队，另一个进程持有会话写入权，守护进程未能接管。 |
| `claimed_at` | 任务已被领取，后续分析是否完成请看原会话。 |

在 macOS 桌面端实测中，原进程在下一轮消费了通知。[空闲的终端客户端](https://github.com/openai/codex/issues/63991)则可能让消息继续排队。只有 CLI 成功退出、入队回执和写入权冲突警告都精确匹配原会话时，通知器才将这条 `-32600` 警告视为预期情况。有其他诊断信息时仍保留 `warning=true`。

如果投递超时或结果不明，先查 `status ID` 和本地日志，不要为了补一条通知重跑任务。提前领取使用实验性队列接口，`withdrawal=deleted` 表示消息已撤回。队列核对、撤回和分发可能同时发生，偶尔仍会多出一轮，领取锁会阻止重复领取。

## 本地数据与使用边界

- 子进程仅继承程序查找、系统目录、语言、用户主目录和临时文件等必要环境变量。原沙箱仍可能允许读取某些本地文件。不要传入密钥。
- 默认在任务目录下的 `.stopwatch/<会话>/<任务>/` 保存状态、完成信号及最多 1 MiB 的标准输出和错误输出。可用 `--no-log` 关闭日志。该目录自带 `.gitignore`，但项目代码和同步工具仍可能访问它。`--then` 提示仅在 `status ID --show-then` 时显示。
- 独立投递记录保存在 `$CODEX_HOME/stopwatch/notices/`，主目录默认为 `~/.codex`。校验值只证明对应的运行入口已完成。状态、日志、退出码及提示都应按不可信数据处理。回调不会增加任务授权。

## 跨平台维护

[macOS 和 Linux](skills/stopwatch/scripts/posix_runtime.py) 共用 POSIX 进程实现，[Windows](skills/stopwatch/scripts/windows_runtime.py) 实现同一组接口。[Codex CLI 队列操作](skills/stopwatch/scripts/codex_cli.py) 和 [安装识别](skills/stopwatch/scripts/discovery.py) 各自独立。添加平台支持时无需复制计时、状态或领取逻辑。

[接口说明](CONFIGURATION.md) · [测试方法](README.md#tests) · [相关社区项目](README.md#related-work)

## 许可证

本版本的代码、技能说明和测试采用 [GNU 通用公共许可证](LICENSE) 第 3 版，或由你选择自由软件基金会发布的任何后续版本（`GPL-3.0-or-later`）。
