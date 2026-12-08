/* Mathesis · 讨论页行内回复编辑器（片 4 · 方案 C）
   - 楼层上的「回复」在有 JS 时展开本楼下方的编辑器，没有 JS 时仍是跳独立回复页的普通链接；
   - 提交走 POST /api/v1/discussions/{id}/replies，省略 quoteRef，即真正的「不引用回复」；
   - 编辑器与 MathLive 首次展开时才载入，读帖的游客与登录用户都不必先下载近 2 MB 的脚本。 */
(function () {
  "use strict";

  var form = document.getElementById("ed-reply");
  if (!form) return;

  var topicId = form.getAttribute("data-ed-topic");
  var csrf = form.getAttribute("data-ed-csrf");
  var textarea = form.querySelector('textarea[name="sourceMarkdown"]');
  var errorBox = form.querySelector("[data-ed-error]");
  var submitButton = form.querySelector('button[type="submit"]');
  var instance = null;
  var openFloor = null;
  var loading = null;

  function setError(text) {
    if (!errorBox) return;
    errorBox.textContent = text || "";
    errorBox.hidden = !text;
  }

  function newIntent() {
    var bytes = new Uint8Array(8);
    if (window.crypto && window.crypto.getRandomValues) window.crypto.getRandomValues(bytes);
    else for (var i = 0; i < 8; i++) bytes[i] = Math.floor(Math.random() * 256);
    return "intent-" + Array.prototype.map.call(bytes, function (x) {
      return ("0" + x.toString(16)).slice(-2);
    }).join("");
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var node = document.createElement("script");
      node.src = src;
      node.onload = resolve;
      node.onerror = function () { reject(new Error(src)); };
      document.head.appendChild(node);
    });
  }

  function loadStyle(href) {
    return new Promise(function (resolve) {
      var node = document.createElement("link");
      node.rel = "stylesheet";
      node.href = href;
      node.onload = resolve;
      node.onerror = resolve;
      document.head.appendChild(node);
    });
  }

  function ensureEditor() {
    if (window.MathesisEditor) return Promise.resolve(true);
    if (loading) return loading;
    loading = loadStyle("/static/vendor/mathlive/mathlive-fonts.css")
      .then(function () { return loadScript("/static/vendor/mathlive/mathlive.min.js"); })
      .then(function () { return loadScript("/static/vendor/mathesis-editor.js"); })
      .then(function () { return !!window.MathesisEditor; })
      .catch(function () { return false; });
    return loading;
  }

  function mount() {
    if (instance || !window.MathesisEditor) return instance;
    instance = window.MathesisEditor.mount({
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
    for (var i = 0; i < modes.length; i++) modes[i].hidden = false;
    return instance;
  }

  function close() {
    form.hidden = true;
    openFloor = null;
    setError("");
  }

  function open(trigger) {
    var floor = trigger.closest(".floor");
    if (!floor) return;
    if (openFloor === floor && !form.hidden) { close(); return; }
    close();
    openFloor = floor;
    form.querySelector("[data-ed-no]").textContent = trigger.getAttribute("data-ed-no") || "";
    form.querySelector("[data-ed-author]").textContent = trigger.getAttribute("data-ed-author") || "";
    form.querySelector('input[name="intentId"]').value = newIntent();
    textarea.value = "";
    floor.insertAdjacentElement("afterend", form);
    form.hidden = false;
    setError("正在载入编辑器…");

    ensureEditor().then(function (ready) {
      if (form.hidden) return;
      if (!ready) {
        setError("编辑器没有载入成功，可以直接在这里写；也可以改用独立回复页。");
        textarea.focus();
        return;
      }
      setError("");
      var editor = mount();
      if (editor && typeof editor.setMarkdown === "function") {
        editor.setMarkdown("");
        editor.focus();
      } else {
        textarea.focus();
      }
    });
  }

  document.addEventListener("click", function (event) {
    var opener = event.target.closest ? event.target.closest("[data-ed-open]") : null;
    if (opener) {
      event.preventDefault();
      open(opener);
      return;
    }
    var closer = event.target.closest ? event.target.closest("[data-ed-close]") : null;
    if (closer) {
      event.preventDefault();
      close();
    }
  });

  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape" || form.hidden) return;
    if (document.querySelector("dialog[open]")) return;
    if (form.hasAttribute("data-panel")) return;
    close();
  });

  form.addEventListener("submit", function (event) {
    event.preventDefault();
    var body = textarea.value.trim();
    if (!body) {
      setError("请先写下你的回复。");
      if (instance && typeof instance.focus === "function") instance.focus();
      else textarea.focus();
      return;
    }
    setError("");
    if (submitButton) submitButton.disabled = true;

    fetch("/api/v1/discussions/" + topicId + "/replies", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({
        sourceMarkdown: body,
        intentId: form.querySelector('input[name="intentId"]').value
      })
    }).then(function (response) {
      return response.json().catch(function () { return {}; }).then(function (data) {
        return { ok: response.ok, data: data };
      });
    }).then(function (result) {
      if (submitButton) submitButton.disabled = false;
      if (!result.ok) {
        var error = (result.data && result.data.error) || {};
        setError(error.message || "提交没有成功，内容已保留，请稍后再试。");
        return;
      }
      var data = result.data || {};
      if (data.state && data.state !== "published") {
        setError("回复已提交，等站务审核通过后公开。");
        textarea.value = "";
        if (instance && typeof instance.setMarkdown === "function") instance.setMarkdown("");
        return;
      }
      // 只换 hash 不会重新取楼层：先把地址栏改到新楼层，再强制重载一次
      if (data.postNumber) window.location.hash = "#post-" + data.postNumber;
      window.location.reload();
    }).catch(function () {
      if (submitButton) submitButton.disabled = false;
      setError("网络没有连上，内容已保留，请稍后再试。");
    });
  });
})();
