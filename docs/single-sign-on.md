# Single sign-on (SSO)

With single sign-on, faculty, chairs and administrators sign in to Syllabrary
with the same institutional account they use for email and the LMS. Nobody needs a
separate Syllabrary password.

This guide assumes you have a working Syllabrary (see [INSTALL.md](INSTALL.md))
and that someone else, usually an identity or IT security team, runs your
single sign-on service. You don't need to know how SSO works inside. You need
to send that team a request, wait for their answer, and copy their answer into
Syllabrary's settings file.

Plan on: 15 minutes to send the request, a few days for the identity team, 15
minutes to finish.

**Contents**

- [What changes for whom](#what-changes-for-whom)
- [Step 1. Find out which kind of SSO your institution uses](#step-1-find-out-which-kind-of-sso-your-institution-uses)
- [Step 2. Send the request to your identity team](#step-2-send-the-request-to-your-identity-team)
- [Step 3. Put their answer into Syllabrary's settings](#step-3-put-their-answer-into-syllabrarys-settings)
- [Step 4. Restart and test](#step-4-restart-and-test)
- [Step 5. Turn off passwords for everyone but administrators](#step-5-turn-off-passwords-for-everyone-but-administrators)
- [How people are matched to their courses](#how-people-are-matched-to-their-courses)
- [Administrators and other roles](#administrators-and-other-roles)
- [Every SSO setting](#every-sso-setting)
- [Troubleshooting](#troubleshooting)
- [For developers: try it with a test sign-in service](#for-developers-try-it-with-a-test-sign-in-service)

---

## What changes for whom

| Who | Before SSO | After SSO |
|---|---|---|
| Students and the public | Never sign in | Still never sign in. The library stays public. |
| Faculty | Syllabrary username and password | **Sign in with your institutional account** button on the sign-in page. Arriving from the LMS (LTI) works as before. |
| Chairs | Username and password | Institutional account. You still choose chairs in **Admin, Departments**. |
| Administrators | Username and password | Institutional account, if you set up an administrator group ([below](#administrators-and-other-roles)). |
| Break-glass administrator | Username and password | **Unchanged.** Keep one local administrator account so you can still get in if single sign-on is down. |

Syllabrary works with both kinds of SSO:

- **SAML 2.0**: Shibboleth and InCommon, Microsoft ADFS, Microsoft Entra ID
  (formerly Azure AD), Okta, Google Workspace, Ping, CAS servers with SAML,
  and most others.
- **OpenID Connect (OIDC)**: Microsoft Entra ID, Okta, Google, Keycloak, Ping,
  and others.

Signing out of Syllabrary does not sign the person out of their institutional account.
That is normal for SSO.

> **Before you start at a public institution:** connecting a new application to
> single sign-on usually needs approval. Ask your IT department how to request
> it; many institutions have a form for "new SSO application" or "SAML/OIDC
> integration". Don't try to connect to the real institutional service without it.

---

## Step 1. Find out which kind of SSO your institution uses

Ask your IT help desk: "Do we connect new web applications to single sign-on
with SAML or OpenID Connect, and who handles those requests?" If they say
both, pick the one they prefer. If you have to choose yourself:

| Your single sign-on is... | Use |
|---|---|
| Shibboleth, or you're in InCommon | SAML |
| Microsoft ADFS | SAML |
| Microsoft Entra ID (Azure AD, Microsoft 365) | Either. OIDC is a little simpler. |
| Okta | Either. OIDC is a little simpler. |
| Google Workspace | OIDC for any Google account in your domain; SAML if your Google admin prefers it |
| Something else | Whatever your identity team supports |

You also need your **Syllabrary web address**, for example
`https://syllabus.example.edu`. It must be the address people really use, with
`https://`. SSO won't work on `http://` addresses other than `localhost`.

---

## Step 2. Send the request to your identity team

Copy the request for your kind of SSO, replace `syllabus.example.edu` with your
Syllabrary address everywhere, and send it the way your IT department asks
(ticket, form or email).

### If you use SAML

> **Subject: New SAML application: Syllabrary (syllabus library)**
>
> We are setting up Syllabrary, our syllabus library, at
> https://syllabus.example.edu. Faculty and staff need to sign in to it with
> their institutional accounts. Students and the public don't sign in.
>
> Our service provider (SP) details:
>
> - SP metadata URL: `https://syllabus.example.edu/sso/saml/campus/metadata/`
> - Entity ID: `https://syllabus.example.edu/sso/saml/campus/metadata/`
> - Assertion Consumer Service (ACS) URL, HTTP-POST binding:
>   `https://syllabus.example.edu/sso/saml/campus/acs/`
> - Sign-on URL (where sign-in starts):
>   `https://syllabus.example.edu/accounts/login/`
> - We need signed assertions (SHA-256). SP-initiated sign-in only.
>
> Please release these attributes:
>
> - **Email address** (required), for example `mail` /
>   `urn:oid:0.9.2342.19200300.100.1.3`
> - **First name and last name** (`givenName`, `sn`)
> - **Employee or SIS ID** (optional), if you can release the same ID our
>   student information system uses for instructors
> - **Group or affiliation** (optional), for example `eduPersonAffiliation`, so we can
>   limit sign-in to faculty and staff, and a group for Syllabrary
>   administrators if you can make one
> - A stable person identifier, if you have one (`eduPersonPrincipalName`,
>   `subject-id`, or a persistent NameID). If you also provide our instructor
>   directory, its `sso_id` column must hold this same value.
>
> Please send back: your IdP **entity ID**, your IdP **metadata URL** (or the
> metadata file, or the sign-on URL plus signing certificate), and the exact
> names of the attributes you'll release.

### If you use OpenID Connect

> **Subject: New OpenID Connect application: Syllabrary (syllabus library)**
>
> We are setting up Syllabrary, our syllabus library, at
> https://syllabus.example.edu. Faculty and staff need to sign in to it with
> their institutional accounts. Students and the public don't sign in.
>
> Please register a confidential web application (authorization code flow):
>
> - Redirect URI: `https://syllabus.example.edu/sso/oidc/campus/login/callback/`
> - Sign-in starts at: `https://syllabus.example.edu/accounts/login/`
> - Scopes: `openid email profile`
> - We use PKCE and a client secret.
>
> Claims we need: `email` (required), `given_name`, `family_name`. Optional:
> a `groups` (or `roles`) claim so we can limit sign-in to faculty and staff and
> mark Syllabrary administrators, and an employee ID claim matching our student
> information system's instructor ID.
>
> Please send back: the **issuer URL**, the **client ID**, and the **client
> secret** (through a secure channel, not plain email), and the exact claim
> names for groups and employee ID if you include them. If you also provide
> our instructor directory, its `sso_id` column must hold the `sub` value you
> send for each person.

**Notes for specific services** (pass along if your identity team asks):

- **Microsoft Entra ID, OIDC.** App registration, platform "Web", redirect URI
  as above. The issuer URL is
  `https://login.microsoftonline.com/<tenant ID>/v2.0`. Use the tenant ID, not
  `common` or `organizations`. Entra sends `email` only if the account has a
  mail address; add the optional claims `email`, `given_name`, `family_name`
  under **Token configuration**, and **Add groups claim** if you want groups
  (it sends group object IDs, so use those IDs in `SSO_ADMIN_GROUPS`).
- **Microsoft Entra ID, SAML.** Enterprise application, "Non-gallery".
  Identifier = the entity ID above, Reply URL = the ACS URL above. The default
  claims (email address, given name, surname) already match Syllabrary. The
  metadata URL is on the **SAML Certificates** card ("App Federation Metadata
  Url").
- **ADFS.** Relying party trust from the SP metadata URL above. Claim rules:
  send E-Mail-Addresses, Given-Name and Surname as the outgoing claim types of
  the same names.
- **Shibboleth / InCommon.** Load the SP metadata URL; release `mail`,
  `givenName`, `sn`, `eduPersonPrincipalName`, and `eduPersonAffiliation` if
  you want to limit sign-in. If your federation requires it, give Syllabrary a
  signing certificate ([SSO_SAML_SP_CERT](#every-sso-setting)).
- **Okta.** OIDC "Web Application", sign-in redirect URI as above. Issuer is
  `https://<your-okta-domain>/oauth2/default` (or your custom authorization
  server). For groups, add a `groups` claim to the ID token.
- **Google.** In Google Cloud Console, create an OAuth client ID of type "Web
  application" with the redirect URI above. Issuer is
  `https://accounts.google.com`. Google has no groups claim, so set
  `SSO_ALLOWED_EMAIL_DOMAINS` to your domain to keep out personal Gmail
  accounts.

---

## Step 3. Put their answer into Syllabrary's settings

> **The short way, for OpenID Connect (Entra ID, Okta, Google, Keycloak):**
> on a server installed with the Docker guide, run
> `sudo ./syllabrary.sh sso`; on the Linux service (no Docker),
> `sudo deploy/linux/syllabrary-service.sh sso`. It asks for the tenant or issuer, client ID,
> client secret, allowed email domain and the secret's expiry date, writes
> all of the settings below, restarts, and tells you how to test. The rest
> of this step is the same thing by hand (and the only way for SAML).

Open the settings file. On a server installed with the [Linux server with Docker guide](install/linux-docker.md) (other setups: see [Changing a setting](install/set-up.md#running-a-command-on-your-setup)):

```sh
sudo nano /opt/syllabrary/.env
```

Go to the end of the file and paste the block for your service from below,
replacing the example values with what your identity team sent. Then save
(Ctrl+O, Enter) and exit (Ctrl+X).

Every block starts with the same three lines. Change `example.edu` to your
email domain:

```sh
# --- Single sign-on ---
SSO_ALLOWED_EMAIL_DOMAINS=example.edu
SSO_BUTTON_LABEL=Sign in with your institutional account
```

`SSO_ALLOWED_EMAIL_DOMAINS` makes sure only accounts from your institution can sign
in. Always set it. If staff use more than one domain, list them all separated
by commas. Subdomains are included automatically. Syllabrary refuses to start
with SSO turned on and this setting empty, and says so in its log. Only if
you really mean to let any email domain in (for example, your sign-in service
already allows only your own people), set `SSO_ALLOW_ANY_DOMAIN=true` instead.

### SAML, when they send a metadata URL (most common)

```sh
SSO_PROTOCOL=saml
SSO_SAML_IDP_ENTITY_ID=https://idp.example.edu/idp/shibboleth
SSO_SAML_IDP_METADATA_URL=https://idp.example.edu/idp/shibboleth
```

The entity ID is usually a URL but is just a name. Copy it exactly. For
Microsoft Entra ID it looks like `https://sts.windows.net/<tenant ID>/`; for
ADFS, `http://adfs.example.edu/adfs/services/trust`.

### SAML, when they send a sign-on URL and a certificate instead

Save the certificate they sent as a file in Syllabrary's data folder:

```sh
sudo mkdir -p /opt/syllabrary/data/sso
sudo nano /opt/syllabrary/data/sso/idp-certificate.pem
```

Paste the certificate, including the `-----BEGIN CERTIFICATE-----` and
`-----END CERTIFICATE-----` lines, save and exit. Then in `.env`:

```sh
SSO_PROTOCOL=saml
SSO_SAML_IDP_ENTITY_ID=https://idp.example.edu/idp/shibboleth
SSO_SAML_IDP_SSO_URL=https://idp.example.edu/idp/profile/SAML2/Redirect/SSO
SSO_SAML_IDP_CERT_FILE=/data/sso/idp-certificate.pem
```

(`/opt/syllabrary/data` on the server is `/data` inside Syllabrary, which is
why the path starts with `/data`.)

### OpenID Connect: Microsoft Entra ID

```sh
SSO_PROTOCOL=oidc
SSO_OIDC_ISSUER=https://login.microsoftonline.com/00000000-0000-0000-0000-000000000000/v2.0
SSO_OIDC_CLIENT_ID=11111111-1111-1111-1111-111111111111
SSO_OIDC_CLIENT_SECRET=paste-the-client-secret-value-here
# When the client secret expires (its page in the Azure portal shows the date).
# Entra ID client secrets last at most two years; the Site check page and the
# health alert emails then warn 30 days ahead, instead of sign-in suddenly
# breaking when the secret runs out.
SSO_SECRET_EXPIRES=2028-12-01
```

### OpenID Connect: Okta

```sh
SSO_PROTOCOL=oidc
SSO_OIDC_ISSUER=https://example.okta.com/oauth2/default
SSO_OIDC_CLIENT_ID=0oa1example2client3
SSO_OIDC_CLIENT_SECRET=paste-the-client-secret-here
```

### OpenID Connect: Google

```sh
SSO_PROTOCOL=oidc
SSO_OIDC_ISSUER=https://accounts.google.com
SSO_OIDC_CLIENT_ID=123456789-example.apps.googleusercontent.com
SSO_OIDC_CLIENT_SECRET=paste-the-client-secret-here
```

### OpenID Connect: anything else

The issuer URL is the address that has `/.well-known/openid-configuration`
after it. Ask for it by that description if your identity team uses another
name.

### If they told you attribute or claim names

Syllabrary already looks for the common names (see
[Every SSO setting](#every-sso-setting)), so usually you add nothing. If your
identity team uses a name Syllabrary doesn't know, add a line, for example:

```sh
SSO_ATTR_EMPLOYEE_ID=bannerID
SSO_ATTR_GROUPS=memberOf
```

After sign-in is working, a superuser can also change these names (except the
stable ID, `SSO_ATTR_UID`), the allowed domains and groups, the administrator
groups, account creation and the button text on the
[Connections page](connections.md) (**Single sign-on**), without a restart.
Every change is in the audit trail. The protocol, the sign-in service's
details and the client secret or key stay in the server settings.

---

## Step 4. Restart and test

```sh
cd /opt/syllabrary
sudo ./syllabrary.sh restart
sudo ./syllabrary.sh check
```

If `restart` stops with a message starting with `RuntimeError`, it names the
setting that is missing or wrong. Fix it in `.env` and restart again.

Then test:

1. Open a **private (incognito) browser window** and go to your Syllabrary
   address, then **Sign in**.
2. You should see a **Sign in with your institutional account** button. Click it.
3. Sign in on your single sign-on page. You come back to **My syllabi**.
4. Ask one instructor who teaches this term to try it. They should see their
   own sections under **My syllabi**.
5. Check your break-glass account still works: in another private window,
   open **Sign in**, click **Sign in with a username and password**,
   and sign in with your local administrator account.

If something goes wrong, see [Troubleshooting](#troubleshooting).

---

## Step 5. Turn off passwords for everyone but administrators

Once single sign-on works, you can stop faculty from using Syllabrary
passwords. Add to `.env`:

```sh
LOCAL_LOGIN=admins-only
```

and restart (`sudo ./syllabrary.sh restart`). Now:

- The sign-in page shows the single sign-on button first, and the password form is
  folded under **Administrator sign in**.
- Only **superuser** accounts (the ones made with
  `sudo ./syllabrary.sh create-admin`) can sign in with a password. Everyone
  else gets the same "check your username and password" message as for a wrong
  password.

Keep at least one superuser account with a strong password stored somewhere
safe (a password manager your institution approves). It's your way in if
single sign-on is down or misconfigured. To go back, remove the line and
restart.

---

## How people are matched to their courses

When someone signs in with their institutional account, Syllabrary looks for their
account in this order:

1. **Someone who signed in with SSO before**: the same account as last time.
2. **The instructor matched to their row in the
   [instructor directory](instructor-directory.md)**, if IT staff provide
   one: the row whose sign-in ID, SIS ID (the employee ID single sign-on
   sends) or email matches. This is the most reliable way when the schedule
   has no email for some instructors, or a different one.
3. **An instructor in the course schedule with the same email address**
   (upper/lower case doesn't matter). Their sections are ready for them under
   **My syllabi**. If they had a Syllabrary login already (from an LMS launch
   or **Create logins**), they get that same account, with all their drafts.
4. **An instructor whose SIS ID equals the employee ID** from single sign-on,
   if your identity team releases one. This helps when the schedule has no
   email or a different one.
5. **An existing Syllabrary account with the same email**, such as a chair or
   staff member you created by hand.
6. **Nobody**: a new account is created (set `SSO_AUTO_CREATE_USERS=false` to
   refuse instead). This is for chairs, staff, and new hires not yet in the
   schedule. If they're added to the schedule later with that email, the next
   sign-in links them.

That's why instructor emails matter: check them before turning SSO on (see
[instructor-emails.md](instructor-emails.md)), or better, have IT staff
provide the [instructor directory](instructor-directory.md), which keeps them
right automatically.

With OpenID Connect, if the sign-in service says an email address is not
verified (the `email_verified` claim is `false`), the person is refused,
because anyone could have typed that address. Services that never send the
claim (Microsoft Entra ID, for one) are not affected. To refuse sign-ins that
don't send `email_verified` at all, set `SSO_OIDC_REQUIRE_EMAIL_VERIFIED=true`.

### Administrator accounts and single sign-on

Steps 2 to 4 above never connect a first sign-in through single sign-on to an
**administrator** account (one with **Staff status**) or a **superuser**
account. If someone could get an email address that matches an
administrator's, for example through a reused or misconfigured address, they
would otherwise get that administrator's rights. The person sees "This is an
administrator account" and can keep signing in with their username and
password. The server log has a line containing `did not connect to
administrator account`, with the values needed to connect it by hand.

To connect an administrator's single sign-on to their account, use one of these:

- **By hand (recommended).** Sign in as another administrator and open
  **Admin, Social accounts, Add social account**. Choose the person's account
  as **User**, and copy **Provider** and **UID** from the log line. Save. Their
  next single sign-on uses that account.
- **With a setting, for a short time.** Add `SSO_LINK_STAFF_BY_EMAIL=true` to
  the settings file and restart. Ask the person to sign in with the single sign-on
  button once. Remove the line again and restart. Once connected, later
  sign-ins work without the setting.

Superuser accounts need `SSO_LINK_SUPERUSERS=true` instead (or as well), so
your break-glass account stays password-only unless you decide otherwise.

### Upgrading: email is no longer used to recognize a returning person

Older versions recognized a returning SAML sign-in by email address when the
sign-in service sent no stable ID (none of the names under `SSO_ATTR_UID`).
Email addresses can change or be given to someone else later, so Syllabrary
now uses the SAML NameID in that case (OpenID Connect always uses `sub`, so it
is not affected).

You don't need to do anything. The first time each such person signs in
after the upgrade, Syllabrary finds the old email-based link, moves it to the
NameID, and records `auth.sso_link_updated` in the audit trail. They keep
their account and drafts. Two things to check:

- The NameID should be stable. Ask your identity team for a **persistent**
  NameID (or to release `subject-id` or `eduPersonPrincipalName`). A
  **transient** NameID changes at every sign-in; each sign-in would then look
  new and be matched again by email.
- If you set `SSO_ATTR_UID` yourself and listed an email attribute in it,
  it keeps working as before. Consider removing it once your identity team
  sends a stable ID.

---

## Administrators and other roles

| Role | How it's set with SSO |
|---|---|
| Faculty | Automatic: anyone who signs in can edit their own sections. |
| Department chair | In **Admin, Departments**, add the person to **Chairs**. They must have signed in once so their account exists. |
| Administrator | Either give their account **Staff status** in **Admin, Users** by hand, or let a identity-provider group decide (below). |

**Administrators from a identity-provider group.** Ask your identity team for a group
(for example `syllabrary-admins`) and to send group membership. Then:

```sh
SSO_ADMIN_GROUPS=syllabrary-admins
```

At every sign-in, members of that group become Syllabrary administrators (they
can open **Admin** and manage templates, terms, departments and syllabi) and
people who have left the group lose it. Superusers are never changed. With
Microsoft Entra ID, groups arrive as long ID numbers; use the group's
**Object ID**.

**Only some people may sign in.** To keep out students, for example:

```sh
SSO_ALLOWED_GROUPS=faculty,staff,syllabrary-admins
```

Anyone with none of those values in their group or affiliation attribute sees
"Your account isn't allowed to sign in here". Values are compared without
regard to upper/lower case. With Shibboleth, `eduPersonAffiliation` values
such as `faculty`, `staff` and `employee` work well here.

---

## Every SSO setting

All go in `.env`. After changing any, run `sudo ./syllabrary.sh restart`.

### General

| Setting | What it does | Example |
|---|---|---|
| `SSO_PROTOCOL` | Turns SSO on: `saml` or `oidc`. Empty or missing means off. | `saml` |
| `SSO_BUTTON_LABEL` | Text on the sign-in button. | `Sign in with your institutional account` |
| `SSO_ALLOWED_EMAIL_DOMAINS` | Only these email domains may sign in (subdomains included). **Always set this.** | `example.edu` |
| `SSO_ALLOWED_GROUPS` | If set, only people with one of these group/affiliation values may sign in. | `faculty,staff` |
| `SSO_ADMIN_GROUPS` | People with one of these values become administrators; others lose it at their next sign-in. | `syllabrary-admins` |
| `SSO_AUTO_CREATE_USERS` | Create accounts for people who match no instructor or account. Default `true`. | `false` |
| `SSO_ALLOW_ANY_DOMAIN` | Start even though `SSO_ALLOWED_EMAIL_DOMAINS` is empty, letting every email domain in. Default `false`. | `true` |
| `SSO_LINK_SUPERUSERS` | Let SSO sign in to a superuser account with the same email. Default `false`. | `true` |
| `SSO_LINK_STAFF_BY_EMAIL` | Let a first SSO sign-in connect to an administrator (staff) account with the same email. Default `false`; see "Administrator accounts and single sign-on". | `true` |
| `LOCAL_LOGIN` | `everyone` (default) or `admins-only` (passwords for superusers only). `admins-only` needs SSO on. | `admins-only` |
| `SSO_SECRET_EXPIRES` | When the OIDC client secret or SAML signing certificate expires. The Site check page warns 30 days ahead and administrators are emailed, so sign-in doesn't break by surprise. | `2028-12-01` |
| `INSTRUCTOR_DIRECTORY_SSO_VALUE` | Which sign-in value the [instructor directory](instructor-directory.md)'s sign-in ID column holds: `uid` (default), `email`, `employee_id`, or an attribute or claim name. | `uid` |

### SAML

| Setting | What it does |
|---|---|
| `SSO_SAML_IDP_ENTITY_ID` | **Required.** The single sign-on service's entity ID. |
| `SSO_SAML_IDP_METADATA_URL` | Where to read its metadata (re-read every 4 hours, so certificate changes are picked up). |
| `SSO_SAML_IDP_SSO_URL` | Instead of a metadata URL: its single sign-on URL (HTTP-Redirect binding)... |
| `SSO_SAML_IDP_CERT` or `SSO_SAML_IDP_CERT_FILE` | ...and its signing certificate (the text, or a path to a file with it). |
| `SSO_SAML_IDP_SLO_URL` | Optional single logout URL. |
| `SSO_SAML_SP_ENTITY_ID` | Syllabrary's own entity ID. Default: the metadata URL, `https://<your address>/sso/saml/campus/metadata/`. Only change it if your identity team insists. |
| `SSO_SAML_SP_CERT` / `SSO_SAML_SP_KEY` (or `_FILE`) | Optional certificate and private key for Syllabrary, if your federation wants signed requests or encrypted assertions. Both or neither. Make one with `openssl req -x509 -newkey rsa:3072 -nodes -days 3650 -subj "/CN=syllabus.example.edu" -keyout sp-key.pem -out sp-cert.pem` and put the files in `data/sso/`. |
| `SSO_SAML_WANT_ASSERTION_ENCRYPTED` | `true` to require encrypted assertions (needs the SP certificate). Default `false`. |
| `SSO_SAML_WANT_ASSERTION_SIGNED` / `SSO_SAML_WANT_MESSAGE_SIGNED` | Which signature to require. Defaults `true` / `false`. If your service signs only the whole response, set the first `false` and the second `true`; something must always be signed. |
| `SSO_SAML_ORGANIZATION_NAME`, `SSO_SAML_ORGANIZATION_URL`, `SSO_SAML_CONTACT_EMAIL` | Optional, shown in Syllabrary's metadata. Some federations (InCommon) want them. |

### OpenID Connect

| Setting | What it does |
|---|---|
| `SSO_OIDC_ISSUER` | **Required.** Issuer URL (the part before `/.well-known/openid-configuration`). |
| `SSO_OIDC_CLIENT_ID` | **Required.** Client (application) ID. |
| `SSO_OIDC_CLIENT_SECRET` or `SSO_OIDC_CLIENT_SECRET_FILE` | **Required.** Client secret, or a path to a file holding it. |
| `SSO_OIDC_SCOPES` | Default `openid,email,profile`. |
| `SSO_OIDC_TOKEN_AUTH_METHOD` | Only if your service requires it: `client_secret_post` or `client_secret_basic`. |
| `SSO_OIDC_REQUIRE_EMAIL_VERIFIED` | Refuse sign-ins that don't send `email_verified=true`. Default `false` (only an explicit `false` is refused). |

### Attribute and claim names

Each takes a comma-separated list of names to try, in order. You only need
these if your identity team uses a name not in the defaults.

| Setting | Used for | Names tried by default |
|---|---|---|
| `SSO_ATTR_EMAIL` | Email (required) | `email`, `mail`, `urn:oid:0.9.2342.19200300.100.1.3`, `http://schemas.xmlsoap.org/ws/2005/05/identity/claims/emailaddress`, `emailAddress`, `upn`, `preferred_username` |
| `SSO_ATTR_FIRST_NAME` | First name | `given_name`, `givenName`, `firstName`, `urn:oid:2.5.4.42`, `.../claims/givenname` |
| `SSO_ATTR_LAST_NAME` | Last name | `family_name`, `sn`, `surname`, `lastName`, `urn:oid:2.5.4.4`, `.../claims/surname` |
| `SSO_ATTR_FULL_NAME` | Name, if first/last are missing | `name`, `displayName`, `urn:oid:2.16.840.1.113730.3.1.241` |
| `SSO_ATTR_EMPLOYEE_ID` | Matching to the schedule's instructor ID | `employee_id`, `employeeID`, `employeeNumber`, `urn:oid:2.16.840.1.113730.3.1.3` |
| `SSO_ATTR_GROUPS` | `SSO_ALLOWED_GROUPS`, `SSO_ADMIN_GROUPS` | `groups`, `roles`, `memberOf`, `eduPersonAffiliation`, `eduPersonScopedAffiliation`, `eduPersonEntitlement` (and their `urn:oid` names), Microsoft `.../claims/groups` and `.../claims/role` |
| `SSO_ATTR_UID` | (SAML) recognizing a returning person | `sub`, `subject-id`, `eduPersonPrincipalName`, Entra `objectidentifier`, `oid`. Falls back to the NameID. Email is not used. |

### Addresses your identity team needs

Replace `syllabus.example.edu` with your address.

| | SAML | OpenID Connect |
|---|---|---|
| Metadata / entity ID | `https://syllabus.example.edu/sso/saml/campus/metadata/` | (none) |
| Where responses come back | ACS: `https://syllabus.example.edu/sso/saml/campus/acs/` | Redirect URI: `https://syllabus.example.edu/sso/oidc/campus/login/callback/` |
| Where sign-in starts | `https://syllabus.example.edu/accounts/login/` | `https://syllabus.example.edu/accounts/login/` |

These use `https://` only if Syllabrary knows it's behind HTTPS: the
installer's `DJANGO_BEHIND_HTTPS_PROXY=true` does that. Check by opening the
metadata URL (SAML): every address in it should start with `https://`.

---

## Troubleshooting

When single sign-on is refused, Syllabrary shows a page saying why, and writes
a line starting with `Single sign-on refused` or `Single sign-on failed` to its
log. To see the log:

```sh
cd /opt/syllabrary
sudo ./syllabrary.sh logs
```

| What you see | What to do |
|---|---|
| No single sign-on button on the sign-in page | `SSO_PROTOCOL` isn't set, or Syllabrary wasn't restarted. |
| `RuntimeError: SSO_PROTOCOL=... needs ...` when starting | A required setting is missing. The message names it. |
| The identity provider's page says the redirect URI or reply URL doesn't match | The address registered with your identity team must match exactly, including `https://`, `/sso/...` and the trailing `/`. Send them the table above again. If Syllabrary shows `http://` addresses, set `DJANGO_BEHIND_HTTPS_PROXY=true`. |
| "Single sign-on did not send your email address" | Ask your identity team to release the email attribute/claim. If they send it under an unusual name, set `SSO_ATTR_EMAIL`. |
| "This email address can't sign in here" | The email's domain isn't in `SSO_ALLOWED_EMAIL_DOMAINS`. |
| "Your account isn't allowed to sign in here" | The person has none of the `SSO_ALLOWED_GROUPS` values. Check the log and what your identity team sends. |
| "This is an administrator account" | The email belongs to an administrator or superuser account, which single sign-on doesn't connect to on its own. Use the password, or connect it as described in "Administrator accounts and single sign-on". |
| "Your email address isn't verified" | OpenID Connect sent `email_verified=false` (or didn't send it, with `SSO_OIDC_REQUIRE_EMAIL_VERIFIED=true`). Ask your identity team. |
| `ImproperlyConfigured: Single sign-on (SSO_PROTOCOL) is on, but SSO_ALLOWED_EMAIL_DOMAINS is empty` when starting | Set `SSO_ALLOWED_EMAIL_DOMAINS` to your email domain (or `SSO_ALLOW_ANY_DOMAIN=true`). |
| "No Syllabrary account for you yet" | `SSO_AUTO_CREATE_USERS=false` and the person isn't an instructor in the schedule. |
| "Single sign-on didn't finish", log says `not signed` | Your service doesn't sign the assertion. Ask it to (preferred), or set `SSO_SAML_WANT_ASSERTION_SIGNED=false` and `SSO_SAML_WANT_MESSAGE_SIGNED=true`. |
| "Single sign-on didn't finish", log mentions `audience` or `destination` | The entity ID or ACS URL registered with your identity team doesn't match Syllabrary's metadata. Send them the metadata URL again. |
| "Single sign-on didn't finish", log mentions `certificate` or `signature validation failed` | The IdP certificate changed. With a metadata URL, restart Syllabrary to re-read it now. With `SSO_SAML_IDP_CERT_FILE`, replace the file with the new certificate. |
| An instructor sees no sections | Their email in the schedule differs from their institutional email. Fix it in **Admin, Instructors**, or import emails ([instructor-emails.md](instructor-emails.md)). Their next sign-in links them. If they already got a new, separate account, link it by choosing that account as the instructor's **User** in **Admin, Instructors**. |
| `check` reports `syllabrary.E001` or `syllabrary.E002` | The SAML libraries `lxml` and `xmlsec` don't match. The Docker image installs a matching pair, so on Docker please report it as a bug. Without Docker: `pip install --force-reinstall --no-cache-dir lxml xmlsec` in Syllabrary's Python environment. |

---

## For developers: try it with a test sign-in service

You can try both kinds of SSO on your own computer with
[Keycloak](https://www.keycloak.org/), a free sign-in server, without touching
any real institutional system. This is how Syllabrary's SSO was tested.

1. Start Keycloak (needs Docker):

   ```sh
   docker run -p 8080:8080 -e KC_BOOTSTRAP_ADMIN_USERNAME=admin \
     -e KC_BOOTSTRAP_ADMIN_PASSWORD=admin quay.io/keycloak/keycloak start-dev
   ```

2. Open http://localhost:8080, sign in as `admin` / `admin`, and create a
   realm named `example`. Add a user with an email address and a password, and
   a group `syllabrary-admins` if you want to try administrator groups.
3. **OIDC:** create a client `syllabrary`, turn on **Client authentication**,
   set the redirect URI to
   `http://localhost:8000/sso/oidc/campus/login/callback/`, and copy the secret
   from **Credentials**. For groups, add a "Group Membership" mapper with claim
   name `groups` and **Full group path** off. Then run Syllabrary with:

   ```sh
   SSO_PROTOCOL=oidc
   SSO_OIDC_ISSUER=http://localhost:8080/realms/campus
   SSO_OIDC_CLIENT_ID=syllabrary
   SSO_OIDC_CLIENT_SECRET=<the secret>
   SSO_ADMIN_GROUPS=syllabrary-admins
   ```

4. **SAML:** create a SAML client with client ID
   `http://localhost:8000/sso/saml/campus/metadata/`, valid redirect URI
   `http://localhost:8000/sso/saml/campus/*`, and master SAML processing URL
   `http://localhost:8000/sso/saml/campus/acs/`. Under **Keys**, turn off
   **Client signature required**. Add "User Property" mappers for `email`,
   `firstName` and `lastName` (SAML attribute names `email`, `givenName`,
   `sn`), and a "Group list" mapper named `memberOf` for groups. Then:

   ```sh
   SSO_PROTOCOL=saml
   SSO_SAML_IDP_ENTITY_ID=http://localhost:8080/realms/campus
   SSO_SAML_IDP_METADATA_URL=http://localhost:8080/realms/campus/protocol/saml/descriptor
   SSO_ADMIN_GROUPS=syllabrary-admins
   ```

The automated tests (`pytest tests/test_sso.py`) cover matching, roles and
settings without Keycloak.

Under the hood, Syllabrary uses
[django-allauth](https://docs.allauth.org/) for the SAML and OpenID Connect
exchange (SAML through OneLogin's python3-saml). Settings are built in
`config/sso.py`; matching and roles are in `syllabrary/sso.py`.
