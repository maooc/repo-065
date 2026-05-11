from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('sync', '0002_device_sync_fields'),
    ]

    operations = [
        migrations.AlterField(
            model_name='workspace',
            name='name',
            field=models.CharField(max_length=255, unique=True),
        ),
        migrations.AddIndex(
            model_name='workspace',
            index=models.Index(fields=['name'], name='workspace_name_idx'),
        ),
    ]
