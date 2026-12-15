# Codex Stopwatch

[English](README.md) · [安装和升级](#安装和升级) · [配置说明](CONFIGURATION.md) · [发布版本](https://github.com/FezzyZHANG/codex-stopwatch/releases) · [GPL-3.0-or-later](LICENSE)

**跑完整套测试，你先去做别的。等测试结束，让 Codex 回到这段对话定位失败原因。**

> 用 `$stopwatch run -- npm test` 跑测试，启动后就结束本轮。等测试跑完，结合我们刚才改的代码，看看最先失败的是哪一项，为什么会失败。

Stopwatch 把一次等待或命令执行的结果带回本地 Codex 的原会话。刚才讨论过的改动、取舍和约束都能接着用。等待交给本地进程，模型不用反复查询进度，你也不用回来再问一句「跑完了吗？」

**还在工作？Watch 可以在当前轮一起领取两个结果。**

```text
Agent  ├───────────── 当前任务 ─────────────┬─── 分析 C 和 D ───┤
C      ├───── 10s ─────┤────── 已入队 ──────┤
D      ├───────── 15s ─────────┤── 已入队 ──┘
```

一次本地实测中，C 和 D 分别在约 10 秒和 15 秒后失败。两条通知先后入队，当前轮没有被打断。到了下一个进度检查点，Watch 一次领取两个结果，撤回两条通知。

**这一轮已经结束？原会话可以在下一轮接着做。**

```text
Agent  ├── 第一轮 ──┤........ 空闲 .........┬─── 第二轮分析 ────┤
C      ├───── 10s ─────┤────── 已入队 ──────┘
```

第一轮结束后，后台任务继续运行，模型在虚线所示的时间里保持空闲。Codex 消费通知后，在原会话开启下一轮，回到原目录检查失败原因。实际唤醒时间取决于队列调度。

原生后台终端能并行跑命令，原生队列能投递消息。Stopwatch 用任务 ID 和可核验的完成信号把两步连起来。如果要每天早上检查昨晚的构建，用 Codex Automations 更合适。

## 在聊天中试试

- **等一次**　「用 `$stopwatch after 5m`，五分钟后检查一次预发布环境，告诉我部署有没有报错。」
- **边跑边查**　「用 `$stopwatch run -- pytest -q` 跑测试。等结果时先审查迁移脚本，拿到失败日志后再核对你的判断。」
- **中途取消**　「用 `$stopwatch status` 查任务，再用 `$stopwatch cancel 任务ID` 停掉它。」取消会请求终止受管进程树，阻止尚未完成的任务发出通知。已经发出的消息无法通过取消撤回。

**建议保持 Codex 运行并让原会话保持加载。** 消息入队后可能需要等待。退出应用可能结束后台终端，详见[投递与恢复](#投递与恢复)。

## 任务和通知如何隔离

```mermaid
flowchart LR
    A["沙箱内运行任务"] --> B["本地保存状态和限长日志"]
    B -->|"完成凭证"| C["已安装的通知器"]
    C -->|"固定通知和任务 ID"| D["原会话队列"]
    D --> E["Watch 在当前轮提前领取"]
    D --> F["Codex 在新一轮接手"]
```

即使测试输出了一千行，队列里也只会收到以 `[stopwatch:任务ID]` 开头的固定通知，不夹带日志或后续提示。Codex 凭 ID 在原沙箱中查看退出码和相关日志。领取时会加锁，同一任务只能成功领取一次。

**需要沙箱外权限时，只批准已安装的通知器。** 核对 Python、脚本绝对路径、工作目录、操作和任务 ID。例如，允许 `notice.py wait 任务ID` 投递一次通知，测试命令仍然使用原来的权限。拒绝通知后，测试仍可在本地完成。不要放行整个 Python、PowerShell 或运行入口。

<details>
<summary>完成凭证如何工作</summary>

运行入口在 Codex 后台终端的前台执行，维持原有沙箱。[Windows MXC](https://developers.openai.com/codex/windows/#mxc-compatibility) 可能在前台命令退出时停止其子进程。Windows 运行入口会拒绝普通的未受限宿主令牌。macOS 和 Linux 依赖调用方的沙箱。

运行入口用 SHA-256 把 32 字节随机值、会话 ID 和规范化的工作目录绑定成任务 ID。命令成功或失败后，它先保存结果，再将随机值写入加锁的信号文件。通知器核对最初的任务 ID，记录投递尝试后才调用队列。取消或中断不会产生有效凭证。凭证能证明运行入口已完成，具体结论仍需核查原始结果。

</details>

## 安装和升级

需要 Python 3.9+、支持 `codex queue --resume` 的 **Codex CLI 0.166.0 或更高版本**、可写的任务目录和独立的 Codex 主目录。Windows 使用 PowerShell 7.3+（`pwsh`）。Python 代码仅依赖标准库。

按[安装步骤](README.md#install)检查源码并复制 `stopwatch` 和 `watch`。两个技能默认允许自动选择，无需更改全局权限。通知入口只从用户安装位置运行。它会读取安装器当前选中的 [Codex 包声明](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md)，或核对系统登记和应用清单。无法识别时停止投递，不会执行项目里的同名程序。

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
