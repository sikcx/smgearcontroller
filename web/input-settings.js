(() => {
  const page = document.getElementById('page-mapping');
  if (!page) return;
  const card = document.createElement('div');
  card.className = 'card';
  card.style.marginTop = '15px';
  card.innerHTML = `<h2>Daemon input settings</h2>
    <p class="tiny">Edit touchpad, scrolling and physical button actions. Changes take effect when the daemon restarts.</p>
    <form id="daemonInputForm"><div class="grid" id="daemonInputFields"></div>
    <button class="primary" type="submit">Save input settings</button>
    <button type="button" id="reloadDaemonInput">Reload saved settings</button>
    <p class="tiny" id="daemonInputMessage"></p></form>`;
  page.querySelector('.heading').after(card);
  const form = card.querySelector('form');
  const fields = card.querySelector('#daemonInputFields');
  const message = card.querySelector('#daemonInputMessage');
  const specs = [
    ['pointer','speed','Touchpad sensitivity','number',0.01,10],
    ['pointer','acceleration','Cursor acceleration','number',1,3],
    ['pointer','smoothing','Touchpad smoothing','number',0,0.99],
    ['pointer','invert_x','Invert touchpad X','checkbox'],
    ['pointer','invert_y','Invert touchpad Y','checkbox'],
    ['features','touchpad','Enable touchpad','checkbox'],
    ['features','buttons','Enable button actions','checkbox'],
    ['features','scroll','Enable touchpad scrolling','checkbox'],
    ['scroll','speed','Scroll sensitivity','number',0.01,10],
    ['scroll','natural','Natural scrolling','checkbox'],
    ['scroll','modifier','Scroll modifier','select'],
    ...['trigger','click','home','back','vol_up','vol_down'].map(name =>
      ['buttons',name,'Button · '+name.replace('_',' '),'text'])
  ];
  const controls = [];
  for (const [section,key,label,type,min,max] of specs) {
    const wrapper = document.createElement('label');
    wrapper.className = 'span6';
    wrapper.append(document.createTextNode(label+' '));
    const input = document.createElement(type === 'select' ? 'select' : 'input');
    if (type === 'select') {
      for (const name of ['trigger','click','home','back','vol_up','vol_down']) {
        input.add(new Option(name,name));
      }
    } else {
      input.type = type;
      if (type === 'number') { input.min=min; input.max=max; input.step='any'; }
      if (type === 'checkbox') input.style.width='auto';
      if (type === 'text') input.placeholder='KEY_A, BTN_LEFT or none';
    }
    wrapper.append(input);
    fields.append(wrapper);
    controls.push({section,key,type,input});
  }
  async function load() {
    try {
      const response = await fetch('/api/input-config', {cache:'no-store'});
      const data = await response.json();
      if (!response.ok) throw Error(data.error || 'Unable to load settings');
      for (const {section,key,type,input} of controls) {
        const value = data.settings[section][key];
        if (type === 'checkbox') input.checked = !!value;
        else input.value = value;
      }
      message.textContent = 'Saved daemon settings loaded.';
    } catch (error) { message.textContent = error.message; }
  }
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const settings = {};
    for (const {section,key,type,input} of controls) {
      (settings[section] ||= {})[key] = type === 'checkbox' ? input.checked :
        type === 'number' ? Number(input.value) : input.value.trim();
    }
    try {
      const response = await fetch('/api/input-config', {method:'POST',
        headers:{'Content-Type':'application/json'},body:JSON.stringify(settings)});
      const data = await response.json();
      if (!response.ok || !data.ok) throw Error(data.error || 'Unable to save settings');
      message.textContent = data.message;
    } catch (error) { message.textContent = error.message; }
  });
  card.querySelector('#reloadDaemonInput').addEventListener('click',load);
  document.querySelectorAll('.nav').forEach(button => {
    if (button.dataset.page === 'mapping') button.addEventListener('click',load);
  });
})();
