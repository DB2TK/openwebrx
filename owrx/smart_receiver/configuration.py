# SPDX-License-Identifier: AGPL-3.0-or-later
"""Single persistent Smart Receiver configuration; no writes to native SDR settings."""
import hashlib
import json
import logging
import os
import re
from pathlib import Path
import tempfile

logger = logging.getLogger(__name__)
BASE = Path(__file__).resolve().parents[1]
MODES = ('classic', 'protected', 'owner', 'smart', 'smart_owner')
DEFAULTS = dict(enabled=True, mode='smart_owner', auto_default=True, force=True,
                notify=True, hide_disabled=True, interval=5, startup_auto=True,
                resume_owner=False, show_band_limits=True,
                compact_ui=True, collapse_receiver=False, collapse_live=True,
                collapse_details=True, scroll_panel=True, remember_ui=True,
                owner_timeout=True, owner_idle_minutes=20, owner_warning_seconds=60, owner_countdown=True)
MAX_BYTES = 2 * 1024 * 1024


def data_path():
    from owrx.config.core import CoreConfig
    return Path(CoreConfig().get_data_directory()) / 'smart_receiver-v55.json'


def parse(raw):
    if len(raw) > MAX_BYTES:
        raise ValueError('Configuration too large')
    if isinstance(raw, (bytes, bytearray)):
        raw = raw.decode('utf-8')
    depth = 0
    quoted = escaped = False
    for char in raw:
        if quoted:
            if escaped: escaped = False
            elif char == '\\': escaped = True
            elif char == '"': quoted = False
        elif char == '"': quoted = True
        elif char in '[{':
            depth += 1
            if depth > 64: raise ValueError('Configuration nesting too deep')
        elif char in ']}': depth -= 1
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError('Duplicate JSON key')
            result[key] = value
        return result
    def invalid_constant(value):
        raise ValueError('Invalid JSON constant')
    try:
        return json.loads(raw, object_pairs_hook=pairs, parse_constant=invalid_constant)
    except RecursionError as exc:
        raise ValueError('Configuration nesting too deep') from exc


def read(path):
    with path.open('rb') as stream:
        return parse(stream.read(MAX_BYTES + 1))


def catalog():
    from owrx.config import Config
    result = {}
    devices = Config.get()['sdrs']
    for sid, device in list(devices.items()):
        if 'profiles' not in device:
            continue
        for pid, profile in list(device['profiles'].items()):
            name = device['name']; pname = profile['name']
            # Only publish the small, non-secret inventory required for assignment.
            radio = {k: profile[k] if k in profile else device[k] if k in device else None
                     for k in ("center_freq", "samp_rate", "start_freq", "start_mod")}
            result[sid+'|'+pid] = dict(receiver=name, profile=pname,
                native_name=name+' '+pname, enabled=bool(device['enabled']) if 'enabled' in device else True,
                device=sid, profile_id=pid, **radio)
    return result


def migrate(mapping, policy):
    categories, bands, assignments = {}, {}, {}
    order = policy.get('group_priorities', {})
    for key, entry in mapping.get('profiles', {}).items():
        category = entry['category'].replace('Amateur radio (review)', 'Amateur radio')
        cid = 'category:' + hashlib.sha256(category.encode()).hexdigest()[:16]
        categories.setdefault(cid, dict(id=cid, name=category))
        group = entry['group']
        bands.setdefault(group, dict(id=group, category=cid, name=entry['label'], low=None, high=None))
        preferences = order.get(group, [])
        sid = key.split('|', 1)[0]
        assignments[key] = dict(group=group, native_name=entry['native_name'],
            priority=10000-preferences.index(sid) if sid in preferences else 0,
            automatic=True, manual=True)
    def sort_name(entry):
        return [int(x) if x.isdigit() else x.casefold() for x in re.split(r"(\d+)",entry["name"])]
    return dict(schema=1, settings=dict(DEFAULTS), categories=sorted(categories.values(),key=sort_name),
                bands=sorted(bands.values(),key=sort_name), assignments=assignments)


def validate(data):
    def require(ok, message):
        if not ok: raise ValueError(message)
    def string(value, limit=300):
        return isinstance(value, str) and 0 < len(value.strip()) <= limit and len(value)<=limit and not any(ord(c)<32 for c in value)
    def integer(value): return type(value) is int
    require(isinstance(data, dict) and type(data.get('schema')) is int and data.get('schema') == 1 and set(data)=={'schema','settings','categories','bands','assignments'}, 'Invalid configuration schema')
    s=data['settings']; require(isinstance(s,dict) and set(s)<=set(DEFAULTS) and set(DEFAULTS)-{'startup_auto','resume_owner','show_band_limits','compact_ui','collapse_receiver','collapse_live','collapse_details','scroll_panel','remember_ui','owner_timeout','owner_idle_minutes','owner_warning_seconds','owner_countdown'}<=set(s), 'Invalid settings')
    # Accept V5.2 exports and persist the new defaults when explicitly saved.
    s={**DEFAULTS,**s}
    data={**data,'settings':s}
    require(s['mode'] in MODES and integer(s['interval']) and s['interval'] in (5,10,20,30,60), 'Invalid mode or interval')
    require(all(type(s[k]) is bool for k in DEFAULTS if k not in ('mode','interval','owner_idle_minutes','owner_warning_seconds')), 'Invalid setting type')
    require(integer(s['owner_idle_minutes']) and 1 <= s['owner_idle_minutes'] <= 120, 'Invalid ownership timeout (1–120 minutes)')
    require(integer(s['owner_warning_seconds']) and 0 <= s['owner_warning_seconds'] <= s['owner_idle_minutes'] * 60, 'Invalid ownership warning time')
    cats=data['categories']; bands=data['bands']; assignments=data['assignments']
    require(isinstance(cats,list) and len(cats)<=1000 and isinstance(bands,list) and len(bands)<=5000 and isinstance(assignments,dict) and len(assignments)<=10000,'Invalid collection')
    ids=set(); names=set()
    for c in cats:
        require(isinstance(c,dict) and set(c)=={'id','name'} and string(c['id']) and string(c['name']), 'Invalid category')
        require(c['id'] not in ids and c['name'].casefold() not in names,'Duplicate category')
        ids.add(c['id']); names.add(c['name'].casefold())
    groups=set()
    for b in bands:
        require(isinstance(b,dict) and set(b)=={'id','category','name','low','high'} and string(b['id']) and string(b['name']) and isinstance(b['category'],str) and b['category'] in ids,'Invalid band')
        require(b['id'] not in groups,'Duplicate band ID'); groups.add(b['id'])
        low,high=b['low'],b['high']
        require((low is None and high is None) or (integer(low) and integer(high) and 0<=low<high<=10**12),'Band limits must be ordered integer Hz or empty')
    for key,a in assignments.items():
        require(string(key,600) and len(key.split('|'))==2 and all(key.split('|')) and isinstance(a,dict) and set(a)=={'group','native_name','priority','automatic','manual'},'Invalid assignment')
        require(isinstance(a['group'],str) and a['group'] in groups and string(a['native_name'],600) and integer(a['priority']) and -100000<=a['priority']<=100000 and type(a['automatic']) is bool and type(a['manual']) is bool,'Invalid assignment values')
    return data


def load():
    path=data_path()
    try:
        return validate(read(path))
    except FileNotFoundError:
        for name in ('smart_receiver-v54.json', 'smart_receiver-v53.json', 'smart_receiver.json'):
            try:
                return validate(read(path.with_name(name)))
            except FileNotFoundError:
                continue
        return validate(migrate(read(BASE.parent/'htdocs/plugins/receiver/smart_receiver/profiles.json'), read(BASE/'smart_receiver_policy.json')))


def revision(data):
    return hashlib.sha256(json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(',',':')).encode()).hexdigest()


def save(data):
    data=validate(data)
    path=data_path()
    payload=(json.dumps(data, ensure_ascii=False, indent=2)+'\n').encode()
    if len(payload)>MAX_BYTES: raise ValueError('Configuration too large')
    fd,tmp=tempfile.mkstemp(prefix='.smart-receiver-',dir=path.parent)
    try:
        with os.fdopen(fd,'wb') as out:
            out.write(payload); out.flush(); os.fsync(out.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)


def project(data, inventory):
    cats={c['id']:(i,c['name']) for i,c in enumerate(data['categories'])}
    bands={b['id']:(i,b) for i,b in enumerate(data['bands'])}
    mapping={}; priorities={}
    for key,a in data['assignments'].items():
        native=inventory.get(key)
        if not native or native['native_name']!=a['native_name']:
            continue  # explicit reapproval required after renames or deletion
        bi,b=bands[a['group']]; ci,category=cats[b['category']]
        mapping[key]=dict(category=category, group=b['id'],label=b['name'],receiver=native['receiver'],native_name=a['native_name'],
                          category_order=ci,band_order=bi,automatic=a['automatic'],manual=a['manual'],priority=a['priority'],
                          low=b['low'],high=b['high'])
        sid=native['device']; order=priorities.setdefault(b['id'],{})
        order[sid]=max(order.get(sid,-100001),a['priority'])
    policy=dict(schema=1, settings=data['settings'], revision=revision(data), group_priorities={g:sorted(v,key=lambda sid:-v[sid]) for g,v in priorities.items()})
    return mapping,policy


def diagnostics(data, inventory):
    """Advisory checks only. Runtime equivalence remains the authoritative guard."""
    from .guard import equivalent, profile_window
    warnings=[]
    bands={b['id']:b for b in data['bands']}
    groups={}
    for key,assignment in data['assignments'].items():
        native=inventory.get(key)
        if not native or native['native_name']!=assignment['native_name']:
            warnings.append({'type':'stale','profile':assignment['native_name']})
            continue
        window=profile_window(native)
        if window is None:
            warnings.append({'type':'window_unknown','profile':native['native_name']})
            continue
        b=bands[assignment['group']]
        if b['low'] is not None and (window[0]>b['low'] or window[1]<b['high']):
            warnings.append({'type':'band_not_covered','profile':native['native_name'],'band':b['name']})
        if assignment['automatic']:
            groups.setdefault(assignment['group'],[]).append(native)
    comparisons=0
    for group,entries in groups.items():
        # Compare each pair across different hardware. Bound output for huge imports.
        for i,a in enumerate(entries):
            for b in entries[i+1:]:
                comparisons+=1
                if comparisons>100000:return warnings[:500]
                if a['device']!=b['device'] and not equivalent(a,b):
                    warnings.append({'type':'not_equivalent','profile':a['native_name'],'other':b['native_name'],'band':bands[group]['name']})
                if len(warnings)>=500:return warnings[:500]
    return warnings[:500]


def runtime():
    try:
        return project(load(),catalog())
    except (OSError,ValueError,TypeError,KeyError,AttributeError,RuntimeError):
        logger.exception('Smart Receiver configuration unavailable; strict protection retained')
        return {},dict(schema=1,settings={**DEFAULTS,'mode':'protected','force':False})


def options(policy):
    return {**DEFAULTS,**policy.get('settings',{})}


def fresh(mapping):
    """Independent initial groups; never guess equivalence from similar names."""
    return migrate(mapping, {'schema':1,'group_priorities':{}})


def mode(policy):
    settings=options(policy)
    return settings['mode'] if settings['enabled'] else 'classic'
