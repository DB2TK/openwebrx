"""Simulated native profiles, status API and utils hooks; no real hardware."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, shutil
script=(Path(__file__).resolve().parents[1]/'htdocs/plugins/receiver/smart_receiver/smart_receiver.js').read_text()
entries={x+'|'+p:{'category':'Amateur radio (review)','group':p,'label':p,'receiver':x,'native_name':x+' '+p,'low':7000000 if p=='40m' else 14000000,'high':7200000 if p=='40m' else 14350000} for x in ('A','B') for p in ('40m','20m')}
def receiver(id,profile,users,enabled=True,state='Running'):
    return dict(id=id,name=id,enabled=enabled,failed=False,state=state,profile_id=profile,profile_name=profile,listeners=users,background_clients=0,decoder_chains=0,center_freq=7150000 if state=='Running' else None,sample_rate=500000 if state=='Running' else None)
status=dict(schema=1,switch_guard=True,receivers=[receiver('A','40m',3),receiver('B','20m',2),receiver('C','q',0,False,'Stopped'),receiver('D','q',0,True,'Stopped')])
opts=''.join(f'<option value="{id}">{v["native_name"]}</option>' for id,v in entries.items())
html='''<base href="https://fixture.invalid/"><div><select id="openwebrx-sdr-profiles-listbox" onchange="sdr_profile_changed()">'''+opts+'''</select></div><script>var Plugins={smart_receiver:{}}; var currentprofile={toString:()=>window.active}; window.active='A|40m'; var requests=[]; var ws={readyState:1,send:(m)=>requests.push(JSON.parse(m))}; var sent=[]; function sdr_profile_changed(){sent.push(document.querySelector('select[id]').value);} const handlers={}; window.jQuery=()=>({on:(e,fn)=>{handlers[e]=fn;},off:()=>{}}); function reject(code){handlers['server:log_message:after.smartReceiver']({},'Smart Receiver: '+code+' - Other listeners are using the target receiver.');} function update(id){active=id;handlers['server:config:after.smartReceiver']({});} function smart(value){document.dispatchEvent(new CustomEvent('dl0ptb:smart-receiver',{detail:value}));}</script>'''
prefix='Object.defineProperty(document.currentScript,"src",{value:"https://fixture.invalid/static/smart_receiver.js"}); window.statusData='+json.dumps(status)+'; window.configData='+json.dumps({'schema':1,'profiles':entries,'settings':{'enabled':True,'mode':'smart_owner','auto_default':True,'force':True,'notify':True,'hide_disabled':True,'interval':5},'revision':'test'})+'; const origInterval=window.setInterval;window.setInterval=(f,ms)=>origInterval(f,ms===15000?150:ms);window.fetch=async (url)=>String(url).includes("smartreceiver.json")?({ok:true,json:async()=>JSON.parse(JSON.stringify(window.configData))}):({ok:true,json:async()=>window.statusData});'

with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox'])
    page=browser.new_page(locale='de-DE');errors=[];page.on('pageerror',lambda e: errors.append(str(e)));page.on('dialog',lambda d:d.accept())
    page.set_content(html+'<script>'+prefix+script+'</script><script>Plugins.smart_receiver.init()</script>')
    fields=page.locator('#smart-receiver-v1 select');fields.nth(2).wait_for();assert fields.nth(2).input_value()=='__smart_receiver_auto__'
    assert not page.locator('.sr-live').evaluate('el=>el.open')
    page.locator('.sr-live > summary').click()
    page.wait_for_function("document.querySelector('.sr-live-freshness').textContent.includes('Server prüft Profilwechsel')")
    assert fields.nth(0).locator('option:checked').inner_text()=='Amateurfunk'
    assert page.locator('.sr-active-status').inner_text()=='Aktiv: A 40m'
    assert '7–7,2 MHz' in fields.nth(1).locator('option:checked').inner_text();assert '7–7,2 MHz' in page.locator('.sr-band-limits').text_content()
    extra=page.locator('.sr-live-extra');assert extra.locator('summary').inner_text()=='Weitere Empfänger (1)';assert extra.locator('strong').all_text_contents()==['D']
    assert 'A (in Benutzung)' in page.locator('.sr-live-body').inner_text()
    page.evaluate("smart({event:'role',role:'owner',profile:'A|40m'})")
    assert 'Profilinhaber' in page.locator('.sr-role-status').inner_text()
    page.evaluate("smart({event:'role',role:'owner',profile:'A|40m',remaining_ms:59000,warning_seconds:60})")
    assert 'läuft gleich ab' in page.locator('.sr-role-status').inner_text()
    assert 'Restzeit: 00:59' in page.locator('.sr-owner-countdown').inner_text()
    page.wait_for_function("document.querySelector('.sr-owner-countdown').textContent.includes('00:58')")
    page.evaluate("smart({event:'role',role:'member',profile:'A|40m',previous_owner_expired:true})")
    assert not page.locator('.sr-owner-countdown').is_visible()
    assert 'abgelaufen' in page.locator('.sr-role-status').inner_text()

    page.locator('#smart-receiver-v1 .sr-selection button').click()
    assert page.evaluate("requests.filter(r=>r.params.action==='auto').at(-1).params.profile")=='A|40m'
    page.evaluate("smart({event:'selected',profile:'A|40m'})")
    assert 'Automatisch zugewiesen' in page.locator('[role=status]').inner_text()
    fields.nth(2).select_option('B|40m');assert page.evaluate('sent')==[]
    button=page.locator('#smart-receiver-v1 .sr-selection button');button.click();assert page.evaluate("requests.filter(r=>r.params.action==='manual').at(-1).params.profile")=='B|40m'
    page.evaluate("reject('listeners')");page.wait_for_function("document.querySelector('[role=status]').textContent.includes('Andere Zuhörer')")
    assert page.locator('.sr-active-status').inner_text()=='Aktiv: A 40m';assert button.is_enabled()
    assert 'B 40m' in page.locator('[role=status]').inner_text()
    button.click();page.evaluate("update('B|20m')");assert fields.nth(2).input_value()=='B|20m';assert 'anderes Profil bestätigt' in page.locator('[role=status]').inner_text();assert page.locator('.sr-active-status').inner_text()=='Aktiv: B 20m';assert button.is_disabled()
    page.wait_for_timeout(650);assert 'anderes Profil bestätigt' in page.locator('[role=status]').inner_text()
    page.evaluate("update('A|20m')");assert 'Empfänger/Profil gewechselt' in page.locator('[role=status]').inner_text();assert page.locator('.sr-active-status').inner_text()=='Aktiv: A 20m'
    page.evaluate("statusData.receivers.find(r=>r.id==='C').enabled=true")
    page.wait_for_function("document.querySelector('.sr-live-extra summary').textContent.includes('(2)')",timeout=8000)
    assert extra.locator('strong').all_text_contents()==['C','D']
    fields.nth(2).select_option('B|20m');button.click();page.evaluate("update('B|20m')");assert page.locator('[role=status]').inner_text()=='Profil übernommen.';assert page.locator('.sr-active-status').inner_text()=='Aktiv: B 20m'
    # Owner confirmation is sent only after accepting the warning.
    fields.nth(2).select_option('__smart_receiver_auto__');button.click()
    page.evaluate("smart({event:'confirm',token:'fixture-token',others:2,receiver:'B',current:'20m',requested:'40m'})")
    assert page.evaluate("requests.filter(r=>r.params.action==='confirm').at(-1).params.token")=='fixture-token'
    page.evaluate("update('B|40m');smart({event:'selected',profile:'B|40m'})")
    assert 'Automatisch zugewiesen' in page.locator('[role=status]').inner_text()
    page.evaluate("smart({event:'role',role:'member',profile:'B|40m'})")
    assert 'Mitbenutzer' in page.locator('.sr-role-status').inner_text()
    page.evaluate("smart({event:'owner_changed'})")
    assert 'Profilinhaber hat' in page.locator('[role=status]').inner_text()
    page.evaluate("configData.settings.show_band_limits=false;configData.revision='limitsOff'");page.wait_for_function("document.querySelector('.sr-band-limits').hidden")
    page.evaluate("configData.settings.mode='protected';configData.revision='test2';Object.values(configData.profiles).forEach(p=>p.category='Test category')")
    page.wait_for_function("!Array.from(document.querySelectorAll('#smart-receiver-v1 select')[2].options).some(o=>o.value==='__smart_receiver_auto__')")
    assert 'Test category' in fields.nth(0).locator('option').all_text_contents()
    page.evaluate("configData.settings.enabled=false;configData.revision='test3'")
    page.wait_for_function("document.getElementById('smart-receiver-v1').style.display==='none'")
    assert not page.locator('#openwebrx-sdr-profiles-listbox').evaluate("el=>el.classList.contains('sr-native-hidden')")
    page.evaluate("configData.settings.enabled=true;configData.settings.mode='smart_owner';configData.revision='test4'")
    page.wait_for_function("document.getElementById('smart-receiver-v1').style.display!=='none'")
    page.evaluate("configData.settings.resume_owner=true;configData.revision='resumeEnabled'");page.wait_for_timeout(350)
    page.evaluate("smart({event:'role',role:'owner',profile:active,resume_token:'fixture-recovery-token'})")
    page.wait_for_function("requests.some(r=>r.params.action==='role' && r.params.resume==='fixture-recovery-token')",timeout=8000)
    page.evaluate("smart({event:'role',role:'member',profile:active})");page.wait_for_function("requests.filter(r=>r.params.action==='role').at(-1).params.resume===undefined",timeout=8000)
    page.evaluate('Plugins.smart_receiver.destroy()');assert page.locator('#smart-receiver-v1').count()==0
    assert not errors,errors
    css=(Path(__file__).resolve().parents[1]/'htdocs/plugins/receiver/smart_receiver/smart_receiver.css').read_text()
    mobile=browser.new_page(locale='en-US',viewport={'width':375,'height':812},is_mobile=True,has_touch=True)
    mobile.set_content('<meta name="viewport" content="width=device-width, initial-scale=1"><style>body{margin:0}'+css+'</style>'+html+'<script>'+prefix+script+'</script><script>Plugins.smart_receiver.init()</script>')
    mf=mobile.locator('#smart-receiver-v1 select');mf.nth(2).wait_for();assert '7–7.2 MHz' in mf.nth(1).locator('option:checked').inner_text();assert mobile.locator('.sr-active-status').inner_text()=='Active: A 40m';assert mf.nth(2).bounding_box()['height']>=40
    assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1');mobile.set_viewport_size({'width':768,'height':1024});assert mobile.evaluate('document.documentElement.scrollWidth <= window.innerWidth+1')
    print('Browser: category label, disabled filtering, enabled stopped receiver, re-enabled receiver, denial, actual profile, unexpected reassignment, external change, normal confirmation, live config reload, manager toggle, cleanup passed.')
    browser.close()
