/* Warn before leaving a form with unsaved changes.
 *
 * Any <form data-unsaved-warning> is watched. Once something in it changes:
 * - clicking a link on the page opens a dialog: save and go there, leave
 *   without saving, or stay. "Save and leave" submits the form with
 *   action=save and next=<the link>, so the server saves and then follows it.
 * - closing the tab, reloading, the browser's Back button or any other way of
 *   leaving shows the browser's own "Leave site?" prompt.
 * Submitting the form itself never warns.
 *
 * Accessibility: the dialog is a native <dialog> opened with showModal(), so
 * focus moves into it and stays there, Escape means "Stay on this page", and
 * focus returns to the link afterwards. Without JavaScript nothing changes.
 */
(function () {
  "use strict";

  function serialize(form) {
    var parts = [];
    Array.prototype.forEach.call(form.elements, function (el) {
      if (!el.name || el.type === "submit" || el.type === "button") return;
      if (el.type === "file") { parts.push(el.name + "=" + el.files.length); return; }
      if ((el.type === "checkbox" || el.type === "radio") && !el.checked) return;
      parts.push(el.name + "=" + el.value);
    });
    return parts.join("&");
  }

  function buildDialog(form) {
    var dialog = document.createElement("dialog");
    dialog.className = "unsaved-dialog";
    dialog.setAttribute("aria-labelledby", "unsaved-title");
    dialog.setAttribute("aria-describedby", "unsaved-desc");
    dialog.innerHTML =
      '<h2 id="unsaved-title">You have unsaved changes</h2>' +
      '<p id="unsaved-desc">If you leave this page now, your changes will be lost.</p>' +
      '<div class="unsaved-actions">' +
      '<button type="button" class="button" data-choice="save">Save and leave</button>' +
      '<button type="button" class="button secondary danger" data-choice="leave">Leave without saving</button>' +
      '<button type="button" class="button secondary" data-choice="stay">Stay on this page</button>' +
      "</div>";
    document.body.appendChild(dialog);
    return dialog;
  }

  function guard(form) {
    var initial = serialize(form);
    var touched = false;
    var leaving = false;
    var dialog = null;
    var target = null;
    var opener = null;

    function dirty() { return !leaving && (touched || serialize(form) !== initial); }

    // Toolbar buttons (lists, tables) change the text without a keypress.
    form.addEventListener("click", function (e) {
      if (e.target.closest && e.target.closest(".rte-toolbar button")) touched = true;
    });
    form.addEventListener("submit", function () { leaving = true; });

    window.addEventListener("beforeunload", function (e) {
      if (!dirty()) return undefined;
      e.preventDefault();
      e.returnValue = "";
      return "";
    });

    function close(choice) {
      dialog.close();
      if (choice === "save") {
        var next = form.querySelector('input[name="next"]');
        if (!next) {
          next = document.createElement("input");
          next.type = "hidden";
          next.name = "next";
          form.appendChild(next);
        }
        next.value = target;
        var action = document.createElement("input");
        action.type = "hidden";
        action.name = "action";
        action.value = "save";
        form.appendChild(action);
        leaving = true;
        if (form.requestSubmit) form.requestSubmit(); else { form.dispatchEvent(new Event("submit")); form.submit(); }
      } else if (choice === "leave") {
        leaving = true;
        window.location.href = target;
      } else if (opener) {
        opener.focus();
      }
    }

    document.addEventListener("click", function (e) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
      var link = e.target.closest && e.target.closest("a[href]");
      if (!link || link.target === "_blank" || link.hasAttribute("download")) return;
      var href = link.getAttribute("href");
      if (!href || href.charAt(0) === "#" || /^(mailto|tel|javascript):/i.test(href)) return;
      if (!dirty() || typeof HTMLDialogElement === "undefined") return; // the browser prompt still applies
      e.preventDefault();
      target = link.href;
      opener = link;
      if (!dialog) {
        dialog = buildDialog(form);
        dialog.addEventListener("click", function (ev) {
          var b = ev.target.closest("button[data-choice]");
          if (b) close(b.getAttribute("data-choice"));
        });
        dialog.addEventListener("cancel", function (ev) { ev.preventDefault(); close("stay"); });
      }
      dialog.showModal();
      dialog.querySelector('[data-choice="save"]').focus();
    });
  }

  function init() {
    Array.prototype.forEach.call(document.querySelectorAll("form[data-unsaved-warning]"), guard);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", init); else init();
})();
