const UI = {
  en: {
    eyebrow: 'AGENT TOKEN & API COST SIMULATOR',
    title: 'Cost / Token ROI Calculator',
    lead: 'Enter your team size, daily agent calls, and monthly LLM API spend to calculate projected savings by deterministic reuse rate and time to break even. Model assumptions are transparent and editable.',
    teamLabel: 'Team Size (engineers)',
    callsLabel: 'Agent Calls / Dev / Day',
    spendLabel: 'Monthly LLM API Spend ($)',
    reuseLabel: 'Deterministic Reuse Rate (%)',
    setupLabel: 'One-Time Graph Wiring Cost ($)',
    kpiMonth: 'MONTHLY SAVINGS',
    kpiYear: 'ANNUAL SAVINGS',
    kpiBreakeven: 'BREAK-EVEN POINT',
    chartTitle: 'Savings by Reuse Rate & 12-Month Cumulative Payback',
    disclaimer: 'Note: Projection formula = Monthly Spend × Reuse Rate. The 99.8% preset reflects verified v2.0-rc incremental reuse (998/1,000 nodes reused on 1-root mutation); real-world team savings depend on workflow repetition ratio.',
    footer: 'NOL-EATER ROI Simulator · Client-side math only · 0 external CDNs · ',
    remain: (v) => `Residual spend: ${v}/mo`,
    callsSaved: (v) => `${v} LLM calls/mo eliminated`,
    roi12: (v) => `12-mo Net ROI: ${v}%`,
    days: (d) => `${d.toFixed(1)} days`,
  },
  ko: {
    eyebrow: '에이전트 토큰 & API 비용 시뮬레이터',
    title: '비용 / 토큰 ROI 계산기',
    lead: '팀 규모, 개발자당 일일 에이전트 호출 수, 월 LLM API 비용을 입력하면 결정론 재사용률별 절감액과 손익분기점을 실시간으로 계산합니다.',
    teamLabel: '팀 규모 (개발자 수)',
    callsLabel: '개발자당 일일 에이전트 호출',
    spendLabel: '월 LLM API 비용 ($)',
    reuseLabel: '결정론 재사용률 (%)',
    setupLabel: '초기 그래프 연결 비용 ($)',
    kpiMonth: '월 예상 절감액',
    kpiYear: '연 예상 절감액',
    kpiBreakeven: '손익분기점',
    chartTitle: '재사용률별 월 절감액 & 12개월 누적 회수 곡선',
    disclaimer: '참고: 추정식 = 월 API 비용 × 재사용률. 99.8% 프리셋은 v2.0-rc 실측 증분 재사용률(1,000노드 DAG 루트 1개 변경 시 998개 재사용) 기준이며, 실제 팀 절감액은 워크플로 반복 비중에 따라 달라집니다.',
    footer: 'NOL-EATER ROI 시뮬레이터 · 클라이언트 로컬 계산 · 외부 CDN 0 · ',
    remain: (v) => `잔여 월 API 비용: ${v}`,
    callsSaved: (v) => `월 ${v}회 LLM 호출 절감`,
    roi12: (v) => `12개월 순 ROI: ${v}%`,
    days: (d) => `${d.toFixed(1)}일`,
  },
};

let lang = localStorage.getItem('nol_lang') === 'ko' ? 'ko' : 'en';

const btnLang = document.getElementById('btnLang');
const btnContrast = document.getElementById('btnContrast');
const teamEl = document.getElementById('teamSize');
const callsEl = document.getElementById('dailyCalls');
const spendEl = document.getElementById('monthlySpend');
const reuseEl = document.getElementById('reuseRate');
const setupEl = document.getElementById('setupCost');

const teamVal = document.getElementById('teamVal');
const callsVal = document.getElementById('callsVal');
const spendVal = document.getElementById('spendVal');
const reuseVal = document.getElementById('reuseVal');
const setupVal = document.getElementById('setupVal');

const outMonthly = document.getElementById('outMonthly');
const outRemain = document.getElementById('outRemain');
const outAnnual = document.getElementById('outAnnual');
const outCallsSaved = document.getElementById('outCallsSaved');
const outBreakeven = document.getElementById('outBreakeven');
const outRoi12 = document.getElementById('outRoi12');
const chartSvg = document.getElementById('roiChart');

const fmtUsd = (n) => '$' + Math.round(n).toLocaleString('en-US');
const fmtInt = (n) => Math.round(n).toLocaleString('en-US');

function applyContrast(high) {
  if (high) document.documentElement.setAttribute('data-contrast', 'high');
  else document.documentElement.removeAttribute('data-contrast');
  btnContrast.classList.toggle('active', high);
  localStorage.setItem('nol_contrast', high ? 'high' : 'normal');
}

function renderChart(spend, reusePct, setup) {
  const NS = 'http://www.w3.org/2000/svg';
  chartSvg.innerHTML = '';

  const tiers = [
    { label: '50%', r: 0.50 },
    { label: '70%', r: 0.70 },
    { label: '90%', r: 0.90 },
    { label: '99.8%', r: 0.998 },
  ];

  // Left half: Monthly savings bars by reuse tier
  const barTitle = document.createElementNS(NS, 'text');
  barTitle.setAttribute('x', '24'); barTitle.setAttribute('y', '26');
  barTitle.setAttribute('fill', '#82f5e8'); barTitle.setAttribute('font-size', '12'); barTitle.setAttribute('font-weight', '700');
  barTitle.textContent = 'MONTHLY SAVINGS BY REUSE TIER';
  chartSvg.appendChild(barTitle);

  const maxBarH = 190;
  tiers.forEach((t, i) => {
    const val = spend * t.r;
    const h = Math.max(8, (val / Math.max(1, spend)) * maxBarH);
    const x = 34 + i * 74;
    const y = 248 - h;
    const isNear = Math.abs(t.r * 100 - reusePct) < 5;

    const rect = document.createElementNS(NS, 'rect');
    rect.setAttribute('x', String(x)); rect.setAttribute('y', String(y));
    rect.setAttribute('width', '46'); rect.setAttribute('height', String(h));
    rect.setAttribute('rx', '6');
    rect.setAttribute('fill', isNear ? '#82f5e8' : '#1e4a66');
    rect.setAttribute('stroke', isNear ? '#ffffff' : '#3d7496');
    chartSvg.appendChild(rect);

    const lbl = document.createElementNS(NS, 'text');
    lbl.setAttribute('x', String(x + 23)); lbl.setAttribute('y', '268');
    lbl.setAttribute('text-anchor', 'middle'); lbl.setAttribute('fill', '#9eb8cf'); lbl.setAttribute('font-size', '11.5');
    lbl.textContent = t.label;
    chartSvg.appendChild(lbl);

    const vt = document.createElementNS(NS, 'text');
    vt.setAttribute('x', String(x + 23)); vt.setAttribute('y', String(y - 6));
    vt.setAttribute('text-anchor', 'middle'); vt.setAttribute('fill', '#ecf7ff'); vt.setAttribute('font-size', '11');
    vt.textContent = fmtUsd(val);
    chartSvg.appendChild(vt);
  });

  // Divider
  const div = document.createElementNS(NS, 'line');
  div.setAttribute('x1', '345'); div.setAttribute('y1', '20'); div.setAttribute('x2', '345'); div.setAttribute('y2', '285');
  div.setAttribute('stroke', '#233f59'); div.setAttribute('stroke-dasharray', '4 4');
  chartSvg.appendChild(div);

  // Right half: 12-month cumulative net savings vs break-even line
  const curveTitle = document.createElementNS(NS, 'text');
  curveTitle.setAttribute('x', '370'); curveTitle.setAttribute('y', '26');
  curveTitle.setAttribute('fill', '#ffd28b'); curveTitle.setAttribute('font-size', '12'); curveTitle.setAttribute('font-weight', '700');
  curveTitle.textContent = '12-MONTH CUMULATIVE NET PAYBACK';
  chartSvg.appendChild(curveTitle);

  const monthlySav = spend * (reusePct / 100);
  const maxCum = Math.max(setup * 1.5, monthlySav * 12);
  const x0 = 378, x1 = 690, yTop = 55, yBot = 248;

  // Break-even horizontal reference (y = 0 net)
  const zeroY = yBot - (setup / maxCum) * (yBot - yTop);
  const beLine = document.createElementNS(NS, 'line');
  beLine.setAttribute('x1', String(x0)); beLine.setAttribute('y1', String(zeroY));
  beLine.setAttribute('x2', String(x1)); beLine.setAttribute('y2', String(zeroY));
  beLine.setAttribute('stroke', '#ffd28b'); beLine.setAttribute('stroke-dasharray', '4 4');
  chartSvg.appendChild(beLine);

  const beLbl = document.createElementNS(NS, 'text');
  beLbl.setAttribute('x', String(x1)); beLbl.setAttribute('y', String(zeroY - 5));
  beLbl.setAttribute('text-anchor', 'end'); beLbl.setAttribute('fill', '#ffd28b'); beLbl.setAttribute('font-size', '10.5');
  beLbl.textContent = `Break-even (${fmtUsd(setup)})`;
  chartSvg.appendChild(beLbl);

  const pts = [];
  for (let m = 0; m <= 12; m++) {
    const px = x0 + (m / 12) * (x1 - x0);
    const py = yBot - ((monthlySav * m) / maxCum) * (yBot - yTop);
    pts.push(`${px.toFixed(1)},${py.toFixed(1)}`);
  }
  const poly = document.createElementNS(NS, 'polyline');
  poly.setAttribute('points', pts.join(' '));
  poly.setAttribute('fill', 'none');
  poly.setAttribute('stroke', '#6ee7b7');
  poly.setAttribute('stroke-width', '3');
  chartSvg.appendChild(poly);

  const m0 = document.createElementNS(NS, 'text');
  m0.setAttribute('x', String(x0)); m0.setAttribute('y', '268'); m0.setAttribute('fill', '#9eb8cf'); m0.setAttribute('font-size', '11');
  m0.textContent = 'M0';
  const m12 = document.createElementNS(NS, 'text');
  m12.setAttribute('x', String(x1)); m12.setAttribute('y', '268'); m12.setAttribute('text-anchor', 'end'); m12.setAttribute('fill', '#6ee7b7'); m12.setAttribute('font-size', '11');
  m12.textContent = `M12: ${fmtUsd(monthlySav * 12)}`;
  chartSvg.append(m0, m12);
}

function render() {
  const s = UI[lang];
  document.documentElement.lang = lang === 'ko' ? 'ko' : 'en';
  btnLang.textContent = lang === 'ko' ? 'KR' : 'EN';
  document.querySelectorAll('[data-i18n]').forEach((el) => {
    const k = el.getAttribute('data-i18n');
    if (typeof s[k] === 'string') el.textContent = s[k];
  });

  const team = Number(teamEl.value);
  const calls = Number(callsEl.value);
  const spend = Number(spendEl.value);
  const reuse = Number(reuseEl.value);
  const setup = Number(setupEl.value);

  teamVal.textContent = String(team);
  callsVal.textContent = String(calls);
  spendVal.textContent = fmtUsd(spend);
  reuseVal.textContent = `${reuse.toFixed(1)}%`;
  setupVal.textContent = fmtUsd(setup);

  const monthlySav = spend * (reuse / 100);
  const residual = Math.max(0, spend - monthlySav);
  const annualSav = monthlySav * 12;
  const monthlyCallsSaved = team * calls * 22 * (reuse / 100);
  const breakEvenDays = monthlySav > 0 ? (setup / monthlySav) * 30 : 999;
  const netRoi12 = setup > 0 ? ((annualSav - setup) / setup) * 100 : 0;

  outMonthly.textContent = fmtUsd(monthlySav);
  outRemain.textContent = s.remain(fmtUsd(residual));
  outAnnual.textContent = fmtUsd(annualSav);
  outCallsSaved.textContent = s.callsSaved(fmtInt(monthlyCallsSaved));
  outBreakeven.textContent = s.days(breakEvenDays);
  outRoi12.textContent = s.roi12(fmtInt(netRoi12));

  renderChart(spend, reuse, setup);
}

[teamEl, callsEl, spendEl, reuseEl, setupEl].forEach((el) => el.addEventListener('input', render));
document.querySelectorAll('.preset-btn').forEach((b) => {
  b.addEventListener('click', () => {
    reuseEl.value = b.getAttribute('data-reuse');
    render();
  });
});
btnLang.addEventListener('click', () => {
  lang = lang === 'en' ? 'ko' : 'en';
  localStorage.setItem('nol_lang', lang);
  render();
});
btnContrast.addEventListener('click', () => {
  applyContrast(document.documentElement.getAttribute('data-contrast') !== 'high');
});

applyContrast(localStorage.getItem('nol_contrast') === 'high');
render();
