from django.db import migrations, models


def copy_existing_language_to_whatsapp(apps, schema_editor):
    Recipient = apps.get_model("messaging", "Recipient")
    Recipient.objects.filter(language="sw").update(whatsapp_language="sw")


class Migration(migrations.Migration):

    dependencies = [
        ("messaging", "0002_locations_and_registration_state"),
    ]

    operations = [
        migrations.AddField(
            model_name="recipient",
            name="awaiting_language",
            field=models.BooleanField(default=False),
        ),
        migrations.AddField(
            model_name="recipient",
            name="whatsapp_language",
            field=models.CharField(
                choices=[
                    ("en", "English"),
                    ("sw", "Kiswahili"),
                    ("ar", "العربية"),
                    ("am", "አማርኛ"),
                    ("so", "Soomaali"),
                    ("om", "Afaan Oromoo"),
                ],
                default="en",
                max_length=8,
            ),
        ),
        migrations.RunPython(copy_existing_language_to_whatsapp, migrations.RunPython.noop),
    ]
