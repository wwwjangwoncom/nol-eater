const input = document.getElementById('theme-toggle');
const mq = window.matchMedia('(prefers-color-scheme: light)');
function theme(light) {
  document.documentElement.dataset.theme = light ? 'light' : 'dark';
  input.checked = light;
}
theme(mq.matches);
input.addEventListener('change', () => theme(input.checked));
