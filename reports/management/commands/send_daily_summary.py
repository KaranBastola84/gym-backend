import os

from django.core.management.base import BaseCommand
from django.utils import timezone

from core.models import Tenant
from reports.reminders import daily_summary


class Command(BaseCommand):
    help = (
        "Print or email the owner daily summary (FR-73). "
        "Set OWNER_SUMMARY_EMAILS to send by email; otherwise it only logs the summary."
    )

    def add_arguments(self, parser):
        parser.add_argument("--date", help="Day as YYYY-MM-DD. Defaults to today.")
        parser.add_argument("--tenant", help="Only this tenant slug.")

    def handle(self, *args, **options):
        from django.utils.dateparse import parse_date

        day = parse_date(options["date"]) if options.get("date") else timezone.localdate()
        if day is None:
            self.stderr.write("Enter a valid --date (YYYY-MM-DD).")
            return
        tenants = Tenant.objects.filter(is_active=True)
        if options.get("tenant"):
            tenants = tenants.filter(slug=options["tenant"])
        recipients = [
            address.strip()
            for address in os.environ.get("OWNER_SUMMARY_EMAILS", "").split(",")
            if address.strip()
        ]
        for tenant in tenants:
            data = daily_summary(tenant=tenant, date=day)
            lines = [
                f"Daily summary for {tenant.name} on {data['date']}",
                f"Collections: {data['collections']}",
                f"Refunds: {data['refunds']}",
                f"Expenses: {data['expenses']}",
                f"Net: {data['net']}",
                f"Check-ins: {data['check_ins']}",
                f"New members: {data['new_members']}",
            ]
            text = "\n".join(lines)
            if recipients:
                from django.core.mail import send_mail

                send_mail(
                    subject=f"Daily summary - {tenant.name} - {data['date']}",
                    message=text,
                    from_email=None,
                    recipient_list=recipients,
                    fail_silently=False,
                )
                self.stdout.write(
                    f"Sent summary for {tenant.slug} to {len(recipients)} recipient(s)."
                )
            else:
                self.stdout.write(f"[no OWNER_SUMMARY_EMAILS set; summary not sent]\n{text}")
