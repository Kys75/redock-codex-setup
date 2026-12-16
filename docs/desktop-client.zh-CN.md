# Mac 鼠标文件菜单与 Command+V 图片粘贴

这是针对官方 **Herdr 0.9.5** 的可选社区显示端补丁，不是 Redock 手机客户端更新。先完成原有旧对话接续；只有确实需要以下能力，再安装：

- 在可见文件路径上悬停、右键，用 Mac 默认应用打开或在 Finder 中显示。
- 识别中文、带引号的空格路径、文件名内部括号，以及满足条件的完整跨行路径。
- 本地 Codex 输入区中，将终端发送的“空粘贴”在剪贴板有图片时转换为 Control+V，从而支持已验证终端的 Command+V 图片粘贴。

本机文件操作依赖[文件操作插件](../plugins/local-files/README.md)。它核实当前对话目录；鼠标菜单在此基础上提供入口。v0.3.0 还支持在同一 Mac 界面右键查看已登记 SSH 机器上的文件：安装[远端文件读取组件](../plugins/remote-files/README.md)，即可下载副本并打开或在 Finder 中显示。手机继续使用 Redock 自身的文件入口。

当前源码补丁为 **v0.3.6**。在文件标题上点右键后，即使 Codex 在其他行刷新进度，仍可选择“打开文件”或“在 Finder 中显示”。安装过 v0.3.5 且已配好文件插件的用户只需更新显示端和启动器。

## 支持范围

| 项目 | 范围 |
|---|---|
| 上游基线 | Herdr v0.9.5，提交 `2ecf19a92fc3a7fff75b6ce3655ef04f4625ec01` |
| 当前验证 | Apple Silicon macOS、本地默认 Session 与统一侧栏的 macOS／Linux SSH 机器、官方 0.9.5 后台 |
| 保持不变 | 官方 Herdr 可执行文件、后台协议、Codex 任务和手机入口 |
| 尚未验证 | Intel Mac 构建、其他 Herdr 版本、Windows 远端、手机上的自定义菜单 |

补丁仅修改显示端；不能认为任意新版后台都与此版本兼容。官方升级后应先重新验证，不能直接覆盖新源码或替换正在运行的后台。

## 从源码构建

需要 Git、Rust 1.96.1、Zig 0.16.0 和可用的 Apple Command Line Tools。先运行 `git --version`、`cargo --version`、`zig version`、`xcrun --show-sdk-path` 确认工具可用。Rust 版本由源码 `rust-toolchain.toml` 固定；可以用 rustup 安装该版本，不需要改变全局默认版本。

在本仓库根目录运行；示例构建目录必须尚不存在，已有目录时改用新的空目录：

```bash
setup_repo="$PWD"
herdr_source="$HOME/projects/herdr-redock-0.9.5"
git clone https://github.com/herdrdev/herdr.git "$herdr_source"
cd "$herdr_source"
git checkout --detach 2ecf19a92fc3a7fff75b6ce3655ef04f4625ec01
git apply --check "$setup_repo/patches/herdr-0.9.5/desktop-client.patch"
git apply "$setup_repo/patches/herdr-0.9.5/desktop-client.patch"
cargo build --release --locked -j 2
```

Zig 不在 PATH 时，可仅对构建命令设置 `ZIG=/实际路径/zig`。Mac 上若 Xcode 尚未初始化，但独立 Command Line Tools 已可用，可仅在当前 Shell 设置：

```bash
export DEVELOPER_DIR=/Library/Developer/CommandLineTools
export SDKROOT="$DEVELOPER_DIR/SDKs/MacOSX.sdk"
```

不要为了本补丁改全局 xcode-select、接受未知系统提示或覆盖其他项目工具链。构建依赖及上游许可保留在 Herdr 源码中。本仓库提供源码补丁，不附带机器专用二进制。

## 安装与启用

1. 按[插件说明](../plugins/local-files/README.md)先安装或更新 `local.file-actions` **0.2.0** 及其 `requirements.txt`，合并 `prefix+f` / `prefix+d` 两个命令，验证快捷键可以打开、定位文件。鼠标菜单依赖这些命令映射。
2. 将刚构建的显示端与独立启动器安装到用户目录；若目标已有同名文件，先将旧文件复制到仓库外作为备份，不覆盖正在使用的版本。

   ```bash
   mkdir -p "$HOME/.local/share/herdr-local/0.9.5-redock-v0.3.6" "$HOME/.local/bin"
   install -m 755 "$herdr_source/target/release/herdr" "$HOME/.local/share/herdr-local/0.9.5-redock-v0.3.6/herdr"
   install -m 755 "$setup_repo/patches/herdr-0.9.5/herdr-mouse" "$HOME/.local/bin/herdr-mouse"
   ```

3. 官方 Herdr 默认后台需要已经在运行。还未启动时先用原来的 `herdr` 进入并正常 Detach。
4. 在旧显示界面选择 **menu → Detach**，回到 Mac 普通终端，运行 `~/.local/bin/herdr-mouse`。只重载配置不能更新原生显示程序；需要分离后重新连接。

启动器只连接已有默认后台，不自动启动或更换后台；官方 `herdr` 保留原样。如果你已有不同路径的私人启动器，可保留它，只参考本仓库的独立入口方式。

## 日常操作

- 普通文字和彩色行内文件路径均可识别；文件路径悬停后出现下划线；右键选择“打开文件”或“在 Finder 中显示”。左键拖动仍用于选择文字。
- 若外层终端拦截右键，先让右键事件发往 Herdr。若启用了 Send right-clicks to pane，可在窗格边框菜单改回 Use Herdr right-click menu。
- 中文、空格、括号路径支持引号或完整括号界定；跨行重建只针对同样式、完整括号包围、唯一候选、不超过八个可见行的路径。
- 隐藏目标的短标签、裁剪掉的文件名、丢失真实空格的排版不保证可识别。可加宽窗口或让 Agent 输出完整单行路径；不会猜测其他目录里的同名文件。
- 行号后缀用于识别文件，不保证默认编辑器跳到该行。
- 图片：在 Mac 复制图片后点击 Codex 输入区，按 Command+V；发送前确认附件标记。Control+V 仍可用。补丁只处理终端实际发来的空 bracketed paste，不能把所有外层终端的 Command+V 都变成通用图片粘贴。
- 图片适配通过 `HERDR_LOCAL_IMAGE_PASTE=1` 显式启用，仅限本地端点、真实前台 Codex 和有图片的本地剪贴板；SSH/Mosh 环境排除在外。手机继续用 Redock 自己的附件入口。

图片要交给远端 Codex 时，按[完整教程第 15.3 节](guide.zh-CN.md)从当前 Mac 上传到目标机器，再让该对话读取图片文件；也可从对应远端 Host 的 Redock 附件入口发送。

## 远端文件

先按[完整教程第 15 节](guide.zh-CN.md)把目标机器加入当前显示端侧栏，再安装读取组件。坐在另一台 Mac 使用官方 Herdr 时，看到的是那台 Mac 的显示程序；需要它也有文件菜单，就在那台 Mac 分别安装增强显示端和本机插件。

在当前 Mac 的统一侧栏中选择远端工作区，右键路径，选择“下载副本并打开”或“在 Finder 中显示副本”。按[读取组件说明](../plugins/remote-files/README.md)安装两端辅助程序。原路径在远端对应窗格的目录下解析；当前 Mac 获取并打开本地副本，编辑回写由用户另行处理。

网络和文件读取在后台进行，每个显示端最多同时处理两个操作。已保存副本按来源与版本隔离；本地编辑过的副本会保留。

## 文件名、AGY 与链接标题

v0.3.5 支持路径中的中文冒号，例如 `output/讲义：从入门到协作.md`；AGY 以中文顿号连接的路径会逐个识别。AGY 使用当前窗格的真实前台目录解析相对路径，文件名在自己的项目目录下存在即可，不需要接入 Codex 的会话目录服务。

Codex 有时显示“示例系统 PRD v0.4”这样的链接标题。右键时新版保留整个彩色下划线标题，点击后由文件插件核对当前线程身份、项目目录和原始 Markdown。目标在整个线程记录中唯一时，才使用原始链接目标；旧标题后来指向不同文件、标题只是更长链接的一部分、记录超过读取限额时，会提示使用完整路径。插件不凭版本号搜索同名文件。支持传统 JSONL 记录，读取最多 512 MiB、单条记录 16 MiB、单条回复 256 KiB，并设置 5 秒核对时限。

标题最多拼接八个可见行；超过边界的连续标签拒绝操作。网页链接继续走网页打开流程。原始 OSC 8 别名与无法唯一确认的裁剪内容仍按已有边界处理。

先更新本机插件到 0.2.0，并在每台远端更新 `file_actions.py`、`remote_files.py` 及依赖，再启用新版显示端。本机版本检查和远端命令参数会拒绝旧组件处理标题；已有完整路径和快捷键仍保留。脚本更新立即供下一次操作使用；显示程序需要 Detach 后重连。

## 右键菜单提示“请重新点击文件”

假设你在“查看示例模型”上点了右键。你移动鼠标去选“打开文件”时，Codex 在另一行更新了一次进度。旧版把整个窗格的刷新都当成文件变化，因此会要求你重新点击。

从 v0.3.6 起，选择菜单项时，显示端会回到原来的鼠标位置，重新核对窗格、目录、滚动位置以及完整的标题或路径。核对通过后，后台按最新的画面版本读取选区。原位置换成另一个文件、滚动了页面或切换了对话时，请在现在要打开的链接上重新点右键。

在普通命令行运行 `herdr-mouse --version` 可以查看启动器版本。更新后，在旧窗口选择 **menu → Detach**。等普通命令行出现，再执行一次 `herdr-mouse`。如果已经回到了对话，直接在链接上右键即可。

## 彩色路径缺少右键菜单

旧补丁把颜色差异本身当作跨行路径的证据，普通彩色行内路径也可能被当作未闭合的路径而隐藏菜单。v0.3.4 改为依据括号界定判断跨行候选，让单行相对路径、文件名和行号路径继续按普通规则识别；可见但没有闭合的跨行候选仍会拒绝操作。

更新显示端后，选择 **menu → Detach**，在原 Shell 运行 `herdr-mouse` 加载新版。相同路径应能出现“打开文件”和“在 Finder 中显示”；远端窗格则显示下载副本的两个动作。配置热重载只加载配置，程序代码在重新连接后更新。

## 输入框出现数字和 `;1:3u` 的处理

v0.3.1 修复了普通文字输入被登记为持续按住的键：显示连接断开或切换到别的机器后，旧版可能额外补发 CSI-u 松开编码，文字应用有时会把其尾部显示在输入框。新版保留真正收到的键盘松开事件，同时取消对普通文本的服务器合成松开事件。

更新增强显示端后 Detach 并重新连接即可。原服务器、运行任务和对话历史可以继续保留。若输入框已有旧编码，删除那段文字再输入；本修复没有替用户修改草稿或自动续跑被中断的任务。

## 验证与回退

用两个不同项目的同名文件验证打开位置，测试中文空格、括号和跨行路径；先选中另一个窗格再点击目标路径，确认没有串目录。图片要看真实附件标记，不能仅凭按键日志认定成功。

v0.3.0 在固定 0.9.5 后台完成 Mac／Linux 远端的真实终端鼠标事件验收：普通、中文空格括号、跨行和字面 shell 字符文件均正确获取，Finder 定位与 TextEdit 打开已回读；不存在文件会在静止画面显示失败提示，获取失败等待期间可切换到本机工作区。v0.3.1 的输入修复另通过 3,658 项 Rust 测试、11 项跳过，并在独立官方后台完成旧新显示端实际字节对照。Rust 3,657 项文件升级测试通过、11 项跳过；Python 73 项测试运行，1 项跳过。公开补丁已从官方固定基线应用，并逐文件核对为相同构建源码。

v0.3.6 在独立终端中重放了菜单打开后其他行刷新的情况，核对了中文链接标题、路径和 Finder 动作。原位置换成其他目标时，插件没有收到打开请求。Rust 主程序单元测试通过 3,666 项，跳过 11 项。固定基线重新应用后，21 个源文件与实测版本一致，发布构建通过。

v0.3.5 的路径、完整标题、旧组件拒绝和完整 Rust 单元测试共 3,663 项通过、11 项跳过，格式和 Clippy 通过；独立官方后台的真实终端鼠标输入对照确认完整中文冒号路径、AGY 顿号列表、完整 PRD 标题均正确传给插件；原普通和括号路径保留。新显示端还完成已有默认后台的附着／分离检查，原窗格身份保留。

本补丁形成时已完成本机真实鼠标打开/Finder、原有后台附着及图片附件验收。v0.2.0 发布时再次从固定基线应用补丁：格式、Clippy、release 构建通过，`cargo nextest run --locked --bin herdr` 的 3,651 项测试通过、11 项跳过。使用 nextest 隔离进程，避免单进程全套 `cargo test` 中的上游信号测试互相影响。

完整集成套件未通过：`api_ping::pane_info_and_subscriptions_expose_done_agent_status` 等待模拟 Pi Agent 的完成事件超时；在同一 Mac 的官方 0.9.5 二进制上重放相同 API 流程，也出现超时和 `idle` 状态。此补丁未修改服务端或 Agent 检测，发布保留该已知验证限制，不宣称上游全部测试通过。以上也不代替新机器的真实终端验收。

回退：新界面 Detach，在普通终端运行原来的 `herdr`。不需要停止 Codex 或 Herdr server。插件及其快捷键可以独立保留或按插件说明撤销。

## 许可

补丁包含对 Apache-2.0 许可的 [Herdr](https://github.com/herdrdev/herdr) 源码的修改，保留上游版权及许可；随包附有 [Apache-2.0 许可](../patches/herdr-0.9.5/LICENSE.Apache-2.0)和[修改说明](../patches/herdr-0.9.5/NOTICE.md)。补丁摘要和确切文件列表见 [source.json](../patches/herdr-0.9.5/source.json)。
