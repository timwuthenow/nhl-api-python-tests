const form = document.querySelector('#shift-form');
const range = form.elements.shift;
const source = form.elements.source;
const target = form.elements.target;
const weights = Array.from(document.querySelectorAll('[data-weight]'), el => Number(el.dataset.weight));
function showShift() {
  document.querySelector('#shift-value').textContent = Number(range.value) > 0 ? '+' + range.value : range.value;
}
function updateLimits() {
  target.setCustomValidity(source.value === target.value ? 'Choose a different component.' : '');
  range.min = -Math.min(10, weights[target.value]);
  range.max = Math.min(10, weights[source.value]);
  showShift();
}
[source, target].forEach(select => select.addEventListener('change', updateLimits));
range.addEventListener('input', showShift);
range.addEventListener('change', () => form.requestSubmit());
updateLimits();
