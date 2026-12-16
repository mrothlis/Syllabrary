// Take the guide screenshots from a running Syllabrary seeded by seed.py.
// Usage: node capture.mjs <manifest.json> <output folder> [base URL]
import { execFileSync } from "node:child_process";
import { readFileSync, mkdirSync } from "node:fs";
import { createRequire } from "node:module";
import { dirname } from "node:path";
import { fileURLToPath } from "node:url";
const require = createRequire(import.meta.url);
const { chromium } = require("playwright");

const [manifestPath, outDir, base = "http://localhost:8000"] = process.argv.slice(2);
const m = JSON.parse(readFileSync(manifestPath, "utf8"));
mkdirSync(outDir, { recursive: true });

const browser = await chromium.launch();
const shots = [];

// 1.25x a 1280-pixel window gives 1600-pixel-wide images: sharp, but small enough for the docs site.
async function session(username, viewport = { width: 1280, height: 860 }) {
  const ctx = await browser.newContext({ viewport, deviceScaleFactor: 1.25 });
  const page = await ctx.newPage();
  if (username) {
    await page.goto(`${base}/accounts/login/`);
    await page.fill("#id_username", username);
    await page.fill("#id_password", m.password);
    await Promise.all([page.waitForNavigation(), page.click("button[type=submit], input[type=submit]")]);
  }
  return { ctx, page };
}

async function shot(page, name, url, { full = false, before, clip, clipTo } = {}) {
  if (url) await page.goto(base + url);
  if (before) await before(page);
  await page.waitForLoadState("networkidle");
  const file = `${outDir}/${name}.jpg`;
  if (clipTo) await page.locator(clipTo).screenshot({ path: file, type: "jpeg", quality: 85 });
  else await page.screenshot({ path: file, type: "jpeg", quality: 85, fullPage: full, clip });
  shots.push(name);
}

// Students and the public: no sign-in.
{
  const { ctx, page } = await session(null);
  await shot(page, "student-browse", `/?term=${m.spring}`);
  await shot(page, "student-search", "/?term=202702&subject=MATH");
  await shot(page, "student-syllabus", m.published, { full: true });
  await shot(page, "student-instructor", m.instructor, { full: true });
  await shot(page, "student-not-posted", m.not_posted);
  await shot(page, "student-version-history", m.versions, { full: true });
  await shot(page, "student-archived-version", m.version_1);
  for (const [name, file] of [["lms-student", m.lti_student], ["lms-instructor", m.lti_instructor], ["lms-link-course", m.lti_link]]) {
    await page.goto(base + "/");
    await page.setContent(readFileSync(file, "utf8"), { waitUntil: "networkidle" });
    await shot(page, name);
  }
  await ctx.close();
}
{
  const ctx = await browser.newContext({ ...require("playwright").devices["iPhone 13"] });
  const page = await ctx.newPage();
  await shot(page, "student-phone", m.published);
  await ctx.close();
}

// Faculty.
{
  const { ctx, page } = await session(m.users.faculty);
  await shot(page, "faculty-my-syllabi", "/my/", { full: true });
  await shot(page, "faculty-lms-howto", "/my/", {
    before: async (p) => {
      await p.click("#lms-howto summary");
      await p.locator("#lms-howto").scrollIntoViewIfNeeded();
    },
    clipTo: "#lms-howto",
  });
  await shot(page, "faculty-editor-text", `/my/${m.draft}/step/${m.steps.description}/`);
  await shot(page, "faculty-editor-list", `/my/${m.draft}/step/${m.steps.learning_outcomes}/`);
  await shot(page, "faculty-editor-starting-text", `/my/${m.draft}/step/${m.steps.attendance}/`);
  await shot(page, "faculty-editor-locked", `/my/${m.draft}/step/${m.steps.academic_integrity}/`);
  await shot(page, "faculty-editor-shared", `/my/${m.draft}/step/${m.steps.additional_policies}/`);
  await shot(page, "faculty-review", `/my/${m.draft}/review/`);
  await shot(page, "faculty-copy-forward", `/my/${m.alex_fall}/copy/`);
  await shot(page, "faculty-review-changes", `/my/${m.alex_fall}/review/`);
  await shot(page, "faculty-cv", "/my/cv/");
  await shot(page, "faculty-sharing", `/my/${m.draft}/sharing/`, { full: true });
  await shot(page, "faculty-copy-term", "/my/copy-term/", {
    full: true,
    before: async (p) => {
      await Promise.all([p.waitForNavigation(), p.click("text=Show what will be copied")]);
    },
  });
  await shot(page, "faculty-help-panel", "/my/", {
    before: async (p) => {
      await p.click(".help-panel summary");
    },
    clip: { x: 0, y: 0, width: 1280, height: 620 },
  });
  await shot(page, "faculty-help", "/help/");
  await shot(page, "faculty-quick-start", "/help/quick-start/", { full: true });
  // The printable quick start, as a PDF in the docs (tagged, so screen readers can follow it).
  await page.goto(base + "/help/quick-start/");
  await page.emulateMedia({ media: "print" });
  await page.pdf({ path: `${outDir}/../../faculty-quick-start.pdf`, format: "Letter", printBackground: true, tagged: true });
  await page.emulateMedia({ media: "screen" });
  await ctx.close();
}

// Someone a syllabus was shared with (a TA), and a department assistant.
{
  const { ctx, page } = await session(m.users.ta);
  await shot(page, "ta-my-syllabi", "/my/");
  await shot(page, "ta-review", `/my/${m.draft}/review/`);
  await ctx.close();
}
{
  const { ctx, page } = await session(m.users.assistant);
  await shot(page, "assistant-compliance", `/manage/compliance/?term=${m.spring}&status=unpublished`, { full: true });
  await ctx.close();
}

// Department chair.
{
  const { ctx, page } = await session(m.users.chair);
  await shot(page, "chair-compliance", `/manage/compliance/?term=${m.spring}`, { full: true });
  await ctx.close();
}

// Administrator.
{
  const { ctx, page } = await session(m.users.admin);
  await shot(page, "admin-compliance", `/manage/compliance/?term=${m.spring}`);
  await shot(page, "admin-get-started", "/manage/get-started/", { full: true });
  await shot(page, "admin-import", "/manage/import/");
  await shot(page, "admin-lms-setup", "/lti/setup/");
  await shot(page, "admin-two-factor-setup", "/accounts/two-factor/setup/", { full: true });
  await shot(page, "admin-site-settings", "/admin/syllabrary/sitesettings/1/change/");
  await shot(page, "admin-template", m.template_admin);
  await shot(page, "admin-shared-sections", "/admin/syllabrary/sharedsection/");
  await shot(page, "admin-department", m.department_admin);
  await shot(page, "admin-instructors", "/admin/syllabrary/instructor/");
  await shot(page, "admin-syllabi", "/admin/syllabrary/syllabus/");
  await shot(page, "admin-access-grants", "/admin/syllabrary/accessgrant/");
  await shot(page, "admin-reassign", "/manage/reassign/", { full: true });
  await shot(page, "admin-lti-platform", "/admin/integrations/ltiplatform/1/change/");
  // Last: recorded schedule syncs turn "Import schedule" into "Schedule sync" in the menu.
  const seed = `${dirname(fileURLToPath(import.meta.url))}/seed.py`;
  execFileSync(process.env.PYTHON || "python", [seed, dirname(manifestPath), "--sync-runs"], { stdio: "inherit" });
  await shot(page, "admin-schedule-sync", "/manage/sync/", {
    full: true,
    before: async (p) => {
      for (const d of await p.locator("details.sync-changes").all()) await d.evaluate((el) => (el.open = true));
    },
  });
  await shot(page, "admin-site-check", "/manage/site-check/", { full: true });
  // After the jobs have reported, so the admin home health line matches the Site check picture.
  await shot(page, "admin-home", "/admin/");
  await shot(page, "admin-new-term", `/manage/new-term/?term=${m.spring}`, {
    full: true,
    before: async (p) => {
      for (const d of await p.locator("details.reminder").all()) await d.evaluate((el) => (el.open = true));
    },
  });
  await shot(page, "admin-instructor-directory", "/manage/directory/", { full: true });
  execFileSync(process.env.PYTHON || "python", [seed, dirname(manifestPath), "--departments"], { stdio: "inherit" });
  await shot(page, "admin-departments", "/manage/departments/", { full: true });
  await shot(page, "admin-department-edit", `/manage/departments/${m.history_department}/`, { full: true });
  await shot(page, "admin-connections", "/manage/connections/", { full: true });
  await shot(page, "admin-connection-directory", "/manage/connections/directory/", { full: true });
  await shot(page, "admin-connection-jobs", "/manage/connections/jobs/", { clipTo: "main" });
  await shot(page, "admin-data-map", "/manage/connections/data-map/", { clipTo: "section.data-map-card" });
  await shot(page, "admin-data-map-fields", "/manage/connections/data-map/?record=instructor", { full: true });
  await ctx.close();
}

await browser.close();
console.log(`Saved ${shots.length} screenshots to ${outDir}`);
