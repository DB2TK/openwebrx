"""Exercise the configuration, native auth mixin, routes and save transaction."""
import copy
import importlib
import importlib.util
import io
import json
from pathlib import Path
import sys
import tempfile
import types
import unittest
from http.cookies import SimpleCookie
from email.message import Message
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
FIX=ROOT/'tests/fixtures'
LEGACY=json.loads((FIX/'profiles.json').read_text())
POLICY=json.loads((ROOT/'tests/fixtures/smart_receiver_policy.json').read_text())
NATIVE=json.loads((FIX/'inventory.json').read_text())

def mod(name,**attrs):
    m=types.ModuleType(name);m.__dict__.update(attrs);return m

def load(name,path):
    spec=importlib.util.spec_from_file_location(name,path);m=importlib.util.module_from_spec(spec);sys.modules[name]=m;spec.loader.exec_module(m);return m

class Config:
    remote=True
    @classmethod
    def get(cls):return {'sdrs':NATIVE,'allow_remote_config':cls.remote,'magic_key':'not exposed'}
class Sessions:
    @classmethod
    def getSharedInstance(cls):return cls()
    def getSession(self,key):return {'user':'operator'} if key in ('session-1','session-2') else None
    def prolongSession(self,key):pass
class Users:
    @classmethod
    def getSharedInstance(cls):return {'operator':types.SimpleNamespace(is_enabled=lambda:True,must_change_password=False)}
class SdrService:
    @staticmethod
    def getAvailableProfileNames():return {s+'|'+p:d['name']+' '+v['name'] for s,d in NATIVE.items() if d['enabled'] for p,v in d['profiles'].items()}
class Handler:
    def __init__(self,body=b'',headers=None):self.rfile=io.BytesIO(body);self.wfile=io.BytesIO();self.headers=headers or {};self.response_headers={};self.code=None
    def send_response(self,code):self.code=code
    def send_header(self,k,v):self.response_headers[k]=v
    def end_headers(self):pass

class Tests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory();self.addCleanup(self.temp.cleanup);self.path=Path(self.temp.name)/'smart_receiver.json'
        self.modules=patch.dict(sys.modules,{'owrx':mod('owrx',__path__=[str(ROOT/'owrx')]),'owrx.config':mod('owrx.config',Config=Config),
              'owrx.controllers.session':mod('owrx.controllers.session',SessionStorage=Sessions),'owrx.users':mod('owrx.users',UserList=Users), 'owrx.sdr':mod('owrx.sdr',SdrService=SdrService)})
        self.modules.start();self.addCleanup(self.modules.stop)
        for k in list(sys.modules):
            if k.startswith('owrx.smart_receiver'):del sys.modules[k]
        native=load('owrx.controllers',FIX/'native_controller.py');native.__path__=[]
        load('owrx.controllers.admin',FIX/'native_authorization.py')
        class Page(native.Controller):
            def get_document_root(self):return '../../'
            def render_template(self,*a,**k):return '<html>admin</html>'
            def template_variables(self):return {}
        sys.modules['owrx.controllers.template']=mod('owrx.controllers.template',WebpageController=Page)
        self.cfg=importlib.import_module('owrx.smart_receiver.configuration');self.admin=importlib.import_module('owrx.smart_receiver.admin')
        self.data=self.cfg.validate(self.cfg.migrate(LEGACY,POLICY))
        self.cfg.save_path=self.path
        p=patch.object(self.cfg,'data_path',return_value=self.path);p.start();self.addCleanup(p.stop)
        # Simulate the installed legacy files until first save.
        original=self.cfg.read
        def read(path):
            if path.name=='profiles.json':return copy.deepcopy(LEGACY)
            if path.name=='smart_receiver_policy.json':return copy.deepcopy(POLICY)
            return original(path)
        p=patch.object(self.cfg,'read',side_effect=read);p.start();self.addCleanup(p.stop)
        Config.remote=True
    def request(self,action='dataAction',session='session-1',data=None,csrf=None,local=True,public=False,content_type='application/json',length=None):
        cookies=SimpleCookie();headers={'X-Requested-With':'XMLHttpRequest'}
        if session:cookies['owrx-session']=session
        body=json.dumps(data).encode() if data is not None else b''
        if data is not None:
            headers.update({'Content-Type':content_type,'Content-Length':str(len(body) if length is None else length)})
            if csrf is not None:headers['X-Smart-Receiver-CSRF']=csrf
        http_headers=Message()
        for k,v in headers.items():http_headers[k]=v
        headers=http_headers
        request=types.SimpleNamespace(path='/smartreceiver.json' if public else '/settings/smartreceiver/data',headers=headers,cookies=cookies,isLocal=lambda:local)
        handler=Handler(body,headers)
        cls=self.admin.SmartReceiverPublic if public else self.admin.SmartReceiverAdmin
        controller=cls(handler,request,{'action':action})
        controller.handle_request();raw=handler.wfile.getvalue()
        return handler.code,json.loads(raw) if raw else {},handler.response_headers
    def authorized(self):
        code,d,_=self.request();self.assertEqual(code,200);return d
    def save(self,data=None,revision=None,csrf=None,**kw):
        if csrf is None:csrf=self.authorized()['csrf']
        return self.request('saveAction',data={'configuration':self.data if data is None else data,'revision':self.cfg.revision(self.data) if revision is None else revision},csrf=csrf,**kw)
    def test_migration_and_native_names(self):
        self.assertEqual((len(self.data['categories']),len(self.data['bands']),len(self.data['assignments'])),(8,52,90))
        inventory=self.cfg.catalog();self.assertEqual(len(inventory),92)
        mapping,policy=self.cfg.project(self.data,inventory);self.assertEqual(len(mapping),90)
        for key in mapping:
            old=LEGACY['profiles'][key];self.assertEqual(mapping[key]['group'],old['group']);self.assertEqual(mapping[key]['label'],old['label'])
        for group,order in POLICY['group_priorities'].items():self.assertEqual(policy['group_priorities'][group][:len(order)],order)
        self.assertEqual(self.cfg.load(),self.data);self.assertFalse(self.path.exists())
    def test_validation(self):
        mutations=[lambda d:d['categories'].append(d['categories'][0]),lambda d:d['bands'][0].update(category='invalid'),lambda d:d['bands'][0].update(low=9,high=2),lambda d:d['settings'].update(mode='bogus'),lambda d:d['settings'].update(interval=1),lambda d:next(iter(d['assignments'].values())).update(priority=True),lambda d:next(iter(d['assignments'].values())).update(group='invalid')]
        for mutate in mutations:
            d=copy.deepcopy(self.data);mutate(d)
            with self.assertRaises(ValueError):self.cfg.validate(d)
    def test_atomic_save_and_projection(self):
        d=copy.deepcopy(self.data);d['categories'][0]['name']='Changed';self.cfg.save(d)
        self.assertEqual(self.cfg.load(),d);self.assertEqual(self.path.stat().st_mode & 0o777,0o600)
        self.assertNotEqual(self.cfg.revision(d),self.cfg.revision(self.data))
        key=next(iter(d['assignments']));inventory=self.cfg.catalog();inventory[key]['native_name']='renamed';mapping,_=self.cfg.project(d,inventory);self.assertNotIn(key,mapping)
    def test_authorization_and_remote_policy(self):
        self.assertEqual(self.request(session=None)[0],403);self.assertEqual(self.request(session='fake')[0],403)
        Config.remote=False;self.assertEqual(self.request(local=False)[0],403);self.assertEqual(self.request(local=True)[0],200)
        self.assertFalse(self.path.exists())
    def test_public_projection_only(self):
        code,d,headers=self.request('indexAction',session=None,public=True);self.assertEqual(code,200)
        self.assertEqual(len(d['profiles']),90);self.assertNotIn('csrf',d);self.assertNotIn('inventory',d);self.assertNotIn('magic_key',json.dumps(d));self.assertIn('no-store',headers['Cache-Control'])
    def test_csrf_and_session_binding(self):
        self.assertEqual(self.save(csrf='wrong')[0],403)
        token=self.authorized()['csrf'];self.assertEqual(self.save(csrf=token,session='session-2')[0],403)
        self.assertEqual(self.save(csrf=token,session=None)[0],403);self.assertFalse(self.path.exists())
    def test_invalid_length_type_and_schema(self):
        self.assertEqual(self.save(length=0)[0],400);self.assertEqual(self.save(length=self.cfg.MAX_BYTES+1)[0],400)
        self.assertEqual(self.save(content_type='application/x-www-form-urlencoded')[0],415)
        self.assertEqual(self.save(data={})[0],400);self.assertFalse(self.path.exists())
    def test_save_reload_and_conflict(self):
        oldrev=self.cfg.revision(self.data);token=self.authorized()['csrf'];d=copy.deepcopy(self.data);d['settings']['force']=False
        code,payload,_=self.save(d,csrf=token);self.assertEqual(code,200);self.assertEqual(self.cfg.load(),d);self.assertEqual(payload['revision'],self.cfg.revision(d));self.assertTrue(self.authorized()['persisted'])
        self.assertEqual(self.save(d,revision=oldrev,csrf=token)[0],409)
    def test_operation_gate(self):
        self.admin.operation_gate.acquire()
        try:self.assertEqual(self.save()[0],409)
        finally:self.admin.operation_gate.release()
        self.assertFalse(self.path.exists())
    def test_unknown_profile_rejected(self):
        d=copy.deepcopy(self.data);d['assignments']['unknown|profile']=copy.deepcopy(next(iter(d['assignments'].values())))
        self.assertEqual(self.save(d)[0],400);self.assertFalse(self.path.exists())
    def test_routes(self):
        routes=self.admin.routes(lambda path,cls,**kw:(path,cls,kw));self.assertEqual(len(routes),4);self.assertIs(routes[2][1],self.admin.SmartReceiverAdmin);self.assertEqual(routes[2][2]['method'],'POST')
    def test_corrupt_config_fails_closed(self):
        self.path.write_text('{');mapping,policy=self.cfg.runtime();self.assertFalse(mapping);self.assertEqual(self.cfg.mode(policy),'protected');self.assertFalse(policy['settings']['force'])
        self.assertEqual(self.request('indexAction',public=True)[0],503)

    def test_v52_legacy_settings_and_band_projection(self):
        d=copy.deepcopy(self.data)
        for key in ('startup_auto','resume_owner','show_band_limits'):del d['settings'][key]
        d['bands'][0].update(low=1000000,high=2000000)
        normalized=self.cfg.validate(d)
        self.assertTrue(normalized['settings']['startup_auto']);self.assertFalse(normalized['settings']['resume_owner'])
        mapping,_=self.cfg.project(normalized,self.cfg.catalog())
        self.assertTrue(any(x['low']==1000000 and x['high']==2000000 for x in mapping.values()))
    def test_separate_v53_file_falls_back_to_v52(self):
        new=self.path.with_name('smart_receiver-v53.json')
        old=copy.deepcopy(self.data)
        for k in ('startup_auto','resume_owner','show_band_limits'):old['settings'].pop(k)
        self.path.write_text(json.dumps(old))
        with patch.object(self.cfg,'data_path',return_value=new):
            d=self.cfg.load();self.assertEqual(d,self.data);d['settings']['resume_owner']=True;self.cfg.save(d)
            self.assertTrue(new.exists());self.assertEqual(json.loads(self.path.read_text()),old);self.assertTrue(self.cfg.load()['settings']['resume_owner'])
    def test_json_parser_security(self):
        for raw in (b'{"a":1,"a":2}',b'{"a":NaN}',b'['*2000+b']'*2000,b'x'*(self.cfg.MAX_BYTES+1)):
            with self.assertRaises(ValueError):self.cfg.parse(raw)
        self.assertEqual(self.save(csrf='é'*64)[0],403)
    def test_v55_legacy_defaults_and_validation(self):
        old=copy.deepcopy(self.data)
        for k in ('owner_timeout','owner_countdown','owner_idle_minutes','owner_warning_seconds'):
            old['settings'].pop(k)
        normalized=self.cfg.validate(old)
        self.assertTrue(normalized['settings']['owner_timeout'])
        self.assertEqual(normalized['settings']['owner_idle_minutes'],20)
        self.assertEqual(normalized['settings']['owner_warning_seconds'],60)
        self.assertTrue(normalized['settings']['owner_countdown'])
        for k,v in (('owner_timeout','true'),('owner_countdown',1),('owner_idle_minutes',0),('owner_idle_minutes',121),('owner_idle_minutes',True),('owner_idle_minutes',1.5),('owner_warning_seconds',-1),('owner_warning_seconds',1201),('owner_warning_seconds',True)):
            bad=copy.deepcopy(normalized);bad['settings'][k]=v
            with self.assertRaises(ValueError):self.cfg.validate(bad)
        normalized['settings'].update(owner_idle_minutes=1,owner_warning_seconds=10,owner_countdown=False)
        self.cfg.save(normalized);self.assertEqual(self.cfg.load()['settings']['owner_idle_minutes'],1)
        self.assertFalse(self.cfg.load()['settings']['owner_countdown'])
    def test_unknown_v53_setting_or_non_boolean(self):
        d=copy.deepcopy(self.data);d['settings']['resume_owner']=1
        with self.assertRaises(ValueError):self.cfg.validate(d)
        d=copy.deepcopy(self.data);d['settings']['unknown']=True
        with self.assertRaises(ValueError):self.cfg.validate(d)
if __name__=='__main__':unittest.main(verbosity=2)
