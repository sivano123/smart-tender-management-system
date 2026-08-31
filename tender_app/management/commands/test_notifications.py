from django.core.management.base import BaseCommand
from django.contrib.auth.models import User
from django.conf import settings
from django.core.mail import send_mail
from tender_app.models import Profile, Tender, Payment, Bid
from tender_app.notifications import (
    send_email_async,
    notify_welcome_registration,
    notify_contractors_new_tender,
    notify_new_bid_received,
    notify_tender_selection,
    notify_payment_completed,
    notify_password_reset_otp,
    notify_password_reset_confirm,
    NotificationHistory
)
import time

class Command(BaseCommand):
    help = 'Tests SMTP configuration and triggers test email notifications to verify they work and are logged.'

    def add_arguments(self, parser):
        parser.add_argument(
            '--email',
            type=str,
            help='Recipient email address for test notifications (defaults to settings.DEFAULT_FROM_EMAIL)'
        )
        parser.add_argument(
            '--type',
            type=str,
            default='smtp',
            choices=['smtp', 'welcome', 'tender', 'bid', 'accept', 'payment', 'otp', 'reset_confirm', 'all'],
            help='Type of test: smtp check, specific notifications, or all.'
        )

    def handle(self, *args, **options):
        recipient = options['email'] or getattr(settings, 'DEFAULT_FROM_EMAIL', 'test@example.com')
        test_type = options['type']

        self.stdout.write(self.style.WARNING(f"Initializing Notification System Test"))
        self.stdout.write(f"SMTP Host: {getattr(settings, 'EMAIL_HOST', 'None')}")
        self.stdout.write(f"SMTP Port: {getattr(settings, 'EMAIL_PORT', 'None')}")
        self.stdout.write(f"Sender Email: {getattr(settings, 'DEFAULT_FROM_EMAIL', 'None')}")
        self.stdout.write(f"Target Recipient: {recipient}\n")

        # Create/Get dummy testing user
        username = "test_notif_user"
        user, created = User.objects.get_or_create(username=username, defaults={'email': recipient})
        if created:
            user.set_password("TestPass123!")
            user.save()
            self.stdout.write(self.style.SUCCESS(f"Created temporary testing user '{username}'"))
        else:
            user.email = recipient
            user.save()

        profile, p_created = Profile.objects.get_or_create(
            user=user,
            defaults={
                'role': 'contractor',
                'email': recipient,
                'name': 'Test Contractor Ltd',
                'email_notifications': True,
                'pref_tender_alerts': True,
                'pref_bid_updates': True,
                'pref_payment_updates': True,
                'pref_deadline_reminders': True,
            }
        )
        profile.email = recipient
        profile.email_notifications = True
        profile.pref_tender_alerts = True
        profile.pref_bid_updates = True
        profile.pref_payment_updates = True
        profile.pref_deadline_reminders = True
        profile.save()

        # SMTP Connection Test
        if test_type == 'smtp' or test_type == 'all':
            self.stdout.write("Running basic SMTP mail test...")
            try:
                send_mail(
                    "SmartTender SMTP Test",
                    "This is a basic synchronous test email from SmartTender to verify SMTP configuration.",
                    settings.DEFAULT_FROM_EMAIL,
                    [recipient],
                    fail_silently=False
                )
                self.stdout.write(self.style.SUCCESS("SMTP direct send_mail call completed successfully!"))
            except Exception as e:
                self.stdout.write(self.style.ERROR(f"SMTP direct call failed: {str(e)}"))

        # Welcome Registration Test
        if test_type == 'welcome' or test_type == 'all':
            self.stdout.write("\nTesting Welcome Email Notification...")
            notify_welcome_registration(user)
            self.stdout.write("Welcome notification dispatched. Checking logs...")
            time.sleep(1) # wait for async thread
            self.print_latest_log(user)

        # New Tender Alert Test
        if test_type == 'tender' or test_type == 'all':
            self.stdout.write("\nTesting New Tender Notification...")
            # Create a mock tender
            tender = Tender.objects.create(
                user=user,
                title="Test Tender for Highway Construction",
                description="Mock tender for notification testing.",
                budget=5000000,
                deadline=time.strftime('%Y-%m-%d'),
                location="Mumbai",
                state="Maharashtra",
                status='Active'
            )
            Payment.objects.create(tender=tender, user=user, amount=150, payment_status=Payment.STATUS_SUCCESS)
            notify_contractors_new_tender(tender)
            self.stdout.write("New Tender notification dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)
            # Cleanup mock tender
            tender.delete()

        # New Bid Received Test
        if test_type == 'bid' or test_type == 'all':
            self.stdout.write("\nTesting New Bid Received Notification...")
            tender = Tender.objects.create(
                user=user,
                title="Office Renovation Work",
                description="Mock tender for bid notification testing.",
                budget=150000,
                deadline=time.strftime('%Y-%m-%d'),
                location="Delhi",
                status='Active'
            )
            Payment.objects.create(tender=tender, user=user, amount=150, payment_status=Payment.STATUS_SUCCESS)
            bid = Bid.objects.create(
                tender=tender,
                contractor_profile=profile,
                contractor_name="Test Contractor Ltd",
                amount=140000,
                proposal="Test proposal details"
            )
            notify_new_bid_received(bid)
            self.stdout.write("New Bid notification dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)
            bid.delete()
            tender.delete()

        # Bid Selection Test
        if test_type == 'accept' or test_type == 'all':
            self.stdout.write("\nTesting Bid Acceptance Notification...")
            tender = Tender.objects.create(
                user=user,
                title="Office Renovation Work",
                description="Mock tender for acceptance notification testing.",
                budget=150000,
                deadline=time.strftime('%Y-%m-%d'),
                location="Delhi",
                status='Active'
            )
            Payment.objects.create(tender=tender, user=user, amount=150, payment_status=Payment.STATUS_SUCCESS)
            notify_tender_selection(tender, profile)
            self.stdout.write("Bid acceptance notifications dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)
            tender.delete()

        # Payment Completed Test
        if test_type == 'payment' or test_type == 'all':
            self.stdout.write("\nTesting Payment Completed Notification...")
            tender = Tender.objects.create(
                user=user,
                title="Smart Campus System",
                description="Mock tender for payment notification testing.",
                budget=900000,
                deadline=time.strftime('%Y-%m-%d'),
                location="Pune",
                status='Active'
            )
            Payment.objects.create(
                tender=tender,
                user=user,
                amount=150,
                payment_status=Payment.STATUS_SUCCESS,
                razorpay_payment_id="test_payment",
            )
            notify_payment_completed(tender)
            self.stdout.write("Payment completed notification dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)
            tender.delete()

        # Password Reset OTP Test
        if test_type == 'otp' or test_type == 'all':
            self.stdout.write("\nTesting Password Reset OTP Notification...")
            notify_password_reset_otp(user, "987654", recipient)
            self.stdout.write("Password Reset OTP notification dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)

        # Password Reset Confirmation Test
        if test_type == 'reset_confirm' or test_type == 'all':
            self.stdout.write("\nTesting Password Reset Confirmation Notification...")
            notify_password_reset_confirm(user, recipient)
            self.stdout.write("Password Reset Confirmation notification dispatched. Checking logs...")
            time.sleep(1)
            self.print_latest_log(user)

        self.stdout.write(self.style.SUCCESS(f"\nNotification System Test Completed."))

    def print_latest_log(self, user):
        latest = NotificationHistory.objects.filter(user=user).order_by('-id').first()
        if latest:
            self.stdout.write(f"  --> Log ID: {latest.id}")
            self.stdout.write(f"  --> Type: {latest.notification_type}")
            self.stdout.write(f"  --> Subject: {latest.subject}")
            self.stdout.write(f"  --> Recipient: {latest.recipient}")
            self.stdout.write(f"  --> Status: {latest.delivery_status}")
            if latest.error_message:
                self.stdout.write(self.style.ERROR(f"  --> Error: {latest.error_message}"))
        else:
            self.stdout.write(self.style.WARNING("  --> No log entry found in NotificationHistory database!"))
