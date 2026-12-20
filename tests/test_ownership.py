"""Fake clock, actual guard/mixin, native DSP boundary; no wall-clock waiting."""
import time
import unittest
from unittest.mock import patch
from test_guard import Receiver, FakeSource, SdrService, Kind, guard, receiver_module, mods, config
import sys
import types

class Dsp:
    def __init__(self):
        self.props = {}
    def setProperties(self, params):
        if params.get('mod') == 'invalid':
            raise ValueError('native rejected')
        self.props.update(params)

class Tests(unittest.TestCase):
    def setUp(self):
        p=patch.dict(sys.modules,mods);p.start();self.addCleanup(p.stop)
        self.now=1000.0
        p=patch.object(time,'monotonic',side_effect=lambda:self.now);p.start();self.addCleanup(p.stop)
        self.a=FakeSource('a');self.b=FakeSource('b')
        SdrService.sources={'a':self.a,'b':self.b}
        self.policy={'revision':'r','settings':{'mode':'owner','owner_idle_minutes':1,'owner_warning_seconds':10}}
        p=patch.object(receiver_module,'allocation_config',side_effect=lambda:(config[0],self.policy));p.start();self.addCleanup(p.stop)
        receiver_module.continuity._leases.clear();self.addCleanup(receiver_module.continuity._leases.clear)
        self.owner=Receiver();self.owner._srInit();self.assertTrue(self.owner.setSdr('a'))
    def client(self,source='a'):
        c=Receiver();c._srInit();self.assertTrue(c.setSdr(source));return c
    def role(self,c):
        c._srRole();return c.events[-1]
    def advance(self,seconds):
        self.now+=seconds
    def test_expiry_transfers_fifo_without_hardware_change(self):
        second=self.client();third=self.client()
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
        self.advance(59);self.assertEqual(self.role(self.owner)['remaining_ms'],1000)
        self.advance(1);self.assertEqual(self.role(self.owner)['role'],'member')
        self.assertEqual(self.role(second)['remaining_ms'],60000);self.assertEqual(self.role(third)['role'],'member')
        self.advance(60);self.assertEqual(self.role(third)['role'],'owner')
        self.advance(60);self.assertEqual(self.role(self.owner)['role'],'owner')
        self.assertEqual(self.a.changes,[]);self.assertEqual(len(self.a.users),3)
    def test_server_sweep_without_browser_poll(self):
        c=self.client()
        self.advance(60)
        with patch.dict(sys.modules,{"owrx.smart_receiver.receiver":receiver_module,"owrx.smart_receiver.guard":guard}):
            receiver_module.ownership.expire_due()
        self.assertIs(receiver_module.ownership.state(self.a).current(),c)
        self.assertEqual(self.a.changes,[])
    def test_solo_timeout_vacant_and_join(self):
        self.advance(60);self.assertEqual(self.role(self.owner)['role'],'vacant')
        self.advance(60);self.assertEqual(self.role(self.owner)['role'],'vacant')
        c=self.client();self.assertEqual(self.role(c)['role'],'owner');self.assertEqual(self.role(self.owner)['role'],'member')
    def test_solo_real_activity_reclaims(self):
        self.advance(60);self.assertEqual(self.role(self.owner)['role'],'vacant')
        self.assertTrue(self.owner._srSetFrequency(self.a.freq))
        self.assertEqual(self.role(self.owner)['role'],'vacant')
        self.assertTrue(self.owner._srSetFrequency(self.a.freq+1000))
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
    def test_poll_and_member_dsp_do_not_renew(self):
        other=self.client();self.owner.dsp=Dsp();other.dsp=Dsp()
        self.owner._srDspProperties(self.owner.dsp,{'offset_freq':10})
        other._srDspProperties(other.dsp,{'offset_freq':10})
        for i in range(6):
            self.advance(10)
            other._srDspProperties(other.dsp,{'offset_freq':20+i})
            self.owner._srDspProperties(self.owner.dsp,{'offset_freq':10,'squelch_level':i})
            self.role(self.owner)
        self.assertEqual(self.role(other)['role'],'owner')
        self.assertEqual(self.role(self.owner)['role'],'member')
    def test_owner_dsp_changes_extend_and_noop_initial_invalid_do_not(self):
        c=self.client();self.owner.dsp=Dsp()
        self.advance(30);self.owner._srDspProperties(self.owner.dsp,{'offset_freq':10,'mod':'usb'})
        self.assertEqual(self.role(self.owner)['remaining_ms'],30000) # first batch
        self.advance(10);self.owner._srDspProperties(self.owner.dsp,{'offset_freq':20})
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
        self.advance(10);self.owner._srDspProperties(self.owner.dsp,{'mod':'lsb'})
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
        self.advance(10);self.owner._srDspProperties(self.owner.dsp,{'low_cut':300})
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
        self.advance(10);self.owner._srDspProperties(self.owner.dsp,{'low_cut':300})
        with self.assertRaises(ValueError):self.owner._srDspProperties(self.owner.dsp,{'mod':'invalid'})
        self.assertEqual(self.role(self.owner)['remaining_ms'],50000)
        self.owner.dsp=Dsp();self.owner._srDspProperties(self.owner.dsp,{'offset_freq':100})
        self.assertEqual(self.role(self.owner)['remaining_ms'],50000)
        self.advance(50);self.assertEqual(self.role(c)['role'],'owner')
    def test_switch_without_poll_always_checks_expiry_and_confirmation(self):
        c=self.client();self.advance(50)
        self.assertFalse(self.owner.setProfile('a','40m'))
        token=self.owner.events[-1]['token']
        self.advance(10)
        self.assertFalse(self.owner._srConfirm(token,False));self.assertEqual(self.a.profile,'20m')
        self.assertFalse(self.owner.setProfile('a','40m'));self.assertIn('listeners',self.owner.logs[-1])
        self.assertFalse(c.setProfile('a','40m'));self.assertEqual(c.events[-1]['event'],'confirm')
        self.assertTrue(c._srConfirm(c.events[-1]['token'],False))
        self.assertEqual(self.a.profile,'40m');self.assertEqual(self.role(c)['remaining_ms'],60000)
    def test_pending_activity_during_busy_hardware_gate(self):
        c=self.client();self.owner.dsp=Dsp();self.owner._srDspProperties(self.owner.dsp,{'offset_freq':10})
        self.advance(58)
        guard.operation_gate.acquire()
        try:self.owner._srDspProperties(self.owner.dsp,{'offset_freq':20})
        finally:guard.operation_gate.release()
        self.advance(3)
        self.assertEqual(self.role(self.owner)['remaining_ms'],57000)
        self.assertEqual(self.role(c)['role'],'member')
    def test_resume_preserves_original_deadline(self):
        self.policy['settings']['resume_owner']=True
        c=self.client();self.advance(40);token=self.role(self.owner)['resume_token']
        self.owner._srClose();self.a.removeClient(self.owner);self.assertEqual(self.role(c)['role'],'owner')
        self.advance(5);new=self.client();new._srRole(resume=token)
        self.assertTrue(new.events[-1]['resumed']);self.assertEqual(new.events[-1]['remaining_ms'],15000)
        self.advance(15);self.assertEqual(self.role(c)['role'],'owner')
    def test_expired_resume_denied(self):
        self.policy['settings']['resume_owner']=True
        c=self.client();self.advance(55);token=self.role(self.owner)['resume_token']
        self.owner._srClose();self.a.removeClient(self.owner)
        self.advance(5);new=self.client();new._srRole(resume=token)
        self.assertNotIn('resumed',new.events[-1]);self.assertEqual(self.role(c)['role'],'owner')
    def test_timeout_disabled_and_other_modes(self):
        c=self.client();self.policy['settings']['owner_timeout']=False
        self.advance(10000);self.assertEqual(self.role(self.owner)['role'],'owner')
        self.assertNotIn('remaining_ms',self.role(self.owner))
        self.policy['settings']['owner_timeout']=True;self.policy['settings']['mode']='protected'
        self.assertNotIn('remaining_ms',self.role(self.owner))
        self.policy['settings']['mode']='owner'
        self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
    def test_background_and_receiver_independence(self):
        self.a.background.append(object());c=self.client('b')
        self.advance(30);self.owner._srSetFrequency(self.a.freq+100)
        self.advance(30);self.assertEqual(self.role(c)['role'],'vacant')
        self.assertEqual(self.role(self.owner)['remaining_ms'],30000)
    def test_fresh_profile_switch_renews_but_same_profile_does_not(self):
        self.advance(40);self.assertTrue(self.owner.setProfile('a','20m'))
        self.assertEqual(self.role(self.owner)['remaining_ms'],20000)
        self.assertTrue(self.owner.setProfile('a','40m'));self.assertEqual(self.role(self.owner)['remaining_ms'],60000)
    def test_duration_change_keeps_transferred_owner(self):
        c=self.client();self.advance(60);self.assertEqual(self.role(c)['role'],'owner')
        self.advance(10);self.policy['settings']['owner_idle_minutes']=2
        self.assertEqual(self.role(c)['remaining_ms'],110000)
        self.assertEqual(self.role(self.owner)['role'],'member')
    def test_duration_change_applies_without_restart(self):
        self.advance(30);self.policy['settings']['owner_idle_minutes']=2
        self.assertEqual(self.role(self.owner)['remaining_ms'],90000)
if __name__=='__main__':unittest.main()
