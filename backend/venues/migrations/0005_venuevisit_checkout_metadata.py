import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


def mark_existing_checkouts_as_qr(apps, schema_editor):
    VenueVisit = apps.get_model("venues", "VenueVisit")
    VenueVisit.objects.filter(checked_out_at__isnull=False).update(
        checkout_method="QR_CODE"
    )


class Migration(migrations.Migration):
    dependencies = [
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
        ("venues", "0004_venue_check_in_qr_version_venue_check_out_qr_version_and_more"),
    ]

    operations = [
        migrations.AddField(
            model_name="venuevisit",
            name="checked_out_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="checked_out_venue_visits",
                to=settings.AUTH_USER_MODEL,
                verbose_name="出场操作人",
            ),
        ),
        migrations.AddField(
            model_name="venuevisit",
            name="checkout_method",
            field=models.CharField(
                blank=True,
                choices=[
                    ("QR_CODE", "扫码出场"),
                    ("MANUAL_ADMIN", "后台手动出场"),
                ],
                default="",
                max_length=20,
                verbose_name="出场方式",
            ),
        ),
        migrations.RunPython(
            mark_existing_checkouts_as_qr,
            reverse_code=migrations.RunPython.noop,
        ),
    ]
