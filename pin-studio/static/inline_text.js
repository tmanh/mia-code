// Keep native text entry and a separate, persistable set of character styles.
const inlineCopy = $('#inline-copy');
const inlineTools = $('#inline-tools');
const inlineProperties = ['font', 'scale', 'color', 'bold', 'italic'];
const inlineMixed = Symbol('mixed formatting');
let inlineRole = '';
let inlineBeforeEdit = null;
let lastInlineSelection = null;

function codePointOffset(text, offset) {
 return [...text.slice(0, offset)].length;
}

function expandInlineStyles(length, runs) {
 const styles = new Array(length).fill(null);
 for (const run of runs || []) {
  const style = {};
  for (const key of inlineProperties) {
   if (run[key] !== undefined) style[key] = run[key];
  }
  styles.fill(style, Math.max(0, run.start), Math.min(length, run.end));
 }
 return styles;
}

function stylesMatch(first, second) {
 return inlineProperties.every(key => first?.[key] === second?.[key]);
}

function collapseInlineStyles(styles) {
 const runs = [];
 for (let index = 0; index < styles.length; index++) {
  const style = styles[index];
  if (!style || !inlineProperties.some(property => style[property] !== undefined)) continue;
  const previous = runs[runs.length - 1];
  if (previous?.end === index && stylesMatch(previous, style)) previous.end++;
  else runs.push({start: index, end: index + 1, ...style});
 }
 return runs;
}

function inlineSelection(live = false) {
 if (!live && document.activeElement !== inlineCopy &&
     lastInlineSelection?.role === inlineRole && lastInlineSelection.text === inlineCopy.value) {
  return lastInlineSelection;
 }
 const start = codePointOffset(inlineCopy.value, inlineCopy.selectionStart);
 const end = codePointOffset(inlineCopy.value, inlineCopy.selectionEnd);
 return {start, end};
}

function rememberInlineSelection() {
 lastInlineSelection = {role: inlineRole, text: inlineCopy.value, ...inlineSelection(true)};
}

function updatedInlineStyles(oldText, newText, oldRuns, before, cursor) {
 const beforeChars = [...oldText];
 const afterChars = [...newText];
 const oldStyles = expandInlineStyles(beforeChars.length, oldRuns);
 let start = 0;
 let oldEnd = beforeChars.length;
 let newEnd = afterChars.length;
 if (before && before.text === oldText) {
  // Use the caret to disambiguate edits in repeated letters or words.
  start = Math.min(before.start, cursor);
  newEnd = cursor;
  oldEnd = newEnd + beforeChars.length - afterChars.length;
  if (oldEnd < start ||
      beforeChars.slice(0, start).join('') !== afterChars.slice(0, start).join('') ||
      beforeChars.slice(oldEnd).join('') !== afterChars.slice(newEnd).join('')) {
   start = 0;
   oldEnd = beforeChars.length;
   newEnd = afterChars.length;
  }
 }
 if (start === 0 && oldEnd === beforeChars.length && newEnd === afterChars.length) {
  while (start < oldEnd && start < newEnd && beforeChars[start] === afterChars[start]) start++;
  while (oldEnd > start && newEnd > start && beforeChars[oldEnd - 1] === afterChars[newEnd - 1]) {
   oldEnd--;
   newEnd--;
  }
 }
 const inherit = oldEnd > start ? oldStyles[start] : oldStyles[start - 1];
 const inserted = afterChars.slice(start, newEnd).map(character => character === '\n' ? null : inherit);
 return collapseInlineStyles([...oldStyles.slice(0, start), ...inserted, ...oldStyles.slice(oldEnd)]);
}

function selectedStyle(styles, property, fallback) {
 const choices = styles.map(style => style?.[property] ?? fallback);
 return choices.every(value => value === choices[0]) ? choices[0] : inlineMixed;
}

function inlineBaseStyle(role) {
 const box = layerChanges(role);
 const defaults = templateTextPreview?.layer_defaults?.[role];
 const font = box.font || defaults?.font || 'serif';
 return {
  font,
  color: box.color || defaults?.color || $('#layer-color').value,
 };
}

function inlineFontHasStyle(font, style) {
 const styles = {
  bold: ['display', 'bold', 'serif_bold', 'times_bold', 'bodoni', 'sans', 'script_heavy'],
  italic: ['italic', 'bodoni_italic', 'script', 'script_heavy'],
 };
 return styles[style].includes(font);
}

function selectedFontStyle(styles, property, baseFont) {
 const values = styles.map(style => style?.[property] ??
  inlineFontHasStyle(style?.font || baseFont, property));
 return values.every(value => value === values[0]) ? values[0] : inlineMixed;
}

function updateInlineToolbar() {
 const {start, end} = inlineSelection();
 const characters = [...inlineCopy.value];
 const selected = characters.slice(start, end);
 const styles = expandInlineStyles(characters.length, editorTextRuns[inlineRole])
  .slice(start, end).filter((_, index) => selected[index] !== '\n');
 const hasSelection = styles.length > 0;
 inlineTools.disabled = !hasSelection || $('#template-tools').disabled;
 const status = $('#inline-selection-status');
 const sample = $('#inline-selection-sample');
 if (!hasSelection) {
  if (status.textContent !== 'Select text to change its formatting.') {
   status.textContent = 'Select text to change its formatting.';
  }
  sample.hidden = true;
  $('#inline-font').value = 'reference';
  $('#inline-size').value = '100';
  $('#inline-bold').setAttribute('aria-pressed', 'false');
  $('#inline-italic').setAttribute('aria-pressed', 'false');
  return;
 }
 const base = inlineBaseStyle(inlineRole);
 const fontChoice = selectedStyle(styles, 'font', 'reference');
 const color = selectedStyle(styles, 'color', base.color);
 const scale = selectedStyle(styles, 'scale', 1);
 const bold = selectedFontStyle(styles, 'bold', base.font);
 const italic = selectedFontStyle(styles, 'italic', base.font);
 const mixed = [fontChoice, color, scale, bold, italic].includes(inlineMixed);
 $('#inline-font').value = fontChoice === inlineMixed ? 'mixed' : fontChoice;
 if (document.activeElement !== $('#inline-size')) {
  $('#inline-size').value = scale === inlineMixed ? '' : String(Math.round(scale * 100));
 }
 if (document.activeElement !== $('#inline-color')) {
  $('#inline-color').value = color === inlineMixed ? base.color : color;
 }
 $('#inline-bold').setAttribute('aria-pressed', bold === inlineMixed ? 'mixed' : String(bold));
 $('#inline-italic').setAttribute('aria-pressed', italic === inlineMixed ? 'mixed' : String(italic));
 const statusText = (end - start) + (end - start === 1 ? ' character' : ' characters') +
  ' selected' + (mixed ? ' · mixed formatting' : '');
 if (status.textContent !== statusText) status.textContent = statusText;

 const fontFamilies = {
  display: 'Didot, Georgia, serif', bodoni: '"Bodoni 72", Didot, Georgia, serif',
  bodoni_italic: '"Bodoni 72", Didot, Georgia, serif', times_bold: '"Times New Roman", serif',
  sans: 'Arial, sans-serif', sans_light: 'Arial, sans-serif',
  script: '"Snell Roundhand", cursive', script_heavy: '"Brush Script MT", cursive',
 };
 sample.hidden = mixed;
 if (!mixed) {
  sample.textContent = selected.slice(0, 40).join('') + (selected.length > 40 ? '…' : '');
  sample.style.color = color;
  sample.style.fontFamily = fontFamilies[fontChoice === 'reference' ? base.font : fontChoice] || 'Georgia, serif';
  sample.style.fontWeight = bold ? '700' : '400';
  sample.style.fontStyle = italic ? 'italic' : 'normal';
  sample.style.fontSize = (16 * scale) + 'px';
 }
}

function syncInlineEditor() {
 const locations = textRoleOptions();
 const role = currentTextRole();
 const location = locations.find(item => item.id === role);
 $('#inline-location-picker').hidden = !locations.length;
 $('#inline-editor').hidden = !location;
 $('#editor-source-copy').hidden = !!location;
 if (!location) {
  inlineRole = '';
  return;
 }
 const value = editorialValues()[role] ?? '';
 if (inlineRole !== role || inlineCopy.value !== value) {
  inlineCopy.value = value;
  inlineCopy.setSelectionRange(0, 0);
  inlineBeforeEdit = null;
  lastInlineSelection = null;
 }
 inlineRole = role;
 inlineCopy.readOnly = !!location.auto;
 inlineCopy.maxLength = location.limit || 100;
 $('#inline-copy-label').textContent = location.label;
 $('#inline-copy-hint').textContent = location.auto
  ? 'The website name fills this box automatically. Select characters to format them.'
  : 'Press Enter for a new line. Select characters to format them.';
 updateInlineToolbar();
}

function applyInlineStyle(changes) {
 if (!inlineRole || inlineTools.disabled) return;
 const {start, end} = inlineSelection();
 if (start === end) return;
 const characters = [...inlineCopy.value];
 const styles = expandInlineStyles(characters.length, editorTextRuns[inlineRole]);
 for (let position = start; position < end; position++) {
  if (characters[position] === '\n') continue;
  if (changes === null) {
   styles[position] = null;
   continue;
  }
  const style = {...styles[position]};
  for (const [property, value] of Object.entries(changes)) {
   if (value === undefined) delete style[property];
   else style[property] = value;
  }
  styles[position] = style;
 }
 const runs = collapseInlineStyles(styles);
 if (runs.length) editorTextRuns[inlineRole] = runs;
 else delete editorTextRuns[inlineRole];
 templateDirty = true;
 updateInlineToolbar();
 queueTextPreview();
}

inlineCopy.addEventListener('beforeinput', () => {
 inlineBeforeEdit = {text: inlineCopy.value, ...inlineSelection(true)};
});

inlineCopy.addEventListener('input', event => {
 event.stopPropagation();
 if (!inlineRole || inlineCopy.readOnly) return;
 const oldText = editorialValues()[inlineRole] ?? '';
 const runs = updatedInlineStyles(oldText, inlineCopy.value, editorTextRuns[inlineRole],
  inlineBeforeEdit, inlineSelection(true).start);
 if (runs.length) editorTextRuns[inlineRole] = runs;
 else delete editorTextRuns[inlineRole];
 setEditorialValue(inlineRole, inlineCopy.value);
 inlineBeforeEdit = null;
 rememberInlineSelection();
 templateDirty = true;
 updateInlineToolbar();
 if (!event.isComposing) queueTextPreview();
});
inlineCopy.addEventListener('compositionend', queueTextPreview);
for (const name of ['select', 'keyup', 'pointerup', 'focus']) {
 inlineCopy.addEventListener(name, () => {
  if (document.activeElement === inlineCopy) rememberInlineSelection();
  updateInlineToolbar();
 });
}

const inlineFont = $('#inline-font');
const fontOptions = [...$('#layer-font').options].map(option =>
 new Option(option.value === 'reference' ? 'Box font' : option.label, option.value));
const mixedOption = new Option('Mixed fonts', 'mixed');
mixedOption.disabled = true;
inlineFont.append(mixedOption, ...fontOptions);
inlineFont.value = 'reference';
inlineFont.addEventListener('change', event => {
 applyInlineStyle({font: event.target.value === 'reference' ? undefined : event.target.value});
});
function commitInlineSize(input) {
 const value = input.valueAsNumber;
 if (!input.validity.valid || !Number.isFinite(value)) return;
 applyInlineStyle({scale: value === 100 ? undefined : value / 100});
}
$('#inline-size').addEventListener('change', event => commitInlineSize(event.target));
$('#inline-size').addEventListener('keydown', event => {
 if (event.key !== 'Enter') return;
 event.preventDefault();
 commitInlineSize(event.target);
});
$('#inline-color').addEventListener('input', event => applyInlineStyle({color: event.target.value}));
for (const style of ['bold', 'italic']) {
 const button = $('#inline-' + style);
 button.addEventListener('click', () =>
  applyInlineStyle({[style]: button.getAttribute('aria-pressed') !== 'true'}));
}
$('#inline-clear').addEventListener('click', () => applyInlineStyle(null));
for (const name of ['input', 'change']) {
 inlineTools.addEventListener(name, event => event.stopPropagation());
}

inlineCopy.addEventListener('keydown', event => {
 if ((!event.metaKey && !event.ctrlKey) || event.altKey || inlineTools.disabled) return;
 const style = {b: 'bold', i: 'italic'}[event.key.toLowerCase()];
 if (!style) return;
 event.preventDefault();
 $('#inline-' + style).click();
});
