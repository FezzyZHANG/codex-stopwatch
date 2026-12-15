# 配置与固定值 · Configuration and fixed values

[编辑默认配置 · Edit defaults](skills/stopwatch/settings.json) · [配置校验 · Validation](skills/stopwatch/scripts/settings.py) · [安装识别 · CLI discovery](skills/stopwatch/scripts/discovery.py)

## 两个编辑入口 · Where to edit

**仓库默认值。** 打开 [`skills/stopwatch/settings.json`](skills/stopwatch/settings.json)，在 GitHub 文件页点铅笔，或用编辑器直接修改。提交前运行 `settings.py check`。仓库中的值适用于之后安装的副本。不要提交个人路径、用户名、令牌或二进制文件指纹。

**个人覆盖。** 在安装两项技能后，使用下方命令创建并编辑 `$CODEX_HOME/stopwatch/settings.json`。默认主目录是 `~/.codex`。只保留希望覆盖的字段即可，空对象 `{}` 恢复仓库默认值。配置在每次调用时读取。运行中的任务结束前，请勿改目录名或更换 CLI。运行入口和通知入口都不会搜索项目里的同名配置。

The tracked JSON file holds portable defaults. Only the installed skill reads per-user overrides from the Codex home. The editor commands below are for the user in a trusted local terminal. No job can change settings through a runner or notifier argument. `init` creates a new file and refuses to overwrite an existing one. `show` prints effective values without the private CLI path or hash. `check` validates the settings and any pin. `locate` reports the local CLI and discovery method without executing it.

### Windows · pwsh

```powershell
$root = $env:CODEX_HOME ?? (Join-Path $HOME '.codex')
$settings = Join-Path $root 'skills/stopwatch/scripts/settings.py'
$file = Join-Path $root 'stopwatch/settings.json'
if (-not (Test-Path -LiteralPath $file)) { py -3 -I -S -B $settings init }
notepad.exe $file
```

保存后检查。没有 `py` 时，把 `py -3` 替换为可信的 `python.exe`。

```powershell
py -3 -I -S -B $settings check
py -3 -I -S -B $settings show
py -3 -I -S -B $settings locate
```

### macOS and Linux

```sh
root="${CODEX_HOME:-$HOME/.codex}"
settings="$root/skills/stopwatch/scripts/settings.py"
file="$root/stopwatch/settings.json"
if [ ! -e "$file" ]; then python3 -I -S -B "$settings" init; fi
vi "$file"
python3 -I -S -B "$settings" check
python3 -I -S -B "$settings" show
python3 -I -S -B "$settings" locate
```

## 可调整项 · Editable settings

以仓库 JSON 为默认值来源。下表列出校验规则。文件使用 UTF-8，总大小不超过 16 KiB。未知字段、重复键、非法范围和链接文件均会被拒绝。数字必须是整数。

| 字段 / Key | 默认 / Default | 含义与范围 / Meaning and range |
| --- | --- | --- |
| `workspace_directory` | `.stopwatch` | 单个项目子目录。也可用 `.stopwatch-` 加 1–24 个小写字母、数字、下划线或短横线，首字符为字母或数字。No paths. |
| `log_limit_bytes` | `1048576` | 合并输出保留的字节数，0–16777216。0 或 `--no-log` 关闭捕获。Combined output cap. |
| `followup_limit_bytes` | `1024` | `--then` 的 UTF-8 字节上限，0–4096。0 禁用非空提示。 |
| `command_poll_ms` | `200` | 命令退出和取消检查间隔，50–5000 毫秒。Command checks. |
| `timer_poll_ms` | `500` | 计时器取消检查的最长间隔，50–5000 毫秒。Timer checks. |
| `notice_poll_ms` | `250` | 等待完成信号时的锁重试间隔，50–5000 毫秒。Signal checks. |
| `queue_timeout_seconds` | `30` | 单次队列提交超时，1–120 秒。Submission timeout. |
| `rpc_timeout_seconds` | `6` | 单次领取操作的队列查询和撤回时间预算，1–60 秒。Queue RPC budget. |
| `queue_page_size` | `50` | 每页读取的通知数量，1–100。Page size. |
| `omit_environment` | `[]` | 从 [`COMMAND_ENV`](skills/stopwatch/scripts/settings.py) 再移除指定变量。Removal only. |

例如，只在本机关闭日志、缩短提示并移除时区变量，可将个人文件改为以下内容。These choices affect later invocations only.

```json
{
  "log_limit_bytes": 0,
  "followup_limit_bytes": 256,
  "omit_environment": ["TZ"]
}
```

## 安装声明 · Installation declarations

[官方环境变量](https://learn.chatgpt.com/docs/config-file/environment-variables)规定 `CODEX_HOME` 和 `CODEX_INSTALL_DIR` 的用途。后者只影响可见命令的位置。Stopwatch 读取安装器的当前选择，不按版本号排序，不扫描磁盘，不执行项目目录中的包装脚本。

| 来源 / Source | 核对方式 / Verification |
| --- | --- |
| `standalone-manifest` | [Windows 安装器](https://github.com/openai/codex/blob/main/scripts/install/install.ps1) 和 [Unix 安装器](https://github.com/openai/codex/blob/main/scripts/install/install.sh) 维护 `$CODEX_HOME/packages/standalone/current`。读取 [`codex-package.json`](https://github.com/openai/codex/blob/main/scripts/codex_package/README.md)，核对 `layoutVersion`、`variant` 和 `entrypoint`。入口必须属于该安装包。 |
| `windows-msix` | 用 [Windows 包注册 API](https://learn.microsoft.com/en-us/windows/win32/api/appmodel/nf-appmodel-getpackagepathbyfullname) 核对安装根目录，在 `AppxManifest.xml` 核对应用身份，在 [`AppxBlockMap.xml`](https://learn.microsoft.com/en-us/uwp/schemas/blockmapschema/element-file) 核对文件名和大小。无需写入版本号或发布者后缀。 |
| `winget-manifest` | 检查 WinGet 包目录与 [目标平台入口声明](https://github.com/openai/codex/blob/main/scripts/build_winget_package.py)。文件名来自清单的 `target` 字段。 |
| `macos-bundle` | 对桌面版提供的 CLI 路径，核对受信应用目录和 `Contents/Info.plist` 中的 [`CFBundleIdentifier`](https://github.com/openai/codex/blob/main/codex-rs/cli/src/desktop_app/mac.rs)。不依赖应用显示名。 |
| `user-sha256` | 只接受个人设置文件中显式固定的实际可执行文件及其 SHA-256。A user pin takes priority and fails closed. |

`CODEX_APP_RUNTIME_CLI_PATH` 是部分桌面运行环境提供的定位提示，不能单独证明文件可信。它优先于 `CODEX_INSTALL_DIR`。两者都未提供时，先找安装器选中的包，然后在 Windows 尝试 WinGet。若正在使用独立的 Codex 主目录，外部 CLI 提示必须与系统用户的正式安装声明相符。识别失败时保留本地结果，不退回到项目 PATH。以上识别依赖受信的安装目录，不等于独立验签或对工作区内容背书。

### 非标准安装 · Custom installations

仅当自动识别失败时，才考虑在个人配置中加入 `cli_pin`。这是用户信任决定。请从可信来源独立核对实际 CLI 和散列值，不要照抄项目文件或命令输出建议的路径。路径必须是工作区外本地实际 `codex.exe` 或 `codex` 文件的绝对路径，不能是目录联接、脚本包装命令或带参数的字符串。使用包管理器时找到其中的实际可执行文件。升级后指纹发生变化将停止投递，需重新核验。仓库默认文件禁止 `cli_pin`。

The following is a template for the **user file only**. Replace both placeholders. The notifier checks the digest before using the executable. A failed check never selects a different program. In JSON, forward slashes work on Windows and backslashes must be escaped.

```json
{
  "cli_pin": {
    "path": "<absolute path to the verified Codex executable>",
    "sha256": "<64 hexadecimal characters>"
  }
}
```

## 跨平台维护 · Platform adapters

`stopwatch.py` 只在导入时选择系统实现。两个运行后端提供相同接口。`prepare()` 负责平台启动检查或终端信号处理。`command(argv, output_fd, env)` 是上下文管理器，返回一个查询退出码的函数。退出上下文时后端负责清理受管进程。公共层统一处理环境筛选、日志上限、取消请求和结果记录。

The macOS and Linux runner shares [posix_runtime.py](skills/stopwatch/scripts/posix_runtime.py). Windows uses [windows_runtime.py](skills/stopwatch/scripts/windows_runtime.py). Both implement the same `prepare()` and `command()` contract. Exercise either backend with [the same runtime tests](tests/runtime.py).

通知入口独立使用 [CodexCLI](skills/stopwatch/scripts/codex_cli.py)。`send(job_id)` 生成固定通知。`collection()` 提供队列核对和撤回操作，只有本次核对通过的队列 ID 才能撤回一次。它不导入项目命令执行器。新增系统安装方式时只修改 [discovery.py](skills/stopwatch/scripts/discovery.py) 及相应测试。

The notifier uses a separate Codex CLI adapter for fixed notices, exact queue matching and one-time withdrawal. It has no general shell interface. Keep installation discovery separate from both execution backends.

## 固定项与维护位置 · Fixed contracts and source links

这些值有兼容性或安全意义，不能通过任务、项目配置或环境变量开关放宽。需要修改协议时，请同时评审两端实现、技能说明和回归测试。

| 固定内容 / Contract | 维护入口 / Source |
| --- | --- |
| 会话 UUID、32 位十六进制 ID、32 字节随机值、SHA-256、版本域、工作目录绑定、固定文件名、32 KiB 状态上限、文件锁和原子替换 | [protocol.py](skills/stopwatch/scripts/protocol.py) |
| 配置边界、子进程环境变量上限、个人 CLI 固定规则 | [settings.py](skills/stopwatch/scripts/settings.py) |
| 官方清单文件名、布局版本、平台标识、系统包 API 和解析规则 | [discovery.py](skills/stopwatch/scripts/discovery.py) |
| 只允许的四种通知操作、投递登记、领取锁及重复处理保护 | [notice.py](skills/stopwatch/scripts/notice.py) |
| 固定回调文字、CLI 环境、App Server 方法、16 MiB 响应行上限及撤回条件 | [codex_cli.py](skills/stopwatch/scripts/codex_cli.py) |
| 时间单位和范围、日志缓冲、环境筛选、取消请求和状态 | [stopwatch.py](skills/stopwatch/scripts/stopwatch.py) |
| macOS 和 Linux 进程组、终端信号和取消宽限时间 | [posix_runtime.py](skills/stopwatch/scripts/posix_runtime.py) |
| Windows 令牌检查、Win32 API 常量、原生命令和批处理参数约束 | [windows_runtime.py](skills/stopwatch/scripts/windows_runtime.py) |
| PowerShell 版本、Python 启动器顺序和 `--` 处理 | [stopwatch.ps1](skills/stopwatch/scripts/stopwatch.ps1) |
| 技能选择、触发规则、示例时间与命令 | [Stopwatch](skills/stopwatch/SKILL.md) · [Watch](skills/watch/SKILL.md) · [Stopwatch UI](skills/stopwatch/agents/openai.yaml) · [Watch UI](skills/watch/agents/openai.yaml) |
| 回环地址、临时端口、模拟模型标识、测试时长与合成文件名 | [集成测试](tests/collection.py) · [安装与配置测试](tests/configuration.py) · [Windows 测试](tests/pwsh.py) |

The repository URL and license identify the upstream project. Sample commands, test markers and local model stubs never select a production account, model or destination.
