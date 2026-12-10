/* Syllabrary formatted text editor.
 *
 * Progressive enhancement: every <textarea data-rich> becomes an editing area
 * with a formatting toolbar. The textarea stays in the form (hidden) and is
 * kept up to date, so the form submits as normal. Without JavaScript the
 * textarea is used directly and plain text is turned into paragraphs.
 *
 * Only a small set of tags is kept (headings, bold, italic, lists, links,
 * tables). The server sanitizes everything again when it is saved and shown;
 * the cleanup here just keeps pasted text tidy while editing.
 *
 * Accessibility: the toolbar is a single tab stop (arrow keys move between
 * buttons), buttons report their state with aria-pressed, the editing area
 * is a labelled multi-line textbox, Tab is never trapped, and changes such as
 * "Row added" are announced through a live region.
 */
(function () {
  "use strict";

  var KEEP = {
    P: [], BR: [], H3: [], H4: [], STRONG: [], EM: [], UL: [], OL: [], LI: [], BLOCKQUOTE: [],
    A: ["href"], TABLE: [], CAPTION: [], THEAD: [], TBODY: [], TR: [],
    TH: ["scope", "colspan", "rowspan"], TD: ["colspan", "rowspan"]
  };
  var RENAME = { B: "STRONG", I: "EM", H1: "H3", H2: "H3", H5: "H4", H6: "H4", DIV: "P" };
  var DROP = { SCRIPT: 1, STYLE: 1, META: 1, LINK: 1, TITLE: 1, HEAD: 1, OBJECT: 1, IFRAME: 1, TEMPLATE: 1 };
  var uid = 0;

  function safeHref(href) {
    return /^(https?:|mailto:)/i.test((href || "").trim());
  }

  /* Rebuild a node tree using only allowed tags and attributes. */
  function cleanChildren(from, to, doc) {
    Array.prototype.forEach.call(from.childNodes, function (node) {
      if (node.nodeType === 3) { to.appendChild(doc.createTextNode(node.nodeValue)); return; }
      if (node.nodeType !== 1 || DROP[node.nodeName]) return;
      var name = RENAME[node.nodeName] || node.nodeName;
      if (!KEEP[name]) { cleanChildren(node, to, doc); return; } // unwrap: keep the text
      var el = doc.createElement(name);
      KEEP[name].forEach(function (attr) {
        var v = node.getAttribute(attr);
        if (v === null) return;
        if (attr === "href" && !safeHref(v)) return;
        if (attr === "scope" && v !== "col" && v !== "row") return;
        el.setAttribute(attr, v);
      });
      cleanChildren(node, el, doc);
      to.appendChild(el);
    });
  }

  function cleanHTML(html) {
    var parsed = new DOMParser().parseFromString("<body>" + html + "</body>", "text/html");
    var out = document.createElement("div");
    cleanChildren(parsed.body, out, document);
    return out.innerHTML;
  }

  function escapeText(text) {
    var d = document.createElement("div");
    d.textContent = text;
    return d.innerHTML;
  }

  function textToHTML(text) {
    text = (text || "").trim();
    if (!text) return "";
    return text.split(/\n\s*\n/).map(function (para) {
      return "<p>" + escapeText(para).replace(/\n/g, "<br>") + "</p>";
    }).join("");
  }

  function looksLikeHTML(value) {
    return /^\s*<(p|h[1-6]|ul|ol|table|blockquote|div)[\s>]/i.test(value || "");
  }

  function enhance(textarea) {
    uid += 1;
    var id = "rte-" + uid;
    var label = textarea.id ? document.querySelector('label[for="' + textarea.id + '"]') : null;
    if (label && !label.id) label.id = id + "-label";

    var wrap = document.createElement("div");
    wrap.className = "rte";

    var toolbar = document.createElement("div");
    toolbar.className = "rte-toolbar";
    toolbar.setAttribute("role", "toolbar");
    toolbar.setAttribute("aria-label", "Formatting" + (label ? ": " + label.textContent.trim() : ""));
    toolbar.setAttribute("aria-controls", id);

    var area = document.createElement("div");
    area.id = id;
    area.className = "rte-area";
    area.contentEditable = "true";
    area.setAttribute("role", "textbox");
    area.setAttribute("aria-multiline", "true");
    if (label) area.setAttribute("aria-labelledby", label.id);
    var described = (textarea.getAttribute("aria-describedby") || "").split(/\s+/).filter(function (d) {
      return d && document.getElementById(d);
    });
    var help = document.createElement("p");
    help.className = "rte-help";
    help.id = id + "-help";
    help.textContent = "Use the toolbar for headings, lists, links and tables. Ctrl+B bold, Ctrl+I italic, Ctrl+K link. Press Tab to leave the text area.";
    described.push(help.id);
    area.setAttribute("aria-describedby", described.join(" "));
    if (textarea.getAttribute("aria-required")) area.setAttribute("aria-required", "true");

    var status = document.createElement("p");
    status.className = "visually-hidden";
    status.setAttribute("role", "status");

    var value = textarea.value;
    area.innerHTML = cleanHTML(looksLikeHTML(value) ? value : textToHTML(value));

    function sync() { textarea.value = area.innerHTML; }
    function announce(msg) { status.textContent = ""; setTimeout(function () { status.textContent = msg; }, 50); }

    function selectionInArea() {
      var sel = window.getSelection();
      if (!sel.rangeCount) return null;
      var node = sel.getRangeAt(0).startContainer;
      return area.contains(node) ? node : null;
    }
    function closest(node, name) {
      while (node && node !== area) {
        if (node.nodeName === name) return node;
        node = node.parentNode;
      }
      return null;
    }
    function exec(cmd, arg) {
      area.focus();
      document.execCommand(cmd, false, arg === undefined ? null : arg);
      sync();
      refresh();
    }
    function block(tag) {
      var node = selectionInArea();
      var current = node && (closest(node, "H3") || closest(node, "H4"));
      // Pressing the same heading button again turns it back into a paragraph.
      exec("formatBlock", current && current.nodeName === tag.toUpperCase() ? "<p>" : "<" + tag + ">");
    }
    function link() {
      var node = selectionInArea();
      var existing = node && closest(node, "A");
      var url = window.prompt("Link address (starting with https://, http:// or mailto:)", existing ? existing.getAttribute("href") : "https://");
      if (url === null) { area.focus(); return; }
      url = url.trim();
      if (!url) { exec("unlink"); announce("Link removed."); return; }
      if (!/^[a-z]+:/i.test(url)) url = (url.indexOf("@") > 0 ? "mailto:" : "https://") + url;
      if (!safeHref(url)) { announce("Links must start with https://, http:// or mailto:."); area.focus(); return; }
      var sel = window.getSelection();
      if (!existing && sel.isCollapsed) {
        exec("insertHTML", '<a href="' + escapeText(url).replace(/"/g, "&quot;") + '">' + escapeText(url) + "</a>");
      } else {
        exec("createLink", url);
      }
      announce("Link added. Make the link text describe where it goes.");
    }
    function insertTable() {
      var cols = parseInt(window.prompt("How many columns? (1 to 8)", "3"), 10);
      if (!cols) { area.focus(); return; }
      var rows = parseInt(window.prompt("How many rows below the heading row? (1 to 30)", "3"), 10);
      if (!rows) { area.focus(); return; }
      cols = Math.max(1, Math.min(cols, 8));
      rows = Math.max(1, Math.min(rows, 30));
      var table = document.createElement("table"), r, c;
      var head = table.createTHead().insertRow();
      for (c = 1; c <= cols; c++) {
        var th = document.createElement("th");
        th.scope = "col";
        th.textContent = "Heading " + c;
        head.appendChild(th);
      }
      var body = table.createTBody();
      for (r = 0; r < rows; r++) {
        var row = body.insertRow();
        for (c = 0; c < cols; c++) row.insertCell().appendChild(document.createElement("br"));
      }
      // Put the table after the top-level block holding the cursor (lists and
      // tables can't hold a table), replacing it if it is empty.
      var node = selectionInArea(), top = null;
      while (node && node !== area) { top = node; node = node.parentNode; }
      var after = document.createElement("p");
      after.appendChild(document.createElement("br"));
      if (top && top.nodeType === 1 && !top.textContent.trim() && top.nodeName === "P") {
        area.replaceChild(table, top);
      } else if (top) {
        area.insertBefore(table, top.nextSibling);
      } else {
        area.appendChild(table);
      }
      area.insertBefore(after, table.nextSibling);
      var first = head.cells[0], range = document.createRange();
      area.focus();
      range.selectNodeContents(first);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      sync();
      refresh();
      announce("Table added with " + cols + " columns and " + rows + " rows. Replace the headings with your own.");
    }
    function currentRow() {
      var node = selectionInArea();
      return node && closest(node, "TR");
    }
    function addRow() {
      var tr = currentRow();
      if (!tr) { announce("Put the cursor in a table first."); area.focus(); return; }
      var table = closest(tr, "TABLE");
      var body = table.tBodies[0] || table.appendChild(document.createElement("tbody"));
      var row = document.createElement("tr");
      for (var i = 0; i < tr.cells.length; i++) {
        var td = document.createElement("td");
        td.appendChild(document.createElement("br"));
        row.appendChild(td);
      }
      if (tr.parentNode.nodeName === "TBODY") tr.parentNode.insertBefore(row, tr.nextSibling);
      else body.insertBefore(row, body.firstChild);
      placeCaret(row.cells[0]);
      sync();
      announce("Row added.");
    }
    function removeRow() {
      var tr = currentRow();
      if (!tr) { announce("Put the cursor in a table first."); area.focus(); return; }
      var table = closest(tr, "TABLE");
      if (tr.parentNode.nodeName === "THEAD") {
        if (!window.confirm("Remove the whole table?")) { area.focus(); return; }
        var after = table.nextSibling;
        table.parentNode.removeChild(table);
        if (after) placeCaret(after);
        sync();
        announce("Table removed.");
        return;
      }
      var next = tr.nextElementSibling || tr.previousElementSibling;
      tr.parentNode.removeChild(tr);
      if (next) placeCaret(next.cells[0]);
      else placeCaret(table.tHead ? table.tHead.rows[0].cells[0] : area);
      sync();
      announce("Row removed.");
    }
    function placeCaret(el) {
      area.focus();
      var range = document.createRange();
      range.selectNodeContents(el);
      range.collapse(true);
      var sel = window.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
    function clearFormatting() {
      exec("removeFormat");
      exec("formatBlock", "<p>");
      announce("Formatting cleared.");
    }

    var buttons = [
      { label: "Heading", title: "Heading", run: function () { block("h3"); }, state: function (n) { return !!closest(n, "H3"); } },
      { label: "Subheading", title: "Subheading", run: function () { block("h4"); }, state: function (n) { return !!closest(n, "H4"); } },
      null,
      { label: "Bold", title: "Bold", run: function () { exec("bold"); }, state: function (n) { return !closest(n, "TH") && document.queryCommandState("bold"); }, css: "font-weight:800" },
      { label: "Italic", title: "Italic", run: function () { exec("italic"); }, state: function () { return document.queryCommandState("italic"); }, css: "font-style:italic" },
      null,
      { label: "Bullets", title: "Bulleted list", run: function () { exec("insertUnorderedList"); }, state: function (n) { return !!closest(n, "UL"); } },
      { label: "Numbering", title: "Numbered list", run: function () { exec("insertOrderedList"); }, state: function (n) { return !!closest(n, "OL"); } },
      null,
      { label: "Link", title: "Add, change or remove a link (Ctrl+K)", run: link },
      { label: "Table", title: "Insert a table with a heading row", run: insertTable },
      { label: "Add row", title: "Add a table row below this one", run: addRow, needsTable: true },
      { label: "Remove row", title: "Remove this table row", run: removeRow, needsTable: true },
      null,
      { label: "Clear", title: "Clear formatting", run: clearFormatting }
    ];
    // Buttons sit in groups (null starts a new one); groups wrap as a whole,
    // so no divider is ever left dangling at the start of a line.
    var controls = [];
    var group = null;
    buttons.forEach(function (b) {
      if (!b || !group) {
        group = document.createElement("span");
        group.className = "rte-group";
        toolbar.appendChild(group);
        if (!b) return;
      }
      var btn = document.createElement("button");
      btn.type = "button";
      btn.textContent = b.label;
      btn.title = b.title;
      if (b.css) btn.style.cssText = b.css;
      if (b.state) btn.setAttribute("aria-pressed", "false");
      btn.tabIndex = controls.length ? -1 : 0;
      // Keep the text selection when the button is clicked with a mouse.
      btn.addEventListener("mousedown", function (e) { e.preventDefault(); });
      btn.addEventListener("click", function () {
        if (btn.getAttribute("aria-disabled") === "true") { announce("Put the cursor in a table first."); return; }
        b.run();
      });
      b.el = btn;
      controls.push(btn);
      group.appendChild(btn);
    });
    function visibleControls() { return controls.filter(function (c) { return !c.hidden; }); }

    toolbar.addEventListener("keydown", function (e) {
      var shown = visibleControls();
      var i = shown.indexOf(document.activeElement), next = null;
      if (i < 0) return;
      if (e.key === "ArrowRight" || e.key === "ArrowDown") next = (i + 1) % shown.length;
      else if (e.key === "ArrowLeft" || e.key === "ArrowUp") next = (i - 1 + shown.length) % shown.length;
      else if (e.key === "Home") next = 0;
      else if (e.key === "End") next = shown.length - 1;
      if (next === null) return;
      e.preventDefault();
      shown[i].tabIndex = -1;
      shown[next].tabIndex = 0;
      shown[next].focus();
    });

    function refresh() {
      var node = selectionInArea();
      var inTable = !!(node && closest(node, "TABLE"));
      buttons.forEach(function (b) {
        if (!b) return;
        if (b.state) b.el.setAttribute("aria-pressed", node && b.state(node) ? "true" : "false");
        // Row buttons appear only while the cursor is in a table.
        if (b.needsTable && b.el.hidden === inTable) {
          b.el.hidden = !inTable;
          if (!inTable && b.el.tabIndex === 0) { b.el.tabIndex = -1; controls[0].tabIndex = 0; }
        }
      });
    }

    area.addEventListener("input", sync);
    area.addEventListener("keyup", refresh);
    area.addEventListener("mouseup", refresh);
    area.addEventListener("focus", refresh);
    area.addEventListener("keydown", function (e) {
      if ((e.ctrlKey || e.metaKey) && (e.key === "k" || e.key === "K")) { e.preventDefault(); link(); }
      // Alt+F10 moves to the toolbar, as in most editors.
      if (e.altKey && e.key === "F10") {
        e.preventDefault();
        var active = visibleControls().filter(function (c) { return c.tabIndex === 0; })[0] || controls[0];
        active.focus();
      }
    });
    area.addEventListener("paste", function (e) {
      var data = e.clipboardData;
      if (!data) return;
      e.preventDefault();
      var html = data.getData("text/html");
      if (html) exec("insertHTML", cleanHTML(html));
      else exec("insertText", data.getData("text/plain"));
    });
    area.addEventListener("drop", function (e) { e.preventDefault(); });
    if (label) label.addEventListener("click", function (e) { e.preventDefault(); area.focus(); });

    var form = textarea.form;
    if (form) form.addEventListener("submit", sync);

    textarea.hidden = true;
    textarea.removeAttribute("required");
    wrap.appendChild(toolbar);
    wrap.appendChild(area);
    textarea.parentNode.insertBefore(wrap, textarea);
    wrap.parentNode.insertBefore(help, wrap.nextSibling);
    help.parentNode.insertBefore(status, help.nextSibling);
    refresh();
  }

  try { document.execCommand("defaultParagraphSeparator", false, "p"); } catch (err) { /* older browsers */ }

  function init(root) {
    Array.prototype.forEach.call((root || document).querySelectorAll("textarea[data-rich]"), function (t) {
      if (!t.dataset.richReady) { t.dataset.richReady = "1"; enhance(t); }
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", function () { init(); });
  else init();
})();
