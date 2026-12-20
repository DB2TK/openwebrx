"""Native receiver panel markup/CSS and real native frequency control; simulated server."""
from pathlib import Path
from playwright.sync_api import sync_playwright
import json, shutil
ROOT=Path(__file__).resolve().parents[1]
FRONT=ROOT/'htdocs/plugins/receiver/smart_receiver'
NATIVE=ROOT/'tests/fixtures/native'
css='\n'.join((NATIVE/f).read_text() for f in ('openwebrx-globals.css','openwebrx-header.css','openwebrx.css'))+'\n'+(FRONT/'smart_receiver.css').read_text()
# Local fixture only, no external resources, no real SDR.
import re
css=re.sub(r'@import[^;]+;','',css)
markup=(NATIVE/'panel.html').read_text()
entries={'A|40m':dict(category='Amateur radio',group='40m',label='40m',receiver='A',native_name='A 40m',low=7000000,high=7200000),'B|40m':dict(category='Amateur radio',group='40m',label='40m',receiver='B',native_name='B 40m',low=7000000,high=7200000)}
state=dict(schema=1,revision='a',profiles=entries,settings=dict(enabled=True,mode='smart_owner',auto_default=True,hide_disabled=True,interval=5))
def rec(id, enabled=True):return dict(id=id,name=id,enabled=enabled,failed=False,state='Running',profile_id='40m',profile_name='40m',listeners=3,background_clients=1,decoder_chains=2,center_freq=7150000,sample_rate=500000)
status=dict(schema=1,switch_guard=True,receivers=[rec('A'),rec('B'),rec('C'),rec('D',False)])
setup='''var Plugins={smart_receiver:{}};var currentprofile={toString:()=> 'A|40m'};var ws={readyState:1,send:()=>{}};function sdr_profile_changed(){};var UI={getDemodulatorPanel:()=>({getMagicKey:()=>undefined})};
let native=document.querySelector('#openwebrx-sdr-profiles-listbox');native.add(new Option('A 40m','A|40m'));native.add(new Option('B 40m','B|40m'));
let nativeFreq=$('.webrx-actual-freq').tuneableFrequencyDisplay();nativeFreq.setFrequency(7074000);window.tuned=0;$('.webrx-actual-freq').on('frequencychange',(_e,f)=>window.tuned=f);$('.webrx-mouse-freq').frequencyDisplay();
document.getElementById('openwebrx-panel-receiver').style.transform='none';document.querySelector('#openwebrx-panel-plugins').append(Object.assign(document.createElement('button'),{textContent:'Native plugin'}));
window.configData=CONFIG;window.statusData=STATUS;window.fetch=async (url)=>({ok:true,json:async()=>String(url).includes('smartreceiver.json')?window.configData:window.statusData});
'''.replace('CONFIG',json.dumps(state)).replace('STATUS',json.dumps(status))
html='<!doctype html><html><head><meta name="viewport" content="width=device-width, initial-scale=0.9, maximum-scale=0.9, minimum-scale=0.9, user-scalable=no"><style>'+css+'</style></head><body><div id="webrx-page-container"><header style="height:67px;flex-shrink:0">Header</header><div class="openwebrx-waterfall-container"><div id="openwebrx-panels-container">'+markup+'</div></div></div><script>'+(NATIVE/'jquery-3.7.1.min.js').read_text()+'</script><script>'+(NATIVE/'FrequencyDisplay.js').read_text()+'</script><script>'+setup+'</script><script>Object.defineProperty(document.currentScript,"src",{value:"https://fixture.invalid/smart_receiver.js"});'+(FRONT/'smart_receiver.js').read_text()+'</script><script>Plugins.smart_receiver.init()</script></body></html>'
with sync_playwright() as p:
    browser=p.chromium.launch(args=['--no-sandbox']);page=browser.new_page(locale='de-DE',viewport={'width':1280,'height':720});page.set_default_timeout(5000);errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.route('**/*',lambda route:route.abort())
    def load(stored=None):
        shim='<base href="https://fixture.invalid/"><script>window.storageData='+json.dumps(stored or {})+';Object.defineProperty(window,"localStorage",{configurable:true,value:{getItem:k=>storageData[k]??null,setItem:(k,v)=>storageData[k]=String(v),removeItem:k=>delete storageData[k]}});</script>'
        page.set_content(html.replace('<head>','<head>'+shim))
    load();page.locator('.sr-panel-scroll').wait_for();page.wait_for_function("document.querySelector('.sr-panel-scroll').style.maxHeight !== ''")
    assert page.locator('#openwebrx-panel-plugins').evaluate('el=>el.parentElement.id')=='openwebrx-panel-receiver'
    assert not page.locator('.sr-live').evaluate('el=>el.open');assert page.locator('.sr-selection').evaluate('el=>el.open');assert 'user-scalable' not in page.locator('meta[name=viewport]').get_attribute('content')
    # At equivalent CSS viewport widths/heights for 100/150/200/300/400% of 1280x720.
    for zoom in (100,150,200,300,400):
        width=round(1280*100/zoom);height=round(720*100/zoom);page.set_viewport_size({'width':width,'height':height});page.wait_for_timeout(120)
        panel=page.locator('#openwebrx-panel-receiver').bounding_box();scroller=page.locator('.sr-panel-scroll');f=page.locator('.frequencies-container');scroller.evaluate('el=>el.scrollTop=0');page.wait_for_timeout(40)
        bounds=f.bounding_box();assert panel['y']>=66,(zoom,panel);assert bounds['y']>=66 and bounds['y']+bounds['height']<=height+1,(zoom,bounds,height)
        scroll=scroller.evaluate('el=>({h:el.clientHeight,s:el.scrollHeight,pin:el.classList.contains("sr-pin-frequency")})')
        if scroll['s']>scroll['h']:
            scroller.evaluate('el=>el.scrollTop=el.scrollHeight');page.wait_for_timeout(40);assert scroller.evaluate('el=>el.scrollTop')>0
            if scroll['pin']:
                pinned=f.bounding_box();assert pinned['y']>=66 and pinned['y']+pinned['height']<=height+1,(zoom,pinned)
        scroller.evaluate('el=>el.scrollTop=0')
        print(f'{zoom}% equivalent viewport {width}x{height}: panel bounded, frequency visible, scrolling {scroll["s"]>scroll["h"]}, sticky {scroll["pin"]}')
    # Use actual native frequency display via keyboard. No replacement tuning API.
    page.set_viewport_size({'width':640,'height':360});page.wait_for_timeout(120);button=page.get_by_role('button',name=re.compile('Frequenz ändern:'));button.focus();page.keyboard.press('Enter');inp=page.get_by_role('spinbutton',name='Empfangsfrequenz');assert inp.is_visible();inp.fill('7.1');page.keyboard.press('Enter');page.wait_for_function('tuned===7100000');assert button.is_visible()
    page.locator('.sr-selection > summary').focus();page.keyboard.press('Space');assert not page.locator('.sr-selection').evaluate('el=>el.open')
    page.locator('.sr-live > summary').click();page.wait_for_function("document.querySelector('.sr-live-body').textContent.includes('3 Zuhörer')");assert not page.locator('.sr-technical').first.is_visible();assert not page.get_by_text('D',exact=True).count()
    page.locator('.sr-options > summary').click();page.get_by_label('Technische Details anzeigen').check();assert page.locator('.sr-technical').first.is_visible();page.get_by_label('Klassische Profilliste').check();assert page.locator('#openwebrx-sdr-profiles-listbox').is_visible()
    assert page.evaluate('JSON.parse(Object.values(storageData)[0]).selection') is False
    stored=page.evaluate('storageData');page.evaluate('Plugins.smart_receiver.destroy()');page.close();page=browser.new_page(locale='de-DE',viewport={'width':640,'height':360});page.on('pageerror',lambda e:errors.append(str(e)));page.route('**/*',lambda route:route.abort());load(stored);page.locator('.sr-selection').wait_for();assert not page.locator('.sr-selection').evaluate('el=>el.open');assert page.locator('.sr-live').evaluate('el=>el.open');assert page.get_by_label('Technische Details anzeigen').is_checked();assert page.locator('#openwebrx-sdr-profiles-listbox').is_visible()
    page.get_by_role('button',name='Darstellung zurücksetzen').click();assert page.locator('.sr-selection').evaluate('el=>el.open');assert not page.locator('.sr-live').evaluate('el=>el.open');assert not page.locator('#openwebrx-sdr-profiles-listbox').is_visible()
    page.evaluate('Plugins.smart_receiver.destroy()');assert page.locator('.sr-panel-scroll').count()==0;assert page.locator('.frequencies-container').evaluate('el=>el.parentElement.id')=='openwebrx-panel-receiver';assert 'user-scalable=no' in page.locator('meta[name=viewport]').get_attribute('content');assert not errors,errors
    print('Native panel, keyboard frequency edit, collapsible sections, details, classic mode, storage/reload, reset and cleanup passed.')
    browser.close()
