/* Mathesis · 站点交互（无依赖） */
(function () {
  "use strict";

  // 打开 / 关闭对话框
  document.addEventListener("click", function (event) {
    var opener = event.target.closest("[data-dialog]");
    if (opener) {
      var dialog = document.getElementById(opener.getAttribute("data-dialog"));
      if (dialog && typeof dialog.showModal === "function") {
        event.preventDefault();
        // 有后果的动作进对话框，楼层菜单先收起，关掉对话框后不留一个开着的下拉
        document.querySelectorAll("details.floor-tools[open]").forEach(function (menu) {
          menu.removeAttribute("open");
        });
        dialog.showModal();
      }
      return;
    }
    var closer = event.target.closest("[data-close]");
    if (closer) {
      var owner = closer.closest("dialog");
      if (owner) owner.close();
      return;
    }
    // 点击楼层菜单外部时收起菜单
    var openMenus = document.querySelectorAll("details.floor-tools[open]");
    openMenus.forEach(function (menu) {
      if (!menu.contains(event.target)) menu.removeAttribute("open");
    });
  });

  // Esc 收起所有楼层菜单
  document.addEventListener("keydown", function (event) {
    if (event.key !== "Escape") return;
    document.querySelectorAll("details.floor-tools[open]").forEach(function (menu) {
      menu.removeAttribute("open");
    });
  });

  // "/" 聚焦搜索框
  document.addEventListener("keydown", function (event) {
    if (event.key !== "/" || event.metaKey || event.ctrlKey || event.altKey) return;
    var tag = (event.target.tagName || "").toLowerCase();
    if (tag === "input" || tag === "textarea" || tag === "select") return;
    var input = document.getElementById("q");
    if (input) {
      event.preventDefault();
      input.focus();
    }
  });
})();
