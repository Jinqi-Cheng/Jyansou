from datetime import timedelta
from unittest.mock import patch

from django.core.exceptions import ValidationError as DjangoValidationError
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from accounts.models import Player, User
from audit.models import AuditLog
from matches.models import Match, MatchParticipant
from venues.models import Venue, VenueVisit
from venues.qr_codes import CHECK_IN, CHECK_OUT, create_attendance_qr_code
from venues.serializers import VenueVisitSerializer
from venues.services import check_in_player, check_out_player, manual_check_out_visit


class VenueModelTests(TestCase):
    def test_code_is_not_user_editable(self):
        self.assertFalse(Venue._meta.get_field("code").editable)

    def test_code_is_generated_and_unique(self):
        first = Venue.objects.create(name="自动编号一店")
        second = Venue.objects.create(name="自动编号二店")

        self.assertRegex(first.code, r"^GM-V-[0-9A-F]{32}$")
        self.assertRegex(second.code, r"^GM-V-[0-9A-F]{32}$")
        self.assertNotEqual(first.code, second.code)

    def test_code_does_not_change_when_venue_name_changes(self):
        venue = Venue.objects.create(name="改名前")
        original_code = venue.code

        venue.name = "改名后"
        venue.save()

        self.assertEqual(venue.code, original_code)


class VenueAttendanceTests(TestCase):
    def setUp(self):
        self.venue = Venue.objects.create(name="入场测试店")
        self.other_venue = Venue.objects.create(name="其他测试店")
        self.player = Player.objects.create(
            player_id="入场测试玩家",
            phone="13800000001",
            current_venue=self.venue,
            status=Player.Status.ACTIVE,
        )

    def test_check_in_and_check_out_use_server_time_and_store_duration(self):
        checked_in_at = timezone.now()
        checked_out_at = checked_in_at + timedelta(hours=2, minutes=5, seconds=59)
        check_in_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_IN,
        )
        check_out_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_OUT,
        )

        with patch("venues.services.timezone.now", return_value=checked_in_at):
            visit = check_in_player(player=self.player, qr_code=check_in_code)
        with patch("venues.services.timezone.now", return_value=checked_out_at):
            visit = check_out_player(player=self.player, qr_code=check_out_code)

        self.assertEqual(visit.checked_in_at, checked_in_at)
        self.assertEqual(visit.checked_out_at, checked_out_at)
        self.assertEqual(visit.duration_minutes, 125)
        self.assertEqual(
            visit.checkout_method,
            VenueVisit.CheckoutMethod.QR_CODE,
        )
        self.assertIsNone(visit.checked_out_by)
        self.assertEqual(
            VenueVisitSerializer(visit).data["duration_display"],
            "02小时05分钟",
        )

    def test_check_in_locks_player_without_joining_nullable_current_venue(self):
        check_in_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_IN,
        )

        with CaptureQueriesContext(connection) as queries:
            check_in_player(player=self.player, qr_code=check_in_code)

        player_selects = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "accounts_player"' in query["sql"]
        ]
        self.assertTrue(player_selects)
        self.assertNotIn('JOIN "venues_venue"', player_selects[0])

    def test_regenerated_qr_code_invalidates_old_version(self):
        old_code = create_attendance_qr_code(venue=self.venue, action=CHECK_IN)
        self.venue.check_in_qr_version += 1
        self.venue.save(update_fields=("check_in_qr_version", "updated_at"))

        with self.assertRaises(ValidationError) as context:
            check_in_player(player=self.player, qr_code=old_code)

        self.assertIn("二维码无效", str(context.exception.detail))

    def test_exit_code_must_belong_to_checked_in_venue(self):
        visit = VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=timezone.now(),
        )
        wrong_code = create_attendance_qr_code(
            venue=self.other_venue,
            action=CHECK_OUT,
        )

        with self.assertRaises(ValidationError) as context:
            check_out_player(player=self.player, qr_code=wrong_code)

        self.assertIn("二维码无效", str(context.exception.detail))
        visit.refresh_from_db()
        self.assertIsNone(visit.checked_out_at)

    def test_checked_in_player_cannot_switch_current_venue(self):
        VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=timezone.now(),
        )
        self.player.current_venue = self.other_venue

        with self.assertRaises(DjangoValidationError) as context:
            self.player.full_clean()

        self.assertIn("已入场期间不能切换当前雀庄", str(context.exception))

    def test_player_in_active_match_cannot_check_out(self):
        VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=timezone.now(),
        )
        match = Match.objects.create(
            venue=self.venue,
            created_by=self.player,
        )
        MatchParticipant.objects.create(
            match=match,
            player=self.player,
            seat=MatchParticipant.Seat.EAST,
        )
        check_out_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_OUT,
        )

        with self.assertRaises(ValidationError) as context:
            check_out_player(player=self.player, qr_code=check_out_code)

        self.assertIn(
            "玩家在对局内无法出场，请先结束当前对局",
            str(context.exception.detail),
        )

    def test_manual_check_out_records_server_time_actor_method_and_audit_log(self):
        checked_in_at = timezone.now() - timedelta(minutes=42, seconds=59)
        checked_out_at = checked_in_at + timedelta(minutes=42, seconds=59)
        visit = VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=checked_in_at,
        )
        actor = User.objects.create_superuser(
            username="platform-admin",
            password="test-password",
        )

        with patch("venues.services.timezone.now", return_value=checked_out_at):
            result = manual_check_out_visit(visit_id=visit.pk, actor=actor)

        self.assertEqual(result.checked_out_at, checked_out_at)
        self.assertEqual(result.duration_minutes, 42)
        self.assertEqual(
            result.checkout_method,
            VenueVisit.CheckoutMethod.MANUAL_ADMIN,
        )
        self.assertEqual(result.checked_out_by, actor)
        audit_log = AuditLog.objects.get(
            action=AuditLog.Action.MANUAL_CHECK_OUT,
            object_type="VenueVisit",
            object_id=str(visit.pk),
        )
        self.assertEqual(audit_log.actor, actor)
        self.assertEqual(audit_log.venue, self.venue)
        self.assertEqual(audit_log.player, self.player)
        self.assertEqual(audit_log.changes["duration_minutes"], 42)

    def test_manual_check_out_rejects_player_in_active_match(self):
        visit = VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=timezone.now(),
        )
        match = Match.objects.create(venue=self.venue, created_by=self.player)
        MatchParticipant.objects.create(
            match=match,
            player=self.player,
            seat=MatchParticipant.Seat.EAST,
        )
        actor = User.objects.create_superuser(
            username="platform-admin",
            password="test-password",
        )

        with self.assertRaises(ValidationError) as context:
            manual_check_out_visit(visit_id=visit.pk, actor=actor)

        self.assertIn(
            "玩家在对局内无法出场，请先结束当前对局",
            str(context.exception.detail),
        )
        visit.refresh_from_db()
        self.assertTrue(visit.is_checked_in)


class VenueVisitAdminTests(TestCase):
    def setUp(self):
        self.venue = Venue.objects.create(name="后台出场测试店")
        self.other_venue = Venue.objects.create(name="后台出场其他店")
        self.player = Player.objects.create(
            player_id="后台出场玩家",
            phone="13800000002",
            current_venue=self.venue,
            status=Player.Status.ACTIVE,
        )
        self.visit = VenueVisit.objects.create(
            venue=self.venue,
            player=self.player,
            checked_in_at=timezone.now() - timedelta(minutes=30),
        )
        self.platform_admin = User.objects.create_superuser(
            username="platform-admin",
            password="test-password",
        )
        self.venue_staff = User.objects.create_user(
            username="venue-staff",
            password="test-password",
            is_staff=True,
            venue=self.venue,
        )

    def test_platform_admin_can_confirm_manual_check_out(self):
        self.client.force_login(self.platform_admin)
        url = reverse(
            "platform_admin:venues_venuevisit_manual_checkout",
            args=(self.visit.pk,),
        )

        confirmation = self.client.get(url)
        response = self.client.post(url)

        self.assertEqual(confirmation.status_code, 200)
        self.assertContains(confirmation, "确认手动出场")
        self.assertRedirects(
            response,
            reverse("platform_admin:venues_venuevisit_changelist"),
        )
        self.visit.refresh_from_db()
        self.assertFalse(self.visit.is_checked_in)
        self.assertEqual(self.visit.checked_out_by, self.platform_admin)

    def test_venue_staff_can_only_manual_check_out_own_venue(self):
        other_player = Player.objects.create(
            player_id="其他店玩家",
            phone="13800000003",
            current_venue=self.other_venue,
            status=Player.Status.ACTIVE,
        )
        other_visit = VenueVisit.objects.create(
            venue=self.other_venue,
            player=other_player,
            checked_in_at=timezone.now(),
        )
        self.client.force_login(self.venue_staff)
        own_url = reverse(
            "venue_admin:venues_venuevisit_manual_checkout",
            args=(self.visit.pk,),
        )
        other_url = reverse(
            "venue_admin:venues_venuevisit_manual_checkout",
            args=(other_visit.pk,),
        )

        own_response = self.client.post(own_url)
        other_response = self.client.post(other_url)

        self.assertRedirects(
            own_response,
            reverse("venue_admin:venues_venuevisit_changelist"),
        )
        self.assertEqual(other_response.status_code, 403)
        self.visit.refresh_from_db()
        other_visit.refresh_from_db()
        self.assertEqual(self.visit.checked_out_by, self.venue_staff)
        self.assertTrue(other_visit.is_checked_in)
