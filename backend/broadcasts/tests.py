from datetime import datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from django.db import transaction
from django.core.exceptions import ValidationError as DjangoValidationError
from django.test import TestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Player
from broadcasts.models import BroadcastMessage
from broadcasts.services import enqueue_message
from matches.models import Match, MatchParticipant
from matches.services import create_match, submit_scores
from ratings.services import initialize_player_with_defaults
from venues.models import Venue, VenueVisit
from venues.qr_codes import CHECK_IN, CHECK_OUT, create_attendance_qr_code
from venues.services import check_in_player, check_out_player


class BroadcastEventTests(TestCase):
    def setUp(self):
        self.venue = Venue.objects.create(
            name="Bot 测试店",
            wechat_bot_enabled=True,
            wechat_group_name="Bot 测试群",
        )

    def make_player(self, index, *, checked_in=True):
        player = Player.objects.create(
            player_id=f"bot_player_{index}",
            phone=f"1390000{index:04d}",
            current_venue=self.venue,
            status=Player.Status.ACTIVE,
        )
        initialize_player_with_defaults(player)
        if checked_in:
            VenueVisit.objects.create(
                venue=self.venue,
                player=player,
                checked_in_at=timezone.now() - timedelta(hours=1),
            )
        return player

    def test_enabled_venue_requires_group_target(self):
        venue = Venue(name="未绑定群", wechat_bot_enabled=True)

        with self.assertRaises(DjangoValidationError):
            venue.full_clean()

    def test_disabled_venue_does_not_enqueue(self):
        self.venue.wechat_bot_enabled = False
        self.venue.save(update_fields=("wechat_bot_enabled", "updated_at"))
        player = self.make_player(1, checked_in=False)

        check_in_player(
            player=player,
            qr_code=create_attendance_qr_code(venue=self.venue, action=CHECK_IN),
        )

        self.assertFalse(BroadcastMessage.objects.exists())

    def test_check_in_enqueues_message(self):
        self.make_player(1)
        player = self.make_player(2, checked_in=False)

        check_in_player(
            player=player,
            qr_code=create_attendance_qr_code(venue=self.venue, action=CHECK_IN),
        )

        message = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.CHECK_IN
        )
        self.assertEqual(message.target_group, "Bot 测试群")
        self.assertEqual(message.content, "【bot_player_2】来了！")

    def test_check_out_uses_only_current_visit_duration_and_results(self):
        player = self.make_player(1)
        checked_out_at = timezone.make_aware(datetime(2026, 9, 25, 12, 0))
        visit = VenueVisit.objects.get(player=player, checked_out_at__isnull=True)
        visit.checked_in_at = checked_out_at - timedelta(hours=2, minutes=7)
        visit.save(update_fields=("checked_in_at", "updated_at"))
        VenueVisit.objects.create(
            venue=self.venue,
            player=player,
            checked_in_at=checked_out_at - timedelta(hours=5),
            checked_out_at=checked_out_at - timedelta(hours=4, minutes=30),
            duration_minutes=30,
        )
        earlier_match = Match.objects.create(
            venue=self.venue,
            created_by=player,
            status=Match.Status.COMPLETED,
            completed_at=checked_out_at - timedelta(hours=3),
            is_valid=True,
        )
        MatchParticipant.objects.create(
            match=earlier_match,
            player=player,
            seat=MatchParticipant.Seat.EAST,
            final_score=40000,
            rank=1,
            pt_delta=99,
            r_delta=Decimal("99.99"),
            is_active=False,
        )
        completed = Match.objects.create(
            venue=self.venue,
            created_by=player,
            status=Match.Status.COMPLETED,
            completed_at=checked_out_at - timedelta(minutes=20),
            is_valid=True,
        )
        MatchParticipant.objects.create(
            match=completed,
            player=player,
            seat=MatchParticipant.Seat.EAST,
            final_score=40000,
            rank=1,
            pt_delta=-15,
            r_delta=Decimal("10.25"),
            is_active=False,
        )

        with patch("venues.services.timezone.now", return_value=checked_out_at):
            check_out_player(
                player=player,
                qr_code=create_attendance_qr_code(venue=self.venue, action=CHECK_OUT),
            )

        message = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.CHECK_OUT
        )
        self.assertEqual(
            message.content,
            "\n".join(
                (
                    "【bot_player_1】离场！",
                    "今日到店时长：2小时07分钟",
                    "r值变化：+10.25",
                    "pt变化：-15",
                )
            ),
        )
        self.assertEqual(message.payload["visit_duration_minutes"], 127)
        self.assertEqual(message.payload["visit_r_change"], "10.25")
        self.assertEqual(message.payload["visit_pt_change"], -15)
        self.assertNotIn("today_visit_minutes", message.payload)

    def test_check_out_visit_interval_is_not_split_at_midnight(self):
        player = self.make_player(1)
        checked_out_at = timezone.make_aware(datetime(2026, 9, 25, 0, 21))
        visit = VenueVisit.objects.get(player=player, checked_out_at__isnull=True)
        visit.checked_in_at = checked_out_at - timedelta(hours=2, minutes=7)
        visit.save(update_fields=("checked_in_at", "updated_at"))
        completed = Match.objects.create(
            venue=self.venue,
            created_by=player,
            status=Match.Status.COMPLETED,
            completed_at=checked_out_at - timedelta(minutes=50),
            is_valid=True,
        )
        MatchParticipant.objects.create(
            match=completed,
            player=player,
            seat=MatchParticipant.Seat.EAST,
            final_score=30000,
            rank=2,
            pt_delta=7,
            r_delta=Decimal("-2.50"),
            is_active=False,
        )

        with patch("venues.services.timezone.now", return_value=checked_out_at):
            check_out_player(
                player=player,
                qr_code=create_attendance_qr_code(venue=self.venue, action=CHECK_OUT),
            )

        message = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.CHECK_OUT
        )
        self.assertEqual(
            message.content,
            "\n".join(
                (
                    "【bot_player_1】离场！",
                    "今日到店时长：2小时07分钟",
                    "r值变化：-2.50",
                    "pt变化：+7",
                )
            ),
        )

    def test_check_out_uses_full_multi_day_visit_interval(self):
        player = self.make_player(1)
        checked_out_at = timezone.make_aware(datetime(2026, 9, 28, 14, 42))
        checked_in_at = checked_out_at - timedelta(
            days=3,
            hours=4,
            minutes=12,
        )
        visit = VenueVisit.objects.get(player=player, checked_out_at__isnull=True)
        visit.checked_in_at = checked_in_at
        visit.save(update_fields=("checked_in_at", "updated_at"))
        other_venue = Venue.objects.create(name="其他雀庄")

        def record_result(
            *,
            completed_at,
            pt_delta,
            r_delta,
            venue=None,
            is_valid=True,
        ):
            match = Match.objects.create(
                venue=venue or self.venue,
                created_by=player,
                status=Match.Status.COMPLETED,
                completed_at=completed_at,
                is_valid=is_valid,
            )
            MatchParticipant.objects.create(
                match=match,
                player=player,
                seat=MatchParticipant.Seat.EAST,
                final_score=30000,
                rank=2,
                pt_delta=pt_delta,
                r_delta=Decimal(r_delta),
                is_active=False,
            )

        record_result(
            completed_at=checked_in_at + timedelta(days=1),
            pt_delta=10,
            r_delta="1.25",
        )
        record_result(
            completed_at=checked_out_at - timedelta(hours=1),
            pt_delta=-3,
            r_delta="-0.50",
        )
        record_result(
            completed_at=checked_in_at - timedelta(minutes=1),
            pt_delta=100,
            r_delta="100.00",
        )
        record_result(
            completed_at=checked_out_at + timedelta(minutes=1),
            pt_delta=100,
            r_delta="100.00",
        )
        record_result(
            completed_at=checked_in_at + timedelta(days=2),
            pt_delta=100,
            r_delta="100.00",
            is_valid=False,
        )
        record_result(
            completed_at=checked_in_at + timedelta(days=2),
            pt_delta=100,
            r_delta="100.00",
            venue=other_venue,
        )

        with patch("venues.services.timezone.now", return_value=checked_out_at):
            check_out_player(
                player=player,
                qr_code=create_attendance_qr_code(venue=self.venue, action=CHECK_OUT),
            )

        message = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.CHECK_OUT
        )
        self.assertEqual(
            message.content,
            "\n".join(
                (
                    "【bot_player_1】离场！",
                    "今日到店时长：76小时12分钟",
                    "r值变化：+0.75",
                    "pt变化：+7",
                )
            ),
        )
        self.assertEqual(message.payload["visit_duration_minutes"], 4572)
        self.assertEqual(message.payload["visit_r_change"], "0.75")
        self.assertEqual(message.payload["visit_pt_change"], 7)

    def test_multiple_same_day_visits_broadcast_each_pair_independently(self):
        player = self.make_player(1, checked_in=False)
        first_check_in = timezone.make_aware(datetime(2026, 9, 25, 9, 0))
        first_check_out = timezone.make_aware(datetime(2026, 9, 25, 10, 0))
        second_check_in = timezone.make_aware(datetime(2026, 9, 25, 13, 0))
        second_check_out = timezone.make_aware(datetime(2026, 9, 25, 15, 15))
        check_in_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_IN,
        )
        check_out_code = create_attendance_qr_code(
            venue=self.venue,
            action=CHECK_OUT,
        )

        with patch("venues.services.timezone.now", return_value=first_check_in):
            check_in_player(player=player, qr_code=check_in_code)
        first_match = Match.objects.create(
            venue=self.venue,
            created_by=player,
            status=Match.Status.COMPLETED,
            completed_at=first_check_in + timedelta(minutes=40),
            is_valid=True,
        )
        MatchParticipant.objects.create(
            match=first_match,
            player=player,
            seat=MatchParticipant.Seat.EAST,
            final_score=35000,
            rank=1,
            pt_delta=5,
            r_delta=Decimal("1.00"),
            is_active=False,
        )
        with patch("venues.services.timezone.now", return_value=first_check_out):
            check_out_player(player=player, qr_code=check_out_code)

        with patch("venues.services.timezone.now", return_value=second_check_in):
            check_in_player(player=player, qr_code=check_in_code)
        second_match = Match.objects.create(
            venue=self.venue,
            created_by=player,
            status=Match.Status.COMPLETED,
            completed_at=second_check_in + timedelta(hours=1, minutes=30),
            is_valid=True,
        )
        MatchParticipant.objects.create(
            match=second_match,
            player=player,
            seat=MatchParticipant.Seat.SOUTH,
            final_score=25000,
            rank=3,
            pt_delta=-2,
            r_delta=Decimal("-0.25"),
            is_active=False,
        )
        with patch("venues.services.timezone.now", return_value=second_check_out):
            check_out_player(player=player, qr_code=check_out_code)

        messages = list(
            BroadcastMessage.objects.filter(
                event_type=BroadcastMessage.EventType.CHECK_OUT
            ).order_by("created_at")
        )
        self.assertEqual(len(messages), 2)
        self.assertEqual(
            messages[0].content,
            "\n".join(
                (
                    "【bot_player_1】离场！",
                    "今日到店时长：1小时00分钟",
                    "r值变化：+1.00",
                    "pt变化：+5",
                )
            ),
        )
        self.assertEqual(
            messages[1].content,
            "\n".join(
                (
                    "【bot_player_1】离场！",
                    "今日到店时长：2小时15分钟",
                    "r值变化：-0.25",
                    "pt变化：-2",
                )
            ),
        )
        self.assertEqual(messages[0].payload["visit_duration_minutes"], 60)
        self.assertEqual(messages[0].payload["visit_pt_change"], 5)
        self.assertEqual(messages[1].payload["visit_duration_minutes"], 135)
        self.assertEqual(messages[1].payload["visit_pt_change"], -2)

    def test_match_start_uses_last_five_placements_oldest_to_newest(self):
        players = [self.make_player(index) for index in range(1, 5)]
        base_time = timezone.now() - timedelta(days=1)
        for index, rank in enumerate((1, 2, 3, 4, 1, 2)):
            old_match = Match.objects.create(
                venue=self.venue,
                created_by=players[0],
                status=Match.Status.COMPLETED,
                started_at=base_time + timedelta(minutes=index),
                completed_at=base_time + timedelta(minutes=index + 1),
                is_valid=True,
            )
            MatchParticipant.objects.create(
                match=old_match,
                player=players[0],
                seat=MatchParticipant.Seat.EAST,
                final_score=25000,
                rank=rank,
                is_active=False,
            )

        create_match(
            creator=players[0],
            player_ids=[player.player_id for player in players],
            automatic_seating=False,
            seats=dict(
                zip(
                    [player.player_id for player in players],
                    MatchParticipant.Seat.values,
                )
            ),
        )

        message = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.MATCH_STARTED
        )
        self.assertIn(
            "东：bot_player_1 · 新人\n（近期顺位：2-3-4-1-2）",
            message.content,
        )
        self.assertIn(
            "南：bot_player_2 · 新人\n（近期顺位：暂无）",
            message.content,
        )
        self.assertIn(
            "（近期顺位：2-3-4-1-2）\n\n南：",
            message.content,
        )

    def test_match_end_and_promotions_are_enqueued(self):
        players = [self.make_player(index) for index in range(1, 5)]
        promoted_profile = players[0].rating_profile
        promoted_profile.current_rank = "1级"
        promoted_profile.current_pt = 90
        promoted_profile.save(
            update_fields=("current_rank", "current_pt", "updated_at")
        )
        match = create_match(
            creator=players[0],
            player_ids=[player.player_id for player in players],
            automatic_seating=False,
            seats=dict(
                zip(
                    [player.player_id for player in players],
                    MatchParticipant.Seat.values,
                )
            ),
        )

        submit_scores(
            match_id=match.pk,
            submitted_by=players[0],
            scores=dict(
                zip(
                    [player.player_id for player in players],
                    (40000, 30000, 20000, 10000),
                )
            ),
        )

        ended = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.MATCH_ENDED
        )
        winner = MatchParticipant.objects.get(match=match, player=players[0])
        self.assertIn(
            f"1位：bot_player_1 · 40000点（+{winner.pt_delta}pt）",
            ended.content,
        )
        self.assertIn("pt）\n\n2位：", ended.content)
        promotion = BroadcastMessage.objects.get(
            event_type=BroadcastMessage.EventType.RANK_PROMOTION
        )
        match.refresh_from_db()
        expected_time = timezone.localtime(match.completed_at).strftime(
            "%Y年%m月%d日 %H时%M分"
        )
        self.assertEqual(
            promotion.content,
            f"{expected_time}\n恭喜【bot_player_1】荣升初段！",
        )

    def test_outbox_row_rolls_back_with_business_transaction(self):
        with self.assertRaisesMessage(RuntimeError, "rollback"):
            with transaction.atomic():
                enqueue_message(
                    venue=self.venue,
                    event_type=BroadcastMessage.EventType.CHECK_IN,
                    deduplication_key="rollback-test",
                    content="不应保留",
                )
                raise RuntimeError("rollback")

        self.assertFalse(
            BroadcastMessage.objects.filter(deduplication_key="rollback-test").exists()
        )


@override_settings(WECHAT_BOT_API_TOKEN="test-bot-token", WECHAT_BOT_LEASE_SECONDS=60)
class BroadcastApiTests(APITestCase):
    def setUp(self):
        self.venue = Venue.objects.create(name="Bot API 测试店")
        self.message = BroadcastMessage.objects.create(
            venue=self.venue,
            event_type=BroadcastMessage.EventType.CHECK_IN,
            deduplication_key="api-test",
            target_group="Bot 测试群",
            content="测试消息",
        )

    def authorize(self):
        self.client.credentials(HTTP_AUTHORIZATION="Bearer test-bot-token")

    def test_claim_requires_bot_token(self):
        response = self.client.post(reverse("bot-message-claim"), {}, format="json")
        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_claim_and_success_ack(self):
        self.authorize()
        claim = self.client.post(reverse("bot-message-claim"), {}, format="json")
        self.assertEqual(claim.status_code, status.HTTP_200_OK)
        self.assertEqual(claim.data["id"], str(self.message.pk))
        self.assertEqual(claim.data["target_group"], "Bot 测试群")

        ack = self.client.post(
            reverse("bot-message-ack", args=(self.message.pk,)),
            {
                "lease_token": claim.data["lease_token"],
                "success": True,
            },
            format="json",
        )
        self.assertEqual(ack.status_code, status.HTTP_200_OK)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SENT)
        self.assertIsNotNone(self.message.sent_at)

    def test_failed_ack_is_skipped_without_retry(self):
        self.authorize()
        claim = self.client.post(reverse("bot-message-claim"), {}, format="json")
        ack = self.client.post(
            reverse("bot-message-ack", args=(self.message.pk,)),
            {
                "lease_token": claim.data["lease_token"],
                "success": False,
                "error": "微信窗口不可用",
            },
            format="json",
        )

        self.assertEqual(ack.status_code, status.HTTP_200_OK)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SKIPPED)
        self.assertIsNone(self.message.sent_at)
        self.assertEqual(self.message.last_error, "微信窗口不可用")

    def test_resume_requires_authentication(self):
        response = self.client.post(reverse("bot-message-resume"), {}, format="json")
        self.assertEqual(response.status_code, 401)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.PENDING)

    def test_resume_skips_backlog_but_new_events_are_delivered(self):
        self.authorize()
        response = self.client.post(reverse("bot-message-resume"), {}, format="json")
        self.assertEqual(response.data, {"recovery_protocol": 1, "skipped": 1})
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SKIPPED)
        self.assertIsNone(self.message.sent_at)
        self.assertEqual(self.client.post(reverse("bot-message-claim"), {}, format="json").status_code, 204)
        fresh = BroadcastMessage.objects.create(
            venue=self.venue, event_type="CHECK_IN", deduplication_key="after-resume",
            target_group="Bot 测试群", content="新消息",
        )
        claim = self.client.post(reverse("bot-message-claim"), {}, format="json")
        self.assertEqual(claim.data["id"], str(fresh.pk))

    def test_resume_skips_inflight_and_delayed_messages(self):
        self.authorize()
        claim = self.client.post(reverse("bot-message-claim"), {}, format="json")
        delayed = BroadcastMessage.objects.create(
            venue=self.venue, event_type="CHECK_IN", deduplication_key="delayed",
            target_group="Bot 测试群", content="延迟消息",
            available_at=timezone.now() + timedelta(days=100),
        )
        response = self.client.post(reverse("bot-message-resume"), {}, format="json")
        self.assertEqual(response.data["skipped"], 2)
        for message in (self.message, delayed):
            message.refresh_from_db()
            self.assertEqual(message.status, BroadcastMessage.Status.SKIPPED)
            self.assertIsNone(message.lease_token)
        ack = self.client.post(reverse("bot-message-ack", args=(self.message.pk,)),
            {"lease_token": claim.data["lease_token"], "success": True}, format="json")
        self.assertEqual(ack.status_code, 409)

    def test_stale_pending_and_expired_lease_are_not_reclaimed(self):
        self.authorize()
        BroadcastMessage.objects.filter(pk=self.message.pk).update(
            created_at=timezone.now() - timedelta(minutes=2))
        self.assertEqual(self.client.post(reverse("bot-message-claim"), {}, format="json").status_code, 204)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SKIPPED)
        BroadcastMessage.objects.filter(pk=self.message.pk).update(
            status="PROCESSING", leased_until=timezone.now() - timedelta(seconds=1))
        self.assertEqual(self.client.post(reverse("bot-message-claim"), {}, format="json").status_code, 204)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SKIPPED)

    def test_resume_preserves_sent_history(self):
        self.authorize()
        BroadcastMessage.objects.filter(pk=self.message.pk).update(status="SENT", sent_at=timezone.now())
        response = self.client.post(reverse("bot-message-resume"), {}, format="json")
        self.assertEqual(response.data["skipped"], 0)
        self.message.refresh_from_db()
        self.assertEqual(self.message.status, BroadcastMessage.Status.SENT)

    def test_stale_lease_is_rejected(self):
        self.authorize()
        self.client.post(reverse("bot-message-claim"), {}, format="json")
        response = self.client.post(
            reverse("bot-message-ack", args=(self.message.pk,)),
            {
                "lease_token": "00000000-0000-0000-0000-000000000000",
                "success": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_409_CONFLICT)
