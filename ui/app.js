const $ = id => document.getElementById(id);
const el = (tag, props = {}, ...kids) => { const n = Object.assign(document.createElement(tag), props); n.append(...kids); return n; };
// One place to talk to the host, so Android can plug in its own later.
const android = window.JarvisAndroid;
const call = async (name, ...args) => android ? JSON.parse(android.call(name, JSON.stringify(args))) : window.pywebview.api[name](...args);
if (android) document.body.classList.add('android');
const box = $('box');

function popup(body, buttons) {
  box.replaceChildren(...body, el('div', {}, ...buttons.map(([text, run]) =>
    el('button', { type: 'button', textContent: text, onclick: run }))));
  if (!box.open) box.showModal();
}
const close = () => box.close();
// Tapping anywhere outside a dropdown closes it, even on blank space that doesn't take focus.
box.addEventListener('pointerdown', e => box.querySelectorAll('.options').forEach(list => {
  if (!list.parentNode.contains(e.target)) list.hidden = true;
}));

window.ui = {
  chat(who, text) {
    const msg = el('p', { className: who === 'You' ? 'msg you' : 'msg' }, el('b', { textContent: who }));
    if (who === 'Sources') text.split('\n').forEach(line => { const [u, title] = line.split('\t'); msg.append(el('a', { textContent: title || u, tabIndex: 0, onclick: () => call('open', u) })); });
    else msg.append(text);
    $('chat').append(msg);
    msg.scrollIntoView({ block: 'end' });
  },
  status(text) {
    $('status').textContent = text;
    document.body.dataset.state = text === 'Muted' ? 'muted' : text.startsWith('Listening') ? 'listening' : text.endsWith('…') ? 'busy' : '';
  },
  permissions() {
    const answer = yes => { close(); call('permissions', yes); };
    popup([
      el('p', { textContent: 'Jarvis will ask for two permissions:' }),
      el('p', { textContent: 'Location (approximate): to tell you the weather where you are. It is sent to Open-Meteo for the forecast.' }),
      el('p', { textContent: 'Notifications: to show your reminders.' }),
    ], [['Continue', () => answer(true)], ['Not now', () => answer(false)]]);
    box.oncancel = e => { e.preventDefault(); answer(false); };
  },
  ready() { $('talk').disabled = false; },
  setup() {
    const key = el('input', { id: 'setup-key', type: 'password', autocomplete: 'off' });
    const note = el('pre');
    const done = () => { close(); call('setup_done'); };
    ui.tested = async problem => {
      if (!box.contains(key)) return;  // setup was skipped while the test ran
      if (problem) { note.textContent = problem; return; }
      await call('set_key', key.value.trim());
      done();
      ui.chat('Jarvis', 'Your key works and is saved. Tap the talk button to begin.');
    };
    popup([
      el('p', { textContent: 'Welcome to Jarvis. It needs a Gemini API key from Google.' }),
      el('p', { textContent: '1. Tap Get a key, sign in, create an API key and copy it.' }),
      el('p', { textContent: '2. Come back and tap Paste.' }),
      el('p', { textContent: '3. Tap Test and finish.' }),
      key, note,
    ], [
      ['Get a key', () => call('open', 'https://aistudio.google.com/apikey')],
      ['Paste', async () => { key.value = await call('paste'); note.textContent = key.value ? '' : 'Nothing to paste. Copy your key first.'; }],
      ['Test and finish', () => {
        const value = key.value.trim();
        note.textContent = value ? 'Testing…' : 'Paste your key first.';
        if (value) call('test_key', value);
      }],
      ['Skip', done],
    ]);
    box.oncancel = e => { e.preventDefault(); done(); };
  },
  ask(question) {
    const answer = a => { close(); call('answer', a); };
    popup([el('pre', { textContent: question })], [['Allow', () => answer('yes')], ['Cancel', () => answer('no')]]);
    box.oncancel = e => { e.preventDefault(); answer('no'); };
  },
};

async function editor(name, hint) {
  const area = el('textarea', { rows: 12, value: await call('read', name) });
  popup([el('p', { textContent: hint }), area], [['Save', async () => { await call('write', name, area.value); close(); }], ['Cancel', close]]);
}

async function settings() {
  const inputs = {};
  const rows = (await call('settings')).map(([label, key, value, choices]) => {
    const input = inputs[key] = el('input', { id: key, value, autocomplete: 'off', type: key.endsWith('API_KEY') || key.endsWith('PASSWORD') || key.endsWith('TOKEN') ? 'password' : 'text' });
    const list = el('div', { className: 'options', hidden: true }, ...choices.filter(Boolean).map(c =>
      el('button', { type: 'button', textContent: c, onclick: () => { input.value = c; list.hidden = true; } })));
    const field = el('div', { className: 'field' }, el('label', { htmlFor: key, textContent: label }), input, list);
    // A second tap on the box closes the list again.
    input.onclick = () => { list.hidden = !list.hidden || !choices.filter(Boolean).length; };
    input.onkeydown = e => {
      if (e.key === 'ArrowDown') list.hidden = !choices.filter(Boolean).length;
      else if (e.key === 'Escape' && !list.hidden) { e.preventDefault(); list.hidden = true; }
    };
    field.onfocusout = e => { if (!field.contains(e.relatedTarget)) list.hidden = true; };
    return field;
  });
  const report = el('pre');
  popup([...rows, report], [
    [android ? 'Save' : 'Save and restart', () => call('save', Object.fromEntries(Object.entries(inputs).map(([k, i]) => [k, i.value.trim()])))],
    ['Memory', () => editor('memory', 'One fact per line. Delete a line to forget it.')],
    ['Routines', () => editor('routines', 'One per line:  game mode: set volume to 80; open steam')],
    ['Rules', () => editor('rules', 'One rule per line, like: keep answers to one sentence')],
    ['Folders', () => editor('folders', 'One folder path per line for Jarvis to search.')],
    ['Test microphones', async () => { report.textContent = 'Testing…'; report.textContent = await call('mic_test'); }],
    ['Close', close],
  ].filter(([text]) => android ? !['Folders', 'Test microphones'].includes(text) : true));
  box.oncancel = null;
}

for (const [label, name, on] of [['Speak replies', 'speak_on', true], ['Plan first', 'plan_on', true], ['Wake word', 'wake_on', false], ['Gemini', 'cloud_on', false]].filter(t => !android || t[1] === 'speak_on')) {
  const check = el('input', { type: 'checkbox', checked: on });
  check.onchange = async () => { check.checked = await call('toggle', name, check.checked); };
  $('toggles').append(el('label', {}, check, ' ' + label));
}
$('menu').onclick = settings;
$('stop').onclick = () => call('stop');
$('bar').onsubmit = e => { e.preventDefault(); const t = $('entry').value.trim(); if (t) { $('entry').value = ''; call('send', t); } };
$('talk').onpointerdown = e => { $('talk').setPointerCapture(e.pointerId); call('press'); };
$('talk').onpointerup = $('talk').onpointercancel = () => call('release');
for (const [type, name] of [['keydown', 'press'], ['keyup', 'release']])
  addEventListener(type, e => { if ((e.key === 'F2' || (e.target === $('talk') && e.key === ' ')) && !e.repeat) { e.preventDefault(); call(name); } });
$('min').onclick = () => call('minimize');
$('x').onclick = () => call('close');
$('grip').onpointerdown = e => {
  const grip = $('grip'), w = innerWidth - e.screenX, h = innerHeight - e.screenY;
  grip.setPointerCapture(e.pointerId);
  grip.onpointermove = m => call('resize', w + m.screenX, h + m.screenY);
  grip.onlostpointercapture = () => { grip.onpointermove = null; };
};
