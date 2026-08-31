from django.conf import settings
from django.db import migrations, models
import django.db.models.deletion
import django.utils.timezone


def forwards_copy_tender_data(apps, schema_editor):
    Tender = apps.get_model('tender_app', 'Tender')
    Bid = apps.get_model('tender_app', 'Bid')
    Payment = apps.get_model('tender_app', 'Payment')
    Winner = apps.get_model('tender_app', 'Winner')

    for tender in Tender.objects.all().iterator():
        Payment.objects.create(
            tender_id=tender.id,
            user_id=tender.user_id,
            amount=150,
            payment_status='SUCCESS' if tender.is_paid else 'PENDING',
            razorpay_order_id=tender.razorpay_order_id,
            razorpay_payment_id=tender.razorpay_payment_id,
            payment_date=tender.payment_date,
            payment_method=tender.payment_method,
        )

        if tender.winner_id:
            winning_bid = (
                Bid.objects.filter(tender_id=tender.id, contractor_profile_id=tender.winner_id)
                .order_by('amount', 'id')
                .first()
            )
            Winner.objects.create(
                tender_id=tender.id,
                contractor_profile_id=tender.winner_id,
                winning_bid_amount=winning_bid.amount if winning_bid else None,
                selection_date=tender.updated_at or tender.published_at or django.utils.timezone.now(),
                start_date=tender.start_date,
                expected_completion=tender.expected_completion,
                project_status=tender.project_status or 'Not Started',
                feedback=tender.feedback or '',
                rating=tender.rating,
            )


def backwards_restore_tender_data(apps, schema_editor):
    Tender = apps.get_model('tender_app', 'Tender')
    Payment = apps.get_model('tender_app', 'Payment')
    Winner = apps.get_model('tender_app', 'Winner')

    for tender in Tender.objects.all().iterator():
        payment = (
            Payment.objects.filter(tender_id=tender.id)
            .order_by('-payment_date', '-created_at', '-id')
            .first()
        )
        if payment:
            tender.is_paid = payment.payment_status == 'SUCCESS'
            tender.razorpay_order_id = payment.razorpay_order_id
            tender.razorpay_payment_id = payment.razorpay_payment_id
            tender.payment_date = payment.payment_date
            tender.payment_method = payment.payment_method

        winner = Winner.objects.filter(tender_id=tender.id).order_by('-selection_date', '-id').first()
        if winner:
            tender.winner_id = winner.contractor_profile_id
            tender.start_date = winner.start_date
            tender.expected_completion = winner.expected_completion
            tender.project_status = winner.project_status
            tender.feedback = winner.feedback
            tender.rating = winner.rating
        tender.save()


class Migration(migrations.Migration):

    dependencies = [
        ('tender_app', '0012_profile_email_notifications_profile_industry_and_more'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name='Payment',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('amount', models.IntegerField(default=150)),
                ('payment_status', models.CharField(choices=[('PENDING', 'Pending'), ('SUCCESS', 'Success'), ('FAILED', 'Failed'), ('REFUNDED', 'Refunded')], default='PENDING', max_length=20)),
                ('razorpay_order_id', models.CharField(blank=True, max_length=100, null=True)),
                ('razorpay_payment_id', models.CharField(blank=True, max_length=100, null=True)),
                ('payment_date', models.DateTimeField(blank=True, null=True)),
                ('payment_method', models.CharField(blank=True, max_length=50, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('tender', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='payments', to='tender_app.tender')),
                ('user', models.ForeignKey(blank=True, null=True, on_delete=django.db.models.deletion.CASCADE, related_name='payments', to=settings.AUTH_USER_MODEL)),
            ],
            options={
                'ordering': ['-created_at', '-id'],
            },
        ),
        migrations.CreateModel(
            name='Winner',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('winning_bid_amount', models.IntegerField(blank=True, null=True)),
                ('selection_date', models.DateTimeField(default=django.utils.timezone.now)),
                ('start_date', models.DateField(blank=True, null=True)),
                ('expected_completion', models.DateField(blank=True, null=True)),
                ('project_status', models.CharField(choices=[('Not Started', 'Not Started'), ('In Progress', 'In Progress'), ('Completed', 'Completed'), ('Pending', 'Pending')], default='Not Started', max_length=20)),
                ('feedback', models.TextField(blank=True)),
                ('rating', models.IntegerField(blank=True, null=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('updated_at', models.DateTimeField(auto_now=True)),
                ('contractor_profile', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='won_tender_records', to='tender_app.profile')),
                ('tender', models.OneToOneField(on_delete=django.db.models.deletion.CASCADE, related_name='winner_detail', to='tender_app.tender')),
            ],
        ),
        migrations.RunPython(forwards_copy_tender_data, backwards_restore_tender_data),
        migrations.RemoveField(
            model_name='tender',
            name='expected_completion',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='feedback',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='is_paid',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='payment_date',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='payment_method',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='project_status',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='rating',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='razorpay_order_id',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='razorpay_payment_id',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='start_date',
        ),
        migrations.RemoveField(
            model_name='tender',
            name='winner',
        ),
    ]
