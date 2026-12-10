# Browser checks

`check_pages.js` opens Syllabrary's main pages in Chromium and runs
[axe-core](https://github.com/dequelabs/axe-core) (WCAG 2.0 and 2.1, levels A
and AA) on each, and fails if the browser's Content Security Policy blocked
anything. CI runs it on every pull request (the "Browser checks" job).

Automated checks find only part of what WCAG asks for. Keyboard-only and
screen reader testing by a person is still needed; see
[docs/accessibility.md](../../docs/accessibility.md).

To run it yourself against a site with the demo data (`manage.py setup_demo`):

```sh
cd tests/browser
npm install
npx playwright install chromium
SYLLABRARY_URL=http://127.0.0.1:8000 FACULTY_USER=alex.example FACULTY_PASSWORD=... \
  ADMIN_USER=admin ADMIN_PASSWORD=... node check_pages.js
```
