# Codex Stopwatch

[English](README.md) · [GPL-3.0-or-later](LICENSE)

让耗时命令在后台运行，完成后回到原来的 Codex 会话。等待期间由独立的 Python 进程负责计时或等待命令退出，不需要模型轮询。

> 在 Codex 里试试「用 $stopwatch 在后台运行测试，本轮先结束。测试跑完后回到这里分析失败原因。」

## 两个技能怎样配合

1. **Stopwatch** 在倒计时结束或命令退出时，用 `codex queue` 向原会话投递一次通知。会话空闲且仍已加载时，Codex 可以启动新一轮。
2. **Watch** 在多步骤任务中对照最初预估检查进度。如果当前轮仍在工作，就能在检查点提前领取结果并尝试撤回队列通知。它无法打断阻塞中的工具。

## 安装

已在 macOS、Codex Desktop 26.1209.41427 和自带的 CLI 0.177.4 上验证。需要 Python 3.9+、支持 `codex queue` 的 CLI 和 Codex 提供的 `CODEX_THREAD_ID`。脚本仅使用标准库，依赖 POSIX 文件锁、进程组和 FIFO。

按 [安装步骤](README.md#install) 下载指定版本并复制两个技能目录。安装命令遇到同名目录会停止，不修改全局配置。若想自动启用，可以将其中的可选规则添加到自己的 `~/.codex/AGENTS.md`。

## 在聊天中使用

| 示例 | 用途 |
| --- | --- |
| `$stopwatch after 10s` | 10 秒后尝试唤醒当前会话 |
| `$stopwatch run -- npm test` | 测试完成后返回，成功和失败都会投递 |
| `$stopwatch status` | 查看当前会话的任务 |
| `$stopwatch cancel 任务ID` | 请求取消运行中的任务 |
| `$stopwatch collect` | 提前领取并处理已完成的任务，尝试撤回通知 |

## 使用边界

- 保持 Codex 运行且原会话已加载。休眠、重启和队列调度都会影响时效。定期任务和准点提醒请用调度器。
- `queued` 只表示 CLI 接受了消息。`claimed_at` 表示有人领取，后续处理仍可能中断。遇到不确定状态，先看任务记录和日志，避免重复执行命令。
- 提前领取通过短暂的本地 App Server 调用实验性队列接口。内容校验、删除和调度之间有时间差，极端情况下仍可能多出一轮。请勿在领取期间编辑回调消息。
- 队列中只有固定通知和任务 ID。命令继承环境，状态、后续指令及无大小上限的日志保存在 `~/.codex/stopwatch/<线程>/<任务>/`。避免传入敏感信息，对命令输出按不可信数据处理。

[测试方法](README.md#tests) · [相关社区项目](README.md#related-work)

## 许可证

本版本的代码、技能说明和测试采用 [GNU 通用公共许可证](LICENSE) 第 3 版，或由你选择自由软件基金会发布的任何后续版本（`GPL-3.0-or-later`）。
