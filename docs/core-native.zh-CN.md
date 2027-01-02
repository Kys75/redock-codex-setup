# Redock 原生 Herdr Core 接续

直接进入电脑上的旧对话时，先在桌面或命令行核对这段对话属于哪个账号和 Core。运行 `hc ls --table` 可以看见完整地址、项目和标签名。使用同一个 SSH 账号，在 Redock 启动台长按主机，打开「会话保持」，选 **herdr**，再将「Herdr 类型」设为 **Herdr Core**。保存后主机卡片会显示 Herdr Core。原来的 Mosh、SSH 和 Tailscale 设置可以保留。

## 手机上点哪里

点主机，在下方「Herdr Core 会话」选择对话。上方「终端活动」保留手机的连接历史，点它可以回到已有连接。要换对话，在终端点 Herdr 按钮，打开「Agents」或「全部终端」。刚进入页面时可能先看到缓存，等刷新标识消失再判断。

想减少历史记录，在「我的 → 活动历史 → 已断开终端清理时间」选 **一天**。本次 iPhone 上还提供三天、七天和不清理。保留时间和下方的「任务记录历史」分别控制两类记录。当天仍可能出现多张已断开卡片。

## 标题优先显示对话主题

如果手机只看得到一串编号，先对照 `hc get` 返回的 `title` 与 `hc ls` 的 `where`。前者是终端程序上报的标题，后者可包含桌面工作区和标签名。调整 Codex 的标题顺序能把主题放到手机卡片最前面。它不会强制手机使用桌面自定义标签。

先在一个空闲的 Codex 输入框里直接输入下面这条本地命令，观察标题是否改变。

```text
/title thread-name project-name session-id app-name activity
```

这条命令处理当前界面。如果用另一个 Agent 运行 `hc send` 代发，Core 可能加上来源标记，Codex 会把整行当成对话消息。请直接在目标终端输入。

要设为默认，在真正启动 Codex 的配置目录中找到 `config.toml`，修改已有 `[tui]` 下的这一项。已有同名表时只改一行。

```toml
[tui]
terminal_title = ["thread-name", "project-name", "session-id", "app-name", "activity"]
```

线程名缺失时会按 Codex 实际提供的字段显示。保留相邻的 `session-id` 与 `app-name`，便于旧工具核对身份。启用过本仓库的旧适配器时，应先更新已安装的事件包装器、恢复脚本或文件插件。v0.5.0 的相关脚本同时支持旧顺序和以上顺序，遇到两个候选编号时停止匹配。保留现有其他 Hooks、用户配置和安装路径。发布仓库里的改动不会自动覆盖个人机器的副本。

## 可选的单连接接管

这一步只适合每个手机来源只想看一个前台终端的用户。多窗口并用时，请跳过。

[scripts/core_takeover.py](../scripts/core_takeover.py) 在 macOS 上识别本账号的 Redock 原生 `hc attach`。检查手机来源地址、Redock 标记、默认 Core、前台 TTY、程序路径和 SSH/Mosh 父进程。来自同一已登记地址的最新查看进程存活三秒后，才可分离旧查看连接。发送信号前再次检查创建时间、父进程与所选目标。若短时间反复重连，每分钟最多分离六次。

先用 Tailscale 设备信息和真实手机登录记录确认来源地址，在本机私有目录创建配置。下面的地址只是示例，请换成已核实的手机地址，文件权限设为 600。

```json
{"phone_peers":["100.64.0.4"]}
```

从仓库根目录预览。需要 Python 3.11 以上版本，并确认 `~/.local/bin/hc` 正是手机调用的 Core 程序。

```bash
python3 -I -B scripts/core_takeover.py --config "$HOME/.config/redock-core-phone.json"
```

查看 `displays` 和 `would_detach`。确认目标后追加 `--apply` 执行一次。需要持续接管时，可用个人 LaunchAgent 每 3 秒运行一次，解释器、脚本和配置都要使用绝对路径。状态保存在 `~/.local/state/redock-core-takeover/status.json`。脚本按来源 IP 分组，同一手机换了地址可能出现两个组。更换手机或 Tailnet 后重新核对来源。停用定时器即可停止接管。

这个工具仅处理匹配的手机显示连接。电脑里的后台终端、其他设备的连接和手机本地历史各有自己的生命周期。气泡还需通过 Redock 的配对和 Hook 确认会话。发送前请核对最近的对话内容。原生切换、气泡发送、重复重连和跨日清理要分别验收。

[Redock Herdr 指南](https://redock.dev/zh/guide/herdr) · [原生切换面板](https://redock.dev/zh/features/herdr) · [Codex 标题命令](https://learn.chatgpt.com/docs/developer-commands#configure-terminal-title-items-with-title)
