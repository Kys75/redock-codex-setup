import importlib.util
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch


SOURCE = Path(__file__).resolve().parents[1] / "plugins/local-files/file_actions.py"
SPEC = importlib.util.spec_from_file_location("file_actions", SOURCE)
actions = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(actions)
THREAD = "01234567-89ab-4def-8123-456789abcdef"


class FileActionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.file = self.root / "资料" / "使用 说明.md"
        self.file.parent.mkdir()
        self.file.write_text("test")

    def test_chinese_spaces_relative_and_markdown_line_suffixes(self):
        for text in ("资料/使用 说明.md", "./资料/使用 说明.md:12:3", "[说明](<资料/使用 说明.md#L12>)", "`资料/使用 说明.md`", str(self.file), self.file.as_uri()):
            with self.subTest(text=text):
                self.assertEqual(actions.resolve_reference(text, self.root), self.file)

    def test_parent_relative_directory_and_literal_colon(self):
        literal = self.root / "notes:12"
        literal.touch()
        self.assertEqual(actions.resolve_reference("../notes:12", self.file.parent), literal)
        self.assertEqual(actions.resolve_reference("资料", self.root), self.file.parent)

    def test_missing_file_multiline_and_remote_urls_fail(self):
        for text in ("missing.md", "one.md\ntwo.md", "", "https://example.com/file.md", "file://another-host/tmp/a", "file:///tmp/a%00b"):
            with self.subTest(text=text), self.assertRaises(actions.ActionError):
                actions.resolve_reference(text, self.root)

    def test_relative_path_requires_known_absolute_base(self):
        for base in (None, "relative"):
            with self.subTest(base=base), self.assertRaises(actions.ActionError):
                actions.resolve_reference("资料/使用 说明.md", base)

    def test_shell_metacharacters_are_passed_as_one_filename(self):
        path = self.root / '$(touch BAD); "quoted".md'
        path.touch()
        with patch.object(actions.subprocess, "run") as run:
            actions.open_target(actions.resolve_reference(path.name, self.root), "reveal")
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "-R", "--", str(path)])
        self.assertNotIn("shell", run.call_args.kwargs)
        self.assertFalse((self.root / "BAD").exists())

    def test_open_uses_default_app_reveal_uses_finder(self):
        with patch.object(actions.subprocess, "run") as run:
            actions.open_target(self.file, "open")
        self.assertEqual(run.call_args.args[0], ["/usr/bin/open", "--", str(self.file)])

    def test_titles_allow_attention_prefix_but_reject_unknown_identity(self):
        for title in (f"{THREAD} | codex | title", f"[ ! ] Action Required | {THREAD[:29]}... | codex | title"):
            self.assertTrue(THREAD.startswith(actions.session_prefix(title)))
        for title in ("codex | title", "other-app", "x" * 29 + " | codex"):
            with self.subTest(title=title), self.assertRaises(actions.ActionError):
                actions.session_prefix(title)

    def pane(self):
        return {"pane_id": "w1:p1", "terminal_id": "t1", "agent": "codex", "cwd": str(self.root), "terminal_title": f"{THREAD[:29]}... | codex | title"}

    def rpc(self, method, params):
        if method == "pane.get":
            return {"pane": self.pane()}
        if method == "pane.process_info":
            return {"process_info": {"foreground_processes": [{"name": "codex", "pid": 10, "argv": ["codex", "resume", THREAD]}]}}
        self.fail(method)

    def test_live_codex_directory_wins_over_same_named_shell_file(self):
        other = self.root / "other-project"
        other.mkdir()
        (self.root / "README.md").write_text("wrong")
        (other / "README.md").write_text("correct")
        target = actions.target_for_context({"focused_pane_id": "w1:p1"}, "README.md", self.rpc, lambda prefix: str(other))
        self.assertEqual(target, other / "README.md")
        self.assertEqual(target.read_text(), "correct")

    def test_unknown_codex_directory_does_not_fall_back_to_shell(self):
        (self.root / "README.md").touch()
        def unavailable(prefix):
            raise actions.ActionError("unknown")
        with self.assertRaises(actions.ActionError):
            actions.target_for_context({"focused_pane_id": "w1:p1"}, "README.md", self.rpc, unavailable)

    def test_switching_thread_during_resolution_aborts(self):
        calls = []
        def rpc(method, params):
            result = self.rpc(method, params)
            if method == "pane.get":
                calls.append(method)
                if len(calls) > 1:
                    result["pane"]["terminal_title"] = "11234567-89ab-4def-8123-456789abcdef | codex"
            return result
        with self.assertRaises(actions.ActionError):
            actions.target_for_context({"focused_pane_id": "w1:p1"}, "资料/使用 说明.md", rpc, lambda _: str(self.root))

    def test_absolute_path_does_not_need_shared_codex_backend(self):
        def unavailable(prefix):
            self.fail("absolute paths must not need Codex RPC")
        self.assertEqual(actions.target_for_context({"focused_pane_id": "w1:p1"}, str(self.file), self.rpc, unavailable), self.file)

    def test_missing_pane_and_remote_codex_are_not_guessed(self):
        with self.assertRaises(actions.ActionError):
            actions.target_for_context({}, str(self.file), self.rpc)
        def remote(method, params):
            result = self.rpc(method, params)
            if method == "pane.process_info":
                result["process_info"]["foreground_processes"][0]["argv"].append("--remote=ws://example.invalid")
            return result
        with self.assertRaises(actions.ActionError):
            actions.target_for_context({"focused_pane_id": "w1:p1"}, "资料/使用 说明.md", remote)

    def rollout(self, messages):
        profile = self.root / 'profile'
        transcript = profile / 'sessions/2026/12/04' / f'rollout-{THREAD}.jsonl'
        transcript.parent.mkdir(parents=True, exist_ok=True)
        rows = [{'type': 'session_meta', 'payload': {'id': THREAD, 'cwd': str(self.root)}}]
        rows += [{'type': 'response_item', 'payload': {'type': 'message', 'role': role,
                  'content': [{'type': 'output_text', 'text': text}]}} for role, text in messages]
        transcript.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows))
        config = self.root / 'plugin-config'
        config.mkdir(exist_ok=True)
        (config / 'settings.json').write_text(json.dumps({'codex_home': str(profile)}))
        return transcript, {'HERDR_PLUGIN_CONFIG_DIR': str(config)}

    def label_target(self, label):
        return actions.target_for_context({'focused_pane_id': 'w1:p1',
                                           'invocation_source': 'local-file-label'},
                                          label, self.rpc, lambda _: str(self.root))

    def test_rendered_label_resolves_exact_current_thread_link_before_literal_file(self):
        label = '示例系统 PRD v0.4'
        (self.root / label).write_text('a different literal file')
        _, env = self.rollout([('assistant', f'已经写好 [{label}](<资料/使用 说明.md>)。')])
        with patch.dict(os.environ, env):
            self.assertEqual(self.label_target(label), self.file)

    def test_rendered_label_does_not_guess_from_a_version_fragment_or_other_roles(self):
        _, env = self.rollout([('assistant', '[示例系统 v0.4](<资料/使用 说明.md>)'),
                               ('user', '[v0.4](<资料/使用 说明.md>)')])
        with patch.dict(os.environ, env), self.assertRaises(actions.ActionError):
            self.label_target('v0.4')

    def test_rendered_label_with_two_destinations_is_rejected_even_if_literal_exists(self):
        (self.root / '报告.md').touch()
        _, env = self.rollout([('assistant', '[报告.md](<资料/使用 说明.md>) [报告.md](README.md)')])
        with patch.dict(os.environ, env), self.assertRaises(actions.ActionError):
            self.label_target('报告.md')

    def test_duplicate_titles_require_explicit_choice_bound_to_thread_and_candidates(self):
        alt = self.root / '其他.md'
        alt.touch()
        _, env = self.rollout([('assistant', '[报告](<资料/使用 说明.md>) [报告](其他.md)')])
        with patch.dict(os.environ, env):
            with self.assertRaises(actions.FileChoices) as exc:
                self.label_target('报告')
            options = exc.exception.options
            self.assertEqual(set(options.values()), {str(self.file), str(alt)})
            for token, dest in options.items():
                context = dict(focused_pane_id='w1:p1', invocation_source='local-file-label',
                               file_choice=token)
                self.assertEqual(actions.target_for_context(context, '报告', self.rpc,
                                 lambda _: str(self.root)), Path(dest))
            context['file_choice'] = str(self.file)
            with self.assertRaises(actions.ActionError):
                actions.target_for_context(context, '报告', self.rpc, lambda _: str(self.root))
            context['file_choice'] = token
            with patch.object(actions, 'codex_link_target', return_value='其他.md'):
                with self.assertRaises(actions.ActionError):
                    actions.target_for_context(context, '报告', self.rpc, lambda _: str(self.root))

    def test_picker_uses_only_the_selected_index_and_handles_cancel(self):
        options = {'a'*64: '/tmp/one.md', 'b'*64: '/tmp/two.md'}
        with patch.object(actions.subprocess, 'run') as run:
            run.return_value.stdout = '2\n'
            self.assertEqual(actions.choose_file(options, 'Desktop'), 'b'*64)
            run.return_value.stdout = '0\n'
            with self.assertRaises(actions.ChoiceCancelled):
                actions.choose_file(options, 'Desktop')
            run.return_value.stdout = '3\n'
            with self.assertRaises(actions.ActionError):
                actions.choose_file(options, 'Desktop')

    def test_rendered_label_from_wrong_transcript_directory_is_rejected(self):
        transcript, env = self.rollout([('assistant', '[查看讲义](<资料/使用 说明.md>)')])
        data = transcript.read_text().splitlines()
        meta = json.loads(data[0]);meta['payload']['cwd'] = str(self.root / 'other')
        transcript.write_text(json.dumps(meta) + '\n' + '\n'.join(data[1:]) + '\n')
        with patch.dict(os.environ, env), self.assertRaises(actions.ActionError):
            self.label_target('查看讲义')

    def test_rendered_links_honor_commonmark_and_decode_destination_once(self):
        literal = self.root / 'report%20draft(1).md';literal.touch()
        _, env = self.rollout([('assistant', f'[`报告` v0.4](<{literal.as_uri()}>)\n\n'
                               '```md\n[报告 v0.4](wrong.md)\n```')])
        with patch.dict(os.environ, env):
            self.assertEqual(self.label_target('报告 v0.4'), literal)

    def test_web_link_with_file_like_label_is_rejected(self):
        (self.root / 'report.md').touch()
        _, env = self.rollout([('assistant', '[report.md](https://example.invalid/report.md)')])
        with patch.dict(os.environ, env), self.assertRaises(actions.ActionError):
            self.label_target('report.md')

    def test_older_duplicate_outside_recent_tail_is_still_ambiguous(self):
        _, env = self.rollout([('assistant', '[report](old.md)'),
                               ('user', 'x' * (2 * 1024 * 1024 + 100)),
                               ('assistant', '[report](new.md)')])
        with patch.dict(os.environ, env), self.assertRaisesRegex(actions.ActionError, '多个目标'):
            self.label_target('report')

    def test_absolute_looking_label_is_resolved_before_literal_file(self):
        label = str(self.root / 'label.md')
        Path(label).touch()
        _, env = self.rollout([('assistant', f'[{label}](<资料/使用 说明.md>)')])
        with patch.dict(os.environ, env):
            self.assertEqual(self.label_target(label), self.file)

    def test_label_quotes_are_identity_and_parsed_destination_is_not_stripped(self):
        target = self.root / '`report.md`';target.touch()
        _, env = self.rollout([('assistant', '["report.md"](%60report.md%60) [report.md](wrong.md)')])
        with patch.dict(os.environ, env):
            self.assertEqual(self.label_target('"report.md"'), target)

    def test_fragment_of_formatted_title_cannot_open_a_same_named_literal(self):
        (self.root / 'report.md').touch()
        _, env = self.rollout([('assistant', '[Report **report.md**](correct.md)')])
        with patch.dict(os.environ, env), self.assertRaisesRegex(actions.ActionError, '更长的链接标题'):
            self.label_target('report.md')

    def test_agy_relative_file_uses_foreground_project_without_codex_history(self):
        other = self.root / 'agy-project';other.mkdir()
        target = other / '说明：从入门到协作.md';target.write_text('agy')
        def rpc(method, params):
            self.assertEqual(method, 'pane.get')
            return {'pane': {'pane_id': 'w1:p1', 'terminal_id': 'agy-terminal', 'agent': 'agy',
                             'cwd': str(self.root), 'foreground_cwd': str(other)}}
        self.assertEqual(actions.target_for_context({'focused_pane_id': 'w1:p1'}, target.name, rpc), target)


if __name__ == "__main__":
    unittest.main()
