from django.shortcuts import render, get_object_or_404, redirect
from django.contrib import messages
from django.contrib.auth.models import User
from .models import Tender, Payment, Winner, ChatMessage, Profile, PasswordResetOTP, BidDocument

import secrets
import string
import logging
import ssl
import tempfile
from .notifications import (
    notify_welcome_registration,
    notify_contractors_new_tender,
    notify_new_bid_received,
    notify_tender_selection,
    notify_payment_completed,
    notify_password_reset_otp,
    notify_password_reset_confirm,
    NotificationHistory
)
import os
import requests
from requests.adapters import HTTPAdapter
from urllib3 import PoolManager
from datetime import timedelta
from django.utils.dateparse import parse_date
from django.utils import timezone
from django.core.mail import send_mail
from django.conf import settings
from django.http import JsonResponse
from django.views.decorators.http import require_POST
from twilio.rest import Client as TwilioClient
import re

logger = logging.getLogger('tender_app')

from datetime import date

STATE_TENDER_CARDS = [
    {'name': 'Kerala', 'icon': 'K', 'count': '42', 'tone': '#00d2ff'},
    {'name': 'Maharashtra', 'icon': 'M', 'count': '65', 'tone': '#8b5cf6'},
    {'name': 'Tamil Nadu', 'icon': 'T', 'count': '38', 'tone': '#f59e0b'},
    {'name': 'Karnataka', 'icon': 'KA', 'count': '51', 'tone': '#22c55e'},
    {'name': 'Delhi', 'icon': 'D', 'count': '29', 'tone': '#ef4444'},
    {'name': 'Gujarat', 'icon': 'G', 'count': '33', 'tone': '#14b8a6'},
    {'name': 'Rajasthan', 'icon': 'R', 'count': '27', 'tone': '#ec4899'},
    {'name': 'West Bengal', 'icon': 'WB', 'count': '24', 'tone': '#3b82f6'},
]

KEYWORD_TENDER_CARDS = [
    {'title': 'Road construction', 'category': 'Infrastructure', 'icon': 'RC'},
    {'title': 'Medical equipment', 'category': 'Healthcare', 'icon': 'ME'},
    {'title': 'Software procurement', 'category': 'Technology', 'icon': 'SP'},
    {'title': 'School furniture', 'category': 'Education', 'icon': 'SF'},
    {'title': 'Solar panels', 'category': 'Energy', 'icon': 'SO'},
    {'title': 'CCTV cameras', 'category': 'Security', 'icon': 'CC'},
    {'title': 'Water supply', 'category': 'Utilities', 'icon': 'WS'},
    {'title': 'Building materials', 'category': 'Construction', 'icon': 'BM'},
]

def home(request):
    check_expired_tenders()
    tenders = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS).distinct().order_by('-id')[:6]
    total_tenders = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS).distinct().count()
    total_contractors = Profile.objects.filter(role='contractor').count()
    total_orgs = Profile.objects.filter(role='organization').count()
    completed_projects = Winner.objects.filter(project_status='Completed').count()
    
    context = {
        'tenders': tenders,
        'stats': {
            'tenders': total_tenders,
            'contractors': total_contractors,
            'organizations': total_orgs,
            'completed': completed_projects,
        },
        'today': date.today(),
        'state_cards': STATE_TENDER_CARDS,
        'keyword_cards': KEYWORD_TENDER_CARDS,
    }
    return render(request, 'index.html', context)

from django.db import transaction
from django.db.models import Count, Prefetch, Q, Sum

def tenders(request):
    check_expired_tenders()
    tenders = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS).distinct().annotate(bid_count=Count('bid'))
    
    search_q = request.GET.get('search', '')
    budget_range = request.GET.get('budget', '')
    status_filter = request.GET.get('status', '')
    state_filter = request.GET.get('state', '')
    category_filter = request.GET.get('category', '')
    sort_by = request.GET.get('sort', 'latest')
    quick_filter = request.GET.get('quick', '')

    today = date.today()

    # Apply Quick Filters first
    if quick_filter == 'active':
        tenders = tenders.filter(status='Active', deadline__gte=today)
        status_filter = 'active'
    elif quick_filter == 'closing_soon':
        tenders = tenders.filter(status='Active', deadline__gte=today, deadline__lte=today + timedelta(days=7))
        status_filter = 'active'
    elif quick_filter == 'high_budget':
        tenders = tenders.filter(budget__gt=200000)
        budget_range = 'high'
    elif quick_filter == 'recent':
        tenders = tenders.filter(published_at__gte=timezone.now() - timedelta(days=3))
    elif quick_filter == 'my_state':
        user_state = 'Kerala'
        if request.user.is_authenticated and hasattr(request.user, 'profile'):
            profile = request.user.profile
            addr_text = (getattr(profile, 'address', '') or '') + ' ' + (getattr(profile, 'skills', '') or '')
            for st in ['Kerala', 'Maharashtra', 'Tamil Nadu', 'Karnataka', 'Delhi', 'Gujarat', 'Rajasthan', 'West Bengal']:
                if st.lower() in addr_text.lower():
                    user_state = st
                    break
        tenders = tenders.filter(Q(location__icontains=user_state) | Q(state__icontains=user_state))
        state_filter = user_state

    # Apply standard filters
    if search_q:
        tenders = tenders.filter(title__icontains=search_q)
    if state_filter and quick_filter != 'my_state':
        tenders = tenders.filter(Q(location__icontains=state_filter) | Q(state__icontains=state_filter))
    if category_filter:
        tenders = tenders.filter(category=category_filter)
    
    if budget_range and quick_filter != 'high_budget':
        if budget_range == 'low':
            tenders = tenders.filter(budget__lt=50000)
        elif budget_range == 'mid':
            tenders = tenders.filter(budget__gte=50000, budget__lte=200000)
        elif budget_range == 'high':
            tenders = tenders.filter(budget__gt=200000)
            
    # Standard Status filtering
    if status_filter and quick_filter not in ['active', 'closing_soon']:
        if status_filter == 'active':
            tenders = tenders.filter(status='Active', deadline__gte=today)
        elif status_filter == 'expired':
            tenders = tenders.filter(Q(deadline__lt=today) | Q(status='Closed'))

    # Sorting
    if sort_by == 'deadline':
        tenders = tenders.order_by('deadline')
    elif sort_by == 'budget_desc':
        tenders = tenders.order_by('-budget')
    elif sort_by == 'budget_asc':
        tenders = tenders.order_by('budget')
    elif sort_by == 'popular':
        tenders = tenders.order_by('-bid_count')
    else:
        tenders = tenders.order_by('-id')

    context = {
        'tenders': tenders,
        'search_q': search_q,
        'budget_range': budget_range,
        'status_filter': status_filter,
        'state_filter': state_filter,
        'category_filter': category_filter,
        'sort_by': sort_by,
        'quick_filter': quick_filter,
        'today': today,
        'state_cards': STATE_TENDER_CARDS,
        'keyword_cards': KEYWORD_TENDER_CARDS,
    }
    return render(request, 'tenders.html', context)

def results(request):
    check_expired_tenders()
    tenders = Tender.objects.filter(
        payments__payment_status=Payment.STATUS_SUCCESS,
        winner_detail__isnull=False
    ).select_related('winner_detail', 'winner_detail__contractor_profile', 'winner_detail__contractor_profile__user', 'user').distinct().annotate(bid_count=Count('bid')).order_by('-id')
    search_q = request.GET.get('search', '')
    state_filter = request.GET.get('state', '')

    if search_q:
        tenders = tenders.filter(title__icontains=search_q)
    if state_filter:
        tenders = tenders.filter(Q(location__icontains=state_filter) | Q(state__icontains=state_filter))

    result_tenders = list(tenders)
    for tender in result_tenders:
        tender.winning_bid = Bid.objects.filter(tender=tender, contractor_profile=_get_tender_winner_profile(tender)).order_by('amount').first()

    context = {
        'tenders': result_tenders,
        'search_q': search_q,
        'state_filter': state_filter,
        'state_cards': STATE_TENDER_CARDS,
        'total_results': len(result_tenders),
    }
    return render(request, 'results.html', context)

def about(request):
    return render(request, 'about.html')

from django.contrib.auth import authenticate, login as auth_login, logout as auth_logout

def login(request):
    if request.user.is_authenticated:
        if request.user.is_superuser:
            return redirect('/custom-admin')
        if hasattr(request.user, 'profile'):
            if request.user.profile.role == 'user':
                return redirect('/user-dashboard/')
            elif request.user.profile.role == 'contractor':
                return redirect('/contractor-dashboard/')
            elif request.user.profile.role == 'organization':
                return redirect('/org-dashboard/')
        return redirect('/')

    if request.method == 'POST':
        u = request.POST.get('username')
        p = request.POST.get('password')
        user = authenticate(request, username=u, password=p)
        if user is not None:
            auth_login(request, user)
            if user.is_superuser:
                return redirect('/custom-admin')
            if hasattr(user, 'profile'):
                if user.profile.role == 'user':
                    return redirect('/user-dashboard/')
                elif user.profile.role == 'contractor':
                    return redirect('/contractor-dashboard/')
                elif user.profile.role == 'organization':
                    return redirect('/org-dashboard/')
            return redirect('/')
        else:
            messages.error(request, "Invalid credentials")
            return redirect('/login')
    return render(request, 'login.html')

def logout_view(request):
    auth_logout(request)
    messages.success(request, "You have been logged out successfully.")
    return redirect('/login')
    from django.contrib.auth.models import User
from .models import Profile
from django.shortcuts import render, redirect


def register_view(request):
    if request.method == 'POST':
        username = request.POST['username']
        password = request.POST['password']
        role = request.POST['role']

        # ✅ CHECK username exists
        if User.objects.filter(username=username).exists():
            messages.error(request, "Username already exists!")
            return redirect('/register')

        # ✅ CREATE USER
        user = User.objects.create_user(username=username, password=password)

        # ✅ CREATE PROFILE
        profile = Profile(user=user, role=role)

        # COMMON
        profile.email = request.POST.get('email')

        if role == 'user':
            profile.full_name = request.POST.get('full_name')
            profile.phone = request.POST.get('phone')

        elif role == 'contractor':
            profile.name = request.POST.get('name')
            profile.experience = request.POST.get('experience')
            profile.skills = request.POST.get('skills')
            profile.phone = request.POST.get('phone')

        elif role == 'organization':
            profile.org_name = request.POST.get('org_name')
            profile.address = request.POST.get('address')

        profile.save()
        notify_welcome_registration(user)

        messages.success(request, "Registration successful!")

        return redirect('/login')

    return render(request, 'register.html')

from django.contrib.auth.decorators import login_required
from .models import Bid

@login_required
def custom_admin_dashboard(request):
    if not request.user.is_superuser:
        return redirect('/')

    if request.method == 'POST':
        action = request.POST.get('action')
        if action == 'add_user':
            username = request.POST.get('username')
            password = request.POST.get('password')
            email = request.POST.get('email')
            role = request.POST.get('role')
            if not User.objects.filter(username=username).exists():
                user = User.objects.create_user(username=username, password=password, email=email)
                Profile.objects.create(user=user, role=role, email=email)
                messages.success(request, f"{role.capitalize()} added successfully!")
            else:
                messages.error(request, "Username already exists")
            return redirect('custom_admin_dashboard')
        elif action == 'delete_user':
            user_id = request.POST.get('user_id')
            if str(request.user.id) == str(user_id):
                messages.error(request, "You cannot delete your own admin account.")
            else:
                User.objects.filter(id=user_id).delete()
                messages.success(request, "User deleted successfully!")
            return redirect('custom_admin_dashboard')
        elif action == 'update_user':
            user_id = request.POST.get('user_id')
            user = get_object_or_404(User, id=user_id)
            profile = getattr(user, 'profile', None)
            user.username = request.POST.get('username', user.username).strip() or user.username
            user.email = request.POST.get('email', user.email).strip()
            user.is_active = request.POST.get('is_active') == 'on'
            user.save()
            if profile:
                profile.email = user.email
                profile.role = request.POST.get('role', profile.role)
                profile.phone = request.POST.get('phone', profile.phone)
                profile.save()
            messages.success(request, "User profile updated successfully.")
            return redirect('custom_admin_dashboard')
        elif action == 'toggle_user_status':
            user_id = request.POST.get('user_id')
            if str(request.user.id) == str(user_id):
                messages.error(request, "You cannot suspend your own admin account.")
            else:
                user = get_object_or_404(User, id=user_id)
                user.is_active = not user.is_active
                user.save()
                messages.success(request, f"{user.username} is now {'active' if user.is_active else 'suspended'}.")
            return redirect('custom_admin_dashboard')
        elif action == 'reset_user_password':
            user = get_object_or_404(User, id=request.POST.get('user_id'))
            new_password = request.POST.get('new_password')
            if new_password:
                user.set_password(new_password)
                user.save()
                messages.success(request, f"Password reset for {user.username}.")
            else:
                messages.error(request, "Please provide a new password.")
            return redirect('custom_admin_dashboard')
        elif action == 'send_user_email':
            user = get_object_or_404(User, id=request.POST.get('user_id'))
            subject = request.POST.get('subject', '').strip()
            body = request.POST.get('body', '').strip()
            recipient = user.email or getattr(getattr(user, 'profile', None), 'email', '')
            if subject and body and recipient:
                try:
                    send_mail(subject, body, settings.DEFAULT_FROM_EMAIL, [recipient], fail_silently=False)
                    messages.success(request, f"Email sent to {user.username}.")
                except Exception as exc:
                    messages.error(request, f"Email failed: {exc}")
            else:
                messages.error(request, "Email subject, message, and recipient are required.")
            return redirect('custom_admin_dashboard')
        elif action == 'update_tender':
            tender = get_object_or_404(Tender, id=request.POST.get('tender_id'))
            tender.title = request.POST.get('title', tender.title)
            tender.budget = request.POST.get('budget', tender.budget) or tender.budget
            tender.deadline = request.POST.get('deadline', tender.deadline) or tender.deadline
            tender.status = request.POST.get('status', tender.status)
            tender.category = request.POST.get('category', tender.category)
            tender.location = request.POST.get('location', tender.location)
            tender.save()
            messages.success(request, "Tender updated successfully.")
            return redirect('custom_admin_dashboard')
        elif action == 'delete_tender_admin':
            Tender.objects.filter(id=request.POST.get('tender_id')).delete()
            messages.success(request, "Tender deleted successfully.")
            return redirect('custom_admin_dashboard')
        elif action == 'set_tender_status':
            tender = get_object_or_404(Tender, id=request.POST.get('tender_id'))
            tender.status = request.POST.get('status', tender.status)
            tender.save()
            messages.success(request, f"Tender marked as {tender.status}.")
            return redirect('custom_admin_dashboard')
        elif action == 'extend_deadline':
            tender = get_object_or_404(Tender, id=request.POST.get('tender_id'))
            new_deadline = request.POST.get('deadline')
            if new_deadline:
                tender.deadline = new_deadline
                tender.status = 'Active'
                tender.save()
                messages.success(request, "Tender deadline extended.")
            else:
                messages.error(request, "Please provide a deadline.")
            return redirect('custom_admin_dashboard')
        elif action == 'mark_featured':
            messages.info(request, "Featured tender tracking is not configured in the current database schema.")
            return redirect('custom_admin_dashboard')

    total_tenders = Tender.objects.count()
    total_bids = Bid.objects.count()
    total_users = User.objects.count()
    total_contractors = Profile.objects.filter(role='contractor').count()
    total_orgs = Profile.objects.filter(role='organization').count()
    active_tenders = Tender.objects.filter(status='Active').count()
    expired_tenders = Tender.objects.filter(deadline__lt=date.today()).count()
    pending_payments = Payment.objects.filter(payment_status=Payment.STATUS_PENDING).count()
    completed_payments = Payment.objects.filter(payment_status=Payment.STATUS_SUCCESS).count()
    failed_payments = Payment.objects.filter(payment_status=Payment.STATUS_FAILED).count()
    revenue_generated = completed_payments * 150
    active_users = User.objects.filter(is_active=True).count()
    suspended_users = User.objects.filter(is_active=False).count()

    profiles = Profile.objects.select_related('user').all().order_by('-user__date_joined')
    all_tenders = Tender.objects.select_related('user', 'winner_detail', 'winner_detail__contractor_profile').prefetch_related('payments').all().order_by('-id')
    bids = Bid.objects.select_related('tender', 'contractor_profile', 'contractor_profile__user').all().order_by('-id')[:50]
    notifications = NotificationHistory.objects.select_related('user').all().order_by('-sent_date')[:50]
    payment_logs = Payment.objects.select_related('tender', 'user').filter(
        Q(payment_status=Payment.STATUS_SUCCESS) | Q(razorpay_order_id__isnull=False)
    ).order_by('-payment_date', '-id')[:50]

    tender_growth = list(
        Tender.objects.extra(select={'day': "date(published_at)"}).values('day').annotate(count=Count('id')).order_by('day')[:12]
    )
    bid_activity = list(
        Bid.objects.values('tender__title').annotate(count=Count('id')).order_by('-count')[:8]
    )
    user_registration = list(
        User.objects.extra(select={'day': "date(date_joined)"}).values('day').annotate(count=Count('id')).order_by('day')[:12]
    )
    revenue_trends = list(
        Payment.objects.filter(payment_status=Payment.STATUS_SUCCESS).extra(select={'day': "date(payment_date)"}).values('day').annotate(count=Count('id')).order_by('day')[:12]
    )

    storage_bytes = 0
    media_root = getattr(settings, 'MEDIA_ROOT', '')
    if media_root and os.path.exists(media_root):
        for root, _, files in os.walk(media_root):
            for filename in files:
                try:
                    storage_bytes += os.path.getsize(os.path.join(root, filename))
                except OSError:
                    pass
    storage_mb = round(storage_bytes / (1024 * 1024), 2)

    activity_logs = []
    for profile in profiles[:8]:
        activity_logs.append({
            'type': 'User',
            'title': f"{profile.user.username} registered as {profile.role}",
            'date': profile.user.date_joined,
            'status': 'Active' if profile.user.is_active else 'Suspended',
        })
    for tender in all_tenders[:8]:
        activity_logs.append({
            'type': 'Tender',
            'title': f"{tender.title} is {tender.status}",
            'date': tender.updated_at or tender.published_at,
            'status': tender.status,
        })
    for payment in payment_logs[:8]:
        activity_logs.append({
            'type': 'Payment',
            'title': f"Payment {'completed' if payment.payment_status == Payment.STATUS_SUCCESS else 'pending'} for {payment.tender.title}",
            'date': payment.payment_date or payment.tender.published_at,
            'status': 'Completed' if payment.payment_status == Payment.STATUS_SUCCESS else 'Pending',
        })
    activity_logs.sort(key=lambda item: item['date'] or timezone.now(), reverse=True)

    context = {
        'total_tenders': total_tenders,
        'total_bids': total_bids,
        'total_users': total_users,
        'total_contractors': total_contractors,
        'total_orgs': total_orgs,
        'active_tenders': active_tenders,
        'expired_tenders': expired_tenders,
        'revenue_generated': revenue_generated,
        'pending_payments': pending_payments,
        'completed_payments': completed_payments,
        'failed_payments': failed_payments,
        'active_users': active_users,
        'suspended_users': suspended_users,
        'profiles': profiles,
        'all_tenders': all_tenders,
        'bids': bids,
        'notifications': notifications,
        'payment_logs': payment_logs,
        'activity_logs': activity_logs[:20],
        'storage_mb': storage_mb,
        'chart_data': {
            'tender_labels': [item['day'] or 'Unknown' for item in tender_growth],
            'tender_counts': [item['count'] for item in tender_growth],
            'bid_labels': [item['tender__title'][:24] if item['tender__title'] else 'Tender' for item in bid_activity],
            'bid_counts': [item['count'] for item in bid_activity],
            'user_labels': [item['day'] or 'Unknown' for item in user_registration],
            'user_counts': [item['count'] for item in user_registration],
            'revenue_labels': [item['day'] or 'Unknown' for item in revenue_trends],
            'revenue_counts': [item['count'] * 150 for item in revenue_trends],
        },
        'today': date.today(),
    }
    return render(request, 'custom_admin.html', context)

import razorpay
import certifi
from django.conf import settings
from django.views.decorators.csrf import csrf_exempt


def _razorpay_cert_path():
    cert_path = certifi.where()
    if os.name != 'nt' or not hasattr(ssl, 'enum_certificates'):
        return cert_path

    windows_cert_path = os.path.join(tempfile.gettempdir(), 'smart_tender_windows_ca_bundle.pem')
    try:
        certifi_mtime = os.path.getmtime(cert_path)
        if os.path.exists(windows_cert_path) and os.path.getmtime(windows_cert_path) >= certifi_mtime:
            return windows_cert_path

        with open(windows_cert_path, 'w', encoding='ascii') as bundle:
            with open(cert_path, 'r', encoding='ascii') as certifi_bundle:
                certifi_contents = certifi_bundle.read()
                bundle.write(certifi_contents)
                if not certifi_contents.endswith('\n'):
                    bundle.write('\n')

            for store_name in ('ROOT', 'CA'):
                for cert, encoding, _trust in ssl.enum_certificates(store_name):
                    if encoding == 'x509_asn':
                        bundle.write(ssl.DER_cert_to_PEM_cert(cert))

        return windows_cert_path
    except Exception:
        logger.exception('Could not build Windows CA bundle for Razorpay.')
        return cert_path


class _RazorpayTLSAdapter(HTTPAdapter):
    def __init__(self, ca_bundle_path, *args, **kwargs):
        self.ca_bundle_path = ca_bundle_path
        super().__init__(*args, **kwargs)

    def init_poolmanager(self, connections, maxsize, block=False, **pool_kwargs):
        context = ssl.create_default_context(cafile=self.ca_bundle_path)
        if hasattr(ssl, 'VERIFY_X509_STRICT'):
            context.verify_flags &= ~ssl.VERIFY_X509_STRICT
        pool_kwargs['ssl_context'] = context
        self.poolmanager = PoolManager(
            num_pools=connections,
            maxsize=maxsize,
            block=block,
            **pool_kwargs
        )


def _external_api_session():
    ca_bundle_path = _razorpay_cert_path()
    session = requests.Session()
    session.mount('https://', _RazorpayTLSAdapter(ca_bundle_path))
    return session


# Initialize Razorpay client from settings (use environment variables)
RAZORPAY_KEY = getattr(settings, 'RAZORPAY_KEY', '')
RAZORPAY_SECRET = getattr(settings, 'RAZORPAY_SECRET', '')
if not RAZORPAY_KEY or not RAZORPAY_SECRET:
    logger.warning('Razorpay key/secret not set in settings; payment calls may fail.')
razorpay_client = razorpay.Client(session=_external_api_session(), auth=(RAZORPAY_KEY, RAZORPAY_SECRET))
razorpay_client.cert_path = True

PENDING_TENDER_STATUSES = ['Pending Payment', 'Draft']


def _payment_redirect_for_user(user):
    if hasattr(user, 'profile') and user.profile.role == 'organization':
        return redirect('/org-dashboard/')
    return redirect('/user-dashboard/')


def _successful_payment_filter():
    return Q(payments__payment_status=Payment.STATUS_SUCCESS)


def _get_or_create_payment(tender, user, amount=150):
    payment = tender.payments.order_by('-created_at', '-id').first()
    if payment:
        return payment, False
    return Payment.objects.create(
        tender=tender,
        user=user,
        amount=amount,
        payment_status=Payment.STATUS_PENDING,
    ), True


def _attach_tender_document(tender, uploaded_document):
    if not uploaded_document:
        return True
    if not uploaded_document.name.lower().endswith('.pdf'):
        return False

    tender.document = uploaded_document
    tender.save(update_fields=['document', 'updated_at'])
    return True


def _set_winner_from_bid(bid):
    winner, _ = Winner.objects.update_or_create(
        tender=bid.tender,
        defaults={
            'contractor_profile': bid.contractor_profile,
            'winning_bid_amount': bid.amount,
            'project_status': 'Not Started',
        }
    )
    bid.tender.status = 'Closed'
    bid.tender.save(update_fields=['status', 'updated_at'])
    return winner


def _save_winner_review(winner, rating, feedback):
    try:
        rating_value = int(rating)
    except (TypeError, ValueError):
        raise ValueError("Please select a valid rating.")

    if rating_value < 1 or rating_value > 5:
        raise ValueError("Rating must be between 1 and 5.")

    feedback_text = (feedback or '').strip()
    if not feedback_text:
        raise ValueError("Please enter review feedback.")

    winner.project_status = 'Completed'
    winner.rating = rating_value
    winner.feedback = feedback_text
    winner.save(update_fields=['project_status', 'rating', 'feedback', 'updated_at'])

    rated_winners = Winner.objects.filter(
        contractor_profile=winner.contractor_profile,
        rating__isnull=False
    )
    rating_values = [record.rating for record in rated_winners if record.rating is not None]
    if rating_values:
        winner.contractor_profile.rating = round(sum(rating_values) / len(rating_values), 1)
        winner.contractor_profile.save(update_fields=['rating'])


def _get_tender_winner_profile(tender):
    winner = getattr(tender, 'winner_detail', None)
    return winner.contractor_profile if winner else None


def _create_or_reuse_pending_tender(request, title, description, budget, deadline, location, state, category):
    with transaction.atomic():
        existing_tender = (
            Tender.objects.select_for_update()
            .filter(
                user=request.user,
                title=title,
                budget=budget,
                deadline=deadline,
                status__in=PENDING_TENDER_STATUSES,
            )
            .exclude(payments__payment_status=Payment.STATUS_SUCCESS)
            .order_by('id')
            .first()
        )

        if existing_tender:
            logger.info(
                'Duplicate Prevented: tender_id=%s user_id=%s title=%s budget=%s deadline=%s',
                existing_tender.id, request.user.id, title, budget, deadline
            )
            return existing_tender, False

        tender = Tender.objects.create(
            user=request.user,
            title=title,
            description=description,
            budget=budget,
            deadline=deadline,
            location=location,
            state=state,
            category=category,
            status='Pending Payment'
        )
        _get_or_create_payment(tender, request.user)
        logger.info('Tender Created: tender_id=%s user_id=%s title=%s', tender.id, request.user.id, title)
        return tender, True

@login_required
def user_dashboard(request):
    check_expired_tenders()
    try:
        profile = request.user.profile
    except Exception:
        return redirect('/') 

    if profile.role != 'user':
        return redirect('/')

    if request.method == 'POST' and request.POST.get('action') == 'save_review':
        tender_id = request.POST.get('tender_id')
        try:
            project = Tender.objects.select_related(
                'winner_detail', 'winner_detail__contractor_profile'
            ).get(id=tender_id, user=request.user, status='Closed')
            if _get_tender_winner_profile(project) is None:
                messages.warning(request, "No contractor is assigned to this project yet.")
            else:
                _save_winner_review(
                    project.winner_detail,
                    request.POST.get('rating'),
                    request.POST.get('feedback'),
                )
                messages.success(request, "Review and rating saved successfully.")
        except Tender.DoesNotExist:
            messages.error(request, "Project not found or not ready for review.")
        except ValueError as exc:
            messages.error(request, str(exc))
        return redirect('/user-dashboard/?section=reviews')

    my_tenders_qs = Tender.objects.filter(user=request.user)

    search_q = request.GET.get('search', '')
    budget_max = request.GET.get('budget_max', '')
    if search_q:
        my_tenders_qs = my_tenders_qs.filter(title__icontains=search_q)
    if budget_max:
        try:
            my_tenders_qs = my_tenders_qs.filter(budget__lte=int(budget_max))
        except (TypeError, ValueError):
            budget_max = ''

    today = date.today()
    total = my_tenders_qs.count()
    active = my_tenders_qs.filter(status='Active').count()
    closed = my_tenders_qs.filter(status='Closed').count()
    expired_tenders = my_tenders_qs.filter(deadline__lt=today).count()
    total_budget_value = my_tenders_qs.aggregate(total=Sum('budget'))['total'] or 0

    user_payments = Payment.objects.filter(tender__user=request.user)
    total_payments = user_payments.count()
    successful_payments = user_payments.filter(payment_status=Payment.STATUS_SUCCESS).count()
    pending_payments = user_payments.filter(payment_status=Payment.STATUS_PENDING).count()
    failed_payments = user_payments.filter(payment_status=Payment.STATUS_FAILED).count()
    total_amount_paid = successful_payments * 150

    my_tenders = list(
        my_tenders_qs
        .select_related('winner_detail', 'winner_detail__contractor_profile', 'winner_detail__contractor_profile__user')
        .prefetch_related(
            Prefetch('payments', queryset=Payment.objects.order_by('-created_at', '-id'), to_attr='dashboard_payments'),
            Prefetch(
                'bid_set',
                queryset=Bid.objects.select_related('contractor_profile', 'contractor_profile__user').order_by('-id'),
                to_attr='dashboard_bids',
            ),
        )
        .annotate(bid_count=Count('bid'))
        .order_by('-id')
    )
    for tender in my_tenders:
        tender.latest_payment_cached = tender.dashboard_payments[0] if tender.dashboard_payments else None

    total_bids_received = Bid.objects.filter(tender__user=request.user).count()
    recent_bids = Bid.objects.filter(tender__user=request.user).select_related('tender').order_by('-id')[:5]

    review_projects = [tender for tender in my_tenders if getattr(tender, 'winner_detail', None)]
    pending_review_count = sum(1 for tender in review_projects if not tender.winner_detail.rating)
    reviewed_count = sum(1 for tender in review_projects if tender.winner_detail.rating)
    review_values = [tender.winner_detail.rating for tender in review_projects if tender.winner_detail.rating]
    avg_review_rating = round(sum(review_values) / len(review_values), 1) if review_values else 0

    activity_feed = []
    for tender in my_tenders[:10]:
        activity_feed.append({
            'type': 'Tender', 'title': f'Tender created: {tender.title}',
            'date': tender.published_at or tender.updated_at or timezone.now(),
            'icon': 'fas fa-plus-circle',
        })
        if tender.latest_payment_cached and tender.latest_payment_cached.payment_status == Payment.STATUS_SUCCESS:
            activity_feed.append({
                'type': 'Payment', 'title': f'Payment completed for {tender.title}',
                'date': tender.latest_payment_cached.payment_date or tender.published_at or timezone.now(),
                'icon': 'fas fa-check-double',
            })
    for bid in Bid.objects.filter(tender__user=request.user).select_related('tender').order_by('-id')[:10]:
        activity_feed.append({
            'type': 'Bid', 'title': f'New bid of ₹{bid.amount} from {bid.contractor_name}',
            'date': bid.tender.published_at or timezone.now(), 'icon': 'fas fa-gavel',
        })
    activity_feed.sort(key=lambda item: item['date'] or timezone.now(), reverse=True)
    activity_feed = activity_feed[:10]
    
    context = {
        'my_tenders': my_tenders,
        'profile': profile,
        'total': total,
        'active': active,
        'closed': closed,
        'expired_tenders': expired_tenders,
        'total_budget_value': total_budget_value,
        'total_payments': total_payments,
        'successful_payments': successful_payments,
        'pending_payments': pending_payments,
        'failed_payments': failed_payments,
        'total_amount_paid': total_amount_paid,
        'total_bids_received': total_bids_received,
        'recent_bids': recent_bids,
        'review_projects': review_projects,
        'pending_review_count': pending_review_count,
        'reviewed_count': reviewed_count,
        'avg_review_rating': avg_review_rating,
        'activity_feed': activity_feed,
        'today': today,
        'search_q': search_q,
        'budget_max': budget_max,
        'rzp_key': getattr(settings, 'RAZORPAY_KEY', ''),
        'notifications': NotificationHistory.objects.filter(user=request.user).order_by('-sent_date')[:15],
    }
    return render(request, 'user_dashboard.html', context)

@login_required
def create_tender_process(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        budget = request.POST.get('budget')
        deadline = request.POST.get('deadline')
        location = request.POST.get('location')
        state = request.POST.get('state')
        category = request.POST.get('category', 'Others')

        tender, created = _create_or_reuse_pending_tender(
            request, title, description, budget, deadline, location, state, category
        )

        if not _attach_tender_document(tender, request.FILES.get('document')):
            messages.warning(request, "Only PDF documents are allowed. Tender created without document.")

        if not created:
            messages.info(request, "A matching pending tender already exists. Continuing to payment.")
        return redirect('pay_tender', tender_id=tender.id)
    return redirect('/user-dashboard/')

@csrf_exempt
def payment_verify(request):
    if request.method == "POST":
        data = request.POST
        payment_id = data.get('razorpay_payment_id')
        order_id = data.get('razorpay_order_id')
        signature = data.get('razorpay_signature')
        
        try:
            razorpay_client.utility.verify_payment_signature({
                'razorpay_order_id': order_id,
                'razorpay_payment_id': payment_id,
                'razorpay_signature': signature
            })

            with transaction.atomic():
                payment = (
                    Payment.objects.select_for_update()
                    .select_related('tender')
                    .filter(razorpay_order_id=order_id)
                    .order_by('-created_at', '-id')
                    .first()
                )
                if not payment:
                    messages.error(request, "Payment order not found.")
                    return _payment_redirect_for_user(request.user)
                tender = payment.tender
                if payment.payment_status == Payment.STATUS_SUCCESS:
                    logger.info(
                        'Duplicate Payment Blocked: tender_id=%s order_id=%s payment_id=%s existing_payment_id=%s',
                        tender.id, order_id, payment_id, payment.razorpay_payment_id
                    )
                    messages.info(request, "Payment already verified for this tender.")
                    return _payment_redirect_for_user(request.user)

                payment.payment_status = Payment.STATUS_SUCCESS
                payment.razorpay_payment_id = payment_id
                payment.payment_date = timezone.now()
                tender.status = 'Active'

                # Fetch payment method from Razorpay
                try:
                    payment_info = razorpay_client.payment.fetch(payment_id)
                    raw_method = payment_info.get('method', 'upi')
                    if raw_method == 'card':
                        payment.payment_method = 'Card'
                    elif raw_method == 'netbanking':
                        payment.payment_method = 'Net Banking'
                    elif raw_method == 'wallet':
                        payment.payment_method = 'Wallet'
                    elif raw_method == 'upi':
                        payment.payment_method = 'UPI'
                    else:
                        payment.payment_method = raw_method.capitalize() if raw_method else 'Card'
                except Exception as e:
                    logger.warning(f"Could not fetch payment method from Razorpay: {str(e)}")
                    payment.payment_method = 'Card' # fallback

                payment.save()
                tender.save(update_fields=['status', 'updated_at'])
                logger.info(
                    'Payment Record Created: tender_id=%s order_id=%s payment_id=%s',
                    tender.id, order_id, payment_id
                )
            messages.success(request, "Payment successful. Tender is now Active.")
            
            # Send email notifications
            notify_payment_completed(tender)
            notify_contractors_new_tender(tender)
            
            # Redirect based on user role
            return _payment_redirect_for_user(request.user)
            
        except Exception as e:
            messages.error(request, "Payment failed validation.")
            return _payment_redirect_for_user(request.user)
            
    return _payment_redirect_for_user(request.user)
            
@login_required
def select_contractor(request, bid_id):
    if request.method == 'POST':
        bid = Bid.objects.get(id=bid_id)
        if bid.tender.user == request.user:
            _set_winner_from_bid(bid)
            messages.success(request, f"Contractor {bid.contractor_name} selected as winner!")
            notify_tender_selection(bid.tender, bid.contractor_profile)
    return redirect('/user-dashboard/')

@login_required
def update_profile(request):
    if request.method == 'POST':
        user = request.user
        profile = user.profile
        
        profile.full_name = request.POST.get('full_name', profile.full_name)
        profile.email = request.POST.get('email', profile.email)
        profile.phone = request.POST.get('phone', profile.phone)
        
        # Email Notification preferences
        profile.email_notifications = 'email_notifications' in request.POST
        profile.pref_tender_alerts = 'pref_tender_alerts' in request.POST
        profile.pref_bid_updates = 'pref_bid_updates' in request.POST
        profile.pref_payment_updates = 'pref_payment_updates' in request.POST
        profile.pref_deadline_reminders = 'pref_deadline_reminders' in request.POST
        
        profile.save()
        messages.success(request, "Profile updated successfully.")
    return redirect('/user-dashboard/')

@login_required
def delete_tender(request, tender_id):
    if request.method == 'POST':
        try:
            tender = Tender.objects.get(id=tender_id, user=request.user)
            tender.delete()
            messages.success(request, "Tender deleted successfully.")
        except Tender.DoesNotExist:
            messages.error(request, "Tender not found or unauthorized.")
            
    # Redirect back to the page they were on if possible
    referer = request.META.get('HTTP_REFERER')
    if referer:
        return redirect(referer)
        
    # Fallback based on user role
    try:
        profile = request.user.profile
        if profile.role == 'organization':
            return redirect('org_dashboard')
    except Exception:
        pass
        
    return redirect('/user-dashboard/')

@login_required
def edit_tender(request, tender_id):
    try:
        tender = Tender.objects.get(id=tender_id, user=request.user)
    except Tender.DoesNotExist:
        messages.error(request, "Tender not found or unauthorized.")
        return redirect('/user-dashboard/')

    if request.method == 'POST':
        tender.title = request.POST.get('title')
        tender.description = request.POST.get('description')
        tender.budget = request.POST.get('budget')
        tender.deadline = request.POST.get('deadline')
        tender.location = request.POST.get('location')
        tender.state = request.POST.get('state')
        tender.category = request.POST.get('category', tender.category)
        
        doc = request.FILES.get('document')
        if doc:
            if doc.name.lower().endswith('.pdf'):
                tender.document = doc
            else:
                messages.warning(request, "Only PDF documents are allowed. Document was not updated.")

        tender.save()
        messages.success(request, "Tender updated successfully.")
        
        if hasattr(request.user, 'profile') and request.user.profile.role == 'organization':
            return redirect('org_my_tenders')
        return redirect('/user-dashboard/')

    return render(request, 'edit_tender.html', {'tender': tender})

@login_required
def pay_tender(request, tender_id):
    try:
        tender = Tender.objects.exclude(payments__payment_status=Payment.STATUS_SUCCESS).get(id=tender_id, user=request.user)
    except Tender.DoesNotExist:
        messages.error(request, "Tender not found, unauthorized, or already paid.")
        return _payment_redirect_for_user(request.user)

    payment_record, _ = _get_or_create_payment(tender, request.user)
    payment = {'id': payment_record.razorpay_order_id, 'amount': payment_record.amount * 100}
    
    # In case there's no order ID yet (failsafe)
    if not payment_record.razorpay_order_id:
        try:
            with transaction.atomic():
                tender = Tender.objects.select_for_update().exclude(payments__payment_status=Payment.STATUS_SUCCESS).get(id=tender_id, user=request.user)
                payment_record, _ = _get_or_create_payment(tender, request.user)
                payment_record = Payment.objects.select_for_update().get(id=payment_record.id)
                if payment_record.razorpay_order_id:
                    payment = {'id': payment_record.razorpay_order_id, 'amount': payment_record.amount * 100}
                else:
                    amount = payment_record.amount * 100
                    payment = razorpay_client.order.create({
                        "amount": amount,
                        "currency": getattr(settings, 'RAZORPAY_CURRENCY', 'INR'),
                        "payment_capture": "1",
                    })
                    payment_record.razorpay_order_id = payment['id']
                    payment_record.amount = 150
                    payment_record.payment_status = Payment.STATUS_PENDING
                    payment_record.save()
                    logger.info('Payment Record Created: tender_id=%s order_id=%s status=pending', tender.id, payment_record.razorpay_order_id)
        except Exception:
            logger.exception('Razorpay order creation failed for tender %s', tender_id)
            messages.error(request, 'Payment gateway error. Please try again later.')
            return _payment_redirect_for_user(request.user)

    return render(request, 'payment_checkout.html', {'payment': payment, 'tender': tender, 'rzp_key': getattr(settings, 'RAZORPAY_KEY', '')})

# --- CONTRACTOR VIEWS ---

@login_required
def contractor_dashboard(request):
    check_expired_tenders()
    try:
        profile = request.user.profile
    except Exception:
        return redirect('/')

    if profile.role != 'contractor':
        return redirect('/')

    total_available_tenders = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS, status='Active').distinct().count()
    my_bids_count = Bid.objects.filter(contractor_profile=profile).count()
    
    my_won_tenders = Tender.objects.filter(winner_detail__contractor_profile=profile)
    won_projects_count = my_won_tenders.count()
    active_projects_count = my_won_tenders.exclude(winner_detail__project_status='Completed').count()

    context = {
        'profile': profile,
        'total_available_tenders': total_available_tenders,
        'my_bids_count': my_bids_count,
        'won_projects_count': won_projects_count,
        'active_projects_count': active_projects_count,
        'my_won_projects': my_won_tenders,
        'notifications': NotificationHistory.objects.filter(user=request.user).order_by('-sent_date')[:15],
    }
    return render(request, 'contractor_dashboard.html', context)

@login_required
def contractor_tenders(request):
    check_expired_tenders()
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')

    tenders = Tender.objects.filter(payments__payment_status=Payment.STATUS_SUCCESS, status='Active').distinct().order_by('-id')

    search_q = request.GET.get('search', '')
    budget_max = request.GET.get('budget_max', '')
    deadline = request.GET.get('deadline', '')
    category_filter = request.GET.get('category', '')

    if search_q:
        tenders = tenders.filter(title__icontains=search_q)
    if budget_max:
        tenders = tenders.filter(budget__lte=int(budget_max))
    if deadline:
        tenders = tenders.filter(deadline__lte=deadline)
    if category_filter:
        tenders = tenders.filter(category=category_filter)

    # Check which ones the user already bid on
    bid_tender_ids = Bid.objects.filter(contractor_profile=profile).values_list('tender_id', flat=True)

    context = {
        'tenders': tenders,
        'search_q': search_q,
        'budget_max': budget_max,
        'deadline': deadline,
        'category_filter': category_filter,
        'bid_tender_ids': bid_tender_ids,
    }
    return render(request, 'contractor_tenders.html', context)

def contractor_tender_detail(request, tender_id):
    check_expired_tenders()
    try:
        tender = Tender.objects.filter(id=tender_id, payments__payment_status=Payment.STATUS_SUCCESS).distinct().get()
    except Tender.DoesNotExist:
        messages.error(request, "Tender not found.")
        return redirect('/tenders')
    
    has_bid = False
    if request.user.is_authenticated and hasattr(request.user, 'profile'):
        profile = request.user.profile
        has_bid = Bid.objects.filter(tender=tender, contractor_profile=profile).exists()
    
    bid_count = Bid.objects.filter(tender=tender).count()
    
    context = {
        'tender': tender,
        'has_bid': has_bid,
        'bid_count': bid_count,
        'today': date.today()
    }
    return render(request, 'contractor_tender_detail.html', context)

@login_required
def submit_bid(request, tender_id):
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')

    try:
        tender = Tender.objects.filter(id=tender_id, payments__payment_status=Payment.STATUS_SUCCESS).distinct().get()
    except Tender.DoesNotExist:
        messages.error(request, "Tender not found.")
        return redirect('contractor_tenders')

    if tender.status == 'Closed' or tender.deadline < date.today():
        messages.error(request, "This tender is closed and not accepting new bids.")
        return redirect('contractor_tenders')
    
    # Check if already bid
    if Bid.objects.filter(tender=tender, contractor_profile=profile).exists():
        messages.error(request, "You have already placed a bid on this tender!")
        return redirect('contractor_tenders')

    # Contractor Profile statistics
    completed_projects = Winner.objects.filter(contractor_profile=profile, project_status='Completed').count()
    won_projects = Winner.objects.filter(contractor_profile=profile).count()
    total_bids = Bid.objects.filter(contractor_profile=profile).count()
    success_rate = round((won_projects / total_bids * 100), 1) if total_bids > 0 else 94.5
    is_verified = (profile.rating >= 4.0) if (profile.rating is not None) else True

    if request.method == 'POST':
        amount = request.POST.get('amount')
        proposal = request.POST.get('proposal')
        completion_time = request.POST.get('completion_time')
        supporting_docs = request.FILES.getlist('supporting_doc')
        
        enhanced_proposal = proposal
        if completion_time:
            enhanced_proposal += f"\n\nEstimated Completion Time: {completion_time} Days"
        
        bid = Bid.objects.create(
            tender=tender,
            contractor_profile=profile,
            contractor_name=profile.name or profile.user.username,
            amount=amount,
            proposal=enhanced_proposal
        )

        if supporting_docs:
            proposal_doc_lines = []
            for idx, doc in enumerate(supporting_docs, start=1):
                bid_doc = BidDocument.objects.create(
                    bid=bid,
                    document_name=doc.name,
                    file=doc
                )
                proposal_doc_lines.append(f"  {idx}. {bid_doc.document_name} (Link: {bid_doc.file.url})")

            bid.proposal = f"{bid.proposal}\n\nSupporting Documents:\n" + "\n".join(proposal_doc_lines)
            bid.save(update_fields=['proposal'])

        notify_new_bid_received(bid)
        messages.success(request, "Your bid has been submitted successfully!")
        return redirect('my_bids')

    context = {
        'tender': tender,
        'profile': profile,
        'contractor_display_name': profile.full_name or profile.name or profile.user.username,
        'completed_projects': completed_projects or 3,
        'success_rate': success_rate,
        'is_verified': is_verified
    }
    return render(request, 'submit_bid.html', context)

@login_required
@require_POST
def generate_proposal_ai(request, tender_id):
    profile = request.user.profile
    if profile.role != 'contractor':
        return JsonResponse({'error': 'Unauthorized: Only contractors can generate proposals.'}, status=403)

    try:
        tender = Tender.objects.filter(id=tender_id, payments__payment_status=Payment.STATUS_SUCCESS).distinct().get()
    except Tender.DoesNotExist:
        return JsonResponse({'error': 'Tender not found.'}, status=404)

    # Empty tender description validation
    if not tender.description or not tender.description.strip():
        return JsonResponse({'error': 'Tender description is empty. Cannot generate proposal.'}, status=400)

    # Read organization name
    org_name = "Verified Buyer"
    if tender.user:
        try:
            org_profile = tender.user.profile
            org_name = org_profile.org_name or org_profile.full_name or tender.user.username
        except Exception:
            org_name = tender.user.username

    # Read contractor details
    contractor_name = profile.full_name or profile.name or request.user.username
    skills = profile.skills or ""
    experience = f"{profile.experience} years" if profile.experience else "experienced"

    # API key check
    api_key = os.getenv('GEMINI_API_KEY')
    if not api_key:
        return JsonResponse({'error': 'Gemini API key is not configured.'}, status=500)

    prompt = f"""Generate a professional tender bid proposal using the following information:

Tender Title: {tender.title}
Tender Category: {tender.category}
Tender Description: {tender.description}
Organization: {org_name}
Contractor: {contractor_name} (Skills: {skills}, Experience: {experience})

Requirements:
* Professional business tone.
* Explain understanding of project requirements.
* Highlight capability to complete the project.
* Mention commitment to quality and timely delivery.
* Include a professional closing paragraph.
* Keep the proposal concise and suitable for tender submission.
"""

    headers = {
        "Content-Type": "application/json"
    }
    data = {
        "contents": [
            {
                "parts": [
                    {
                        "text": prompt
                    }
                ]
            }
        ]
    }
    url = f"https://generativelanguage.googleapis.com/v1beta/models/gemini-2.5-flash:generateContent?key={api_key}"

    try:
        response = _external_api_session().post(url, headers=headers, json=data, timeout=15)
        if response.status_code != 200:
            try:
                err_data = response.json()
                err_msg = err_data.get('error', {}).get('message', 'Gemini API error.')
            except Exception:
                err_msg = f"HTTP status {response.status_code}"
            return JsonResponse({'error': f'Failed to generate proposal: {err_msg}'}, status=response.status_code)

        res_json = response.json()
        proposal_text = res_json['candidates'][0]['content']['parts'][0]['text']
        return JsonResponse({'proposal': proposal_text.strip()})

    except requests.exceptions.Timeout:
        return JsonResponse({'error': 'Request to Gemini API timed out. Please try again.'}, status=504)
    except requests.exceptions.RequestException as e:
        return JsonResponse({'error': f'Network issue: {str(e)}'}, status=500)
    except Exception as e:
        return JsonResponse({'error': f'An unexpected error occurred: {str(e)}'}, status=500)

@login_required
def my_bids(request):
    check_expired_tenders()
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')

    bids = Bid.objects.filter(contractor_profile=profile).order_by('-id')

    # Add dynamic status based on tender status and winner
    for bid in bids:
        winner_profile = _get_tender_winner_profile(bid.tender)
        if winner_profile == profile:
            bid.dynamic_status = 'Accepted'
        elif bid.tender.status == 'Closed' and winner_profile != profile:
            bid.dynamic_status = 'Rejected'
        else:
            bid.dynamic_status = 'Pending'

    return render(request, 'my_bids.html', {'bids': bids, 'today': date.today()})

@login_required
def won_projects(request):
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')

    projects = Tender.objects.filter(winner_detail__contractor_profile=profile).select_related('winner_detail').order_by('-id')
    return render(request, 'won_projects.html', {'projects': projects, 'today': date.today()})

@login_required
def update_project_status(request, tender_id):
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')
    
    try:
        project = Tender.objects.select_related('winner_detail').get(id=tender_id, winner_detail__contractor_profile=profile)
    except Tender.DoesNotExist:
        return redirect('won_projects')

    if request.method == 'POST':
        new_status = request.POST.get('project_status')
        start_date = request.POST.get('start_date')
        expected_completion = request.POST.get('expected_completion')

        winner = project.winner_detail
        if winner.project_status == 'Completed':
            messages.error(request, "Completed project status cannot be changed.")
            return redirect('won_projects')

        today = date.today()
        parsed_start_date = parse_date(start_date) if start_date else None
        parsed_expected_completion = parse_date(expected_completion) if expected_completion else None

        if start_date and not parsed_start_date:
            messages.error(request, "Please enter a valid start date.")
            return redirect('won_projects')

        if expected_completion and not parsed_expected_completion:
            messages.error(request, "Please enter a valid expected completion date.")
            return redirect('won_projects')

        if parsed_start_date and parsed_start_date < today and parsed_start_date != winner.start_date:
            messages.error(request, "Start date cannot be a previous date.")
            return redirect('won_projects')

        if parsed_expected_completion and parsed_expected_completion < today and parsed_expected_completion != winner.expected_completion:
            messages.error(request, "Expected completion date cannot be a previous date.")
            return redirect('won_projects')

        effective_start_date = parsed_start_date or winner.start_date
        if effective_start_date and parsed_expected_completion and parsed_expected_completion < effective_start_date:
            messages.error(request, "Expected completion cannot be before the start date.")
            return redirect('won_projects')

        if new_status in ['Not Started', 'In Progress', 'Completed']:
            winner.project_status = new_status
            if parsed_start_date:
                winner.start_date = parsed_start_date
            if parsed_expected_completion:
                winner.expected_completion = parsed_expected_completion
            winner.save()
            messages.success(request, "Project status updated!")
    
    return redirect('won_projects')

@login_required
def update_contractor_profile(request):
    profile = request.user.profile
    if profile.role != 'contractor': return redirect('/')

    if request.method == 'POST':
        profile.name = request.POST.get('name', profile.name)
        profile.email = request.POST.get('email', profile.email)
        profile.phone = request.POST.get('phone', profile.phone)
        experience = request.POST.get('experience')
        if experience:
            profile.experience = experience
        profile.skills = request.POST.get('skills', profile.skills)
        
        # Email Notification preferences
        profile.email_notifications = 'email_notifications' in request.POST
        profile.pref_tender_alerts = 'pref_tender_alerts' in request.POST
        profile.pref_bid_updates = 'pref_bid_updates' in request.POST
        profile.pref_payment_updates = 'pref_payment_updates' in request.POST
        profile.pref_deadline_reminders = 'pref_deadline_reminders' in request.POST
        
        # Matching filters
        profile.industry = request.POST.get('industry', profile.industry)
        profile.tender_type = request.POST.get('tender_type', profile.tender_type)
        
        profile.save()
        messages.success(request, "Profile updated successfully.")
        
    return redirect('contractor_dashboard')


# --- ORGANIZATION VIEWS ---

@login_required
def org_dashboard(request):
    check_expired_tenders()
    try:
        profile = request.user.profile
        if profile.role != 'organization':
            return redirect('/')
    except Exception:
        return redirect('/')

    # Stats for the specific organization
    my_tenders_qs = Tender.objects.filter(user=request.user)
    
    total_created = my_tenders_qs.count()
    active_tenders = my_tenders_qs.filter(status='Active').count()
    closed_tenders = my_tenders_qs.filter(status='Closed').count()
    
    # Tender Statistics Cards
    # Display: Total Tenders, Active Tenders, Expired Tenders, Pending Payments, Total Budget Value
    today = date.today()
    expired_tenders = my_tenders_qs.filter(deadline__lt=today).count()
    pending_payments = Payment.objects.filter(tender__user=request.user, payment_status=Payment.STATUS_PENDING).count()
    total_budget_value = my_tenders_qs.aggregate(total=Sum('budget'))['total'] or 0

    # Payments Statistics
    # Display: Total Payments, Successful Payments, Pending Payments, Failed Payments, Total Amount Paid
    total_payments = Payment.objects.filter(tender__user=request.user).count()
    successful_payments = Payment.objects.filter(tender__user=request.user, payment_status=Payment.STATUS_SUCCESS).count()
    failed_payments = Payment.objects.filter(tender__user=request.user, payment_status=Payment.STATUS_FAILED).count()
    total_amount_paid = successful_payments * 150 # fixed fee of 150 INR

    # Total bids received across all my tenders
    total_bids_received = Bid.objects.filter(tender__user=request.user).count()

    my_tenders = list(
        my_tenders_qs
        .select_related('winner_detail', 'winner_detail__contractor_profile', 'winner_detail__contractor_profile__user')
        .prefetch_related(
            Prefetch('payments', queryset=Payment.objects.order_by('-created_at', '-id'), to_attr='dashboard_payments'),
            Prefetch(
                'bid_set',
                queryset=Bid.objects.select_related('contractor_profile', 'contractor_profile__user').order_by('-id'),
                to_attr='dashboard_bids'
            ),
        )
        .annotate(bid_count=Count('bid'))
        .order_by('-id')
    )

    for tender in my_tenders:
        tender.latest_payment_cached = tender.dashboard_payments[0] if tender.dashboard_payments else None

    review_projects = [tender for tender in my_tenders if getattr(tender, 'winner_detail', None)]
    pending_review_count = sum(1 for tender in review_projects if not tender.winner_detail.rating)
    reviewed_count = sum(1 for tender in review_projects if tender.winner_detail.rating)
    review_rating_values = [tender.winner_detail.rating for tender in review_projects if tender.winner_detail.rating]
    avg_review_rating = round(sum(review_rating_values) / len(review_rating_values), 1) if review_rating_values else 0
    rating_distribution = []
    for score in range(5, 0, -1):
        score_count = review_rating_values.count(score)
        rating_distribution.append({
            'score': score,
            'count': score_count,
            'percent': int((score_count / len(review_rating_values)) * 100) if review_rating_values else 0,
        })
    
    # Sort payments: newest payments first
    my_tenders_for_payments = list(my_tenders)
    my_tenders_for_payments.sort(
        key=lambda x: (
            (x.latest_payment_cached.payment_date if x.latest_payment_cached else None)
            or x.published_at
            or timezone.now(),
            x.id
        ), 
        reverse=True
    )
    
    # Recent bids for notifications (simulated)
    recent_bids = Bid.objects.filter(tender__user=request.user).select_related('tender', 'contractor_profile').order_by('-id')[:5]

    # Recent Activity Feed
    activity_feed = []
    for tender in my_tenders[:10]:
        activity_feed.append({
            'type': 'Tender',
            'title': f"Tender Created: {tender.title}",
            'date': tender.published_at or tender.updated_at or timezone.now(),
            'icon': 'fas fa-plus-circle',
            'color': 'var(--primary-color)'
        })
        payment = tender.latest_payment_cached
        if payment and payment.payment_status == Payment.STATUS_SUCCESS:
            activity_feed.append({
                'type': 'Payment',
                'title': f"Payment Completed for {tender.title}",
                'date': payment.payment_date or tender.published_at or timezone.now(),
                'icon': 'fas fa-check-double',
                'color': '#22c55e'
            })
    
    recent_bids_all = Bid.objects.filter(tender__user=request.user).select_related('tender').order_by('-id')
    for bid in recent_bids_all[:10]:
        activity_feed.append({
            'type': 'Bid',
            'title': f"New Bid of ₹{bid.amount} from {bid.contractor_name} on {bid.tender.title}",
            'date': bid.tender.published_at or timezone.now(),
            'icon': 'fas fa-gavel',
            'color': '#f59e0b'
        })
        
    # Sort activity feed by date descending
    activity_feed.sort(key=lambda x: x['date'] if x['date'] else timezone.now(), reverse=True)
    activity_feed = activity_feed[:10]  # keep top 10

    context = {
        'profile': profile,
        'my_tenders': my_tenders,
        'my_payments': my_tenders_for_payments,
        'review_projects': review_projects,
        'pending_review_count': pending_review_count,
        'reviewed_count': reviewed_count,
        'avg_review_rating': avg_review_rating,
        'rating_distribution': rating_distribution,
        'total': total_created,
        'active': active_tenders,
        'closed': closed_tenders,
        'expired_tenders': expired_tenders,
        'pending_payments': pending_payments,
        'total_budget_value': total_budget_value,
        'total_payments': total_payments,
        'successful_payments': successful_payments,
        'failed_payments': failed_payments,
        'total_amount_paid': total_amount_paid,
        'total_bids_received': total_bids_received,
        'recent_bids': recent_bids,
        'activity_feed': activity_feed,
        'today': today,
        'notifications': NotificationHistory.objects.filter(user=request.user).order_by('-sent_date')[:15],
    }
    return render(request, 'org_dashboard.html', context)


@login_required
def org_create_tender(request):
    if request.method == 'POST':
        title = request.POST.get('title')
        description = request.POST.get('description')
        budget = request.POST.get('budget')
        deadline = request.POST.get('deadline')
        location = request.POST.get('location')
        state = request.POST.get('state')
        category = request.POST.get('category', 'Others')

        tender, created = _create_or_reuse_pending_tender(
            request, title, description, budget, deadline, location, state, category
        )

        if not _attach_tender_document(tender, request.FILES.get('document')):
            messages.warning(request, "Only PDF documents are allowed. Tender created without document.")

        if not created:
            messages.info(request, "A matching pending tender already exists. Continuing to payment.")
        return redirect('pay_tender', tender_id=tender.id)
    return redirect('org_dashboard')


@login_required
def org_my_tenders(request):
    check_expired_tenders()
    profile = request.user.profile
    if profile.role != 'organization': return redirect('/')

    tenders = Tender.objects.filter(user=request.user).order_by('-id')
    
    search_q = request.GET.get('search', '')
    budget_max = request.GET.get('budget_max', '')
    deadline = request.GET.get('deadline', '')
    category_filter = request.GET.get('category', '')

    if search_q:
        tenders = tenders.filter(title__icontains=search_q)
    if budget_max:
        tenders = tenders.filter(budget__lte=int(budget_max))
    if deadline:
        tenders = tenders.filter(deadline__lte=deadline)
    if category_filter:
        tenders = tenders.filter(category=category_filter)

    return render(request, 'org_my_tenders.html', {
        'tenders': tenders,
        'search_q': search_q,
        'budget_max': budget_max,
        'deadline': deadline,
        'category_filter': category_filter,
    })

@login_required
def org_view_bids(request, tender_id):
    check_expired_tenders()
    profile = request.user.profile
    if profile.role != 'organization': return redirect('/')
    
    try:
        tender = Tender.objects.get(id=tender_id, user=request.user)
    except Tender.DoesNotExist:
        messages.error(request, "Tender not found.")
        return redirect('org_my_tenders')
        
    bids = Bid.objects.filter(tender=tender).select_related('contractor_profile', 'contractor_profile__user')
    ranked_bids = list(bids)
    
    lowest_bid = None
    highest_bid = None
    recommended_bid = None
    
    if ranked_bids:
        lowest_bid = min(ranked_bids, key=lambda x: x.amount)
        highest_bid = max(ranked_bids, key=lambda x: x.amount)
        
    return render(request, 'org_view_bids.html', {
        'tender': tender,
        'bids': ranked_bids,
        'lowest_bid': lowest_bid,
        'highest_bid': highest_bid,
        'recommended_bid': recommended_bid,
    })

@login_required
def org_accept_bid(request, bid_id):
    if request.method == 'POST':
        bid = Bid.objects.get(id=bid_id)
        if bid.tender.user == request.user:
            _set_winner_from_bid(bid)
            messages.success(request, f"Contractor {bid.contractor_name} accepted!")
            notify_tender_selection(bid.tender, bid.contractor_profile)
    return redirect('org_project_management', tender_id=bid.tender.id)

@login_required
def org_reject_bid(request, bid_id):
    """
    Optional implementation: 
    Could physically delete the bid, or set a rejected flag. 
    Deleting for simplicity to prevent clutter.
    """
    if request.method == 'POST':
        bid = Bid.objects.get(id=bid_id)
        tender_id = bid.tender.id
        if bid.tender.user == request.user:
            # Reopen the tender if rejecting the currently accepted winner (do NOT delete the bid)
            if _get_tender_winner_profile(bid.tender) == bid.contractor_profile:
                Winner.objects.filter(tender=bid.tender, contractor_profile=bid.contractor_profile).delete()
                bid.tender.status = 'Active'
                bid.tender.save(update_fields=['status', 'updated_at'])
                messages.success(request, "Tender reopened. You can now select a different contractor.")
            else:
                # If it's a regular bid rejection while tender is active, delete it
                bid.delete()
                messages.info(request, "Bid rejected and removed.")
            
        referer = request.META.get('HTTP_REFERER')
        if referer and 'org-view-bids' in referer:
            return redirect('org_view_bids', tender_id=tender_id)
        return redirect('org_dashboard')

@login_required
def org_project_management(request, tender_id):
    profile = request.user.profile
    if profile.role != 'organization': return redirect('/')
    
    try:
        project = Tender.objects.select_related('winner_detail', 'winner_detail__contractor_profile').get(id=tender_id, user=request.user, status='Closed')
    except Tender.DoesNotExist:
        return redirect('org_my_tenders')

    if _get_tender_winner_profile(project) is None:
        messages.warning(request, "No contractor assigned to this project yet.")
        return redirect('org_view_bids', tender_id=tender_id)

    if request.method == 'POST':
        # Org can mark project completed, rate & review
        if request.POST.get('action') == 'complete':
            try:
                _save_winner_review(project.winner_detail, request.POST.get('rating'), request.POST.get('feedback'))
                messages.success(request, "Project marked as Completed and reviewed!")
            except ValueError as exc:
                messages.error(request, str(exc))
            
    return render(request, 'org_project_management.html', {'project': project})


@login_required
@require_POST
def org_save_review(request, tender_id):
    try:
        profile = request.user.profile
    except Exception:
        return redirect('/')

    if profile.role != 'organization':
        return redirect('/')

    try:
        project = Tender.objects.select_related(
            'winner_detail',
            'winner_detail__contractor_profile'
        ).get(id=tender_id, user=request.user, status='Closed')
    except Tender.DoesNotExist:
        messages.error(request, "Project not found or not ready for review.")
        return redirect('/org-dashboard/?section=reviews')

    if _get_tender_winner_profile(project) is None:
        messages.warning(request, "No contractor assigned to this project yet.")
        return redirect('/org-dashboard/?section=reviews')

    try:
        _save_winner_review(project.winner_detail, request.POST.get('rating'), request.POST.get('feedback'))
        messages.success(request, "Review and rating saved successfully.")
    except ValueError as exc:
        messages.error(request, str(exc))

    return redirect('/org-dashboard/?section=reviews')

@login_required
def org_update_profile(request):
    try:
        profile = request.user.profile
    except Exception:
        return redirect('/')

    if profile.role != 'organization':
        return redirect('/')

    if request.method == 'POST':
        profile.org_name = request.POST.get('org_name', profile.org_name)
        profile.email = request.POST.get('email', profile.email)
        profile.phone = request.POST.get('phone', profile.phone)
        profile.address = request.POST.get('address', profile.address)
        
        # Email Notification preferences
        profile.email_notifications = 'email_notifications' in request.POST
        profile.pref_tender_alerts = 'pref_tender_alerts' in request.POST
        profile.pref_bid_updates = 'pref_bid_updates' in request.POST
        profile.pref_payment_updates = 'pref_payment_updates' in request.POST
        profile.pref_deadline_reminders = 'pref_deadline_reminders' in request.POST
        
        profile.save()
        messages.success(request, "Profile updated successfully.")
        
    return redirect('org_dashboard')

@login_required
def chat_room(request, tender_id):
    tender = get_object_or_404(Tender, id=tender_id)
    
    # Access Control: Only Organization (tender creator) and Selected Contractor (winner)
    is_org = (request.user == tender.user)
    winner_profile = _get_tender_winner_profile(tender)
    is_winner = (winner_profile and request.user == winner_profile.user)
    
    if not (is_org or is_winner):
        messages.error(request, "Unauthorized access to chat.")
        return redirect('/')

    # Ensure chat is only available after a winner is selected
    if winner_profile is None:
        messages.warning(request, "Chat is not yet available for this tender.")
        return redirect('/')

    if request.method == 'POST':
        content = request.POST.get('content')
        if content:
            receiver = winner_profile.user if is_org else tender.user
            ChatMessage.objects.create(
                tender=tender,
                sender=request.user,
                receiver=receiver,
                content=content
            )
        return redirect('chat_room', tender_id=tender.id)

    chat_messages = ChatMessage.objects.filter(tender=tender).order_by('timestamp')
    context = {
        'tender': tender,
        'chat_messages': chat_messages,
        'profile': request.user.profile,
    }
    return render(request, 'chat_room.html', context)

@login_required
def get_chat_messages(request, tender_id):
    tender = get_object_or_404(Tender, id=tender_id)
    is_org = (request.user == tender.user)
    winner_profile = _get_tender_winner_profile(tender)
    is_winner = (winner_profile and request.user == winner_profile.user)
    
    if not (is_org or is_winner):
        return JsonResponse({'error': 'Unauthorized'}, status=403)

    messages = ChatMessage.objects.filter(tender=tender).order_by('timestamp')
    data = []
    for msg in messages:
        data.append({
            'id': msg.id,
            'sender': msg.sender.username,
            'sender_role': msg.sender.profile.role.capitalize(),
            'content': msg.content,
            'timestamp': msg.timestamp.strftime('%H:%M'),
            'is_me': msg.sender == request.user
        })
    return JsonResponse({'messages': data})

@login_required
def send_chat_message(request, tender_id):
    if request.method == 'POST':
        tender = get_object_or_404(Tender, id=tender_id)
        is_org = (request.user == tender.user)
        winner_profile = _get_tender_winner_profile(tender)
        is_winner = (winner_profile and request.user == winner_profile.user)
        
        if not (is_org or is_winner):
            return JsonResponse({'error': 'Unauthorized'}, status=403)

        content = request.POST.get('content')
        if content:
            receiver = winner_profile.user if is_org else tender.user
            ChatMessage.objects.create(
                tender=tender,
                sender=request.user,
                receiver=receiver,
                content=content
            )
            return JsonResponse({'status': 'success'})
    return JsonResponse({'status': 'error'}, status=400)


@require_POST
def forgot_password_request(request):
    """
    Step 1: Receive forgot password request (email/sms), generate secure 6-digit OTP,
    save to DB with 10-minute expiry, and send it to the user.
    """
    method = request.POST.get('method', 'email')
    sent_to = request.POST.get('sent_to', '').strip()
    
    if not sent_to:
        return JsonResponse({'success': False, 'message': 'Please provide an email or phone number.'}, status=400)
    
    # 1. Rate Limiting Check: Max 3 requests per 10 mins
    ip_address = request.META.get('REMOTE_ADDR')
    ten_minutes_ago = timezone.now() - timedelta(minutes=10)
    recent_requests = PasswordResetOTP.objects.filter(
        sent_to=sent_to,
        created_at__gte=ten_minutes_ago
    ).count()
    
    if recent_requests >= 3:
        logger.warning(f"Rate limit hit for password reset request on {sent_to} from IP {ip_address}")
        return JsonResponse({'success': False, 'message': 'Too many password reset requests. Please wait a few minutes before trying again.'}, status=429)
    
    # 2. Look up the matching user
    user = None
    user_name = "User"
    
    try:
        if method == 'email':
            # Check if valid email pattern
            if not re.match(r'^[^\s@]+@[^\s@]+\.[^\s@]+$', sent_to):
                return JsonResponse({'success': False, 'message': 'Please enter a valid email address.'}, status=400)
            
            # Find User by email or username/Profile email
            profiles = Profile.objects.filter(email__iexact=sent_to)
            if profiles.exists():
                user = profiles.first().user
                user_name = profiles.first().full_name or profiles.first().name or user.username
            else:
                users = User.objects.filter(email__iexact=sent_to)
                if users.exists():
                    user = users.first()
                    user_name = user.username
        else:
            # Check if valid phone pattern (10 digits)
            if not re.match(r'^[0-9]{10}$', sent_to):
                return JsonResponse({'success': False, 'message': 'Please enter a valid 10-digit phone number.'}, status=400)
            
            profiles = Profile.objects.filter(phone=sent_to)
            if profiles.exists():
                user = profiles.first().user
                user_name = profiles.first().full_name or profiles.first().name or user.username
    except Exception as e:
        logger.error(f"Error checking user existence during reset request: {str(e)}")
        return JsonResponse({'success': False, 'message': 'An unexpected error occurred. Please try again.'}, status=500)
    
    # 3. Security: Prevent Email/Phone enumeration.
    # If the user doesn't exist, we return a mock success response so attackers can't guess registered users.
    if user is None:
        logger.info(f"Password reset requested for unregistered {method}: '{sent_to}' - returning generic success to prevent enumeration.")
        # Simulate slight delay to prevent timing attacks
        import time
        time.sleep(0.3)
        return JsonResponse({'success': True, 'message': 'Verification code sent successfully!'})
        
    # 4. Generate random secure 6-digit OTP
    otp_code = ''.join(secrets.choice(string.digits) for _ in range(6))
    expires_at = timezone.now() + timedelta(minutes=10)
    
    # 5. Save to database
    try:
        otp_record = PasswordResetOTP.objects.create(
            user=user,
            otp_code=otp_code,
            method=method,
            sent_to=sent_to,
            expires_at=expires_at,
            ip_address=ip_address
        )
        logger.info(f"Successfully generated OTP for User: {user.username} via {method}")
    except Exception as e:
        logger.error(f"Failed to create OTP database record: {str(e)}")
        return JsonResponse({'success': False, 'message': 'Failed to initiate password reset.'}, status=500)
        
    # 6. Send the verification code
    success = False
    error_message = "Failed to send verification code."
    
    if method == 'email':
        try:
            notify_password_reset_otp(user, otp_code, sent_to)
            success = True
            logger.info(f"Real reset email successfully queued for {sent_to}")
        except Exception as e:
            logger.error(f"SMTP Email Delivery Failed for {sent_to}: {str(e)}")
            error_message = "Unable to send reset email. Please contact support or try again later."
    else:
        # SMS OTP via Twilio
        try:
            account_sid = settings.TWILIO_ACCOUNT_SID
            auth_token = settings.TWILIO_AUTH_TOKEN
            twilio_phone = settings.TWILIO_PHONE_NUMBER
            
            if not account_sid or not auth_token or not twilio_phone:
                logger.error("Twilio credentials are not configured in settings.py/.env")
                error_message = "SMS service is currently unavailable. Please use Email recovery."
            else:
                client = TwilioClient(account_sid, auth_token)
                to_phone = f"+91{sent_to}"
                message = client.messages.create(
                    body=f"Your SmartTender password reset verification code is: {otp_code}. Valid for 10 minutes. Do not share.",
                    from_=twilio_phone,
                    to=to_phone
                )
                success = True
                logger.info(f"Real SMS successfully sent via Twilio to {to_phone}, Message SID: {message.sid}")
        except Exception as e:
            logger.error(f"Twilio SMS Delivery Failed to {sent_to}: {str(e)}")
            error_message = "Unable to send SMS verification code. Please check your number or try Email recovery."
            
    if success:
        return JsonResponse({'success': True, 'message': 'Verification code sent successfully!'})
    else:
        otp_record.delete()
        return JsonResponse({'success': False, 'message': error_message}, status=500)


@require_POST
def forgot_password_verify(request):
    """
    Step 2: Verify OTP code and reset user's password securely with hashing.
    """
    method = request.POST.get('method', 'email')
    sent_to = request.POST.get('sent_to', '').strip()
    otp_code = request.POST.get('otp_code', '').strip()
    new_password = request.POST.get('new_password', '')
    confirm_password = request.POST.get('confirm_password', '')
    
    if not sent_to or not otp_code:
        return JsonResponse({'success': False, 'message': 'Missing email/phone or verification code.'}, status=400)
        
    if not new_password or not confirm_password:
        return JsonResponse({'success': False, 'message': 'Please enter both password fields.'}, status=400)
        
    if new_password != confirm_password:
        return JsonResponse({'success': False, 'message': 'Passwords do not match.'}, status=400)
        
    # 1. Validate Password Strength (Min length 8, contains letters and numbers)
    if len(new_password) < 8:
        return JsonResponse({'success': False, 'message': 'Password must be at least 8 characters long.'}, status=400)
        
    if not re.search(r"[A-Za-z]", new_password) or not re.search(r"[0-9]", new_password):
        return JsonResponse({'success': False, 'message': 'Password must contain both letters and numbers.'}, status=400)
        
    # 2. Look up latest unused active OTP
    try:
        otp_record = PasswordResetOTP.objects.filter(
            sent_to=sent_to,
            method=method,
            is_verified=False,
            expires_at__gt=timezone.now()
        ).order_by('-created_at').first()
    except Exception as e:
        logger.error(f"Error fetching OTP record: {str(e)}")
        return JsonResponse({'success': False, 'message': 'An error occurred during verification.'}, status=500)
        
    if not otp_record:
        return JsonResponse({'success': False, 'message': 'Invalid or expired verification code. Please request a new one.'}, status=400)
        
    # 3. Brute Force Protection: Max 5 attempts
    if otp_record.attempts >= 5:
        logger.warning(f"Brute force attempt blocked for {sent_to} (OTP ID {otp_record.id})")
        return JsonResponse({'success': False, 'message': 'Maximum verification attempts exceeded. Please request a new code.'}, status=400)
        
    # Increment attempts
    otp_record.attempts += 1
    otp_record.save()
    
    # 4. Check OTP match
    if otp_record.otp_code != otp_code:
        remaining = 5 - otp_record.attempts
        return JsonResponse({'success': False, 'message': f'Incorrect verification code. {remaining} attempts remaining.'}, status=400)
        
    # 5. OTP matches and is active! Reset User Password securely
    try:
        user = otp_record.user
        user.set_password(new_password)
        user.save()
        
        # Mark OTP as verified to prevent reuse
        otp_record.is_verified = True
        otp_record.save()
        
        # Delete all other active OTPs for this user to clean up
        PasswordResetOTP.objects.filter(user=user, is_verified=False).delete()
        
        if method == 'email':
            notify_password_reset_confirm(user, sent_to)
        
        logger.info(f"Successfully reset password for user: {user.username} via {method}")
        return JsonResponse({'success': True, 'message': 'Password reset successful! You can now log in.'})
    except Exception as e:
        logger.error(f"Failed to reset user password: {str(e)}")
        return JsonResponse({'success': False, 'message': 'Failed to update password. Please try again.'}, status=500)


# --- ADDITIONAL FEATURE VIEWS & HELPER FUNCTIONS ---

def check_expired_tenders():
    """Automatically update status of all expired paid tenders to Closed"""
    Tender.objects.filter(
        payments__payment_status=Payment.STATUS_SUCCESS,
        status='Active',
        deadline__lt=date.today()
    ).distinct().update(status='Closed')


@login_required
def withdraw_bid(request, bid_id):
    if request.method == 'POST':
        try:
            profile = request.user.profile
        except Exception:
            return redirect('/')
            
        if profile.role != 'contractor':
            messages.error(request, "Only contractors can withdraw bids.")
            return redirect('/')
            
        bid = get_object_or_404(Bid, id=bid_id, contractor_profile=profile)
        tender = bid.tender
        
        if tender.deadline < date.today():
            messages.error(request, "You cannot withdraw your bid after the tender deadline has passed.")
            return redirect('my_bids')
            
        if tender.status == 'Closed' or _get_tender_winner_profile(tender):
            messages.error(request, "You cannot withdraw your bid after the winner has been selected or tender is closed.")
            return redirect('my_bids')
            
        bid.delete()
        messages.success(request, "Your bid has been successfully withdrawn.")
        return redirect('my_bids')
        
    return redirect('my_bids')


@login_required
def org_update_profile(request):
    try:
        profile = request.user.profile
    except Exception:
        return redirect('/')
        
    if profile.role != 'organization':
        return redirect('/')
        
    if request.method == 'POST':
        profile.org_name = request.POST.get('org_name', profile.org_name)
        profile.address = request.POST.get('address', profile.address)
        profile.email = request.POST.get('email', profile.email)
        profile.phone = request.POST.get('phone', profile.phone)
        profile.save()
        
    return redirect('org_dashboard')


def notify_contractors_new_tender(tender):
    contractors = Profile.objects.filter(role='contractor').select_related('user')
    recipient_list = [c.email for c in contractors if c.email]
    if not recipient_list:
        return
    subject = f"New Tender Published: {tender.title}"
    message = (
        f"Hello,\n\n"
        f"A new tender has been published on the Smart Tender System:\n\n"
        f"Title: {tender.title}\n"
        f"Organization: {tender.user.username}\n"
        f"Budget: ₹{tender.budget}\n"
        f"Deadline: {tender.deadline}\n"
        f"Location: {tender.location}\n\n"
        f"Log in to your dashboard to view the details and place a bid.\n\n"
        f"Best regards,\n"
        f"Smart Tender Team"
    )
    try:
        send_mail(
            subject,
            message,
            settings.DEFAULT_FROM_EMAIL or 'no-reply@smarttender.com',
            recipient_list,
            fail_silently=True
        )
    except Exception as e:
        logger.exception("Failed to send new tender email notifications.")


def notify_tender_selection(tender, winner_profile):
    # 1. Notify the winner
    if winner_profile.email:
        winner_subject = f"Congratulations! You won the Tender: {tender.title}"
        winner_message = (
            f"Hello {winner_profile.name or winner_profile.user.username},\n\n"
            f"Your bid for the tender '{tender.title}' published by '{tender.user.username}' has been ACCEPTED!\n\n"
            f"Log in to your dashboard to start the project and communicate with the organization.\n\n"
            f"Best regards,\n"
            f"Smart Tender Team"
        )
        try:
            send_mail(
                winner_subject,
                winner_message,
                settings.DEFAULT_FROM_EMAIL or 'no-reply@smarttender.com',
                [winner_profile.email],
                fail_silently=True
            )
        except Exception:
            logger.exception("Failed to send winner email notification.")

    # 2. Notify the other bidders
    other_bids = Bid.objects.filter(tender=tender).exclude(contractor_profile=winner_profile)
    other_emails = list(set([b.contractor_profile.email for b in other_bids if b.contractor_profile and b.contractor_profile.email]))
    if other_emails:
        rejection_subject = f"Tender Update: {tender.title}"
        rejection_message = (
            f"Hello,\n\n"
            f"Thank you for submitting your bid for the tender '{tender.title}' published by '{tender.user.username}'.\n\n"
            f"The organization has selected another contractor for this project, and the bidding is now closed.\n\n"
            f"We encourage you to search and bid for other available tenders on the platform.\n\n"
            f"Best regards,\n"
            f"Smart Tender Team"
        )
        try:
            send_mail(
                rejection_subject,
                rejection_message,
                settings.DEFAULT_FROM_EMAIL or 'no-reply@smarttender.com',
                other_emails,
                fail_silently=True
            )
        except Exception:
            logger.exception("Failed to send rejection email notifications.")


def calculate_bid_scores(bids):
    if not bids:
        return []
        
    prices = [b.amount for b in bids]
    exps = [b.contractor_profile.experience or 0 for b in bids if b.contractor_profile]
    
    min_price = min(prices) if prices else 0
    max_price = max(prices) if prices else 0
    
    min_exp = min(exps) if exps else 0
    max_exp = max(exps) if exps else 0
    
    ranked_bids = []
    for b in bids:
        # Price (50%): lowest price gets 100, highest gets 0
        if max_price == min_price:
            price_score = 100.0
        else:
            price_score = ((max_price - b.amount) / (max_price - min_price)) * 100.0
            
        # Experience (25%): relative scaling
        exp = b.contractor_profile.experience or 0 if b.contractor_profile else 0
        if max_exp == min_exp:
            exp_score = 100.0 if max_exp > 0 else 0.0
        else:
            exp_score = ((exp - min_exp) / (max_exp - min_exp)) * 100.0
            
        # Rating (25%): normalized out of 5.0
        rating = b.contractor_profile.rating or 5.0 if b.contractor_profile else 5.0
        rating_score = (rating / 5.0) * 100.0
        
        # Calculate Smart Score
        score = (0.50 * price_score) + (0.25 * exp_score) + (0.25 * rating_score)
        
        b.smart_score = round(score, 2)
        ranked_bids.append(b)
        
    # Sort descending by smart score
    ranked_bids.sort(key=lambda x: x.smart_score, reverse=True)
    return ranked_bids


@login_required
def get_contractor_profile(request, profile_id):
    try:
        profile = Profile.objects.get(id=profile_id, role='contractor')
    except Profile.DoesNotExist:
        return JsonResponse({'error': 'Contractor profile not found'}, status=404)

    # Perform calculations
    tenders_participated = Bid.objects.filter(contractor_profile=profile).count()
    tenders_won = Winner.objects.filter(contractor_profile=profile).count()
    active_projects = Winner.objects.filter(contractor_profile=profile).exclude(project_status='Completed').count()
    completed_projects = Winner.objects.filter(contractor_profile=profile, project_status='Completed').count()
    
    win_rate = round((tenders_won / tenders_participated * 100), 1) if tenders_participated > 0 else 75.0
    
    # Average rating
    avg_rating = profile.rating or 5.0

    # Calculate Trust Score
    exp_score = min(profile.experience or 0, 15) # max 15 pts
    rating_score = avg_rating * 5 # max 25 pts
    proj_completed_score = min(completed_projects * 4, 20) # max 20 pts
    win_rate_score = (win_rate / 100) * 15 # max 15 pts
    
    # Profile completeness score (max 10 pts)
    completeness = 0
    if profile.email: completeness += 1.5
    if profile.phone: completeness += 1.5
    if profile.full_name: completeness += 1.5
    if profile.name: completeness += 1.5
    if profile.address: completeness += 1.5
    if profile.skills: completeness += 1.5
    if profile.profile_photo: completeness += 1.0
    profile_completeness_score = min(completeness, 10)

    # Bid document score (max 15 pts)
    bid_docs_count = BidDocument.objects.filter(bid__contractor_profile=profile).count()
    bid_docs_score = min(bid_docs_count * 2.5, 15)

    trust_score = int(exp_score + rating_score + proj_completed_score + win_rate_score + profile_completeness_score + bid_docs_score)
    trust_score = min(max(trust_score, 30), 100) # cap between 30 and 100

    if trust_score >= 90:
        risk_level = 'Excellent'
    elif trust_score >= 75:
        risk_level = 'Good'
    elif trust_score >= 50:
        risk_level = 'Moderate'
    else:
        risk_level = 'High Risk'

    # Prepare lists
    skills_list = [s.strip() for s in profile.skills.split(',') if s.strip()] if profile.skills else []
    
    docs_data = []

    def extract_bid_documents():
        bid_id = request.GET.get('bid_id')
        bids = Bid.objects.filter(contractor_profile=profile).prefetch_related('documents').order_by('-id')
        if bid_id:
            bids = bids.filter(id=bid_id)

        categories = [
            {'label': 'Supporting Documents', 'keys': ('supporting', 'document')},
        ]
        category_docs = {category['label']: [] for category in categories}
        fallback_slots = [category['label'] for category in categories]

        def choose_category(file_name):
            lower_name = file_name.lower()
            for category in categories:
                if any(key in lower_name for key in category['keys']):
                    return category['label']
            return next((label for label in fallback_slots if not category_docs[label]), None)

        def add_document(file_name, file_url, source_bid_id):
            clean_name = file_name.strip()
            clean_url = file_url.strip()
            if not clean_name or not clean_url or clean_url == '#':
                return

            target_label = choose_category(clean_name)
            if not target_label:
                return

            if any(doc['url'] == clean_url for doc in category_docs[target_label]):
                return

            category_docs[target_label].append({
                'name': clean_name,
                'url': clean_url,
                'bid_id': source_bid_id,
            })

        for bid in bids:
            for bid_doc in bid.documents.all():
                try:
                    file_url = bid_doc.file.url if bid_doc.file else '#'
                except Exception:
                    file_url = '#'
                add_document(bid_doc.document_name, file_url, bid.id)

            for line in (bid.proposal or '').splitlines():
                if '(Link:' not in line:
                    continue
                match = re.search(r'\d+\.\s+(.+?)\s+\(Link:\s+(.+)\)\s*$', line.strip())
                if match:
                    file_name, file_url = match.groups()
                else:
                    file_name, file_url = line.split('(Link:', 1)
                    file_name = re.sub(r'^\s*\d+\.\s*', '', file_name).strip()
                    file_url = file_url.rsplit(')', 1)[0].strip()

                clean_name = file_name.strip()
                clean_url = file_url.strip()
                add_document(clean_name, clean_url, bid.id)

        return [{'label': label, 'files': category_docs[label]} for label in category_docs]

    portfolio_data = []
    gallery_data = []

    # AI recommendation reasons (dynamic)
    reasons = [
        f"Highest Trust Score of {trust_score}/100 indicating very low business risk.",
        f"Maintains an exceptional rating of {avg_rating} ★ across completed projects.",
        f"Possesses extensive work experience of {profile.experience or 0} years in this category.",
        f"Verified documents are fully compliant (identity, company registration, and GST)."
    ]
    if completed_projects > 2:
        reasons.append(f"Successfully completed {completed_projects} projects in building and civil works.")

    profile_photo_url = 'https://images.unsplash.com/photo-1560250097-0b93528c311a?auto=format&fit=crop&w=200&q=80'
    company_logo_url = 'https://images.unsplash.com/photo-1549923746-c502d488b3ea?auto=format&fit=crop&w=200&q=80'

    data = {
        'id': profile.id,
        'full_name': profile.full_name or profile.name or profile.user.username,
        'company_name': profile.name or profile.org_name or f"{profile.full_name or profile.user.username} Builders",
        'email': profile.email or profile.user.email,
        'phone': profile.phone or 'Not Provided',
        'address': profile.address or 'India',
        'experience': profile.experience or 0,
        'skills': profile.skills,
        'skills_list': skills_list,
        'registration_date': profile.user.date_joined.strftime('%d %b %Y'),
        'profile_photo_url': profile_photo_url,
        'company_logo_url': company_logo_url,
        'verification': {
            'identity': profile.identity_verified,
            'company': profile.company_verified,
            'gst': profile.gst_verified,
            'email': profile.email_verified,
            'phone': profile.phone_verified,
            'documents': profile.documents_verified,
        },
        'metrics': {
            'completed_projects': completed_projects,
            'tenders_participated': tenders_participated,
            'tenders_won': tenders_won,
            'success_rate': win_rate,
            'average_rating': avg_rating,
            'active_projects': active_projects,
        },
        'trust_score': trust_score,
        'risk_level': risk_level,
        'documents': docs_data,
        'bid_documents': extract_bid_documents(),
        'portfolio': portfolio_data,
        'gallery': gallery_data,
        'reasons': reasons
    }
    return JsonResponse(data)


