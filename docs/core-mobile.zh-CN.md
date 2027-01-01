# 在 Redock 用一个 tmux 会话切换电脑上的 Core 对话

一台 Mac 有多段已打开的 Codex 对话时，可以让 Redock 只连接一个 tmux 会话。会话中的每个中文窗口都对应一个本机 Core 终端。选择窗口后，电脑运行 `hc attach` 接回原终端。离开窗口后，手机端的查看进程退出，Core 继续管理 Codex。

## 在手机上用

1. 先在主机上安装下方工具。在 Redock 启动台长按原 Host，确认 SSH 用户与电脑上运行 Core 的用户相同。
2. 在「会话保持」选 **tmux** 并保存。保留原有网络、认证和传输设置。以前的 Core 活动卡片仍指向原来的连接。
3. 在主机的 tmux 会话列表里选择安装时指定的名字。默认是 `redock-core`。若加号直接进入新命令行，请先退回主机的会话选择界面。部分入口会按主机名自动生成 `rd-…` 会话，安装前可用 `tmux list-sessions` 核对名称。
4. 以后复用同一张 tmux 活动卡片。点终端里的 tmux 面板，按工作区和中文标题切换窗口。也可以按 Control+B，松开，再按 W。窗口名末尾保留 Core 地址用于核对。
5. 等待原终端内容出现，再点气泡按钮。核对最近一条消息与原终端内容一致后再发。若手机显示旧内容或目标不符，先回终端确认。只有同一主机上原对话的视图切换经实测后，才适合用气泡继续操作。

活动历史与存活终端分别计数。调整「已断开终端清理时间」只影响手机保留历史的时长。此工具不会删除手机卡片、抢占其他连接或关闭原有 Codex。

## 安装

适用范围为 macOS 当前用户的默认 Herdr Core、tmux 和本机 Codex CLI。已测组合为 Core 0.1.23、tmux 3.7b 或 3.8、redock-hook 1.1.6。Redock 5.2 的 tmux 面板支持切换窗口。桌面版与原有 Herdr TUI 可以继续使用。

- 先确认 `hc ls --table` 中有要接回的旧对话，`~/.local/bin/hc` 和 `~/.local/bin/redock-hook` 已安装。Redock 的 Agent 集成按[官方说明](https://redock.dev/zh/guide/agents)配置。手机登录使用的非交互 SSH 环境也要能找到 tmux。
- 使用 Python 3.11 以上版本，安装 [websockets 依赖](../scripts/requirements-restore.txt)。保留这个 Python 环境，后台检查需要用它。
- 从仓库根目录执行。默认读取 `CODEX_HOME` 或 `~/.codex`。若电脑使用其他目录，两次命令都传入相同的 `--codex-home`。可用 `--session` 指定未占用的专用会话名，安装器会拒绝接管已有同名会话。

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r scripts/requirements-restore.txt
.venv/bin/python scripts/install_redock_core.py
.venv/bin/python scripts/install_redock_core.py --apply
```

预览显示 `verified` 表示已核实对话身份，`terminal-only` 表示只提供终端。应用后可执行 `~/.local/bin/rd-core`，在独立的普通 SSH 终端进入同一会话。手机优先选原生 tmux 模式，这样 Redock 才能主动识别窗格。

## 核对与边界

- 默认每 20 秒同步一次本机 Codex 列表。窗口名优先取桌面上的工作区和标签名。标签只有数字时，使用 Codex 标题的主题部分。只有当前选中且连接了客户端的受管窗格会启动查看进程。切换存在短暂延迟。
- 检查前台进程、Core 地址、终端创建时间、Codex 标题中的线程前缀和会话文件。共享运行方式还要通过本机 Codex 控制接口核对线程。独立运行方式核对前台进程打开的文件。相同前缀出现多次时暂停关联。
- 使用官方 Hook 的 `--chat-only` 登记经核实的会话。已消失窗格对应的登记通过相同接口结束。绑定冲突时停止进入该窗格。现有 Hooks、信任记录、其他 tmux 会话和桌面配置保持原样。登记成功仅证明主机存在关联。手机配对、订阅、版本、网络、气泡显示与发送路径还需单独核对。
- 只将它用于自己的本机 Codex。远端机器、其他用户和其他 Agent 需分别处理。此方案保留桌面端的 Core，在手机上使用 tmux 面板，原生 Core 列表的名称和活动历史保持原样。专用会话内的受管窗口由后台维护，手动关闭时如原对话仍在运行，窗口可能恢复。

## 检查与停用

运行 `tmux list-windows -t redock-core` 检查窗口。自定义会话名时换成对应名称。安装目录是 `~/.local/lib/redock-core`，后台状态位于 `~/.local/state/redock-core/state.json`。其中 `chat` 为 `ok` 表示查到了该窗格的对应登记。日志为同目录的 `watch.log`。请勿公开个人状态、路径或会话文件。

要停用，先在手机分离该会话并把原 Host 切回 Herdr Core，再执行下方命令停用本用户的同步服务。若希望下次登录也保持停用，请移走该服务的 plist。独立的 tmux 窗口可能仍保留，清理前先检查里面是否加入了自己的 Shell 或任务。

```bash
launchctl bootout "gui/$(id -u)/local.redock.core-windows"
```
