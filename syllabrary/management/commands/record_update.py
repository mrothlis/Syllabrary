"""Tell Syllabrary what the server's update job found and did.

``syllabrary.sh update --auto`` runs this after every Sunday run, so the Site
check page shows the version, the newest release and the last update, and
administrators get an email when something was installed, held back or failed.
Another update process (a Windows task, a cloud pipeline) can run it too.
"""

from django.core.management.base import BaseCommand

from syllabrary import updates


class Command(BaseCommand):
    help = "Record what the update job did (for the Site check page), and email administrators about it."

    def add_arguments(self, parser):
        parser.add_argument("--result", required=True, choices=sorted(updates.RESULTS))
        parser.add_argument("--from", dest="previous", default="", help="The version before the job ran.")
        parser.add_argument("--to", dest="current", default="", help="The version running afterwards.")
        parser.add_argument("--newest", default="", help="The newest release the job saw.")
        parser.add_argument("--mode", default="", choices=["", *updates.MODES], help="AUTO_UPDATES.")
        parser.add_argument("--note", default="", help="One more sentence, e.g. about a release left for a person.")
        parser.add_argument("--email", action="store_true", help="Email administrators if this is news.")

    def handle(self, *args, **o):
        strip = lambda v: (v or "").strip().removeprefix("v")  # noqa: E731
        report = updates.UpdateReport(
            result=o["result"],
            current=strip(o["current"]) or strip(o["previous"]),
            previous=strip(o["previous"]),
            newest=strip(o["newest"]),
            mode=o["mode"],
            note=" ".join((o["note"] or "").split())[:300],
        )
        earlier = updates.last()
        updates.save(report)
        self.stdout.write(f"Recorded: {report.sentence()}")
        if o["email"]:
            if updates.email(report, earlier[0] if earlier else None):
                self.stdout.write("Emailed the administrators.")
