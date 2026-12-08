(() => {
  // 列表行的「复制链接」。按钮默认 hidden，没有 JavaScript 或没有剪贴板权限时不会出现死按钮。
  const cells = document.querySelectorAll('[data-copy-link]');
  if (!cells.length || !navigator.clipboard) return;

  for (const cell of cells) {
    const button = cell.querySelector('button');
    if (!button) continue;
    const label = button.textContent;
    cell.hidden = false;
    button.addEventListener('click', async () => {
      const url = new URL(cell.getAttribute('data-copy-link'), location.origin).href;
      try {
        await navigator.clipboard.writeText(url);
        button.textContent = '已复制';
      } catch (_) {
        button.textContent = '复制失败';
      }
      window.setTimeout(() => { button.textContent = label; }, 1600);
    });
  }
})();
