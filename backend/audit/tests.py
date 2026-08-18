from django.test import TestCase

from accounts.models import Player, User
from audit.models import AuditLog
from audit.services import record_admin_change
from venues.models import Venue


class AuditServiceTests(TestCase):
    def test_records_phone_rebind_values(self):
        venue = Venue.objects.create(
            name="成都店",
            code="chengdu",
        )
        actor = User.objects.create_user(username="staff", venue=venue)
        player = Player.objects.create(
            player_id="player_01",
            phone="13800000001",
            current_venue=venue,
        )
        before = Player.objects.get(pk=player.pk)
        player.phone = "13800000002"
        player.save()

        record_admin_change(
            actor=actor,
            obj=player,
            before=before,
            changed_fields=("phone",),
            action=AuditLog.Action.PHONE_REBIND,
            venue=venue,
            player=player,
        )

        log = AuditLog.objects.get()
        self.assertEqual(log.changes["phone"]["old"], "13800000001")
        self.assertEqual(log.changes["phone"]["new"], "13800000002")
