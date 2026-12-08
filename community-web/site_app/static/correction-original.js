(() => {
  // 更正页的「原楼层」：用站内渲染器把原楼 Markdown 源渲染成与楼层一致的 HTML。
  // 渲染失败或没有 JavaScript 时，页面保留可读的 Markdown 源，不留白。
  const host = document.querySelector('[data-corr-original]');
  if (!host) return;
  const source = host.querySelector('[data-corr-source]');
  const body = host.querySelector('[data-corr-body]');
  const status = host.querySelector('[data-corr-status]');
  if (!source || !body || !status) return;

  const text = source.textContent || '';
  if (!text.trim()) {
    status.textContent = '原楼正文是空的。';
    return;
  }

  fetch('/api/v1/content/preview', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    cache: 'no-store',
    credentials: 'same-origin',
    body: JSON.stringify({ sourceMarkdown: text })
  })
    .then((response) => {
      if (!response.ok) throw new Error('preview unavailable');
      return response.json();
    })
    .then((result) => {
      if (typeof result.html !== 'string') throw new Error('invalid response');
      body.innerHTML = result.html;
      if (window.renderCommunityMath) window.renderCommunityMath(body);
      body.hidden = false;
      status.textContent = '上面是原楼当前的渲染效果，与楼层一致；下面是同一份 Markdown 源。';
    })
    .catch(() => {
      status.textContent = '暂时无法渲染原楼，下面是原楼的 Markdown 源。';
    });
})();
