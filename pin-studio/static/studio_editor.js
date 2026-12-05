// Inspector navigation and direct manipulation of the rendered design.
let editorTab = 'design';
let editorLayerSettings = {};
let editorTextRuns = {};
let extraEditorText = {};
const layerLabels = {eyebrow:'Small heading',headline:'Headline',subhead:'Subtitle',caption:'Caption'};
const canvas = $('#preview');
const editorTabs = [...document.querySelectorAll('[data-editor-tab]')];

function textRoleOptions() {
 return state?.template_text_roles?.[$('#template-layout').value] || [];
}

function currentTextRole() {
 return $('#layer-role').value;
}

function editorialValues() {
 const website = state?.sites.find(site => site.id === editing?.site_id);
 let brand = '';
 if (website) {
  try { brand = new URL(website.url).hostname.replace(/^www\./i, '').toUpperCase(); } catch {}
 }
 return Object.fromEntries(textRoleOptions().map(({id,auto}) => [
  id, auto ? brand : ($('#editorial-'+id)?.value ?? extraEditorText[id] ?? ''),
 ]));
}

function setEditorialValue(role, copy) {
 const field = $('#editorial-'+role);
 if (field) field.value = copy;
 else extraEditorText[role] = copy;
}

function setupTextLocations(copy = {}, headline = '') {
 extraEditorText = {};
 for (const role of Object.keys(layerLabels)) setEditorialValue(role, copy[role] ?? (role === 'headline' ? headline : ''));
 for (const field of textRoleOptions()) {
  if (!field.auto && !(field.id in layerLabels)) setEditorialValue(field.id, copy[field.id] ?? '');
 }
}

function syncTextLocations() {
 const input = $('#layer-role');
 const roles = textRoleOptions();
 const signature = JSON.stringify(roles);
 if (input.dataset.roles === signature) return;
 const previous = input.value;
 input.replaceChildren(...roles.map(role => new Option(role.label,role.id)));
 input.dataset.roles = signature;
 input.value = roles.some(role => role.id === previous) ? previous : 'headline';
}

function showEditorTab(name, focus = false, renderPreview = true) {
 editorTab = name;
 $('#editor').dataset.editorMode = name;
 for (const tab of editorTabs) {
  const selected = tab.dataset.editorTab === name;
  tab.setAttribute('aria-selected', String(selected));
  tab.tabIndex = selected ? 0 : -1;
  if (selected && focus) tab.focus();
 }
 for (const panel of document.querySelectorAll('[data-editor-panel]')) {
  panel.hidden = panel.dataset.editorPanel !== name;
 }
 syncCanvasTools();
 if (renderPreview && (name === 'text' || name === 'photos') && !templateTextPreview) queueTextPreview();
}

for (const tab of editorTabs) {
 tab.addEventListener('click', () => showEditorTab(tab.dataset.editorTab));
 tab.addEventListener('keydown', event => {
  const index = editorTabs.indexOf(tab);
  const next = {
   ArrowLeft: (index + editorTabs.length - 1) % editorTabs.length,
   ArrowRight: (index + 1) % editorTabs.length,
   Home: 0,
   End: editorTabs.length - 1,
  }[event.key];
  if (next === undefined) return;
  event.preventDefault();
  showEditorTab(editorTabs[next].dataset.editorTab, true);
 });
}

$('#pin-form').addEventListener('invalid', event => {
 const panel = event.target.closest('[data-editor-panel]');
 if (panel?.hidden) showEditorTab(panel.dataset.editorPanel, false, false);
}, true);

function setCanvasStatus(message) {
 $('#editor-live-status').textContent = message;
}

function setupDesignEditor() {
 $('#canvas-zoom').value = '1';
 canvas.style.setProperty('--canvas-zoom', '1');
 $('#layer-role').value = 'headline';
 syncLayerInspector();
 setCanvasStatus('');
 showEditorTab('design', false, false);
}

$('#canvas-zoom').onchange = event => {
 canvas.style.setProperty('--canvas-zoom', event.target.value);
};
$('#preview-design').onclick = () => action(loadTextPreview);

function resetEditorLayers(settings = {}) {
 editorLayerSettings = structuredClone(settings.text_layers || {});
 editorTextRuns = structuredClone(settings.text_runs || {});
 if (settings.site_brand && settings.site_brand !== editorialValues().site_name) delete editorTextRuns.site_name;
 syncTextLocations();
 syncLayerInspector();
}

function layerChanges(role) {
 return editorLayerSettings[role] || {};
}

function syncLayerInspector() {
 syncTextLocations();
 $('#layer-controls').hidden = !textRoleOptions().length;
 if (!textRoleOptions().length) return;
 const role = $('#layer-role').value;
 const entry = layerChanges(role);
 const defaults = templateTextPreview?.layer_defaults?.[role];
 $('#layer-font').value = entry.font || 'reference';
 $('#layer-alignment').value = entry.align || 'reference';
 $('#layer-size').value = String(Math.round((entry.scale || 1) * 100));
 $('#layer-size-output').textContent = $('#layer-size').value + '%';
 $('#layer-color').value = entry.color || defaults?.color || $('#template-ink').value;
 $('#layer-x').value = String(Math.round(entry.x || 0));
 $('#layer-y').value = String(Math.round(entry.y || 0));
 markSelectedLayer();
 if (typeof syncInlineEditor === 'function') syncInlineEditor();
}

function markSelectedLayer() {
 const role = $('#layer-role').value;
 for (const node of canvas.querySelectorAll('.design-layer')) {
  node.setAttribute('aria-pressed', String(editorTab === 'text' && node.dataset.layerRole === role));
 }
}

function syncCanvasTools() {
 const canEdit = !$('#template-tools').disabled;
 const hasSource = templatePhotoSelection.some(Boolean) || !!editing?.template_settings;
 $('#preview-design').disabled = !canEdit || !hasSource;
 const canCrop = canEdit && libraryLayout() && !!templatePhotoSelection[Number($('#template-photo-slot').value)];
 $('#photo-reset').disabled = !canCrop;
 $('#photo-swap').hidden = !libraryLayout() || templateSlotCount() < 2;
 $('#photo-swap').disabled = !canCrop || templatePhotoSelection.filter(Boolean).length < 2;
 canvas.classList.toggle('photo-drag-enabled', canCrop && editorTab === 'photos' && canvas.classList.contains('text-editing'));
 for (const node of canvas.querySelectorAll('.design-layer')) {
  node.tabIndex = canEdit && editorTab !== 'photos' ? 0 : -1;
  node.disabled = !canEdit || editorTab === 'photos';
 }
 markSelectedLayer();
}

$('#layer-role').onchange = syncLayerInspector;

const layerControls = {
 'layer-font': ['font', value => value === 'reference' ? undefined : value],
 'layer-alignment': ['align', value => value === 'reference' ? undefined : value],
 'layer-size': ['scale', value => Number(value) / 100],
 'layer-color': ['color', value => value],
 'layer-x': ['x', Number],
 'layer-y': ['y', Number],
};

function writeLayerChanges(role, values) {
 const next = {...layerChanges(role)};
 for (const [key, value] of Object.entries(values)) {
  if (value === undefined) delete next[key];
  else next[key] = value;
 }
 editorLayerSettings[role] = next;
 templateDirty = true;
}

for (const [id, [key, convert]] of Object.entries(layerControls)) {
 $('#'+id).addEventListener('input', event => {
  const input = event.target;
  if (input.type === 'number' && (input.value === '' || !input.validity.valid)) return;
  writeLayerChanges($('#layer-role').value, {[key]:convert(input.value)});
  if (id === 'layer-size') $('#layer-size-output').textContent = input.value + '%';
  queueTextPreview();
 });
}

$('#layer-reset').onclick = () => {
 delete editorLayerSettings[$('#layer-role').value];
 templateDirty = true;
 syncLayerInspector();
 queueTextPreview();
};

function paintLayerPosition(button, result, x, y) {
 button.style.left = (x / result.canvas_width * 100) + '%';
 button.style.top = (y / result.canvas_height * 100) + '%';
}

function clamp(value, lower, upper) {
 return Math.min(upper, Math.max(lower, value));
}

function renderDesignLayers(result) {
 for (const item of result.layers) {
  const button = document.createElement('button');
  button.type = 'button';
  button.className = 'design-layer';
  button.dataset.layerRole = item.role;
  const label = textRoleOptions().find(role => role.id === item.role)?.label || item.role;
  button.setAttribute('aria-label', 'Edit and move ' + label.toLowerCase());
  button.style.width = (item.width / result.canvas_width * 100) + '%';
  button.style.height = (item.height / result.canvas_height * 100) + '%';
  const image = new Image();
  image.src = item.image;
  image.alt = '';
  image.draggable = false;
  button.append(image);
  canvas.append(button);
  let x = item.x, y = item.y;
  const select = () => {
   $('#layer-role').value = item.role;
   showEditorTab('text', false, false);
   syncLayerInspector();
  };
  const place = (left, top) => {
   x = clamp(Math.round(left), 0, result.canvas_width - item.width);
   y = clamp(Math.round(top), 0, result.canvas_height - item.height);
   writeLayerChanges(item.role, {x: item.offset_x + x - item.x, y: item.offset_y + y - item.y});
   paintLayerPosition(button, result, x, y);
   syncLayerInspector();
  };
  paintLayerPosition(button, result, x, y);
  button.onclick = select;
  button.onpointerdown = event => {
   if (event.button !== 0 || button.disabled) return;
   event.preventDefault();
   clearTimeout(textPreviewTimer);
   textPreviewRequest++;
   select();
   button.focus();
   const bounds = canvas.getBoundingClientRect();
   const startX = x, startY = y;
   const pointerX = event.clientX, pointerY = event.clientY;
   let moved = false;
   button.classList.add('dragging');
   button.setPointerCapture(event.pointerId);
   button.onpointermove = move => {
    const dx = (move.clientX - pointerX) * result.canvas_width / bounds.width;
    const dy = (move.clientY - pointerY) * result.canvas_height / bounds.height;
    if (Math.abs(dx) + Math.abs(dy) < 2 && !moved) return;
    moved = true;
    place(startX + dx, startY + dy);
   };
   const finish = () => {
    button.onpointermove = null;
    button.classList.remove('dragging');
    if (moved) queueTextPreview();
   };
   button.onpointerup = finish;
   button.onlostpointercapture = finish;
  };
  button.onkeydown = event => {
   const delta = {ArrowLeft:[-1,0],ArrowRight:[1,0],ArrowUp:[0,-1],ArrowDown:[0,1]}[event.key];
   if (!delta) return;
   event.preventDefault();
   select();
   const step = event.shiftKey ? 10 : 1;
   place(x + delta[0] * step, y + delta[1] * step);
  };
 }
 syncCanvasTools();
 syncLayerInspector();
}

function currentCropSlot() {
 return Number($('#template-photo-slot').value) || 0;
}

$('#photo-reset').onclick = () => {
 libraryPhotoFocus[currentCropSlot()] = {x:.5,y:.5,zoom:1};
 syncPhotoFocus();
 templateDirty = true;
 queueTextPreview();
};

$('#photo-swap').onclick = () => {
 const a = currentCropSlot(), b = (a + 1) % templateSlotCount();
 if (!templatePhotoSelection[a] || !templatePhotoSelection[b]) return;
 [templatePhotoSelection[a],templatePhotoSelection[b]] = [templatePhotoSelection[b],templatePhotoSelection[a]];
 [libraryPhotoFocus[a],libraryPhotoFocus[b]] = [libraryPhotoFocus[b],libraryPhotoFocus[a]];
 templateDirty = true;
 renderTemplatePhotos();
 queueTextPreview();
};

canvas.addEventListener('pointerdown', event => {
 if (event.button !== 0 || !canvas.classList.contains('photo-drag-enabled')) return;
 event.preventDefault();
 clearTimeout(textPreviewTimer);
 textPreviewRequest++;
 const cropSlot = currentCropSlot(), bounds = canvas.getBoundingClientRect();
 const start = {...(libraryPhotoFocus[cropSlot] || {x:.5,y:.5,zoom:1})};
 const pointerX = event.clientX, pointerY = event.clientY;
 canvas.setPointerCapture(event.pointerId);
 canvas.onpointermove = move => {
  const x = clamp(start.x - (move.clientX - pointerX) / bounds.width, 0, 1);
  const y = clamp(start.y - (move.clientY - pointerY) / bounds.height, 0, 1);
  libraryPhotoFocus[cropSlot] = {...start,x,y};
  syncPhotoFocus();
  templateDirty = true;
 };
 const finish = () => {
  canvas.onpointermove = null;
  queueTextPreview();
 };
 canvas.onpointerup = finish;
 canvas.onlostpointercapture = finish;
});
