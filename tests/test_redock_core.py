import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import redock_core as mobile


SID = '12345678-1234-4234-abcd-112233445566'


def info(addr='t4', sid=SID):
    return dict(address=addr, name=None, created_ms=100, pid=31, state='live',
                status={'state': 'idle', 'app': 'codex'},
                title=sid[:29] + '... | codex ⠐ 报告审阅 | project',
                labels={'where': 'project / 报告'},
                foreground={'pid': 94, 'name': 'codex', 'argv': ['codex'], 'cwd': '/project'})


class Inputs(unittest.TestCase):
    def test_labels_and_numeric_fallback(self):
        t = info()
        self.assertEqual(mobile.caption(t), 'project / 报告')
        t['labels']['where'] = 'project / 2'
        self.assertIn('报告审阅', mobile.caption(t))
        self.assertNotIn(SID[:8], mobile.caption(t))
        t['labels']['where'] = 'x / #(' + 'a'*100 + ')\n'
        self.assertNotIn('#', mobile.caption(t))
        self.assertNotIn('\n', mobile.caption(t))
        self.assertLessEqual(len(mobile.caption(t)), 48)

    def test_only_local_ready_codex(self):
        for change in [dict(address='remote/t4'), dict(state='finished'), dict(title='no id'),
                       dict(foreground={'name':'sh'}), dict(status={'app':'claude-code'})]:
            self.assertIsNone(mobile.prefix(dict(info(), **change)))
        self.assertEqual(mobile.prefix(info()), SID[:29])

    def test_pending_question_does_not_replace_a_terminal(self):
        t = info()
        for marker in ('!', '.'):
            pending = dict(t, title=f'[ {marker} ] Action Required | ' + t['title'])
            self.assertEqual(mobile.prefix(pending), SID[:29])
            self.assertEqual(mobile.key(pending), mobile.key(t))
        self.assertIsNone(mobile.prefix(dict(t, title='unrelated | ' + t['title'])))

    def test_reused_address_and_switched_thread_have_different_keys(self):
        a = info()
        for x in [dict(a, created_ms=103), dict(a, pid=2), info('t6'), info(sid='9'+SID[1:])]:
            self.assertNotEqual(mobile.key(a), mobile.key(x))
        self.assertEqual(mobile.key(a), mobile.key(dict(a, labels={'where':'new'})))

    def test_ambiguous_and_wrong_process_never_bind(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            sessions = root/'sessions/2000/01/02'
            sessions.mkdir(parents=True)
            path = sessions/f'rollout-{SID}.jsonl'
            path.write_text(json.dumps({'type':'session_meta','payload':{'id':SID,'cwd':'/project'}})+'\n')
            t = info()
            t['foreground']['argv'].append('--no-daemon')
            with patch.object(mobile, 'has_transcript', return_value=True):
                self.assertEqual(mobile.bindings([t], root)['t4']['session_id'], SID)
                self.assertFalse(mobile.bindings([t,dict(t,address='t6')],root))
                path.with_name('extra-'+SID+'.jsonl').write_text(path.read_text())
                self.assertFalse(mobile.bindings([t],root))
                path.with_name('extra-'+SID+'.jsonl').unlink()
                path.write_text('{}')
                self.assertFalse(mobile.bindings([t],root))
            with patch.object(mobile, 'has_transcript', return_value=False):
                self.assertFalse(mobile.bindings([t],root))

    def test_chat_uses_the_existing_pane_only(self):
        env = mobile.chat_environment({'HOME': '/tmp/example', 'REDOCK_RUNTIME_ID': 'x',
                                       'HERDR_PANE_ID':'w1:p2','HC_SESSION':'stale','PATH':'/bin'},
                                      Path('/example'), '/example/socket,23,1','%8')
        self.assertEqual(env['TMUX_PANE'],'%8')
        self.assertEqual(env['TMUX'],'/example/socket,23,1')
        self.assertNotIn('REDOCK_RUNTIME_ID',env)
        self.assertNotIn('HERDR_PANE_ID',env)
        self.assertNotIn('HC_SESSION',env)
        self.assertEqual(env['CODEX_HOME'],'/example')

    def test_conflicting_registry_never_rebound(self):
        row = dict(session_id=SID, agent='codex', session_state='active',
                   terminal=dict(kind='tmux',session='redock-core',pane_id='%9'),multiplexer_socket='/tmp/test')
        self.assertEqual(mobile.binding_state([row], SID, '/tmp/test', '%9'), 'ok')
        self.assertEqual(mobile.binding_state([row], SID, '/tmp/test', '%8'), 'missing')
        self.assertEqual(mobile.binding_state([row], 'different', '/tmp/test', '%9'), 'conflict')

    def test_expire_only_missing_managed_panes_after_matching_owner_and_socket(self):
        base = dict(session_id=SID, agent='codex', session_state='active',
                    terminal=dict(kind='tmux',session='redock-core',pane_id='%9'),
                    multiplexer_socket='/tmp/test',cwd='/demo',transcript_path='/tmp/example.jsonl')
        rows = [base, dict(base,session_state='ended'), dict(base, multiplexer_socket='/other'),
                dict(base,agent='claude'), dict(base,terminal=dict(base['terminal'],pane_id='%1')),
                dict(base,terminal=dict(base['terminal'],session='other'))]
        with patch.object(mobile,'chat_event') as emit:
            mobile.retire_missing(rows, '/tmp/test,123,0', {'%1'})
            emit.assert_called_once_with(base,'/tmp/test,123,0','%9','SessionEnd')

    def test_closed_pane_and_older_chat_never_match_live_input(self):
        self.assertFalse(mobile.visible({'address':'t1','pane':'%1','chat':'conflict'}, 't1', '%1'))
        self.assertFalse(mobile.visible({'address':'t1','pane':'%1','chat':'ok'}, 't2', '%1'))
        self.assertTrue(mobile.visible({'address':'t1','pane':'%1','chat':'ok'}, 't1', '%1'))

if __name__ == '__main__':
    unittest.main()
