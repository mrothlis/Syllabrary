# Example Syllabrary SIS adapter

A small, working package that shows how to connect Syllabrary to a student
information system (SIS) through its API. Copy this folder, rename it, and
replace the part that reads data with calls to your own SIS. If your SIS can
export CSV files instead, you don't need an adapter at all: see
[docs/sis-adapters.md](../../docs/sis-adapters.md).

## What is in it

| File | What it does |
|---|---|
| `pyproject.toml` | Package details, and the entry point that registers the adapter as `example`. |
| `syllabrary_sis_example/adapter.py` | The adapter. It reads `sample.json` in place of a real API. |
| `sample.json` | A one-section schedule with made-up data. |
| `tests/test_adapter.py` | Tests you can copy: the records it returns, a clear error, and a full sync. |

## Try it

From the Syllabrary folder, with Syllabrary's virtual environment active:

1. Install the example: `pip install -e examples/sis_adapter_example`
2. Tell Syllabrary to use it and where the sample file is:

   ```
   export SIS_ADAPTER=example
   export EXAMPLE_SIS_FILE=examples/sis_adapter_example/sample.json
   ```

3. List the terms without saving anything: `python manage.py sync_sis --list-terms`
4. Save the schedule: `python manage.py sync_sis`
5. Run its tests: `python -m pytest examples/sis_adapter_example/tests`

## Making it your own

1. Rename the package folder and the class, and change the entry point name
   in `pyproject.toml` (the name before `=` is what `SIS_ADAPTER` is set to).
2. Replace `_get()` with requests to your SIS. Keep credentials in
   environment variables and list each one in your README.
3. Map your SIS's fields to `TermRecord` and `SectionRecord`. The field
   meanings and rules (section IDs unique within a term, stable instructor
   IDs, allowed characters) are in docs/sis-adapters.md.
4. Raise an exception with a clear message when something fails. Never return
   an empty list for a failure: Syllabrary would think every section had been
   cancelled.
