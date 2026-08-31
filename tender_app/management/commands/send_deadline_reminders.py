from django.core.management.base import BaseCommand
from tender_app.notifications import send_deadline_reminders

class Command(BaseCommand):
    help = 'Sends automated tender deadline reminders (7 days, 3 days, 24 hours before deadline)'

    def handle(self, *args, **kwargs):
        self.stdout.write('Starting deadline reminder checks...')
        try:
            send_deadline_reminders()
            self.stdout.write(self.style.SUCCESS('Successfully processed deadline reminders.'))
        except Exception as e:
            self.stderr.write(self.style.ERROR(f'Failed to process deadline reminders: {str(e)}'))
