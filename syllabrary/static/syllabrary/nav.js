// Menus that fold away on small screens.
// <details data-collapse-below="40rem" open> is open on wider screens (where
// CSS hides its summary) and folds into its summary button below that width.
// Without JavaScript they stay open and usable.
// The account menu (data-user-menu) closes on a click elsewhere or Escape.
(function () {
  document.querySelectorAll("details[data-collapse-below]").forEach(function (d) {
    if (!window.matchMedia) return;
    var narrow = window.matchMedia("(max-width: " + d.getAttribute("data-collapse-below") + ")");
    var sync = function () { d.open = !narrow.matches; };
    sync();
    if (narrow.addEventListener) narrow.addEventListener("change", sync);
  });
  var user = document.querySelector("[data-user-menu]");
  if (user) {
    document.addEventListener("click", function (e) {
      if (user.open && !user.contains(e.target)) user.open = false;
    });
    document.addEventListener("keydown", function (e) {
      if (e.key === "Escape" && user.open) {
        user.open = false;
        user.querySelector("summary").focus();
      }
    });
  }
})();
