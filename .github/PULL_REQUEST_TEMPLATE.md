## Summary

<!-- What does this change, and why? Link the issue it closes ("Closes #123"). -->

## Changelog line

<!-- The line you added under "Unreleased" in CHANGELOG.md, or "None: no change an administrator or user would notice." -->

## Checklist

- [ ] **Tests**: added or updated for every behaviour change; `python -m pytest` passes and coverage stays at 85% or more.
- [ ] **Lint**: `ruff format .` and `ruff check .` are clean.
- [ ] **Migrations**: `DJANGO_DEBUG=true python manage.py makemigrations --check --dry-run` shows nothing missing.
- [ ] **Accessibility**: pages I changed work with the keyboard alone, have labels and headings in order, keep 4.5:1 text contrast, and images have alt text (WCAG 2.1 AA). No inline `<script>` or `onclick`.
- [ ] **Docs updated**: the relevant guide, and for a new setting, `.env.example` and the settings reference in `docs/admin-reference.md`. `mkdocs build --strict` passes if I changed docs.
- [ ] **Changelog**: a line under "Unreleased" in `CHANGELOG.md`, if anyone would notice.
- [ ] **No real data or secrets**: no real student or employee data, passwords or keys in code, tests, fixtures or screenshots.
