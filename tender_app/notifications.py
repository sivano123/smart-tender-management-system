import threading
import logging
from datetime import date
from django.core.mail import EmailMultiAlternatives
from django.template.loader import render_to_string
from django.utils.html import strip_tags
from django.conf import settings
from django.contrib.auth.models import User
from .models import Tender, Payment, Bid, Profile, NotificationHistory

logger = logging.getLogger('tender_app')

def get_site_url():
    return getattr(settings, 'SITE_URL', 'http://127.0.0.1:8000')

def send_email_async(subject, recipient_email, template_name, context, user=None, notification_type=None):
    """
    Sends an email asynchronously in a background thread and records it in NotificationHistory.
    """
    context['login_url'] = f"{get_site_url()}/login"
    
    def _send():
        try:
            html_content = render_to_string(template_name, context)
            text_content = strip_tags(html_content)
            from_email = getattr(settings, 'DEFAULT_FROM_EMAIL', 'no-reply@smarttender.com')
            
            msg = EmailMultiAlternatives(subject, text_content, from_email, [recipient_email])
            msg.attach_alternative(html_content, "text/html")
            msg.send(fail_silently=False)
            
            # Log successful delivery
            if user:
                NotificationHistory.objects.create(
                    user=user,
                    notification_type=notification_type or 'General',
                    subject=subject,
                    recipient=recipient_email,
                    delivery_status='Sent'
                )
            logger.info(f"Asynchronously sent '{subject}' email to {recipient_email}")
        except Exception as e:
            logger.exception(f"Failed to send email '{subject}' to {recipient_email}")
            # Log failed delivery
            if user:
                NotificationHistory.objects.create(
                    user=user,
                    notification_type=notification_type or 'General',
                    subject=subject,
                    recipient=recipient_email,
                    delivery_status='Failed',
                    error_message=str(e)
                )

    thread = threading.Thread(target=_send)
    thread.daemon = True
    thread.start()

def contractor_matches_tender(profile, tender):
    """
    Checks if a contractor profile matches the tender filters: State, Category, Industry, and Tender Type.
    """
    # 1. Match State
    if tender.state:
        # Check if tender state matches contractor's address or skills
        state_match = (
            tender.state.lower() in (profile.address or '').lower() or
            tender.state.lower() in (profile.skills or '').lower()
        )
        if not state_match:
            return False
            
    # 2. Match Tender Category
    if tender.category and tender.category != 'Others':
        # Check if tender category matches contractor's skills or address
        category_match = (
            tender.category.lower() in (profile.skills or '').lower() or
            tender.category.lower() in (profile.address or '').lower()
        )
        if not category_match:
            return False
            
    # 3. Match Industry
    if tender.industry and profile.industry:
        if tender.industry.lower() != profile.industry.lower():
            return False
            
    # 4. Match Tender Type
    if tender.tender_type and profile.tender_type:
        if tender.tender_type.lower() != profile.tender_type.lower():
            return False
            
    return True

def notify_contractors_new_tender(tender):
    """
    Automatically notify relevant contractors about a new tender matching their preferences.
    """
    # Find all contractors who have email notifications and tender alerts enabled
    contractors = Profile.objects.filter(
        role='contractor',
        email_notifications=True,
        pref_tender_alerts=True
    ).select_related('user')
    
    for contractor in contractors:
        if not contractor.email:
            continue
            
        if contractor_matches_tender(contractor, tender):
            context = {
                'user_name': contractor.name or contractor.full_name or contractor.user.username,
                'tender_title': tender.title,
                'budget': tender.budget,
                'location': tender.location or tender.state or 'Not Specified',
                'deadline': tender.deadline,
            }
            subject = f"New Tender Alert: {tender.title}"
            send_email_async(
                subject=subject,
                recipient_email=contractor.email,
                template_name='emails/tender_created.html',
                context=context,
                user=contractor.user,
                notification_type='Tender Alert'
            )

def notify_new_bid_received(bid):
    """
    Notify the organization user when a new bid is received on their tender.
    """
    tender = bid.tender
    org_user = tender.user
    if not org_user:
        return
        
    try:
        org_profile = org_user.profile
    except Profile.DoesNotExist:
        return
        
    # Check preferences
    if not org_profile.email_notifications or not org_profile.pref_bid_updates:
        return
        
    if not org_profile.email:
        return
        
    context = {
        'org_name': org_profile.org_name or org_profile.full_name or org_user.username,
        'tender_title': tender.title,
        'contractor_name': bid.contractor_name,
        'amount': bid.amount,
        'proposal': bid.proposal,
    }
    subject = f"New Bid Received on Tender: {tender.title}"
    send_email_async(
        subject=subject,
        recipient_email=org_profile.email,
        template_name='emails/new_bid.html',
        context=context,
        user=org_user,
        notification_type='Bid Update'
    )

def notify_tender_selection(tender, winner_profile):
    """
    Notify the winning contractor and reject the other bidders.
    """
    # 1. Notify the winner
    if winner_profile.email:
        try:
            winner_user = winner_profile.user
            if winner_profile.email_notifications and winner_profile.pref_bid_updates:
                context = {
                    'contractor_name': winner_profile.name or winner_profile.full_name or winner_user.username,
                    'tender_title': tender.title,
                    'org_name': tender.user.profile.org_name if hasattr(tender.user, 'profile') and tender.user.profile.org_name else tender.user.username,
                }
                subject = f"Congratulations! Your Bid was Accepted: {tender.title}"
                send_email_async(
                    subject=subject,
                    recipient_email=winner_profile.email,
                    template_name='emails/bid_accepted.html',
                    context=context,
                    user=winner_user,
                    notification_type='Bid Update'
                )
        except Exception:
            logger.exception("Failed to queue winner selection notification.")

    # 2. Notify other bidders
    other_bids = Bid.objects.filter(tender=tender).exclude(contractor_profile=winner_profile).select_related('contractor_profile', 'contractor_profile__user')
    sent_emails = set()
    for bid in other_bids:
        cp = bid.contractor_profile
        if cp and cp.email and cp.email not in sent_emails:
            sent_emails.add(cp.email)
            if cp.email_notifications and cp.pref_bid_updates:
                context = {
                    'contractor_name': cp.name or cp.full_name or cp.user.username,
                    'tender_title': tender.title,
                    'org_name': tender.user.profile.org_name if hasattr(tender.user, 'profile') and tender.user.profile.org_name else tender.user.username,
                }
                subject = f"Tender Bidding Update: {tender.title}"
                send_email_async(
                    subject=subject,
                    recipient_email=cp.email,
                    template_name='emails/bid_rejected.html',
                    context=context,
                    user=cp.user,
                    notification_type='Bid Update'
                )

def notify_payment_completed(tender):
    """
    Notify the user of a successful tender activation payment.
    """
    user = tender.user
    if not user:
        return
        
    try:
        profile = user.profile
    except Profile.DoesNotExist:
        return
        
    # Check preferences
    if not profile.email_notifications or not profile.pref_payment_updates:
        return
        
    recipient_email = profile.email or user.email
    if not recipient_email:
        return

    payment = tender.payments.filter(payment_status=Payment.STATUS_SUCCESS).order_by('-payment_date', '-created_at', '-id').first()
        
    context = {
        'user_name': profile.full_name or user.username,
        'tender_title': tender.title,
        'payment_id': payment.razorpay_payment_id if payment and payment.razorpay_payment_id else 'N/A',
        'date': payment.payment_date.strftime('%Y-%m-%d %H:%M:%S') if payment and payment.payment_date else 'Just now',
    }
    subject = f"Payment Successful: {tender.title}"
    send_email_async(
        subject=subject,
        recipient_email=recipient_email,
        template_name='emails/payment_completed.html',
        context=context,
        user=user,
        notification_type='Payment Update'
    )

def notify_welcome_registration(user):
    """
    Notify a user when they successfully register a new account.
    """
    try:
        profile = user.profile
    except Profile.DoesNotExist:
        return
        
    if not profile.email_notifications:
        return
        
    recipient_email = profile.email
    if not recipient_email:
        return
        
    context = {
        'user_name': profile.full_name or profile.name or user.username,
        'role': profile.role,
    }
    subject = "Welcome to SmartTender!"
    send_email_async(
        subject=subject,
        recipient_email=recipient_email,
        template_name='emails/welcome_email.html',
        context=context,
        user=user,
        notification_type='General'
    )

def notify_password_reset_otp(user, otp_code, email):
    """
    Send verification OTP code for password reset.
    """
    try:
        profile = user.profile
        user_name = profile.full_name or profile.name or user.username
    except Exception:
        user_name = user.username
        
    context = {
        'user_name': user_name,
        'otp_code': otp_code,
    }
    subject = "SmartTender Password Reset Verification Code"
    send_email_async(
        subject=subject,
        recipient_email=email,
        template_name='emails/password_reset_otp.html',
        context=context,
        user=user,
        notification_type='General'
    )

def notify_password_reset_confirm(user, email):
    """
    Confirm password reset was successful.
    """
    try:
        profile = user.profile
        user_name = profile.full_name or profile.name or user.username
    except Exception:
        user_name = user.username
        
    context = {
        'user_name': user_name,
    }
    subject = "SmartTender Password Reset Confirmation"
    send_email_async(
        subject=subject,
        recipient_email=email,
        template_name='emails/password_reset_confirm.html',
        context=context,
        user=user,
        notification_type='General'
    )

def send_deadline_reminders():
    """
    Sends automated reminders to tender creators and bidding contractors.
    Reminders sent 7 days, 3 days, or 1 day before deadline.
    """
    today = date.today()
    
    # Check 7 days reminders
    tenders_7d = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS, status='Active', reminder_7days_sent=False).distinct()
    for tender in tenders_7d:
        delta = tender.deadline - today
        if delta.days == 7:
            _send_single_deadline_reminder(tender, "7 days", '7days')
            
    # Check 3 days reminders
    tenders_3d = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS, status='Active', reminder_3days_sent=False).distinct()
    for tender in tenders_3d:
        delta = tender.deadline - today
        if delta.days == 3:
            _send_single_deadline_reminder(tender, "3 days", '3days')
            
    # Check 24 hours reminders
    tenders_24h = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS, status='Active', reminder_24h_sent=False).distinct()
    for tender in tenders_24h:
        delta = tender.deadline - today
        if delta.days == 1:
            _send_single_deadline_reminder(tender, "24 hours", '24h')

def _send_single_deadline_reminder(tender, time_frame, flag_name):
    """
    Sends email to organization and all bidding contractors for a tender.
    """
    # 1. Notify the organization (Tender owner)
    org_user = tender.user
    if org_user:
        try:
            profile = org_user.profile
            if profile.email_notifications and profile.pref_deadline_reminders and profile.email:
                context = {
                    'user_name': profile.full_name or org_user.username,
                    'tender_title': tender.title,
                    'time_frame': time_frame,
                    'deadline': tender.deadline,
                }
                subject = f"Deadline Reminder: {tender.title} ({time_frame} remaining)"
                send_email_async(
                    subject=subject,
                    recipient_email=profile.email,
                    template_name='emails/deadline_reminder.html',
                    context=context,
                    user=org_user,
                    notification_type='Deadline Reminder'
                )
        except Profile.DoesNotExist:
            pass
            
    # 2. Notify contractors who submitted bids
    bids = Bid.objects.filter(tender=tender).select_related('contractor_profile', 'contractor_profile__user')
    for bid in bids:
        cp = bid.contractor_profile
        if cp and cp.email and cp.email_notifications and cp.pref_deadline_reminders:
            context = {
                'user_name': cp.name or cp.full_name or cp.user.username,
                'tender_title': tender.title,
                'time_frame': time_frame,
                'deadline': tender.deadline,
            }
            subject = f"Deadline Reminder: {tender.title} ({time_frame} remaining)"
            send_email_async(
                subject=subject,
                recipient_email=cp.email,
                template_name='emails/deadline_reminder.html',
                context=context,
                user=cp.user,
                notification_type='Deadline Reminder'
            )
            
    # Update flags
    if flag_name == '7days':
        tender.reminder_7days_sent = True
    elif flag_name == '3days':
        tender.reminder_3days_sent = True
    elif flag_name == '24h':
        tender.reminder_24h_sent = True
    tender.save()
