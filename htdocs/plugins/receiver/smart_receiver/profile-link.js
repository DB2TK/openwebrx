/* SPDX-License-Identifier: AGPL-3.0-or-later */
(function(){
  'use strict';
  const match=location.pathname.match(/^(.*\/settings)\/sdr\/([^/]+)\/profile\/([^/]+)$/);
  if(!match)return;
  const root=document.querySelector('.container h1');
  if(!root)return;
  const a=document.createElement('a');
  a.className='btn btn-outline-secondary btn-sm ml-2';
  a.textContent=(navigator.language||'').toLowerCase().startsWith('de')?'Smart-Receiver-Zuordnung':'Smart Receiver assignment';
  const url=new URL(match[1]+'/smartreceiver',location.origin);
  url.searchParams.set('profile',decodeURIComponent(match[2])+'|'+decodeURIComponent(match[3]));
  a.href=url.href;root.append(' ',a);
})();
