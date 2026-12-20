/* SPDX-License-Identifier: AGPL-3.0-or-later
 * DL0PTB Smart Receiver & Profile Manager, V5.5.0-alpha.1
 */
(function () {
    'use strict';
    const plugin = Plugins.smart_receiver;
    plugin._version = 5.5;
    const base = new URL('.', document.currentScript.src);
    const de = (navigator.language || '').toLowerCase().startsWith('de');
    const t = (en, german) => de ? german : en;
    const strings = { other: t('Unassigned', 'Nicht zugeordnet'), choose: t('Select…', 'Bitte auswählen…') };
    function make(tag, text) {
        const node = document.createElement(tag);
        if (text) node.textContent = text;
        return node;
    }
    function fill(select, rows, selected) {
        select.replaceChildren(new Option(strings.choose, ''));
        rows.forEach(row => select.add(new Option(row.label, row.id)));
        select.value = rows.some(row => row.id === selected) ? selected : '';
        select.disabled = !rows.length;
    }
    plugin.init = async function () {
        const native = document.getElementById('openwebrx-sdr-profiles-listbox');
        if (!native || typeof window.sdr_profile_changed !== 'function') return false;
        let mapping = {}, configOK = false, configRevision = '', configBusy = false;
        let config = {enabled:true,mode:'smart_owner',auto_default:true,force:true,notify:true,hide_disabled:true,interval:5,startup_auto:true,resume_owner:false,show_band_limits:true,compact_ui:true,collapse_receiver:false,collapse_live:true,collapse_details:true,scroll_panel:true,remember_ui:true,owner_timeout:true,owner_idle_minutes:20,owner_warning_seconds:60,owner_countdown:true};
        const configUrl = new URL('smartreceiver.json', document.baseURI);
        const autoAllowed = () => config.enabled && ['smart','smart_owner'].includes(config.mode);
        async function readConfig() {
            if(configBusy)return false;
            configBusy=true;
            const abort = new AbortController(), deadline=setTimeout(()=>abort.abort(),3500);
            try {
                const response = await fetch(configUrl, {cache:'no-store', credentials:'same-origin',signal:abort.signal});
                if (!response.ok) throw new Error('HTTP ' + response.status);
                const data = await response.json();
                if (data.schema !== 1 || !data.profiles || typeof data.profiles !== 'object' || !data.settings) throw new Error('Invalid schema');
                const changed = !configOK || configRevision !== data.revision || JSON.stringify(mapping) !== JSON.stringify(data.profiles);
                mapping = data.profiles; config = {...config,...data.settings}; configRevision=data.revision; configOK=true;
                return changed;
            } catch (error) {
                console.warn('Smart Receiver: configuration unavailable; native profile list remains accessible.', error);
                const changed=configOK;configOK=false;return changed;
            } finally {clearTimeout(deadline);configBusy=false;}
        }
        await readConfig();
        const root = make('div'); root.id = 'smart-receiver-v1';
        root.lang = de ? 'de' : 'en';
        const preferenceKey = 'smart-receiver-ui-v54:' + location.pathname;
        let preferences = {};
        function loadPreferences() {
            if (!config.remember_ui) return {};
            try {
                const parsed = JSON.parse(localStorage.getItem(preferenceKey) || '{}');
                return parsed && typeof parsed === 'object' && !Array.isArray(parsed) ? parsed : {};
            } catch (_) { return {}; }
        }
        preferences = loadPreferences();
        function pref(key, fallback) {return typeof preferences[key] === 'boolean' ? preferences[key] : fallback;}
        function remember(key, value) {
            preferences[key] = !!value;
            if (config.remember_ui) {try {localStorage.setItem(preferenceKey, JSON.stringify(preferences));} catch (_) {}}
        }
        function disclosure(parent, key, label, open) {
            const el = make('details'), summary = make('summary', label), body = make('div');
            el.open = pref(key, open); el.append(summary, body); parent.append(el);
            // Only persist actual user interactions, not initial or programmatic toggles.
            summary.addEventListener('click', () => remember(key, !el.open));
            return {el,summary,body};
        }
        const selection = disclosure(root,'selection','Smart Receiver',!config.collapse_receiver);
        selection.el.className = 'sr-selection'; selection.body.className = 'sr-fields';
        function field(label) {
            const wrapper = make('label', label), select = make('select');
            wrapper.append(select); selection.body.append(wrapper); return select;
        }
        const category = field(t('Category', 'Kategorie'));
        const band = field(t('Reception band', 'Empfangsband'));
        const receiver = field(t('Receiver / antenna', 'Empfänger / Antenne'));
        const apply = make('button', t('Apply profile', 'Profil übernehmen')); apply.type = 'button'; selection.body.append(apply);
        const activeStatus = make('div'); activeStatus.className = 'sr-active-status'; activeStatus.setAttribute('aria-live','polite'); root.append(activeStatus);
        const limitsStatus = make('div'); limitsStatus.className = 'sr-band-limits'; root.append(limitsStatus);
        const roleRow=make('div'); roleRow.className='sr-role-row'; root.append(roleRow);
        const roleStatus = make('div'); roleStatus.className = 'sr-role-status'; roleStatus.setAttribute('aria-live','polite'); roleRow.append(roleStatus);
        const countdown = make('div'); countdown.className='sr-owner-countdown'; countdown.hidden=true;
        countdown.setAttribute('role','timer'); countdown.setAttribute('aria-live','off'); roleRow.append(countdown);
        const status = make('div'); status.setAttribute('role','status'); status.setAttribute('aria-atomic','true'); root.append(status);
        const liveSection = disclosure(root,'live',t('Live receiver status', 'Live-Empfängerstatus'),!config.collapse_live);
        const live = liveSection.el, summary = liveSection.summary, liveBody = liveSection.body;
        live.className = 'sr-live'; liveBody.className = 'sr-live-body';
        const liveFreshness = make('small'); liveFreshness.className = 'sr-live-freshness'; live.append(liveFreshness);
        const options = disclosure(root,'options',t('More options','Weitere Optionen'),false);
        options.el.className='sr-options'; options.body.className='sr-fields';
        const classicLabel = make('label'); classicLabel.className = 'sr-classic';
        const classic = make('input'); classic.type = 'checkbox'; classic.checked = pref('classic',false);
        classicLabel.append(classic, document.createTextNode(t(' Classic profile list', ' Klassische Profilliste'))); options.body.append(classicLabel);
        const compactLabel = make('label'); compactLabel.className = 'sr-classic';
        const compact = make('input'); compact.type = 'checkbox'; compact.checked=pref('compact',config.compact_ui);
        compactLabel.append(compact, document.createTextNode(t(' Compact layout',' Kompakte Darstellung'))); options.body.append(compactLabel);
        const detailLabel=make('label'); detailLabel.className='sr-classic';
        const detailToggle=make('input'); detailToggle.type='checkbox'; detailToggle.checked=pref('details',!config.collapse_details);
        detailLabel.append(detailToggle,document.createTextNode(t(' Show technical details',' Technische Details anzeigen'))); options.body.append(detailLabel);
        const reset=make('button',t('Reset display preferences','Darstellung zurücksetzen')); reset.type='button'; options.body.append(reset);
        native.parentElement.insertBefore(root, native);
        function applyAppearance() {
            root.classList.toggle('sr-compact',compact.checked);
            root.classList.toggle('sr-show-details',detailToggle.checked);
        }
        applyAppearance();
        compact.addEventListener('change',()=>{remember('compact',compact.checked);applyAppearance();updateRole();});
        detailToggle.addEventListener('change',()=>{remember('details',detailToggle.checked);applyAppearance();});
        // Wrap existing control nodes, not the externally positioned native plugin buttons.
        // Preserve their DOM identities, event handlers, and sibling relationships.
        const panel = native.closest('#openwebrx-panel-receiver');
        const waterfall = panel && panel.closest('.openwebrx-waterfall-container');
        const frequency = panel && panel.querySelector('.frequencies-container');
        let scroller=null, sizeObserver=null, resizeFrame=0;
        function measurePanel() {
            if (!scroller || !panel.classList.contains('sr-scroll-enabled')) return;
            const rect=waterfall.getBoundingClientRect();
            const style=getComputedStyle(panel);
            const edges=['marginTop','marginBottom','paddingTop','paddingBottom','borderTopWidth','borderBottomWidth'].reduce((sum,k)=>sum+(parseFloat(style[k])||0),0);
            const viewport=window.visualViewport;
            const viewportTop=viewport ? viewport.offsetTop : 0;
            const viewportBottom=viewportTop+(viewport ? viewport.height : window.innerHeight);
            const height=Math.max(0,Math.floor(Math.min(rect.bottom,viewportBottom)-Math.max(rect.top,viewportTop)-edges));
            // Native panel is bottom anchored. Leave enough scroll room even when zoomed.
            scroller.style.maxHeight=height+'px';
            const frequencyHeight=frequency ? frequency.offsetHeight : 0;
            scroller.classList.toggle('sr-pin-frequency',!!frequency && height-frequencyHeight>=72);
            scroller.style.setProperty('--sr-frequency-height',frequencyHeight+'px');
        }
        function scheduleMeasure() {if(!resizeFrame)resizeFrame=requestAnimationFrame(()=>{resizeFrame=0;measurePanel();});}
        function setScroll(enabled) {
            if (!panel || !waterfall || !frequency) return;
            if (enabled && !scroller) {
                scroller=make('div'); scroller.className='sr-panel-scroll'; scroller.tabIndex=0;
                scroller.setAttribute('role','region'); scroller.setAttribute('aria-label',t('Receiver controls, scrollable','Empfängerbedienung, scrollbar'));
                const children=Array.from(panel.children).filter(n=>n.id!=='openwebrx-panel-plugins');
                panel.insertBefore(scroller,children[0]||null); children.forEach(n=>scroller.append(n));
                panel.classList.add('sr-scroll-enabled');
                scroller.addEventListener('focusin',event=>{
                    const node=event.target;
                    if (node===scroller || !scroller.classList.contains('sr-pin-frequency') || frequency.contains(node)) return;
                    const item=node.getBoundingClientRect(), top=frequency.getBoundingClientRect().bottom;
                    if(item.top<top)scroller.scrollTop-=top-item.top+4;
                });
                if(typeof ResizeObserver==='function'){sizeObserver=new ResizeObserver(scheduleMeasure);sizeObserver.observe(waterfall);sizeObserver.observe(frequency);}
                window.addEventListener('resize',scheduleMeasure); window.visualViewport?.addEventListener('resize',scheduleMeasure);
                window.visualViewport?.addEventListener('scroll',scheduleMeasure); scheduleMeasure();
            } else if(!enabled && scroller) {
                if(sizeObserver)sizeObserver.disconnect();sizeObserver=null;
                window.removeEventListener('resize',scheduleMeasure);window.visualViewport?.removeEventListener('resize',scheduleMeasure);window.visualViewport?.removeEventListener('scroll',scheduleMeasure);
                if(resizeFrame)cancelAnimationFrame(resizeFrame);resizeFrame=0;
                while(scroller.firstChild)panel.insertBefore(scroller.firstChild,scroller);
                scroller.remove();scroller=null;panel.classList.remove('sr-scroll-enabled');
            }
        }
        // Make the existing native click-to-edit frequency control keyboard accessible.
        const nativeFrequency=frequency && frequency.querySelector('.webrx-actual-freq');
        let frequencyCleanup=()=>{}, frequencyInitObserver=null;
        function enhanceFrequency() {
            if(!nativeFrequency)return false;
            const display=Array.from(nativeFrequency.children).find(n=>!n.classList.contains('input-group'));
            const input=nativeFrequency.querySelector('input'), units=nativeFrequency.querySelector('select');
            if(!display || !input || !units)return false;
            const attrs=[[display,'tabindex'],[display,'role'],[display,'aria-label'],[input,'aria-label'],[units,'aria-label'],[units,'tabindex']];
            const original=attrs.map(([n,k])=>n.getAttribute(k));
            display.tabIndex=0;display.setAttribute('role','button');
            const labelFrequency=()=>display.setAttribute('aria-label',t('Change frequency: ','Frequenz ändern: ')+display.textContent.trim());
            labelFrequency();const freqObserver=new MutationObserver(labelFrequency);freqObserver.observe(display,{childList:true,subtree:true,characterData:true});
            input.setAttribute('aria-label',t('Receive frequency','Empfangsfrequenz'));units.setAttribute('aria-label',t('Frequency unit','Frequenzeinheit'));units.tabIndex=0;
            const activate=event=>{if(event.key==='Enter'||event.key===' '){event.preventDefault();event.stopPropagation();display.click();}};
            const restoreFocus=event=>{if(event.key==='Enter'||event.key==='Escape')requestAnimationFrame(()=>{if(display.getClientRects().length && (document.activeElement===input || document.activeElement===document.body))display.focus();});};
            display.addEventListener('keydown',activate);input.addEventListener('keydown',restoreFocus);
            frequencyCleanup=()=>{freqObserver.disconnect();display.removeEventListener('keydown',activate);input.removeEventListener('keydown',restoreFocus);attrs.forEach(([n,k],i)=>{if(original[i]===null)n.removeAttribute(k);else n.setAttribute(k,original[i]);});};
            return true;
        }
        // Native initialization can finish after the plugin's fetch on a slow page.
        if(nativeFrequency && !enhanceFrequency()){
            frequencyInitObserver=new MutationObserver(()=>{if(enhanceFrequency()){frequencyInitObserver.disconnect();frequencyInitObserver=null;}});
            frequencyInitObserver.observe(nativeFrequency,{childList:true,subtree:true});
        }
        // Allow browser pinch zoom in the native page; do not modify index.html on disk.
        const viewportMeta=panel && document.querySelector('meta[name=viewport]');
        const oldViewport=viewportMeta && viewportMeta.content;
        if(viewportMeta)viewportMeta.content=oldViewport.split(',').map(x=>x.trim()).filter(x=>! /^(maximum-scale|minimum-scale|user-scalable)\s*=/i.test(x)).join(', ');
        setScroll(config.scroll_panel);
        // Never remove or rewrite native options. Other plugins can still use them.
        native.classList.toggle('sr-native-hidden', !classic.checked);
        classic.addEventListener('change', () => {remember('classic',classic.checked);native.classList.toggle('sr-native-hidden', !classic.checked);});
        let rows = [], last = '', confirmed = '', pending = null, notice = ''; 
        let snapshot = null, liveError = false, disposed = false, inFlight = null;
        let pollTimer = null;
        let roleReceived=0, roleDeadline=null, roleSocket=null;
        let rejection = '', sessionRole = null, automaticMode = config.auto_default && autoAllowed();
        const AUTO = '__smart_receiver_auto__';
        const rejectionReasons = {listeners:t('Other listeners are using this receiver.','Andere Zuhörer nutzen diesen Empfänger.'),background:t('Background services are active.','Hintergrunddienste sind aktiv.'),busy:t('Another receiver operation is in progress. Try again.','Ein Empfängervorgang läuft. Bitte erneut versuchen.'),transition:t('Receiver is changing state.','Empfänger wechselt den Betriebszustand.'),unavailable:t('Receiver unavailable.','Empfänger nicht verfügbar.'),locked:t('Profile locked.','Profil gesperrt.'),invalid_profile:t('Unknown profile.','Unbekanntes Profil.'),no_capacity:t('No suitable receiver available. Current reception retained.','Kein geeigneter Empfänger frei. Der bisherige Empfang bleibt bestehen.'),alternative_available:t('An alternative is available. Use automatic selection or choose it manually.','Ein alternativer Empfänger ist verfügbar. Automatische Auswahl nutzen oder manuell wählen.'),confirmation_expired:t('Confirmation expired or occupancy changed. Request again.','Bestätigung abgelaufen oder Belegung geändert. Bitte erneut anfragen.'),policy_disabled:t('This operation is disabled by the receiver policy.','Dieser Vorgang ist durch die Empfängerrichtlinie deaktiviert.')};
        const liveUrl = new URL('status.json', document.baseURI);
        liveUrl.searchParams.set('smart_receiver', '1');
        const stateLabels = {Running:t('Running','Läuft'),Stopped:t('Stopped','Gestoppt'),Starting:t('Starting','Startet'),Stopping:t('Stopping','Stoppt'),Tuning:t('Tuning','Wird abgestimmt')};
        function validSnapshot(data) {
            return data && data.schema === 1 && Array.isArray(data.receivers) &&
                data.receivers.every(r => r && typeof r.id === 'string' && typeof r.name === 'string' &&
                    typeof r.enabled === 'boolean' && typeof r.failed === 'boolean' &&
                    typeof r.profile_id === 'string' && typeof r.profile_name === 'string' &&
                    Object.prototype.hasOwnProperty.call(stateLabels,r.state) &&
                    ['listeners','background_clients','decoder_chains'].every(k => Number.isInteger(r[k]) && r[k]>=0) &&
                    ['center_freq','sample_rate'].every(k => r[k] === null || Number.isFinite(r[k])));
        }
        let lastLiveSignature = '';
        function renderLive() {
            if (!live.open) return;
            // Avoid replacing a focused disclosure or a user's text selection on polling.
            const selectionText=window.getSelection?.();
            if (liveBody.contains(document.activeElement) || (selectionText && !selectionText.isCollapsed && liveBody.contains(selectionText.anchorNode))) {
                const nextSignature=JSON.stringify([snapshot,liveError,category.value,band.value,receiver.value,activeId(),config.hide_disabled]);
                if(nextSignature!==lastLiveSignature)liveFreshness.textContent=t('Update pending while reading; focus outside the status to refresh.','Aktualisierung ausstehend; zum Aktualisieren den Statusbereich verlassen.');
                return;
            }
            const signature=JSON.stringify([snapshot,liveError,category.value,band.value,receiver.value,activeId(),config.hide_disabled]);
            if(signature===lastLiveSignature)return;
            lastLiveSignature=signature;
            liveBody.replaceChildren();
            if (!snapshot) {
                liveFreshness.textContent='';
                liveBody.append(make('div', liveError ? t('Status unavailable — occupancy unknown.','Status nicht verfügbar – Belegung unbekannt.') : t('Loading status…','Status wird geladen…')));
                return;
            }
            const groupRows = rows.filter(r => r.category === category.value && r.group === band.value);
            const ids = new Set(groupRows.map(r => r.id.split('|')[0]));
            const enabled = snapshot.receivers.filter(r => !config.hide_disabled || r.enabled);
            summary.textContent=t('Live receiver status','Live-Empfängerstatus')+' ('+enabled.length+')';
            const candidates = enabled.filter(r => ids.has(r.id));
            const others = enabled.filter(r => !ids.has(r.id));
            function line(r) {
                const card = make('div'); card.className = 'sr-live-row';
                const heading = make('strong', r.name); card.append(heading);
                const same = groupRows.some(x => x.id === r.id+'|'+r.profile_id);
                const selected = r.id === receiver.value.split('|')[0];
                if (r.id === activeId().split('|')[0]) heading.textContent += t(' (in use)',' (in Benutzung)');
                else if (selected) heading.textContent += t(' (selected)',' (gewählt)');
                let desc, kind;
                if (!r.enabled) {desc=t('Disabled','Deaktiviert');kind='unknown';}
                else if (r.failed) {desc=t('Failed','Fehler');kind='unknown';}
                else if (r.state !== 'Running') {desc=stateLabels[r.state];kind='unknown';}
                else if (!ids.has(r.id)) {desc=stateLabels[r.state];kind='unknown';}
                else if (same) {desc=t('Matching profile active','Passendes Profil aktiv');kind='match';}
                else {desc=t('Other profile active','Anderes Profil aktiv');kind='other';}
                const label=make('div',desc); label.className='sr-live-'+kind; card.append(label);
                card.append(make('div', r.profile_name+' · '+r.listeners+' '+t('listeners','Zuhörer')));
                const technical=make('div');technical.className='sr-technical';card.append(technical);
                technical.append(make('div',r.decoder_chains+' '+t('decoder chains','Decoderketten')+' · '+r.background_clients+' '+t('background clients','Hintergrundclients')));
                if (r.center_freq !== null && r.sample_rate !== null && r.sample_rate > 0) {
                    const fmt = n => (n/1e6).toLocaleString(de?'de-DE':'en-US',{maximumFractionDigits:6});
                    technical.append(make('div',t('Nominal window: ','Nominales Fenster: ')+fmt(r.center_freq-r.sample_rate/2)+'–'+fmt(r.center_freq+r.sample_rate/2)+' MHz'));
                }
                return card;
            }
            candidates.forEach(r => liveBody.append(line(r)));
            for (const id of ids) if (!snapshot.receivers.some(r=>r.id===id)) {
                const r=groupRows.find(r=>r.id.split('|')[0]===id);
                liveBody.append(make('div',r.receiver+': '+t('Status unknown','Status unbekannt')));
            }
            if (others.length) {
                const extra=make('details'); extra.className='sr-live-extra';
                // Preserve the expanded state across polling updates.
                extra.open=showOthers;
                extra.addEventListener('toggle',()=>{if(extra.isConnected) showOthers=extra.open;});
                const extraSummary=make('summary',t('Other receivers','Weitere Empfänger')+' ('+others.length+')');extraSummary.addEventListener('click',()=>remember('others',!extra.open));extra.append(extraSummary);
                others.forEach(r=>extra.append(line(r)));liveBody.append(extra);
            }
            liveFreshness.textContent=snapshot.switch_guard === true ? t('Snapshot; server checks profile changes.','Momentaufnahme; Server prüft Profilwechsel.') : t('Snapshot; no switching protection.','Momentaufnahme; kein Umschaltschutz.');
        }
        let showOthers = pref('others',false);
        liveBody.addEventListener('focusout',()=>setTimeout(()=>{if(!disposed)renderLive();},0));
        function selectionChanged(){if(!disposed && live.open)renderLive();}
        document.addEventListener('selectionchange',selectionChanged);
        async function poll() {
            if (disposed || !config.enabled || document.hidden || !live.open || inFlight) return;
            const controller = new AbortController(); inFlight=controller;
            const deadline = setTimeout(()=>controller.abort(),3500);
            try {
                const response=await fetch(liveUrl,{cache:'no-store',credentials:'same-origin',signal:controller.signal});
                if (!response.ok) throw new Error('HTTP '+response.status);
                const data=await response.json();
                if(!validSnapshot(data)) throw new Error('Invalid live status schema');
                if (!disposed && !document.hidden && live.open) {snapshot=data;liveError=false;refresh(false);renderLive();}
            } catch(error) {
                if(!disposed && !document.hidden && live.open) {snapshot=null;liveError=true;renderLive();}
            } finally {clearTimeout(deadline);inFlight=null;}
        }
        function visibilityChanged() {
            if(!document.hidden){requestRole();updateRole();}
            snapshot=null;liveError=false;lastLiveSignature='';liveFreshness.textContent='';summary.textContent=t('Live receiver status','Live-Empfängerstatus');renderLive();
            if (document.hidden || !live.open) {if(inFlight) inFlight.abort();}
            else poll();
        }
        document.addEventListener('visibilitychange',visibilityChanged);
        live.addEventListener('toggle',visibilityChanged);
        function activeId() {
            const id = typeof currentprofile !== 'undefined' && currentprofile ? currentprofile.toString() : '';
            return id && !id.split('|').some(x => !x || x === 'undefined' || x === 'null') ? id : '';
        }
        function available() {
            if (!configOK) return [];
            return Array.from(native.options).filter(o => o.value && !o.disabled).flatMap(o => {
                const id = o.value, entry = Object.prototype.hasOwnProperty.call(mapping, id) ? mapping[id] : null;
                if (entry && entry.native_name === o.text && ['category','group','label','receiver'].every(k => typeof entry[k] === 'string' && entry[k]) && (entry.manual !== false || (entry.automatic !== false && autoAllowed()))) {
                    return [{id, category:entry.category === 'Amateur radio (review)' ? 'Amateur radio' : entry.category, group:entry.group, label:entry.label, receiver:entry.receiver, native:o.text,
                        category_order:entry.category_order??0,band_order:entry.band_order??0,low:entry.low,high:entry.high,manual:entry.manual!==false,automatic:entry.automatic!==false}];
                }
                return [];
            });
        }
        function unique(list, key, label) {
            const map = new Map(); list.forEach(r => {if (!map.has(r[key])) map.set(r[key], {id:r[key],label:r[label],order:key==='category'?r.category_order:r.band_order});});
            return Array.from(map.values()).sort((a,b) => a.order-b.order || a.label.localeCompare(b.label, undefined, {numeric:true}));
        }
        const resumeKey = 'smart-receiver-owner:'+location.pathname;
        let resumeToken = null;
        try { resumeToken=sessionStorage.getItem(resumeKey); } catch (_) {}
        function storeResume(value) {
            resumeToken=value;
            try { if(value) sessionStorage.setItem(resumeKey,value); else sessionStorage.removeItem(resumeKey); } catch (_) {}
        }
        function rangeLabel(entry) {
            if(!entry || !Number.isSafeInteger(entry.low) || !Number.isSafeInteger(entry.high) || entry.low<0 || entry.high<=entry.low) return '';
            const fmt=n=>(n/1e6).toLocaleString(de?'de-DE':'en-US',{useGrouping:false,maximumFractionDigits:6});
            return fmt(entry.low)+'–'+fmt(entry.high)+' MHz';
        }
        function groupChoices() { return rows.filter(r => r.category === category.value && r.group === band.value); }
        function autoChoices() { return groupChoices().filter(r=>r.automatic); }
        function updateApply() {
            apply.disabled = !configOK || !config.enabled || !receiver.value || (receiver.value === AUTO ? !autoChoices().length : receiver.value === activeId()) || !!pending;
        }
        function sendSmart(action, params={}) {
            if (typeof ws === 'undefined' || !ws || ws.readyState !== 1) return false;
            const key = typeof UI !== 'undefined' ? UI.getDemodulatorPanel().getMagicKey() : undefined;
            ws.send(JSON.stringify({type:'smart_receiver',params:{action,...params,key}}));
            return true;
        }
        function updateRole() {
            const now=performance.now();
            const current = sessionRole && now-roleReceived<20000 && sessionRole.profile === activeId() && typeof ws !== 'undefined' && ws && ws === roleSocket && ws.readyState === 1;
            const ownershipMode=config.enabled && ['owner','smart_owner'].includes(config.mode);
            roleRow.hidden = !ownershipMode;
            roleStatus.hidden = !ownershipMode;
            const owner=current && sessionRole.role==='owner';
            const timed=owner && config.owner_timeout && roleDeadline!==null;
            const seconds=timed?Math.max(0,Math.ceil((roleDeadline-now)/1000)):null;
            const expired=timed && seconds===0;
            const warning=timed && !expired && sessionRole.warning_seconds>0 && seconds<=sessionRole.warning_seconds;
            let roleText = owner ? (compact.checked?t('Profile owner','Profilinhaber'):t('Profile owner – priority to switch','Profilinhaber – vorrangiges Umschaltrecht')) : current && sessionRole.role === 'member' ? (compact.checked?t('Shared listener','Mitbenutzer'):t('Shared listener – no shared retune','Mitbenutzer – kein gemeinsamer Bandwechsel')) : current && sessionRole.role==='vacant' ? t('Profile ownership free','Profilhoheit frei') : t('Profile role unknown','Profilhoheit unbekannt');
            if(expired)roleText=t('Ownership expired – checking','Profilhoheit abgelaufen – Prüfung');
            else if(warning)roleText=t('Profile owner – expiring soon','Profilinhaber – läuft gleich ab');
            else if(current && config.owner_timeout && sessionRole.previous_owner_expired && sessionRole.role==='member')roleText=t('Shared listener (ownership expired)','Mitbenutzer (Profilhoheit abgelaufen)');
            else if(current && config.owner_timeout && sessionRole.previous_owner_expired && sessionRole.role==='vacant')roleText=t('Ownership expired – free','Profilhoheit abgelaufen – frei');
            if(roleStatus.textContent!==roleText)roleStatus.textContent=roleText;
            countdown.hidden=!(ownershipMode && config.owner_countdown && timed && !expired);
            if(!countdown.hidden){
                const value=String(Math.floor(seconds/60)).padStart(2,'0')+':'+String(seconds%60).padStart(2,'0');
                const label=(compact.checked?t('Remaining: ','Restzeit: '):t('Ownership remaining: ','Profilhoheit noch: '))+value;
                if(countdown.textContent!==label)countdown.textContent=label;
                countdown.classList.toggle('sr-time-warning',warning);
            }
        }
        function requestRole() {
            if (document.hidden || !config.enabled || !['owner','smart_owner'].includes(config.mode)) return;
            try {if(!sendSmart('role',config.resume_owner && resumeToken ? {resume:resumeToken} : {})){sessionRole=null;roleDeadline=null;updateRole();}}
            catch (_) {sessionRole=null;roleDeadline=null;updateRole();}
        }

        function render(selection) {
            const cat = selection ? selection.category : category.value;
            const grp = selection ? selection.group : band.value;
            const id = selection ? selection.id : receiver.value;
            const translated = {'Satellites':'Satelliten','Radiosondes':'Wettersonden','CB':'CB-Funk','Aviation':'Flugfunk','Special services':'Spezialfunk','Long / medium wave':'Lang- und Mittelwelle','Broadcast':'Rundfunk','Amateur radio':'Amateurfunk','Other':'Sonstige','Unassigned':'Nicht zugeordnet'};
            fill(category, unique(rows,'category','category').map(r => ({id:r.id,label:de ? translated[r.label] || r.label : r.label})),cat);
            const filtered = rows.filter(r => r.category === category.value);
            const bands = unique(filtered,'group','label');
            bands.forEach(b => {
                if (bands.some(other => other.id !== b.id && other.label === b.label)) {
                    b.display = b.label + ' — ' + filtered.filter(r => r.group === b.id).map(r => r.receiver).join(', ');
                }
            });
            fill(band, bands.map(b => {const range=config.show_band_limits ? rangeLabel(filtered.find(r=>r.group===b.id)) : ''; return {id:b.id,label:(b.display || b.label)+(range?' ('+range+')':'')};}),grp);
            const activeRange=config.show_band_limits ? rangeLabel(mapping[activeId()]) : '';
            limitsStatus.hidden=!activeRange;limitsStatus.textContent=activeRange?t('Defined band: ','Definiertes Band: ')+activeRange:'';
            const choices = filtered.filter(r => r.group === band.value && r.manual);
            const canAuto=autoAllowed() && autoChoices().length>0;
            fill(receiver, [...(canAuto ? [{id:AUTO,label:t('Automatic selection','Automatische Auswahl')}] : []), ...choices.map(r => ({id:r.id,label:choices.filter(x => x.receiver === r.receiver).length > 1 ? r.native : r.receiver}))], automaticMode && canAuto ? AUTO : id);
            if (!receiver.value && (choices.length || canAuto)) { receiver.value=canAuto && (config.auto_default || !choices.length)?AUTO:choices[0].id; automaticMode=receiver.value===AUTO; }
            updateApply();
            renderLive();
        }
        category.addEventListener('change', () => {band.value = ''; receiver.value = ''; render();});
        band.addEventListener('change', () => {receiver.value = ''; render();});
        receiver.addEventListener('change', () => {automaticMode=receiver.value===AUTO;updateApply();renderLive();});
        function profileLabel(id) {
            const row = rows.find(r => r.id === id);
            if (row) return row.native;
            const entry = mapping[id];
            if (entry && typeof entry.native_name === 'string') return entry.native_name;
            const [device, profile] = id.split('|');
            const actual = snapshot && snapshot.receivers.find(r => r.id === device);
            return actual ? actual.name + ' — ' + (actual.profile_id === profile ? actual.profile_name : t('profile unknown','Profil unbekannt')) : id;
        }
        function refresh(force) {
            const next = available();
            const signature = JSON.stringify(next);
            const actual = activeId();
            const prior = confirmed;
            const changed = actual !== prior;
            const listChanged = signature !== last;
            if (listChanged) { rows = next; last = signature; }
            if (changed || listChanged || force) {
                confirmed = actual;
                const selected = rows.find(r => r.id === actual);
                // A server-confirmed change takes precedence over a local draft.
                if (changed || !category.value || force) render(selected); else render();
            }
            if (pending && pending.automatic && pending.target && actual === pending.target) {
                pending = null; notice = t('Automatically assigned: ', 'Automatisch zugewiesen: ') + profileLabel(actual); rejection = '';
            } else if (pending && !pending.automatic && actual === pending.id) {
                pending = null; notice = t('Profile confirmed.', 'Profil übernommen.'); rejection = '';
            } else if (pending && !pending.automatic && changed && actual && actual !== pending.before) {
                notice = t('Requested: ', 'Angefragt: ') + profileLabel(pending.id) + '. ' + t('Server confirmed a different profile.', 'Server hat ein anderes Profil bestätigt.');
                pending = null;
            } else if (pending && Date.now() >= pending.until) {
                pending = null; notice = t('Request not confirmed.', 'Anfrage nicht bestätigt.');
            } else if (changed && prior && actual) {
                notice = t('Receiver/profile changed: ', 'Empfänger/Profil gewechselt: ') + profileLabel(prior) + ' → ' + profileLabel(actual);
            }
            const message = pending ? t('Profile request sent; awaiting confirmation.', 'Profilwechsel angefordert; warte auf Bestätigung.') : [rejection,notice].filter(Boolean).join(' ');
            if (status.textContent !== message) status.textContent = message;
            const activeText = actual ? t('Active: ', 'Aktiv: ') + profileLabel(actual) : t('No confirmed active profile.', 'Kein bestätigtes aktives Profil.');
            if (activeStatus.textContent !== activeText) activeStatus.textContent = activeText;
            updateRole();
            updateApply();
        }
        apply.addEventListener('click', () => {
            const automatic = receiver.value === AUTO;
            const id = automatic ? (autoChoices()[0] || {}).id : receiver.value;
            if (!id || (!automatic && id === activeId()) || pending || !Array.from(native.options).some(o => o.value === id && !o.disabled)) return;
            if (typeof ws === 'undefined' || !ws || ws.readyState !== 1) {notice = t('WebSocket disconnected. ', 'WebSocket nicht verbunden. '); refresh(false); return;}
            if (!window.confirm((snapshot ? snapshot.switch_guard === true : configOK && config.enabled && config.mode !== 'classic') ? t('Request profile change? The server checks occupancy.','Profilwechsel anfragen? Der Server prüft die Belegung.') : t('Switch receiver profile? Other listeners may be affected.', 'Empfangsprofil umschalten? Andere Zuhörer können betroffen sein.'))) return;
            rejection = '';
            const before = activeId();
            const previous = native.value;
            try {
                notice = '';
                pending = {id, before, automatic, until:Date.now()+15000};
                if (automatic) {if(!sendSmart('auto',{profile:id})) throw new Error('Disconnected');}
                else {if(!sendSmart('manual',{profile:id})) throw new Error('Disconnected');}
            } catch (error) {pending = null; native.value = previous; notice = t('Request failed. ', 'Anfrage fehlgeschlagen. '); console.error('Smart Receiver: profile request failed',error);}
            refresh(false);
        });
        // Observe native options and reconcile confirmed state without wrapping the WebSocket.
        const observer = new MutationObserver(() => refresh(false));
        observer.observe(native,{childList:true,subtree:true,characterData:true,attributes:true});
        native.addEventListener('change', () => {pending = null; rejection = ''; notice = '';});
        [category,band,receiver].forEach(el => el.addEventListener('change', () => {rejection = '';notice = '';refresh(false);}));
        const timer = setInterval(() => refresh(false),500);
        function smartEvent(event) {
            const value=event.detail;
            if (!value || typeof value !== 'object') return;
            if (value.event === 'role') { sessionRole=value; roleSocket=typeof ws==='undefined'?null:ws; roleReceived=performance.now(); roleDeadline=value.role==='owner' && Number.isInteger(value.remaining_ms) && value.remaining_ms>=0 && value.remaining_ms<=7200000 ? roleReceived+value.remaining_ms : null; if(config.resume_owner && typeof value.resume_token==='string') storeResume(value.resume_token); else storeResume(null); if(value.resumed){notice=t('Profile ownership recovered.','Profilhoheit wiederhergestellt.');refresh(false);}updateRole();return; }
            if (value.event === 'selected') {
                if (pending && pending.automatic && typeof value.profile==='string') pending.target=value.profile;
                refresh(false);return;
            }
            if (value.event === 'owner_changed') {notice=t('The profile owner changed the shared band.','Der Profilinhaber hat das gemeinsame Band gewechselt.');rejection='';refresh(false);return;}
            if (value.event === 'confirm' && typeof value.token==='string' && Number.isInteger(value.others) && value.others>0) {
                const accepted=window.confirm(t('You own this profile. No alternative receiver is available. Switching ', 'Du bist Profilinhaber. Kein alternativer Empfänger verfügbar. Der Wechsel ') + value.receiver + ': ' + value.current + ' → ' + value.requested + t(' will interrupt ', ' unterbricht ') + value.others + t(' other listener(s). Switch anyway?', ' weitere Zuhörer. Trotzdem umschalten?'));
                if (!accepted) {try {sendSmart('cancel',{token:value.token});} catch (_) {} pending=null;notice=t('Switch cancelled.','Bandwechsel abgebrochen.');rejection='';refresh(false);return;}
                try {if (!sendSmart('confirm',{token:value.token})) throw new Error('Disconnected'); if(pending) pending.until=Date.now()+15000;}
                catch (_) {pending=null;notice=t('Request failed.','Anfrage fehlgeschlagen.');refresh(false);}
            }
        }
        document.addEventListener('dl0ptb:smart-receiver',smartEvent);
        const roleTimer=setInterval(requestRole,5000);requestRole();
        if (window.jQuery) {
            window.jQuery(document).on('server:config:after.smartReceiver', () => refresh(false));
            window.jQuery(document).on('server:log_message:after.smartReceiver', (_event, value) => {
                if (typeof value !== 'string' || !value.startsWith('Smart Receiver: ')) return;
                const code = value.slice('Smart Receiver: '.length).split(' - ',1)[0];
                if (!Object.prototype.hasOwnProperty.call(rejectionReasons,code)) return;
                const requested = pending && pending.id;
                pending = null;
                notice = requested ? t('Requested: ', 'Angefragt: ') + profileLabel(requested) : '';
                rejection = rejectionReasons[code];
                refresh(false);
                poll();
            });
        }
        function applyConfigVisibility() {
            root.style.display=config.enabled && configOK ? '' : 'none';
            native.classList.toggle('sr-native-hidden',config.enabled && configOK && !classic.checked);
        }
        function restartPolling(){clearInterval(pollTimer);pollTimer=setInterval(poll,[5,10,20,30,60].includes(config.interval)?config.interval*1000:5000);}
        async function refreshConfig() {
            if(disposed || document.hidden)return;
            const oldInterval=config.interval,oldAuto=config.auto_default,oldRemember=config.remember_ui;
            const changed=await readConfig();
            if(disposed)return;
            if(changed){
                if(oldRemember && !config.remember_ui){try{localStorage.removeItem(preferenceKey);}catch(_){}}
                setScroll(config.scroll_panel);
                if(oldAuto!==config.auto_default)automaticMode=config.auto_default;
                if(!autoAllowed())automaticMode=false;
                if(!config.resume_owner)storeResume(null);
                applyConfigVisibility();refresh(false);render();requestRole();
                if(oldInterval!==config.interval)restartPolling();
                poll();
            }
        }
        reset.addEventListener('click',()=>{
            preferences={};try{localStorage.removeItem(preferenceKey);}catch(_){}
            selection.el.open=!config.collapse_receiver; live.open=!config.collapse_live;
            compact.checked=config.compact_ui; detailToggle.checked=!config.collapse_details;
            classic.checked=false;showOthers=false;lastLiveSignature='';applyAppearance();applyConfigVisibility();renderLive();
        });
        const configTimer=setInterval(refreshConfig,15000);
        applyConfigVisibility();refresh(true);
        restartPolling();poll();
        plugin.destroy = function () {disposed=true;clearInterval(configTimer);clearInterval(roleTimer);document.removeEventListener('dl0ptb:smart-receiver',smartEvent);clearInterval(pollTimer);if(inFlight) inFlight.abort();document.removeEventListener('visibilitychange',visibilityChanged);document.removeEventListener('selectionchange',selectionChanged);clearInterval(timer); observer.disconnect(); if (window.jQuery) window.jQuery(document).off('.smartReceiver'); native.classList.remove('sr-native-hidden'); root.remove();setScroll(false);if(frequencyInitObserver)frequencyInitObserver.disconnect();frequencyCleanup();if(viewportMeta)viewportMeta.content=oldViewport;};
        return true;
    };
})();
