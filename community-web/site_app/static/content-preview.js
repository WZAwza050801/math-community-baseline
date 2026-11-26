(() => {
  document.querySelectorAll('[data-content-preview]').forEach((preview) => {
    const form = preview.closest('form');
    const input = form.querySelector('textarea[name="sourceMarkdown"]');
    const button = preview.querySelector('[data-preview-button]');
    const output = preview.querySelector('[data-preview-output]');
    const status = preview.querySelector('[data-preview-status]');
    let generation = 0;
    input.addEventListener('input', () => {
      generation += 1;
      output.hidden = true;
      output.replaceChildren();
      status.textContent = '内容已更改，请更新预览。';
    });
    button.addEventListener('click', async () => {
      const current = ++generation;
      output.hidden = true;
      output.replaceChildren();
      if (!input.value.trim()) {
        status.textContent = '请先填写正文。';
        return;
      }
      status.textContent = '正在生成预览…';
      try {
        const response = await fetch('/api/v1/content/preview', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          cache: 'no-store',
          credentials: 'same-origin',
          body: JSON.stringify({ sourceMarkdown: input.value })
        });
        if (!response.ok) throw new Error('preview unavailable');
        const result = await response.json();
        if (current !== generation) return;
        if (typeof result.html !== 'string') throw new Error('invalid response');
        output.innerHTML = result.html;
        if (window.renderCommunityMath) window.renderCommunityMath(output);
        output.hidden = false;
        status.textContent = '预览仅供核对，尚未发表。';
      } catch (_) {
        if (current === generation) status.textContent = '暂时无法预览，正文仍在编辑框中。';
      }
    });
  });
})();
