// Opens every main page in a real browser (Chromium) and checks two things:
//   1. Accessibility: axe-core's automated WCAG 2.0/2.1 A and AA rules.
//   2. Security policy: the browser blocked nothing (no Content Security
//      Policy violations), so the policy and the pages agree.
// It also checks that the scripted controls still work under the policy.
//
// Usage (CI does this; see .github/workflows/ci.yml):
//   SYLLABRARY_URL=http://127.0.0.1:8000 FACULTY_USER=... FACULTY_PASSWORD=... \
//   ADMIN_USER=... ADMIN_PASSWORD=... node check_pages.js
// Exits with 1 if any Syllabrary page has a problem. Django's own admin pages
// are reported but don't fail the run: they belong to Django.
const fs = require("fs");
const { chromium } = require("playwright");

const BASE = process.env.SYLLABRARY_URL || "http://127.0.0.1:8000";
const AXE = fs.readFileSync(require.resolve("axe-core/axe.min.js"), "utf8");
const TAGS = ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"];

const results = [];

// Six-digit code for two-factor sign-in (RFC 6238), from the key the setup page shows.
function totp(key, now = Date.now()) {
  const crypto = require("crypto");
  const alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  let bits = "";
  for (const ch of key.replace(/[\s=]/g, "").toUpperCase()) bits += alphabet.indexOf(ch).toString(2).padStart(5, "0");
  const bytes = Buffer.from(bits.match(/.{8}/g).map((b) => parseInt(b, 2)));
  const counter = Buffer.alloc(8);
  counter.writeBigUInt64BE(BigInt(Math.floor(now / 1000 / 30)));
  const h = crypto.createHmac("sha1", bytes).update(counter).digest();
  const o = h[h.length - 1] & 0x0f;
  return String((h.readUInt32BE(o) & 0x7fffffff) % 1000000).padStart(6, "0");
}

async function signIn(page, path, user, password) {
  await page.goto(BASE + path);
  await page.fill("input[name=username]", user);
  await page.fill("input[name=password]", password);
  await Promise.all([page.waitForNavigation(), page.locator("form:has(input[name=password]) [type=submit]").click()]);
}

async function check(page, path, { advisory = false } = {}) {
  const blocked = [];
  const listener = (m) => { if (/Content Security Policy|Refused to/.test(m.text())) blocked.push(m.text()); };
  page.on("console", listener);
  const resp = await page.goto(BASE + path);
  await page.waitForLoadState("networkidle");
  // page.evaluate is not subject to the page's policy, unlike an injected <script>.
  await page.evaluate(AXE + "\n;window.axe = axe; 0");
  const violations = await page.evaluate(async (tags) => {
    const r = await window.axe.run(document, { runOnly: { type: "tag", values: tags } });
    return r.violations.map((v) => `${v.id} (${v.impact}, ${v.nodes.length}x): ${v.help} [${v.nodes[0].target.join(" ")}]`);
  }, TAGS);
  page.off("console", listener);
  results.push({ path, status: resp.status(), violations, blocked, advisory });
}

(async () => {
  const browser = await chromium.launch();
  const anon = await (await browser.newContext()).newPage();
  await anon.goto(BASE + "/");
  const first = await anon.locator('a[href^="/syllabi/"]').first().getAttribute("href");
  const syllabus = new URL(first, BASE).pathname;
  for (const p of ["/", "/accounts/login/", "/instructors/", "/help/", "/help/quick-start/", syllabus, syllabus + "versions/", syllabus + "versions/1/"]) {
    await check(anon, p);
  }
  // The Print button is wired by a script file, not an inline onclick.
  await anon.goto(BASE + syllabus);
  await anon.evaluate(() => { window.__printed = false; window.print = () => { window.__printed = true; }; });
  await anon.click("[data-print]");
  if (!(await anon.evaluate(() => window.__printed))) results.push({ path: syllabus, status: 0, violations: ["Print button did nothing"], blocked: [] });
  await anon.goto(BASE + "/help/quick-start/");
  await anon.evaluate(() => { window.__printed = false; window.print = () => { window.__printed = true; }; });
  await anon.click("[data-print]");
  if (!(await anon.evaluate(() => window.__printed))) results.push({ path: "/help/quick-start/", status: 0, violations: ["Print button did nothing"], blocked: [] });

  const faculty = await (await browser.newContext()).newPage();
  await signIn(faculty, "/accounts/login/", process.env.FACULTY_USER, process.env.FACULTY_PASSWORD);
  for (const p of ["/my/", "/my/cv/", "/my/copy-term/", "/accounts/password/"]) await check(faculty, p);
  // The copy-a-whole-term preview, for the first pair of terms offered.
  await faculty.goto(BASE + "/my/copy-term/");
  if (await faculty.locator("#id_from").count()) {
    await faculty.click("text=Show what will be copied");
    await check(faculty, new URL(faculty.url()).pathname + new URL(faculty.url()).search);
  }
  await faculty.goto(BASE + "/my/");
  const edit = faculty.locator('a[href*="/step/"]').first();
  if (await edit.count()) {
    const base = new URL(await edit.getAttribute("href"), BASE).pathname.replace(/step\/\d+\/$/, "");
    for (const p of ["step/1/", "step/2/", "step/5/", "review/", "sharing/"]) await check(faculty, base + p);
    await faculty.goto(BASE + base + "step/2/");
    if (!(await faculty.locator("[contenteditable=true]").count())) {
      results.push({ path: base + "step/2/", status: 0, violations: ["Rich text editor did not load"], blocked: [] });
    }
  }

  const admin = await (await browser.newContext()).newPage();
  await signIn(admin, "/admin/login/", process.env.ADMIN_USER, process.env.ADMIN_PASSWORD);
  // Administrators set up two-factor sign-in at their first sign-in (TWO_FACTOR_REQUIRED=admins).
  if (!new URL(admin.url()).pathname.startsWith("/accounts/two-factor/setup/")) {
    results.push({ path: "/accounts/two-factor/setup/", status: 0, violations: ["Admin sign-in did not ask for two-factor setup"], blocked: [] });
  } else {
    await check(admin, new URL(admin.url()).pathname + new URL(admin.url()).search);
    const key = (await admin.locator("#setup-key").textContent()).trim();
    await admin.fill("input[name=code]", totp(key));
    await Promise.all([admin.waitForNavigation(), admin.locator("form:has(input[name=code]) [type=submit]").click()]);
    if (!(await admin.locator(".recovery-codes li").count())) {
      results.push({ path: "/accounts/two-factor/setup/", status: 0, violations: ["Two-factor setup did not show recovery codes"], blocked: [] });
    }
    await check(admin, "/accounts/two-factor/manage/");
  }
  for (const p of ["/accounts/two-factor/manage/", "/manage/get-started/", "/manage/compliance/", "/manage/import/", "/manage/sync/", "/manage/directory/", "/manage/departments/", "/manage/reassign/", "/manage/site-check/", "/manage/new-term/", "/manage/connections/", "/manage/connections/schedule/", "/manage/connections/directory/", "/manage/connections/departments/", "/manage/connections/sso/", "/manage/connections/lms/", "/manage/connections/email/", "/manage/connections/jobs/", "/manage/connections/data-map/", "/manage/connections/data-map/?record=section", "/lti/setup/"]) await check(admin, p);
  // One department's page, from the Departments list.
  await admin.goto(BASE + "/manage/departments/");
  const dept = admin.locator('a[href^="/manage/departments/"][href$="/"]:not([href="/manage/departments/"])').first();
  if (await dept.count()) await check(admin, new URL(await dept.getAttribute("href"), BASE).pathname);
  for (const p of ["/admin/", "/admin/syllabrary/syllabus/", "/admin/syllabrary/sitesettings/1/change/", "/admin/syllabrary/accessgrant/add/"]) {
    await check(admin, p, { advisory: true });
  }
  await browser.close();

  let failed = 0;
  for (const r of results) {
    const problems = [...r.violations, ...r.blocked.map((b) => "blocked by policy: " + b)];
    if (r.status >= 400) problems.push(`HTTP ${r.status}`);
    const mark = problems.length ? (r.advisory ? "NOTE" : "FAIL") : "ok  ";
    console.log(`${mark} ${r.path}`);
    for (const p of problems) console.log(`       ${p}`);
    if (problems.length && !r.advisory) failed++;
  }
  console.log(failed ? `\n${failed} page(s) need attention.` : "\nAll pages passed.");
  process.exit(failed ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
