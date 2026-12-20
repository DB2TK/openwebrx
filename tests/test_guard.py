"""Exercise the actual V4 methods extracted from source, with fake hardware.
No connector, real SDR or native extension is needed for these unit tests.
"""
import ast, importlib.util, logging, pathlib, sys, threading, time, types, unittest
from enum import Enum
from unittest.mock import patch
ROOT=pathlib.Path(__file__).resolve().parents[1]
# The actual package is imported below, with fake native dependencies.
class State(Enum): RUNNING=1; STOPPED=2; STARTING=3; STOPPING=4; TUNING=5
class Kind(Enum): USER=1; BACKGROUND=2
class Scheduler: pass
class FakeSource:
    def __init__(self,id):
        self.id=id; self.profile='20m'; self.users=[]; self.background=[]; self.enabled=True; self.failed=False;self.state=State.RUNNING;self.locked=False;self.freq=14175000; self.changes=[]; self.hook=lambda:None
    def getId(self): return self.id
    def getProfileId(self): return self.profile
    def getProfiles(self): return {'20m':dict(name='20m',center_freq=14175000,samp_rate=500000,start_freq=14070000,start_mod='usb'),'40m':dict(name='40m',center_freq=7150000,samp_rate=500000,start_freq=7070000,start_mod='lsb')}
    def getName(self): return self.id
    def getProfileName(self): return self.profile
    def isEnabled(self): return self.enabled
    def isFailed(self): return self.failed
    def isLocked(self,p): return self.locked
    def getState(self): return self.state
    def getProps(self): return {'center_freq':self.freq,'samp_rate':500000}
    def getClients(self,k): return self.users if k==Kind.USER else self.background
    def hasClients(self,k): return bool(self.getClients(k))
    def addClient(self,c): self.users.append(c)
    def removeClient(self,c):
        if c in self.users: self.users.remove(c)
    def activateProfile(self,p): self.hook();self.profile=p; self.freq=self.getProfiles()[p]['center_freq']; self.changes.append(p)
    def setCenterFreq(self,f): self.freq=f;self.changes.append(f)
class SdrService:
    sources={}
    @classmethod
    def getSource(cls,id):return cls.sources.get(id)
    @classmethod
    def getAvailableProfileNames(cls):return {sid+'|'+pid:sid+' '+pid for sid,source in cls.sources.items() if source.enabled and not source.failed for pid in source.getProfiles()}
    @classmethod
    def getFirstSource(cls):return next(iter(cls.sources.values()),None)
class Registry:
    @classmethod
    def getSharedInstance(cls):return cls()
    def banClient(self,c,m):c.banned=True
class Stack(dict):
    def removeLayerByPriority(self,_):pass
class Base:
    def __init__(self,s=None):
        self.sdr=s;self._sr_closed=False;self._sr_retry=None;self._sr_retry_lock=threading.Lock();self.lastProfileChange=time.time()-100;self.robotAlert=0;self.stack=Stack(bot_ban_enabled=False);self.logs=[];self.config=[];self.banned=False;self.events=[];self._sr_confirmation=None
        if s:s.addClient(self)
    def send(self,m):self.events.append(m['value'])
    def write_log_message(self,m):self.logs.append(m)
    def write_config(self,c):self.config.append(c)
    def stopDsp(self):pass
    def handleNoSdrsAvailable(self):pass
    def _allowed(self, params=None):return not self.stack.get("magic_key") or (params or {}).get("key")==self.stack["magic_key"]
handlers={}
config=({sid+'|'+p:{'group':p,'native_name':sid+' '+p} for sid in ('a','b','c') for p in ('20m','40m')},{'group_priorities':{'20m':['b','a','c'],'40m':['b','a','c']}})
def native_module(name, **attrs):
    m=types.ModuleType(name);m.__dict__.update(attrs);return m
# Isolate imported extension modules from the native test fixtures.
import importlib
owrx=native_module('owrx',__path__=[str(ROOT/'owrx')])
mods={'owrx':owrx,
      'owrx.sdr':native_module('owrx.sdr',SdrService=SdrService),
      'owrx.source':native_module('owrx.source',SdrSourceState=State,SdrClientClass=Kind),
      'owrx.client':native_module('owrx.client',ClientRegistry=Registry),
      'owrx.connection':native_module('owrx.connection'),
      'owrx.service':native_module('owrx.service',Services=types.SimpleNamespace(handlers=handlers)),
      'owrx.service.schedule':native_module('owrx.service.schedule',ServiceScheduler=Scheduler)}
with patch.dict(sys.modules,mods):
    guard=importlib.import_module('owrx.smart_receiver.guard')
    shim=importlib.import_module('owrx.smart_receiver_guard')
    receiver_module=importlib.import_module('owrx.smart_receiver.receiver')
    class Receiver(receiver_module.SmartReceiverMixin,Base): pass
    mods['owrx.connection'].OpenWebRxReceiverClient=Receiver
    receiver_module.allocation_config=lambda:config
    receiver_module.ownership._ensure_sweeper=lambda:None  # deterministic fake-clock tests; sweep tested separately
# Keep local imports inside the mixin pointed at the same native fixtures during tests.
ns=dict(vars(guard),threading=threading,time=time,SdrSourceState=State,SdrClientClass=Kind,SdrService=SdrService,ClientRegistry=Registry,logger=logging.getLogger('test'),Base=Base)
def extract(file,cls,methods,name,base='object'):
    node=next(n for n in ast.parse((ROOT/file).read_text()).body if isinstance(n,ast.ClassDef) and n.name==cls)
    node.name=name;node.bases=[ast.Name(id=base,ctx=ast.Load())];node.keywords=[];node.decorator_list=[];node.body=[n for n in node.body if isinstance(n,ast.FunctionDef) and n.name in methods]
    module=ast.fix_missing_locations(ast.Module(body=[node],type_ignores=[]));exec(compile(module,str(file),'exec'),ns);return ns[name]
Sched=extract('owrx/service/schedule.py','ServiceScheduler',{'selectProfile','_selectProfileGuarded'},'Sched')
Handler=extract('owrx/service/__init__.py','ServiceHandler',{'updateServices'},'Handler')
class Tests(unittest.TestCase):
    def setUp(self):
        patcher=patch.dict(sys.modules,mods);patcher.start();self.addCleanup(patcher.stop)
        self.a=FakeSource('a');self.b=FakeSource('b');SdrService.sources={'a':self.a,'b':self.b};handlers.clear();self.user=Receiver(self.a)
    def test_shared_gate_identity(self):
        self.assertIs(shim.operation_gate,guard.operation_gate)
        self.assertIs(receiver_module.operation_gate,guard.operation_gate)
    def test_native_dispatch_and_lifecycle(self):
        self.user._srInit();self.user.stack.update(allow_center_freq_changes=True,magic_key='secret')
        self.user._srHandleMessage({'type':'selectprofile','params':{'profile':'a|40m','key':'secret'}})
        self.assertEqual(self.a.getProfileId(),'40m')
        self.user._srHandleMessage({'type':'setfrequency','params':{'frequency':7000000,'key':'wrong'}})
        self.assertNotEqual(self.a.freq,7000000)
        self.user._srHandleMessage({'type':'setfrequency','params':{'frequency':7000000,'key':'secret'}})
        self.assertEqual(self.a.freq,7000000)
        self.user._srClose();self.assertFalse(self.user.setProfile('a','20m'))
    def test_solo_and_internal_dsp(self):
        self.a.users.extend([object(),object()]);self.assertTrue(self.user.setProfile('a','40m'));self.assertEqual(self.a.changes,['40m'])
    def test_other_listener_same_source(self):
        Receiver(self.a);self.assertFalse(self.user.setProfile('a','40m'));self.assertEqual(self.a.changes,[]);self.assertIn('alternative_available',self.user.logs[-1])
    def test_rejection_preserves_old_source(self):
        Receiver(self.b);self.assertFalse(self.user.setProfile('b','40m'));self.assertIs(self.user.sdr,self.a);self.assertIn(self.user,self.a.users);self.assertNotIn(self.user,self.b.users);self.assertEqual(self.user.config[-1],{'sdr_id':'a','profile_id':'20m'})
    def test_join_without_retune(self):
        Receiver(self.b);self.b.freq=123;self.assertTrue(self.user.setProfile('b','20m'));self.assertEqual(self.b.changes,[]);self.assertEqual(self.b.freq,123);self.assertIs(self.user.sdr,self.b)
    def test_free_target(self):
        self.b.state=State.STOPPED;self.assertTrue(self.user.setProfile('b','40m'));self.assertEqual(self.b.changes,['40m']);self.assertIs(self.user.sdr,self.b)
    def test_decoder(self):
        handlers['b']=types.SimpleNamespace(source=self.b,services=[object()]);self.assertTrue(self.user.setProfile('b','40m'));self.assertTrue(self.user.setProfile('b','20m'))
    def test_scheduler_alone(self):
        self.b.background=[Scheduler()];self.assertTrue(self.user.setProfile('b','40m'))
    def test_other_background(self):
        self.b.background=[object()];self.assertTrue(self.user.setProfile('b','40m'))
    def test_background_with_other_listener(self):
        Receiver(self.b); self.b.background=[object()]
        handlers['b']=types.SimpleNamespace(source=self.b,services=[object()])
        self.assertFalse(self.user.setProfile('b','40m'))
        self.assertIn('listeners',self.user.logs[-1])
        self.assertTrue(self.user.setProfile('b','20m'))
    def test_background_center_frequency(self):
        self.a.background=[object()]
        handlers['a']=types.SimpleNamespace(source=self.a,services=[object()])
        self.assertTrue(self.user._srSetFrequency(7000000))
        Receiver(self.a);self.assertFalse(self.user._srSetFrequency(7100000))
    def test_solo_with_decoder(self):
        handlers['a']=types.SimpleNamespace(source=self.a,services=[object()])
        self.assertTrue(self.user.setProfile('a','40m'))
    def test_key_and_invalid(self):
        self.b.locked=True;self.assertFalse(self.user.setProfile('b','40m'));self.assertFalse(self.user.setProfile('b','none',True));self.assertFalse(self.user.setProfile('none','40m'));self.assertFalse(self.user.setSdr('none'));self.assertTrue(self.user.setProfile('b','40m',True))
    def test_magic_key_not_override(self):
        Receiver(self.b);self.assertFalse(self.user.setProfile('b','40m',True))
    def test_unavailable(self):
        for attr,value,old in [('enabled',False,True),('failed',True,False),('state',State.STARTING,State.RUNNING)]:
            setattr(self.b,attr,value);self.assertFalse(self.user.setProfile('b','40m'));setattr(self.b,attr,old)
    def test_center_frequency(self):
        self.assertTrue(self.user._srSetFrequency(7000000));Receiver(self.a);self.assertFalse(self.user._srSetFrequency(7100000));self.assertTrue(self.user._srSetFrequency(7000000));self.assertEqual(self.a.freq,7000000)
        for value in (None,True,'123',float('nan'),float('inf'),-1):self.assertFalse(guard.valid_frequency(value))
    def test_concurrent_requests(self):
        other=Receiver(self.a);entered=threading.Event();resume=threading.Event();result=[]
        def hook():entered.set();assert resume.wait(2)
        self.b.hook=hook;t=threading.Thread(target=lambda:result.append(self.user.setProfile('b','40m')));t.start()
        try:
            self.assertTrue(entered.wait(2));self.assertFalse(other.setProfile('b','20m'));self.assertIn('busy',other.logs[-1]);self.assertFalse(other.setSdr('b'))
        finally:resume.set();t.join(2)
        self.assertEqual(result,[True]);self.assertFalse(other.setProfile('b','20m'));self.assertTrue(other.setProfile('b','40m'));self.assertEqual(self.b.changes,['40m'])
    def test_scheduler_and_decoder_gate(self):
        sched=Sched();sched.source=self.a;sched.schedule=None;sched.scheduleSelection=lambda:events.append('retry scheduler');sched._setCurrentEntry=lambda e:events.append('schedule');events=[]
        handler=Handler();handler.running=True;handler._scheduleServiceStartup=lambda:events.append('retry decoder');handler._updateServicesGuarded=lambda:events.append('decoder')
        with guard.operation_gate:sched.selectProfile();handler.updateServices()
        self.assertEqual(events,['retry scheduler','retry decoder']);sched.selectProfile();self.assertNotIn('schedule',events);handler.updateServices();self.assertIn('decoder',events)
        self.a.users.clear();sched.selectProfile();self.assertIn('schedule',events)
    def test_gate_released_on_exception(self):
        def fail():raise RuntimeError('hardware')
        self.b.hook=fail
        with self.assertRaises(RuntimeError):self.user.setProfile('b','40m')
        self.assertTrue(guard.operation_gate.acquire(False));guard.operation_gate.release()
    def test_default_attach_deferred(self):
        new=Receiver();
        with guard.operation_gate:self.assertFalse(new.setSdr());self.assertIsNotNone(new._sr_retry)
        deadline=time.monotonic()+2
        while new.sdr is None and time.monotonic()<deadline:time.sleep(.02)
        self.assertIs(new.sdr,self.a)
    def test_auto_share_packs_existing_listeners(self):
        Receiver(self.b); Receiver(self.b)
        self.assertTrue(self.user.setProfile('a','20m',automatic=True))
        self.assertIs(self.user.sdr,self.b); self.assertFalse(self.b.changes)
        self.assertEqual(self.user.events[-2]['profile'],'b|20m')
    def test_auto_free_with_priority(self):
        other=Receiver(self.a)
        self.assertTrue(self.user.setProfile('a','40m',automatic=True))
        self.assertIs(self.user.sdr,self.b);self.assertEqual(self.b.changes,['40m']);self.assertIs(other.sdr,self.a)
    def test_manual_not_redirected(self):
        Receiver(self.a)
        self.assertFalse(self.user.setProfile('a','40m'));self.assertIs(self.user.sdr,self.a)
        self.assertIn('alternative_available',self.user.logs[-1]);self.assertEqual(self.b.changes,[])
    def test_owner_confirm_and_transfer(self):
        other=Receiver(self.a);Receiver(self.b)
        self.assertFalse(other.setProfile('a','40m',automatic=True));self.assertIn('no_capacity',other.logs[-1])
        self.assertFalse(self.user.setProfile('a','40m',automatic=True)); event=self.user.events[-1]
        self.assertEqual(event['event'],'confirm');self.assertEqual(event['others'],1);self.assertEqual(self.a.changes,[])
        self.assertFalse(other._srConfirm(event['token'],False))
        self.assertTrue(self.user._srConfirm(event['token'],False));self.assertEqual(self.a.changes,['40m'])
        self.assertIn('owner_changed',other.logs[-1]);self.assertFalse(self.user._srConfirm(event['token'],False))
        self.a.removeClient(self.user);self.user.sdr=None;other._srRole();self.assertEqual(other.events[-1]['role'],'owner')
    def test_confirmation_invalidated_by_new_join(self):
        Receiver(self.a);Receiver(self.b)
        self.assertFalse(self.user.setProfile('a','40m',automatic=True)); token=self.user.events[-1]['token']
        Receiver(self.a);self.assertFalse(self.user._srConfirm(token,False));self.assertEqual(self.a.changes,[])
    def test_confirmation_expired(self):
        Receiver(self.a);Receiver(self.b)
        self.user.setProfile('a','40m',automatic=True);token=self.user.events[-1]['token']
        with patch.object(time,'monotonic',return_value=time.monotonic()+31):self.assertFalse(self.user._srConfirm(token,False))
        self.assertEqual(self.a.changes,[])
    def test_confirmation_invalidated_when_alternative_frees(self):
        Receiver(self.a);b=Receiver(self.b)
        self.user.setProfile('a','40m',automatic=True);token=self.user.events[-1]['token']
        self.b.removeClient(b);self.assertFalse(self.user._srConfirm(token,False));self.assertIn('alternative_available',self.user.logs[-1])
    def test_auto_avoids_retuned_profile(self):
        Receiver(self.b);self.b.freq=7100000
        self.assertTrue(self.user.setProfile('a','20m',automatic=True));self.assertIs(self.user.sdr,self.a)
    def test_auto_locked_target(self):
        self.b.locked=True;Receiver(self.a)
        self.assertFalse(self.user.setProfile('a','40m',automatic=True));self.assertEqual(self.user.events[-1]['event'],'confirm')
        self.assertFalse(self.user.setProfile('b','40m'));self.assertEqual(self.a.changes,[])
    def test_auto_rechecks_window(self):
        self.b.getProfiles=lambda:{'40m':dict(name='40m',center_freq=20000000,samp_rate=500000,start_freq=20000000,start_mod='lsb')}
        self.assertTrue(self.user.setProfile('a','40m',automatic=True));self.assertIs(self.user.sdr,self.a)
    def test_background_with_auto(self):
        Receiver(self.a);self.b.background=[object()]
        self.assertTrue(self.user.setProfile('a','40m',automatic=True));self.assertIs(self.user.sdr,self.b)
    def policy(self, **settings):
        return config[0],{**config[1],'settings':settings}
    def test_strict_mode_denies_auto_and_force(self):
        Receiver(self.a)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(mode='protected')):
            self.assertFalse(self.user.setProfile('a','40m',automatic=True))
            self.assertFalse(self.user.setProfile('a','40m'))
            self.assertFalse(any(e['event']=='confirm' for e in self.user.events))
    def test_smart_mode_allocation_without_force(self):
        Receiver(self.a)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(mode='smart')):
            self.assertTrue(self.user.setProfile('a','40m',automatic=True));self.assertIs(self.user.sdr,self.b)
            Receiver(self.b);self.a.activateProfile("40m");Receiver(self.a)
            self.assertFalse(self.user.setProfile('b','20m',automatic=True))
            self.assertFalse(any(e['event']=='confirm' for e in self.user.events))
    def test_owner_only_no_automatic(self):
        Receiver(self.a)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(mode='owner')):
            self.assertFalse(self.user.setProfile('a','40m',automatic=True))
            self.assertFalse(self.user.setProfile('a','40m'))
            self.assertEqual(self.user.events[-1]['event'],'confirm')
            self.assertTrue(self.user._srConfirm(self.user.events[-1]['token'],False))
    def test_classic_preserves_magic_key(self):
        Receiver(self.a)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(mode='classic')):
            self.a.locked=True;self.assertFalse(self.user.setProfile('a','40m'))
            self.a.locked=False;self.assertTrue(self.user.setProfile('a','40m'))
    def test_disabled_manager_rejects_smart_request(self):
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(enabled=False)):
            self.assertFalse(self.user.setProfile('a','40m',smart_manual=True))
            self.assertFalse(self.user.setProfile('a','40m',automatic=True))
            self.assertTrue(self.user.setProfile('a','40m'))
    def test_force_disabled(self):
        Receiver(self.a);Receiver(self.b)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(force=False)):
            self.assertFalse(self.user.setProfile('a','40m',automatic=True))
            self.assertFalse(any(e['event']=='confirm' for e in self.user.events))
    def test_manual_and_auto_flags(self):
        mapping={k:dict(v) for k,v in config[0].items()}
        mapping['a|40m']['manual']=False;mapping['b|40m']['automatic']=False
        with patch.object(receiver_module,'allocation_config',return_value=(mapping,config[1])):
            self.assertFalse(self.user.setProfile('a','40m',smart_manual=True))
            self.assertTrue(self.user.setProfile('a','40m',automatic=True));self.assertIs(self.user.sdr,self.a)
            self.assertFalse(self.user.setProfile('b','40m',automatic=True))
    def test_policy_revision_invalidates_confirmation(self):
        Receiver(self.a);Receiver(self.b)
        with patch.object(receiver_module,'allocation_config',return_value=(config[0],{**config[1],'revision':'A'})):
            self.user.setProfile('a','40m',automatic=True);token=self.user.events[-1]['token']
        with patch.object(receiver_module,'allocation_config',return_value=(config[0],{**config[1],'revision':'B'})):
            self.assertFalse(self.user._srConfirm(token,False));self.assertEqual(self.a.changes,[])
    def test_owner_notification_disabled(self):
        other=Receiver(self.a);Receiver(self.b)
        with patch.object(receiver_module,'allocation_config',return_value=self.policy(notify=False)):
            self.user.setProfile('a','40m',automatic=True);token=self.user.events[-1]['token']
            self.assertTrue(self.user._srConfirm(token,False));self.assertFalse(other.logs)
    def test_initial_allocation_packs_existing_band(self):
        Receiver(self.b);Receiver(self.b)
        client=Receiver();client._srInit()
        self.assertTrue(client.setSdr());self.assertIs(client.sdr,self.b)
        self.assertEqual(self.b.changes,[]);self.assertEqual(self.a.changes,[])
    def test_initial_allocation_disabled_or_locked(self):
        Receiver(self.b);Receiver(self.b)
        for policy in ({'settings':{'startup_auto':False}}, {'settings':{'mode':'protected'}}):
            with patch.object(receiver_module,'allocation_config',return_value=(config[0],policy)):
                c=Receiver();c._srInit();self.assertTrue(c.setSdr());self.assertIs(c.sdr,self.a)
        self.b.locked=True;c=Receiver();c._srInit();self.assertTrue(c.setSdr());self.assertIs(c.sdr,self.a)
    def test_initial_allocation_does_not_move_existing_listener(self):
        other=Receiver(self.b);self.b.activateProfile('40m')
        client=Receiver();client._srInit();self.assertTrue(client.setSdr());self.assertIs(client.sdr,self.a)
        self.assertEqual(self.b.profile,'40m');self.assertIs(other.sdr,self.b)
    def test_resume_single_use_and_immediate_transfer(self):
        continuity=receiver_module.continuity;continuity._leases.clear()
        self.addCleanup(continuity._leases.clear)
        policy={'revision':'r1','settings':{'resume_owner':True}}
        with patch.object(receiver_module,'allocation_config',return_value=(config[0],policy)):
            member=Receiver(self.a);self.user._srRole();token=self.user.events[-1]['resume_token']
            self.user._srClose();self.a.removeClient(self.user)
            self.assertEqual(guard.role(self.a,member,Receiver,Kind),'owner')
            newcomer=Receiver(self.a);newcomer._srRole(resume=token)
            self.assertTrue(newcomer.events[-1]['resumed']);self.assertEqual(guard.role(self.a,newcomer,Receiver,Kind),'owner')
            attacker=Receiver(self.a);attacker._srRole(resume=token)
            self.assertEqual(attacker.events[-1]['role'],'member');self.assertNotIn('resume_token',attacker.events[-1]);self.assertEqual(len(continuity._leases),0)
    def test_resume_denied_before_close_wrong_source_expired_or_reconfigured(self):
        continuity=receiver_module.continuity;continuity._leases.clear();self.addCleanup(continuity._leases.clear)
        policy={'revision':'r1','settings':{'resume_owner':True}}
        with patch.object(receiver_module,'allocation_config',return_value=(config[0],policy)):
            successor=Receiver(self.a);self.user._srRole();token=self.user.events[-1]['resume_token']
            newcomer=Receiver(self.a);newcomer._srRole(resume=token);self.assertEqual(newcomer.events[-1]['role'],'member')
            self.user._srClose();self.a.removeClient(self.user)
            other=Receiver(self.b);other._srRole(resume=token);self.assertNotIn('resumed',other.events[-1]);self.assertIs(other.sdr,self.b)
            policy['revision']='r2';newcomer._srRole(resume=token);self.assertEqual(newcomer.events[-1]['role'],'member')
            policy['revision']='r1';continuity.purge(time.monotonic()+31);newcomer._srRole(resume=token);self.assertEqual(newcomer.events[-1]['role'],'member')
            self.assertEqual(guard.role(self.a,successor,Receiver,Kind),'owner')
    def test_resume_invalidated_by_retune(self):
        continuity=receiver_module.continuity;continuity._leases.clear();self.addCleanup(continuity._leases.clear)
        policy={'revision':'r1','settings':{'resume_owner':True,'mode':'owner'}}
        with patch.object(receiver_module,'allocation_config',return_value=(config[0],policy)):
            successor=Receiver(self.a);self.user._srRole();token=self.user.events[-1]['resume_token'];self.user._srClose();self.a.removeClient(self.user)
            self.assertTrue(successor.setProfile('a','40m'));self.assertTrue(successor.setProfile('a','20m'))
            newcomer=Receiver(self.a);newcomer._srRole(resume=token);self.assertEqual(newcomer.events[-1]['role'],'member')
    def test_resume_disabled_by_default(self):
        self.user._srRole();self.assertNotIn('resume_token',self.user.events[-1])
    def test_role_poll_rate_limit(self):
        self.user._srInit()
        for _ in range(10):self.user._srHandleMessage({'type':'smart_receiver','params':{'action':'role'}})
        self.assertEqual(len([v for v in self.user.events if v['event']=='role']),1)
    def test_concurrent_simulation_8000_requests(self):
        import random
        c=FakeSource('c');SdrService.sources['c']=c
        users=[self.user]+[Receiver(self.a if i%2 else self.b) for i in range(15)]
        local=threading.local();failures=[];operations=[];barrier=threading.Barrier(len(users))
        def hook(source):
            # No test thread ever confirms an owner override.
            if any(c is not local.user for c in guard.listeners(source,Receiver,Kind)):
                raise AssertionError('retune of another listener')
            operations.append(source.id)
        self.a.hook=lambda:hook(self.a);self.b.hook=lambda:hook(self.b);c.hook=lambda:hook(c)
        def worker(i,u):
            local.user=u; rng=random.Random(i)
            try:
                barrier.wait(timeout=5)
                for _ in range(500):u.setProfile(rng.choice(('a','b','c')),rng.choice(('20m','40m')),automatic=bool(rng.randrange(2)))
            except BaseException as e:failures.append(repr(e))
        threads=[threading.Thread(target=worker,args=(i,u)) for i,u in enumerate(users)]
        for t in threads:t.start()
        for t in threads:t.join(20)
        self.assertFalse(any(t.is_alive() for t in threads));self.assertFalse(failures,failures)
        self.assertEqual(sum(len(guard.listeners(s,Receiver,Kind)) for s in (self.a,self.b,c)),len(users));self.assertGreater(len(operations),0)
        print(f'Concurrent simulation: 16 sessions, 8000 requests, {len(operations)} retunes, no unintended retune.')
if __name__=='__main__':unittest.main(verbosity=2)
