let state,site=localStorage.getItem('pin-site')||'KUC',view='queue',filter='all',editing,calendarMonth=new Date(new Date().getFullYear(),new Date().getMonth(),1),scheduleMode='calendar',pending=0,bulkImport=null;
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(s){$('#toast').textContent=s;$('#toast').style.display='block';clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>$('#toast').style.display='none',5500)}
async function api(path,body){pending++;document.body.classList.add('busy');document.body.setAttribute('aria-busy','true');try{let r=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)}:{});let data=await r.json();if(!r.ok)throw Error(data.error||'Request failed');return data}finally{if(--pending===0){document.body.classList.remove('busy');document.body.setAttribute('aria-busy','false')}}}
async function action(fn){if(action.running)return;action.running=true;try{await fn()}catch(e){toast(e.message);if($('#editor').open)$('#pin-error').textContent=e.message;if(!state)$('#content').innerHTML=empty('Could not open your workspace','Check that the Pin Studio server is running, then try again.','Try again','retry');}finally{action.running=false}}
async function refresh(){state=await api('state');if(!state.sites.some(s=>s.id===site))site=state.sites[0]?.id;$('#site').innerHTML=state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');$('#site').value=site;render()}
function myPins(){return state.pins.filter(p=>p.site_id===site)}
function date(s){return s?new Date(s).toLocaleString(undefined,{month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'No publish time'}
function status(s){return ({draft:'Needs approval',scheduled:'Scheduled',published:'Published',publishing:'Publishing',uncertain:'Check Pinterest',failed:'Failed',missed:'Missed'})[s]||s}
function card(p){return `<article class="card" tabindex="0" role="button" data-edit="${p.id}" aria-label="Edit ${esc(p.title)}"><div class="cover">${p.image?`<img src="/images/${esc(p.image)}" alt="${esc(p.alt_text)}" loading="lazy">`:`<div class="no-photo">${esc(p.title)}<small>Add an image to bring your idea to life</small></div>`}</div><div class="card-body"><span class="status ${esc(p.status)}">${status(p.status)}</span><h3>${esc(p.title)}</h3><div class="meta">${esc(date(p.scheduled_at))}</div></div></article>`}
function empty(title,body,button,act){return `<div class="empty"><div class="symbol">✳</div><h2>${title}</h2><p>${body}</p>${button?`<button class="primary" data-act="${act}">${button}</button>`:''}</div>`}
function render(){const pins=myPins(),articles=state.articles.filter(a=>a.site_id===site);$('#nav-count').textContent=pins.length||'';$('#connection').textContent=state.connected[site]?'Pinterest connected':'Not connected';document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===view));$('#heading').textContent=({queue:'Pin library',articles:'Your articles',calendar:'Publishing schedule',settings:'Connections'})[view];$('#subtitle').textContent=({queue:'Create something worth saving.',articles:'Your best stories deserve a second life.',calendar:'A little planning. A steady presence.',settings:'Your websites, your accounts, your workspace.'})[view];$('#toolbar').style.display=view==='queue'?'flex':'none';$('#stats').style.display=view==='queue'?'grid':'none';$('#stats').innerHTML=[['Total pins',pins.length],['Needs approval',pins.filter(p=>p.status==='draft').length],['Scheduled',pins.filter(p=>p.status==='scheduled').length],['Published',pins.filter(p=>p.status==='published').length]].map(([label,n])=>`<div class="stat"><span>${label}</span><strong>${n}</strong></div>`).join('');
renderBanner(pins,articles);document.querySelectorAll('[data-filter]').forEach(b=>b.classList.toggle('selected',b.dataset.filter===filter));$('#search').placeholder=view==='articles'?'Search articles…':'Search pins…';$('#search').setAttribute('aria-label',view==='articles'?'Search articles':'Search pins');if(view==='articles'){$('#toolbar').style.display='flex';$('.tabs').style.display='none'}else{$('.tabs').style.display='flex'}
if(view==='queue'){let search=$('#search').value.toLowerCase();let shown=pins.filter(p=>(filter==='all'||p.status===filter||(filter==='attention'&&['missed','failed','uncertain'].includes(p.status)))&&(p.title+' '+p.description).toLowerCase().includes(search));$('#content').innerHTML=shown.length?`<div class="grid">${shown.map(card).join('')}</div>`:empty(pins.length?'No pins in this view':'Good stories start here',pins.length?'Try a different filter or search.':'Import an article, create a design, and build your next Pinterest moment. Everything stays saved on your Mac.','Import articles','import')}
if(view==='articles'){
 const query=$('#search').value.toLowerCase(),shown=articles.filter(a=>(a.title+' '+a.description).toLowerCase().includes(query));
 $('#content').innerHTML=`<div class="section-bar"><span>${shown.length} articles in your workspace</span><button class="primary" data-act="import">＋ Import articles</button></div>`+(shown.length?`<div class="article-grid">${shown.map(a=>`<article class="article article-tile">${a.image_url?`<img class="article-photo" src="${esc(safeImage(a.image_url))}" alt="" loading="lazy">`:'<div class="article-placeholder">▤</div>'}<div class="article-copy"><h3>${esc(a.title)}</h3><p>${esc(a.description.slice(0,160))}</p><div class="article-actions"><a href="${esc(a.url)}" target="_blank" rel="noreferrer">Read article ↗</a><button data-create="${a.id}">Create pin</button></div></div></article>`).join('')}</div>`:empty(articles.length?'No matching articles':'A home for your articles',articles.length?'Try another search.':'Import one URL or pull a page of articles from your WordPress website.'));
}
if(view==='calendar')renderSchedule(pins);
if(view==='settings')$('#content').innerHTML=`<div class="panel"><h2>Pinterest connection</h2><p>Connect an access token for this website’s Pinterest account. Tokens stay in memory for this session. They are never saved in the local database.</p><p><a href="https://developers.pinterest.com/" target="_blank" rel="noreferrer">Pinterest developer platform</a> · Your token needs boards:read and pins:write permissions.</p><form id="connect-form"><label>Access token<input id="access-token" type="password" autocomplete="off" required placeholder="Paste your Pinterest access token"></label><button class="primary">Connect & load boards</button></form><p>${state.connected[site]?'An account token is available for this website.':'This website is not connected yet.'}</p></div><div class="panel"><h2>Add another website</h2><p>First check the Website menu on the left. Keep Up Cooking and Mia Wanders are already included. Adding an existing website selects its workspace.</p><form id="site-form"><label>Website name<input id="site-name" required></label><label>Website URL<input id="site-url" type="url" required placeholder="https://your-blog.com"></label><button>Add website</button></form></div><div class="panel"><h2>Your local workspace</h2><p>Pin data and images live in the app’s data folder. Back up that folder to keep your library. Draft copy starts from the imported article title and excerpt; review it before approving. Designs use your article photos or uploaded images.</p><a href="/api/export" download="pins.csv">Download library CSV</a></div>`;
}
function openImport(){if(bulkImport)return;document.querySelectorAll('dialog[open]').forEach(d=>d.close());$('#import-dialog').showModal()}
function chooseArticle(){if(!state)return;if(!state.articles.some(a=>a.site_id===site))return openImport();$('#article-search').value='';renderArticleChoices();$('#create-dialog').showModal()}
async function create(id){let p=await api('create',{article:id});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await refresh();await edit(p.id)}
async function loadBoards(){$('#boards').innerHTML='';if(!state.connected[site])return;try{const bs=await api('boards?site='+encodeURIComponent(site));$('#boards').innerHTML=bs.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('')}catch(e){toast(e.message)}}
async function edit(id){editing=state.pins.find(p=>p.id===id);$('#pin-id').value=id;for(let k of ['title','description','link','alt_text','board_id'])$('#'+k).value=editing[k];let d=editing.scheduled_at?new Date(editing.scheduled_at):null;$('#scheduled_at').value=d?new Date(d-d.getTimezoneOffset()*60000).toISOString().slice(0,16):'';$('#timezone').textContent='Your timezone: '+Intl.DateTimeFormat().resolvedOptions().timeZone;$('#pin-error').textContent=editing.error;preview();let immutable=['published','publishing'].includes(editing.status);$('#pin-form').querySelectorAll('input,textarea,select,button').forEach(el=>{if(!el.hasAttribute('data-close'))el.disabled=immutable});$('#editor-status').innerHTML=`<span class="status ${esc(editing.status)}">${esc(status(editing.status))}</span>`;$('#return-draft').hidden=editing.status!=='scheduled';$('#approve').hidden=immutable;$('#save-draft').hidden=immutable;updateEditor();$('#editor').showModal();await loadBoards()}
function preview(){$('#preview').innerHTML=editing.image?`<img src="/images/${esc(editing.image)}" alt="${esc($('#alt_text').value||editing.alt_text)}">`:'Upload a design or generate<br>a template from the article photo.'}
async function save(){if(!$('#pin-form').reportValidity())throw Error('Check the highlighted fields before saving.');let payload={id:editing.id};for(let k of ['title','description','link','alt_text','board_id'])payload[k]=$('#'+k).value;payload.scheduled_at=$('#scheduled_at').value?new Date($('#scheduled_at').value).toISOString():'';editing=await api('save',payload);return editing}
document.addEventListener('click',e=>{let b=e.target.closest('button,[data-edit]');if(!b)return;if(!state&&b.dataset.act!=='retry')return;if(b.dataset.view){view=b.dataset.view;$('#search').value='';render()}if(b.dataset.month){calendarMonth.setMonth(calendarMonth.getMonth()+Number(b.dataset.month));render()}if(b.dataset.scheduleMode){scheduleMode=b.dataset.scheduleMode;render()}if(b.id==='calendar-today'){calendarMonth=new Date(new Date().getFullYear(),new Date().getMonth(),1);render()}if(b.dataset.act==='create')chooseArticle();if(b.dataset.filter){filter=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.classList.toggle('selected',x===b));render()}if(b.hasAttribute('data-close')){e.preventDefault();if(bulkImport&&b.closest('dialog').id==='import-dialog'){stopBulkImport();return;}b.closest('dialog').close()}if(b.dataset.act==='retry')action(refresh);if(b.dataset.act==='import')openImport();if(b.dataset.create)action(()=>create(b.dataset.create));if(b.dataset.edit)action(()=>edit(b.dataset.edit));if(b.id==='toggle-publishing')action(async()=>{await api('publishing',{enabled:!state.publishing});await refresh()})});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-edit]')){e.preventDefault();action(()=>edit(e.target.dataset.edit))}});
$('#site').onchange=()=>{if(bulkImport){$('#site').value=bulkImport.site;return;}site=$('#site').value;localStorage.setItem('pin-site',site);render()};$('#search').oninput=render;$('#new-pin').onclick=()=>state&&chooseArticle();$('#import-from-create').onclick=openImport;
$('#import-form').onsubmit=e=>{e.preventDefault();action(async()=>{await api('import',{site,url:$('#article-url').value});$('#import-dialog').close();view='articles';await refresh();toast('Article imported')})};$('#import-wp').onclick=()=>action(async()=>{let button=$('#import-wp');button.disabled=true;try{let a=await api('import-wp',{site,page:$('#wp-page').value});$('#wp-page').value=+$('#wp-page').value+1;await refresh();toast(a.length+' articles imported');$('#import-dialog').close();view='articles';render()}finally{button.disabled=false}});
$('#pin-form').onsubmit=e=>{e.preventDefault();action(async()=>{await save();$('#editor').close();await refresh();toast('Draft saved')})};$('#approve').onclick=()=>action(async()=>{await save();await api('approve',{id:editing.id});$('#editor').close();await refresh();toast('Pin approved and scheduled')});
$('#upload').onchange=()=>action(async()=>{let file=$('#upload').files[0];if(!file)return;if(file.size>15000000)throw Error('Choose an image under 15 MB');await save();const data=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file)});editing=await api('image',{id:editing.id,data});preview();updateEditor();await refresh();$('#upload').value='';toast('Image replaced')});
$('#generate').onclick=()=>action(async()=>{await save();editing=await api('template',{id:editing.id,style:$('#template-style').value});preview();updateEditor();await refresh();toast('Template created')});
document.addEventListener('submit',e=>{if(e.target.id==='connect-form'){e.preventDefault();action(async()=>{await api('connect',{site,token:$('#access-token').value});$('#access-token').value='';await refresh();toast('Pinterest connected')})}if(e.target.id==='site-form'){e.preventDefault();action(async()=>{let s=await api('site',{name:$('#site-name').value,url:$('#site-url').value});site=s.id;localStorage.setItem('pin-site',site);await refresh();toast(s.existing?'Website already added — selected '+s.name:'Website added')})}});
$('#article-search').oninput=renderArticleChoices;$('#pin-form').addEventListener('input',updateEditor);$('#return-draft').onclick=()=>action(async()=>{await api('draft',{id:editing.id});$('#editor').close();await refresh();toast('Pin returned to draft')});
action(refresh);setInterval(()=>{if(!document.querySelector('dialog[open]')&&!document.activeElement?.matches('input,textarea,select'))action(refresh)},30000);

function safeImage(url){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)?u.href:''}catch{return ''}}
function renderBanner(pins,articles){
 const attention=pins.filter(p=>['failed','missed','uncertain'].includes(p.status)).length;
 $('#workspace-banner').innerHTML=view!=='queue'?'':attention?`<div class="workspace-banner warning"><div><strong>${attention} ${attention===1?'pin needs':'pins need'} your attention</strong><p>Review missed times or publishing errors before scheduling again.</p></div><button data-filter="attention">Review pins →</button></div>`:!pins.length?`<div class="workspace-banner"><div><span class="eyebrow">YOUR FIRST PIN</span><strong>From a great story to a saved idea.</strong><p>Import an article, add a design, then review and schedule your pin.</p></div><button data-act="${articles.length?'create':'import'}">${articles.length?'Create your first pin':'Import your first article'} →</button></div>`:'';
}
function renderArticleChoices(){const query=$('#article-search').value.toLowerCase();const articles=state.articles.filter(a=>a.site_id===site&&a.title.toLowerCase().includes(query));$('#article-choices').innerHTML=articles.length?articles.map(a=>`<div class="article"><h3>${esc(a.title)}</h3><button data-create="${a.id}">Choose</button></div>`).join(''):'<p class="hint">No matching articles.</p>'}
function updateEditor(){
 for(const [key,max] of [['title',100],['description',800],['alt_text',500]])$('#'+key+'-count').textContent=$('#'+key).value.length+' / '+max;
 const checks=[['Image',!!editing?.image],['Title',!!$('#title').value.trim()],['Board',!!$('#board_id').value.trim()],['Future time',new Date($('#scheduled_at').value)>new Date()]];
 $('#readiness').innerHTML=checks.map(([label,ready])=>`<span class="${ready?'ready':''}">${ready?'✓':'○'} ${label}</span>`).join('');
 if(editing?.image)$('#preview img')?.setAttribute('alt',$('#alt_text').value);
}
function localDay(value){const d=new Date(value);return `${d.getFullYear()}-${String(d.getMonth()+1).padStart(2,'0')}-${String(d.getDate()).padStart(2,'0')}`}
function renderSchedule(pins){
 const scheduled=pins.filter(p=>p.scheduled_at).sort((a,b)=>new Date(a.scheduled_at)-new Date(b.scheduled_at));
 const timezone=Intl.DateTimeFormat().resolvedOptions().timeZone;
 let content=`<div class="publishing-panel"><div><span class="publishing-light ${state.publishing?'enabled':''}"></span><strong>Publishing ${state.publishing?'enabled':'paused'}</strong><p>Keep this app running and your Mac awake. Publishing applies to all websites.</p></div><button id="toggle-publishing" class="${state.publishing?'':'primary'}">${state.publishing?'Pause publishing':'Enable publishing'}</button></div><div class="section-bar"><div><h2 class="month-title">${calendarMonth.toLocaleDateString(undefined,{month:'long',year:'numeric'})}</h2><small class="hint">Times shown in ${esc(timezone)}</small></div><div class="calendar-controls"><button data-month="-1" aria-label="Previous month">‹</button><button id="calendar-today">Today</button><button data-month="1" aria-label="Next month">›</button><button data-schedule-mode="${scheduleMode==='calendar'?'list':'calendar'}">${scheduleMode==='calendar'?'List view':'Calendar view'}</button></div></div>`;
 if(scheduleMode==='list')content+=scheduled.length?scheduled.map(p=>`<div class="article"><div><span class="status ${esc(p.status)}">${status(p.status)}</span><h3>${esc(p.title)}</h3><p>${esc(date(p.scheduled_at))}</p>${p.error?`<p class="error">${esc(p.error)}</p>`:''}</div><button data-edit="${p.id}">Review</button></div>`).join(''):empty('Your schedule is clear','Choose a board and future time, then approve a pin to schedule it.');
 else{
 const first=new Date(calendarMonth);first.setDate(1-((first.getDay()+6)%7));const today=localDay(new Date());
 let cells='';for(let i=0;i<42;i++){const day=new Date(first);day.setDate(first.getDate()+i);const key=localDay(day),items=scheduled.filter(p=>localDay(p.scheduled_at)===key);cells+=`<div class="calendar-day ${day.getMonth()!==calendarMonth.getMonth()?'outside':''} ${key===today?'today':''}"><time datetime="${key}">${day.getDate()}</time>${items.map(p=>`<button class="calendar-pin ${esc(p.status)}" data-edit="${p.id}" title="${esc(p.title)}"><span>${new Date(p.scheduled_at).toLocaleTimeString(undefined,{hour:'2-digit',minute:'2-digit'})} · ${esc(status(p.status))}</span>${esc(p.title)}</button>`).join('')}</div>`}
 content+=`<div class="calendar-scroll"><div class="calendar-grid">${['Mon','Tue','Wed','Thu','Fri','Sat','Sun'].map(d=>`<div class="weekday">${d}</div>`).join('')}${cells}</div></div><p class="hint">Select a pin to review its details. Drafts with a publish time appear here; only approved pins are scheduled.</p>`;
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
