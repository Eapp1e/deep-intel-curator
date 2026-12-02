/* Deep Intel Curator — Standalone Report Client Controller (Zero-CDN, Full ZH/EN i18n) */
const MEDIA_DARK = window.matchMedia ? window.matchMedia('(prefers-color-scheme: dark)') : null;
const WIDTH_ORDER = ['narrow', 'wide', 'full'];
const UI_DICT = {
  zh: {
    width: { narrow: '标准', wide: '宽屏', full: '铺满' },
    pageSizeTitle: w => '页面大小：' + w + '（点击切换）',
    pageSizeToast: w => '页面大小：' + w,
    tocLeft: '目录已切至左侧', tocRight: '目录已切至右侧',
    tocCol: '目录已收起', tocExp: '目录已展开',
    tocSideToLeft: '移到左侧', tocSideToRight: '移到右侧',
    tocSplitOpen: '展开目录', tocSplitClose: '收起目录',
    tocHeadCol: '目录标题栏已收起', tocHeadExp: '目录标题栏已展开',
    tocHeadTipOpen: '展开目录标题栏（点击或向下拖动）', tocHeadTipClose: '收起目录标题栏（点击或向上拖动）',
    copiedCite: id => '已复制 [' + id + '] 引用',
    exportedAi: ext => '已导出 AI 交接文件 (.' + ext + ')',
    copiedAi: '已复制 AI 交接上下文到剪贴板',
    langSwitchedDual: '已切换至中文报告',
    langSwitchedUiOnly: '已切换至中文界面',
    langBtnText: 'EN', langBtnTitle: 'Switch to English (切换英文)',
    searchPlaceholder: '筛选 (按 / 聚焦)...',
    injLabel: '已隔离注入提示',
    opts: {
      arch: { ALL: '全部生态', primary_authoritative: '一手权威', structured_data_artifacts: '数据 / 制品', deep_editorial: '深度专栏', community_practitioner: '讨论社区' },
      persp: { ALL: '全部视角', primary_official: '一手官方', domain_analysis: '垂直深度', community_feedback: '社区体感', data_benchmarks: '量化数据', counterevidence: '反面质疑' },
      sort: { total: '按总分', sem: '按精读分', rule: '按规则分', date: '按日期' },
    },
  },
  en: {
    width: { narrow: 'Standard', wide: 'Wide', full: 'Full' },
    pageSizeTitle: w => 'Page width: ' + w + ' (click to cycle)',
    pageSizeToast: w => 'Page width: ' + w,
    tocLeft: 'TOC moved to left', tocRight: 'TOC moved to right',
    tocCol: 'TOC collapsed', tocExp: 'TOC expanded',
    tocSideToLeft: 'Move TOC left', tocSideToRight: 'Move TOC right',
    tocSplitOpen: 'Expand TOC', tocSplitClose: 'Collapse TOC',
    tocHeadCol: 'TOC header collapsed', tocHeadExp: 'TOC header expanded',
    tocHeadTipOpen: 'Expand TOC header (click or drag down)', tocHeadTipClose: 'Collapse TOC header (click or drag up)',
    copiedCite: id => 'Copied [' + id + '] citation',
    exportedAi: ext => 'Exported AI handoff (.' + ext + ')',
    copiedAi: 'Copied AI handoff context to clipboard',
    langSwitchedDual: 'Switched to English report',
    langSwitchedUiOnly: 'Switched UI to English (add report_en.md for bilingual body)',
    langBtnText: '中', langBtnTitle: '切换为中文 (Switch to Chinese)',
    searchPlaceholder: 'Filter (press / to focus)...',
    injLabel: 'Injection isolated',
    opts: {
      arch: { ALL: 'All Archetypes', primary_authoritative: 'Primary Authority', structured_data_artifacts: 'Data / Artifacts', deep_editorial: 'Deep Editorial', community_practitioner: 'Community' },
      persp: { ALL: 'All Perspectives', primary_official: 'Primary Official', domain_analysis: 'Domain Analysis', community_feedback: 'Community Feedback', data_benchmarks: 'Data & Benchmarks', counterevidence: 'Counterevidence' },
      sort: { total: 'By Total Score', sem: 'By Semantic Score', rule: 'By Rule Score', date: 'By Date' },
    },
  },
};

let activeGrade = 'ALL';
let toastTimer = null;
let lastExpandedTocW = 280;
let tocObserver = null;

function curLang() {
  return document.documentElement.getAttribute('data-lang') === 'en' ? 'en' : 'zh';
}
function dict() { return UI_DICT[curLang()]; }

function showToast(msg) {
  const el = document.getElementById('ui-toast');
  if (!el || !msg) return;
  el.textContent = msg;
  el.classList.add('visible');
  if (toastTimer) clearTimeout(toastTimer);
  toastTimer = setTimeout(() => el.classList.remove('visible'), 1700);
}

function closeAllPopovers() {
  document.querySelectorAll('.menu-popover.open').forEach(m => m.classList.remove('open'));
  document.querySelectorAll('.pop-wrap [aria-expanded="true"]').forEach(b => {
    b.setAttribute('aria-expanded', 'false');
    b.classList.remove('open');
  });
}

function dicToggleMenu(menuId, triggerBtn, ev) {
  if (ev && ev.stopPropagation) ev.stopPropagation();
  const menu = document.getElementById(menuId);
  if (!menu) return;
  const willOpen = !menu.classList.contains('open');
  closeAllPopovers();
  if (willOpen) {
    menu.classList.add('open');
    if (triggerBtn) {
      triggerBtn.setAttribute('aria-expanded', 'true');
      triggerBtn.classList.add('open');
    }
  }
}
document.addEventListener('click', ev => {
  if (!ev.target || !ev.target.closest || !ev.target.closest('.pop-wrap')) closeAllPopovers();
});

function setLang(lang, notify) {
  const l = lang === 'en' ? 'en' : 'zh';
  const el = document.documentElement;
  el.setAttribute('data-lang', l);
  el.setAttribute('lang', l === 'en' ? 'en' : 'zh-CN');
  const d = UI_DICT[l];
  const btn = document.getElementById('lang-toggle-btn');
  if (btn) {
    btn.textContent = d.langBtnText;
    btn.title = d.langBtnTitle;
    btn.setAttribute('aria-label', d.langBtnTitle);
  }
  const titleMap = (typeof REPORT_TITLES !== 'undefined' && REPORT_TITLES) ? REPORT_TITLES : {};
  if (titleMap[l]) document.title = titleMap[l];
  const searchEl = document.getElementById('ev-search');
  if (searchEl) searchEl.placeholder = d.searchPlaceholder;
  [['arch-filter', d.opts.arch], ['persp-filter', d.opts.persp], ['sort-by', d.opts.sort]].forEach(([id, map]) => {
    const sel = document.getElementById(id);
    if (!sel) return;
    Array.from(sel.options).forEach(opt => { if (map[opt.value]) opt.textContent = map[opt.value]; });
  });
  document.querySelectorAll('[data-title-zh]').forEach(node => {
    node.title = node.getAttribute(l === 'en' ? 'data-title-en' : 'data-title-zh') || node.title;
  });
  applyPageWidth(el.getAttribute('data-width') || 'wide', false);
  applyTocState(el.getAttribute('data-toc-side') || 'right', el.getAttribute('data-toc-collapsed') === 'true', null);
  applyTocHeadState(el.getAttribute('data-toc-head-collapsed') === 'true', null);
  initTocSpy();
  try { localStorage.setItem('dic_lang', l); } catch (e) {}
  if (notify) {
    const dual = typeof HAS_DUAL_LANG !== 'undefined' && HAS_DUAL_LANG;
    showToast(dual ? d.langSwitchedDual : d.langSwitchedUiOnly);
  }
}

function toggleLang() { setLang(curLang() === 'en' ? 'zh' : 'en', true); }

function applyResolvedScheme(mode) {
  const el = document.documentElement;
  el.setAttribute('data-mode', mode);
  el.setAttribute('data-scheme', mode === 'system' ? (MEDIA_DARK && MEDIA_DARK.matches ? 'dark' : 'light') : mode);
  document.querySelectorAll('[data-mode-opt]').forEach(b => b.classList.toggle('active', b.dataset.modeOpt === mode));
}
function setColorMode(mode) {
  applyResolvedScheme(mode);
  try { localStorage.setItem('dic_mode', mode); } catch (e) {}
}
function setStyle(style, closeMenu) {
  document.documentElement.setAttribute('data-style', style);
  document.querySelectorAll('[data-style-opt]').forEach(b => b.classList.toggle('active', b.dataset.styleOpt === style));
  const dot = document.getElementById('theme-dot-cur');
  if (dot) dot.className = 'theme-dot-cur sw-' + style;
  try { localStorage.setItem('dic_style', style); } catch (e) {}
  if (closeMenu) closeAllPopovers();
}

function applyPageWidth(w, notify) {
  const val = WIDTH_ORDER.includes(w) ? w : 'wide';
  document.documentElement.setAttribute('data-width', val);
  const lbl = dict().width[val];
  const btn = document.getElementById('page-size-btn');
  if (btn) {
    btn.title = dict().pageSizeTitle(lbl);
    btn.classList.toggle('is-active', val === 'full');
  }
  try { localStorage.setItem('dic_width', val); } catch (e) {}
  if (notify) showToast(dict().pageSizeToast(lbl));
}
function cyclePageWidth() {
  const cur = document.documentElement.getAttribute('data-width') || 'wide';
  applyPageWidth(WIDTH_ORDER[(WIDTH_ORDER.indexOf(cur) + 1) % WIDTH_ORDER.length], true);
}

function applyTocWidth(px) {
  const clamped = Math.max(170, Math.min(520, Math.round(px)));
  lastExpandedTocW = clamped;
  document.documentElement.style.setProperty('--toc-w', clamped + 'px');
  try { localStorage.setItem('dic_toc_w', String(clamped)); } catch (e) {}
}

function applyTocState(side, collapsed, notify) {
  const s = (side === 'left' || side === 'right') ? side : 'right';
  const c = Boolean(collapsed);
  document.documentElement.setAttribute('data-toc-side', s);
  document.documentElement.setAttribute('data-toc-collapsed', c ? 'true' : 'false');
  const sideBtn = document.getElementById('toc-side-btn');
  if (sideBtn) sideBtn.title = s === 'right' ? dict().tocSideToLeft : dict().tocSideToRight;
  const st = document.getElementById('toc-splitter-toggle');
  if (st) { st.setAttribute('aria-expanded', c ? 'false' : 'true'); st.title = c ? dict().tocSplitOpen : dict().tocSplitClose; }
  try { localStorage.setItem('dic_toc_side', s); localStorage.setItem('dic_toc_collapsed', c ? '1' : '0'); } catch (e) {}
  if (notify) showToast(notify);
}

function applyTocHeadState(collapsed, notify) {
  const c = Boolean(collapsed);
  document.documentElement.setAttribute('data-toc-head-collapsed', c ? 'true' : 'false');
  const hdiv = document.getElementById('toc-head-divider');
  if (hdiv) { hdiv.setAttribute('aria-expanded', c ? 'false' : 'true'); hdiv.title = c ? dict().tocHeadTipOpen : dict().tocHeadTipClose; }
  try { localStorage.setItem('dic_toc_head_collapsed', c ? '1' : '0'); } catch (e) {}
  if (notify) showToast(notify);
}

function toggleTocSide() {
  const next = (document.documentElement.getAttribute('data-toc-side') || 'right') === 'right' ? 'left' : 'right';
  const col = document.documentElement.getAttribute('data-toc-collapsed') === 'true';
  applyTocState(next, col, next === 'left' ? dict().tocLeft : dict().tocRight);
}
function toggleTocCollapse() {
  const cur = document.documentElement.getAttribute('data-toc-collapsed') === 'true';
  const side = document.documentElement.getAttribute('data-toc-side') || 'right';
  if (cur) applyTocWidth(lastExpandedTocW || 280);
  applyTocState(side, !cur, !cur ? dict().tocCol : dict().tocExp);
}
function toggleTocHeadCollapse() {
  const cur = document.documentElement.getAttribute('data-toc-head-collapsed') === 'true';
  applyTocHeadState(!cur, !cur ? dict().tocHeadCol : dict().tocHeadExp);
}

function initTocSpy() {
  if (tocObserver) { tocObserver.disconnect(); tocObserver = null; }
  if (!('IntersectionObserver' in window)) return;
  const links = Array.from(document.querySelectorAll('#toc-nav a[data-toc]')).filter(a => a.offsetParent !== null);
  if (!links.length) return;
  tocObserver = new IntersectionObserver(entries => {
    entries.forEach(en => {
      if (en.isIntersecting) links.forEach(l => l.classList.toggle('is-active', l.dataset.toc === en.target.id));
    });
  }, { rootMargin: '-72px 0px -72% 0px', threshold: 0.01 });
  links.forEach(l => { const t = document.getElementById(l.dataset.toc); if (t) tocObserver.observe(t); });
}

function switchTab(tab, btn) {
  document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
  const tBtn = btn || document.querySelector('.tab-btn[data-tab="' + tab + '"]');
  if (tBtn) tBtn.classList.add('active');
  document.querySelectorAll('.view').forEach(v => v.classList.remove('active'));
  const panel = document.getElementById('view-' + tab);
  if (panel) panel.classList.add('active');
  document.documentElement.setAttribute('data-active-tab', tab);
  window.scrollTo({ top: 0, behavior: 'instant' });
}

function jumpToSection(anchorId) {
  if (!anchorId) return;
  switchTab('report', null);
  setTimeout(() => { const el = document.getElementById(anchorId); if (el) el.scrollIntoView({ behavior: 'smooth', block: 'start' }); }, 30);
}

function filterByMatrix(arch, persp) {
  switchTab('ledger', null);
  activeGrade = 'ALL';
  document.querySelectorAll('.f-btn').forEach((b, i) => b.classList.toggle('active', i === 0));
  document.getElementById('arch-filter').value = arch || 'ALL';
  document.getElementById('persp-filter').value = persp || 'ALL';
  document.getElementById('ev-search').value = '';
  applyFilters();
  const list = document.getElementById('ev-list');
  if (list) list.scrollIntoView({ behavior: 'smooth', block: 'start' });
}

function jumpToCard(eid) {
  switchTab('ledger', null);
  const card = document.getElementById('card-' + eid);
  if (!card) return;
  if (card.style.display === 'none') {
    activeGrade = 'ALL';
    document.querySelectorAll('.f-btn').forEach((b, i) => b.classList.toggle('active', i === 0));
    document.getElementById('arch-filter').value = 'ALL';
    document.getElementById('persp-filter').value = 'ALL';
    document.getElementById('ev-search').value = '';
    applyFilters();
  }
  setTimeout(() => {
    card.scrollIntoView({ behavior: 'smooth', block: 'center' });
    card.classList.add('spotlight');
    setTimeout(() => card.classList.remove('spotlight'), 1600);
  }, 30);
}

function setGrade(grade, btn) {
  activeGrade = grade;
  document.querySelectorAll('.f-btn').forEach(b => b.classList.remove('active'));
  if (btn) btn.classList.add('active');
  applyFilters();
}

function applyFilters() {
  const arch = document.getElementById('arch-filter').value;
  const persp = document.getElementById('persp-filter').value;
  const q = (document.getElementById('ev-search').value || '').trim().toLowerCase();
  const rows = document.querySelectorAll('.ev-row');
  let shown = 0;
  rows.forEach(card => {
    const vis = (activeGrade === 'ALL' || card.dataset.grade === activeGrade)
      && (arch === 'ALL' || card.dataset.arch === arch)
      && (persp === 'ALL' || card.dataset.persp === persp)
      && (!q || (card.dataset.search || '').includes(q));
    card.style.display = vis ? '' : 'none';
    if (vis) shown++;
  });
  const cntEl = document.getElementById('ev-count');
  if (cntEl) cntEl.textContent = shown + '/' + rows.length;
}

function sortCards() {
  const key = document.getElementById('sort-by').value;
  const list = document.getElementById('ev-list');
  Array.from(list.querySelectorAll('.ev-row')).sort((a, b) =>
    key === 'date' ? (b.dataset.date || '').localeCompare(a.dataset.date || '') : parseFloat(b.dataset[key] || '0') - parseFloat(a.dataset[key] || '0')
  ).forEach(c => list.appendChild(c));
}

function copyViaTextarea(text) {
  try {
    const ta = document.createElement('textarea');
    ta.value = text; ta.setAttribute('readonly', '');
    ta.style.cssText = 'position:fixed;top:-9999px;left:-9999px';
    document.body.appendChild(ta); ta.select();
    const ok = document.execCommand('copy');
    document.body.removeChild(ta);
    return Boolean(ok);
  } catch (e) { return false; }
}
function copyTextToClipboard(text) {
  return (navigator.clipboard && navigator.clipboard.writeText)
    ? navigator.clipboard.writeText(text).then(() => true).catch(() => copyViaTextarea(text))
    : Promise.resolve(copyViaTextarea(text));
}

function copyCite(eid, btn) {
  const row = EXPORT_DATA.find(r => r.id === eid);
  if (!row) return;
  copyTextToClipboard('- [' + row.id + '] ' + row.title + ' (' + row.domain + ', ' + row.date + ') — ' + row.url);
  if (btn) { btn.classList.add('copied'); setTimeout(() => btn.classList.remove('copied'), 1200); }
  showToast(dict().copiedCite(eid));
}

function downloadBlob(content, mime, filename) {
  const a = document.createElement('a');
  a.href = URL.createObjectURL(new Blob([content], { type: mime }));
  a.download = filename;
  document.body.appendChild(a); a.click(); document.body.removeChild(a);
  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
}

function exportAiHandoff(fmt) {
  closeAllPopovers();
  const isJson = fmt === 'json';
  const ext = isJson ? 'json' : 'md';
  downloadBlob(
    isJson ? JSON.stringify(AI_HANDOFF_JSON, null, 2) + '\n' : AI_HANDOFF_MD,
    isJson ? 'application/json;charset=utf-8;' : 'text/markdown;charset=utf-8;',
    'ai_handoff_' + AI_HANDOFF_SLUG + '.' + ext
  );
  showToast(dict().exportedAi(ext));
}

function copyAiHandoff() {
  closeAllPopovers();
  copyTextToClipboard(AI_HANDOFF_MD).then(ok => ok ? showToast(dict().copiedAi) : exportAiHandoff('md'));
}

function exportCsv() {
  const visible = new Set(Array.from(document.querySelectorAll('.ev-row')).filter(el => el.style.display !== 'none').map(el => el.dataset.eid));
  const cols = ['id', 'grade', 'total', 'rule', 'sem', 'archetype', 'perspective', 'role', 'fulltext', 'date', 'domain', 'title', 'url'];
  const esc = v => '"' + String(v ?? '').replace(/"/g, '""') + '"';
  const lines = [cols.join(','), ...EXPORT_DATA.filter(r => visible.has(r.id)).map(r => cols.map(k => esc(r[k])).join(','))];
  downloadBlob('\uFEFF' + lines.join('\r\n'), 'text/csv;charset=utf-8;', 'evidence_ledger.csv');
}

(function initControls() {
  const splitter = document.getElementById('toc-splitter');
  const splitToggle = document.getElementById('toc-splitter-toggle');
  const rail = document.getElementById('toc-rail');
  if (splitter && rail) {
    if (splitToggle) {
      splitToggle.addEventListener('pointerdown', ev => ev.stopPropagation());
      splitToggle.addEventListener('click', ev => { ev.stopPropagation(); toggleTocCollapse(); });
    }
    let dragging = false, moved = false, startedCol = false, startX = 0, startW = 280, snapCol = false;
    splitter.addEventListener('pointerdown', ev => {
      if (ev.target && ev.target.closest && ev.target.closest('#toc-splitter-toggle')) return;
      dragging = true; moved = false; snapCol = false;
      startedCol = document.documentElement.getAttribute('data-toc-collapsed') === 'true';
      startX = ev.clientX; startW = startedCol ? 0 : (rail.getBoundingClientRect().width || lastExpandedTocW || 280);
      document.body.classList.add('is-resizing');
      if (splitter.setPointerCapture) splitter.setPointerCapture(ev.pointerId);
      ev.preventDefault();
    });
    splitter.addEventListener('pointermove', ev => {
      if (!dragging) return;
      const side = document.documentElement.getAttribute('data-toc-side') || 'right';
      const delta = ev.clientX - startX;
      if (Math.abs(delta) > 4) moved = true;
      if (startedCol) {
        if ((side === 'left' ? delta : -delta) > 26) {
          startedCol = false; startX = ev.clientX; startW = Math.max(190, lastExpandedTocW || 280);
          applyTocWidth(startW); applyTocState(side, false, null);
        }
        return;
      }
      const rawW = side === 'left' ? (startW + delta) : (startW - delta);
      if (rawW < 105) { snapCol = true; document.documentElement.style.setProperty('--toc-w', '170px'); }
      else { snapCol = false; applyTocWidth(rawW); }
    });
    const endDrag = () => {
      if (!dragging) return;
      dragging = false; document.body.classList.remove('is-resizing');
      if (snapCol) applyTocState(document.documentElement.getAttribute('data-toc-side') || 'right', true, dict().tocCol);
    };
    splitter.addEventListener('pointerup', endDrag);
    splitter.addEventListener('pointercancel', endDrag);
    splitter.addEventListener('click', ev => {
      if (ev.target && ev.target.closest && ev.target.closest('#toc-splitter-toggle')) return;
      if (moved) { moved = false; return; }
      toggleTocCollapse();
    });
  }

  const hdiv = document.getElementById('toc-head-divider');
  if (hdiv) {
    let dragging = false, startY = 0, acted = false;
    hdiv.addEventListener('pointerdown', ev => {
      dragging = true; acted = false; startY = ev.clientY;
      if (hdiv.setPointerCapture) hdiv.setPointerCapture(ev.pointerId);
    });
    hdiv.addEventListener('pointermove', ev => {
      if (!dragging || acted) return;
      const dy = ev.clientY - startY;
      const isCol = document.documentElement.getAttribute('data-toc-head-collapsed') === 'true';
      if (dy < -14 && !isCol) { acted = true; applyTocHeadState(true, dict().tocHeadCol); }
      else if (dy > 14 && isCol) { acted = true; applyTocHeadState(false, dict().tocHeadExp); }
    });
    hdiv.addEventListener('pointerup', () => { dragging = false; });
    hdiv.addEventListener('pointercancel', () => { dragging = false; acted = false; });
    hdiv.addEventListener('click', () => { if (acted) { acted = false; return; } toggleTocHeadCollapse(); });
    hdiv.addEventListener('keydown', ev => { if (ev.key === 'Enter' || ev.key === ' ') { ev.preventDefault(); toggleTocHeadCollapse(); } });
  }

  const el = document.documentElement;
  let mode = el.getAttribute('data-mode') || 'system', style = el.getAttribute('data-style') || 'paper',
      lang = el.getAttribute('data-lang') || 'zh', width = 'wide', side = 'right', col = false, hcol = false, tw = 280;
  try {
    const g = k => localStorage.getItem(k);
    if (['light', 'dark', 'system'].includes(g('dic_mode'))) mode = g('dic_mode');
    if (['paper', 'swiss', 'nordic', 'sepia', 'mono'].includes(g('dic_style'))) style = g('dic_style');
    if (['zh', 'en'].includes(g('dic_lang'))) lang = g('dic_lang');
    if (WIDTH_ORDER.includes(g('dic_width'))) width = g('dic_width');
    if (['left', 'right'].includes(g('dic_toc_side'))) side = g('dic_toc_side');
    if (g('dic_toc_collapsed') === '1') col = true;
    if (g('dic_toc_head_collapsed') === '1') hcol = true;
    const ptw = parseInt(g('dic_toc_w') || '', 10);
    if (Number.isFinite(ptw) && ptw >= 170 && ptw <= 520) tw = ptw;
  } catch (e) {}
  setStyle(style, false);
  applyResolvedScheme(mode);
  applyTocWidth(tw);
  applyPageWidth(width, false);
  applyTocState(side, col, null);
  applyTocHeadState(hcol, null);
  setLang(lang, false);
  if (MEDIA_DARK && MEDIA_DARK.addEventListener) {
    MEDIA_DARK.addEventListener('change', () => { if (el.getAttribute('data-mode') === 'system') applyResolvedScheme('system'); });
  }

  window.addEventListener('scroll', () => {
    const h = document.documentElement, max = h.scrollHeight - h.clientHeight;
    document.getElementById('read-progress').style.width = (max > 0 ? Math.min(100, Math.max(0, (h.scrollTop / max) * 100)) : 0) + '%';
    const bt = document.getElementById('back-top');
    if (bt) bt.classList.toggle('visible', window.scrollY > 420);
  }, { passive: true });

  const pop = document.getElementById('cite-popover');
  if (pop) {
    const showPop = node => {
      const d = CITE_DATA[node.dataset.cite];
      if (!d) return;
      pop.replaceChildren();
      const head = document.createElement('div'); head.className = 'pop-head mono';
      const l = document.createElement('strong'); l.textContent = '[' + d.id + '] ' + d.grade + ' · ' + d.total;
      const r = document.createElement('span'); r.textContent = d.rule + ' + ' + d.sem;
      head.append(l, r);
      const t = document.createElement('div'); t.className = 'pop-title'; t.textContent = d.title;
      const m = document.createElement('div'); m.className = 'pop-meta';
      const archLbl = curLang() === 'en' ? (d.arch_en || d.arch) : d.arch;
      m.textContent = d.domain + ' · ' + d.date + (archLbl ? ' · ' + archLbl : '') + (d.inj ? ' · ' + dict().injLabel : '');
      pop.append(head, t, m);
      if (d.fact) { const f = document.createElement('div'); f.className = 'pop-fact'; f.textContent = d.fact; pop.append(f); }
      const rect = node.getBoundingClientRect(), pw = pop.offsetWidth || 340, ph = pop.offsetHeight || 128;
      pop.style.top = Math.max(12, rect.top > ph + 20 ? rect.top - ph - 8 : Math.min(window.innerHeight - ph - 12, rect.bottom + 8)) + 'px';
      pop.style.left = Math.min(window.innerWidth - pw - 16, Math.max(12, rect.left - 32)) + 'px';
      pop.classList.add('visible');
    };
    document.querySelectorAll('.cite-ref[data-cite]').forEach(n => {
      n.addEventListener('mouseenter', () => showPop(n));
      n.addEventListener('focus', () => showPop(n));
      n.addEventListener('mouseleave', () => pop.classList.remove('visible'));
      n.addEventListener('blur', () => pop.classList.remove('visible'));
    });
  }

  document.addEventListener('keydown', ev => {
    if (ev.key === 'Escape') { if (pop) pop.classList.remove('visible'); closeAllPopovers(); }
    if (ev.key === '/' && document.activeElement && !['INPUT', 'TEXTAREA', 'SELECT'].includes(document.activeElement.tagName)) {
      const ledger = document.getElementById('view-ledger');
      if (ledger && ledger.classList.contains('active')) {
        ev.preventDefault();
        const inp = document.getElementById('ev-search');
        if (inp) inp.focus();
      }
    }
  });
})();
