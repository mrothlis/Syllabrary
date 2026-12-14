# Guide screenshots

The pictures in [../feature-guide.md](../feature-guide.md) come from a
fictional institution, Example University, built by `seed.py`. Every name, course,
email address and policy in it is made up. Never take guide screenshots from a
real install.

To refresh them after a UI change:

```sh
pip install -r requirements-dev.txt
npm install playwright && npx playwright install chromium   # once
sh docs/guide-screenshots/refresh.sh
```

`refresh.sh` builds a throwaway SQLite database, starts the development server
on port 8765, and writes every picture to `docs/screenshots/guide/`, replacing
the old ones. To add a picture, add a `shot(...)` line to `capture.mjs` and
reference the file from the guide.

The LMS pictures come from real LTI 1.3 launches against the simulated LMS used
in the tests (`tests/test_lti.py`), so they need no LMS.

## Using the fictional institution for a live demo

`seed.py` also makes a good demo database on your own computer:

```sh
pip install -r requirements-dev.txt
export DJANGO_DEBUG=true DATABASE_URL=sqlite:///demo.sqlite3
export DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,testserver
python docs/guide-screenshots/seed.py demo-files
python manage.py runserver
```

Sign in as `admin`, `alex.example` (faculty) or `riley.doe` (English chair),
all with the password `guide-screenshots-only`. Never use these accounts on a
server anyone else can reach.
