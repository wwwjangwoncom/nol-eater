import { applyI18n } from './i18n.mjs';
import { mountExamplesGallery } from './examples_gallery.mjs';
import { mountOnboardingTour } from './tour.mjs';

const $ = id => document.getElementById(id);
let lang = 'en';
let highContrast = false;

const gallery = mountExamplesGallery($('examplesGrid'), $('exampleOutput'), () => lang);
mountOnboardingTour($('btnStartTour'), () => lang);

function copyText(btn, text) {
  navigator.clipboard?.writeText(text).catch(() => {});
  const orig = btn.textContent;
  btn.textContent = lang === 'kr' ? '복사됨!' : 'Copied!';
  setTimeout(() => { btn.textContent = orig; }, 1200);
}

$('btnCopyInstall').addEventListener('click', () => copyText($('btnCopyInstall'), $('installCode').textContent.trim()));
$('btnCopyMcp').addEventListener('click', () => copyText($('btnCopyMcp'), $('mcpCode').textContent.trim()));

$('btnLang').addEventListener('click', () => {
  lang = lang === 'en' ? 'kr' : 'en';
  $('btnLang').textContent = lang.toUpperCase();
  applyI18n(lang);
  gallery.render();
});

$('btnContrast').addEventListener('click', () => {
  highContrast = !highContrast;
  document.documentElement.dataset.contrast = highContrast ? 'high' : 'normal';
  $('btnContrast').classList.toggle('active', highContrast);
});

window.landingReady = true;
