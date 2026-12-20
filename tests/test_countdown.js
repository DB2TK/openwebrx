/* Exercise the actual plugin's role rendering function with a deterministic clock
   and minimal node doubles. Full Chromium fixtures remain in this package. */
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const path=require('node:path');
const src=fs.readFileSync(path.join(__dirname,'../htdocs/plugins/receiver/smart_receiver/smart_receiver.js'),'utf8');
const roleFn=src.slice(src.indexOf('        function updateRole()'),src.indexOf('        function requestRole()'));
const ctx={
    config:{enabled:true,mode:'smart_owner',owner_timeout:true,owner_countdown:true},
    roleReceived:100,roleDeadline:1200100,now:100,
    sessionRole:{role:'owner',profile:'a|20m',warning_seconds:60},
    activeId:()=> 'a|20m',ws:{readyState:1},compact:{checked:true},
    roleStatus:{textContent:'',hidden:false},roleRow:{hidden:false},
    countdown:{textContent:'',hidden:false,classList:{toggle(){}}},
    t:(_,de)=>de
};
ctx.performance={now:()=>ctx.now};ctx.roleSocket=ctx.ws;
vm.createContext(ctx);
vm.runInContext(roleFn,ctx);
function render(){vm.runInContext('updateRole()',ctx);}
render();assert.equal(ctx.countdown.textContent,'Restzeit: 20:00');assert.equal(ctx.countdown.hidden,false);
ctx.now=1100;render();assert.equal(ctx.countdown.textContent,'Restzeit: 19:59');
ctx.now=1140100;ctx.roleReceived=ctx.now;render();assert.equal(ctx.roleStatus.textContent,'Profilinhaber – läuft gleich ab');assert.equal(ctx.countdown.textContent,'Restzeit: 01:00');
ctx.config.owner_countdown=false;render();assert.equal(ctx.countdown.hidden,true);assert.match(ctx.roleStatus.textContent,/läuft gleich ab/);
ctx.config.owner_countdown=true;ctx.now=1200100;ctx.roleReceived=ctx.now;render();assert.equal(ctx.countdown.hidden,true);assert.match(ctx.roleStatus.textContent,/abgelaufen/);
ctx.sessionRole={role:'member',profile:'a|20m',previous_owner_expired:true};render();assert.match(ctx.roleStatus.textContent,/Mitbenutzer.*abgelaufen/);
ctx.sessionRole={role:'vacant',profile:'a|20m',previous_owner_expired:true};render();assert.match(ctx.roleStatus.textContent,/frei/);
ctx.sessionRole={role:'owner',profile:'a|20m',warning_seconds:60};ctx.roleDeadline=ctx.now+1200000;render();assert.equal(ctx.countdown.textContent,'Restzeit: 20:00');
ctx.now+=20001;render();assert.equal(ctx.countdown.hidden,true);assert.match(ctx.roleStatus.textContent,/unbekannt/);
ctx.roleReceived=ctx.now;ctx.ws.readyState=3;render();assert.equal(ctx.countdown.hidden,true);
ctx.ws={readyState:1};render();assert.equal(ctx.countdown.hidden,true);ctx.roleSocket=ctx.ws;ctx.config.mode='protected';render();assert.equal(ctx.roleRow.hidden,true);
console.log('Countdown JS: 20:00→19:59, warning, hidden timer, expiry, member/vacant, fresh lease, stale data, disconnect, non-owner mode passed.');
