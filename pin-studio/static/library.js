let libraryCatalog=[],librarySite='',libraryFilter='all',libraryRequest=0,libraryPreviewArticle='';
let pendingLibraryTemplate=null,activeLibraryTemplate='',templateDirty=false,libraryPhotoFocus=[];

function syncReferenceLayouts(){
 const group=$('#reference-layout-options');
 const selected=$('#template-layout').value;
 group.replaceChildren(...(state.reference_layouts||[]).map(layout=>{
  const option=new Option(layout.label,layout.value);
  option.dataset.slots=layout.slots;
  return option;
 }));
 if(selected)$('#template-layout').value=selected;
}
function isReferenceLayout(layout){
 return /^library_(travel|food)_/.test(layout||'');
}
function templateSlotCount(){
 const input=$('#template-layout'),layout=input.value;
 const referenceSlots=input.selectedOptions[0]?.dataset.slots;
 if(referenceSlots)return Number(referenceSlots);
 if(['library_upper_pair','library_lower_pair'].includes(layout))return 3;
 return ['split','editorial_photo_duo','library_duo','library_arches','library_circle'].includes(layout)?2:1;
}
function libraryLayout(){return $('#template-layout').value.startsWith('library_')}
function fillAvailablePhotoSlots(){
 for(let index=0;index<templateSlotCount();index++){
  if(!templatePhotoSelection[index])templatePhotoSelection[index]=templatePhotos[index]?.url||templatePhotoSelection[0];
 }
}
async function loadLibrary(force=false){
 const selectedSite=site;
 if(!force&&librarySite===selectedSite&&libraryCatalog.length)return libraryCatalog;
 const result=await api('templates?site='+encodeURIComponent(selectedSite));
 if(site!==selectedSite)return [];
 if(librarySite!==selectedSite)libraryPreviewArticle='';libraryCatalog=result.templates;librarySite=selectedSite;
 return libraryCatalog;
}
function libraryCards(items,inEditor=false){
 const recommended=site==='KUC'?'food':'travel';
 const visible=items.filter(t=>libraryFilter==='all'||libraryFilter==='saved'&&!t.builtin||t.category===libraryFilter)
  .sort((a,b)=>Number(b.category===recommended)-Number(a.category===recommended));
 return visible.length?visible.map(t=>`<article class="library-card"><button type="button" class="library-card-preview${t.aspect_ratio==='9/16'?' reference-card-preview':''}" data-use-library="${esc(t.id)}" aria-label="Use ${esc(t.name)}"><img src="/api/template-thumbnail?site=${encodeURIComponent(site)}&amp;id=${encodeURIComponent(t.id)}${libraryPreviewArticle?'&amp;article='+encodeURIComponent(libraryPreviewArticle):''}" alt="${esc(t.name)} template preview with sample wording" loading="lazy"></button><div class="library-card-copy"><span class="library-tag">${t.builtin?'Starter template':'My saved template'} · ${esc(t.category)}</span><h3>${esc(t.name)}</h3><p>${esc(t.description||'Your saved colors, layout and typography.')}</p><small>Up to ${t.photo_count} article ${t.photo_count===1?'photo':'photos'} · editable text &amp; colors</small><div class="library-card-buttons"><button type="button" class="primary" data-use-library="${esc(t.id)}">${inEditor?'Choose design':'Use template'}</button>${t.builtin?'':`<button type="button" data-archive-template="${esc(t.id)}">Archive</button>`}</div></div></article>`).join(''):empty('No templates in this view','Try another category, or save a design from the Pin editor.');
}
function filterOptions(){return [['all','All templates'],['food','Food & recipes'],['travel','Travel & destinations'],['saved','My saved templates']].map(([value,label])=>`<option value="${value}" ${value===libraryFilter?'selected':''}>${label}</option>`).join('')}
async function renderTemplateLibrary(){
 const request=++libraryRequest,selectedSite=site;
 $('#content').innerHTML='<div class="panel"><p>Opening your template library…</p></div>';
 try{
  const items=await loadLibrary();
  if(request!==libraryRequest||view!=='templates'||selectedSite!==site)return;
  $('#content').innerHTML=`<div class="library-intro"><div><span class="eyebrow">A STARTING POINT FOR EVERY STORY</span><h2>Same style. Your next article.</h2><p>Choose a template, pick an article, then change the words, colors and photos. Save a design you love to build your own collection.</p><p class="hint">The travel and recipe previews use the original example photos. Choose an article to see how its photos fit each design.</p></div><div class="library-filters"><label>Show<select id="library-filter">${filterOptions()}</select></label><label>Preview with article<select id="library-preview-article"><option value="">Reference examples</option>${state.articles.filter(a=>a.site_id===site).map(a=>`<option value="${esc(a.id)}" ${a.id===libraryPreviewArticle?'selected':''}>${esc(a.title)}</option>`).join('')}</select></label></div></div><div class="template-library-grid">${libraryCards(items)}</div>`;
 }catch(error){if(view==='templates')$('#content').innerHTML=empty('Could not open templates',esc(error.message),'Try again','retry-library');}
}
async function openLibraryPicker(){
 $('#template-picker-grid').innerHTML='<p>Loading templates…</p>';
 $('#template-picker-filter').value=libraryFilter;
 $('#template-picker').showModal();
 try{$('#template-picker-grid').innerHTML=libraryCards(await loadLibrary(),true)}
 catch(error){$('#template-picker-grid').textContent=error.message}
}
function setupLibraryEditor(settings){
 activeLibraryTemplate=settings.template_id||'';templateDirty=false;
 libraryPhotoFocus=(settings.sources||[]).map(photo=>photo.focus);
 resetEditorLayers(settings);
 const typography=settings.typography||{};
 $('#library-font').value=typography.family||'editorial';$('#library-align').value=typography.align||'center';
 $('#library-size').value=String(Math.round((typography.scale||1)*100));$('#library-uppercase').checked=!!typography.uppercase;
 $('#library-motif').value=settings.motif||'rules';$('#library-accent').value=settings.accent||'#aa6937';
 const savedHeadline=settings.editorial_text?.headline;
 $('#editorial-headline').maxLength=libraryLayout()?100:40;
 if(libraryLayout()&&savedHeadline===undefined)$('#editorial-headline').value=editing.title;
 updateLibraryControls();
}
function updateLibraryControls(){
 const enabled=libraryLayout();$('#library-design-controls').hidden=!enabled;$('#library-photo-focus').hidden=!enabled;
 $('#library-motif-field').hidden=isReferenceLayout($('#template-layout').value);
 $('#editorial-headline').maxLength=enabled?100:40;$('#editorial-subhead').maxLength=enabled?100:80;
 $('#library-size-label').textContent=$('#library-size').value+'%';
 const item=libraryCatalog.find(t=>t.id===activeLibraryTemplate);
 $('#chosen-template-name').textContent=item?'Using '+item.name:enabled?'Custom editable library design':'';
 $('#save-as-template').disabled=$('#template-tools').disabled||!editing?.template_settings&&!enabled;
 if(templateTextPreview?.position_bounds?.top===templateTextPreview?.position_bounds?.bottom&&templateTextPreview?.position_bounds)$('#title-y').disabled=true;
}
function syncPhotoFocus(){
 syncCanvasTools();
 if(!libraryLayout())return;
 const slot=Number($('#template-photo-slot').value)||0;
 const focus=libraryPhotoFocus[slot]||{x:.5,y:.5,zoom:1};
 $('#photo-focus-x').value=String(Math.round(focus.x*100));$('#photo-focus-y').value=String(Math.round(focus.y*100));
 $('#photo-zoom').value=String(Math.round(focus.zoom*100));$('#photo-zoom-label').textContent=$('#photo-zoom').value+'%';
}
function addLibraryPayload(result){
 if(activeLibraryTemplate&&libraryCatalog.find(t=>t.id===activeLibraryTemplate)?.settings.layout===result.layout)result.template_id=activeLibraryTemplate;
 const roles=textRoleOptions();
 const roleIds=new Set(roles.map(role=>role.id));
 const copy=editorialValues();
 result.editorial_text=Object.fromEntries(roles.filter(role=>!role.auto).map(role=>[role.id,copy[role.id]]));
 result.text_layers=Object.fromEntries(Object.entries(editorLayerSettings).filter(([role])=>roleIds.has(role)));
 result.text_runs=Object.fromEntries(Object.entries(editorTextRuns).filter(([role])=>roleIds.has(role)));
 if(!libraryLayout())return;
 result.accent=$('#library-accent').value;result.motif=$('#library-motif').value;
 result.typography={family:$('#library-font').value,scale:Number($('#library-size').value)/100,align:$('#library-align').value,uppercase:$('#library-uppercase').checked};
 result.photo_slot_focus=libraryPhotoFocus.slice(0,templateSlotCount());
}
async function selectLibraryTemplate(id){
 const items=await loadLibrary(),item=items.find(t=>t.id===id);
 if(!item)throw Error('This template is no longer available. Refresh the library.');
 const settings=item.settings;
 activeLibraryTemplate=id;
 $('#template-layout').value=settings.layout;$('#template-style').value=settings.style||'custom';
 resetEditorLayers(settings);
 $('#template-ink').value=settings.ink;$('#template-paper').value=settings.paper;
 const typography=settings.typography||{};
 $('#library-font').value=typography.family||'editorial';$('#library-align').value=typography.align||'center';
 $('#library-size').value=String(Math.round((typography.scale||1)*100));$('#library-uppercase').checked=!!typography.uppercase;
 $('#library-accent').value=settings.accent||settings.ink;$('#library-motif').value=settings.motif||'rules';
 if(!editing.template_settings) setEditorialValue('headline', editing.title.slice(0,textRoleOptions().find(role=>role.id==='headline')?.limit || 100));
 syncLayerInspector();
 fillAvailablePhotoSlots();
 textPositionReset=true;templateDirty=true;renderTemplatePhotos();
 if($('#template-picker').open)$('#template-picker').close();
 await loadTextPreview();toast('Edit the words and photos, then Save draft.');
}
$('#browse-templates').onclick=()=>openLibraryPicker();
$('#template-picker-filter').onchange=event=>{libraryFilter=event.target.value;$('#template-picker-grid').innerHTML=libraryCards(libraryCatalog,true)};
$('#save-as-template').onclick=()=>{
 $('#template-save-name').value='';$('#template-save-description').value='';
 $('#template-save-category').value=site==='KUC'?'food':'travel';$('#template-save-dialog').showModal();
};
$('#template-save-form').onsubmit=event=>{
 event.preventDefault();action(async()=>{
  if(templateDirty||!editing.template_settings)await save();
  const item=await api('template-save',{pin_id:editing.id,name:$('#template-save-name').value,category:$('#template-save-category').value,description:$('#template-save-description').value});
  await loadLibrary(true);$('#template-save-dialog').close();toast('Saved '+item.name+' to your template library.');
 });
};
$('#template-tools').addEventListener('input',event=>{
 if(event.target.id.startsWith('layer-')||event.target.id.startsWith('inline-')||event.target.id==='template-photo-slot')return;
 templateDirty=true;
 if(event.target.id.startsWith('photo-')){
  const slot=Number($('#template-photo-slot').value)||0;
  if(templatePhotoSelection[slot])libraryPhotoFocus[slot]={x:Number($('#photo-focus-x').value)/100,y:Number($('#photo-focus-y').value)/100,zoom:Number($('#photo-zoom').value)/100};
 }
 updateLibraryControls();$('#photo-zoom-label').textContent=$('#photo-zoom').value+'%';queueTextPreview();
});
$('#template-tools').addEventListener('change',event=>{
 if(event.target.id==='template-photo-slot'||event.target.id.startsWith('layer-')||event.target.id.startsWith('inline-'))return;
 templateDirty=true;
 if(event.target.id==='template-layout'){activeLibraryTemplate='';resetEditorLayers();}
 updateLibraryControls();queueTextPreview();
});
document.addEventListener('change',event=>{if(event.target.id==='library-filter'){libraryFilter=event.target.value;renderTemplateLibrary()}if(event.target.id==='library-preview-article'){libraryPreviewArticle=event.target.value;renderTemplateLibrary()}});
document.addEventListener('click',event=>{
 const button=event.target.closest('button');if(!button||!state)return;
 if(button.dataset.templatePhoto!==undefined)templateDirty=true;
 if(button.dataset.act==='retry-library')renderTemplateLibrary();
 if(button.dataset.useLibrary)action(async()=>{
  if($('#editor').open){await selectLibraryTemplate(button.dataset.useLibrary);return;}
  pendingLibraryTemplate=button.dataset.useLibrary;chooseArticle();
 });
 if(button.dataset.archiveTemplate)action(async()=>{
  await api('template-archive',{id:button.dataset.archiveTemplate,site});await loadLibrary(true);
  if($('#template-picker').open)$('#template-picker-grid').innerHTML=libraryCards(libraryCatalog,true);
  else renderTemplateLibrary();toast('Template archived. Pins using it stay editable.');
 });
});

$('#create-dialog').addEventListener('close',()=>{pendingLibraryTemplate=null});
