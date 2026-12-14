# Linking from the LMS (LTI 1.3)

Syllabrary is an LTI 1.3 tool. Once an LMS administrator registers it, a
link in any course opens that course's syllabus right inside the LMS:

- **Students** see the published syllabus for their section. They need no
  Syllabrary account and are never asked to sign in.
- **Instructors** see the same page plus a box with an **Edit your
  syllabus** button. It opens the editor in a new tab, already signed in.
  If Syllabrary cannot tell which sections the course is for, the
  instructor picks them once and the choice is remembered.
- **Deep Linking** (optional) lets an instructor add a syllabus link from
  the LMS's own "add content" menus, choosing the sections as they go.

Nothing in Syllabrary is specific to one LMS. This guide has a section for
each common one: [D2L Brightspace](#d2l-brightspace),
[Canvas](#canvas), [Moodle](#moodle),
[Blackboard Learn Ultra](#blackboard-learn-ultra) and [Sakai](#sakai).

> **What has been tested.** Syllabrary's LTI support has been tested only
> against the saLTIre LTI 1.3 test platform (see
> [Testing without your LMS](#testing-without-your-lms)). It has not yet been
> tested against a real Brightspace, Canvas, Moodle, Blackboard or Sakai.
> The menu names below come from each vendor's published documentation and
> can differ in your version. Try it in a test course first, and please
> report what you find.

If you can't register an LTI tool yet, you can still use the plain link for
each section shown on the instructor's **My syllabi** page. It works as an
ordinary web link in any LMS.

## What Syllabrary needs from the LMS

| From the LMS | Required | Used for |
|---|---|---|
| Issuer, client ID, deployment ID, OIDC authentication URL, keyset URL | Yes | Trusting launches (standard LTI 1.3) |
| Course (context) information | Yes | Finding the course's sections |
| Roles | Yes | Telling instructors from students |
| Email address | For instructors (optional) | Showing an instructor which LMS account they are connecting; matching by email only if you turn that on (see below) |

Syllabrary does not use grades (AGS), class lists (NRPS) or any other LTI
service, and it stores no student information from a launch: not their
name, email, LMS user ID or network (IP) address. The audit trail records
only that a student launch happened, for which course, with the role
"student". For each launch it keeps only the course identifiers of the most
recent one, so an administrator can set up section mapping (see below).

## Requirements

- Syllabrary must be served over **HTTPS** at an address the LMS and your
  users' browsers can reach. LMSs refuse plain-HTTP tools.
- Behind a TLS reverse proxy, set `DJANGO_BEHIND_HTTPS_PROXY=true` so the
  tool's URLs come out as `https://`.

## Step 1: Get Syllabrary's tool values

Sign in to Syllabrary as an administrator and open **LMS setup** in the top
menu (`/lti/setup/`). It lists, for your installation:

| Value | Path |
|---|---|
| Domain | your host name |
| Target link URI (launch URL) | `/lti/launch/` |
| OpenID Connect login URL | `/lti/login/` |
| Redirect URL | `/lti/launch/` |
| Keyset URL (JWKS) | `/lti/jwks.json` |
| Deep Linking launch URL | `/lti/launch/` |
| Canvas configuration (JSON) | `/lti/canvas.json` |

Syllabrary creates its signing key on first use and keeps it in the
database. To replace it, use **Admin, LTI tool keys, Create a new signing
key**; old keys stay published so links keep working. About a month after
replacing a key, stop publishing the old one: in **Admin, LTI tool keys**,
tick any key, choose the action **Stop publishing keys replaced more than
30 days ago** and press **Go**. Or run `python manage.py retire_lti_keys`
(add `--days 60` to keep them longer). The active key is never removed.

## Step 2: Register Syllabrary in your LMS

Follow the section for your LMS. Each ends by adding the LMS's own values to
Syllabrary in **Admin** > **LTI platforms** > **Add**. Whatever the LMS, the
LMS must send each instructor's **email address**: Syllabrary uses it to
match the instructor to the schedule.

### D2L Brightspace

#### Register the tool

A Brightspace administrator does this once. Menu names below follow D2L's
and vendors' published guides; check them against your Brightspace release.

1. **Admin Tools** (gear icon) > **Manage Extensibility** > **LTI Advantage**
   tab > **Register Tool**. Choose **Standard**.
2. Fill in **Name** (for example, Syllabrary), **Domain**, **Redirect URLs**,
   **OpenID Connect Login URL**, **Target Link URI** and **Keyset URL** from
   Step 1.
3. Under **Extensions**, tick **Deep Linking** if you want instructors to
   add links from the content tools. Nothing else is needed.
4. **Register**. Brightspace then shows its own registration details. Keep
   this window open for the last step below: **Issuer**, **Client Id**, **Brightspace
   Keyset URL** and **OpenID Connect Authentication Endpoint**.

#### Create a deployment and links

1. **Admin Tools** > **External Learning Tools** > **New Deployment**.
   Choose the tool you registered above and name the deployment.
2. **Security settings**: tick **Org Unit Information** (course context),
   **User Information** with **Email**, and **Link Information**. Leave
   **Anonymous** off. Syllabrary does not need names or the class list.
3. **Configuration settings**: either way works. Inside a course frame
   students see the syllabus in place; with **Open as External Resource**
   it opens in a new window. Grades settings do not apply.
4. **Add Org Units**: the org units where courses should be able to use
   Syllabrary (a test course first, then your whole organization when ready).
5. **Create Deployment**. Copy the **Deployment ID** it shows.
6. Under the deployment, **View Links** > **New Link**:
   - A link of type **Basic Launch** with URL `https://YOUR-HOST/lti/launch/`
     and a name such as *Syllabus*. Add it to course navbars or a course
     template so every course has it without instructor setup.
   - Optional: links of type **Deep Linking Quicklink** and/or **Deep
     Linking Insert Stuff** with the same URL, so instructors can place a
     syllabus link in a module or an HTML page.

#### Add Brightspace to Syllabrary

In Syllabrary, **Admin** > **LTI platforms** > **Add**:

| Syllabrary field | Value from Brightspace |
|---|---|
| Issuer | **Issuer** |
| Client ID | **Client Id** |
| Deployment IDs | the **Deployment ID** from the deployment you created (one per line; blank accepts any deployment of this client) |
| OIDC auth URL | **OpenID Connect Authentication Endpoint** |
| Key set URL | **Brightspace Keyset URL** |

Leave the section mapping fields blank for the moment and save.

### Canvas

A Canvas account administrator does this once.

1. In Canvas, open **Admin**, choose your account, then **Developer Keys**.
2. Choose **+ Developer Key**, then **+ LTI Key**.
3. Under **Method**, choose **Enter URL** and paste
   `https://YOUR-HOST/lti/canvas.json` (also shown on Syllabrary's **LMS
   setup** page). Or choose **Paste JSON** and paste what that address shows.
   It sets the launch, login and keyset URLs, a **Link Selection** placement
   for Deep Linking, an optional course navigation link (off until a course
   turns it on), the **privacy level** `public` (so Canvas sends the
   instructor's name and email), and three **custom fields** used for course
   mapping (below).
4. Give the key a name (for example, Syllabrary), add your email, and
   **Save**. Back in the list, set the key's **State** to **On**, and copy the
   number in the **Details** column: that is the **Client ID**.
5. Install the tool: **Admin** > your account > **Settings** > **Apps** >
   **View App Configurations** > **+ App**. Choose **Configuration Type: By
   Client ID**, paste the client ID and **Submit**, then **Install**.
6. In the apps list, open the tool's settings (gear) menu and choose
   **Deployment Id**. Copy it.

Newer Canvas versions may show a different "LTI registration" screen for
steps 2 to 5; the values are the same.

Then add Canvas to Syllabrary (**Admin** > **LTI platforms** > **Add**):

| Syllabrary field | Value for Canvas (hosted by Instructure) |
|---|---|
| Issuer | `https://canvas.instructure.com` (`https://canvas.test.instructure.com` or `https://canvas.beta.instructure.com` for test and beta instances) |
| Client ID | the number from step 4 |
| Deployment IDs | the **Deployment Id** from step 6 |
| OIDC auth URL | `https://sso.canvaslms.com/api/lti/authorize_redirect` |
| Key set URL | `https://sso.canvaslms.com/api/lti/security/jwks` |
| Framing (extra origins) | your Canvas address, for example `https://example.instructure.com`, because the issuer is not your Canvas address |

Instructure has changed these addresses before; check Canvas's current
"LTI 1.3 configuration" documentation, or the values your Canvas
administrator sees. Self-hosted Canvas uses your own Canvas address instead.

### Moodle

A Moodle site administrator does this once (Moodle 4.x; menu names vary a
little between versions).

1. Go to **Site administration** > **Plugins** > **Activity modules** >
   **External tool** > **Manage tools**, and choose **configure a tool
   manually**.
2. Fill in:
   - **Tool name**: Syllabrary. **Tool URL**: `https://YOUR-HOST/lti/launch/`.
   - **LTI version**: **LTI 1.3**. **Public key type**: **Keyset URL**.
     **Public keyset**: `https://YOUR-HOST/lti/jwks.json`.
   - **Initiate login URL**: `https://YOUR-HOST/lti/login/`.
     **Redirection URI(s)**: `https://YOUR-HOST/lti/launch/`.
   - **Tool configuration usage**: show it in the activity chooser, so
     teachers can add it.
   - Tick **Supports Deep Linking (Content-Item Message)** and set
     **Content Selection URL** to `https://YOUR-HOST/lti/launch/`, if you
     want teachers to pick sections when they add it.
   - Under **Privacy**: **Share launcher's name with tool**: **Always**;
     **Share launcher's email with tool**: **Always**. Grades are not used.
3. **Save changes**. In the tool list, open the tool's details (the list
   icon) to see **Platform ID**, **Client ID**, **Deployment ID**, **Public
   keyset URL** and **Authentication request URL**.

Then add Moodle to Syllabrary: **Issuer** = Platform ID (your Moodle
address), **Client ID**, **Deployment IDs**, **OIDC auth URL** =
Authentication request URL (ends in `/mod/lti/auth.php`), **Key set URL** =
Public keyset URL (ends in `/mod/lti/certs.php`).

### Blackboard Learn Ultra

Blackboard Learn takes LTI 1.3 tools through Anthology's Developer Portal,
so there are two parts.

1. **Register the tool in the Anthology Developer Portal**
   (developer.anthology.com; formerly developer.blackboard.com). Sign in,
   choose to register a new **LTI 1.3** application, and enter: the domain
   (your Syllabrary host), **Login Initiation URL**
   `https://YOUR-HOST/lti/login/`, **Tool Redirect URL(s)**
   `https://YOUR-HOST/lti/launch/` and **Tool JWKS URL**
   `https://YOUR-HOST/lti/jwks.json`. The portal then shows the
   **Application ID** (the client ID) and the platform's issuer, keyset URL
   and OIDC authentication URL. Keep them.
2. **Add it in Learn.** A Learn administrator opens the **Administrator
   Panel** > **Integrations** > **LTI Tool Providers** > **Register LTI
   1.3/Advantage Tool**, enters the **Client ID** and submits. Then edit the
   tool: set **Tool Status** to **Approved**, and under **User Fields to
   Send** tick role in course, name and **email address**. Copy the
   **Deployment ID** it shows.
3. Use **Manage Placements** on the tool to add a placement: a **Course
   content tool** (with **Allow students access**) pointing to
   `https://YOUR-HOST/lti/launch/`, and, for Deep Linking, a **Deep Linking
   content tool**.

Then add it to Syllabrary with the issuer, client ID, deployment ID, OIDC
auth URL and keyset URL from the portal, and put your Learn address (for
example `https://learn.example.edu`) under **Framing**, since the issuer is
not your Learn address.

### Sakai

In Sakai, an administrator adds the tool in the **Administration
Workspace** > **External Tools** (LTI 1.3): the launch URL
`https://YOUR-HOST/lti/launch/`, the OIDC login URL
`https://YOUR-HOST/lti/login/`, the keyset URL
`https://YOUR-HOST/lti/jwks.json`, and the options to send the user's name
and email and to allow Deep Linking (content item selection). After saving,
Sakai shows its issuer, client ID, deployment ID, keyset URL and OIDC
authentication URL; add them to Syllabrary as for the other LMSs.

### Other LMSs

Any LMS that supports LTI 1.3 works the same way: give it the values from
Step 1, make sure it sends email addresses, then copy its issuer, client ID,
deployment ID, OIDC authentication URL and keyset URL into **Admin** > **LTI
platforms**.

## Step 3: Launch once and choose a section mapping

Open the link from a test course as an instructor. With no mapping set up,
the instructor sees **Link this course to your sections**, picks their
sections, and from then on everyone in that course sees that syllabus. That
works at any institution with no further setup.

To link courses automatically instead, look at the platform's admin page in
Syllabrary. **Course identifiers from the last launch** shows what the LMS
sent, for example:

```json
{
  "context_id": "123456",
  "context_label": "202608_12345",
  "context_title": "English Composition I",
  "course_section_sourcedid": "",
  "course_offering_sourcedid": "",
  "custom": {}
}
```

Each platform has these mapping fields:

- **Mapping source**: the launch value that holds the section ID (CRN,
  class number...) and usually the term: `context_label`, `context_title`,
  `context_id`, `course_section_sourcedid`, `course_offering_sourcedid`, or
  `custom:NAME` for a custom parameter.
- **Mapping pattern**: a regular expression with a group named `crn` for the
  section ID, and a group named `term` for the term code when the value has
  one. The default, `(?P<term>\d{6})[._\-: ](?P<crn>\d{4,6})`, matches
  Banner-style values like `202608_12345` or `202608.12345`. Every match
  counts, so a combined course whose code lists several sections maps to all
  of them.
- **Term value** (optional): when the mapping source has no term in it, the
  launch value that does, named the same way (for example `custom:term`). It
  can hold the term code or the term's name exactly as Syllabrary has it
  (for example `Spring 2027`; capitals don't matter).
- **Fixed term code** (optional, last resort): a term code to use when
  neither of the above gives one. Remember to change it each term.

A pattern without a `term` group needs a term value or a fixed term code.

### Mapping recipes

Check the **Course identifiers from the last launch** first: these are
starting points, and what your LMS sends depends on how your SIS feeds it.

| LMS | Mapping source | Pattern | Term value |
|---|---|---|---|
| D2L Brightspace, org unit code like `202608_12345` | `context_label` | the default | (none) |
| Any LMS, a code like `2027SP.40123` | where the code appears | `(?P<term>[A-Za-z0-9-]+)\.(?P<crn>\d+)` | (none) |
| Canvas, course SIS ID like `2027SP-40123` | `custom:course_sis_id` | `(?P<term>[A-Za-z0-9]+)-(?P<crn>\d+)` | (none) |
| Canvas, section SIS IDs that are just the section ID | `custom:section_sis_ids` | `(?P<crn>[A-Za-z0-9._-]+)` | `custom:term` (Canvas term name) |
| Moodle, course ID number like `40123` | `course_section_sourcedid` (Moodle usually sends the course's ID number here) | `(?P<crn>\d+)` | a custom parameter, or a fixed term code |
| Blackboard Learn, Course ID like `2027SP-HIST1110-40123` | `context_label` | `(?P<term>[A-Za-z0-9]+)-[A-Z]+\d+-(?P<crn>\d+)` | (none) |
| Sakai, site with a provider ID | `course_section_sourcedid` or `context_label` | depends on your provider IDs | as needed |

Canvas fills in its three custom fields from `/lti/canvas.json` at every
launch: `course_sis_id` (`$Canvas.course.sisSourceId`), `section_sis_ids`
(`$Canvas.course.sectionSisSourceIds`, the SIS IDs of the sections the
person launching is enrolled in) and `term` (`$Canvas.term.name`). For the
term name to work, Canvas's term names must match the `name` column of your
terms file.

How a launch finds its sections, first match wins:

1. a link added through Deep Linking (it carries its sections in the custom
   parameter `syllabrary_section`, for example `202608:12345`);
2. sections an instructor picked for this course;
3. the platform's mapping pattern.

## How instructors are matched

Syllabrary remembers which LMS account belongs to which Syllabrary login
(**Admin, LTI users**). Each platform decides how that link is made the first
time, with the setting **Trust the LMS email address for linking**
(`trust_email_for_linking`, under **Connecting LMS accounts to Syllabrary
logins** on the platform's admin page).

**Off (the default, and recommended).** The first time an instructor opens
Syllabrary from a course, the page says their LMS account is not connected
yet and shows a **Sign in to connect your account** button. It opens a new
tab, where they sign in to Syllabrary the usual way (single sign-on, or a
username and password), check the names shown, and press **Connect my
accounts**. From then on the LMS signs them straight in. The button works for
15 minutes. Syllabrary refuses to connect the accounts when the email the LMS
sent and the email of the Syllabrary login differ, and it never connects an
administrator (staff) account this way: another administrator links those
by hand in **Admin, LTI users**.

**On.** Syllabrary connects the accounts by the email address the LMS sends,
with no sign-in: it looks for an instructor in the imported schedule with
that email (see [instructor-emails.md](instructor-emails.md)), else an
existing login with that email. If that instructor has no Syllabrary login
yet, one is created without a password. Only the LMS **Instructor** role is
linked this way. Teaching assistants, content developers and course
administrators still see the instructor tools, but they always sign in once
to connect. Staff, administrator and turned-off accounts are never matched by
email.

Why on is risky: anyone who can make the LMS send a chosen email address
becomes that person in Syllabrary, with their syllabi. That happens when
people can edit the email on their own LMS profile, when an LMS
administrator or an integration sets it wrongly, when a test or sandbox
course lets someone act as an instructor, or when an address is given to a
new person later. Turn it on only if your LMS administrator confirms that
email addresses in the LMS come from the institutional directory, can't be changed
by their owners, and are never reused.

Accounts linked before this setting existed stay linked. To undo a link,
delete it in **Admin, LTI users**; the person then connects again on their
next launch.

An instructor's **Edit your syllabus** button opens a new tab that asks
**Continue as (their name)**; pressing the button signs them in. The link
works once and for five minutes, and only signs someone in when the button is
pressed, so a link checker or preview that opens it signs nobody in. Browsers
block the cookies a framed page needs to keep someone signed in, so the
editor always opens in its own tab. The forms shown inside the LMS (linking
a course to sections, Deep Linking) each work once and for 15 minutes; reload
the page for a fresh one.

## Security notes

- Launches are checked as LTI 1.3 requires: the platform's RS256 signature
  (keys fetched from its keyset URL and cached for an hour), issuer,
  audience and authorized party, expiry, deployment, message type, and a
  single-use state and nonce that expire after 10 minutes.
- Pages shown in the LMS may be framed only by the platform's own origin
  (add others under **Framing** on the platform). Every other Syllabrary
  page still refuses to be framed.
- The platform's keyset URL must use `https://` (plain `http://` is accepted
  only with `DJANGO_DEBUG=true`, for testing), and a key set larger than
  1 MB is refused.
- The tool's private key is stored in the database. Protect database
  backups accordingly. Retire replaced keys (see Step 1) so old keys are not
  published for ever.

## Testing without your LMS

You can try the whole flow against **saLTIre**
(<https://saltire.lti.app/platform>), a free public LTI 1.3 test platform,
before involving your LMS administrators. Use fictional data only.

1. Run Syllabrary locally with the demo data (`python manage.py setup_demo`).
2. Open saLTIre's platform page. Under **Security Model**, note
   **Platform/Issuer ID**, **Client ID**, **Deployment ID**,
   **Authentication request URL** and the platform's **Public keyset URL**,
   and add them as an LTI platform in Syllabrary (as in Step 2). Set the mapping
   source to `context_label` and the pattern to
   `(?P<term>\d{6})_(?P<crn>\d{5})`.
3. In saLTIre:
   - **Message**: LTI version **1.3.0**, message type
     **LtiResourceLinkRequest**, message URL `http://localhost:8000/lti/launch/`,
     signature method **RS256**.
   - **Security Model**: initiate login URL `http://localhost:8000/lti/login/`,
     redirection URI `http://localhost:8000/lti/launch/`. Because saLTIre's
     server can't reach your computer, clear the tool keyset URL and paste
     Syllabrary's public key into the tool public key box instead (do this
     after choosing the signature method, which clears the box).
   - **Context/Resource**: label `202702_20001` (a demo section).
   - **User**: role `http://purl.imsglobal.org/vocab/lis/v2/membership#Learner`
     for a student, or `...#Instructor` with email
     `alex.example@example.edu` for the demo instructor.
4. **Save**, then **Connect**. A student sees the ENGL 1101 demo syllabus. The
   instructor first gets **Sign in to connect your account**: sign in as the
   demo instructor in the new tab, connect, and connect again in saLTIre.
   Now the instructor also gets **Edit your syllabus**.
5. For Deep Linking, set the message type to **LtiDeepLinkingRequest**,
   connect as the instructor, pick sections and choose **Add link**. saLTIre
   shows the returned link and whether its signature verified.

These steps were run against saLTIre during development: student launch,
instructor launch into the editor, and a Deep Linking response that saLTIre
verified. A real Brightspace launch has not been tested yet.
