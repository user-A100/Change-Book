const $ = (selector, root = document) => root.querySelector(selector);
const $$ = (selector, root = document) => [...root.querySelectorAll(selector)];
const state = { summary: null, categories: [], categoryStats: [], txPage: 1, txTotal: 0, txPageSize: 30, txScope: null, charts: {}, trendGranularity: 'month', largestGranularity: 'transaction', overviewCount: 8, overviewUnit: 'month' };

const money = value => `¥${Number(value || 0).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
const escapeHtml = value => String(value ?? '').replace(/[&<>'"]/g, char => ({'&':'&amp;','<':'&lt;','>':'&gt;',"'":'&#39;','"':'&quot;'}[char]));
const directionName = { expense: '支出', income: '收入', neutral: '中性' };
const palette = () => {
  const css = getComputedStyle(document.documentElement);
  return ['--green', '--red', '--amber', '--ink-2', '--muted', '--line-strong'].map(key => css.getPropertyValue(key).trim());
};

async function api(url, options = {}) {
  const response = await fetch(url, options);
  const type = response.headers.get('content-type') || '';
  const body = type.includes('json') ? await response.json() : await response.text();
  if (!response.ok) throw new Error(body.error || `请求失败（${response.status}）`);
  return body;
}

let toastTimer;
function toast(message, error = false) {
  const node = $('#toast');
  node.textContent = message;
  node.className = `toast show${error ? ' error' : ''}`;
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => node.className = 'toast', 3200);
}

function go(page) {
  $$('.page').forEach(node => node.classList.toggle('active', node.id === `page-${page}`));
  $$('.nav-item').forEach(node => node.classList.toggle('active', node.dataset.page === page));
  document.body.classList.remove('menu-open');
  window.scrollTo({ top: 0, behavior: 'smooth' });
  if (page === 'trends') loadTrends();
  if (page === 'categories') loadCategoryPage();
  if (page === 'transactions') loadTransactions();
  if (page === 'import') loadInfo();
  setTimeout(resizeCharts, 80);
}

async function loadSummary() {
  const summary = await api('/api/stats/summary');
  state.summary = summary;
  const empty = summary.total_count === 0;
  $('#empty-state').classList.toggle('hidden', !empty);
  $('#overview-content').classList.toggle('hidden', empty);
  $('#month-net').textContent = Number(summary.month_net).toLocaleString('zh-CN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  $('#net-total').textContent = money(summary.net_consumption);
  $('#refund-total').textContent = money(summary.matched_refunds);
  $('#daily-average').textContent = money(summary.average_daily);
  $('#income-total').textContent = money(summary.income);
  $('#active-days').textContent = `${summary.active_days} 天`;
  renderLargest();
  $('#total-count').textContent = `${summary.total_count} 笔`;
  const change = $('#month-change');
  change.className = 'change-pill';
  if (summary.month_change_pct === null) change.textContent = '暂无上月对比';
  else {
    const up = summary.month_change_pct > 0;
    change.classList.add(up ? 'up' : 'down');
    change.textContent = `较上月${up ? '增加' : '减少'} ${Math.abs(summary.month_change_pct)}%`;
  }
  if (summary.date_range.length) {
    $('#data-period').textContent = `${summary.date_range[0].slice(0,10)} — ${summary.date_range[1].slice(0,10)} · ${summary.total_count} 笔`;
    fillYears(summary.date_range);
  } else $('#data-period').textContent = '等待第一笔账单';
  if (!empty) await Promise.all([loadOverviewTrend(), loadCategories(), loadRecent()]);
}

function periodLabel(kind, value) {
  if (!value) return '—';
  if (kind === 'day') { const [y,m,d] = value.split('-'); return `${y}年${Number(m)}月${Number(d)}日`; }
  if (kind === 'month') { const [y,m] = value.split('-'); return `${y}年${Number(m)}月`; }
  if (kind === 'year') return `${value}年`;
  return value;
}

function renderLargest() {
  const row = state.summary?.largest_periods?.[state.largestGranularity];
  $('#largest-amount').textContent = money(row?.amount);
  $('#largest-name').textContent = row ? (state.largestGranularity === 'transaction' ? row.label : periodLabel(state.largestGranularity, row.period)) : '暂无数据';
  $('#largest-open').disabled = !row;
}

function openTransactionScope(scope) {
  state.txScope = scope;
  state.txPage = 1;
  $('#tx-search').value = '';
  $('#tx-direction').value = scope.direction || '';
  $('#tx-category').value = '';
  $('#tx-sort').value = 'time_desc';
  $('#tx-scope-label').textContent = `正在查看：${scope.label}`;
  $('#tx-scope').classList.remove('hidden');
  go('transactions');
}

function clearTransactionScope() {
  state.txScope = null;
  state.txPage = 1;
  $('#tx-scope').classList.add('hidden');
  loadTransactions();
}

function chart(id) {
  if (!window.echarts) return null;
  if (state.charts[id]) state.charts[id].dispose();
  state.charts[id] = echarts.init(document.getElementById(id));
  return state.charts[id];
}

function chartText() {
  const css = getComputedStyle(document.documentElement);
  return { ink: css.getPropertyValue('--ink').trim(), muted: css.getPropertyValue('--muted').trim(), line: css.getPropertyValue('--line').trim(), paper: css.getPropertyValue('--paper').trim() };
}

async function loadOverviewTrend() {
  state.overviewCount = Number($('#overview-count').value || 8);
  state.overviewUnit = $('#overview-unit').value || 'month';
  const rows = await api(`/api/stats/trend?granularity=${state.overviewUnit}`);
  const recent = rows.slice(-state.overviewCount);
  const instance = chart('overview-trend');
  if (!instance) return;
  const colors = palette(), text = chartText();
  instance.setOption({
    animationDuration: 600,
    grid: { left: 12, right: 10, top: 34, bottom: 10, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: value => money(value), backgroundColor: text.ink, borderWidth: 0, textStyle: { color: text.paper } },
    legend: { top: 0, right: 0, textStyle: { color: text.muted, fontSize: 10 }, itemWidth: 12, itemHeight: 7 },
    xAxis: { type: 'category', data: recent.map(r => r.period), axisLine: { lineStyle: { color: text.line } }, axisTick: { show: false }, axisLabel: { color: text.muted, fontSize: 10 } },
    yAxis: { type: 'value', splitLine: { lineStyle: { color: text.line, type: 'dashed' } }, axisLabel: { color: text.muted, fontSize: 9, formatter: value => value >= 1000 ? `${value/1000}k` : value } },
    series: [
      { name: '净消费', type: 'bar', cursor: 'pointer', data: recent.map(r => r.expense), barMaxWidth: 22, itemStyle: { color: colors[1], borderRadius: [4,4,0,0] } },
      { name: '收入', type: 'bar', cursor: 'pointer', data: recent.map(r => r.income), barMaxWidth: 22, itemStyle: { color: colors[0], borderRadius: [4,4,0,0] } },
    ]
  });
  instance.off('click');
  instance.on('click', params => {
    const row = recent[params.dataIndex];
    if (!row) return;
    const unitNames = { day: '日', week: '周', month: '月', year: '年' };
    const income = params.seriesName === '收入';
    openTransactionScope({
      label: `${row.period} · ${income ? '收入' : '净消费'}明细`, start: row.start, end: row.end,
      direction: income ? 'income' : '', nonRefundIncome: income, netConsumption: !income,
      unitLabel: unitNames[state.overviewUnit],
    });
  });
}

async function loadCategories() {
  state.categoryStats = await api('/api/stats/categories');
  const top = state.categoryStats.slice(0, 6);
  const max = Math.max(...top.map(row => row.amount), 1);
  $('#category-mini').innerHTML = top.length ? top.map(row => `
    <div class="mini-row"><span>${escapeHtml(row.category)}</span><div class="mini-track"><i style="width:${Math.max(3,row.amount/max*100)}%"></i></div><strong>${money(row.amount)}</strong></div>
  `).join('') : '<p class="muted">暂无消费分类</p>';
}

async function loadRecent() {
  const data = await api('/api/transactions?page=1&page_size=6');
  $('#recent-list').innerHTML = data.items.map(row => `
    <div class="ledger-entry"><span class="entry-date">${escapeHtml(row.occurred_at.slice(5,16))}</span><i class="entry-dot"></i>
      <div class="entry-main"><strong>${escapeHtml(row.counterparty || row.tx_type || '未知交易')}</strong><span>${escapeHtml(row.description || row.note || row.tx_type)}</span></div>
      <span class="entry-category">${escapeHtml(row.category)}</span><span class="entry-amount ${row.direction}">${row.direction === 'income' ? '+' : row.direction === 'expense' ? '−' : ''}${money(row.amount)}</span>
    </div>`).join('');
}

async function loadTrends() {
  await Promise.all([renderTrend(), renderHeatmap(), renderHuman()]);
}

async function renderTrend() {
  const rows = await api(`/api/stats/trend?granularity=${state.trendGranularity}`);
  const instance = chart('trend-chart');
  if (!instance) return;
  const colors = palette(), text = chartText();
  instance.setOption({
    grid: { left: 14, right: 18, top: 46, bottom: 16, containLabel: true },
    tooltip: { trigger: 'axis', valueFormatter: value => money(value), backgroundColor: text.ink, borderWidth: 0, textStyle: { color: text.paper } },
    legend: { top: 5, right: 5, textStyle: { color: text.muted }, itemWidth: 18, itemHeight: 8 },
    xAxis: { type: 'category', data: rows.map(r => r.period), boundaryGap: false, axisLine: { lineStyle: { color: text.line } }, axisTick: { show: false }, axisLabel: { color: text.muted, hideOverlap: true } },
    yAxis: { type: 'value', splitLine: { lineStyle: { color: text.line, type: 'dashed' } }, axisLabel: { color: text.muted, formatter: v => v >= 1000 ? `${v/1000}k` : v } },
    series: [
      { name: '净消费', type: 'line', smooth: .25, symbolSize: 6, data: rows.map(r => r.expense), lineStyle: { width: 2, color: colors[1] }, itemStyle: { color: colors[1] }, areaStyle: { color: { type:'linear', x:0,y:0,x2:0,y2:1,colorStops:[{offset:0,color:colors[1]+'55'},{offset:1,color:colors[1]+'00'}] } } },
      { name: '收入', type: 'line', smooth: .25, symbolSize: 6, data: rows.map(r => r.income), lineStyle: { width: 2, color: colors[0] }, itemStyle: { color: colors[0] } }
    ]
  });
}

function fillYears(range) {
  const node = $('#heat-year');
  if (node.dataset.filled) return;
  const start = Number(range[0].slice(0,4)), end = Number(range[1].slice(0,4));
  node.add(new Option('近 12 个月', 'rolling'));
  for (let year = end; year >= start; year--) node.add(new Option(`${year} 年`, year));
  node.dataset.filled = '1';
}

function localDate(date) {
  const pad = value => String(value).padStart(2, '0');
  return `${date.getFullYear()}-${pad(date.getMonth()+1)}-${pad(date.getDate())}`;
}

function selectedHeatmapRange() {
  const selected = $('#heat-year').value || 'rolling';
  if (selected !== 'rolling') return { start: `${selected}-01-01`, end: `${selected}-12-31` };
  const today = new Date();
  return { start: localDate(new Date(today.getFullYear(), today.getMonth()-11, 1)), end: localDate(today) };
}

async function renderHeatmap() {
  const range = selectedHeatmapRange();
  const rows = await api(`/api/stats/heatmap?start=${range.start}&end=${range.end}`);
  const instance = chart('heatmap-chart');
  if (!instance) return;
  const colors = palette(), text = chartText(), max = Math.max(...rows.map(r => r.amount), 1);
  instance.setOption({
    tooltip: { formatter: p => `${p.value[0]}<br>消费 ${money(p.value[1])}<br><span style="font-size:10px;opacity:.75">点击查看明细</span>`, backgroundColor: text.ink, borderWidth: 0, textStyle: { color: text.paper } },
    visualMap: { min: 0, max, calculable: false, orient: 'horizontal', right: 5, top: 0, itemWidth: 10, itemHeight: 70, text: ['多','少'], textStyle: { color: text.muted }, inRange: { color: [text.paper, colors[0]+'55', colors[0]] } },
    calendar: { top: 48, left: 38, right: 18, range: [range.start, range.end], cellSize: ['auto', 16], splitLine: { show: false }, itemStyle: { color: text.paper, borderColor: text.line, borderWidth: 2 }, yearLabel: { show: false }, monthLabel: { color: text.muted, fontSize: 10 }, dayLabel: { color: text.muted, fontSize: 9, firstDay: 1, nameMap: 'ZH' } },
    series: [{ type: 'heatmap', coordinateSystem: 'calendar', cursor: 'pointer', data: rows.map(r => [r.date, r.amount]) }]
  });
  instance.off('click');
  instance.on('click', params => {
    const date = params.value?.[0];
    if (!date) return;
    const [year, month, day] = date.split('-');
    openTransactionScope({ label: `${year}年${Number(month)}月${Number(day)}日消费明细`, start: date, end: date, consumption: true });
  });
}

async function renderHuman() {
  const rows = await api('/api/stats/human');
  const max = Math.max(...rows.map(r => r.amount), 1);
  $('#human-list').innerHTML = rows.length ? rows.slice(0,12).map((row, index) => `
    <div class="rank-row"><span class="rank-index">${String(index+1).padStart(2,'0')}</span><div class="rank-name"><strong>${escapeHtml(row.counterparty || '未命名')}</strong><span>${escapeHtml(row.tx_type)} · ${directionName[row.direction]}</span></div><div class="rank-bar"><i style="width:${row.amount/max*100}%"></i></div><strong class="rank-value">${money(row.amount)}</strong></div>
  `).join('') : '<p class="muted">暂无转账或红包记录</p>';
}

async function loadCategoryPage() {
  const [rows, rules] = await Promise.all([api('/api/stats/categories'), api('/api/rules')]);
  state.categoryStats = rows;
  const instance = chart('category-chart');
  if (instance) {
    const colors = palette(), text = chartText();
    instance.setOption({
      tooltip: { trigger:'item', formatter: p => `${p.name}<br>${money(p.value)} · ${p.percent}%`, backgroundColor:text.ink,borderWidth:0,textStyle:{color:text.paper} },
      color: colors,
      series: [{ type:'pie', radius:['47%','72%'], center:['50%','48%'], padAngle:2, itemStyle:{borderRadius:5}, label:{color:text.ink,formatter:'{b}\n{d}%'}, labelLine:{lineStyle:{color:text.line}}, data:rows.map(r=>({name:r.category,value:r.amount})) }],
      graphic: [{type:'text',left:'center',top:'45%',style:{text:'净消费',fill:text.muted,font:'11px Microsoft YaHei'}},{type:'text',left:'center',top:'52%',style:{text:money(rows.reduce((s,r)=>s+r.amount,0)),fill:text.ink,font:'600 18px Bahnschrift'}}]
    });
  }
  const max = Math.max(...rows.map(r => r.amount), 1);
  $('#category-ranks').innerHTML = rows.map((row,index)=>`
    <div class="rank-row"><span class="rank-index">${String(index+1).padStart(2,'0')}</span><div class="rank-name"><strong>${escapeHtml(row.category)}</strong><span>${row.count} 笔</span></div><div class="rank-bar"><i style="width:${row.amount/max*100}%"></i></div><strong class="rank-value">${money(row.amount)}</strong></div>`).join('') || '<p class="muted">暂无分类数据</p>';
  renderRules(rules);
}

function renderRules(rules) {
  $('#rules-list').innerHTML = rules.map(rule => `<span class="rule-chip"><span>${escapeHtml(rule.keyword)} → <b>${escapeHtml(rule.category)}</b></span><button data-rule-delete="${rule.id}" title="删除规则">×</button></span>`).join('');
}

async function loadCategoryOptions() {
  state.categories = await api('/api/categories');
  const options = state.categories.map(c => `<option value="${escapeHtml(c)}">${escapeHtml(c)}</option>`).join('');
  $('#tx-category').innerHTML = `<option value="">全部分类</option>${options}`;
}

async function loadTransactions() {
  const params = new URLSearchParams({ page: state.txPage, page_size: state.txPageSize });
  if ($('#tx-search').value.trim()) params.set('q', $('#tx-search').value.trim());
  if ($('#tx-direction').value) params.set('direction', $('#tx-direction').value);
  if ($('#tx-category').value) params.set('category', $('#tx-category').value);
  if ($('#tx-sort').value) params.set('sort', $('#tx-sort').value);
  if (state.txScope) {
    if (state.txScope.id) params.set('id', state.txScope.id);
    params.set('start', state.txScope.start);
    params.set('end', state.txScope.end);
    if (state.txScope.netConsumption) params.set('net_consumption', '1');
    if (state.txScope.consumption) params.set('consumption', '1');
    if (state.txScope.nonRefundIncome) params.set('non_refund_income', '1');
  }
  updateSortIndicators();
  const data = await api(`/api/transactions?${params}`);
  state.txTotal = data.total;
  const categoryOptions = row => [...new Set([...state.categories, row.category])].sort().map(c => `<option ${c===row.category?'selected':''}>${escapeHtml(c)}</option>`).join('');
  $('#tx-body').innerHTML = data.items.map(row => `<tr>
    <td><span class="entry-date">${escapeHtml(row.occurred_at)}</span></td>
    <td><div class="cell-main"><strong>${escapeHtml(row.counterparty || '未知交易')}</strong><small>${escapeHtml(row.description || row.note || row.transaction_id)}</small></div></td>
    <td><span class="direction-tag ${row.direction}">${escapeHtml(row.tx_type || directionName[row.direction])}</span></td>
    <td><select class="select category-select" data-tx-category="${row.id}">${categoryOptions(row)}</select></td>
    <td><input type="checkbox" class="consumption-toggle" data-tx-consumption="${row.id}" ${row.is_consumption?'checked':''} aria-label="是否计入消费"></td>
    <td class="align-right amount-cell ${row.direction}">${row.direction==='income'?'+':row.direction==='expense'?'−':''}${money(row.amount)}</td>
  </tr>`).join('');
  const pages = Math.max(1, Math.ceil(data.total / state.txPageSize));
  $('#tx-page').textContent = `第 ${state.txPage} / ${pages} 页 · ${data.total} 笔`;
  $('#tx-prev').disabled = state.txPage <= 1;
  $('#tx-next').disabled = state.txPage >= pages;
}

function updateSortIndicators() {
  const sort = $('#tx-sort').value || 'time_desc';
  $$('[data-sort-column]').forEach(header => {
    const field = header.dataset.sortColumn;
    const active = sort.startsWith(field);
    const direction = sort.endsWith('_asc') ? 'ascending' : 'descending';
    header.setAttribute('aria-sort', active ? direction : 'none');
    header.querySelector('.sort-header span').textContent = active ? (direction === 'ascending' ? '↑' : '↓') : '↕';
    header.querySelector('.sort-header').classList.toggle('active', active);
  });
}

function applyTransactionSort(sort) {
  $('#tx-sort').value = sort;
  state.txPage = 1;
  loadTransactions();
}

async function updateTransaction(id, changes) {
  await api(`/api/transactions/${id}`, { method:'PATCH', headers:{'Content-Type':'application/json'}, body:JSON.stringify(changes) });
  toast('交易已更新');
  await Promise.all([loadSummary(), loadCategoryOptions()]);
}

async function loadInfo() {
  const info = await api('/api/info');
  $('#database-path').textContent = info.database;
}

async function loadDemo() {
  const result = await api('/api/demo', { method:'POST' });
  toast(`已载入 ${result.inserted} 条脱敏示例数据`);
  await Promise.all([loadSummary(), loadCategoryOptions()]);
  go('overview');
}

function resizeCharts() { Object.values(state.charts).forEach(instance => instance.resize()); }

$$('.nav-item').forEach(button => button.addEventListener('click', () => go(button.dataset.page)));
$$('[data-go]').forEach(button => button.addEventListener('click', () => go(button.dataset.go)));
$('#mobile-menu').addEventListener('click', () => document.body.classList.toggle('menu-open'));
$('#theme-toggle').addEventListener('click', async () => {
  const next = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
  document.documentElement.dataset.theme = next;
  localStorage.setItem('lqb-theme', next);
  const active = $('.page.active').id.replace('page-','');
  if (active === 'overview' && state.summary?.total_count) await Promise.all([loadOverviewTrend(), loadCategories()]);
  if (active === 'trends') await loadTrends();
  if (active === 'categories') await loadCategoryPage();
});
window.addEventListener('resize', resizeCharts);

$('#trend-granularity').addEventListener('click', event => {
  const button = event.target.closest('button'); if (!button) return;
  $$('#trend-granularity button').forEach(b => b.classList.toggle('active', b === button));
  state.trendGranularity = button.dataset.value; renderTrend();
});
$('#heat-year').addEventListener('change', renderHeatmap);
$('#overview-count').addEventListener('change', loadOverviewTrend);
$('#overview-unit').addEventListener('change', loadOverviewTrend);

$('#rule-form').addEventListener('submit', async event => {
  event.preventDefault();
  const formElement = event.currentTarget;
  const form = new FormData(formElement);
  try {
    await api('/api/rules', { method:'POST', headers:{'Content-Type':'application/json'}, body:JSON.stringify(Object.fromEntries(form)) });
    formElement.reset(); toast('分类规则已添加'); await loadCategoryPage();
  } catch (error) { toast(error.message, true); }
});
$('#rules-list').addEventListener('click', async event => {
  const button = event.target.closest('[data-rule-delete]'); if (!button) return;
  try { await api(`/api/rules/${button.dataset.ruleDelete}`, {method:'DELETE'}); button.closest('.rule-chip').remove(); toast('规则已删除'); }
  catch(error) { toast(error.message, true); }
});
$('#rebuild-rules').addEventListener('click', async () => {
  try { const result = await api('/api/rules/rebuild', {method:'POST'}); toast(`已重新分类 ${result.rebuilt} 条记录`); await Promise.all([loadSummary(),loadCategoryPage()]); }
  catch(error) { toast(error.message,true); }
});

$('#tx-filter').addEventListener('click', () => { state.txPage=1; loadTransactions(); });
$('#tx-sort').addEventListener('change', event => applyTransactionSort(event.target.value));
$('#tx-head').addEventListener('click', event => {
  const button = event.target.closest('[data-sort-field]');
  if (!button) return;
  const field = button.dataset.sortField;
  const current = $('#tx-sort').value;
  applyTransactionSort(current === `${field}_desc` ? `${field}_asc` : `${field}_desc`);
});
$('#tx-scope-clear').addEventListener('click', clearTransactionScope);
$('#month-net-link').addEventListener('click', () => {
  if (!state.summary) return;
  const [year, month] = state.summary.month_start.split('-');
  openTransactionScope({ label: `${year}年${Number(month)}月净消费明细`, start: state.summary.month_start, end: state.summary.month_end, netConsumption: true });
});
$('#largest-granularity').addEventListener('change', event => { state.largestGranularity = event.target.value; renderLargest(); });
$('#largest-open').addEventListener('click', () => {
  const kind = state.largestGranularity;
  const row = state.summary?.largest_periods?.[kind];
  if (!row) return;
  const names = { transaction: '最大单笔消费', day: '最大单日消费', month: '最大单月消费', year: '最大单年消费' };
  openTransactionScope({
    label: `${names[kind]} · ${kind === 'transaction' ? row.label : periodLabel(kind, row.period)}`,
    start: row.start, end: row.end, id: kind === 'transaction' ? row.id : null,
    netConsumption: kind !== 'transaction', consumption: kind === 'transaction',
  });
});
$('#tx-search').addEventListener('keydown', event => { if(event.key==='Enter'){state.txPage=1;loadTransactions();} });
$('#tx-prev').addEventListener('click', () => { if(state.txPage>1){state.txPage--;loadTransactions();} });
$('#tx-next').addEventListener('click', () => { state.txPage++;loadTransactions(); });
$('#tx-body').addEventListener('change', event => {
  if(event.target.matches('[data-tx-category]')) updateTransaction(event.target.dataset.txCategory,{category:event.target.value});
  if(event.target.matches('[data-tx-consumption]')) updateTransaction(event.target.dataset.txConsumption,{is_consumption:event.target.checked});
});

const fileInput = $('#bill-file'), dropZone = $('#drop-zone');
fileInput.addEventListener('change', () => $('#file-name').textContent = fileInput.files[0]?.name || '单个文件最大 50 MB');
['dragenter','dragover'].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); dropZone.classList.add('dragging'); }));
['dragleave','drop'].forEach(name => dropZone.addEventListener(name, event => { event.preventDefault(); dropZone.classList.remove('dragging'); }));
dropZone.addEventListener('drop', event => { if(event.dataTransfer.files.length){ fileInput.files=event.dataTransfer.files; $('#file-name').textContent=fileInput.files[0].name; } });
$('#import-form').addEventListener('submit', async event => {
  event.preventDefault();
  const form = event.currentTarget;
  const resultBox = $('#import-result'), button = $('#import-submit');
  button.disabled = true; button.textContent = '正在本机解析…';
  try {
    const result = await api('/api/import', {method:'POST',body:new FormData(form)});
    resultBox.className='result-box';
    resultBox.innerHTML=`<strong>导入完成</strong><br>解析 ${result.parsed} 笔，新增 ${result.inserted} 笔，跳过重复 ${result.duplicates} 笔，匹配退款 ${result.refunds_linked} 笔。`;
    form.reset(); $('#file-name').textContent='单个文件最大 50 MB';
    await Promise.all([loadSummary(),loadCategoryOptions()]); toast('账单导入完成');
  } catch(error) { resultBox.className='result-box error'; resultBox.textContent=error.message; toast(error.message,true); }
  finally { button.disabled=false; button.textContent='开始导入'; }
});

$('#load-demo').addEventListener('click', loadDemo);
$('#load-demo-settings').addEventListener('click', loadDemo);
$('#restore-file').addEventListener('change', async event => {
  if(!event.target.files[0]) return;
  const form = new FormData(); form.append('file',event.target.files[0]);
  try { await api('/api/restore',{method:'POST',body:form}); toast('数据库已恢复'); await Promise.all([loadSummary(),loadCategoryOptions()]); }
  catch(error){ toast(error.message,true); }
  event.target.value='';
});
$('#reset-data').addEventListener('click', async () => {
  const confirm = $('#reset-confirm').value;
  try { const result=await api('/api/data',{method:'DELETE',headers:{'Content-Type':'application/json'},body:JSON.stringify({confirm})}); toast(`已清空 ${result.deleted} 条交易`); $('#reset-confirm').value=''; await Promise.all([loadSummary(),loadCategoryOptions()]); go('overview'); }
  catch(error){ toast(error.message,true); }
});

(async function init(){
  try { await Promise.all([loadSummary(),loadCategoryOptions(),loadInfo()]); }
  catch(error) { toast(`初始化失败：${error.message}`, true); }
})();
