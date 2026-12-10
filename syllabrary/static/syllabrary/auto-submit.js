// Submits a form marked data-auto-submit as soon as the page loads, such as the
// page that hands a chosen syllabus link back to the LMS. A file rather than an
// inline script, so the Content Security Policy can forbid inline scripts.
(function () {
  var form = document.querySelector("form[data-auto-submit]");
  if (form) form.submit();
})();
