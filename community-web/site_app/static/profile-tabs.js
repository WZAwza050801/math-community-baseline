(() => {
  // 公开主页的 Tab 与页内搜索。数据全部由服务端渲染，这里只做切换与过滤；
  // 没有 JavaScript 时 Tab 栏保持隐藏，四个面板全部可读。
  const row = document.querySelector('[data-pf-tabs]');
  if (!row) return;
  const tabs = row.querySelectorAll('[data-pf-tab]');
  const panels = document.querySelectorAll('[data-pf-panel]');
  const search = row.querySelector('[data-pf-search]');
  const list = document.querySelector('[data-pf-list]');
  const noMatch = document.querySelector('[data-pf-nomatch]');
  if (!tabs.length || !panels.length) return;

  row.hidden = false;

  function filter() {
    if (!search || !list) return;
    const query = search.value.trim().toLowerCase();
    const rows = list.querySelectorAll('.pf-row');
    let shown = 0;
    for (const item of rows) {
      const hit = !query || (item.textContent || '').toLowerCase().includes(query);
      item.hidden = !hit;
      if (hit) shown += 1;
    }
    if (noMatch) noMatch.hidden = !(query && rows.length > 0 && shown === 0);
  }

  function show(name) {
    for (const tab of tabs) {
      if (tab.getAttribute('data-pf-tab') === name) tab.setAttribute('aria-current', 'page');
      else tab.removeAttribute('aria-current');
    }
    for (const panel of panels) {
      panel.hidden = panel.getAttribute('data-pf-panel') !== name;
    }
    filter();
  }

  for (const tab of tabs) {
    tab.addEventListener('click', () => show(tab.getAttribute('data-pf-tab')));
  }
  if (search) search.addEventListener('input', filter);
  show('topics');
})();
