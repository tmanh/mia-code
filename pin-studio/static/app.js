const SCHEDULE_ZONE='America/New_York';
let state,site=localStorage.getItem('pin-site')||'KUC',view='queue',filter='all',editing,calendarMonth=currentCalendarMonth(),scheduleMode='calendar',pending=0,bulkImport=null,bulkSelected=new Set(),bulkSite=null;
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(s){$('#toast').textContent=s;$('#toast').style.display='block';clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>$('#toast').style.display='none',5500)}
async function api(path,body){pending++;document.body.classList.add('busy');document.body.setAttribute('aria-busy','true');try{let r=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)}:{});let data=await r.json();if(!r.ok)throw Error(data.error||'Request failed');return data}finally{if(--pending===0){document.body.classList.remove('busy');document.body.setAttribute('aria-busy','false')}}}
async function action(fn){if(action.running)return;action.running=true;try{await fn()}catch(e){toast(e.message);if($('#editor').open)$('#pin-error').textContent=e.message;if(!state)$('#content').innerHTML=empty('Could not open your workspace','Check that the Pin Studio server is running, then try again.','Try again','retry');}finally{action.running=false}}
async function refresh(){state=await api('state');if(!state.sites.some(s=>s.id===site))site=state.sites[0]?.id;$('#site').innerHTML=state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');$('#site').value=site;render()}
function myPins(){return state.pins.filter(p=>p.site_id===site)}
function date(s){return s?new Date(s).toLocaleString(undefined,{timeZone:SCHEDULE_ZONE,timeZoneName:'short',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'No publish time'}
function status(s){return ({draft:'Needs approval',ready:'Ready for CSV',exported:'CSV prepared',uploaded:'Uploaded by you',scheduled:'Scheduled',published:'Published',publishing:'Publishing',uncertain:'Check Pinterest',failed:'Failed',missed:'Missed'})[s]||s}
function card(p){
 const removed=!!p.removed_at;
 return `<article class="card">${removed?'<div class="card-main">':`<div class="card-main" tabindex="0" role="button" data-edit="${p.id}" aria-label="Edit ${esc(p.title)}">`}<div class="cover">${p.image?`<img src="/images/${esc(p.image)}" alt="${esc(p.alt_text)}" loading="lazy">`:`<div class="no-photo">${esc(p.title)}<small>Add an image to bring your idea to life</small></div>`}</div><div class="card-body"><span class="status ${esc(p.status)}">${removed?'Removed':status(p.status)}</span><h3>${esc(p.title)}</h3><div class="meta">${esc(removed?'Removed '+date(p.removed_at):date(p.scheduled_at))}</div></div></div><div class="card-actions">${removed?`<button type="button" data-restore="${p.id}">Restore</button>`:`<button type="button" class="remove-pin" data-remove="${p.id}" aria-label="Remove ${esc(p.title)}" ${p.status==='publishing'?'disabled':''}>Remove</button>`}</div></article>`;
}
function empty(title,body,button,act){return `<div class="empty"><div class="symbol">✳</div><h2>${title}</h2><p>${body}</p>${button?`<button class="primary" data-act="${act}">${button}</button>`:''}</div>`}
function render(){const pins=myPins(),articles=state.articles.filter(a=>a.site_id===site);$('#nav-count').textContent=pins.length||'';$('#connection').textContent='CSV bulk publishing';document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===view));$('#heading').textContent=({queue:'Pin library',articles:'Your articles',calendar:'Publishing schedule',bulk:'Pinterest bulk upload',seasons:'Seasons & date ranges',settings:'Connections'})[view];$('#subtitle').textContent=({queue:'Create something worth saving.',articles:'Your best stories deserve a second life.',calendar:'A little planning. A steady presence.',bulk:'Prepare a batch here. Upload one CSV to Pinterest.',seasons:'Publish seasonal articles only within their allowed dates.',settings:'Your websites, your accounts, your workspace.'})[view];$('#toolbar').style.display=view==='queue'?'flex':'none';$('#stats').style.display=view==='queue'?'grid':'none';$('#stats').innerHTML=[['Total pins',pins.length],['Needs approval',pins.filter(p=>p.status==='draft').length],['Ready for CSV',pins.filter(p=>p.status==='ready').length],['Exported / uploaded',pins.filter(p=>['exported','uploaded'].includes(p.status)).length]].map(([label,n])=>`<div class="stat"><span>${label}</span><strong>${n}</strong></div>`).join('');
renderBanner(pins,articles);document.querySelectorAll('[data-filter]').forEach(b=>b.classList.toggle('selected',b.dataset.filter===filter));$('#search').placeholder=view==='articles'?'Search articles…':'Search pins…';$('#search').setAttribute('aria-label',view==='articles'?'Search articles':'Search pins');if(view==='articles'){$('#toolbar').style.display='flex';$('.tabs').style.display='none'}else{$('.tabs').style.display='flex'}
$('#article-filter').hidden=view!=='articles';if(view==='bulk')renderBulk();if(view==='seasons')renderSeasons();
if(view==='queue'){let search=$('#search').value.toLowerCase();const source=filter==='removed'?(state.removed_pins||[]).filter(p=>p.site_id===site):pins;let shown=source.filter(p=>(filter==='removed'||filter==='all'||p.status===filter||(filter==='attention'&&['missed','failed','uncertain'].includes(p.status)))&&(p.title+' '+p.description).toLowerCase().includes(search));$('#content').innerHTML=shown.length?`<div class="grid">${shown.map(card).join('')}</div>`:filter==='removed'?empty('Nothing in Removed','Removed Pins appear here and can be restored.'):empty(pins.length?'No pins in this view':'Good stories start here',pins.length?'Try a different filter or search.':'Import an article, create a design, and build your next Pinterest moment. Everything stays saved on your Mac.','Import articles','import')}
if(view==='articles')renderArticles(articles);
if(view==='calendar')renderSchedule(pins);
if(view==='settings')renderConnections();
}
function openImport(){if(bulkImport)return;document.querySelectorAll('dialog[open]').forEach(d=>d.close());$('#import-dialog').showModal()}
function chooseArticle(){if(!state)return;if(!state.articles.some(a=>a.site_id===site&&!a.blacklisted)){if(state.articles.some(a=>a.site_id===site))return toast('All articles are blacklisted. Review their rules in Articles.');return openImport();};$('#article-search').value='';renderArticleChoices();$('#create-dialog').showModal()}
async function create(id){let p=await api('create',{article:id});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await refresh();await edit(p.id)}
async function loadBoards(){$('#boards').innerHTML='';if(!state.connected[site])return;try{const bs=await api('boards?site='+encodeURIComponent(site));$('#boards').innerHTML=bs.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('')}catch(e){toast(e.message)}}
async function edit(id){editing=state.pins.find(p=>p.id===id);$('#pin-id').value=id;for(let k of ['title','description','link','alt_text','board_id'])$('#'+k).value=editing[k];$('#scheduled_at').value=editing.scheduled_at?newYorkLocal(editing.scheduled_at):'';$('#timezone').textContent='New York time (America/New_York) · EST/EDT changes automatically. Repeated fall-back times use the first occurrence.';$('#pin-error').textContent=editing.error;preview();let immutable=['published','publishing','exported','uploaded'].includes(editing.status);$('#pin-form').querySelectorAll('input,textarea,select,button').forEach(el=>{if(!el.hasAttribute('data-close'))el.disabled=immutable});$('#editor-status').innerHTML=`<span class="status ${esc(editing.status)}">${esc(status(editing.status))}</span>`;$('#return-draft').hidden=!['scheduled','ready'].includes(editing.status);$('#approve').hidden=immutable;$('#save-draft').hidden=immutable;setupCsvEditor(immutable);updateEditor();$('#editor').showModal();if(editing.workflow!=='csv')await loadBoards()}
function preview(){$('#preview').innerHTML=editing.image?`<img src="/images/${esc(editing.image)}" alt="${esc($('#alt_text').value||editing.alt_text)}">`:'Upload a design or generate<br>a template from the article photo.'}
async function save(){if(!$('#pin-form').reportValidity())throw Error('Check the highlighted fields before saving.');let payload={id:editing.id};for(let k of ['title','description','link','alt_text','board_id','board_name','keywords'])payload[k]=$('#'+k).value;payload.schedule_timezone=SCHEDULE_ZONE;payload.scheduled_local=$('#scheduled_at').value;editing=await api('save',payload);return editing}
document.addEventListener('click',e=>{let b=e.target.closest('button,[data-edit]');if(!b)return;if(!state&&b.dataset.act!=='retry')return;if(b.dataset.view){view=b.dataset.view;$('#search').value='';render()}if(b.dataset.month){calendarMonth.setMonth(calendarMonth.getMonth()+Number(b.dataset.month));render()}if(b.dataset.scheduleMode){scheduleMode=b.dataset.scheduleMode;render()}if(b.id==='calendar-today'){calendarMonth=currentCalendarMonth();render()}if(b.dataset.act==='create')chooseArticle();if(b.dataset.filter){filter=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.classList.toggle('selected',x===b));render()}if(b.hasAttribute('data-close')){e.preventDefault();if(bulkImport&&b.closest('dialog').id==='import-dialog'){stopBulkImport();return;}b.closest('dialog').close()}if(b.dataset.act==='retry')action(refresh);if(b.dataset.act==='import')openImport();if(b.dataset.create)action(()=>create(b.dataset.create));if(b.dataset.edit)action(()=>edit(b.dataset.edit));if(b.id==='toggle-publishing')action(async()=>{await api('publishing',{enabled:!state.publishing});await refresh()})});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-edit]')){e.preventDefault();action(()=>edit(e.target.dataset.edit))}});
$('#site').onchange=()=>{if(bulkImport){$('#site').value=bulkImport.site;return;}site=$('#site').value;bulkSelected.clear();localStorage.setItem('pin-site',site);render()};$('#search').oninput=render;$('#new-pin').onclick=()=>state&&chooseArticle();$('#import-from-create').onclick=openImport;
$('#import-form').onsubmit=e=>{e.preventDefault();action(async()=>{await api('import',{site,url:$('#article-url').value});$('#import-dialog').close();view='articles';await refresh();toast('Article imported')})};$('#import-wp').onclick=()=>action(async()=>{let button=$('#import-wp');button.disabled=true;try{let a=await api('import-wp',{site,page:$('#wp-page').value});$('#wp-page').value=+$('#wp-page').value+1;await refresh();toast(a.length+' articles imported');$('#import-dialog').close();view='articles';render()}finally{button.disabled=false}});
$('#pin-form').onsubmit=e=>{e.preventDefault();action(async()=>{await save();$('#editor').close();await refresh();toast('Draft saved')})};$('#approve').onclick=()=>action(async()=>{await save();await api('approve',{id:editing.id});$('#editor').close();await refresh();toast(editing.workflow==='csv'?'Pin approved. Open Bulk upload to export it.':'Pin approved and scheduled')});
$('#upload').onchange=()=>action(async()=>{let file=$('#upload').files[0];if(!file)return;if(file.size>15000000)throw Error('Choose an image under 15 MB');await save();const data=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file)});editing=await api('image',{id:editing.id,data});preview();$('#media_url').value=editing.media_url||'';updateEditor();await refresh();$('#upload').value='';toast('Image replaced')});
$('#generate').onclick=()=>action(async()=>{await save();editing=await api('template',{id:editing.id,style:$('#template-style').value});preview();$('#media_url').value=editing.media_url||'';updateEditor();await refresh();toast('Template created')});
document.addEventListener('submit',e=>{if(e.target.id==='connect-form'){e.preventDefault();action(async()=>{await api('connect',{site,token:$('#access-token').value});$('#access-token').value='';await refresh();toast('Pinterest connected')})}if(e.target.id==='site-form'){e.preventDefault();action(async()=>{let s=await api('site',{name:$('#site-name').value,url:$('#site-url').value});site=s.id;localStorage.setItem('pin-site',site);await refresh();toast(s.existing?'Website already added — selected '+s.name:'Website added')})}});
$('#article-search').oninput=renderArticleChoices;$('#pin-form').addEventListener('input',updateEditor);$('#return-draft').onclick=()=>action(async()=>{await api('draft',{id:editing.id});$('#editor').close();await refresh();toast('Pin returned to draft')});
action(refresh);setInterval(()=>{if(!document.querySelector('dialog[open]')&&!document.activeElement?.matches('input,textarea,select'))action(refresh)},30000);

function safeImage(url){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)?u.href:''}catch{return ''}}
function renderBanner(pins,articles){
 const attention=pins.filter(p=>['failed','missed','uncertain'].includes(p.status)).length;
 $('#workspace-banner').innerHTML=view!=='queue'?'':attention?`<div class="workspace-banner warning"><div><strong>${attention} ${attention===1?'pin needs':'pins need'} your attention</strong><p>Review missed times or publishing errors before scheduling again.</p></div><button data-filter="attention">Review pins →</button></div>`:!pins.length?`<div class="workspace-banner"><div><span class="eyebrow">YOUR FIRST PIN</span><strong>From a great story to a saved idea.</strong><p>Import an article, add a design, then review and schedule your pin.</p></div><button data-act="${articles.length?'create':'import'}">${articles.length?'Create your first pin':'Import your first article'} →</button></div>`:'';
}
function renderArticleChoices(){const query=$('#article-search').value.toLowerCase();const articles=state.articles.filter(a=>a.site_id===site&&!a.blacklisted&&a.title.toLowerCase().includes(query));$('#article-choices').innerHTML=articles.length?articles.map(a=>`<div class="article"><h3>${esc(a.title)}</h3><button data-create="${a.id}">Choose</button></div>`).join(''):'<p class="hint">No matching articles.</p>'}
function updateEditor(){
 const csv=editing?.workflow==='csv';
 for(const [key,max] of [['title',100],['description',csv?500:800],['alt_text',500]])$('#'+key+'-count').textContent=$('#'+key).value.length+' / '+max;
 const checks=[['Image',!!editing?.image],['Title',!!$('#title').value.trim()],['Board',!!$(csv?'#board_name':'#board_id').value.trim()],['Future time',newYorkInstant($('#scheduled_at').value,editing?.scheduled_at)>new Date()]];
 if(csv)checks.splice(1,0,['Hosted image',!!editing?.media_url]);
 $('#readiness').innerHTML=checks.map(([label,ready])=>`<span class="${ready?'ready':''}">${ready?'✓':'○'} ${label}</span>`).join('');
 if(editing?.image)$('#preview img')?.setAttribute('alt',$('#alt_text').value);
 updateImageHosting();
}

function updateImageHosting(){
 if(!editing)return;
 const locked=['published','publishing','exported','uploaded'].includes(editing.status);
 const hosted=!!editing.media_url,connected=!!state.wp_connected?.[editing.site_id];
 const owned=hosted&&editing.wp_upload_owned;
 $('#upload').disabled=locked||owned;$('#generate').disabled=locked||owned;
 $('#use-media').disabled=locked||owned;
 $('#image-replace-hint').textContent=owned?'Remove the public upload before replacing this design. Your local artwork will stay saved.':'';
 $('#image-hosting-status').textContent=hosted?'Uploaded · public image ready':editing.image?'Local only · not uploaded':'No image yet';
 $('#image-hosting-status').className='hosting-status'+(hosted?' hosted':'');
 $('#wp-connection-status').textContent=connected?(state.wp_remembered?.[editing.site_id]?'WordPress connected · remembered in Keychain':'WordPress connected for this session'):'Connect WordPress once to upload from here.';
 $('#wp-connect-editor').hidden=connected;$('#wp-connect-editor').disabled=locked;
 $('#wp-upload').textContent=hosted?'Image already uploaded':'Upload image to WordPress';
 $('#wp-upload').disabled=locked||hosted||!editing.image;
 $('#wp-remove-image').hidden=!hosted||!editing.wp_upload_owned;
 $('#wp-remove-image').disabled=locked;
 $('#download-design').hidden=!editing.image_webp;
 $('#download-design').href='/images/'+encodeURIComponent(editing.image_webp||'');
 $('#download-design').download='pin-studio-design.webp';
}

let wordpressConnectionSite,wordpressAuthorization,wordpressAuthTimer;
function clearWordpressAuthorization(cancel=false){
 clearTimeout(wordpressAuthTimer);
 const previous=wordpressAuthorization;wordpressAuthorization=null;
 if(cancel&&previous)api('wp-auth-cancel',{state:previous.state}).catch(()=>{});
 $('#wp-setup-link').disabled=false;$('#wp-auth-continue').hidden=true;
}
async function pollWordpressAuthorization(token){
 if(wordpressAuthorization?.state!==token)return;
 try{
  const result=await api('wp-auth-status?state='+encodeURIComponent(token));
  if(wordpressAuthorization?.state!==token)return;
  if(result.status==='connected'){
   clearWordpressAuthorization();$('#wp-connect-dialog').close();await refresh();updateImageHosting();
   toast(result.warning||'WordPress connected. Images stay local until you click Upload image to WordPress.');return;
  }
  if(['failed','cancelled','expired'].includes(result.status)){
   clearWordpressAuthorization();$('#wp-auth-status').textContent='';
   $('#wp-connect-error').textContent=result.error||(result.status==='cancelled'?'Connection cancelled. Click Connect with WordPress to try again.':'Connection setup expired. Please try again.');return;
  }
  $('#wp-auth-status').textContent=result.status==='connecting'?'WordPress approved. Checking the connection…':'Waiting for you to approve Pin Studio in WordPress…';
 }catch(error){$('#wp-auth-status').textContent='Waiting for the local app connection. Retrying…';}
 wordpressAuthTimer=setTimeout(()=>pollWordpressAuthorization(token),1500);
}
function openWordpressConnect(siteId=site){
 clearWordpressAuthorization(true);
 const website=state.sites.find(s=>s.id===siteId);wordpressConnectionSite=siteId;
 $('#wp-connect-site').textContent=website.name;
 $('#wp-profile-link').href=website.url.replace(/\/$/,'')+'/wp-admin/profile.php#application-passwords-section';
 $('#wp-connect-error').textContent=state.wp_connection_errors?.[siteId]||'';
 $('#wp-auth-status').textContent='';$('#wp-manual-connection').open=false;
 $('#wp-user').value='';$('#wp-password').value='';
 $('#wp-remember-label').hidden=!state.wp_keychain_available;
 $('#wp-remember').checked=!!state.wp_keychain_available;
 $('#wp-connect-dialog').showModal();
}
$('#wp-setup-link').onclick=()=>{
 if(action.running||wordpressAuthorization)return;
 const popup=window.open('about:blank','pin-studio-wordpress','popup,width=760,height=850');
 if(popup)popup.opener=null;
 action(async()=>{
  $('#wp-connect-error').textContent='';$('#wp-setup-link').disabled=true;
  try{
   const flow=await api('wp-auth-start',{site:wordpressConnectionSite,remember:$('#wp-remember').checked});
   wordpressAuthorization=flow;
   $('#wp-auth-continue').href=flow.authorization_url;
   if(popup)popup.location.href=flow.authorization_url;else $('#wp-auth-continue').hidden=false;
   await pollWordpressAuthorization(flow.state);
  }catch(error){if(popup)popup.close();clearWordpressAuthorization();$('#wp-connect-error').textContent=error.message;}
 });
};
function newYorkParts(value){
 return Object.fromEntries(new Intl.DateTimeFormat('en-US',{timeZone:SCHEDULE_ZONE,year:'numeric',month:'2-digit',day:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit',hourCycle:'h23'}).formatToParts(new Date(value)).filter(p=>p.type!=='literal').map(p=>[p.type,p.value]));
}
function newYorkLocal(value){const p=newYorkParts(value);return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;}
function localDay(value){return newYorkLocal(value).slice(0,10);}
function calendarKey(day){return `${day.getFullYear()}-${String(day.getMonth()+1).padStart(2,'0')}-${String(day.getDate()).padStart(2,'0')}`;}
function currentCalendarMonth(){const p=newYorkParts(new Date());return new Date(Number(p.year),Number(p.month)-1,1);}
function newYorkInstant(value,previous){
 if(!value)return null;
 if(previous&&newYorkLocal(previous)===value)return new Date(previous);
 const wall=Date.parse(value+'Z');if(!Number.isFinite(wall))return null;
 const offsets=new Set([-36,0,36].map(hours=>{const instant=wall+hours*3600000,p=newYorkParts(instant);return Date.UTC(+p.year,+p.month-1,+p.day,+p.hour,+p.minute,+p.second)-instant;}));
 const matches=[...offsets].map(offset=>new Date(wall-offset)).filter(d=>newYorkLocal(d)===value).sort((a,b)=>a-b);
 return matches[0]||null;
}
function renderSchedule(pins){
 const scheduled=pins.filter(p=>p.scheduled_at).sort((a,b)=>new Date(a.scheduled_at)-new Date(b.scheduled_at));
 const timezone='New York · America/New_York (EST/EDT)';
 const apiPins=pins.some(p=>p.workflow!=='csv'&&p.status==='scheduled');
 let content=`<div class="publishing-panel"><div><strong>CSV schedules publish on Pinterest</strong><p>Approve Pins, export a CSV, then upload it to Pinterest. This calendar shows your planned dates; it does not confirm Pinterest has accepted a batch.</p></div><button data-view="bulk">Open Bulk upload</button></div>`;
 if(apiPins||state.publishing)content+=`<div class="panel"><h2>Legacy API publishing is ${state.publishing?'enabled':'paused'}</h2><p>Only direct-API Pins need this app running and your Mac awake. CSV Pins are not sent by this switch.</p><button id="toggle-publishing">${state.publishing?'Pause API publishing':'Enable API publishing'}</button></div>`;
 content+=`<div class="section-bar"><div><h2 class="month-title">${calendarMonth.toLocaleDateString(undefined,{month:'long',year:'numeric'})}</h2><small class="hint">Times shown in ${esc(timezone)}</small></div><div class="calendar-controls"><button data-month="-1" aria-label="Previous month">‹</button><button id="calendar-today">Today</button><button data-month="1" aria-label="Next month">›</button><button data-schedule-mode="${scheduleMode==='calendar'?'list':'calendar'}">${scheduleMode==='calendar'?'List view':'Calendar view'}</button></div></div>`;
 if(scheduleMode==='list')content+=scheduled.length?scheduled.map(p=>`<div class="article"><div><span class="status ${esc(p.status)}">${status(p.status)}</span><h3>${esc(p.title)}</h3><p>${esc(date(p.scheduled_at))}</p>${p.error?`<p class="error">${esc(p.error)}</p>`:''}</div><button data-edit="${p.id}">Review</button></div>`).join(''):empty('Your schedule is clear','Choose a board and future time, then approve a Pin for CSV.');
 else{
 const first=new Date(calendarMonth);first.setDate(1-((first.getDay()+6)%7));const today=localDay(new Date());
 let cells='';for(let i=0;i<42;i++){const day=new Date(first);day.setDate(first.getDate()+i);const key=calendarKey(day),items=scheduled.filter(p=>localDay(p.scheduled_at)===key);cells+=`<div class="calendar-day ${day.getMonth()!==calendarMonth.getMonth()?'outside':''} ${key===today?'today':''}"><time datetime="${key}">${day.getDate()}</time>${items.map(p=>`<button class="calendar-pin ${esc(p.status)}" data-edit="${p.id}" title="${esc(p.title)}"><span>${new Date(p.scheduled_at).toLocaleTimeString(undefined,{timeZone:SCHEDULE_ZONE,timeZoneName:'short',hour:'2-digit',minute:'2-digit'})} · ${esc(status(p.status))}</span>${esc(p.title)}</button>`).join('')}</div>`}
 content+=`<div class="calendar-scroll"><div class="calendar-grid">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>`<div class="weekday">${d}</div>`).join('')}${cells}</div></div><p class="hint">Drafts with dates also appear here. Only exported batches that you upload to Pinterest can become scheduled CSV Pins.</p>`;
 }
 $('#content').innerHTML=content;
}
function stopBulkImport(){
 if(!bulkImport)return;
 bulkImport.stopped=true;
 $('#stop-import').disabled=true;
 $('#stop-import').textContent='Stopping after this page…';
}
function importControls(disabled){
 $('#site').disabled=disabled;
 $('#import-dialog').querySelectorAll('input,#import-all,#import-wp,#import-form button').forEach(el=>el.disabled=disabled);
}
async function importAllArticles(){
 if(bulkImport)return;
 const job={site,stopped:false};bulkImport=job;
 let count=0,page=1,complete=false,failure=null;
 const seen=new Set();
 importControls(true);
 $('#bulk-progress').hidden=false;
 $('#import-result').textContent='';
 $('#import-progress').removeAttribute('value');
 $('#stop-import').disabled=false;
 $('#stop-import').textContent='Stop after this page';
 $('#import-status').textContent='Connecting to your website… Keep this tab open while importing.';
 try{
  while(!job.stopped){
   const batch=await api('import-wp-page',{site:job.site,page});
   const fingerprint=batch.articles.map(a=>a.id).join(',');
   if(fingerprint&&seen.has(fingerprint))throw Error('The website returned the same page again.');
   if(fingerprint)seen.add(fingerprint);
   count+=batch.articles.length;
   if(batch.total_articles>0){$('#import-progress').max=Math.max(batch.total_articles,count);$('#import-progress').value=count;}
   $('#import-status').textContent=`${count}${batch.total_articles!==null?' of '+batch.total_articles:''} articles imported or refreshed · page ${page}${batch.total_pages?' of '+batch.total_pages:''}. Keep this tab open.`;
   if(batch.done){complete=true;break;}
   page++;
  }
 }catch(error){failure=error;}
 finally{
  bulkImport=null;
  importControls(false);
  $('#stop-import').hidden=true;
  $('#bulk-progress').hidden=true;
  const message=failure?`Import stopped: ${failure.message} ${count} articles were imported or refreshed. Your saved articles are kept; click Import all to retry.`:complete?`All done! ${count} articles imported or refreshed.`:`Import stopped. ${count} articles imported or refreshed and kept. Click Import all to run again without duplicates.`;
  $('#import-result').textContent=message;
  $('#import-result').className=failure?'error':'hint';
  view='articles';$('#search').value='';
  try{await refresh();}catch(error){toast('Articles were saved. Refresh the browser to reload your library.');}
  if(complete)toast('All '+count+' articles imported or refreshed');
 }
}
$('#import-all').onclick=()=>action(async()=>{$('#stop-import').hidden=false;await importAllArticles()});
$('#stop-import').onclick=stopBulkImport;
$('#import-dialog').addEventListener('cancel',e=>{if(bulkImport){e.preventDefault();stopBulkImport();}});
window.addEventListener('beforeunload',e=>{if(bulkImport){e.preventDefault();e.returnValue='';}});

function seasonRange(season){
 const format=value=>new Date(value+'T12:00:00').toLocaleDateString(undefined,{month:'short',day:'numeric',...(season.annual?{}:{year:'numeric'})});
 return `${format(season.start_date)} – ${format(season.end_date)}${season.annual?' · every year':''}`;
}
function articleBadges(article){
 if(article.blacklisted)return '<span class="rule-badge blacklisted">Blacklisted</span>';
 const tags=(state.seasons||[]).filter(s=>(article.season_ids||[]).includes(s.id));
 return tags.length?tags.map(s=>`<span class="rule-badge" title="${esc(seasonRange(s))}">${esc(s.name)}</span>`).join(' '):'<span class="rule-badge evergreen">Year-round</span>';
}
function renderArticles(articles){
 const query=$('#search').value.toLowerCase(),filter=$('#article-filter').value;
 const shown=articles.filter(a=>(a.title+' '+a.description).toLowerCase().includes(query)&&(filter==='all'||filter==='blacklisted'&&a.blacklisted||filter==='allowed'&&!a.blacklisted||filter==='seasonal'&&a.season_ids?.length>0));
 $('#content').innerHTML=`<div class="section-bar"><span>${shown.length} articles · ${(articles.filter(a=>a.blacklisted)).length} blacklisted</span><button class="primary" data-act="import">＋ Import articles</button></div>`+(shown.length?`<div class="article-grid">${shown.map(a=>`<article class="article article-tile">${a.image_url?`<img class="article-photo" src="${esc(safeImage(a.image_url))}" alt="" loading="lazy">`:'<div class="article-placeholder">▤</div>'}<div class="article-copy"><div class="rule-badges">${articleBadges(a)}</div><h3>${esc(a.title)}</h3><p>${esc(a.description.slice(0,160))}</p><div class="article-actions"><button data-rules="${a.id}">Season / blacklist</button><button data-create="${a.id}" ${a.blacklisted?'disabled':''}>Create pin</button></div><a class="hint" href="${esc(a.url)}" target="_blank" rel="noreferrer">Read article ↗</a></div></article>`).join('')}</div>`:empty('No matching articles','Import articles or choose another filter.'));
}
function openArticleRules(id){
 const article=state.articles.find(a=>a.id===id);
 $('#rules-article-id').value=id;$('#rules-article-title').textContent=article.title;
 $('#article-blacklisted').checked=article.blacklisted;
 const seasons=(state.seasons||[]).filter(s=>s.site_id===article.site_id);
 $('#article-season-choices').innerHTML=seasons.length?seasons.map(s=>`<label class="check-label"><input type="checkbox" name="season" value="${s.id}" ${(article.season_ids||[]).includes(s.id)?'checked':''}><span>${esc(s.name)}<small class="hint">${esc(seasonRange(s))}</small></span></label>`).join(''):'<p class="hint">Create a date range in Seasons first, then assign it here.</p>';
 $('#article-rules').showModal();
}
function renderSeasons(){
 const seasons=(state.seasons||[]).filter(s=>s.site_id===site);
 $('#content').innerHTML=`<div class="workspace-banner"><div><strong>Exact dates, checked before export.</strong><p>Assign these tags to articles. Dates include both the start and end day, in New York time (EST/EDT). No tag means year-round.</p></div></div><div class="season-layout"><div class="panel"><h2 id="season-form-heading">Create a season tag</h2><form id="season-form"><input type="hidden" id="season-id"><label>Season name<input id="season-name" maxlength="80" required placeholder="Christmas recipes"></label><div class="inline"><label>Start date<input type="date" id="season-start" required></label><label>End date<input type="date" id="season-end" required></label></div><label class="check-label"><input type="checkbox" id="season-annual" checked>Repeat this date range every year</label><p class="hint">For yearly tags, only month and day are used. A range such as November 15 to January 5 crosses New Year. Turn repeating off for a specific year’s event.</p><button class="primary" type="submit">Save season</button><button type="button" data-reset-season>Clear</button></form></div><div>${seasons.length?seasons.map(s=>`<div class="panel"><h2>${esc(s.name)}</h2><p>${esc(seasonRange(s))}</p><p class="hint">Assigned to ${state.articles.filter(a=>(a.season_ids||[]).includes(s.id)).length} articles</p><button data-season-edit="${s.id}">Edit range</button></div>`).join(''):empty('Create your first season','For example: Christmas recipes, November 15 through December 25, repeating yearly.')}</div></div><p class="hint">Changing a season removes approval from Pins that no longer fit. Already uploaded CSVs must be corrected in Pinterest; the app cannot recall them.</p>`;
}
function editSeason(id){
 const s=state.seasons.find(x=>x.id===id);
 $('#season-id').value=s.id;$('#season-name').value=s.name;$('#season-start').value=s.start_date;$('#season-end').value=s.end_date;$('#season-annual').checked=!!s.annual;
 $('#season-form-heading').textContent='Edit season tag';$('#season-name').focus();
}
function setupCsvEditor(immutable){
 const csv=editing.workflow==='csv';
 $('#convert-csv').hidden=csv||immutable;
 for(const field of ['board_name','keywords','media_url'])$('#'+field).value=editing[field]||'';
 $('#csv-image-tools').hidden=!csv;$('#board-name-field').hidden=!csv;$('#keywords-field').hidden=!csv;$('#board-id-field').hidden=csv;
 $('#description').maxLength=csv?500:800;
 $('#approve').textContent=csv?'Approve for CSV':'Approve & schedule';
 const article=state.articles.find(a=>a.id===editing.article_id);
 $('#editor-rule-notice').innerHTML=(article?articleBadges(article):'')+`<p>${csv?'CSV uses the board name and a public image URL. Alt text stays in your local library; Pinterest’s CSV does not include it.':'This is an existing direct-API Pin.'}</p>`;
 if(immutable)$('#editor-rule-notice').innerHTML+='<p>This Pin is locked. Discard its unuploaded batch before editing. Uploaded Pins must be changed in Pinterest.</p>';
 if(editing.rule_error)$('#pin-error').textContent=editing.rule_error;
}
function renderConnections(){
 const website=state.sites.find(s=>s.id===site);
 $('#content').innerHTML=`<div class="panel"><h2>CSV publishing needs no Pinterest token</h2><p>Prepare your Pins, approve them, then open Bulk upload. Download a CSV and upload it in Pinterest → Settings → Import content.</p><p>Images must be public. Use an existing image URL in the editor, or connect WordPress below to upload finished designs.</p></div><div class="panel"><h2>WordPress image hosting</h2><p>Draft artwork stays on your Mac. Images upload only when you click Upload image to WordPress in the Pin editor.</p><p>${state.wp_connected?.[site]?(state.wp_remembered?.[site]?'Connected · remembered securely in macOS Keychain.':'Connected for this session.'):'Connect this website once to upload designs when you choose.'}</p>${state.wp_connection_errors?.[site]?`<p class="error">${esc(state.wp_connection_errors[site])}</p>`:''}${state.wp_connected?.[site]?'<button type="button" id="wp-disconnect">Disconnect & forget connection</button>':'<button type="button" class="primary" data-wp-connect="true">Connect WordPress</button>'}</div><div class="panel"><h2>Add another website</h2><p>Keep Up Cooking and Mia Wanders are already included in the Website menu.</p><form id="site-form"><label>Website name<input id="site-name" required></label><label>Website URL<input id="site-url" type="url" required placeholder="https://your-blog.com"></label><button>Add website</button></form></div><details class="panel"><summary>Advanced: existing direct Pinterest API connection</summary><p>This is for the earlier API workflow, separate from CSV exports. A working publishing token and Pinterest app approval are required.</p><form id="connect-form"><label>Access token<input id="access-token" type="password" autocomplete="off" required></label><button>Connect & load boards</button></form></details><div class="panel"><h2>Back up your library</h2><p>This backup contains all local Pin records. To upload to Pinterest, use a prepared batch from Bulk upload instead.</p><a href="/api/export" download="pins-backup.csv">Download library backup</a></div>`;
}
function renderBulk(){
 if(bulkSite!==site){bulkSelected.clear();bulkSite=site;}
 const pins=myPins().filter(p=>p.workflow==='csv'&&['draft','ready'].includes(p.status)).sort((a,b)=>(a.scheduled_at||'').localeCompare(b.scheduled_at||''));
 const eligible=new Set(pins.filter(p=>p.status==='ready'&&!p.csv_error&&!p.rule_error).map(p=>p.id));
 bulkSelected=new Set([...bulkSelected].filter(id=>eligible.has(id)));
 const batches=(state.batches||[]).filter(b=>b.site_id===site);
 $('#content').innerHTML=`<div class="workspace-banner"><div><strong>One CSV. Up to 200 Pins.</strong><p>Approve each Pin first. CSV publish times stay in New York time, exactly as entered: 14:45 exports as 14:45. The blacklist and exact season ranges are checked again when the batch is created.</p></div></div><div class="panel bulk-instructions"><h2>Upload in three steps</h2><ol><li>Select approved Pins and create a batch below.</li><li>Download its CSV and upload it before the first scheduled time in <strong>Pinterest → Settings → Import content → Upload .csv</strong>.</li><li>After Pinterest accepts it, mark that batch as uploaded here.</li></ol><p class="hint">Exporting does not send anything to Pinterest. Keep image URLs accessible through the last scheduled date. Uploaded schedules run on Pinterest even when this Mac is off.</p></div><div class="section-bar"><div><strong id="bulk-count">${bulkSelected.size} / 200 selected</strong><small class="hint">${eligible.size} approved and eligible</small></div><div class="calendar-controls"><button data-select-ready>Select ready (up to 200)</button><button data-clear-selection>Clear</button><button class="primary" id="make-batch" ${bulkSelected.size?'':'disabled'}>Create CSV batch</button></div></div>${pins.length?`<div class="bulk-table-wrap"><table class="bulk-table"><thead><tr><th scope="col">Select</th><th scope="col">Pin</th><th scope="col">Board</th><th scope="col">Publish time (New York)</th><th scope="col">Readiness</th></tr></thead><tbody>${pins.map(p=>{const error=p.rule_error||p.csv_error;return `<tr><td><input type="checkbox" data-pin-check="${p.id}" aria-label="Select ${esc(p.title)}" ${bulkSelected.has(p.id)?'checked':''} ${eligible.has(p.id)?'':'disabled'}></td><td><button class="text-button" data-edit="${p.id}">${esc(p.title)}</button></td><td>${esc(p.board_name||'Not set')}</td><td>${esc(date(p.scheduled_at))}</td><td>${error?`<span class="error">${esc(error)}</span>`:`<span class="status ${esc(p.status)}">${status(p.status)}</span>`}</td></tr>`;}).join('')}</tbody></table></div>`:empty('No Pins waiting for export','Create a Pin from an article, add its public image, choose a board and time, then approve it.')}<h2 class="batch-heading">Your CSV batches</h2><p class="hint">“Uploaded” is your own confirmation, not a status received from Pinterest. Don’t upload the same batch twice.</p>${batches.length?batches.map(b=>`<div class="batch-row"><div><strong>${b.count} Pins · ${esc(date(b.created_at))}</strong><p class="hint">${b.status==='uploaded'?'Marked uploaded by you':b.status==='void'?'Discarded — do not upload the old file':'Prepared — upload to Pinterest next'}</p><small class="hint">Batch ${esc(b.id.slice(0,12))}</small>${b.status!=='void'&&b.blocked_reason?`<p class="error">${esc(b.blocked_reason)}</p>`:''}</div><div class="batch-actions">${b.status!=='void'&&!b.blocked_reason?`<a class="button-link" href="/api/batch-csv?id=${b.id}" download>Download CSV</a>`:''}${b.status==='prepared'?`<button data-batch-uploaded="${b.id}">I uploaded this</button><button data-batch-void="${b.id}">Discard (not uploaded)</button>`:''}</div></div>`).join(''):''}`;
}
function updateBulkCount(){
 $('#bulk-count').textContent=bulkSelected.size+' / 200 selected';$('#make-batch').disabled=!bulkSelected.size;
}
async function hostImage(path,payload){
 await save();editing=await api(path,{id:editing.id,...payload});
 $('#media_url').value=editing.media_url;preview();await refresh();editing=state.pins.find(p=>p.id===editing.id);updateEditor();
 toast(path==='wp-remove-image'?'Public upload removed. The design is still saved locally.':'Image ready at a public URL. Review and approve the Pin.');
}
$('#article-filter').onchange=render;
$('#article-rules-form').onsubmit=e=>{e.preventDefault();action(async()=>{
 const ids=[...$('#article-season-choices').querySelectorAll('input:checked')].map(el=>el.value);
 await api('article-policy',{id:$('#rules-article-id').value,blacklisted:$('#article-blacklisted').checked,season_ids:ids});
 $('#article-rules').close();await refresh();toast('Article rules saved. Existing uploaded Pins must be managed in Pinterest.');
});};
$('#wp-upload').onclick=()=>action(async()=>{
 if(editing.media_url)return toast('This image is already uploaded.');
 if(!state.wp_connected?.[editing.site_id])return openWordpressConnect(editing.site_id);
 try{await hostImage('wp-upload',{});}catch(error){await refresh();updateImageHosting();throw error;}
});
$('#wp-connect-editor').onclick=()=>openWordpressConnect(editing.site_id);
$('#wp-remove-image').onclick=()=>action(async()=>{
 if(!state.wp_connected?.[editing.site_id])return openWordpressConnect(editing.site_id);
 if(confirm('Remove this public image from WordPress? The local design stays saved. Any drafts sharing this image will return to local only.'))await hostImage('wp-remove-image',{});
});
$('#wp-connect-dialog').addEventListener('close',()=>{$('#wp-password').value='';clearWordpressAuthorization(true);});
$('#use-media').onclick=()=>action(()=>hostImage('use-media',{url:$('#media_url').value}));
document.addEventListener('change',event=>{
 const input=event.target;if(!input.matches('[data-pin-check]'))return;
 if(input.checked){if(bulkSelected.size>=200){input.checked=false;return toast('Maximum 200 Pins per batch');}bulkSelected.add(input.dataset.pinCheck);}else bulkSelected.delete(input.dataset.pinCheck);
 updateBulkCount();
});
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button||!state)return;
 if(button.dataset.rules)openArticleRules(button.dataset.rules);
 if(button.dataset.seasonEdit)editSeason(button.dataset.seasonEdit);
 if(button.hasAttribute('data-reset-season'))renderSeasons();
 if(button.hasAttribute('data-select-ready')){bulkSelected=new Set(myPins().filter(p=>p.workflow==='csv'&&p.status==='ready'&&!p.rule_error&&!p.csv_error).sort((a,b)=>a.scheduled_at.localeCompare(b.scheduled_at)).slice(0,200).map(p=>p.id));renderBulk();}
 if(button.hasAttribute('data-clear-selection')){bulkSelected.clear();renderBulk();}
 if(button.id==='make-batch')action(async()=>{const result=await api('batch',{site,ids:[...bulkSelected]});bulkSelected.clear();await refresh();toast(result.count+' Pins saved in a CSV batch. Download the file below.');});
 if(button.dataset.batchUploaded)action(async()=>{await api('batch-status',{id:button.dataset.batchUploaded,status:'uploaded'});await refresh();toast('Batch marked uploaded by you. Check Pinterest for actual scheduling status.');});
 if(button.dataset.batchVoid&&confirm('Only discard this batch if you have NOT uploaded it to Pinterest. Its Pins will return to draft. Delete or ignore any old CSV copies. Continue?'))action(async()=>{await api('batch-status',{id:button.dataset.batchVoid,status:'void',not_uploaded:true});await refresh();toast('Batch discarded. Its Pins are drafts again.');});
 if(button.dataset.wpConnect)openWordpressConnect(site);
 if(button.id==='wp-disconnect')action(async()=>{await api('wp-disconnect',{site});await refresh();toast('WordPress disconnected and saved connection forgotten');});
});
document.addEventListener('submit',event=>{
 if(event.target.id==='season-form'){event.preventDefault();action(async()=>{await api('season',{site,id:$('#season-id').value||undefined,name:$('#season-name').value,start_date:$('#season-start').value,end_date:$('#season-end').value,annual:$('#season-annual').checked});await refresh();toast('Season dates saved');});}
 if(event.target.id==='wp-connect-form'){event.preventDefault();action(async()=>{
  clearWordpressAuthorization(true);
  $('#wp-connect-error').textContent='';
  try{
   const result=await api('wp-connect',{site:wordpressConnectionSite,username:$('#wp-user').value,password:$('#wp-password').value,remember:$('#wp-remember').checked});
   $('#wp-password').value='';$('#wp-connect-dialog').close();await refresh();updateImageHosting();
   toast(result.warning||'WordPress connected. No image uploaded. Click Upload image to WordPress when ready.');
  }catch(error){$('#wp-connect-error').textContent=error.message;}
 });}
});

$('#convert-csv').onclick=()=>action(async()=>{await save();const id=editing.id;await api('csv-mode',{id});$('#editor').close();await refresh();await edit(id);toast('Converted to CSV. Set a board name and public image before approving.');});

async function removeLibraryPin(id){
 const pin=state.pins.find(p=>p.id===id);
 if(!pin)return;
 let message=`Remove “${pin.title}” from the library? You can restore it from Removed.`;
 if(['exported','uploaded','published','uncertain'].includes(pin.status))message+=' This does not cancel or delete anything in an exported CSV or on Pinterest.';
 if(pin.status==='scheduled')message+=' Its local API schedule will be stopped. Restoring it will require approval again.';
 if(pin.wp_upload_owned&&pin.media_url)message+=' Its WordPress image stays online. To remove that upload, cancel and use Remove public upload in the editor first.';
 if(!confirm(message))return;
 await api('remove',{id});bulkSelected.delete(id);await refresh();toast('Pin moved to Removed. Images and batch history were kept.');
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button||!state)return;
 if(button.dataset.remove)action(()=>removeLibraryPin(button.dataset.remove));
 if(button.dataset.restore)action(async()=>{await api('restore',{id:button.dataset.restore});await refresh();toast('Pin restored. Unexported Pins need approval before publishing.');});
});
