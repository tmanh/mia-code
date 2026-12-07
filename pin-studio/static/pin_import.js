// Recognize finished artwork, prepare required fields, then approve as a batch.
let pinImportItems=[],pinImportSite='',pinImportBusy=false,pinImportPhase='',pinImportStop=false,pinImportSequence=0,pinImportGeneration=0,pinImportLastAction='';
function clearPinImport(){
 pinImportGeneration++;pinImportLastAction='';
 for(const item of pinImportItems)if(item.preview)URL.revokeObjectURL(item.preview);
 pinImportItems=[];$('#pin-import-files').value='';$('#pin-import-items').replaceChildren();
}
function openPinImport(){
 if(!state||pinImportBusy)return;
 document.querySelectorAll('dialog[open]').forEach(dialog=>dialog.close());clearPinImport();pinImportSite=site;
 $('#pin-import-site').textContent='Importing into '+state.sites.find(website=>website.id===site).name;
 $('#pin-import-articles').innerHTML=state.articles.filter(article=>article.site_id===site).map(article=>`<option value="${esc(article.url)}" label="${esc(article.title)}"></option>`).join('');
 const boards=[...new Set([...state.pins,...(state.removed_pins||[])].filter(pin=>pin.site_id===site&&pin.board_name).map(pin=>pin.board_name))].sort();
 $('#pin-import-boards').innerHTML=boards.map(board=>`<option value="${esc(board)}"></option>`).join('');
 $('#pin-import-message').textContent='Choose your images. We’ll fill in the details automatically.';
 updatePinImportControls();$('#pin-import-dialog').showModal();
}
function pinImportArticle(value){
 const key=value=>{try{const url=new URL(value);return url.hostname.replace(/^www\./,'')+url.pathname.replace(/\/$/,'')+url.search;}catch{return '';}};
 const wanted=key(value);return wanted?state.articles.find(article=>article.site_id===pinImportSite&&key(article.url)===wanted):null;
}
function pinImportReady(item){return !item.result&&!item.preparing&&!item.autoPending&&!item.fileError&&item.article&&!item.reviewNeeded&&item.fields.title?.trim()&&item.fields.title.trim().length<=100;}
function pinImportApprovalReady(item){
 const job=item.result?approvalJob(item.result.pin.id):null;
 if(job?.status==='uncertain')return false;
 if(item.approvalAccepted&&job?.status!=='failed'||item.result?.pin.removed_at)return false;
 const fields=item.result?.pin||item.fields;
 if(item.result&&!['draft','failed','missed'].includes(fields.status))return false;
 return (item.result||pinImportReady(item))&&fields.board_name?.trim()&&fields.scheduled_at&&new Date(fields.scheduled_at)>new Date();
}
function pinImportOutcome(item){
 const id=item.result?.pin.id,pin=(id&&[...state.pins,...(state.removed_pins||[])].find(pin=>pin.id===id))||item.result?.pin,job=id?approvalJob(id):null;
 if(pin?.status==='ready'&&pin.media_url)return {kind:'uploaded',message:'Uploaded to WordPress and approved.'};
 if(job&&['queued','uploading'].includes(job.status))return {kind:'queued',message:job.status==='uploading'?'Uploading to WordPress…':'Queued for WordPress upload and approval.'};
 if(job&&['failed','uncertain'].includes(job.status))return {kind:'error',message:job.error||'Approval needs review.'};
 if(item.approvalAccepted)return {kind:'queued',message:'Queued for approval · WordPress upload runs in the background.'};
 if(pin&&(pin.removed_at||['ready','exported','uploaded','published','scheduled'].includes(pin.status)))return {kind:'existing',message:pin.removed_at?'Already in Removed · skipped.':'Already in your library · no duplicate upload.'};
 if(item.uploading)return {kind:'checking',message:'Saving image…'};
 if(item.preparing)return {kind:'checking',message:'Reading the artwork and filling in details…'};
 if(item.fileError||item.error)return {kind:'error',message:item.fileError||item.error};
 if(item.autoPending)return {kind:'checking',message:'Waiting to read this image…'};
 if(!item.article||item.reviewNeeded)return {kind:'match',message:item.article?'Check this article match, then click Use this article.':'Choose the article for this image.'};
 const fields=pin||item.fields;
 if(!fields.title?.trim())return {kind:'title',message:'Enter a Pin title.'};
 if(!fields.board_name?.trim())return {kind:'board',message:'Choose a Pinterest board. The other details are filled in.'};
 if(!fields.scheduled_at)return {kind:'date',message:'No suitable publish slot found. Save a draft to review its date and article rules.'};
 if(new Date(fields.scheduled_at)<=new Date())return {kind:'date',message:'The publish time has passed. Review this Pin’s date before approval.'};
 return pin?{kind:'draft',message:'Saved locally as a draft.'}:{kind:'ready',message:'Details filled in · ready to approve.'};
}
function pinImportStatus(item){return pinImportOutcome(item).message;}
function pinImportSummary(){
 const labels={uploaded:'uploaded and approved',queued:'queued',ready:'ready to approve',draft:'saved as drafts',existing:'already in the library',checking:'being checked',match:'need article confirmation',board:'need a board',date:'need a publish date',title:'need a title',error:'need attention'},counts={};
 const outcomes=pinImportItems.map(item=>({item,...pinImportOutcome(item)}));
 for(const outcome of outcomes)counts[outcome.kind]=(counts[outcome.kind]||0)+1;
 const text=pinImportItems.length?pinImportItems.length+' selected · '+Object.entries(labels).filter(([kind])=>counts[kind]).map(([kind,label])=>counts[kind]+' '+label).join(' · '):'';
 return {text,outcomes,issues:outcomes.filter(outcome=>['match','board','date','title','error'].includes(outcome.kind))};
}
function updatePinImportSummary(){
 const summary=pinImportSummary();$('#pin-import-summary').textContent=summary.text;
 $('#pin-import-attention').hidden=!summary.issues.length;
 $('#pin-import-attention-heading').textContent=summary.issues.length+' '+(summary.issues.length===1?'image needs':'images need')+' attention';
 $('#pin-import-issues').innerHTML=summary.issues.map(({item,message})=>`<li><button type="button" class="text-button" data-import-jump="${item.id}">${esc(item.file.name)} — ${esc(message)}</button></li>`).join('');
 if(pinImportLastAction&&!pinImportBusy)$('#pin-import-message').textContent=summary.text;
}

function updatePinImportControls(){
 const ready=pinImportItems.filter(pinImportApprovalReady).length,drafts=pinImportItems.filter(pinImportReady).length;
 $('#pin-import-submit').disabled=pinImportBusy||!ready;
 $('#pin-import-submit').textContent=pinImportBusy?(pinImportPhase==='prepare'?'Filling details…':'Saving imports…'):(ready?`Approve ${ready} of ${pinImportItems.length}`:'Approve imports');
 $('#pin-import-save').disabled=pinImportBusy||!drafts;
 $('#pin-import-prepare').hidden=!pinImportItems.some(item=>item.autoPending&&!item.fileError);$('#pin-import-prepare').disabled=pinImportBusy;
 $('#pin-import-files').disabled=pinImportBusy;$('#site').disabled=pinImportBusy||!!bulkImport;
 $('#pin-import-cancel').textContent=pinImportBusy?'Stop after this image':'Close';
 for(const item of pinImportItems){
  const row=$('#pin-import-item-'+item.id);if(!row)continue;
  row.querySelectorAll('input,textarea,button').forEach(input=>input.disabled=pinImportBusy||item.preparing||!!item.result);
  row.querySelector('[data-import-confirm]').hidden=!item.article||!item.reviewNeeded;
  const status=row.querySelector('[data-import-status]');status.textContent=pinImportStatus(item);status.className=['error','match','board','date','title'].includes(pinImportOutcome(item).kind)?'error':'hint';
 }
 updatePinImportSummary();
}
function renderPinImport(){
 $('#pin-import-items').innerHTML=pinImportItems.map(item=>`<section class="pin-import-item" id="pin-import-item-${item.id}">
  <div class="pin-import-art">${item.preview?`<img src="${esc(item.preview)}" alt="Preview of ${esc(item.file.name)}">`:''}<small>${esc(item.file.name)}</small></div>
  <div class="pin-import-copy"><label>Article URL<input type="url" list="pin-import-articles" data-import-article="${item.id}" value="${esc(item.articleUrl)}" placeholder="Matching the article automatically…" autocomplete="off"></label>
  <button type="button" class="editor-compact" data-import-confirm="${item.id}" hidden>Use this article</button>
  <label>Pin title<input data-import-field="title" data-import-item="${item.id}" maxlength="100" value="${esc(item.fields.title||'')}" placeholder="Filled automatically"></label>
  <label>Pinterest board<input list="pin-import-boards" data-import-field="board_name" data-import-item="${item.id}" maxlength="300" value="${esc(item.fields.board_name||'')}" placeholder="Chosen from your saved boards"></label>
  <label>Publish time (CET/CEST)<input readonly value="${esc(item.fields.publish_label||'Choosing an available time…')}"></label>
  <details><summary>Pin details</summary><label>Description<textarea data-import-field="description" data-import-item="${item.id}" maxlength="500">${esc(item.fields.description||'')}</textarea></label><label>Alt text<textarea data-import-field="alt_text" data-import-item="${item.id}" maxlength="500">${esc(item.fields.alt_text||'')}</textarea></label><label>Keywords<input data-import-field="keywords" data-import-item="${item.id}" maxlength="2000" value="${esc(item.fields.keywords||'')}"></label></details>
  <p data-import-status role="status"></p><button type="button" class="editor-compact" data-import-remove="${item.id}">Remove image</button></div>
 </section>`).join('');updatePinImportControls();
}
function pinImportData(file){return new Promise((resolve,reject)=>{
 const reader=new FileReader();reader.onload=()=>resolve(reader.result.split(',')[1]);reader.onerror=()=>reject(Error('Could not read this image. Choose the file again.'));reader.readAsDataURL(file);
});}
async function preparePinImportItem(item,articleId=null){
 const generation=pinImportGeneration;item.preparing=true;item.error='';updatePinImportControls();
 try{
  const reserved=pinImportItems.filter(other=>other!==item&&other.article&&other.fields.scheduled_at).map(other=>({article:other.article.id,scheduled_at:other.fields.scheduled_at}));
  const result=await api('analyze-pin-image',{site:pinImportSite,data:await pinImportData(item.file),filename:item.file.name,reserved,...(articleId?{article:articleId}:{})});
  if(generation!==pinImportGeneration)return;
  item.article=result.article;item.articleUrl=result.article?.url||'';item.reviewNeeded=!result.matched;
  for(const [field,value] of Object.entries(result.fields||{}))if(!item.edited.has(field))item.fields[field]=value;
  if(!item.article)item.error=result.warning||'Choose an article for this image.';
  item.autoPending=false;
 }catch(error){if(generation===pinImportGeneration){item.error=error.message;item.autoPending=false;}}
 finally{if(generation===pinImportGeneration){item.preparing=false;renderPinImport();}}
}
async function preparePinImports(){
 if(pinImportBusy)return;pinImportBusy=true;pinImportPhase='prepare';pinImportStop=false;updatePinImportControls();
 try{
  for(const item of pinImportItems.filter(item=>item.autoPending&&!item.fileError)){
   if(pinImportStop)break;await preparePinImportItem(item);
  }
 }finally{
  pinImportBusy=false;pinImportPhase='';updatePinImportControls();
  const ready=pinImportItems.filter(pinImportApprovalReady).length;
  $('#pin-import-message').textContent=`${ready} ${ready===1?'image is':'images are'} ready. Review the filled details, then approve the imports.`;
 }
}
$('#import-pins').onclick=openPinImport;
$('#pin-import-files').onchange=async event=>{
 pinImportLastAction='';
 for(const file of event.target.files){
  if(pinImportItems.some(item=>item.file.name===file.name&&item.file.size===file.size&&item.file.lastModified===file.lastModified))continue;
  const fileError=file.size>15_000_000?'Choose an image under 15 MB.':!(/\.(png|jpe?g|webp)$/i.test(file.name))?'Choose a PNG, JPG or WebP image.':'';
  pinImportItems.push({id:++pinImportSequence,file,preview:fileError?'':URL.createObjectURL(file),fileError,articleUrl:'',article:null,fields:{},edited:new Set(),reviewNeeded:true,autoPending:true,preparing:false,error:'',result:null,approvalAccepted:false});
 }
 renderPinImport();await preparePinImports();
};
$('#pin-import-prepare').onclick=preparePinImports;
$('#pin-import-items').addEventListener('input',event=>{
 const input=event.target,id=input.dataset.importArticle||input.dataset.importItem,item=pinImportItems.find(item=>String(item.id)===id);if(!item)return;
 item.error='';
 if(input.hasAttribute('data-import-article')){
  item.articleUrl=input.value;item.article=pinImportArticle(input.value);item.reviewNeeded=!item.article;
  if(item.article)preparePinImportItem(item,item.article.id);
 }else if(input.dataset.importField){item.fields[input.dataset.importField]=input.value;item.edited.add(input.dataset.importField);}
 updatePinImportControls();
});
$('#pin-import-issues').addEventListener('click',event=>{
 const button=event.target.closest('[data-import-jump]');if(!button)return;
 const row=$('#pin-import-item-'+button.dataset.importJump);row?.scrollIntoView({block:'center',behavior:matchMedia('(prefers-reduced-motion: reduce)').matches?'auto':'smooth'});
 row?.querySelector('input:not(:disabled)')?.focus({preventScroll:true});
});
$('#pin-import-items').addEventListener('click',event=>{
 const confirm=event.target.closest('[data-import-confirm]');
 if(confirm){const item=pinImportItems.find(item=>String(item.id)===confirm.dataset.importConfirm);if(item?.article){item.reviewNeeded=false;item.error='';updatePinImportControls();}return;}
 const button=event.target.closest('[data-import-remove]');if(!button||pinImportBusy)return;
 const item=pinImportItems.find(item=>String(item.id)===button.dataset.importRemove);
 if(item?.preview)URL.revokeObjectURL(item.preview);pinImportItems=pinImportItems.filter(item=>item!==item);renderPinImport();
});
function closePinImport(){
 if(pinImportBusy){pinImportStop=true;$('#pin-import-message').textContent='Stopping after the current image…';return;}
 $('#pin-import-dialog').close();clearPinImport();
}
$('#pin-import-close').onclick=closePinImport;$('#pin-import-cancel').onclick=closePinImport;
$('#pin-import-dialog').addEventListener('cancel',event=>{event.preventDefault();closePinImport();});
window.addEventListener('beforeunload',event=>{if(pinImportBusy||pinImportItems.some(item=>item.preparing)){event.preventDefault();event.returnValue='';}});
async function savePinImports(approve){
 if(pinImportBusy)return;
 const pending=pinImportItems.filter(approve?pinImportApprovalReady:pinImportReady);if(!pending.length)return;
 pinImportBusy=true;pinImportPhase='import';pinImportStop=false;let added=0,duplicates=0,failed=0,queued=0,processed=0;
 const approvalItems=[];updatePinImportControls();
 try{
  for(const item of pending){
   if(pinImportStop)break;
   item.uploading=true;item.error='';updatePinImportControls();$('#pin-import-message').textContent=`Preparing image ${processed+1} of ${pending.length}…`;
   try{
    if(!item.result){item.result=await api('import-pin-image',{site:pinImportSite,article:item.article.id,...item.fields,title:item.fields.title.trim(),auto_fill:true,data:await pinImportData(item.file)});if(item.result.duplicate)duplicates++;else added++;}
    if(approve&&pinImportApprovalReady(item))approvalItems.push(item);
    else if(approve&&!item.result.pin.removed_at&&['draft','failed','missed'].includes(item.result.pin.status))item.error='Saved as a draft. Review its board and publish time in the Pin library.';
   }catch(error){item.error=error.message+' You can retry this image.';failed++;}
   finally{item.uploading=false;processed++;updatePinImportControls();}
  }
  // Queue once all local imports are saved. WordPress uploads run separately,
  // so one upload cannot hold up importing the next image.
  const uniqueApprovalItems=[...new Map(approvalItems.map(item=>[item.result.pin.id,item])).values()];
  for(let start=0;start<uniqueApprovalItems.length;start+=200){
   const group=uniqueApprovalItems.slice(start,start+200),result=await api('approval-queue',{ids:group.map(item=>item.result.pin.id)}),accepted=new Set(result.accepted);
   queued+=accepted.size;const groupIds=new Set(group.map(item=>item.result.pin.id));
   for(const item of approvalItems.filter(item=>groupIds.has(item.result.pin.id))){if(accepted.has(item.result.pin.id))item.approvalAccepted=true;else item.error=result.failures.find(failure=>failure.id===item.result.pin.id)?.error||'Approval needs review.';}
  }
  view='queue';filter='all';$('#search').value='';history.replaceState(null,'','#queue');
  try{await refresh();}catch{toast('Saved imports are kept. Reload Pin Studio to see your library.');}
 }catch(error){for(const item of approvalItems.filter(item=>!item.approvalAccepted))item.error='Could not confirm approval. '+error.message;failed++;try{await refresh();}catch{}}
 finally{
  pinImportBusy=false;pinImportPhase='';pinImportLastAction=approve?'approve':'save';updatePinImportControls();
 }
}
$('#pin-import-submit').onclick=()=>savePinImports(true);$('#pin-import-save').onclick=()=>savePinImports(false);
