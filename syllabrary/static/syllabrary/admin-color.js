// Site settings: show the contrast of white text on the chosen header colour
// as you pick it. WCAG 2.1 AA needs 4.5:1; the form refuses anything lower.
(function () {
  function channel(c) {
    var s = c / 255;
    return s <= 0.04045 ? s / 12.92 : Math.pow((s + 0.055) / 1.055, 2.4);
  }
  function contrast(hex) {
    var m = /^#?([0-9a-f]{2})([0-9a-f]{2})([0-9a-f]{2})$/i.exec(hex || "");
    if (!m) return null;
    var r = channel(parseInt(m[1], 16)), g = channel(parseInt(m[2], 16)), b = channel(parseInt(m[3], 16));
    var lum = 0.2126 * r + 0.7152 * g + 0.0722 * b;
    return 1.05 / (lum + 0.05);
  }
  function setup() {
    document.querySelectorAll("input[data-contrast-hint]").forEach(function (input) {
      var hint = document.createElement("p");
      hint.className = "contrast-hint";
      hint.setAttribute("aria-live", "polite");
      hint.id = input.id + "_contrast";
      var sample = document.createElement("span");
      sample.className = "contrast-sample";
      sample.textContent = "Sample header text";
      input.insertAdjacentElement("afterend", hint);
      hint.insertAdjacentElement("afterend", sample);
      var described = input.getAttribute("aria-describedby");
      input.setAttribute("aria-describedby", (described ? described + " " : "") + hint.id);
      function update() {
        var ratio = contrast(input.value);
        sample.style.background = input.value;
        if (ratio === null) { hint.textContent = ""; return; }
        var ok = ratio >= 4.5;
        hint.textContent = "Contrast with white text: " + ratio.toFixed(1) + ":1. " +
          (ok ? "Meets WCAG AA (4.5:1 or more)." : "Too light: WCAG AA needs 4.5:1. Choose a darker colour.");
        hint.dataset.ok = ok ? "yes" : "no";
      }
      input.addEventListener("input", update);
      update();
    });
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", setup);
  else setup();
})();
