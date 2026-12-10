// Copy buttons for section links: <button data-copy="ID-of-element-with-the-text">.
(function () {
  var status = document.getElementById("copy-status");
  function say(text) { if (status) { status.textContent = ""; status.textContent = text; } }
  document.querySelectorAll("[data-copy]").forEach(function (b) {
    var label = b.firstChild.textContent;
    b.addEventListener("click", function () {
      var text = document.getElementById(b.dataset.copy).textContent.trim();
      if (!navigator.clipboard) { say("Copy is not available here. Select the link text and copy it instead."); return; }
      navigator.clipboard.writeText(text).then(function () {
        b.firstChild.textContent = "Copied"; say(b.dataset.copiedMessage || "Link copied.");
        setTimeout(function () { b.firstChild.textContent = label; }, 2000);
      }, function () { say("Copy failed. Select the link text and copy it instead."); });
    });
  });
})();

// Links to the how-to open it, so it isn't just scrolled to while still closed.
(function () {
  function openHowto() {
    var d = document.getElementById("lms-howto");
    if (d && location.hash === "#lms-howto") { d.open = true; d.querySelector("summary").focus(); }
  }
  window.addEventListener("hashchange", openHowto);
  document.querySelectorAll('a[href="#lms-howto"]').forEach(function (a) {
    a.addEventListener("click", function () { var d = document.getElementById("lms-howto"); if (d) d.open = true; });
  });
  openHowto();
})();
