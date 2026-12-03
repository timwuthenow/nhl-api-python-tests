const noteForm = document.querySelector('#conditional-note');
noteForm.addEventListener('submit', async event => {
  event.preventDefault();
  const fields = new FormData(noteForm);
  const button = noteForm.querySelector('button');
  if (button.disabled) return;
  button.disabled = true;
  const status = noteForm.querySelector('[role=status]');
  const details = noteForm.querySelector('details');
  details.hidden = true;
  status.textContent = 'Reading the note…';
  try {
    const response = await fetch(noteForm.action, {method:'POST', headers:{
      'Content-Type':'application/json', 'X-Scenario-Run':'1',
      'X-Operator-Token':fields.get('token') || '', 'X-Local-Aityx-Key':fields.get('key') || ''
    }, body:JSON.stringify({game:Number(fields.get('game')),note:fields.get('note')})});
    const data = await response.json();
    if (!response.ok) throw new Error(data.error || 'Run failed.');
    status.textContent = 'Jev read: ' + data.read + '. Pick: ' + data.team + ' at ' + (100*data.confidence).toFixed(2) + '%.';
    details.querySelector('pre').textContent = JSON.stringify({request:data.request,response:data.response},null,2);
    details.hidden = false;
  } catch (error) { status.textContent = error.message; }
  finally { button.disabled = false; }
});
