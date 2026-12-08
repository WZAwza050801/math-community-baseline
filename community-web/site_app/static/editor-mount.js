(function () {
  "use strict";

  // 双栏编辑器只在 MathesisEditor 就绪时挂载；没挂载时 sourceMarkdown 仍是可提交的普通 textarea。
  // 回复页（reply.html）与更正页（correction.html）共用：form.ed[data-ed-mount]。
  var forms = document.querySelectorAll("form.ed[data-ed-mount]");
  if (!forms.length || !window.MathesisEditor) return;

  for (var i = 0; i < forms.length; i++) mount(forms[i]);

  function mount(form) {
    var textarea = form.querySelector('textarea[name="sourceMarkdown"]');
    var error = form.querySelector("[data-ed-error]");

    var instance = window.MathesisEditor.mount({
      root: form,
      surface: form.querySelector("[data-ed-surface]"),
      textarea: textarea,
      toolbar: form.querySelector("[data-ed-toolbar]"),
      mathPanel: form.querySelector("[data-ed-math]"),
      mathField: form.querySelector("[data-ed-mathfield]"),
      linkPanel: form.querySelector("[data-ed-link]"),
      linkInput: form.querySelector("[data-ed-link-input]"),
      codeHost: form.querySelector("[data-ed-code]"),
      previewHost: form.querySelector("[data-ed-preview]"),
      previewStatus: form.querySelector("[data-ed-preview-status]"),
      placeholder: form.getAttribute("data-ed-placeholder") || ""
    });
    form.mathesisEditor = instance;

    var modes = form.querySelectorAll(".ed-modes");
    for (var j = 0; j < modes.length; j++) modes[j].hidden = false;

    // 编辑器接管后 textarea 被隐藏，浏览器不再替我们做 required 校验（还会报「不可聚焦」），
    // 所以摘掉 required，改成提交前自检；没挂载编辑器的页面仍然走浏览器原生校验。
    if (textarea) textarea.removeAttribute("required");

    form.addEventListener("submit", function (event) {
      if (error) error.hidden = true;
      if (textarea && !textarea.value.trim()) {
        event.preventDefault();
        if (error) {
          error.textContent = form.getAttribute("data-ed-empty") || "请先写下正文。";
          error.hidden = false;
        }
        if (instance && typeof instance.focus === "function") instance.focus();
        else if (textarea) textarea.focus();
      }
    });
  }
})();
