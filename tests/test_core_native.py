import sys
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
sys.path.insert(0, str(ROOT / 'plugins/local-files'))
import file_actions
import redock_codex
import redock_core
import redock_reconcile

SID = '12345678-1234-4234-abcd-112233445566'
PREFIX = SID[:29]
OLD = PREFIX + '... | codex ⠼ 示例说明 | Demo'
NEW = '示例说明 | Demo | ' + PREFIX + '... | codex ⠼'


class Titles(unittest.TestCase):
    def sample(self, title):
        return dict(address='t4', pane_id='w1:p2', agent='codex', state='live',
                    title=title, terminal_title=title, labels={'where': 'Demo / 2'},
                    status={'app': 'codex'}, foreground={'name':'codex','pid': 123})

    def check(self, title, expected):
        entry = self.sample(title)
        def rpc(method, params):
            if method == 'pane.list':
                return {'panes':[entry]}
            return {'process_info': {'foreground_processes':[{'name':'codex','argv':['codex']}]}}
        self.assertEqual(redock_core.prefix(entry), expected)
        self.assertEqual(redock_reconcile.title_prefix(entry), expected)
        self.assertEqual(bool(redock_codex.matching_panes(SID, rpc)), bool(expected))
        if expected:
            self.assertEqual(file_actions.session_prefix(title), expected)
        else:
            with self.assertRaises(file_actions.ActionError):
                file_actions.session_prefix(title)

    def test_both_orders_keep_original_identity_and_caption(self):
        for title in [OLD, NEW, '[ ! ] Action Required | ' + NEW,
                      '[ . ] Action Required | ' + NEW, NEW.replace('...', '…')]:
            with self.subTest(title=title):
                self.check(title, PREFIX)
                self.assertEqual(redock_core.caption(self.sample(title)), 'Demo / 示例说明')
        self.check(NEW.replace(PREFIX+'...',SID), SID)

    def test_no_confused_targets(self):
        for title in ['no id', NEW+' | mystery', OLD+' | '+NEW,
                      NEW.replace(PREFIX,'a'*29), NEW.replace('codex','python')]:
            with self.subTest(title=title):
                self.check(title, None)

    def test_existing_titles_without_a_topic(self):
        self.check('Demo | '+PREFIX+'... | codex', PREFIX)
        self.assertEqual(redock_core.prefix(self.sample(OLD)), redock_core.prefix(self.sample(NEW)))


class Takeover(unittest.TestCase):
    def setUp(self):
        import core_takeover
        self.guard = core_takeover
        self.peer = '100.64.0.4'
        self.env = dict(REDOCK_TERM_PROGRAM='redock', REDOCK_RUNTIME_ID='runtime-1',
                        HC_SESSION='default', SSH_CONNECTION=self.peer+' 123 100.64.0.3 22')
        self.old = core_takeover.View(41, 40, 101., 98., 'ttys008', 't2', 'old', self.peer)
        self.new = core_takeover.View(82, 81, 112., 110., 'ttys010', 't5', 'new', self.peer)

    def test_exact_attach_and_phone_only(self):
        fn = self.guard.target
        self.assertEqual(fn(['hc','attach','t2'],self.env,[self.peer]), ('t2',self.peer))
        for cmd in [['hc','attach','other/t2'], ['hc','server','start'], ['hc','attach'],
                    ['hc','attach','t2','--observe'], ['hc','connect'], ['sh','attach','t1']]:
            self.assertIsNone(fn(cmd,self.env,[self.peer]))
        for changes in [dict(HC_SESSION='extra'),dict(REDOCK_TERM_PROGRAM='other'),
                        dict(REDOCK_RUNTIME_ID=''),dict(SSH_CONNECTION='100.64.0.9 34 x y')]:
            self.assertIsNone(fn(['hc','attach','t2'],dict(self.env,**changes),[self.peer]))

    def test_same_phone_only_after_settling(self):
        a,b = self.old,self.new
        self.assertEqual(self.guard.plan([a,b],114),[])
        self.assertEqual(self.guard.plan([a,b],120),[(a,b)])
        self.assertEqual(self.guard.plan([a,b._replace(peer='100.64.0.5')],120),[])
        self.assertEqual(self.guard.plan([a],120),[])
        self.assertEqual(self.guard.plan([a,b._replace(born=a.born)],120),[])

    def test_stale_decision_has_no_effect(self):
        a,b=self.old,self.new
        for changed in [[a],[a._replace(born=105.),b],[a,b._replace(parent_born=111.)],
                        [a,b._replace(runtime='changed')],[a,b,b._replace(pid=88,born=119.)]]:
            with patch.object(self.guard,'scan',return_value=changed), patch.object(self.guard.os,'kill') as kill:
                self.assertFalse(self.guard.retire(a,b,[self.peer]))
                kill.assert_not_called()

    def test_signal_only_old_view(self):
        with patch.object(self.guard,'scan',return_value=[self.old,self.new]), patch.object(self.guard.os,'kill') as kill:
            self.assertTrue(self.guard.retire(self.old,self.new,[self.peer]))
            kill.assert_called_once_with(41,self.guard.signal.SIGTERM)
