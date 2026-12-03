(() => {
  document.querySelectorAll('[data-game-row]').forEach(row => {
    row.addEventListener('click', event => {
      if (event.target.closest('a, details, button, input') || window.getSelection()?.toString()) return;
      row.querySelector('[data-game-link]').click();
    });
  });
  const author = document.querySelector('#author-form');
  if (author) author.addEventListener('submit', async event => {
    event.preventDefault();
    const fields = new FormData(author);
    const button = author.querySelector('button');
    button.disabled = true;
    try {
      const response = await fetch(author.action, {
        method: 'POST',
        headers: {'Content-Type':'application/json', 'X-Scenario-Run':'1',
          'X-Operator-Token':fields.get('operator') || '',
          'X-Local-Aityx-Key':fields.get('mode') === 'jev' ? fields.get('key') || '' : ''},
        body:JSON.stringify({text:fields.get('text'),mode:fields.get('mode')})
      });
      const data = await response.json();
      if (!response.ok) throw new Error(data.error);
      const url = new URL(window.location.href);
      url.searchParams.set('policy', data.version);
      url.hash = 'second-look';
      window.location.assign(url);
    } catch (error) {
      author.querySelector('[role=status]').textContent = error.message;
      button.disabled = false;
    }
  });
  const policy = document.querySelector('#policy-form');
  if (policy) policy.addEventListener('submit', async event => {
    event.preventDefault();
    const button = policy.querySelector('button');
    button.disabled = true;
    try {
      const response = await fetch(policy.action, {
        method: 'POST',
        headers: {'Content-Type':'application/json', 'X-Scenario-Run':'1',
          'X-Operator-Token': new FormData(policy).get('operator') || ''},
        body: JSON.stringify({revision:Number(policy.dataset.revision),version:Number(policy.dataset.version)})
      });
      const output = await response.json();
      if (!response.ok) throw new Error(output.error);
      const url = new URL(window.location.href);
      url.searchParams.delete('policy');
      url.hash = 'second-look';
      window.location.assign(url);
      if (url.href === window.location.href) window.location.reload();
    } catch (error) {
      policy.querySelector('[role=status]').textContent = error.message;
      button.disabled = false;
    }
  });
  const form = document.querySelector('#prompt-form');
  if (!form) return;
  let batch, previous;
  form.addEventListener('submit', async event => {
    event.preventDefault();
    const button = form.querySelector('button');
    const status = form.querySelector('[role=status]');
    if (button.disabled) return;
    const fields = new FormData(form);
    const body = {date: form.dataset.date, snapshots: fields.getAll('fixture'), scope: fields.get('scope'), prompt: fields.get('prompt'), amount: fields.get('amount')};
    body.permissions = {away: fields.get('away_action'), home: fields.get('home_action')};
    const signature = JSON.stringify(body);
    if (previous !== signature) batch = crypto.randomUUID();
    previous = signature;
    button.disabled = true;
    status.textContent = 'Running the selected fixtures…';
    try {
      const response = await fetch(form.dataset.url, {
        method: 'POST',
        headers: {'Content-Type': 'application/json', 'X-Scenario-Run':'1',
          ...(fields.get('local_key') && {'X-Local-Aityx-Key': fields.get('local_key')}),
          ...(fields.get('operator') && {'X-Operator-Token': fields.get('operator')})},
        body: JSON.stringify({...body,batch})
      });
      const output = await response.json();
      if (!response.ok) throw new Error(output.error || 'Run failed.');
      form.reset();
      window.location.assign(output.url);
    } catch (error) {
      status.textContent = error.message;
      button.disabled = false;
    }
  });
})();
