# Accessibility conformance report (DRAFT)

**Status: draft, for an institution's accessibility review. Not a final
VPAT/ACR.** It follows the structure of the ITI VPAT® 2.5 (WCAG edition) and
the WCAG 2.1 success criteria at levels A and AA. Automated testing and a
code review are done; **manual testing with a keyboard and screen readers
is not yet done**, so criteria that need a person to judge are marked
"Needs manual check". An institution adopting Syllabrary should complete
those checks (or have its accessibility office do so) before relying on
this report.

WCAG 2.1 AA is the level that most accessibility laws and procurement
standards refer to, for example EN 301 549 in the European Union. United
States Section 508 refers to WCAG 2.0 AA, which WCAG 2.1 AA includes.

| | |
|---|---|
| Product | Syllabrary (open-source syllabus authoring and public posting) |
| Version | `main` branch, December 2026 |
| Standard | WCAG 2.1, levels A and AA |
| Evaluation methods | axe-core 4.14 automated rules (WCAG 2.0 and 2.1, A and AA) in Chromium on 16 pages as a member of the public, a faculty member and an administrator, with no violations (CI repeats this on every change, see [tests/browser](../tests/browser/README.md)); reflow at 320 CSS pixels wide on public pages, with no horizontal scrolling; keyboard check that the first Tab reaches a visible "Skip to main content" link; review of templates, stylesheets and scripts |
| Not yet evaluated | Screen readers (NVDA, JAWS, VoiceOver, TalkBack), keyboard-only completion of every task, Windows high contrast / forced colors, 200% zoom on every page, speech input |
| Out of scope | Django's built-in admin pages (used by administrators; maintained by the Django project, which publishes its own accessibility work), and content that people write or upload (see below) |

## What depends on content, not the software

Syllabrary builds accessible structure around what people enter, but it
cannot make the content itself accessible:

- **Syllabus text** is entered in a structured editor with real headings
  (levels 3 and 4 under each section's level 2 heading), lists, tables with
  header cells and links. Faculty still need to write meaningful link text
  and table captions.
- **CV PDFs** uploaded by faculty are checked for accessibility tags, and
  the uploader is warned when tags are missing, but the PDF's quality is the
  author's responsibility. The structured CV form is the accessible
  alternative.
- **Logo and brand color** are set by the institution. Alt text is required
  for a logo, and the brand color must have at least 4.5:1 contrast with
  the white header text.

## Table 1: WCAG 2.1 Level A

| Criterion | Status | Remarks |
|---|---|---|
| 1.1.1 Non-text Content | Supports | Decorative icons are hidden from assistive technology; the logo requires alt text; form controls are labeled. Images in content are not part of the editor |
| 1.2.1 Audio-only and Video-only (Prerecorded) | Not applicable | No audio or video |
| 1.2.2 Captions (Prerecorded) | Not applicable | |
| 1.2.3 Audio Description or Media Alternative (Prerecorded) | Not applicable | |
| 1.3.1 Info and Relationships | Supports (needs manual check) | Headings in order, landmarks, labeled form fields with hints linked by `aria-describedby`, tables with header cells and scope. Automated checks pass |
| 1.3.2 Meaningful Sequence | Supports (needs manual check) | Reading order follows the source order; layouts use CSS grid without reordering |
| 1.3.3 Sensory Characteristics | Supports | Instructions do not rely on shape, color or position alone |
| 1.4.1 Use of Color | Supports (needs manual check) | Status (published, draft, missing) is shown in text as well as color; the compliance bars have a text equivalent |
| 1.4.2 Audio Control | Not applicable | |
| 2.1.1 Keyboard | Needs manual check | All controls are native links, buttons and form fields. The rich text editor has a keyboard-reachable toolbar with `aria-pressed` states; a full keyboard-only pass is pending |
| 2.1.2 No Keyboard Trap | Needs manual check | The unsaved-changes dialog uses the native `<dialog>` element and can be closed with Escape |
| 2.1.4 Character Key Shortcuts | Supports | No single-key shortcuts |
| 2.2.1 Timing Adjustable | Supports | Sign-in lasts 24 hours of inactivity by default, above the 20-hour exception. An institution that shortens `DJANGO_SESSION_HOURS` below 20 should note that this criterion is then affected |
| 2.2.2 Pause, Stop, Hide | Not applicable | No moving or auto-updating content |
| 2.3.1 Three Flashes or Below Threshold | Supports | No flashing content |
| 2.4.1 Bypass Blocks | Supports | "Skip to main content" link, landmarks, and a table of contents on syllabus pages |
| 2.4.2 Page Titled | Supports | Every page has a specific title, for example the course, term and institution |
| 2.4.3 Focus Order | Needs manual check | Source order is logical; after a failed submission the error summary is announced (`role="alert"`) at the top of the form |
| 2.4.4 Link Purpose (In Context) | Supports (needs manual check) | Interface links are descriptive. Links inside syllabus text are written by faculty |
| 2.5.1 Pointer Gestures | Supports | No multipoint or path-based gestures |
| 2.5.2 Pointer Cancellation | Supports | Native controls only |
| 2.5.3 Label in Name | Supports (needs manual check) | Visible labels are the accessible names |
| 2.5.4 Motion Actuation | Not applicable | |
| 3.1.1 Language of Page | Supports | `lang="en"` on every page |
| 3.2.1 On Focus | Supports | Nothing changes on focus |
| 3.2.2 On Input | Supports | Filters and forms change only when submitted |
| 3.3.1 Error Identification | Supports | Errors are listed in an error summary (`role="alert"`) and next to each field, which is marked `aria-invalid` |
| 3.3.2 Labels or Instructions | Supports | Every field has a label, and hints where needed, including required-field and file-type rules |
| 4.1.1 Parsing | Supports | (Obsolete in WCAG 2.2; always satisfied for HTML) |
| 4.1.2 Name, Role, Value | Supports (needs manual check) | Native controls; the rich text area has `role`, label, description and required state set by script. Automated checks pass |

## Table 2: WCAG 2.1 Level AA

| Criterion | Status | Remarks |
|---|---|---|
| 1.2.4 Captions (Live) | Not applicable | |
| 1.2.5 Audio Description (Prerecorded) | Not applicable | |
| 1.3.4 Orientation | Supports | Works in portrait and landscape |
| 1.3.5 Identify Input Purpose | Supports | Sign-in and password fields use `autocomplete`. Other fields are not about the user |
| 1.4.3 Contrast (Minimum) | Supports | Automated contrast checks pass; the brand color is validated against white text (4.5:1) |
| 1.4.4 Resize Text | Needs manual check | Layout uses relative units |
| 1.4.5 Images of Text | Supports | No images of text (except an institution's logo) |
| 1.4.10 Reflow | Supports (needs manual check on signed-in pages) | Public pages reflow at 320 CSS pixels with no horizontal scrolling; wide tables scroll inside their own labeled region |
| 1.4.11 Non-text Contrast | Needs manual check | Focus outlines are 3 px; form borders and buttons need a contrast check |
| 1.4.12 Text Spacing | Needs manual check | |
| 1.4.13 Content on Hover or Focus | Supports | No custom tooltips or hover pop-ups |
| 2.4.5 Multiple Ways | Supports | Search, filters by term and subject, instructor pages, and stable per-section links |
| 2.4.6 Headings and Labels | Supports | |
| 2.4.7 Focus Visible | Supports | A 3 px outline with a white halo on every focusable element |
| 3.1.2 Language of Parts | Supports | Interface is English; content in another language is the author's to mark |
| 3.2.3 Consistent Navigation | Supports | One shared header and navigation |
| 3.2.4 Consistent Identification | Supports | |
| 3.3.3 Error Suggestion | Supports | Messages say how to fix the problem (for example the size limit or the file type) |
| 3.3.4 Error Prevention (Legal, Financial, Data) | Supports | Publishing shows a review step and a summary of changes; deleting needs a confirmation tick; unsaved changes trigger a warning |
| 4.1.3 Status Messages | Supports (needs manual check) | Confirmation and status messages use live regions (`role="status"` or `role="alert"`) |

## Known issues

- None found by automated testing on Syllabrary's own pages.
- Django's admin pages (administrators only) report minor automated
  findings in some versions of the checker, such as small filter links
  (a WCAG 2.2 target-size rule) and a tooltip icon. These belong to Django.

## Keeping this report current

The browser checks in CI fail if a change introduces an automated WCAG
violation. Manual checks should be repeated before each major release and
recorded here.
