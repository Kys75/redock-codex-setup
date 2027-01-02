#!/usr/bin/env python3
"""Open one selected/copied local path using its Herdr pane's context (macOS)."""
import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import time
from urllib.parse import unquote, urlsplit


class ActionError(ValueError):
    pass


FILE_LABEL_PROTOCOL = 1


class FileChoices(ActionError):
    def __init__(self, options):
        super().__init__("这个链接标题对应多个目标，请选择要打开的文件。")
        self.options = options


class ChoiceCancelled(Exception):
    pass


def choose_file(options, machine):
    """Show only data as arguments. Never interpolate a filename into AppleScript."""
    if (not isinstance(options, dict) or not 2 <= len(options) <= 32
            or len(json.dumps(options).encode()) > 48000
            or any(not re.fullmatch('[a-f0-9]{64}', key)
                   or not isinstance(path, str) or not Path(path).is_absolute()
                   or any(ord(c) < 32 for c in path) for key, path in options.items())):
        raise ActionError("文件列表无效或过长，请使用完整路径。")
    rows = [f"{i}   {Path(path).name}   —   {Path(path).parent}"
            for i, path in enumerate(options.values(), 1)]
    script = """function run(argv) {
        ObjC.import('AppKit')
        const app = $.NSApplication.sharedApplication
        app.setActivationPolicy(1)
        const alert = $.NSAlert.alloc.init
        alert.messageText = 'Herdr · 选择文件'
        alert.informativeText = argv[0]
        const menu = $.NSPopUpButton.alloc.initWithFramePullsDown($.NSMakeRect(0,0,520,28),false)
        menu.addItemWithTitle('点击选择文件…')
        for (const row of argv.slice(1)) menu.addItemWithTitle(row)
        alert.accessoryView = menu
        alert.addButtonWithTitle('选取')
        alert.addButtonWithTitle('取消')
        app.activateIgnoringOtherApps(true)
        return alert.runModal === 1000 ? menu.indexOfSelectedItem : 0
    }"""
    try:
        reply = subprocess.run(['/usr/bin/osascript', '-l', 'JavaScript', '-e', script,
                                f'{machine} · 同一标题有多个文件，请选择一份', *rows],
                               timeout=25, text=True, capture_output=True, check=True)
    except subprocess.TimeoutExpired:
        raise ChoiceCancelled from None
    except (OSError, subprocess.CalledProcessError):
        raise ActionError("无法显示选取窗口，请检查本机桌面是否已解锁。") from None
    index = reply.stdout.strip()
    if index == '0':
        raise ChoiceCancelled
    if index not in map(str, range(1, len(rows)+1)):
        raise ActionError("未能核对所选文件，请重新右键。")
    return list(options)[int(index)-1]


def reference_text(text, *, strip_markup=True):
    if strip_markup:
        text = text.strip()
    if not text or len(text) > 8192 or any(ord(c) < 32 for c in text):
        raise ActionError("请选中并复制一条完整文件路径；不要包含多行文字。")
    markdown = re.fullmatch(r"\[[^\n]*\]\((.*)\)", text)
    if markdown and strip_markup:
        text = markdown[1]
    if strip_markup and len(text) >= 2 and (text[0], text[-1]) in (("`", "`"), ('"', '"'), ("'", "'"), ("<", ">")):
        text = text[1:-1]
    if text.startswith("file://"):
        url = urlsplit(text)
        if url.netloc not in ("", "localhost") or url.query:
            raise ActionError("仅支持这台 Mac 上的本地文件。")
        text = unquote(url.path) + ("#" + url.fragment if url.fragment else "")
    elif re.match(r"[a-zA-Z][a-zA-Z0-9+.-]*://", text):
        raise ActionError("这是网页地址；此快捷键用于本地文件。")
    if not text or any(ord(c) < 32 for c in text):
        raise ActionError("文件路径为空或包含控制字符。")
    return text


def strip_location(path):
    return Path(re.sub(r"(?::\d+(?::\d+)?|#L\d+(?:C\d+)?(?:-L?\d+)?)$", "", str(path)))


def resolve_reference(text, cwd, *, strip_markup=True):
    text = reference_text(text, strip_markup=strip_markup)
    path = Path(text).expanduser()
    if not path.is_absolute():
        if not cwd or not Path(cwd).is_absolute():
            raise ActionError("无法确认当前对话的项目目录，请使用绝对路径。")
        path = Path(cwd) / path
    # A literal filename containing : or # takes precedence over line markers.
    if not path.exists():
        path = strip_location(path)
    if not path.exists():
        raise ActionError(f"当前对话目录下没有这个文件：{text}")
    if not (path.is_file() or path.is_dir()):
        raise ActionError("此目标不是普通文件或文件夹。")
    # Normalize . and .. without changing the file the user selected via a symlink.
    return Path(os.path.abspath(path))


def codex_title_match(title):
    # Legacy titles start with the ID. Topic-first titles end with the
    # identity pair and an optional activity spinner. Never guess between IDs.
    text = re.sub(r'^\[ [!.] \] Action Required \| ', '', title or '')
    pattern = r'(?:^| \| )([a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{5}(?:[a-f0-9]{7})?)(?:\.\.\.|…)? \| codex(?= |$)'
    hits = list(re.finditer(pattern, text))
    if len(hits) != 1:
        return None
    hit = hits[0]
    if hit.start() and not re.fullmatch(r'[ \u2800-\u28ff]*', text[hit.end():]):
        return None
    return hit


def session_prefix(title):
    match = codex_title_match(title)
    if not match:
        raise ActionError("无法确认当前 Codex 对话，请复制绝对路径。")
    prefix = match[1]
    if any((c != "-" if i in (8, 13, 18, 23) else c not in "0123456789abcdef") for i, c in enumerate(prefix)):
        raise ActionError("Codex 对话标识无效。")
    return prefix


def herdr_rpc(method, params):
    endpoint = os.environ.get("HERDR_SOCKET_PATH")
    if not endpoint:
        raise ActionError("请从 Herdr 的文件快捷键调用此操作。")
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
        client.settimeout(2)
        client.connect(endpoint)
        client.sendall((json.dumps({"id": "local-files", "method": method, "params": params}) + "\n").encode())
        with client.makefile("rb") as stream:
            reply = json.loads(stream.readline(2 * 1024 * 1024))
    if "error" in reply:
        raise ActionError("Herdr 无法确认当前窗格；请重试。")
    return reply["result"]


async def read_codex_cwd(endpoint, prefix):
    from websockets.asyncio.client import unix_connect

    async with unix_connect(path=str(endpoint), uri="ws://localhost/", open_timeout=2, close_timeout=1, max_size=2 * 1024 * 1024) as ws:
        async def rpc(i, method, params):
            await ws.send(json.dumps({"id": i, "method": method, "params": params}))
            for _ in range(64):
                reply = json.loads(await ws.recv())
                if reply.get("id") == i:
                    if "error" in reply:
                        raise ActionError("Codex 无法提供当前对话目录。")
                    return reply["result"]
            raise ActionError("Codex 没有返回对话目录。")

        await rpc(1, "initialize", {"clientInfo": {"name": "herdr-local-files", "version": "0.1.0"}, "capabilities": {}})
        await ws.send(json.dumps({"method": "initialized"}))
        loaded = await rpc(2, "thread/loaded/list", {"limit": 128})
        matches = [t for t in loaded["data"] if t.startswith(prefix)]
        if loaded.get("nextCursor") or len(matches) != 1:
            raise ActionError("当前 Codex 对话未唯一匹配；请使用绝对路径。")
        result = await rpc(3, "thread/read", {"threadId": matches[0], "includeTurns": False})
        thread = result["thread"]
        if thread["id"] != matches[0] or thread.get("status", {}).get("type") not in ("active", "idle"):
            raise ActionError("Codex 对话已退出或切换，请重新选择路径。")
        cwd = Path(thread["cwd"])
        if not cwd.is_absolute() or not cwd.is_dir():
            raise ActionError("Codex 返回的项目目录不可用。")
        return str(cwd)


def codex_profile():
    config_dir = Path(os.environ["HERDR_PLUGIN_CONFIG_DIR"])
    settings_file = config_dir / "settings.json"
    settings = json.loads(settings_file.read_text()) if settings_file.exists() else {}
    return Path(settings.get("codex_home") or os.environ.get("CODEX_HOME") or "~/.codex").expanduser()


def codex_cwd(prefix):
    codex_home = codex_profile()
    endpoint = codex_home / "app-server-control" / "app-server-control.sock"
    if not endpoint.exists():
        raise ActionError("找不到 Codex 共享后台；请核实插件的 codex_home，或复制绝对路径。")

    async def bounded_read():
        return await asyncio.wait_for(read_codex_cwd(endpoint, prefix), timeout=4)

    return asyncio.run(bounded_read())


def codex_link_target(prefix, label, cwd):
    """Resolve a rendered label only from this verified thread's assistant text."""
    from markdown_it import MarkdownIt

    sessions = (codex_profile() / 'sessions').resolve()
    files = list(sessions.glob('*/*/*/*' + prefix + '*.jsonl'))
    if len(files) != 1 or not files[0].resolve().is_relative_to(sessions):
        raise ActionError("无法核对当前对话的原始链接，请使用完整文件路径。")
    parser = MarkdownIt('commonmark', {'maxNesting': 20})
    validate_link = parser.validateLink
    parser.validateLink = lambda url: url.startswith('file://') or validate_link(url)
    destinations = set()
    partial_label = False
    with files[0].open('rb') as stream:
        before = os.fstat(stream.fileno())
        if before.st_size > 512 * 1024 * 1024:
            raise ActionError("对话记录过大，短标题请改用完整文件路径。")
        try:
            meta = json.loads(stream.readline(64 * 1024))
        except (ValueError, UnicodeError):
            raise ActionError("当前对话记录格式不可读，请使用完整文件路径。") from None
        identity = meta.get('payload', {})
        if (meta.get('type') != 'session_meta' or not identity.get('id', '').startswith(prefix)
                or Path(identity.get('cwd', '')).resolve() != Path(cwd).resolve()):
            raise ActionError("对话记录与当前项目不一致，请重新选择路径。")
        # Global uniqueness matters: checking only a recent tail can silently
        # remap an older, still-visible title to a different newer document.
        deadline = time.monotonic() + 5
        while True:
            raw = stream.readline(16 * 1024 * 1024 + 1)
            if not raw:
                break
            if len(raw) > 16 * 1024 * 1024 or time.monotonic() > deadline:
                raise ActionError("对话记录核对超出限额，请使用完整文件路径。")
            try:
                row = json.loads(raw)
            except (ValueError, UnicodeError):
                raise ActionError("对话记录正在变化或格式不可读，请使用完整文件路径。") from None
            payload = row.get('payload', {})
            if row.get('type') != 'response_item' or payload.get('role') != 'assistant':
                continue
            for part in payload.get('content', []):
                text = part.get('text', '')
                if part.get('type') != 'output_text':
                    continue
                if len(text) > 256 * 1024:
                    raise ActionError("回复内容过长，请使用完整文件路径。")
                for block in parser.parse(text):
                    children = block.children or []
                    for index, token in enumerate(children):
                        if token.type != 'link_open':
                            continue
                        visible = []
                        for child in children[index + 1:]:
                            if child.type == 'link_close':
                                break
                            if child.type in ('text', 'code_inline'):
                                visible.append(child.content)
                            elif child.type in ('softbreak', 'hardbreak'):
                                visible.append(' ')
                        title = ''.join(visible)
                        if title == label:
                            destinations.add(token.attrGet('href'))
                        elif label in title:
                            partial_label = True
        after = os.fstat(stream.fileno())
        if time.monotonic() > deadline or (before.st_size, before.st_mtime_ns) != (after.st_size, after.st_mtime_ns):
            raise ActionError("对话记录刚刚更新，请重新选择链接。")
    if partial_label:
        raise ActionError("这段文字也出现在更长的链接标题中，请使用完整文件路径。")
    if not destinations:
        return None
    # File URIs are decoded by reference_text. Decode other Markdown links once.
    if len(destinations) > 32:
        raise ActionError("这个链接标题对应多个目标，候选过多，请使用完整路径。")
    paths = set()
    for destination in destinations:
        text = destination if destination.startswith('file://') else unquote(destination)
        path = Path(reference_text(text, strip_markup=False)).expanduser()
        paths.add(str(path if path.is_absolute() else Path(cwd) / path))
    if len(paths) == 1:
        return paths.pop()
    # Reconstruct the entire offer after selection. A different thread, title or
    # set of destinations cannot reuse a previous choice.
    ordered = sorted(paths)
    identity = json.dumps([prefix, str(cwd), label, ordered])
    raise FileChoices({hashlib.sha256((identity + str(i)).encode()).hexdigest(): path
                       for i, path in enumerate(ordered)})


def pane_identity(pane):
    return (pane["terminal_id"], pane.get("agent"), session_prefix(pane.get("terminal_title")) if pane.get("agent") == "codex" else pane.get("cwd"))


def target_for_context(context, text, rpc=herdr_rpc, get_codex_cwd=codex_cwd):
    pane_id = context.get("focused_pane_id")
    if not pane_id:
        raise ActionError("没有目标窗格；请先点击显示文件路径的窗格。")
    pane = rpc("pane.get", {"pane_id": pane_id})["pane"]
    is_label = context.get('invocation_source') == 'local-file-label'
    choice = context.get('file_choice')
    if choice is not None and (not is_label or pane.get('agent') != 'codex'
                               or not isinstance(choice, str)):
        raise ActionError("选择已失效，请重新右键。")
    if is_label:
        if not text.strip() or len(text) > 8192 or any(ord(c) < 32 for c in text):
            raise ActionError("请重新选择完整链接标题。")
    else:
        text = reference_text(text)
    absolute = Path(text).expanduser().is_absolute()
    if pane.get("agent") == "codex" and (not absolute or context.get('invocation_source') == 'local-file-label'):
        identity = pane_identity(pane)
        info = rpc("pane.process_info", {"pane_id": pane_id})["process_info"]
        processes = [p for p in info.get("foreground_processes", []) if p["name"] == "codex"]
        if len(processes) != 1 or any(a in ("--remote", "--no-daemon") or a.startswith("--remote=") for a in (processes[0].get("argv") or [])):
            raise ActionError("当前窗格不是可确认的本地共享 Codex；请使用绝对路径。")
        cwd = get_codex_cwd(identity[2])
        if context.get('invocation_source') == 'local-file-label':
            try:
                destination = codex_link_target(identity[2], text, cwd)
            except FileChoices as offer:
                if choice is None:
                    raise
                if choice not in offer.options:
                    raise ActionError("文件列表已变化，请重新右键。") from None
                destination = offer.options[choice]
            else:
                if choice is not None:
                    raise ActionError("文件列表已变化，请重新右键。")
            if destination is not None:
                text = destination
        current = rpc("pane.get", {"pane_id": pane_id})["pane"]
        if pane_identity(current) != identity:
            raise ActionError("对话刚刚切换了，请重新选择路径。")
    else:
        cwd = pane.get("foreground_cwd") or pane.get("cwd")
    return resolve_reference(text, cwd, strip_markup=not is_label)


def open_target(path, action):
    # No shell evaluation, globbing, or command substitution of selected text.
    argv = ["/usr/bin/open"] + (["-R"] if action == "reveal" else []) + ["--", str(path)]
    subprocess.run(argv, check=True, timeout=10, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=("open", "reveal"))
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    try:
        if sys.platform != "darwin":
            raise ActionError("此插件的打开/Finder 操作仅支持 macOS。")
        context = json.loads(os.environ.get("HERDR_PLUGIN_CONTEXT_JSON", "{}"))
        text = context.get("selected_text")
        if not text:
            text = subprocess.check_output(["/usr/bin/pbpaste"], text=True, timeout=2)
        try:
            target = target_for_context(context, text)
        except FileChoices as offer:
            if args.dry_run:
                raise
            token = choose_file(offer.options, "本机")
            target = target_for_context(dict(context, file_choice=token), text)
        if args.dry_run:
            print(json.dumps({"action": args.action, "path": str(target)}, ensure_ascii=False))
        else:
            open_target(target, args.action)
        return 0
    except ChoiceCancelled:
        return 0
    except Exception as exc:
        # The CLI boundary also handles optional WebSocket transport failures.
        message = str(exc) if isinstance(exc, ActionError) else "操作失败，请核实插件依赖和本机连接后重试。"
        print(message, file=sys.stderr)
        try:
            herdr_rpc("notification.show", {"title": "文件未打开", "body": message, "sound": "none"})
        except (OSError, ValueError, KeyError):
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
