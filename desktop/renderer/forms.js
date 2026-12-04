'use strict';
/* Generic JSON -> form builder for project_style.json / approved_sources.json.
   Keeps value types: strings stay strings, numbers numbers, lists one-per-line, nested objects become groups. */
(function () {
  const clone = (x) => JSON.parse(JSON.stringify(x));
  const isPrim = (v) => v === null || ['string', 'number', 'boolean'].includes(typeof v);

  function h(tag, attrs, ...kids) {
    const e = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs || {})) {
      if (k === 'class') e.className = v; else if (k === 'text') e.textContent = v;
      else if (k.startsWith('on')) e.addEventListener(k.slice(2), v); else if (v !== undefined && v !== false) e.setAttribute(k, v === true ? '' : v);
    }
    for (const kid of kids.flat()) if (kid != null) e.append(kid.nodeType ? kid : document.createTextNode(kid));
    return e;
  }

  function createConfigForm(container, name, pathEl, toast) {
    let original = null;
    let draft = null;
    let invalid = 0;
    let dirtyEl;

    function markDirty() {
      const dirty = JSON.stringify(draft) !== JSON.stringify(original);
      dirtyEl.textContent = invalid ? 'Fix the highlighted fields' : dirty ? 'Unsaved changes' : 'Saved';
      dirtyEl.className = 'chip ' + (invalid ? 'bad' : dirty ? 'warn' : 'ok');
      saveBtn.disabled = !dirty || invalid > 0;
    }

    function control(obj, key, top) {
      const v = obj[key];
      const row = h('div', { class: 'field' });
      row.append(h('label', { text: key.replace(/_/g, ' ') }));
      let input;
      if (typeof v === 'boolean') {
        input = h('input', { type: 'checkbox', ...(v ? { checked: true } : {}) });
        input.addEventListener('change', () => { obj[key] = input.checked; markDirty(); });
      } else if (typeof v === 'number') {
        input = h('input', { type: 'number', step: 'any', value: String(v) });
        input.addEventListener('input', () => { const n = Number(input.value); if (input.value !== '' && !Number.isNaN(n)) { obj[key] = n; input.classList.remove('invalid'); } else input.classList.add('invalid'); markDirty(); });
      } else if (typeof v === 'string') {
        input = v.length > 90 || v.includes('\n') ? h('textarea', { rows: '3' }) : h('input', { type: 'text' });
        input.value = v;
        input.addEventListener('input', () => { obj[key] = input.value; markDirty(); });
      } else if (v === null) {
        input = h('input', { type: 'text', placeholder: '(empty)' });
        input.addEventListener('input', () => { obj[key] = input.value === '' ? null : input.value; markDirty(); });
      } else if (Array.isArray(v) && v.every((x) => typeof x === 'string' || typeof x === 'number')) {
        const numeric = v.length > 0 && v.every((x) => typeof x === 'number');
        input = h('textarea', { rows: String(Math.min(8, Math.max(2, v.length + 1))), placeholder: 'One per line' });
        input.value = v.join('\n');
        input.addEventListener('input', () => {
          const lines = input.value.split(/\r?\n/).map((s) => s.trim()).filter(Boolean);
          obj[key] = numeric ? lines.map((s) => (Number.isNaN(Number(s)) ? s : Number(s))) : lines;
          markDirty();
        });
      } else if (Array.isArray(v)) {
        input = h('textarea', { rows: '5' });
        input.value = JSON.stringify(v, null, 2);
        let bad = false;
        input.addEventListener('input', () => {
          try { obj[key] = JSON.parse(input.value); if (bad) { invalid--; bad = false; } input.classList.remove('invalid'); }
          catch (e) { if (!bad) { invalid++; bad = true; } input.classList.add('invalid'); }
          markDirty();
        });
      } else {
        // nested object -> its own group
        const fs = h('fieldset', {}, h('legend', { text: key.replace(/_/g, ' ') }));
        for (const k of Object.keys(v)) fs.append(control(v, k, false));
        return fs;
      }
      row.append(input);
      row.append(top && !(typeof v === 'object' && v !== null && !Array.isArray(v))
        ? h('button', { class: 'xbtn', title: 'Remove', type: 'button', onclick: () => { delete obj[key]; render(); } , text: '×' })
        : h('span'));
      return row;
    }

    const saveBtn = h('button', { class: 'btn primary', type: 'button', text: 'Save' });
    const revertBtn = h('button', { class: 'btn', type: 'button', text: 'Revert' });
    dirtyEl = h('span', { class: 'chip ok', text: 'Saved' });

    function addRow() {
      const nameIn = h('input', { type: 'text', placeholder: 'New field or category name' });
      const typeSel = h('select', {}, h('option', { value: 'list', text: 'List (one per line)' }), h('option', { value: 'text', text: 'Text' }), h('option', { value: 'bool', text: 'Yes / No' }));
      const add = h('button', { class: 'btn', type: 'button', text: 'Add', onclick: () => {
        const k = nameIn.value.trim();
        if (!k) return;
        if (k in draft) { toast('That name already exists', 'bad'); return; }
        draft[k] = typeSel.value === 'list' ? [] : typeSel.value === 'bool' ? false : '';
        render();
      } });
      return h('div', { class: 'addrow' }, nameIn, typeSel, add);
    }

    function render() {
      invalid = 0;
      container.replaceChildren();
      for (const k of Object.keys(draft)) if (!k.startsWith('_')) container.append(control(draft, k, true));
      container.append(addRow());
      container.append(h('div', { class: 'formbar' }, saveBtn, revertBtn, dirtyEl));
      markDirty();
    }

    async function load() {
      const res = await window.cap.readConfig(name);
      pathEl.textContent = res.path + (res.exists ? '' : '  (will be created on save)');
      if (res.data === null) {
        container.replaceChildren(h('div', { class: 'note bad', text: res.error || 'Could not read this file.' }));
        return;
      }
      original = clone(res.data);
      draft = clone(res.data);
      render();
    }

    saveBtn.addEventListener('click', async () => {
      try {
        await window.cap.writeConfig(name, draft);
        original = clone(draft);
        markDirty();
        toast('Saved ' + name.replace('_', ' '), 'good');
      } catch (e) { toast(e.message, 'bad'); }
    });
    revertBtn.addEventListener('click', () => { draft = clone(original); render(); });

    return { load };
  }

  window.createConfigForm = createConfigForm;
  window.h = h;
})();
