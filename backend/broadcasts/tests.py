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

    def test_check_out_enqueues_duration_and_today_results(self):
        player = self.make_player(1)
        checked_out_at = timezone.make_aware(datetime(2026, 9, 25, 12, 0))
        visit = VenueVisit.objects.get(player=player, checked_out_at__isnull=True)
        visit.checked_in_at = checked_out_at - timedelta(hours=2, minutes=7)
        visit.save(update_fields=("checked_in_at", "updated_at"))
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

    def test_failed_ack_requeues_with_backoff(self):
        self.authorize()
        claim = self.client.post(reverse("bot-message-claim"), {}, format="json")
        before_ack = timezone.now()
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
        self.assertEqual(self.message.status, BroadcastMessage.Status.PENDING)
        self.assertGreater(self.message.available_at, before_ack)
        self.assertEqual(self.message.last_error, "微信窗口不可用")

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
