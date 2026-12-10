/* Экран руководителя: индекс, динамика, вклады, показатели, лента событий. Без внешних библиотек. */
const $ = (s) => document.querySelector(s);
const esc = (s) => String(s ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
const api = async (url, opts) => { const r = await fetch(url, opts); if (!r.ok) throw new Error(`${r.status} ${url}`); return r.json(); };

const CAT = { econ: 'Экономический', polit: 'Политический', social: 'Социальный', tech: 'Технологический', nature: 'Природный' };
const MONTHS = ['янв', 'фев', 'мар', 'апр', 'мая', 'июн', 'июл', 'авг', 'сен', 'окт', 'ноя', 'дек'];

function fmt(v, d = 1, sign = true) {
  if (v === null || v === undefined || Number.isNaN(v)) return '—';
  const s = Math.abs(v).toFixed(d).replace('.', ',');
  if (!sign) return (v < 0 ? '−' : '') + s;
  return (v > 0 ? '+' : v < 0 ? '−' : '') + s;
}
const fmtInt = (v) => (v > 0 ? '+' : v < 0 ? '−' : '') + Math.abs(v);
const day = (iso) => { const d = new Date(iso); return `${d.getDate()} ${MONTHS[d.getMonth()]}`; };
const dateTime = (iso) => { if (!iso) return ''; const d = new Date(iso.length <= 10 ? iso + 'T12:00:00' : iso); return `${d.getDate()} ${MONTHS[d.getMonth()]}${iso.length > 10 ? ', ' + d.toTimeString().slice(0, 5) : ''}`; };
const impactClass = (v) => {
  const a = Math.abs(v);
  if (v < 0) return a >= 4 ? 'impact--crit' : a >= 3 ? 'impact--warn' : '';
  if (v > 0) return 'impact--good' + (a >= 3 ? ' impact--strong' : '');
  return '';
};

const state = { kind: '', cat: '', dep: '', period: 7, sort: 'impact', feed: [], feed30: [], index: null };

/* ---------- Индекс ---------- */
function renderHero(cur) {
  $('#indexValue').textContent = fmt(cur.value, 1);
  $('#indexZone').textContent = cur.zone.label;
  const card = $('#heroCard');
  card.classList.toggle('is-watch', cur.zone.key === 'watch');
  card.classList.toggle('is-critical', cur.zone.key === 'critical');
  $('#indexChange').textContent = cur.change_7d == null ? '' : `${fmt(cur.change_7d, 2)} за 7 дней`;
  const pos = (v) => `${((Math.max(-5, Math.min(5, v)) + 5) / 10) * 100}%`;
  $('#scale').innerHTML = `<b style="left:${pos(cur.value)}"></b>` +
    [-5, -3, -1, 1, 5].map((t) => `<small style="left:${pos(t)}">${fmtInt(t)}</small>`).join('');
  const top = [...cur.lowered, ...cur.raised].sort((a, b) => Math.abs(b.contribution) - Math.abs(a.contribution))[0];
  $('#indexPhrase').innerHTML = top
    ? `${esc(cur.zone.label)}. Главный вклад — «${esc(top.title)}» (${fmt(top.contribution, 2)}).`
    : 'Значимых событий за последние 30 дней нет.';
  $('#partNews').textContent = fmt(cur.news_part, 2);
  $('#partSignals').textContent = fmt(cur.signals_part, 2);
  const at = new Date(cur.at);
  $('#updated').textContent = `Обновлено ${at.toLocaleDateString('ru-RU')} в ${at.toTimeString().slice(0, 5)}`;
}

function renderChart(history, events) {
  const el = $('#chart');
  const W = el.clientWidth || 800, H = el.clientHeight || 260;
  const pad = { l: 40, r: 16, t: 14, b: 40 };
  const vals = history.map((h) => h.value);
  const lim = Math.max(1.5, Math.ceil(Math.max(...vals.map(Math.abs)) * 1.3 * 2) / 2);
  const x = (i) => pad.l + (i / (history.length - 1)) * (W - pad.l - pad.r);
  const y = (v) => pad.t + ((lim - v) / (2 * lim)) * (H - pad.t - pad.b);
  const idx = Object.fromEntries(history.map((h, i) => [h.date, i]));
  let s = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Индекс за 30 дней">`;
  // зоны: внимание (−3…−1) и благоприятно (>1)
  const band = (a, b, color) => { const y1 = y(Math.min(lim, b)), y2 = y(Math.max(-lim, a)); if (y2 > y1) s += `<rect x="${pad.l}" y="${y1}" width="${W - pad.l - pad.r}" height="${y2 - y1}" fill="${color}"/>`; };
  band(1, lim, 'rgba(0,148,141,.07)');
  band(-3, -1, 'rgba(255,118,13,.08)');
  band(-lim, -3, 'rgba(226,45,0,.08)');
  // сетка и подписи
  const step = lim > 3 ? 1 : 0.5;
  for (let v = -lim; v <= lim + 1e-9; v += step) {
    s += `<line x1="${pad.l}" x2="${W - pad.r}" y1="${y(v)}" y2="${y(v)}" stroke="${Math.abs(v) < 1e-9 ? '#B2B2B2' : '#F0F0F0'}"/>`;
    s += `<text x="${pad.l - 8}" y="${y(v) + 4}" text-anchor="end" font-size="11" fill="#646464">${fmt(v, step < 1 ? 1 : 0, false)}</text>`;
  }
  history.forEach((h, i) => {
    if (i % 5 === 0 || i === history.length - 1) s += `<text x="${x(i)}" y="${H - 12}" text-anchor="middle" font-size="11" fill="#646464">${day(h.date)}</text>`;
  });
  // события
  const byDay = {};
  events.filter((e) => Math.abs(e.impact) >= 3 && !e.forecast).forEach((e) => { const d = (e.ts || '').slice(0, 10); if (idx[d] !== undefined) (byDay[d] = byDay[d] || []).push(e); });
  Object.entries(byDay).forEach(([d, list]) => {
    const worst = list.sort((a, b) => Math.abs(b.impact) - Math.abs(a.impact))[0];
    const c = worst.impact > 0 ? '#00948D' : Math.abs(worst.impact) >= 4 ? '#E22D00' : '#FF760D';
    s += `<circle cx="${x(idx[d])}" cy="${H - pad.b + 8}" r="5" fill="${c}"><title>${esc(list.map((e) => `${fmtInt(e.impact)} ${e.title}`).join('\n'))}</title></circle>`;
  });
  // линия индекса
  const pts = history.map((h, i) => `${x(i)},${y(h.value)}`).join(' ');
  s += `<polyline points="${pts}" fill="none" stroke="#121212" stroke-width="2.5" stroke-linejoin="round"/>`;
  const li = history.length - 1;
  s += `<circle cx="${x(li)}" cy="${y(vals[li])}" r="6" fill="#FCB018" stroke="#121212" stroke-width="2"/>`;
  el.innerHTML = s + '</svg>';
}

function renderCats(cur) {
  const lim = Math.max(1, ...Object.values(cur.categories).map(Math.abs));
  $('#cats').innerHTML = Object.keys(CAT).map((c) => {
    const v = cur.categories[c] || 0;
    const w = (Math.abs(v) / lim) * 50;
    const style = v >= 0 ? `left:50%;width:${w}%;background:var(--corp-norma)` : `right:50%;width:${w}%;background:var(--corp-avariya)`;
    return `<div class="cat"><div>${CAT[c]}<small>вес ${String(cur.category_weights[c]).replace('.', ',')}</small></div>
      <div class="bar"><b style="${style}"></b></div><div class="num ${v > 0 ? 'pos' : v < 0 ? 'neg' : ''}">${fmt(v, 1)}</div></div>`;
  }).join('');
  const live = cur.events_live;
  $('#catsNote').textContent = `В расчёте: ${live.news} новостей и ${live.signals} сигналов из показателей. ` +
    `Новостная часть ${fmt(cur.news_part, 2)}, показатели ${fmt(cur.signals_part, 2)}.`;
}

function renderContrib(list, el) {
  el.innerHTML = list.length ? list.map((i) => `
    <div class="contrib__item" data-id="${esc(i.id)}" data-kind="${i.kind}">
      <div><div class="contrib__title">${esc(i.title)}</div>
      <div class="contrib__meta">${i.kind === 'signal' ? 'показатель' : esc(i.source)} · ${dateTime(i.ts)} · влияние ${fmtInt(i.impact)}</div></div>
      <div class="num ${i.contribution > 0 ? 'pos' : 'neg'}">${fmt(i.contribution, 2)}</div>
    </div>`).join('') : '<div class="empty">Таких событий нет</div>';
}

/* ---------- Показатели ---------- */
const series = (name, since) => api(`/api/indicators?series=${encodeURIComponent(name)}${since ? '&since=' + since : ''}`);
function spark(points, color = '#121212') {
  if (points.length < 2) return '';
  const vs = points.map((p) => p.value), mn = Math.min(...vs), mx = Math.max(...vs), W = 200, H = 40;
  const pts = vs.map((v, i) => `${(i / (vs.length - 1)) * W},${H - 4 - ((v - mn) / (mx - mn || 1)) * (H - 8)}`).join(' ');
  return `<svg viewBox="0 0 ${W} ${H}" preserveAspectRatio="none"><polyline points="${pts}" fill="none" stroke="${color}" stroke-width="2" vector-effect="non-scaling-stroke"/></svg>`;
}
function change(points, days = 7) {
  if (points.length < 2) return null;
  const last = points[points.length - 1];
  const target = new Date(new Date(last.ts.slice(0, 10)).getTime() - days * 864e5).toISOString().slice(0, 10);
  const base = [...points].reverse().find((p) => p.ts.slice(0, 10) <= target) || points[0];
  return ((last.value - base.value) / base.value) * 100;
}
function kpiCard(name, value, unit, delta, deltaGood, sp, alert = false) {
  const cls = delta == null ? '' : (deltaGood ? 'pos' : 'neg');
  return `<div class="kpi${alert ? ' kpi--alert' : ''}"><div class="kpi__name">${name}</div>
    <div class="kpi__value">${value}<small>${unit}</small></div>
    <div class="kpi__delta ${cls}">${delta ?? ''}</div>${sp}</div>`;
}
async function renderKpis() {
  const since = new Date(Date.now() - 31 * 864e5).toISOString().slice(0, 10);
  const today = new Date().toISOString().slice(0, 10);
  const [gold, usd, brent, mineT, mineS, pass1, pass2, quakes] = await Promise.all([
    series('gold_usd_oz', since), series('fx_USD_KGS', since), series('brent_usd_bbl', since),
    series('weather.mine.temperature_2m_min', since), series('weather.mine.snowfall_sum', since),
    series('weather.too_ashuu.snowfall_sum', since), series('weather.otmok.snowfall_sum', since), series('quake', since),
  ]);
  const last = (p) => (p.length ? p[p.length - 1].value : null);
  const cards = [];
  const g = change(gold), u = change(usd), b = change(brent);
  cards.push(kpiCard('Золото, $ за унцию', gold.length ? Math.round(last(gold)).toLocaleString('ru-RU') : '—', '', g == null ? '' : `${fmt(g)}% за 7 дней`, g >= 0, spark(gold, '#FCB018')));
  cards.push(kpiCard('Курс доллара, сом', fmt(last(usd), 2, false), '', u == null ? '' : `${fmt(u)}% за 7 дней`, true, spark(usd)));
  cards.push(kpiCard('Нефть Brent, $ за баррель', fmt(last(brent), 1, false), '', b == null ? '' : `${fmt(b)}% за 7 дней`, b <= 0, spark(brent)));
  const past = (p) => p.filter((x) => x.ts.slice(0, 10) <= today);
  const fc = (p) => p.filter((x) => x.ts.slice(0, 10) > today);
  const tToday = past(mineT).at(-1)?.value, sToday = past(mineS).at(-1)?.value ?? 0;
  const sFc = Math.max(0, ...fc(mineS).map((x) => x.value));
  cards.push(kpiCard('Рудник (3750 м): мороз сегодня', fmt(tToday, 0, false), '°C',
    `снег сегодня ${fmt(sToday, 0, false)} см, прогноз на 3 дня до ${fmt(sFc, 0, false)} см`, sFc < 15, spark(past(mineT)), tToday <= -28 || sFc >= 15));
  const pToday = Math.max(past(pass1).at(-1)?.value ?? 0, past(pass2).at(-1)?.value ?? 0);
  const pFc = Math.max(0, ...fc(pass1).map((x) => x.value), ...fc(pass2).map((x) => x.value));
  cards.push(kpiCard('Перевалы Тоо-Ашуу и Отмок: снег', fmt(pToday, 0, false), 'см сегодня',
    `прогноз на 3 дня до ${fmt(pFc, 0, false)} см`, pFc < 10, spark(past(pass1)), pFc >= 10));
  const strong = quakes.filter((q) => q.value >= 4);
  cards.push(kpiCard('Землетрясения рядом (≤ 300 км)', String(quakes.length), 'за 30 дней',
    strong.length ? `из них M4+ : ${strong.length}` : 'сильных (M4+) не было', !strong.length, ''));
  $('#kpis').innerHTML = cards.join('');
}

/* ---------- Лента ---------- */
function renderFeed() {
  const list = state.feed.filter((e) =>
    (!state.kind || e.kind === state.kind) &&
    (!state.cat || (e.categories[state.cat] || 0) > 0) &&
    (!state.dep || (e.departments || []).includes(state.dep)));
  // По умолчанию - порядок сервера (по силе влияния); «Сначала новые» - по дате события
  if (state.sort === 'date') list.sort((a, b) => new Date(b.ts) - new Date(a.ts));
  $('#feed').innerHTML = list.length ? list.map((e) => `
    <div class="item" data-id="${esc(e.id)}" data-kind="${e.kind}">
      <div class="impact ${impactClass(e.impact)}">${fmtInt(e.impact)}</div>
      <div><div class="item__title">${esc(e.title)}</div>
        <div class="item__meta">
          ${e.forecast ? '<span class="chip chip--orange">Прогноз</span>' : ''}
          <span class="chip chip--yellow">${e.kind === 'signal' ? 'Показатель' : esc(e.source)}</span>
          ${Object.entries(e.categories || {}).filter(([, v]) => v > 0).sort((a, b) => b[1] - a[1]).slice(0, 2).map(([c]) => `<span class="chip">${CAT[c]}</span>`).join('')}
          ${(e.departments || []).slice(0, 2).map((d) => `<span class="chip">${esc(d)}</span>`).join('')}
          ${e.confidence === 'low' ? '<span class="chip">низкая уверенность</span>' : ''}
        </div></div>
      <div class="item__date">${dateTime(e.ts)}</div>
    </div>`).join('')
    : `<div class="empty">За выбранный период событий нет${state.feed.length ? ' с такими фильтрами' : ''}.</div>`;
}

async function openEvent(id, kind) {
  const e = state.feed30.find((x) => x.id === id) || state.feed.find((x) => x.id === id);
  let body = '';
  if (kind === 'news') {
    const n = await api(`/api/news/${encodeURIComponent(id)}`);
    const sc = n.score || {};
    body = eventHtml({
      title: n.title, impact: sc.impact ?? 0, tone: sc.tone, categories: sc.categories || {}, departments: sc.departments || [],
      explanation: sc.explanation_llm || sc.explanation_template || 'Оценка ещё не рассчитана.',
      technical: sc.explanation_llm ? sc.explanation_template : '',
      meta: [['Источник', esc(n.source)], ['Дата', dateTime(n.published_at)], ['Релевантность', `${sc.relevance ?? 0} из 3${sc.relevance_confidence === 'low' ? ', низкая уверенность' : ''}`],
        ['Перепечатки', n.duplicates?.length ? n.duplicates.map((d) => esc(d.source)).join(', ') : 'нет']],
      url: n.url, text: n.text, aiNewsId: id, hasAi: !!sc.explanation_llm,
    });
  } else if (e) {
    body = eventHtml({ title: e.title, impact: e.impact, tone: e.tone, categories: e.categories, departments: e.departments,
      explanation: e.explanation, meta: [['Источник', 'показатель (сигнал по порогу)'], ['Дата', dateTime(e.ts)]] });
  }
  $('#eventBody').innerHTML = body;
  $('#eventModal').hidden = false;
}

function eventHtml(ev) {
  const tone = { positive: 'Положительная', negative: 'Отрицательная', neutral: 'Нейтральная' }[ev.tone] || (ev.impact > 0 ? 'Положительная' : ev.impact < 0 ? 'Отрицательная' : 'Нейтральная');
  const cats = Object.keys(CAT).map((c) => {
    const v = ev.categories[c] || 0;
    return `<div class="cat"><div>${CAT[c]}</div><div class="bar bar--plain"><b style="left:0;width:${v * 20}%;background:${v >= 4 ? 'var(--corp-avariya)' : v >= 3 ? 'var(--corp-orange)' : 'var(--corp-yellow)'}"></b></div><div class="num">${v}</div></div>`;
  }).join('');
  return `<div class="ev__head"><div class="impact ${impactClass(ev.impact)}">${fmtInt(ev.impact)}</div><h3 class="ev__title">${esc(ev.title)}</h3></div>
    <dl class="kv"><dt>Тон для компании</dt><dd>${tone}</dd>${ev.meta.map(([k, v]) => `<dt>${k}</dt><dd>${v}</dd>`).join('')}</dl>
    <div class="ev__expl"><span id="explMain">${esc(ev.explanation)}</span>${ev.technical ? `<div class="ev__tech"><b>Расчёт системы:</b> ${esc(ev.technical)}<br><span>Пересказ сделан ИИ по готовой оценке; числа считает код системы.</span></div>` : ''}</div>
    ${ev.aiNewsId ? `<div class="ai-box"><button class="btn btn--ghost" data-explain="${esc(ev.aiNewsId)}">${ev.hasAi ? 'Пересказать ИИ заново' : 'Объяснить с помощью ИИ'}</button><div id="aiMsg"></div></div>` : ''}
    <div class="ev__grid"><div><div class="section-title"><span>Категории риска, 0–5</span><i></i></div>${cats}</div>
      <div><div class="section-title"><span>Подразделения</span><i></i></div>${ev.departments.length ? ev.departments.map((d) => `<div class="chip" style="display:inline-block;margin:0 6px 6px 0">${esc(d)}</div>`).join('') : '<div class="empty">не определены</div>'}</div></div>
    ${ev.text ? `<div class="ev__text">${esc(ev.text).replace(/\n/g, '<br>')}</div>` : ''}
    ${ev.url ? `<p class="note"><a href="${esc(ev.url)}" target="_blank" rel="noopener">Открыть источник</a></p>` : ''}`;
}

/* ---------- Загрузка ---------- */
async function loadIndex() {
  const r = await api('/api/index?days=30');
  state.index = r;
  renderHero(r.current);
  renderCats(r.current);
  renderContrib(r.current.lowered, $('#lowered'));
  renderContrib(r.current.raised, $('#raised'));
  state.feed30 = await api('/api/feed?days=30&limit=500');
  renderChart(r.history, state.feed30);
}
async function loadFeed() {
  state.feed = await api(`/api/feed?days=${state.period}&limit=300`);
  renderFeed();
}
async function loadFilters() {
  const d = await api('/api/departments');
  $('#catSel').insertAdjacentHTML('beforeend', Object.entries(d.categories).map(([k, v]) => `<option value="${k}">${esc(v.name)}</option>`).join(''));
  $('#depSel').insertAdjacentHTML('beforeend', d.departments.map((x) => `<option>${esc(x.name)}</option>`).join(''));
}
async function refresh() {
  await Promise.all([loadIndex(), loadFeed(), renderKpis()]);
}

/* ---------- Проверка новости ---------- */
function resultHtml(items) {
  return items.map((n) => {
    const sc = n.score || {};
    return `<div class="item" data-id="${esc(n.id)}" data-kind="news" style="margin-top:16px">
      <div class="impact ${impactClass(sc.impact || 0)}">${fmtInt(sc.impact || 0)}</div>
      <div><div class="item__title">${esc(n.title)}</div><div class="note" style="margin-top:4px">
      ${sc.relevance ? `Релевантность ${sc.relevance} из 3. ` : 'Не касается компании. '}${esc(sc.explanation_template || '')}</div></div>
      <div class="item__date">открыть</div></div>`;
  }).join('');
}
$('#checkForm').addEventListener('submit', async (ev) => {
  ev.preventDefault();
  const f = new FormData(ev.target);
  const body = { title: f.get('title'), text: f.get('text') || '', source: f.get('source') || 'проверка' };
  if (f.get('published_at')) body.published_at = new Date(f.get('published_at')).toISOString();
  $('#checkResult').innerHTML = '<p class="note">Оцениваем…</p>';
  try {
    const n = await api('/api/news', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) });
    $('#checkResult').innerHTML = resultHtml([n]);
    refresh();
  } catch (e) { $('#checkResult').innerHTML = `<p class="note neg">Не удалось оценить: ${esc(e.message)}</p>`; }
});
$('#checkFile').addEventListener('change', async (ev) => {
  const file = ev.target.files[0];
  if (!file) return;
  const fd = new FormData(); fd.append('file', file);
  $('#checkResult').innerHTML = '<p class="note">Загружаем и оцениваем…</p>';
  try {
    const r = await api('/api/news/upload', { method: 'POST', body: fd });
    $('#checkResult').innerHTML = `<p class="note">Оценено новостей: ${r.count}</p>` + resultHtml(r.items);
    refresh();
  } catch (e) { $('#checkResult').innerHTML = `<p class="note neg">Не удалось загрузить: ${esc(e.message)}</p>`; }
  ev.target.value = '';
});

/* ---------- События интерфейса ---------- */
document.addEventListener('click', (ev) => {
  const it = ev.target.closest('.item, .contrib__item');
  if (it && it.dataset.id) { openEvent(it.dataset.id, it.dataset.kind); return; }
  if (ev.target.matches('[data-close]') || ev.target.classList.contains('modal')) ev.target.closest('.modal').hidden = true;
});
document.addEventListener('keydown', (ev) => { if (ev.key === 'Escape') document.querySelectorAll('.modal').forEach((m) => { m.hidden = true; }); });
/* ---------- Объяснение ИИ по кнопке ---------- */
document.addEventListener('click', async (ev) => {
  const b = ev.target.closest('[data-explain]');
  if (!b) return;
  b.disabled = true; b.textContent = 'ИИ думает…';
  try {
    const r = await api(`/api/news/${encodeURIComponent(b.dataset.explain)}/explain`, { method: 'POST' });
    if (r.ok) {
      $('#aiMsg').innerHTML = `<div class="ai-msg"><b>Пересказ ИИ</b> (${esc(r.model)}): ${esc(r.text)}<br><span class="note">Числа и оценку считает код системы, ИИ только пересказывает.</span></div>`;
      b.textContent = 'Пересказать ИИ заново';
    } else {
      $('#aiMsg').innerHTML = `<div class="ai-msg">${esc(r.message)}</div>`;
      b.textContent = 'Объяснить с помощью ИИ';
    }
  } catch (e) {
    $('#aiMsg').innerHTML = `<div class="ai-msg">Не удалось обратиться к серверу: ${esc(e.message)}</div>`;
  }
  b.disabled = false;
});

/* ---------- Кнопка «Собрать новости» ---------- */
function collectInfo(st) {
  const t = (iso) => iso ? new Date(iso).toTimeString().slice(0, 5) : '';
  if (st.running) return 'Идёт сбор новостей…';
  const parts = [];
  if (st.finished_at) parts.push(`Сбор в ${t(st.finished_at)}${st.new_news != null ? `: новых ${st.new_news}` : ''}`);
  if (st.next_run_at) parts.push(`следующий в ${t(st.next_run_at)}`);
  return parts.join(', ');
}
async function pollCollect(wasRunning) {
  const st = await api('/api/collect/status');
  $('#collectInfo').textContent = collectInfo(st);
  $('#collectBtn').disabled = st.running;
  $('#collectBtn').textContent = st.running ? 'Собираем…' : 'Собрать новости';
  if (st.running) setTimeout(() => pollCollect(true), 3000);
  else if (wasRunning) refresh();
}
$('#collectBtn').addEventListener('click', async () => {
  $('#collectBtn').disabled = true;
  await api('/api/collect', { method: 'POST' });
  pollCollect(true);
});

$('#openCheck').addEventListener('click', () => { $('#checkResult').innerHTML = ''; $('#checkModal').hidden = false; });
$('#kindTabs').addEventListener('click', (ev) => {
  const b = ev.target.closest('.tab'); if (!b) return;
  document.querySelectorAll('#kindTabs .tab').forEach((t) => t.classList.toggle('is-active', t === b));
  state.kind = b.dataset.kind; renderFeed();
});
$('#sortSel').addEventListener('change', (ev) => { state.sort = ev.target.value; renderFeed(); });
$('#periodSel').addEventListener('change', (ev) => { state.period = +ev.target.value; loadFeed(); });
$('#catSel').addEventListener('change', (ev) => { state.cat = ev.target.value; renderFeed(); });
$('#depSel').addEventListener('change', (ev) => { state.dep = ev.target.value; renderFeed(); });
let rz; window.addEventListener('resize', () => { clearTimeout(rz); rz = setTimeout(() => state.index && renderChart(state.index.history, state.feed30), 150); });

loadFilters();
// Прямые ссылки: #check — окно проверки новости, #event=<id>&kind=news|signal — карточка события
(function openFromHash() {
  const h = new URLSearchParams(location.hash.slice(1));
  if (location.hash === '#check') $('#openCheck').click();
  else if (h.get('event')) setTimeout(() => openEvent(h.get('event'), h.get('kind') || 'news'), 1200);
})();
pollCollect(false);
setInterval(() => pollCollect(false), 60 * 1000);
refresh();
setInterval(refresh, 5 * 60 * 1000);
