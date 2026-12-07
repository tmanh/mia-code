const SCHEDULE_ZONE='America/New_York';
let state,site=localStorage.getItem('pin-site')||'KUC',view=['queue','templates','articles','bulk','batches','seasons','calendar','settings'].includes(location.hash.slice(1))?location.hash.slice(1):'queue',filter='all',editing,calendarMonth=currentCalendarMonth(),scheduleMode='calendar',pending=0,bulkImport=null,bulkSelected=new Set(),bulkSite=null,bulkBatchPage=1,approvalSelected=new Set(),approvalSubmitting=new Set(),approvalPoll=null,refreshVersion=0;
const $=s=>document.querySelector(s),esc=s=>String(s??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function toast(s){$('#toast').textContent=s;$('#toast').style.display='block';clearTimeout(window.toastTimer);window.toastTimer=setTimeout(()=>$('#toast').style.display='none',5500)}
async function api(path,body){pending++;document.body.classList.add('busy');document.body.setAttribute('aria-busy','true');try{let r=await fetch('/api/'+path,body?{method:'POST',headers:{'Content-Type':'application/json','X-CSRF-Token':state.csrf},body:JSON.stringify(body)}:{});let data=await r.json();if(!r.ok)throw Error(data.error||'Request failed');return data}finally{if(--pending===0){document.body.classList.remove('busy');document.body.setAttribute('aria-busy','false')}}}
async function action(fn){if(action.running)return;action.running=true;try{await fn()}catch(e){toast(e.message);if($('#editor').open)$('#pin-error').textContent=e.message;if(!state)$('#content').innerHTML=empty('Could not open your workspace','Check that the Pin Studio server is running, then try again.','Try again','retry');}finally{action.running=false}}
async function refresh(){const version=++refreshVersion,next=await api('state');if(version!==refreshVersion)return;state=next;syncReferenceLayouts();if(!state.sites.some(s=>s.id===site))site=state.sites[0]?.id;$('#site').innerHTML=state.sites.map(s=>`<option value="${esc(s.id)}">${esc(s.name)}</option>`).join('');$('#site').value=site;render();renderCleanupProgress();pollApprovals();if(typeof updatePinImportControls==='function'&&$('#pin-import-dialog')?.open)updatePinImportControls()}
function myPins(){return state.pins.filter(p=>p.site_id===site)}
function date(s){return s?new Date(s).toLocaleString(undefined,{timeZone:SCHEDULE_ZONE,timeZoneName:'short',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):'No publish time'}
function status(s){return ({draft:'Needs approval',ready:'Approved',exported:'CSV prepared',uploaded:'Uploaded by you',scheduled:'Scheduled',published:'Published',publishing:'Publishing',uncertain:'Check Pinterest',failed:'Failed',missed:'Missed'})[s]||s}
function centralDate(s){return s?new Date(s).toLocaleString('en-GB',{timeZone:state?.publish_window?.timezone||'Europe/Brussels',timeZoneName:'short',month:'short',day:'numeric',hour:'2-digit',minute:'2-digit'}):''}
function approvalJob(id){return state?.approval_jobs?.find(j=>j.pin_id===id)}
function approvalNeedsUploadReview(pin){return approvalJob(pin.id)?.status==='uncertain'&&!pin.media_url}
function confirmMissingUpload(pin){return confirm(`You checked the WordPress Media Library and did not find the image for “${pin.title}”. Upload it again and approve this Pin?`)}
function approvalActive(id){return ['queued','uploading'].includes(approvalJob(id)?.status)||approvalSubmitting.has(id)}
function approvalEligible(p){return !p.removed_at&&['draft','failed','missed'].includes(p.status)&&!approvalActive(p.id)}
function card(p){
 const removed=!!p.removed_at,job=approvalJob(p.id),active=approvalActive(p.id),eligible=approvalEligible(p);
 const problem=eligible&&['failed','uncertain'].includes(job?.status)?(approvalNeedsUploadReview(p)?'The previous upload could not be confirmed. If you found the image in WordPress, use its public URL. If it is missing, retry the upload.':job.status==='uncertain'?'Public image supplied. Approve this Pin to continue.':job.error):'';
 const label=active?(job?.status==='uploading'?'Uploading…':job?.status==='queued'?'Queued':'Queuing…'):removed?'Removed':status(p.status);
 const approve=active?`<button type="button" class="approve-pin" disabled>${label}</button>${job?.status==='queued'?`<button type="button" data-cancel-approval="${p.id}">Cancel approval</button>`:''}`:eligible?(approvalNeedsUploadReview(p)?`<button type="button" data-edit="${p.id}">Review upload</button><button type="button" class="approve-pin" data-approve="${p.id}">Retry upload &amp; approve</button>`:`<button type="button" class="approve-pin" data-approve="${p.id}" aria-label="Approve ${esc(p.title)}" title="Approve this Pin and upload its image; manual approval overrides article season and annual-limit rules">${job?.status==='failed'?'Retry approval':'Approve'}</button>`):'';
 const checkbox=eligible&&!approvalNeedsUploadReview(p)?`<label class="approval-choice"><input type="checkbox" data-approval-select="${p.id}" ${approvalSelected.has(p.id)?'checked':''} aria-label="Select ${esc(p.title)} for approval"> Select</label>`:'';
 return `<article class="card">${removed?'<div class="card-main">':`<div class="card-main" tabindex="0" role="button" data-edit="${p.id}" aria-label="Edit ${esc(p.title)}">`}<div class="cover">${p.image?`<img src="/images/${esc(p.image)}" alt="${esc(p.alt_text)}" loading="lazy">`:`<div class="no-photo">${esc(p.title)}<small>Add an image to bring your idea to life</small></div>`}</div><div class="card-body"><span class="status ${active?'approval-active':esc(p.status)}">${esc(label)}</span><h3>${esc(p.title)}</h3>${p.wp_cleaned_at?'<p class="hint cleanup-note">WordPress image cleaned · local design saved</p>':''}<div class="meta">${esc(removed?'Removed '+date(p.removed_at):date(p.scheduled_at))}${!removed&&p.scheduled_at?`<br>${esc(centralDate(p.scheduled_at))}`:''}</div>${p.rescheduled_from?`<p class="auto-reschedule-note">Auto-rescheduled from ${esc(date(p.rescheduled_from))}</p>`:''}${p.auto_reschedule_blocked?`<p class="approval-error">${esc(p.auto_reschedule_blocked)}</p>`:''}${problem?`<p class="approval-error">${esc(problem)}</p>`:''}</div></div><div class="card-actions">${removed?`<button type="button" data-restore="${p.id}">Restore</button>`:`${checkbox}${approve}<button type="button" class="remove-pin" data-remove="${p.id}" aria-label="Remove ${esc(p.title)}" ${active||p.status==='publishing'?'disabled':''}>Remove</button>`}</div></article>`;
}
function renderApprovalControls(shown=[]){
 const bar=$('#approval-controls');bar.hidden=view!=='queue'||filter==='removed';if(bar.hidden)return;
 const eligible=new Set(myPins().filter(p=>approvalEligible(p)&&!approvalNeedsUploadReview(p)).map(p=>p.id));
 for(const id of approvalSelected)if(!eligible.has(id))approvalSelected.delete(id);
 const selectable=shown.filter(p=>eligible.has(p.id));
 const jobs=(state.approval_jobs||[]).filter(j=>myPins().some(p=>p.id===j.pin_id));
 const queued=jobs.filter(j=>j.status==='queued').length,uploading=jobs.filter(j=>j.status==='uploading').length,failed=jobs.filter(j=>['failed','uncertain'].includes(j.status)&&myPins().some(p=>p.id===j.pin_id&&['draft','failed','missed'].includes(p.status))).length;
 bar.innerHTML=`<div><strong>${approvalSelected.size} selected for approval</strong><p>${queued||uploading?`${queued} queued · ${uploading} uploading. Keep choosing Pins while images upload.`:'Select Pins, then approve them together.'}${failed?` ${failed} ${failed===1?'needs':'need'} attention.`:''}</p></div><div class="approval-buttons"><button type="button" data-approval-shown ${selectable.length?'':'disabled'}>Select shown (up to 200)</button><button type="button" data-approval-clear ${approvalSelected.size?'':'disabled'}>Clear</button><button type="button" class="primary" data-approval-many ${approvalSelected.size?'':'disabled'}>Approve selected${approvalSelected.size?' ('+approvalSelected.size+')':''}</button></div>`;
 bar.dataset.shown=JSON.stringify(selectable.slice(0,200).map(p=>p.id));
}
function pollApprovals(){
 clearTimeout(approvalPoll);
 if(state?.approval_jobs?.some(j=>['queued','uploading'].includes(j.status))||state?.cleanup_jobs?.some(j=>['queued','checking','deleting'].includes(j.status)))approvalPoll=setTimeout(async()=>{try{await refresh()}catch{approvalPoll=setTimeout(pollApprovals,2500)}},1200);
}
async function enqueueApprovals(ids,{missingUploadConfirmed=false}={}){
 ids=[...new Set(ids)].filter(id=>!approvalActive(id));if(!ids.length)return;
 const pins=ids.map(id=>state.pins.find(p=>p.id===id)).filter(Boolean);
 if(pins.some(p=>!p.media_url&&!state.wp_connected?.[p.site_id])){approvalConnectionReady(pins.find(p=>!p.media_url&&!state.wp_connected?.[p.site_id]));return;}
 ids.forEach(id=>approvalSubmitting.add(id));render();
 try{
  const result=await api(missingUploadConfirmed?'approval-retry':'approval-queue',missingUploadConfirmed?{id:ids[0],upload_not_found:true}:{ids});state.approval_jobs=result.jobs;
  result.accepted.forEach(id=>approvalSelected.delete(id));
  toast(result.failures.length?`${result.accepted.length} queued. ${result.failures.length} need attention; see the Pin cards.`:`${result.accepted.length} ${result.accepted.length===1?'Pin':'Pins'} queued for approval.`);
 }catch(error){toast(error.message)}
 finally{ids.forEach(id=>approvalSubmitting.delete(id));render();pollApprovals();}
}
function pinPublishTime(pin){const time=Date.parse(pin.scheduled_at);return Number.isFinite(time)?time:Infinity;}
function renderPinGroups(pins){
 const sorted=[...pins].sort((a,b)=>{
  const first=pinPublishTime(a),second=pinPublishTime(b);
  return (first===second?0:first-second)||a.title.localeCompare(b.title)||a.id.localeCompare(b.id);
 });
 const groups=new Map();
 for(const pin of sorted){
  const day=pinPublishTime(pin)===Infinity?'':localDay(pin.scheduled_at);
  if(!groups.has(day))groups.set(day,[]);
  groups.get(day).push(pin);
 }
 return [...groups].map(([day,items])=>{
  const label=day?new Date(items[0].scheduled_at).toLocaleDateString(undefined,{timeZone:SCHEDULE_ZONE,month:'short',day:'numeric',year:'numeric'}):'No publish time';
  const counts=new Map();
  for(const pin of items)counts.set(pin.status,(counts.get(pin.status)||0)+1);
  const badges=[...counts].map(([key,count])=>`<span class="status ${esc(key)}">${count} ${esc(status(key))}</span>`).join('');
  const heading='pin-day-'+(day||'unscheduled');
  return `<section class="pin-day" aria-labelledby="${heading}"><div class="pin-day-header"><h2 id="${heading}">${day?`<time datetime="${day}">${esc(label)}</time>`:label}<span> · ${items.length} ${items.length===1?'pin':'pins'}</span></h2><div class="pin-day-statuses" aria-label="Pin status counts">${badges}</div></div><div class="grid">${items.map(card).join('')}</div></section>`;
 }).join('');
}
function empty(title,body,button,act){return `<div class="empty"><div class="symbol">✳</div><h2>${title}</h2><p>${body}</p>${button?`<button class="primary" data-act="${act}">${button}</button>`:''}</div>`}
function render(){const pins=myPins(),articles=state.articles.filter(a=>a.site_id===site);$('#nav-count').textContent=pins.length||'';$('#connection').textContent='CSV bulk publishing';document.querySelectorAll('nav button').forEach(b=>b.classList.toggle('active',b.dataset.view===view));$('#heading').textContent=({queue:'Pin library',articles:'Your articles',calendar:'Publishing schedule',bulk:'Pinterest bulk upload',batches:'CSV batches',seasons:'Seasons & date ranges',settings:'Connections',templates:'Template library'})[view];$('#subtitle').textContent=({queue:'Create something worth saving.',articles:'Your best stories deserve a second life.',calendar:'A little planning. A steady presence.',bulk:'Prepare a batch here. Upload one CSV to Pinterest.',batches:'Track downloads, uploads and your publication confirmations.',seasons:'Publish seasonal articles only within their allowed dates.',settings:'Your websites, your accounts, your workspace.',templates:'Choose a design. Tell your story. Make it yours.'})[view];$('#toolbar').style.display=view==='queue'?'flex':'none';$('#stats').style.display=view==='queue'?'grid':'none';$('#stats').innerHTML=[['Total pins',pins.length],['Needs approval',pins.filter(p=>p.status==='draft').length],['Approved',pins.filter(p=>p.status==='ready').length],['Exported / uploaded',pins.filter(p=>['exported','uploaded'].includes(p.status)).length]].map(([label,n])=>`<div class="stat"><span>${label}</span><strong>${n}</strong></div>`).join('');
renderApprovalControls();renderBanner(pins,articles);document.querySelectorAll('[data-filter]').forEach(b=>b.classList.toggle('selected',b.dataset.filter===filter));$('#search').placeholder=view==='articles'?'Search articles…':'Search pins…';$('#search').setAttribute('aria-label',view==='articles'?'Search articles':'Search pins');if(view==='articles'){$('#toolbar').style.display='flex';$('.tabs').style.display='none'}else{$('.tabs').style.display='flex'}
$('#article-filter').hidden=view!=='articles';if(view==='bulk')renderBulk();if(view==='batches')renderBatches();if(view==='seasons')renderSeasons();
if(view==='queue'){let search=$('#search').value.toLowerCase();const source=filter==='removed'?(state.removed_pins||[]).filter(p=>p.site_id===site):pins;let shown=source.filter(p=>(filter==='removed'||filter==='all'||p.status===filter||(filter==='attention'&&(['missed','failed','uncertain'].includes(p.status)||['failed','uncertain'].includes(approvalJob(p.id)?.status)||p.auto_reschedule_blocked)))&&(p.title+' '+p.description).toLowerCase().includes(search));renderApprovalControls(shown);$('#content').innerHTML=shown.length?(filter==='removed'?`<div class="grid">${shown.map(card).join('')}</div>`:renderPinGroups(shown)):filter==='removed'?empty('Nothing in Removed','Removed Pins appear here and can be restored.'):empty(pins.length?'No pins in this view':'Good stories start here',pins.length?'Try a different filter or search.':'Import an article, create a design, and build your next Pinterest moment. Everything stays saved on your Mac.','Import articles','import')}
if(view==='articles')renderArticles(articles);
if(view==='calendar')renderSchedule(pins);
if(view==='settings')renderConnections();
if(view==='templates')renderTemplateLibrary();
}
function openImport(){if(bulkImport)return;document.querySelectorAll('dialog[open]').forEach(d=>d.close());$('#import-dialog').showModal()}
function chooseArticle(){if(!state)return;if(!state.articles.some(a=>a.site_id===site))return openImport();;$('#article-search').value='';renderArticleChoices();$('#create-dialog').showModal()}
async function create(id){const chosenTemplate=pendingLibraryTemplate;pendingLibraryTemplate=null;let p=await api('create',{article:id});document.querySelectorAll('dialog[open]').forEach(d=>d.close());await refresh();await edit(p.id,chosenTemplate)}
async function loadBoards(){$('#boards').innerHTML='';if(!state.connected[site])return;try{const bs=await api('boards?site='+encodeURIComponent(site));$('#boards').innerHTML=bs.map(b=>`<option value="${esc(b.id)}">${esc(b.name)}</option>`).join('')}catch(e){toast(e.message)}}
async function edit(id,chosenTemplate=null){editing=state.pins.find(p=>p.id===id);$('#pin-id').value=id;for(let k of ['title','description','link','alt_text','board_id'])$('#'+k).value=editing[k];$('#scheduled_at').value=editing.scheduled_at?newYorkLocal(editing.scheduled_at):'';$('#timezone').textContent='Publishing window: 6 PM–5 AM the next morning Central European time (CET/CEST). Enter the equivalent New York time here; the European time appears below. New York EST/EDT changes automatically.';$('#pin-error').textContent=approvalJob(id)?.error||editing.error;preview();let immutable=approvalActive(id)||['published','publishing','exported','uploaded'].includes(editing.status);$('#pin-form').querySelectorAll('input,textarea,select,button').forEach(el=>{if(!el.matches('[data-close],[data-editor-tab],#canvas-zoom,#template-article-url'))el.disabled=immutable});$('#editor-status').innerHTML=`<span class="status ${esc(editing.status)}">${esc(approvalActive(id)?(approvalJob(id)?.status==='uploading'?'Uploading…':'Queued for approval'):status(editing.status))}</span>`;$('#return-draft').hidden=!['scheduled','ready'].includes(editing.status);$('#approve').hidden=immutable;$('#save-draft').hidden=immutable;setupCsvEditor(immutable);setupTemplateEditor();setupDesignEditor();updateEditor();$('#editor').showModal();const loadingPhotos=loadTemplatePhotos();if(chosenTemplate){await loadingPhotos;await selectLibraryTemplate(chosenTemplate)}if(editing.workflow!=='csv')await loadBoards()}
function preview(){resetTextPreview();let settings={};try{settings=JSON.parse(editing.template_settings||'{}')}catch{};$('#preview').style.aspectRatio=isReferenceLayout(settings.layout)?'1000 / 1778':'';$('#preview').innerHTML=editing.image?`<img src="/images/${esc(editing.image)}" alt="${esc($('#alt_text').value||editing.alt_text)}">`:'Upload a design or generate<br>a template from the article photo.'}
async function save(applyMovedText=true){if(!$('#pin-form').reportValidity())throw Error('Check the highlighted fields before saving.');let payload={id:editing.id};for(let k of ['title','description','link','alt_text','board_id','board_name','keywords'])payload[k]=$('#'+k).value;payload.schedule_timezone=SCHEDULE_ZONE;payload.schedule_expected=editing.scheduled_at;payload.scheduled_local=$('#scheduled_at').value;const moved=applyMovedText&&(templateTextPreview||templateDirty)?templatePayload():null;editing=await api('save',payload);$('#scheduled_at').value=editing.scheduled_at?newYorkLocal(editing.scheduled_at):'';if(moved){editing=await api('template',{id:editing.id,...moved});preview();setupTemplateEditor(true);updateEditor();}return editing}
document.addEventListener('click',e=>{let b=e.target.closest('button,[data-edit]');if(!b)return;if(!state&&b.dataset.act!=='retry')return;if(b.dataset.view){view=b.dataset.view;history.replaceState(null,'','#'+view);$('#search').value='';render();window.scrollTo(0,0)}if(b.dataset.month){calendarMonth.setMonth(calendarMonth.getMonth()+Number(b.dataset.month));render()}if(b.dataset.scheduleMode){scheduleMode=b.dataset.scheduleMode;render()}if(b.id==='calendar-today'){calendarMonth=currentCalendarMonth();render()}if(b.dataset.act==='create')chooseArticle();if(b.dataset.filter){filter=b.dataset.filter;document.querySelectorAll('[data-filter]').forEach(x=>x.classList.toggle('selected',x===b));render()}if(b.hasAttribute('data-close')){e.preventDefault();if(bulkImport&&b.closest('dialog').id==='import-dialog'){stopBulkImport();return;}b.closest('dialog').close()}if(b.dataset.act==='retry')action(refresh);if(b.dataset.act==='import')openImport();if(b.hasAttribute('data-import-new'))action(async()=>{openImport();await importAllArticles(true)});if(b.dataset.create)action(()=>create(b.dataset.create));if(b.dataset.edit)action(()=>edit(b.dataset.edit));if(b.id==='toggle-publishing')action(async()=>{await api('publishing',{enabled:!state.publishing});await refresh()})});
document.addEventListener('keydown',e=>{if((e.key==='Enter'||e.key===' ')&&e.target.matches('[data-edit]')){e.preventDefault();action(()=>edit(e.target.dataset.edit))}});
$('#site').onchange=()=>{if(bulkImport){$('#site').value=bulkImport.site;return;}site=$('#site').value;bulkSelected.clear();approvalSelected.clear();localStorage.setItem('pin-site',site);render()};$('#search').oninput=render;$('#new-pin').onclick=()=>{pendingLibraryTemplate=null;if(state)chooseArticle()};$('#import-from-create').onclick=openImport;
$('#import-form').onsubmit=e=>{e.preventDefault();action(async()=>{await api('import',{site,url:$('#article-url').value});$('#import-dialog').close();view='articles';await refresh();toast('Article imported')})};$('#import-wp').onclick=()=>action(async()=>{let button=$('#import-wp');button.disabled=true;try{let a=await api('import-wp',{site,page:$('#wp-page').value});$('#wp-page').value=+$('#wp-page').value+1;await refresh();toast(a.length+' articles imported');$('#import-dialog').close();view='articles';render()}finally{button.disabled=false}});
$('#pin-form').onsubmit=e=>{e.preventDefault();action(async()=>{await save();$('#editor').close();await refresh();toast('Draft saved')})};$('#approve').onclick=()=>action(async()=>{const missingUploadConfirmed=approvalNeedsUploadReview(editing);if(missingUploadConfirmed&&!confirmMissingUpload(editing))return;await save();if(!approvalConnectionReady(editing))return;const id=editing.id;$('#editor').close();await enqueueApprovals([id],{missingUploadConfirmed})});
$('#upload').onchange=()=>action(async()=>{let file=$('#upload').files[0];if(!file)return;if(file.size>15000000)throw Error('Choose an image under 15 MB');await save(false);const data=await new Promise((resolve,reject)=>{let r=new FileReader();r.onload=()=>resolve(r.result.split(',')[1]);r.onerror=reject;r.readAsDataURL(file)});editing=await api('image',{id:editing.id,data});preview();setupTemplateEditor(true);$('#media_url').value=editing.media_url||'';updateEditor();await refresh();$('#upload').value='';toast('Image replaced')});
$('#generate').onclick=()=>action(async()=>{
 const payload=templatePayload();await save(false);editing=await api('template',{id:editing.id,...payload});
 await refresh();editing=state.pins.find(p=>p.id===editing.id);preview();$('#media_url').value=editing.media_url||'';setupTemplateEditor(true);updateEditor();toast('Template updated. Review the design, then approve when ready.');
});
document.addEventListener('submit',e=>{if(e.target.id==='connect-form'){e.preventDefault();action(async()=>{await api('connect',{site,token:$('#access-token').value});$('#access-token').value='';await refresh();toast('Pinterest connected')})}if(e.target.id==='site-form'){e.preventDefault();action(async()=>{let s=await api('site',{name:$('#site-name').value,url:$('#site-url').value});site=s.id;localStorage.setItem('pin-site',site);await refresh();toast(s.existing?'Website already added — selected '+s.name:'Website added')})}});
$('#article-search').oninput=renderArticleChoices;$('#pin-form').addEventListener('input',updateEditor);$('#return-draft').onclick=()=>action(async()=>{await api('draft',{id:editing.id});$('#editor').close();await refresh();toast('Pin returned to draft')});
window.addEventListener('DOMContentLoaded',()=>action(refresh),{once:true});setInterval(()=>{if(!document.querySelector('dialog[open]')&&!document.activeElement?.matches('input,textarea,select'))action(refresh)},30000);

function safeImage(url){try{const u=new URL(url);return ['http:','https:'].includes(u.protocol)?u.href:''}catch{return ''}}
function renderBanner(pins,articles){
 const attention=pins.filter(p=>p.auto_reschedule_blocked||['failed','missed','uncertain'].includes(p.status)||(['draft','failed','missed'].includes(p.status)&&['failed','uncertain'].includes(approvalJob(p.id)?.status))).length;
 $('#workspace-banner').innerHTML=view!=='queue'?'':attention?`<div class="workspace-banner warning"><div><strong>${attention} ${attention===1?'pin needs':'pins need'} your attention</strong><p>Review missed times or publishing errors before scheduling again.</p></div><button data-filter="attention">Review pins →</button></div>`:!pins.length?`<div class="workspace-banner"><div><span class="eyebrow">YOUR FIRST PIN</span><strong>From a great story to a saved idea.</strong><p>Import an article, add a design, then review and schedule your pin.</p></div><button data-act="${articles.length?'create':'import'}">${articles.length?'Create your first pin':'Import your first article'} →</button></div>`:'';
}
function renderArticleChoices(){const query=$('#article-search').value.toLowerCase();const articles=state.articles.filter(a=>a.site_id===site&&a.title.toLowerCase().includes(query));$('#article-choices').innerHTML=articles.length?articles.map(a=>`<div class="article"><h3>${esc(a.title)}</h3><button data-create="${a.id}">Choose</button></div>`).join(''):'<p class="hint">No matching articles.</p>'}
function updateEditor(){
 const csv=editing?.workflow==='csv';
 for(const [key,max] of [['title',100],['description',csv?500:800],['alt_text',500]])$('#'+key+'-count').textContent=$('#'+key).value.length+' / '+max;
 const checks=[['Image',!!editing?.image],['Title',!!$('#title').value.trim()],['Board',!!$(csv?'#board_name':'#board_id').value.trim()],['Future time',newYorkInstant($('#scheduled_at').value,editing?.scheduled_at)>new Date()]];
 if(csv)checks.splice(1,0,['Hosted image',!!editing?.media_url]);
 $('#readiness').innerHTML=checks.map(([label,ready])=>`<span class="${ready?'ready':''}">${ready?'✓':'○'} ${label}</span>`).join('');
 if(editing?.image)$('#preview img')?.setAttribute('alt',$('#alt_text').value);
 updateImageHosting();
 const instant=newYorkInstant($('#scheduled_at').value,editing?.scheduled_at);
 $('#central-publish-time').textContent=instant?'Central European time: '+centralDate(instant):'';
}

function updateImageHosting(){
 if(!editing)return;
 const locked=approvalActive(editing.id)||['published','publishing','exported','uploaded'].includes(editing.status);
 const hosted=!!editing.media_url,connected=!!state.wp_connected?.[editing.site_id];
 const owned=hosted&&editing.wp_upload_owned;
 $('#approve').textContent=approvalNeedsUploadReview(editing)?'Retry upload & approve':'Approve';
 $('#upload').disabled=locked||owned;$('#generate').disabled=locked||owned;
 $('#template-tools').disabled=locked||owned;
 $('#move-title').hidden=!editing.template_settings||!!templateTextPreview?.layers;$('#move-title').disabled=locked||owned;$('#center-title').disabled=locked||owned;
 $('#text-position-controls').querySelectorAll('input').forEach(input=>input.disabled=locked||owned);$('#generate').textContent=editing.template_settings?'Apply changes':'Create template';
 $('#use-media').disabled=locked||owned;
 $('#image-replace-hint').textContent=owned?'Remove the public upload before replacing this design. Your local artwork will stay saved.':'';
 $('#image-hosting-status').textContent=editing.wp_cleaned_at?'WordPress upload removed · local design saved':hosted?'Uploaded · public image ready':editing.image?'Local only · not uploaded':'No image yet';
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
 if(typeof updateLibraryControls==='function')updateLibraryControls();
 if(typeof syncCanvasTools==='function')syncCanvasTools();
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
   toast(result.warning||'WordPress connected. Click Approve to upload and approve a Pin.');return;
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
 content+=renderAutoReschedulePanel();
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
 document.querySelectorAll('[data-import-new]').forEach(el=>el.disabled=disabled);
 $('#import-dialog').querySelectorAll('input,#import-new,#import-all,#import-wp,#import-form button').forEach(el=>el.disabled=disabled);
}
async function importAllArticles(newOnly=false){
 if(bulkImport)return;
 const job={site,stopped:false};bulkImport=job;
 let count=0,page=1,complete=false,failure=null,includeMode=false;
 const missingIds=new Set();
 const seen=new Set();
 importControls(true);
 $('#bulk-progress').hidden=false;
 $('#stop-import').hidden=false;
 $('#import-result').textContent='';
 $('#import-progress').removeAttribute('value');
 $('#stop-import').disabled=false;
 $('#stop-import').textContent='Stop after this page';
 $('#import-status').textContent='Connecting to your website… Keep this tab open while importing.';
 try{
  while(!job.stopped){
   const includeIds=includeMode?[...missingIds].slice(0,30):null;
   const batch=await api(newOnly?'import-wp-new':'import-wp-page',{site:job.site,page,...(includeIds?{include_ids:includeIds}:{})});
   const fingerprint=(batch.post_ids||batch.articles.map(a=>a.id)).join(',');
   const key=(batch.phase||'all')+':'+fingerprint;
   if(fingerprint&&seen.has(key))throw Error('The website returned the same page again.');
   if(fingerprint)seen.add(key);
   count+=batch.articles.length;
   if(newOnly){
    if(batch.phase==='index'){
     (batch.missing_ids||[]).forEach(id=>missingIds.add(id));
     $('#import-status').textContent=`Checking existing article links · page ${page}${batch.total_pages?' of '+batch.total_pages:''}. ${missingIds.size} new articles found. Existing articles are left unchanged.`;
     if(batch.index_done){
      if(!missingIds.size){complete=true;break;}
      includeMode=true;page=1;
     }else page++;
    }else{
     $('#import-status').textContent=`${count} new articles added. Keep this tab open.`;
     if(includeIds){includeIds.forEach(id=>missingIds.delete(id));if(!missingIds.size){complete=true;break;}}
     else if(batch.done){complete=true;break;}
     // Excluding newly saved IDs shifts the result set; always request page 1.
     page=1;
    }
   }else{
    if(batch.total_articles>0){$('#import-progress').max=Math.max(batch.total_articles,count);$('#import-progress').value=count;}
    $('#import-status').textContent=`${count}${batch.total_articles!==null?' of '+batch.total_articles:''} articles imported or refreshed · page ${page}${batch.total_pages?' of '+batch.total_pages:''}. Keep this tab open.`;
    if(batch.done){complete=true;break;}
    page++;
   }
  }
 }catch(error){failure=error;}
 finally{
  bulkImport=null;
  importControls(false);
  $('#stop-import').hidden=true;
  $('#bulk-progress').hidden=true;
  const message=newOnly?(failure?`Import stopped: ${failure.message} ${count} new articles added so far. Saved articles are kept; click Import new articles to retry.`:complete?(count?`Added ${count} new articles. Existing articles were left unchanged.`:'No new articles found. Your library is up to date.'):`Import stopped. ${count} new articles added and kept. Click Import new articles to continue.`):(failure?`Import stopped: ${failure.message} ${count} articles were imported or refreshed. Your saved articles are kept; click Import all to retry.`:complete?`All done! ${count} articles imported or refreshed.`:`Import stopped. ${count} articles imported or refreshed and kept. Click Import all to run again without duplicates.`);
  $('#import-result').textContent=message;
  $('#import-result').className=failure?'error':'hint';
  view='articles';$('#search').value='';
  try{await refresh();}catch(error){toast('Articles were saved. Refresh the browser to reload your library.');}
  if(complete)toast(newOnly?(count?count+' new articles added':'Your article library is up to date'):'All '+count+' articles imported or refreshed');
 }
}
$('#import-new').onclick=()=>action(()=>importAllArticles(true));
$('#import-all').onclick=()=>action(async()=>{$('#stop-import').hidden=false;await importAllArticles()});
$('#stop-import').onclick=stopBulkImport;
$('#import-dialog').addEventListener('cancel',e=>{if(bulkImport){e.preventDefault();stopBulkImport();}});
window.addEventListener('beforeunload',e=>{if(bulkImport){e.preventDefault();e.returnValue='';}});

function seasonRange(season){
 const format=value=>new Date(value+'T12:00:00').toLocaleDateString(undefined,{month:'short',day:'numeric',...(season.annual?{}:{year:'numeric'})});
 return `${format(season.start_date)} – ${format(season.end_date)}${season.annual?' · every year':''}`;
}
function articleBadges(article){
 const tags=(state.seasons||[]).filter(s=>(article.season_ids||[]).includes(s.id));
 const limited=article.limited?`<span class="rule-badge limited" title="${article.annual_used||0} reserved in ${article.annual_year}">Limited · ${article.annual_limit||3}/year</span> `:'';
 return limited+(tags.length?tags.map(s=>`<span class="rule-badge" title="${esc(seasonRange(s))}">${esc(s.name)}</span>`).join(' '):'<span class="rule-badge evergreen">Year-round</span>');
}
function renderArticles(articles){
 const query=$('#search').value.toLowerCase(),filter=$('#article-filter').value;
 const shown=articles.filter(a=>(a.title+' '+a.description).toLowerCase().includes(query)&&(filter==='all'||filter==='limited'&&a.limited||filter==='allowed'&&!a.limited||filter==='seasonal'&&a.season_ids?.length>0));
 $('#content').innerHTML=`<div class="section-bar"><span>${shown.length} articles · ${(articles.filter(a=>a.limited)).length} limited</span><div class="article-actions"><button class="primary" data-import-new>Import new articles</button><button data-act="import">Import options</button></div></div>`+(shown.length?`<div class="article-grid">${shown.map(a=>`<article class="article article-tile">${a.image_url?`<img class="article-photo" src="${esc(safeImage(a.image_url))}" alt="" loading="lazy">`:'<div class="article-placeholder">▤</div>'}<div class="article-copy"><div class="rule-badges">${articleBadges(a)}</div><h3>${esc(a.title)}</h3><p>${esc(a.description.slice(0,160))}</p><div class="article-actions"><button data-rules="${a.id}">Season / limited</button><button data-create="${a.id}" >Create pin</button></div><a class="hint" href="${esc(a.url)}" target="_blank" rel="noreferrer">Read article ↗</a></div></article>`).join('')}</div>`:empty('No matching articles','Import articles or choose another filter.'));
}
function openArticleRules(id){
 const article=state.articles.find(a=>a.id===id);
 $('#rules-article-id').value=id;$('#rules-article-title').textContent=article.title;
 $('#article-limited').checked=article.limited;
 $('#article-annual-limit').value=String(article.annual_limit||3);
 updateArticleLimitControls();
 const seasons=(state.seasons||[]).filter(s=>s.site_id===article.site_id);
 $('#article-season-choices').innerHTML=seasons.length?seasons.map(s=>`<label class="check-label"><input type="checkbox" name="season" value="${s.id}" ${(article.season_ids||[]).includes(s.id)?'checked':''}><span>${esc(s.name)}<small class="hint">${esc(seasonRange(s))}</small></span></label>`).join(''):'<p class="hint">Create a date range in Seasons first, then assign it here.</p>';
 $('#article-rules').showModal();
}
function renderSeasons(){
 const seasons=(state.seasons||[]).filter(s=>s.site_id===site);
 $('#content').innerHTML=`<div class="workspace-banner"><div><strong>Exact dates, checked before export.</strong><p>Assign these tags to articles. Dates include both the start and end day, in New York time (EST/EDT). Manual approval can override these rules for an individual Pin.</p></div></div><div class="season-layout"><div class="panel"><h2 id="season-form-heading">Create a season tag</h2><form id="season-form"><input type="hidden" id="season-id"><label>Season name<input id="season-name" maxlength="80" required placeholder="Christmas recipes"></label><div class="inline"><label>Start date<input type="date" id="season-start" required></label><label>End date<input type="date" id="season-end" required></label></div><label class="check-label"><input type="checkbox" id="season-annual" checked>Repeat this date range every year</label><p class="hint">For yearly tags, only month and day are used. A range such as November 15 to January 5 crosses New Year. Turn repeating off for a specific year’s event.</p><button class="primary" type="submit">Save season</button><button type="button" data-reset-season>Clear</button></form></div><div>${seasons.length?seasons.map(s=>`<div class="panel"><h2>${esc(s.name)}</h2><p>${esc(seasonRange(s))}</p><p class="hint">Assigned to ${state.articles.filter(a=>(a.season_ids||[]).includes(s.id)).length} articles</p><button data-season-edit="${s.id}">Edit range</button></div>`).join(''):empty('Create your first season','For example: Christmas recipes, November 15 through December 25, repeating yearly.')}</div></div><p class="hint">Changing a season rechecks automatic approvals. Your manual approvals are kept. Already uploaded CSVs must be corrected in Pinterest; the app cannot recall them.</p>`;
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
 $('#approve').textContent=csv?'Approve':'Approve & schedule';
 $('#approve').title='Approve and upload; manual approval overrides article season and annual-limit rules';
 const article=state.articles.find(a=>a.id===editing.article_id);
 $('#editor-rule-notice').innerHTML=(article?articleBadges(article):'')+`<p>${csv?'CSV uses the board name and a public image URL. Alt text stays in your local library; Pinterest’s CSV does not include it.':'This is an existing direct-API Pin.'}</p>`;
 if(immutable)$('#editor-rule-notice').innerHTML+='<p>This Pin is locked. Discard its unuploaded batch before editing. Uploaded Pins must be changed in Pinterest.</p>';
 if(editing.policy_warning||editing.rule_error)$('#editor-rule-notice').innerHTML+=`<p>${esc(editing.policy_warning||editing.rule_error)} ${editing.manual_approved_at?'Your manual approval overrides this rule.':'You can still approve this Pin manually.'}</p>`;
}
function renderConnections(){
 const website=state.sites.find(s=>s.id===site);
 $('#content').innerHTML=renderAutoReschedulePanel()+`<div class="panel"><h2>CSV publishing needs no Pinterest token</h2><p>Prepare your Pins, approve them, then open Bulk upload. Download a CSV and upload it in Pinterest → Settings → Import content.</p><p>Images must be public. Use an existing image URL in the editor, or connect WordPress below to upload finished designs.</p></div><div class="panel"><h2>WordPress image hosting</h2><p>Draft artwork stays on your Mac. Click Approve to upload the image to WordPress and mark the Pin Approved. You can also upload an image separately in the editor.</p><p>${state.wp_connected?.[site]?(state.wp_remembered?.[site]?'Connected · remembered securely in macOS Keychain.':'Connected for this session.'):'Connect this website once to upload designs when you choose.'}</p>${state.wp_connection_errors?.[site]?`<p class="error">${esc(state.wp_connection_errors[site])}</p>`:''}${state.wp_connected?.[site]?'<button type="button" id="wp-disconnect">Disconnect & forget connection</button>':'<button type="button" class="primary" data-wp-connect="true">Connect WordPress</button>'}</div><div class="panel"><h2>Add another website</h2><p>Keep Up Cooking and Mia Wanders are already included in the Website menu.</p><form id="site-form"><label>Website name<input id="site-name" required></label><label>Website URL<input id="site-url" type="url" required placeholder="https://your-blog.com"></label><button>Add website</button></form></div><details class="panel"><summary>Advanced: existing direct Pinterest API connection</summary><p>This is for the earlier API workflow, separate from CSV exports. A working publishing token and Pinterest app approval are required.</p><form id="connect-form"><label>Access token<input id="access-token" type="password" autocomplete="off" required></label><button>Connect & load boards</button></form></details><div class="panel"><h2>Back up your library</h2><p>This backup contains all local Pin records. To upload to Pinterest, use a prepared batch from Bulk upload instead.</p><a href="/api/export" download="pins-backup.csv">Download library backup</a></div>`;
}
function renderBulk(){
 if(bulkSite!==site){bulkSelected.clear();bulkSite=site;bulkBatchPage=1;}
 const pins=myPins().filter(p=>p.workflow==='csv'&&['draft','ready'].includes(p.status)).sort((a,b)=>(a.scheduled_at||'').localeCompare(b.scheduled_at||''));
 const eligible=new Set(pins.filter(p=>p.status==='ready'&&!p.csv_error&&!p.rule_error).map(p=>p.id));
 bulkSelected=new Set([...bulkSelected].filter(id=>eligible.has(id)));
 const batches=(state.batches||[]).filter(b=>b.site_id===site).sort((a,b)=>b.created_at.localeCompare(a.created_at));
 $('#content').innerHTML=`<div class="workspace-banner"><div><strong>One CSV. Up to 200 Pins.</strong><p>Approve each Pin first. CSV publish times use Central European time (Europe/Brussels): CET in winter and CEST in summer. The New York editor time is converted automatically, including the calendar date. Manual approvals override article season and annual-limit rules. Required fields, future publish times and image checks still apply.</p></div></div><div class="panel bulk-instructions"><h2>Upload in three steps</h2><ol><li>Select approved Pins and create a batch below.</li><li>Download its CSV and upload it before the first scheduled time in <strong>Pinterest → Settings → Import content → Upload .csv</strong>.</li><li>After Pinterest accepts it, mark that batch as uploaded here.</li></ol><p class="hint">Exporting does not send anything to Pinterest. Keep image URLs accessible through the last scheduled date. Uploaded schedules run on Pinterest even when this Mac is off.</p></div><div class="section-bar"><div><strong id="bulk-count">${bulkSelected.size} / 200 selected</strong><small class="hint">${eligible.size} approved and eligible</small></div><div class="calendar-controls"><button data-select-ready>Select approved (up to 200)</button><button data-clear-selection>Clear</button><button class="primary" id="make-batch" ${bulkSelected.size?'':'disabled'}>Create CSV batch</button>${renderLatestBatchDownload(batches)}<button type="button" data-view="batches">View CSV batches</button><a class="button-link" id="upload-csv-pinterest" href="https://www.pinterest.com/settings/bulk-create-pins/" target="_blank" rel="noopener noreferrer" title="Open Pinterest in a new tab">Upload CSV to Pinterest</a></div></div>${pins.length?`<div class="bulk-table-wrap"><table class="bulk-table"><thead><tr><th scope="col">Select</th><th scope="col">Pin</th><th scope="col">Board</th><th scope="col">CSV publish time (CET/CEST)</th><th scope="col">Readiness</th></tr></thead><tbody>${pins.map(p=>{const error=p.rule_error||p.csv_error;return `<tr><td><input type="checkbox" data-pin-check="${p.id}" aria-label="Select ${esc(p.title)}" ${bulkSelected.has(p.id)?'checked':''} ${eligible.has(p.id)?'':'disabled'}></td><td><button class="text-button" data-edit="${p.id}">${esc(p.title)}</button></td><td>${esc(p.board_name||'Not set')}</td><td>${esc(centralDate(p.scheduled_at))}</td><td>${error?`<span class="error">${esc(error)}</span>`:`<span class="status ${esc(p.status)}">${status(p.status)}</span>`}</td></tr>`;}).join('')}</tbody></table></div>`:empty('No Pins waiting for export','Create a Pin from an article, add its public image, choose a board and time, then approve it.')}`;
}
function renderLatestBatchDownload(batches){
 const latest=batches[0];
 const reason=!latest?'Create a CSV batch first.':latest.status==='void'?'The latest batch was discarded. Create a new batch.':latest.blocked_reason;
 return reason?`<button type="button" id="download-latest-batch" disabled title="${esc(reason)}">Download latest CSV</button>`:`<button type="button" class="button-link" id="download-latest-batch" data-download-batch="${latest.id}" ${batchDownloads.has(latest.id)?'disabled':''} title="Download the latest batch · ${latest.count} Pins · CET/CEST publish times">${batchDownloads.has(latest.id)?'Saving…':'Download latest CSV'}</button>`;
}
const batchDownloads=new Set(),pendingBatchDownloads=new Map();
async function recordBatchDownload(id,receipt){
 await api('batch-downloaded',{id,receipt,saved:true});pendingBatchDownloads.delete(id);await refresh();
}
async function downloadBatch(id){
 if(batchDownloads.has(id))return;
 const batch=state.batches.find(b=>b.id===id);
 if(!batch||batch.status==='void'||batch.blocked_reason)return toast(batch?.blocked_reason||'This CSV is unavailable.');
 batchDownloads.add(id);render();
 const filename='pinterest-'+id.slice(0,12)+'-CET-CEST.csv';let handle=null,writable=null,saved=false;
 try{
  if(typeof window.showSaveFilePicker==='function'){
   try{handle=await window.showSaveFilePicker({suggestedName:filename,types:[{description:'CSV file',accept:{'text/csv':['.csv']}}]});}
   catch(error){if(!['SecurityError','NotSupportedError'].includes(error.name))throw error;}
  }
  const response=await fetch('/api/batch-csv?id='+encodeURIComponent(id),{cache:'no-store'});
  if(!response.ok){const error=await response.json();throw Error(error.error||'CSV download failed');}
  const blob=await response.blob(),length=response.headers.get('Content-Length'),receipt=response.headers.get('X-Download-Receipt');
  if(!receipt||!blob.size||(length!==null&&blob.size!==Number(length)))throw Error('The CSV download was incomplete. Please retry.');
  if(handle){
   writable=await handle.createWritable();await writable.write(blob);await writable.close();writable=null;saved=true;
   pendingBatchDownloads.set(id,receipt);await recordBatchDownload(id,receipt);toast('CSV saved. Download confirmed.');
  }else{
   const url=URL.createObjectURL(blob),link=document.createElement('a');link.href=url;link.download=filename;document.body.appendChild(link);link.click();link.remove();setTimeout(()=>URL.revokeObjectURL(url),60000);
   pendingBatchDownloads.set(id,receipt);toast('CSV received. Click Confirm saved after your browser saves the file.');
  }
 }catch(error){
  if(writable)try{await writable.abort();}catch{}
  toast(error.name==='AbortError'?'Save cancelled. Download was not marked complete.':saved?'CSV saved, but its confirmation could not be recorded. Click Confirm saved to retry.':error.message);
 }finally{batchDownloads.delete(id);render();}
}
async function confirmSavedBatch(id){
 const receipt=pendingBatchDownloads.get(id);if(!receipt||batchDownloads.has(id))return;
 batchDownloads.add(id);render();
 try{await recordBatchDownload(id,receipt);toast('Download confirmed.');}catch(error){toast(error.message);}finally{batchDownloads.delete(id);render();}
}
async function confirmPublishedBatch(id,published){
 try{await api('batch-published',{id,published});await refresh();toast(published?'Publication confirmed by you. Finished images can now be reviewed for WordPress cleanup.':'Publication confirmation cleared.');}
 catch(error){toast(error.message);await refresh();}
}
let pinterestOpening=false;
document.addEventListener('click',async event=>{
 const link=event.target.closest('#upload-csv-pinterest');
 if(!link||!state?.native_browser_links)return;
 event.preventDefault();
 if(pinterestOpening)return;
 pinterestOpening=true;link.setAttribute('aria-busy','true');
 try{await api('open-pinterest-upload',{});}
 catch(error){toast(error.message);}
 finally{pinterestOpening=false;link.removeAttribute('aria-busy');}
});
function renderBatches(){
 if(bulkSite!==site){bulkSite=site;bulkBatchPage=1;}
 const batches=(state.batches||[]).filter(b=>b.site_id===site).sort((a,b)=>b.created_at.localeCompare(a.created_at));
 $('#content').innerHTML=`<div class="section-bar"><p>CSV files use CET/CEST. Confirm publication yourself after every Pin in a batch has published.</p><div class="calendar-controls"><button data-view="bulk">Create CSV batch</button><a class="button-link" id="upload-csv-pinterest" href="https://www.pinterest.com/settings/bulk-create-pins/" target="_blank" rel="noopener noreferrer" title="Open Pinterest in a new tab">Upload CSV to Pinterest</a><button type="button" data-refresh-batches>Refresh</button></div></div>${renderBatchHistory(batches)}`;
}
function renderBatchHistory(batches){
 const pageSize=10,totalPages=Math.max(1,Math.ceil(batches.length/pageSize));
 bulkBatchPage=Math.min(Math.max(1,bulkBatchPage),totalPages);
 const start=(bulkBatchPage-1)*pageSize,visible=batches.slice(start,start+pageSize);
 const rows=visible.map(b=>{
  const pending=pendingBatchDownloads.has(b.id),saving=batchDownloads.has(b.id),published=!!b.published_confirmed_at;
  const downloaded=b.downloaded_at?`<span class="batch-check">✓ Confirmed</span><small>${esc(centralDate(b.downloaded_at))}</small>`:pending?`<button type="button" data-confirm-download="${b.id}" ${saving?'disabled':''}>Confirm saved</button><small>Your browser received the file. Confirm once it is saved on your computer.</small>`:'<span class="hint">Not recorded</span>';
  const publication=published?`<label class="batch-publication"><input type="checkbox" data-batch-published="${b.id}" checked aria-label="Published confirmation for batch ${esc(b.id.slice(0,12))}"> Confirmed by you</label><small>${esc(centralDate(b.published_confirmed_at))}</small>`:b.status==='void'?'<span class="hint">Discarded</span>':`<label class="batch-publication"><input type="checkbox" data-batch-published="${b.id}" ${b.can_confirm_published?'':'disabled'} aria-label="Confirm every Pin in batch ${esc(b.id.slice(0,12))} has published"> Confirm published</label>${!b.can_confirm_published?'<small>Available after the last scheduled time.</small>':''}`;
  return `<tr><td><strong>${b.count} ${b.count===1?'Pin':'Pins'}</strong><small>Created ${esc(centralDate(b.created_at))}</small><small>Batch ${esc(b.id.slice(0,12))}</small>${b.status==='void'?'<span class="hint">Discarded</span>':''}</td><td>${esc(centralDate(b.first_publish_at))}<small>through ${esc(centralDate(b.last_publish_at))}</small><small>${b.elapsed_count} / ${b.count} scheduled times passed</small></td><td>${downloaded}</td><td>${b.status==='uploaded'?'<span class="batch-check">✓ Confirmed</span>':b.status==='prepared'?`<button type="button" data-batch-uploaded="${b.id}">I uploaded this</button>`:'<span class="hint">—</span>'}</td><td>${publication}</td><td><div class="batch-actions">${b.status!=='void'&&!b.blocked_reason?`<button type="button" data-download-batch="${b.id}" ${saving?'disabled':''}>${saving?'Saving…':'Download CSV'}</button>`:''}${b.status==='prepared'?`<button data-batch-void="${b.id}">Discard (not uploaded)</button>`:''}</div>${b.status!=='void'&&b.blocked_reason?`<p class="error">${esc(b.blocked_reason)}</p>`:''}</td></tr>`;
 }).join('');
 const pages=Array.from({length:totalPages},(_,i)=>`<button type="button" data-batch-page="${i+1}" ${bulkBatchPage===i+1?'aria-current="page"':''} aria-label="CSV batches page ${i+1}">${i+1}</button>`).join('');
 const pagination=batches.length>pageSize?`<nav class="batch-pagination" aria-label="CSV batch pages"><span class="hint">${start+1}–${Math.min(start+pageSize,batches.length)} of ${batches.length} batches · Page ${bulkBatchPage} of ${totalPages}</span><div class="batch-page-buttons"><button type="button" data-batch-page="${bulkBatchPage-1}" ${bulkBatchPage===1?'disabled':''}>Previous</button>${pages}<button type="button" data-batch-page="${bulkBatchPage+1}" ${bulkBatchPage===totalPages?'disabled':''}>Next</button></div></nav>`:'';
 return `<section id="csv-batch-history" aria-label="Your CSV batches"><p class="hint">Downloaded means the file save was confirmed. Uploaded and Published are your own confirmations. Publication is never marked automatically; downloading does not publish Pins.</p>${batches.length?`<div class="bulk-table-wrap"><table class="bulk-table batch-table"><thead><tr><th scope="col">Batch</th><th scope="col">Publish dates · CET/CEST</th><th scope="col">Downloaded</th><th scope="col">Uploaded to Pinterest</th><th scope="col">Published</th><th scope="col">Actions</th></tr></thead><tbody>${rows}</tbody></table></div>`:empty('No CSV batches yet','Create your first batch from approved Pins.')} ${pagination}</section>`;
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
 await api('article-policy',{id:$('#rules-article-id').value,limited:$('#article-limited').checked,annual_limit:Number($('#article-annual-limit').value),season_ids:ids});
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
 if(button.dataset.downloadBatch)downloadBatch(button.dataset.downloadBatch);
 if(button.dataset.confirmDownload)confirmSavedBatch(button.dataset.confirmDownload);
 if(button.hasAttribute('data-refresh-batches'))action(refresh);
 if(button.dataset.batchPage){bulkBatchPage=Number(button.dataset.batchPage);renderBatches();$('#csv-batch-history').scrollIntoView({block:'start'});}
 if(button.id==='make-batch')action(async()=>{const result=await api('batch',{site,ids:[...bulkSelected]});bulkSelected.clear();bulkBatchPage=1;view='batches';history.replaceState(null,'','#batches');await refresh();window.scrollTo(0,0);toast(result.count+' Pins saved. Download the CSV from this page.');});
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
   toast(result.warning||'WordPress connected. Click Approve to upload and approve a Pin.');
  }catch(error){$('#wp-connect-error').textContent=error.message;}
 });}
});

$('#convert-csv').onclick=()=>action(async()=>{await save();const id=editing.id;await api('csv-mode',{id});$('#editor').close();await refresh();await edit(id);toast('Converted to CSV. Set a board name and public image before approving.');});

function approvalConnectionReady(pin){
 if(pin.media_url||state.wp_connected?.[pin.site_id])return true;
 openWordpressConnect(pin.site_id);
 toast('Connect WordPress, then click Approve again to upload and approve this Pin.');
 return false;
}
async function approveLibraryPin(id){
 const pin=state.pins.find(p=>p.id===id);
 if(!pin||!approvalEligible(pin))return;
 const missingUploadConfirmed=approvalNeedsUploadReview(pin);
 if(missingUploadConfirmed&&!confirmMissingUpload(pin))return;
 await enqueueApprovals([id],{missingUploadConfirmed});
}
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
 if(button.dataset.approve)approveLibraryPin(button.dataset.approve);
 if(button.hasAttribute('data-approval-shown')){approvalSelected=new Set(JSON.parse($('#approval-controls').dataset.shown||'[]'));render();}
 if(button.hasAttribute('data-approval-clear')){approvalSelected.clear();render();}
 if(button.hasAttribute('data-approval-many'))enqueueApprovals([...approvalSelected]);
 if(button.dataset.cancelApproval)(async()=>{try{const result=await api('approval-cancel',{id:button.dataset.cancelApproval});state.approval_jobs=result.jobs;render();pollApprovals();}catch(error){toast(error.message)}})();
 if(button.dataset.remove)action(()=>removeLibraryPin(button.dataset.remove));
 if(button.dataset.restore)action(async()=>{await api('restore',{id:button.dataset.restore});await refresh();toast('Pin restored. Unexported Pins need approval before publishing.');});
});

document.addEventListener('change',event=>{const input=event.target;if(!input.matches('[data-approval-select]'))return;const id=input.dataset.approvalSelect;if(input.checked&&approvalSelected.size>=200){input.checked=false;toast('Choose up to 200 Pins at a time.');return;}if(input.checked)approvalSelected.add(id);else approvalSelected.delete(id);renderApprovalControls([...document.querySelectorAll('[data-approval-select]')].map(el=>state.pins.find(p=>p.id===el.dataset.approvalSelect)).filter(Boolean));});

const TEMPLATE_PALETTES={forest:['#153e35','#eff6ef'],berry:['#731f42','#fff2f5'],midnight:['#172b4d','#f3f6fc'],terracotta:['#873f2b','#fcf0e5'],gold:['#684719','#fff8df'],plum:['#532d61','#f7effa']};
let templatePhotos=[],templatePhotoSelection=[],templatePhotoRequest=0;
function setupTemplateEditor(keepPhotos=false){
 $('#template-article-url').value=state.articles.find(article=>article.id===editing.article_id)?.url||'';
 let settings={};try{settings=JSON.parse(editing.template_settings||'{}')}catch{}
 if(!keepPhotos){templatePhotoRequest++;templatePhotos=[];$('#template-photo-status').textContent='Loading article photos…';}
 $('#template-style').value=settings.style||'forest';
 const colors=TEMPLATE_PALETTES[settings.style]||TEMPLATE_PALETTES.forest;
 $('#template-ink').value=settings.ink||colors[0];$('#template-paper').value=settings.paper||colors[1];
 $('#template-layout').value=settings.layout||'editorial_photo_hero';
 const displayHeadline=editing.title.length<=40?editing.title:editing.title.slice(0,40).replace(/\s+\S*$/,'');
 setupTextLocations(settings.editorial_text||{},textRoleOptions().find(role=>role.id==='headline')?.limit===100?editing.title:displayHeadline);
 templatePhotoSelection=(settings.sources||[]).map(photo=>photo.url);
 $('#template-photo-slot').value='0';setupLibraryEditor(settings);renderTemplatePhotos();
}
function renderTemplatePhotos(){
 $('#editorial-text-fields').hidden=!textRoleOptions().length;
 updateLibraryControls();
 const slots=templateSlotCount(),slotInput=$('#template-photo-slot'),oldSlot=slotInput.value;slotInput.innerHTML=Array.from({length:slots},(_,i)=>`<option value="${i}">Photo ${i+1}</option>`).join('');slotInput.value=String(Math.min(Number(oldSlot)||0,slots-1));
 const split=twoTemplatePhotos();
 $('#template-photo-slot-field').hidden=!split;
 const slot=split?Number($('#template-photo-slot').value):0;
 $('#template-photo-options').innerHTML=templatePhotos.map((photo,index)=>{
  const selected=templatePhotoSelection[slot]===photo.url;
  return `<button type="button" class="template-photo-choice" data-template-photo="${index}" aria-pressed="${selected}" aria-label="Use ${esc(photo.alt||'article photo '+(index+1))}${split?' as '+('photo '+(slot+1)):''}"><img src="${esc(safeImage(photo.thumbnail_url||photo.url))}" alt="${esc(photo.alt)}" loading="lazy" referrerpolicy="no-referrer"><span>${selected?'✓ ':''}${photo.featured?'Featured photo':'Photo '+(index+1)}</span></button>`;
 }).join('');
 const count=templatePhotoSelection.slice(0,slots).filter(Boolean).length;
 $('#template-photo-selection').textContent=count?(split?count+' of '+slots+' photos selected. Choose a photo slot to change it.':'Photo selected. Apply changes to update the template.'):'Choose a photo, then apply the template.';
 syncPhotoFocus();
}
async function loadTemplatePhotos(force=false){
 const pinId=editing.id,articleId=editing.article_id,request=++templatePhotoRequest;
 $('#template-photo-status').textContent='Loading article photos…';$('#refresh-template-photos').disabled=true;
 try{
  const result=await api('article-photos?article='+encodeURIComponent(articleId)+(force?'&refresh=1':''));
  if(editing.id!==pinId||request!==templatePhotoRequest)return;
  templatePhotos=result.photos;
  if(!templatePhotoSelection.length&&templatePhotos.length)templatePhotoSelection=[templatePhotos[0].url];
  fillAvailablePhotoSlots();
  $('#template-photo-status').textContent=result.warning||templatePhotos.length+' photos from the linked article';renderTemplatePhotos();
 }catch(error){if(editing.id===pinId&&request===templatePhotoRequest)$('#template-photo-status').textContent='Could not load photos. '+error.message+' Try Refresh photos.';}
 finally{if(editing.id===pinId&&request===templatePhotoRequest)$('#refresh-template-photos').disabled=false;}
}
$('#template-style').onchange=()=>{const colors=TEMPLATE_PALETTES[$('#template-style').value];if(colors){$('#template-ink').value=colors[0];$('#template-paper').value=colors[1];}queueTextPreview();};
for(const id of ['template-ink','template-paper'])$('#'+id).oninput=()=>{$('#template-style').value='custom';queueTextPreview();};
$('#template-layout').onchange=()=>{if(templateTextPreview)textPositionReset=true;fillAvailablePhotoSlots();renderTemplatePhotos();queueTextPreview();};
$('#template-photo-slot').onchange=renderTemplatePhotos;
$('#refresh-template-photos').onclick=()=>loadTemplatePhotos(true);
$('#template-photo-options').onclick=event=>{const button=event.target.closest('[data-template-photo]');if(!button||$('#template-tools').disabled)return;const slot=twoTemplatePhotos()?Number($('#template-photo-slot').value):0;templatePhotoSelection[slot]=templatePhotos[Number(button.dataset.templatePhoto)].url;libraryPhotoFocus[slot]=undefined;renderTemplatePhotos();queueTextPreview();};

function updateArticleLimitControls(){
 const article=state.articles.find(a=>a.id===$('#rules-article-id').value);
 const limited=$('#article-limited').checked,used=article?.annual_used||0;
 $('#article-annual-limit-field').hidden=!limited;$('#article-annual-limit').disabled=!limited;
 $('#article-limit-usage').textContent=limited?`${used} ${used===1?'Pin':'Pins'} already reserved or published in ${article?.annual_year||new Date().toLocaleDateString('en-CA',{timeZone:SCHEDULE_ZONE,year:'numeric'})}. Maximum ${$('#article-annual-limit').value} for this URL.`:'';
}
$('#article-limited').onchange=updateArticleLimitControls;
$('#article-annual-limit').onchange=updateArticleLimitControls;

let templateTextPreview=null,textPreviewRequest=0,textPreviewTimer=null,textPositionReset=false;
function templatePayload(){
 const result={style:$('#template-style').value,ink:$('#template-ink').value,paper:$('#template-paper').value,layout:$('#template-layout').value,photos:templatePhotoSelection.filter(Boolean).slice(0,templateSlotCount())};
 if(textPositionReset)result.text_position=null;else if(templateTextPreview)result.text_position={...(templateTextPreview.group_position||templateTextPreview.position)};
 addLibraryPayload(result);
 return result;
}
function resetTextPreview(){
 textPreviewRequest++;clearTimeout(textPreviewTimer);templateTextPreview=null;textPositionReset=false;
 $('#preview').classList.remove('text-editing','photo-drag-enabled');$('#text-position-controls').hidden=true;$('#center-title').hidden=true;$('#move-title').textContent='Move title';
}
function positionTitle(x,y){
 if(!templateTextPreview)return;
 const p=templateTextPreview;
 const bounds=p.position_bounds||{left:0,top:0,right:p.canvas_width-p.width,bottom:p.canvas_height-p.height};
 p.position={x:Math.max(bounds.left,Math.min(bounds.right,x)),y:Math.max(bounds.top,Math.min(bounds.bottom,y))};
 $('#title-y').disabled=bounds.top===bounds.bottom;
 const title=$('#movable-title');if(!title)return;
 title.style.left=(p.position.x/p.canvas_width*100)+'%';title.style.top=(p.position.y/p.canvas_height*100)+'%';
 $('#title-x').value=(p.position.x/p.canvas_width*100).toFixed(1);$('#title-y').value=(p.position.y/p.canvas_height*100).toFixed(1);
 $('#title-x').max=(bounds.right/p.canvas_width*100).toFixed(1);$('#title-y').max=(bounds.bottom/p.canvas_height*100).toFixed(1);$('#title-x').min=(bounds.left/p.canvas_width*100).toFixed(1);$('#title-y').min=(bounds.top/p.canvas_height*100).toFixed(1);
 title.setAttribute('aria-label','Move Pin title. Horizontal '+$('#title-x').value+' percent, vertical '+$('#title-y').value+' percent. Use arrow keys to move.');
}
async function loadTextPreview(){
 if(!editing||$('#template-tools').disabled)return;
 const id=editing.id,request=++textPreviewRequest,payload=templatePayload();
 setCanvasStatus('Rendering preview…');
 $('#move-title').disabled=true;
 try{
  const result=await api('template-preview',{id,...payload,interactive:true,title:$('#title').value,link:$('#link').value});
  if(request!==textPreviewRequest||editing.id!==id||!$('#editor').open)return;
  templateTextPreview=result;textPositionReset=false;$('#preview').style.aspectRatio=result.canvas_width+' / '+result.canvas_height;$('#preview').classList.add('text-editing');
  setCanvasStatus('');
  if(result.layers){
   $('#preview').innerHTML=`<img class="template-preview-base" src="${esc(result.base_data)}" alt="" draggable="false">`;
   $('#text-position-controls').hidden=true;$('#center-title').hidden=true;
   renderDesignLayers(result);return;
  }
  $('#preview').innerHTML=`<img class="template-preview-base" src="${esc(result.base_data)}" alt="" draggable="false"><div id="movable-title" class="movable-title" role="button" tabindex="0" style="width:${result.width/result.canvas_width*100}%;height:${result.height/result.canvas_height*100}%"><img src="${esc(result.text_data)}" alt="${esc($('#title').value)}" draggable="false"></div>`;
  $('#text-position-controls').hidden=false;$('#center-title').hidden=false;$('#move-title').textContent='Refresh movable preview';positionTitle(result.position.x,result.position.y);
  const title=$('#movable-title');
  title.onpointerdown=event=>{
   if(event.button!==0)return;event.preventDefault();title.focus();
   const bounds=$('#preview').getBoundingClientRect();
   // Keep client coordinates separate from the title's canvas coordinates.
   const clientX=event.clientX,clientY=event.clientY,origin={...templateTextPreview.position};
   title.setPointerCapture(event.pointerId);title.classList.add('dragging');
   title.onpointermove=move=>{if(move.pointerId===event.pointerId)positionTitle(origin.x+(move.clientX-clientX)/bounds.width*result.canvas_width,origin.y+(move.clientY-clientY)/bounds.height*result.canvas_height);};
   const finish=()=>{title.onpointermove=null;title.classList.remove('dragging');};title.onpointerup=finish;title.onpointercancel=finish;title.onlostpointercapture=finish;
  };
  title.onkeydown=event=>{const step=event.shiftKey?10:1,delta={ArrowLeft:[-step,0],ArrowRight:[step,0],ArrowUp:[0,-step],ArrowDown:[0,step]}[event.key];if(delta){event.preventDefault();positionTitle(templateTextPreview.position.x+delta[0],templateTextPreview.position.y+delta[1]);}};
 }catch(error){
  if(request===textPreviewRequest&&editing.id===id)setCanvasStatus(error.message);
 }finally{if(request===textPreviewRequest&&editing.id===id)updateImageHosting();}
}
function queueTextPreview(){
 if(!editing||!$('#editor').open||$('#template-tools').disabled||!templatePhotoSelection.some(Boolean))return;
 clearTimeout(textPreviewTimer);textPreviewRequest++;
 textPreviewTimer=setTimeout(()=>{if($('#editor').open&&!action.running)loadTextPreview();},420);
}
$('#move-title').onclick=()=>action(loadTextPreview);
$('#center-title').onclick=()=>{if(templateTextPreview)positionTitle(templateTextPreview.default_position.x,templateTextPreview.default_position.y);};
for(const id of ['title-x','title-y'])$('#'+id).oninput=()=>{
 if(!templateTextPreview)return;
 const x=Number($('#title-x').value),y=Number($('#title-y').value);
 if(Number.isFinite(x)&&Number.isFinite(y))positionTitle(x/100*templateTextPreview.canvas_width,y/100*templateTextPreview.canvas_height);
};
$('#title').addEventListener('input',queueTextPreview);

for(const field of ['eyebrow','headline','subhead','caption'])$('#editorial-'+field).addEventListener('input',queueTextPreview);

function twoTemplatePhotos(){return templateSlotCount()>1;}

let cleanupPreview=null,cleanupSelected=new Set(),cleanupSite=null,cleanupLoading=false;
const cleanupRunning=j=>['queued','checking','deleting'].includes(j.status);
function cleanupJobs(){return (state?.cleanup_jobs||[]).filter(j=>j.site_id===cleanupSite)}
function cleanupItemBlocked(item){return cleanupJobs().some(j=>j.wp_media_id===item.media_id&&j.media_url===item.media_url&&(cleanupRunning(j)||j.status==='deleted'))}
async function openWordpressCleanup(){
 cleanupSite=site;cleanupSelected.clear();cleanupPreview=null;
 $('#wp-cleanup-title').textContent='Clean up WordPress · '+(state.sites.find(s=>s.id===cleanupSite)?.name||cleanupSite);
 $('#wp-cleanup-dialog').showModal();await loadWordpressCleanup();
}
async function loadWordpressCleanup(){
 if(cleanupLoading)return;cleanupLoading=true;$('#wp-cleanup-list').innerHTML='<p class="hint">Finding finished Pin uploads…</p>';$('#wp-cleanup-error').textContent='';$('#wp-cleanup-delete').disabled=true;
 try{
  const result=await api('wp-cleanup?site='+encodeURIComponent(cleanupSite));cleanupPreview=result;
  state.cleanup_jobs=[...(state.cleanup_jobs||[]).filter(j=>j.site_id!==cleanupSite),...result.jobs];
  cleanupSelected=new Set(result.candidates.slice(0,200).map(p=>p.media_id));
  $('#wp-cleanup-published').checked=false;
  $('#wp-cleanup-list').innerHTML=result.candidates.length?result.candidates.map(item=>`<label class="cleanup-image"><input type="checkbox" data-cleanup-image="${esc(item.media_id)}" ${cleanupSelected.has(item.media_id)?'checked':''}><img src="/images/${encodeURIComponent(item.image)}" alt="" loading="lazy"><span><strong>${esc(item.title)}</strong><small>${item.pin_count} ${item.pin_count===1?'Pin':'Pins'} · last publish time ${esc(date(item.last_publish_at))}</small><small>${item.requires_confirmation?'CSV uploaded · confirm publication before cleanup':'Publication already confirmed'}</small></span></label>`).join(''):'<p class="hint">No finished Pin uploads are available for cleanup. Drafts, future Pins and CSVs not marked uploaded keep their images online.</p>';
  $('#wp-cleanup-summary').textContent=`${result.candidates.length} ${result.candidates.length===1?'image':'images'} available${result.blocked_count?` · ${result.blocked_count} kept for other Pins or unfinished schedules`:''}`;
  renderCleanupProgress();
 }catch(error){$('#wp-cleanup-error').textContent=error.message;$('#wp-cleanup-list').innerHTML='';}
 finally{cleanupLoading=false;updateCleanupSelection();pollApprovals();}
}
function updateCleanupSelection(){
 if(!cleanupPreview)return;
 for(const item of cleanupPreview.candidates){
  const blocked=cleanupItemBlocked(item),input=document.querySelector(`[data-cleanup-image="${item.media_id}"]`);
  if(blocked)cleanupSelected.delete(item.media_id);
  if(input){input.disabled=blocked;input.checked=cleanupSelected.has(item.media_id);input.closest('label').classList.toggle('cleanup-done',blocked);}
 }
 const selected=cleanupPreview.candidates.filter(p=>cleanupSelected.has(p.media_id));
 const requires=selected.some(p=>p.requires_confirmation),connected=!!state.wp_connected?.[cleanupSite];
 $('#wp-cleanup-confirmation').hidden=!requires;
 $('#wp-cleanup-connect').hidden=connected;
 $('#wp-cleanup-delete').textContent=`Permanently remove ${selected.length} ${selected.length===1?'image':'images'} from WordPress`;
 $('#wp-cleanup-delete').disabled=cleanupLoading||!selected.length||!connected||(requires&&!$('#wp-cleanup-published').checked);
}
function renderCleanupProgress(){
 const active=(state?.cleanup_jobs||[]).filter(cleanupRunning).length;
 $('#wp-cleanup').textContent=active?`WordPress cleanup (${active})`:'Clean up WordPress';
 if(!$('#wp-cleanup-dialog').open)return;
 const jobs=cleanupJobs(),labels={queued:'Queued',checking:'Checking WordPress…',deleting:'Removing…',deleted:'Removed · local design saved',failed:'Needs review',cancelled:'Cancelled'};
 const recent=[...jobs.filter(cleanupRunning),...jobs.filter(j=>!cleanupRunning(j)).slice(0,10)];
 $('#wp-cleanup-progress').innerHTML=recent.length?`<h3>Cleanup progress</h3>${recent.map(j=>`<div class="cleanup-job"><div><strong>${esc(j.title)}</strong><small>${esc(labels[j.status]||j.status)}</small>${j.error?`<p class="error">${esc(j.error)}</p>`:''}</div>${j.status==='queued'?`<button type="button" data-cancel-cleanup="${j.id}">Cancel</button>`:''}</div>`).join('')}`:'';
 updateCleanupSelection();
}
async function startWordpressCleanup(){
 if($('#wp-cleanup-delete').disabled||!cleanupSelected.size)return;
 const ids=[...cleanupSelected];cleanupLoading=true;updateCleanupSelection();$('#wp-cleanup-error').textContent='';
 try{
  const result=await api('wp-cleanup',{site:cleanupSite,ids,confirm_delete:true,published_confirmed:$('#wp-cleanup-published').checked});
  state.cleanup_jobs=result.jobs;cleanupSelected.clear();$('#wp-cleanup-published').checked=false;renderCleanupProgress();pollApprovals();
  toast(`${result.queued} ${result.queued===1?'image':'images'} queued for WordPress cleanup. Your local designs stay saved.`);
 }catch(error){$('#wp-cleanup-error').textContent=error.message;}
 finally{cleanupLoading=false;updateCleanupSelection();}
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button||!state)return;
 if(button.id==='wp-cleanup')openWordpressCleanup();
 if(button.id==='wp-cleanup-refresh')loadWordpressCleanup();
 if(button.id==='wp-cleanup-all'&&cleanupPreview){cleanupSelected=new Set(cleanupPreview.candidates.filter(p=>!cleanupItemBlocked(p)).slice(0,200).map(p=>p.media_id));updateCleanupSelection();}
 if(button.id==='wp-cleanup-clear'){cleanupSelected.clear();updateCleanupSelection();}
 if(button.id==='wp-cleanup-delete')startWordpressCleanup();
 if(button.id==='wp-cleanup-connect'){$('#wp-cleanup-dialog').close();openWordpressConnect(cleanupSite);}
 if(button.dataset.cancelCleanup)(async()=>{try{const result=await api('wp-cleanup-cancel',{id:button.dataset.cancelCleanup});state.cleanup_jobs=result.jobs;renderCleanupProgress();pollApprovals();}catch(error){$('#wp-cleanup-error').textContent=error.message;}})();
});
document.addEventListener('change',event=>{
 const input=event.target;
 if(input.matches('[data-cleanup-image]')){
  if(input.checked&&cleanupSelected.size>=200){input.checked=false;toast('Choose up to 200 images at a time.');return;}
  if(input.checked)cleanupSelected.add(input.dataset.cleanupImage);else cleanupSelected.delete(input.dataset.cleanupImage);
  updateCleanupSelection();
 }
 if(input.id==='wp-cleanup-published')updateCleanupSelection();
});

function renderAutoReschedulePanel(){
 const enabled=!!state.auto_reschedule?.enabled?.[site];
 const blocked=myPins().filter(p=>p.auto_reschedule_blocked);
 const recent=(state.auto_reschedule?.recent||[]).filter(e=>e.site_id===site).slice(0,3);
 return `<section class="panel auto-reschedule-panel" aria-label="Automatic rescheduling"><div class="auto-reschedule-heading"><div><h2>Automatic rescheduling <span class="status ${enabled?'ready':'draft'}">${enabled?'On':'Off'}</span></h2><p>Move overdue local Pins to suitable later days in the same New York month. Checks run on startup and every minute while Pin Studio is running.</p></div><div class="auto-reschedule-actions"><button type="button" data-toggle-auto-reschedule>${enabled?'Turn off':'Turn on'}</button><button type="button" data-reschedule-now ${enabled?'':'disabled'}>Move overdue Pins now</button></div></div><p class="hint">6 PM–5 AM the next morning Central European time (CET/CEST) · up to 22 Pins per New York day · at least two days and 48 hours between the same URL. Your existing manual approval exceptions are kept. Exported CSVs and Pins uploaded to Pinterest keep their dates.</p>${blocked.length?`<p class="error">${blocked.length} ${blocked.length===1?'Pin needs':'Pins need'} a date because no suitable slot remains in its month.</p><button type="button" data-view="queue" data-filter="attention">Review Pins</button>`:''}${recent.length?`<details class="auto-reschedule-history"><summary>Recent automatic moves</summary>${recent.map(e=>`<p><strong>${esc(myPins().find(p=>p.id===e.pin_id)?.title||'Pin')}</strong><br>${esc(date(e.from_at))} → ${esc(date(e.to_at))}</p>`).join('')}</details>`:''}</section>`;
}
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button||!state)return;
 if(button.hasAttribute('data-toggle-auto-reschedule'))action(async()=>{
  const enabled=!state.auto_reschedule?.enabled?.[site];
  const result=await api('auto-reschedule',{site,enabled});await refresh();
  toast(enabled?`Automatic rescheduling is on.${result.moves.length?' '+result.moves.length+' overdue Pins moved.':''}`:'Automatic rescheduling is off.');
 });
 if(button.hasAttribute('data-reschedule-now'))action(async()=>{
  const result=await api('reschedule-now',{site});await refresh();
  toast(result.moves.length?`${result.moves.length} overdue ${result.moves.length===1?'Pin moved':'Pins moved'} to future dates.`:result.blocked.length?'No suitable dates remain in the month. Review the affected Pins.':'No overdue local Pins need moving.');
 });
});

document.addEventListener('change',event=>{const input=event.target;if(!input.matches('[data-batch-published]'))return;input.disabled=true;confirmPublishedBatch(input.dataset.batchPublished,input.checked);});
