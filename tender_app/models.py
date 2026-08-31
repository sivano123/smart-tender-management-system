from django.db import models
from django.contrib.auth.models import User
from django.utils import timezone

class Tender(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True)
    title = models.CharField(max_length=200)
    description = models.TextField()
    budget = models.IntegerField()
    deadline = models.DateField()
    location = models.CharField(max_length=200, null=True, blank=True)
    state = models.CharField(max_length=100, null=True, blank=True)
    published_at = models.DateTimeField(auto_now_add=True, null=True)
    updated_at = models.DateTimeField(auto_now=True, null=True)
    status = models.CharField(max_length=20, default='Active')
    
    # New fields: category and optional PDF document upload
    CATEGORY_CHOICES = (
        ('IT', 'IT'),
        ('Construction', 'Construction'),
        ('Electrical', 'Electrical'),
        ('Services', 'Services'),
        ('Others', 'Others'),
    )
    category = models.CharField(max_length=50, choices=CATEGORY_CHOICES, default='Others')
    document = models.FileField(upload_to='tender_documents/', null=True, blank=True)

    # Notification/reminder tracking fields must stay in the model because
    # migration 0012 added them as non-null database columns.
    industry = models.CharField(max_length=100, default='General', null=True, blank=True)
    tender_type = models.CharField(max_length=100, default='Public', null=True, blank=True)
    reminder_24h_sent = models.BooleanField(default=False)
    reminder_3days_sent = models.BooleanField(default=False)
    reminder_7days_sent = models.BooleanField(default=False)

    def __str__(self):
        return self.title

    @property
    def latest_payment(self):
        return self.payments.order_by('-created_at', '-id').first()

    @property
    def is_paid(self):
        payment = self.latest_payment
        return bool(payment and payment.payment_status == Payment.STATUS_SUCCESS)

    @property
    def razorpay_order_id(self):
        payment = self.latest_payment
        return payment.razorpay_order_id if payment else None

    @property
    def razorpay_payment_id(self):
        payment = self.latest_payment
        return payment.razorpay_payment_id if payment else None

    @property
    def payment_date(self):
        payment = self.latest_payment
        return payment.payment_date if payment else None

    @property
    def payment_method(self):
        payment = self.latest_payment
        return payment.payment_method if payment else None

    @property
    def winner_record(self):
        return getattr(self, 'winner_detail', None)

    @property
    def winner(self):
        winner = self.winner_record
        return winner.contractor_profile if winner else None

    @property
    def winner_id(self):
        winner = self.winner_record
        return winner.contractor_profile_id if winner else None

    @property
    def project_status(self):
        winner = self.winner_record
        return winner.project_status if winner else 'Not Started'

    @property
    def start_date(self):
        winner = self.winner_record
        return winner.start_date if winner else None

    @property
    def expected_completion(self):
        winner = self.winner_record
        return winner.expected_completion if winner else None

    @property
    def rating(self):
        winner = self.winner_record
        return winner.rating if winner else None

    @property
    def feedback(self):
        winner = self.winner_record
        return winner.feedback if winner else ''


class Payment(models.Model):
    STATUS_PENDING = 'PENDING'
    STATUS_SUCCESS = 'SUCCESS'
    STATUS_FAILED = 'FAILED'
    STATUS_REFUNDED = 'REFUNDED'

    PAYMENT_STATUS_CHOICES = (
        (STATUS_PENDING, 'Pending'),
        (STATUS_SUCCESS, 'Success'),
        (STATUS_FAILED, 'Failed'),
        (STATUS_REFUNDED, 'Refunded'),
    )

    tender = models.ForeignKey(Tender, on_delete=models.CASCADE, related_name='payments')
    user = models.ForeignKey(User, on_delete=models.CASCADE, null=True, blank=True, related_name='payments')
    amount = models.IntegerField(default=150)
    payment_status = models.CharField(max_length=20, choices=PAYMENT_STATUS_CHOICES, default=STATUS_PENDING)
    razorpay_order_id = models.CharField(max_length=100, null=True, blank=True)
    razorpay_payment_id = models.CharField(max_length=100, null=True, blank=True)
    payment_date = models.DateTimeField(null=True, blank=True)
    payment_method = models.CharField(max_length=50, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ['-created_at', '-id']

    def __str__(self):
        return f"{self.tender.title} - {self.payment_status}"


class Winner(models.Model):
    PROJECT_STATUS_CHOICES = (
        ('Not Started', 'Not Started'),
        ('In Progress', 'In Progress'),
        ('Completed', 'Completed'),
        ('Pending', 'Pending'),
    )

    tender = models.OneToOneField(Tender, on_delete=models.CASCADE, related_name='winner_detail')
    contractor_profile = models.ForeignKey('Profile', on_delete=models.CASCADE, related_name='won_tender_records')
    winning_bid_amount = models.IntegerField(null=True, blank=True)
    selection_date = models.DateTimeField(default=timezone.now)
    start_date = models.DateField(null=True, blank=True)
    expected_completion = models.DateField(null=True, blank=True)
    project_status = models.CharField(max_length=20, choices=PROJECT_STATUS_CHOICES, default='Not Started')
    feedback = models.TextField(blank=True)
    rating = models.IntegerField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"{self.tender.title} - {self.contractor_profile}"


class Bid(models.Model):
    tender = models.ForeignKey(Tender, on_delete=models.CASCADE)
    contractor_profile = models.ForeignKey('Profile', on_delete=models.CASCADE, null=True, blank=True)
    contractor_name = models.CharField(max_length=100)
    amount = models.IntegerField()
    proposal = models.TextField()

    def __str__(self):
        return self.contractor_name


# ✅ ADD THIS (don't remove above code)
class BidDocument(models.Model):
    bid = models.ForeignKey(Bid, on_delete=models.CASCADE, related_name='documents')
    document_name = models.CharField(max_length=255)
    file = models.FileField(upload_to='bid_documents/')
    uploaded_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.bid.contractor_name} - {self.document_name}"


class Profile(models.Model):
    ROLE_CHOICES = (
        ('user', 'User'),
        ('contractor', 'Contractor'),
        ('organization', 'Organization'),
    )

    user = models.OneToOneField(User, on_delete=models.CASCADE)
    role = models.CharField(max_length=20, choices=ROLE_CHOICES)

    email = models.EmailField()

    full_name = models.CharField(max_length=100, blank=True)
    phone = models.CharField(max_length=15, blank=True)

    name = models.CharField(max_length=100, blank=True)
    experience = models.IntegerField(default=0, null=True, blank=True)
    rating = models.FloatField(default=5.0, null=True, blank=True)
    skills = models.TextField(blank=True)

    org_name = models.CharField(max_length=150, blank=True)
    address = models.TextField(blank=True)

    # Preference fields added by migration 0012; defaults keep existing profile
    # creation and notification settings safe when values are not submitted.
    email_notifications = models.BooleanField(default=True)
    pref_tender_alerts = models.BooleanField(default=True)
    pref_bid_updates = models.BooleanField(default=True)
    pref_payment_updates = models.BooleanField(default=True)
    pref_deadline_reminders = models.BooleanField(default=True)
    industry = models.CharField(max_length=100, default='General', blank=True)
    tender_type = models.CharField(max_length=100, default='Public', blank=True)

    # Verification and Profile Photo/Logo fields
    identity_verified = models.BooleanField(default=False)
    company_verified = models.BooleanField(default=False)
    gst_verified = models.BooleanField(default=False)
    email_verified = models.BooleanField(default=False)
    phone_verified = models.BooleanField(default=False)
    documents_verified = models.BooleanField(default=False)
    profile_photo = models.FileField(upload_to='profile_photos/', null=True, blank=True)
    company_logo = models.FileField(upload_to='company_logos/', null=True, blank=True)

    def __str__(self):
        return self.user.username


class ChatMessage(models.Model):
    tender = models.ForeignKey(Tender, on_delete=models.CASCADE, related_name='messages')
    sender = models.ForeignKey(User, on_delete=models.CASCADE, related_name='sent_messages')
    receiver = models.ForeignKey(User, on_delete=models.CASCADE, related_name='received_messages')
    content = models.TextField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['timestamp']

    def __str__(self):
        return f"From {self.sender.username} to {self.receiver.username} regarding {self.tender.title}"

class PasswordResetOTP(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='password_otps')
    otp_code = models.CharField(max_length=6)
    method = models.CharField(max_length=10) # 'email' or 'sms'
    sent_to = models.CharField(max_length=150)
    created_at = models.DateTimeField(auto_now_add=True)
    expires_at = models.DateTimeField()
    is_verified = models.BooleanField(default=False)
    attempts = models.IntegerField(default=0)
    ip_address = models.GenericIPAddressField(null=True, blank=True)

    def __str__(self):
        return f"OTP {self.otp_code} for {self.user.username} via {self.method}"


class NotificationHistory(models.Model):
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name='notifications')
    notification_type = models.CharField(max_length=50)
    subject = models.CharField(max_length=200)
    recipient = models.EmailField()
    sent_date = models.DateTimeField(auto_now_add=True)
    delivery_status = models.CharField(max_length=20, default='Sent')
    error_message = models.TextField(null=True, blank=True)

    def __str__(self):
        return f"{self.notification_type} notification to {self.recipient}"
