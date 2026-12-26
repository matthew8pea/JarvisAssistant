// Saved chats, attachments and live replies. The host only stores one blob of text.
(() => {
  const draw = ui.chat, start = ui.ready;
  let data = null, queue = [], file = null, live = null;
  const current = () => data.list.find(c => c.id === data.current);
  const save = () => call('save_chats', JSON.stringify(data));
  const sync = () => call('context', current().msgs.filter(m => m[0] === 'You' || m[0] === 'Jarvis').slice(-20));
  const fresh = () => ({ id: Date.now(), title: 'New chat', msgs: [] });

  function render() {
    $('chat').replaceChildren();
    live = null;
    current().msgs.forEach(m => draw(...m));
  }
  function add(who, text) {
    live?.remove();
    live = null;
    const chat = current(), last = chat.msgs.at(-1);
    if (who === 'You' && chat.title === 'New chat') chat.title = text.slice(0, 40);
    // The PC sends a reply one sentence at a time, so join them.
    if (who === 'Jarvis' && last?.[0] === 'Jarvis' && !text.startsWith('Reminder') && !last[1].startsWith('Reminder')) {
      last[1] += ' ' + text;
      render();
    } else {
      chat.msgs.push([who, text]);
      draw(who, text);
    }
    save();
  }
  async function load() {
    const saved = await call('load_chats');
    data = saved ? JSON.parse(saved) : { list: [] };
    if (!data.list.length) data.list.push(fresh());
    if (!current()) data.current = data.list[0].id;
    render();
    await sync();
    queue.splice(0).forEach(m => add(...m));
  }
  async function open(id) {
    await call('stop');
    data.current = id;
    render(); sync(); save(); close();
  }
  function menu() {
    const rows = data.list.map(c => el('p', {},
      el('button', { type: 'button', textContent: (c.id === data.current ? '● ' : '') + c.title, onclick: () => open(c.id) }), ' ',
      el('button', { type: 'button', textContent: '×', ariaLabel: 'Delete ' + c.title, onclick: () => {
        if (!confirm2(c)) return;
        data.list = data.list.filter(x => x !== c);
        if (!data.list.length) data.list.push(fresh());
        if (current()) { save(); menu(); } else { open(data.list[0].id); }
      } })));
    popup(rows, [['New chat', () => { const c = fresh(); data.list.unshift(c); open(c.id); }], ['Close', close]]);
    box.oncancel = null;
  }
  let armed = null;  // tap × twice to delete
  const confirm2 = c => armed === c.id || (armed = c.id, event.target.textContent = 'Delete?', false);

  ui.chat = (who, text) => data ? add(who, text) : queue.push([who, text]);
  ui.partial = text => {
    if (!live) { live = el('p', { className: 'msg' }, el('b', { textContent: 'Jarvis' }), ''); $('chat').append(live); }
    live.lastChild.textContent = text;
    live.scrollIntoView({ block: 'end' });
  };
  ui.reload = () => { if (data) load(); };
  if (android) load(); else addEventListener('pywebviewready', load);

  const picker = el('input', { type: 'file', hidden: true });
  const clip = el('button', { type: 'button', textContent: '+', ariaLabel: 'Attach a file' });
  const clear = () => { file = null; picker.value = ''; clip.textContent = '+'; };
  clip.onclick = () => file ? clear() : picker.click();
  picker.onchange = () => {
    const f = picker.files[0];
    if (!f) return;
    if (f.size > 8e6) { clear(); return ui.chat('Jarvis', 'That file is over 8 MB, which is too big.'); }
    const reader = new FileReader();
    reader.onload = () => { file = { name: f.name, type: f.type, data: reader.result.split(',')[1] ?? '' }; clip.textContent = f.name.slice(0, 10) + ' ×'; };
    reader.readAsDataURL(f);
  };
  $('bar').prepend(clip, picker);
  $('bar').onsubmit = e => {
    e.preventDefault();
    const text = $('entry').value.trim();
    if (!text && !file) return;
    $('entry').value = '';
    call('send', text, file);
    clear();
  };
  const chats = el('button', { id: 'chats', textContent: 'Chats', onclick: () => data && menu() });
  $('menu').before(chats);
})();
