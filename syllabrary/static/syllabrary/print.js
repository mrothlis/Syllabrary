// "Print or save as PDF" buttons (data-print). A file rather than an inline
// onclick, so the Content Security Policy can forbid inline scripts.
document.addEventListener("click", function (event) {
  if (event.target.closest("[data-print]")) window.print();
});
