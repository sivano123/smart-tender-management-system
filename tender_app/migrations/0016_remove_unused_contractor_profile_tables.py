from django.db import migrations


class Migration(migrations.Migration):

    dependencies = [
        ('tender_app', '0015_biddocument'),
    ]

    operations = [
        migrations.DeleteModel(
            name='ContractorDocument',
        ),
        migrations.DeleteModel(
            name='ContractorGalleryImage',
        ),
        migrations.DeleteModel(
            name='ContractorPortfolio',
        ),
    ]
