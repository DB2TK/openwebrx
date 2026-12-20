"""Chromium exercises real admin JavaScript against a simulated same-origin API."""
from pathlib import Path
import copy
import importlib.util
import json
import shutil
from playwright.sync_api import sync_playwright
ROOT=Path(__file__).resolve().parents[1]
FRONT=ROOT/'htdocs/plugins/receiver/smart_receiver'
spec=importlib.util.spec_from_file_location('fixture_config',ROOT/'owrx/smart_receiver/configuration.py');cfg=importlib.util.module_from_spec(spec);spec.loader.exec_module(cfg)
legacy=json.loads((ROOT/'tests/fixtures/profiles.json').read_text());policy=json.loads((ROOT/'tests/fixtures/smart_receiver_policy.json').read_text());data=cfg.migrate(legacy,policy)
native=json.loads((ROOT/'tests/fixtures/inventory.json').read_text());inventory={sid+'|'+pid:dict(receiver=d['name'],profile=p['name'],native_name=d['name']+' '+p['name'],enabled=d['enabled'],device=sid,profile_id=pid,**{k:v for k,v in p.items() if k!='name'}) for sid,d in native.items() for pid,p in d['profiles'].items()}
html=(FRONT/'admin.html').read_text().replace('${document_root}','../').replace('${header}','<header>Fixture</header>')
state={'configuration':copy.deepcopy(data),'inventory':inventory,'revision':cfg.revision(data),'csrf':'fixture-token','persisted':False};posts=[]
# No network or browser navigation: fixture document + mocked same-origin fetch.
import re
html=re.sub(r'<script defer src="[^"]+"></script>','',html)
html=re.sub(r'<link rel="stylesheet"[^>]+>','',html)
script=(FRONT/'admin.js').read_text()
mock="""window.state=STATE;window.posts=[];window.fetch=async (url,options={})=>{
const path=new URL(url).pathname;
if(path==='/status.json')return {ok:true,json:async()=>({receivers:[{name:'Test Receiver 1',enabled:true,state:'Running',profile_name:'20m',listeners:2,decoder_chains:3}]})};
if(path!=='/settings/smartreceiver/data')throw Error('wrong endpoint '+path);
if(options.method==='POST') {const body=JSON.parse(options.body); if(options.headers['X-Smart-Receiver-CSRF']!=='fixture-token'||body.revision!==state.revision)throw Error('bad auth/revision');posts.push(body);state.configuration=body.configuration;state.revision='rev-'+posts.length;state.persisted=true;return {ok:true,json:async()=>({revision:state.revision,saved:true})};}
return {ok:true,json:async()=>JSON.parse(JSON.stringify(state))};};
const originalCreate=URL.createObjectURL;URL.createObjectURL=function(b){window.exportPromise=b.text();return originalCreate.call(URL,b)};
const originalClick=HTMLAnchorElement.prototype.click;HTMLAnchorElement.prototype.click=function(){if(this.download){window.exportName=this.download;return;}return originalClick.call(this)};
""".replace('STATE',json.dumps(state,ensure_ascii=False))
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page(locale='de-DE');errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
    page.set_content(html.replace('<head>','<head><base href="https://fixture.invalid/settings/smartreceiver">').replace('</body>','<script>'+mock+'</script><script>'+script+'</script></body>'))
    page.locator('#sr-workspace').wait_for();page.wait_for_function("document.getElementById('sr-message').textContent.includes('übernommen')")
    assert page.get_by_role('button',name='Übernehmen und speichern').is_enabled()
    for label in ('Kompakte Darstellung als Standard','Live-Empfängerstatus standardmäßig einklappen','Technische Details standardmäßig einklappen','Scrollbare Bedienleiste aktivieren','Darstellungspräferenzen lokal im Browser speichern'):
        assert page.get_by_label(label,exact=True).is_checked(),label
    assert not page.get_by_label('Smart Receiver beim Seitenaufruf einklappen',exact=True).is_checked()
    assert page.get_by_label('Profilhoheit automatisch freigeben',exact=True).is_checked()
    assert page.get_by_label('Countdown für Profilinhaber anzeigen',exact=True).is_checked()
    assert page.get_by_label('Inaktivitätsdauer (Minuten, 1–120)',exact=True).input_value()=='20'
    assert page.get_by_label('Vorwarnzeit (Sekunden, 0 = aus)',exact=True).input_value()=='60'

    page.get_by_label('Smart Receiver beim Seitenaufruf einklappen',exact=True).check()
    page.get_by_role('button',name='Kategorien',exact=True).click();assert page.locator('tbody tr').count()==8
    category_input=page.locator('tbody tr input').first;category_input.fill('Amateurfunk Test');category_input.dispatch_event('change');page.get_by_role('button',name='Kategorie hinzufügen').click();assert page.locator('tbody tr').count()==9
    page.get_by_role('button',name='Empfangsbänder',exact=True).click();assert page.locator('tbody tr').count()==52;page.get_by_role('button',name='Band hinzufügen').click();assert page.locator('tbody tr').count()==53
    assert page.get_by_role('columnheader',name='Untergrenze MHz').count()==1
    assert page.get_by_role('columnheader',name='Obergrenze MHz').count()==1
    # Newly created band; empty values, malformed input, reversed limits and >6 decimals.
    tr=page.locator('tbody tr').last; low=tr.get_by_label('Untergrenze MHz'); high=tr.get_by_label('Obergrenze MHz')
    assert low.input_value()=='' and high.input_value()==''
    for invalid in ['14.0000001','1e2','-1','14,3.5']:
        low.fill(invalid);high.fill('14.35');page.get_by_role('button',name='Übernehmen und speichern').click();assert page.evaluate('posts.length')==0
    low.fill('14,35');high.fill('14');page.get_by_role('button',name='Übernehmen und speichern').click();assert page.evaluate('posts.length')==0
    low.fill('');high.fill('14.35');page.get_by_role('button',name='Übernehmen und speichern').click();assert page.evaluate('posts.length')==0
    low.fill('14,000001');high.fill('14.35');high.blur();assert high.input_value()=='14,35'
    # Tab changes preserve staged edits in Hz and render back in MHz.
    page.get_by_role('button',name='Allgemein',exact=True).click();page.get_by_role('button',name='Empfangsbänder',exact=True).click()
    tr=page.locator('tbody tr').last;assert tr.get_by_label('Untergrenze MHz').input_value()=='14,000001';assert tr.get_by_label('Obergrenze MHz').input_value()=='14,35'
    page.get_by_role('button',name='Profilzuordnungen',exact=True).click();assert page.locator('tbody tr').count()==92
    # Assign one previously disabled/unassigned native profile and set priority.
    key=next(k for k in inventory if k not in data['assignments']);name=inventory[key]['native_name'];page.locator('#sr-panel input').first.fill(name);tr=page.locator('tbody tr').first;tr.locator('select').select_option(data['bands'][0]['id']);tr.locator('input[type=number]').fill('123');tr.locator('input[type=number]').dispatch_event('change')
    page.get_by_role('button',name='Zuordnungsmatrix',exact=True).click();assert page.locator('tbody tr').count()==53;assert page.locator('thead th').count()==7
    page.get_by_role('button',name='Allgemein',exact=True).click();page.locator('#sr-panel select').first.select_option('protected');page.get_by_role('button',name='Übernehmen und speichern').click();page.wait_for_function("document.getElementById('sr-message').textContent.includes('Gespeichert')")
    state=page.evaluate('window.state');assert page.evaluate('posts.length')==1;cfg.validate(state['configuration']);assert state['configuration']['assignments'][key]['priority']==123;assert state['configuration']['settings']['mode']=='protected';assert state['configuration']['settings']['collapse_receiver'] is True;assert len(state['configuration']['categories'])==9;assert state['configuration']['bands'][-1]['low']==14000001;assert state['configuration']['bands'][-1]['high']==14350000
    page.get_by_role('button',name='Systemstatus',exact=True).click();page.get_by_text('Test Receiver 1 · Läuft',exact=False).wait_for();assert '2 Zuhörer' in page.locator('#sr-panel').inner_text()
    page.get_by_role('button',name='JSON exportieren').click();assert page.evaluate('exportName')=='smart_receiver.json';assert json.loads(page.evaluate('exportPromise'))==state['configuration']
    imported=copy.deepcopy(state['configuration']);imported['settings']['force']=False
    page.locator('#sr-import').set_input_files({'name':'test.json','mimeType':'application/json','buffer':json.dumps(imported).encode()});page.wait_for_function("document.getElementById('sr-message').textContent.includes('Import vorgemerkt')");assert page.evaluate('posts.length')==1
    page.get_by_role('button',name='Übernehmen und speichern').click();page.wait_for_function("document.getElementById('sr-message').textContent.includes('Gespeichert')");assert not page.evaluate('state.configuration.settings.force');assert page.evaluate('posts.length')==2
    page.get_by_role('button',name='Neu laden',exact=True).click();page.wait_for_function("document.getElementById('sr-message').textContent.includes('Konfiguration geladen')")
    page.get_by_role('button',name='Empfangsbänder',exact=True).click();tr=page.locator('tbody tr').last;assert tr.get_by_label('Untergrenze MHz').input_value()=='14,000001';assert tr.get_by_label('Obergrenze MHz').input_value()=='14,35'
    tr.get_by_label('Untergrenze MHz').fill('');tr.get_by_label('Obergrenze MHz').fill('');page.get_by_role('button',name='Übernehmen und speichern').click();page.wait_for_function("document.getElementById('sr-message').textContent.includes('Gespeichert')");assert page.evaluate('state.configuration.bands.at(-1).low === null && state.configuration.bands.at(-1).high === null')
    from urllib.parse import quote
    page2=browser.new_page(locale='de-DE');page2.set_content(html.replace('<head>','<head><base href="https://fixture.invalid/settings/smartreceiver?profile='+quote(key)+'">').replace('</body>','<script>'+mock+'</script><script>'+script+'</script></body>'));page2.locator('#sr-focused-profile').wait_for();assert name in page2.locator('#sr-focused-profile').inner_text()
    sid,pid=key.split('|');link_script=(FRONT/'profile-link.js').read_text().replace('location.pathname',json.dumps('/settings/sdr/'+sid+'/profile/'+pid)).replace('location.origin',json.dumps('https://fixture.invalid'));page2.set_content('<div class="container"><h1>Native profile</h1></div><script>'+link_script+'</script>');assert 'profile=' in page2.get_by_role('link',name='Smart-Receiver-Zuordnung').get_attribute('href')
    # Actual extension CSS in a narrow mobile viewport, no horizontal document scroll.
    mobile=browser.new_page(locale='en-US',viewport={'width':390,'height':844},is_mobile=True,has_touch=True)
    css=(FRONT/'admin.css').read_text();mobile.set_content(html.replace('<head>','<head><base href="https://fixture.invalid/settings/smartreceiver"><style>body{margin:0}'+css+'</style>').replace('</body>','<script>'+mock+'</script><script>'+script+'</script></body>'))
    mobile.get_by_role('button',name='Apply and save').wait_for();mobile.get_by_role('checkbox',name='Intelligent allocation on initial connection').wait_for();mobile.get_by_role('button',name='Assignment matrix').click();mobile.locator('.sr-table').wait_for()
    assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1');assert mobile.locator('.sr-table').evaluate('el=>el.scrollWidth>el.clientWidth');assert mobile.locator('html').get_attribute('lang')=='en'
    assert not errors,errors;browser.close();print('Admin Chromium: MHz input, validation, Hz storage, reload, clearing, migration, category/band creation, native profile assignment, priority, matrix, mode, authenticated save, status, export/import, native profile link passed.')
