from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from decimal import Decimal
from unittest.mock import patch

from accounts.models import (
    LegacyPlayerRecord,
    Player,
    PlayerAccessToken,
    PlayerVenueMembership,
    User,
    WeChatIdentity,
    WeChatRegistrationSession,
)
from accounts.admin import PlayerVenueMembershipInline
from accounts.services import (
    confirm_legacy_player_claim,
)
from audit.models import AuditLog
from config.admin_sites import platform_admin_site, venue_admin_site
from matches.models import Match, MatchParticipant
from ratings.models import PlayerStatistics, RatingProfile, RatingTransaction
from venues.models import Venue


class PlayerModelTests(TestCase):
    def setUp(self):
        self.venue_a = Venue.objects.create(
            name="成都店",
            code="chengdu",
        )
        self.venue_b = Venue.objects.create(
            name="重庆店",
            code="chongqing",
        )

    def test_player_creation_builds_related_records(self):
        player = Player.objects.create(
            player_id="测试玩家_01",
            phone="13800000001",
            current_venue=self.venue_a,
        )

        self.assertTrue(
            PlayerVenueMembership.objects.filter(
                player=player,
                venue=self.venue_a,
            ).exists()
        )
        self.assertTrue(RatingProfile.objects.filter(player=player).exists())
        self.assertTrue(PlayerStatistics.objects.filter(player=player).exists())

    def test_switching_venue_keeps_both_memberships(self):
        player = Player.objects.create(
            player_id="测试玩家_02",
            current_venue=self.venue_a,
        )
        player.current_venue = self.venue_b
        player.save()

        self.assertEqual(player.venue_memberships.count(), 2)

    def test_player_id_validator_rejects_spaces(self):
        player = Player(player_id="不 合法", current_venue=self.venue_a)

        with self.assertRaises(ValidationError):
            player.full_clean()

    def test_player_model_accepts_legacy_eleven_digit_phone(self):
        player = Player(
            player_id="历史号码号码玩家",
            phone="11500009911",
            current_venue=self.venue_a,
        )

        player.full_clean()

    def test_player_in_active_match_cannot_switch_venue(self):
        players = [
            Player.objects.create(
                player_id=f"active_{index}",
                current_venue=self.venue_a,
            )
            for index in range(4)
        ]
        match = Match.objects.create(
            venue=self.venue_a,
            created_by=players[0],
        )
        MatchParticipant.objects.create(
            match=match,
            player=players[0],
            seat=MatchParticipant.Seat.EAST,
        )
        players[0].current_venue = self.venue_b

        with self.assertRaisesMessage(ValidationError, "进行中的对局"):
            players[0].full_clean()


class LegacyPlayerRecordModelTests(TestCase):
    def setUp(self):
        self.venue = Venue.objects.create(name="历史档案校验店", code="legacy-validation")

    def build_record(self, **overrides):
        values = {
            "player_id": "历史校验玩家",
            "phone": "13900000031",
            "source_venue": self.venue,
            "current_rank": "五段",
            "current_pt": 1200,
            "current_r": Decimal("1850.00"),
            "historical_total_matches": 0,
            "historical_first_count": 0,
            "historical_second_count": 0,
            "historical_third_count": 0,
            "historical_fourth_count": 0,
        }
        values.update(overrides)
        return LegacyPlayerRecord(**values)

    def test_rank_field_uses_all_fixed_rule_choices(self):
        choices = dict(LegacyPlayerRecord._meta.get_field("current_rank").choices)

        self.assertEqual(len(choices), 21)
        self.assertEqual(choices["新人"], "新人")
        self.assertEqual(choices["天凤位"], "天凤位")

    def test_legacy_record_accepts_eleven_digit_historical_phone(self):
        record = self.build_record(phone="11500009911")

        record.full_clean()

    def test_rank_pt_must_stay_below_promotion_requirement(self):
        record = self.build_record(current_rank="五段", current_pt=2000)

        with self.assertRaisesMessage(ValidationError, "必须小于升段要求 2000"):
            record.full_clean()

    def test_tenhou_rank_requires_blank_pt(self):
        valid_record = self.build_record(current_rank="天凤位", current_pt=None)
        invalid_record = self.build_record(current_rank="天凤位", current_pt=0)

        valid_record.full_clean()
        with self.assertRaisesMessage(ValidationError, "天凤位不再计算 PT"):
            invalid_record.full_clean()

    def test_historical_rank_counts_must_equal_total_matches(self):
        record = self.build_record(
            historical_total_matches=10,
            historical_first_count=3,
            historical_second_count=3,
            historical_third_count=2,
            historical_fourth_count=1,
            historical_highest_score=52000,
            historical_average_score=Decimal("25000.00"),
        )

        with self.assertRaisesMessage(ValidationError, "必须等于历史总对局数"):
            record.full_clean()

    def test_historical_count_fields_are_required_when_record_is_created(self):
        record = self.build_record(historical_total_matches=None)

        with self.assertRaises(ValidationError):
            record.save()

    def test_zero_historical_matches_requires_blank_score_statistics(self):
        record = self.build_record(
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
            historical_highest_score=0,
        )

        with self.assertRaisesMessage(ValidationError, "历史最高点数应留空"):
            record.full_clean()


class PlayerApiTests(TestCase):
    def setUp(self):
        self.venue_a = Venue.objects.create(name="A 店", code="api-venue-a")
        self.venue_b = Venue.objects.create(name="B 店", code="api-venue-b")
        self.player = Player.objects.create(
            player_id="api_player",
            current_venue=self.venue_a,
        )
        _, self.raw_token = PlayerAccessToken.issue(self.player)

    def test_current_venue_accepts_wechat_supported_put_request(self):
        response = self.client.put(
            reverse("player-current-venue"),
            data={"venue_id": self.venue_b.pk},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {self.raw_token}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["current_venue"]["id"], self.venue_b.pk)
        self.player.refresh_from_db()
        self.assertEqual(self.player.current_venue, self.venue_b)

    def test_me_api_returns_only_masked_phone(self):
        self.player.phone = "13800000001"
        self.player.save(update_fields=("phone", "updated_at"))

        response = self.client.get(
            reverse("player-me"),
            HTTP_AUTHORIZATION=f"Bearer {self.raw_token}",
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["phone"], "138****0001")

    @patch("accounts.api_views.exchange_login_code")
    def test_existing_wechat_player_receives_access_token(self, exchange_code):
        exchange_code.return_value = {
            "openid": "existing-openid",
            "session_key": "server-only-session-key",
        }
        WeChatIdentity.objects.create(
            player=self.player,
            openid="existing-openid",
        )

        response = self.client.post(
            reverse("wechat-login"),
            data={"code": "temporary-wechat-code"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertTrue(body["registered"])
        self.assertEqual(body["player"]["player_id"], self.player.player_id)
        self.assertNotIn("openid", body)
        self.assertNotIn("session_key", body)
        self.assertTrue(
            PlayerAccessToken.objects.filter(
                token_hash=PlayerAccessToken.hash_token(body["access_token"])
            ).exists()
        )

    @patch("accounts.api_views.exchange_login_code")
    def test_new_wechat_player_receives_short_lived_registration_token(
        self,
        exchange_code,
    ):
        exchange_code.return_value = {
            "openid": "new-openid",
            "unionid": "new-unionid",
            "session_key": "server-only-session-key",
        }

        response = self.client.post(
            reverse("wechat-login"),
            data={"code": "temporary-wechat-code"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 200)
        body = response.json()
        self.assertFalse(body["registered"])
        self.assertEqual(body["registration_expires_in"], 900)
        self.assertNotIn("openid", body)
        self.assertNotIn("unionid", body)
        self.assertNotIn("session_key", body)
        session = WeChatRegistrationSession.objects.get(openid="new-openid")
        self.assertTrue(session.is_active)
        self.assertEqual(session.unionid, "new-unionid")
        self.assertEqual(
            session.token_hash,
            PlayerAccessToken.hash_token(body["registration_token"]),
        )

    @patch("accounts.api_views.exchange_login_code")
    def test_disabled_wechat_player_cannot_log_in(self, exchange_code):
        exchange_code.return_value = {
            "openid": "disabled-openid",
            "session_key": "server-only-session-key",
        }
        self.player.status = Player.Status.DISABLED
        self.player.save(update_fields=("status",))
        WeChatIdentity.objects.create(
            player=self.player,
            openid="disabled-openid",
        )

        response = self.client.post(
            reverse("wechat-login"),
            data={"code": "temporary-wechat-code"},
            content_type="application/json",
        )

        self.assertEqual(response.status_code, 403)
        self.assertIn("已停用", response.json()["error"]["message"])


class WeChatRegistrationApiTests(TestCase):
    def setUp(self):
        self.venue = Venue.objects.create(name="注册测试店", code="register-venue")

    def issue_registration(self, *, openid="registration-openid"):
        _, raw_token = WeChatRegistrationSession.issue(openid=openid)
        return raw_token

    def register(self, raw_token, **overrides):
        payload = {
            "registration_token": raw_token,
            "player_id": "新玩家_01",
            "phone": "13800000011",
            "venue_id": self.venue.pk,
            "is_legacy_player": False,
            **overrides,
        }
        return self.client.post(
            reverse("wechat-register"),
            data=payload,
            content_type="application/json",
        )

    def test_new_player_registration_creates_complete_default_profile(self):
        raw_token = self.issue_registration()

        response = self.register(raw_token)

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertTrue(body["registered"])
        self.assertEqual(body["player"]["phone"], "138****0011")
        player = Player.objects.get(player_id="新玩家_01")
        self.assertEqual(player.phone, "13800000011")
        self.assertEqual(player.status, Player.Status.ACTIVE)
        self.assertEqual(
            player.initialization_source,
            Player.InitializationSource.NEW_PLAYER_DEFAULT,
        )
        self.assertEqual(player.current_venue, self.venue)
        self.assertEqual(player.rating_profile.current_rank, "新人")
        self.assertEqual(player.rating_profile.rating_system, "GUMIAO_RIICHI")
        self.assertEqual(player.rating_profile.current_pt, 0)
        self.assertEqual(player.rating_profile.current_r, Decimal("1500.00"))
        self.assertEqual(player.statistics.total_matches, 0)
        self.assertTrue(
            WeChatIdentity.objects.filter(
                player=player,
                openid="registration-openid",
            ).exists()
        )
        self.assertTrue(
            RatingTransaction.objects.filter(
                player=player,
                event_type=RatingTransaction.EventType.INITIAL_DEFAULT,
                ruleset_version="GM-RIICHI-4P-HANCHAN-V1",
            ).exists()
        )
        self.assertTrue(
            PlayerAccessToken.objects.filter(
                player=player,
                token_hash=PlayerAccessToken.hash_token(body["access_token"]),
            ).exists()
        )
        self.assertFalse(
            WeChatRegistrationSession.objects.get(
                openid="registration-openid"
            ).is_active
        )

    def test_legacy_player_matches_preloaded_record_and_waits_for_confirmation(self):
        record = LegacyPlayerRecord.objects.create(
            player_id="老玩家_01",
            phone="13900000011",
            source_venue=self.venue,
            current_rank="五段",
            current_pt=1000,
            current_r=Decimal("1850.00"),
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
        )
        response = self.register(
            self.issue_registration(openid="legacy-openid"),
            player_id="",
            phone="13900000011",
            is_legacy_player=True,
        )

        self.assertEqual(response.status_code, 201)
        body = response.json()
        self.assertEqual(body["player"]["status"], Player.Status.PENDING_LEGACY_RATING)
        player = Player.objects.get(player_id="老玩家_01")
        self.assertIsNone(player.phone)
        self.assertFalse(player.rating_profile.is_initialized)
        self.assertEqual(
            player.initialization_source,
            Player.InitializationSource.UNSET,
        )
        record.refresh_from_db()
        self.assertEqual(record.claim_status, LegacyPlayerRecord.ClaimStatus.PENDING)
        self.assertEqual(record.claimed_player, player)

    def test_legacy_player_can_match_non_mobile_eleven_digit_phone(self):
        record = LegacyPlayerRecord.objects.create(
            player_id="历史特殊号码玩家",
            phone="11500009911",
            source_venue=self.venue,
            current_rank="新人",
            current_pt=0,
            current_r=Decimal("1500.00"),
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
        )

        response = self.register(
            self.issue_registration(openid="legacy-special-phone-openid"),
            player_id="",
            phone="11500009911",
            is_legacy_player=True,
        )

        self.assertEqual(response.status_code, 201)
        record.refresh_from_db()
        self.assertEqual(record.claim_status, LegacyPlayerRecord.ClaimStatus.PENDING)

    def test_new_player_still_requires_mainland_mobile_phone(self):
        response = self.register(
            self.issue_registration(openid="new-special-phone-openid"),
            phone="11500009911",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("中国大陆手机号", response.json()["error"]["message"])
        self.assertFalse(Player.objects.exists())

    def test_waiting_legacy_player_can_recover_as_new_player(self):
        record = LegacyPlayerRecord.objects.create(
            player_id="误选历史玩家",
            phone="13900000012",
            source_venue=self.venue,
            current_rank="三段",
            current_pt=500,
            current_r=Decimal("1650.00"),
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
        )
        response = self.register(
            self.issue_registration(openid="mistake-openid"),
            player_id="",
            phone="13900000012",
            is_legacy_player=True,
        )

        recovery = self.client.post(
            reverse("player-use-default-rating"),
            data={"player_id": "真正的新玩家", "phone": "13800000012"},
            content_type="application/json",
            HTTP_AUTHORIZATION=f"Bearer {response.json()['access_token']}",
        )

        self.assertEqual(recovery.status_code, 200)
        self.assertEqual(recovery.json()["status"], Player.Status.ACTIVE)
        player = Player.objects.get(player_id="真正的新玩家")
        self.assertEqual(player.phone, "13800000012")
        self.assertEqual(player.rating_profile.current_rank, "新人")
        self.assertEqual(
            player.initialization_source,
            Player.InitializationSource.NEW_PLAYER_DEFAULT,
        )
        record.refresh_from_db()
        self.assertEqual(record.claim_status, LegacyPlayerRecord.ClaimStatus.UNCLAIMED)
        self.assertIsNone(record.claimed_player)

    def test_legacy_registration_requires_preloaded_unclaimed_record(self):
        response = self.register(
            self.issue_registration(openid="unknown-legacy-openid"),
            player_id="",
            phone="13900000013",
            is_legacy_player=True,
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("未找到", response.json()["error"]["message"])
        self.assertFalse(Player.objects.exists())

    def test_new_player_is_redirected_when_phone_has_legacy_record(self):
        LegacyPlayerRecord.objects.create(
            player_id="应走历史入口",
            phone="13900000014",
            source_venue=self.venue,
            current_rank="二段",
            current_pt=300,
            current_r=Decimal("1580.00"),
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
        )

        response = self.register(
            self.issue_registration(openid="legacy-phone-as-new"),
            phone="13900000014",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("历史档案", response.json()["error"]["message"])
        self.assertFalse(Player.objects.exists())

    def test_registration_token_is_single_use(self):
        raw_token = self.issue_registration(openid="single-use-openid")
        first = self.register(raw_token, player_id="单次注册_A")
        second = self.register(raw_token, player_id="单次注册_B")

        self.assertEqual(first.status_code, 201)
        self.assertEqual(second.status_code, 400)
        self.assertIn("已过期或已使用", second.json()["error"]["message"])
        self.assertEqual(
            second.json()["error"]["code"],
            "registration_session_invalid",
        )

    def test_player_id_is_unique_ignoring_letter_case(self):
        Player.objects.create(player_id="Gumiao", current_venue=self.venue)

        response = self.register(
            self.issue_registration(openid="duplicate-id-openid"),
            player_id="gumiao",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("已被使用", response.json()["error"]["message"])

    def test_phone_cannot_be_bound_to_two_new_players(self):
        Player.objects.create(
            player_id="已有手机号玩家",
            phone="13800000011",
            current_venue=self.venue,
        )

        response = self.register(
            self.issue_registration(openid="duplicate-phone-openid"),
            player_id="另一个新玩家",
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("手机号", response.json()["error"]["message"])

    def test_inactive_venue_cannot_be_selected(self):
        inactive_venue = Venue.objects.create(
            name="停用店",
            code="inactive-register-venue",
            status=Venue.Status.INACTIVE,
        )

        response = self.register(
            self.issue_registration(openid="inactive-venue-openid"),
            venue_id=inactive_venue.pk,
        )

        self.assertEqual(response.status_code, 400)
        self.assertFalse(Player.objects.filter(player_id="新玩家_01").exists())


class LegacyRatingAdminTests(TestCase):
    def test_staff_confirmation_locks_record_without_joining_nullable_player(self):
        venue = Venue.objects.create(name="认领行锁测试店", code="claim-lock")
        staff = User.objects.create_user(
            username="claim-lock-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        player = Player.objects.create(
            player_id="行锁老玩家",
            current_venue=venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        record = LegacyPlayerRecord.objects.create(
            player_id=player.player_id,
            phone="13900000020",
            source_venue=venue,
            current_rank="二段",
            current_pt=180,
            current_r=Decimal("1594.29"),
            historical_total_matches=120,
            historical_first_count=38,
            historical_second_count=30,
            historical_third_count=28,
            historical_fourth_count=24,
            historical_highest_score=85800,
            historical_average_score=Decimal("27787.00"),
            claim_status=LegacyPlayerRecord.ClaimStatus.PENDING,
            claimed_player=player,
        )

        with CaptureQueriesContext(connection) as queries:
            confirm_legacy_player_claim(legacy_record=record, confirmed_by=staff)

        record_selects = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "accounts_legacyplayerrecord"' in query["sql"]
        ]
        self.assertTrue(record_selects)
        self.assertNotIn('JOIN "accounts_player"', record_selects[0])

    def test_staff_confirmation_copies_preloaded_values_and_activates_player(self):
        venue = Venue.objects.create(name="认领确认测试店", code="claim-confirm")
        staff = User.objects.create_user(
            username="claim-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        player = Player.objects.create(
            player_id="预录老玩家",
            current_venue=venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        record = LegacyPlayerRecord.objects.create(
            player_id="预录老玩家",
            phone="13900000021",
            source_venue=venue,
            current_rank="六段",
            current_pt=1200,
            current_r=Decimal("1900.00"),
            historical_total_matches=520,
            historical_first_count=140,
            historical_second_count=130,
            historical_third_count=130,
            historical_fourth_count=120,
            historical_highest_score=68600,
            historical_average_score=Decimal("25123.45"),
            claim_status=LegacyPlayerRecord.ClaimStatus.PENDING,
            claimed_player=player,
        )

        confirm_legacy_player_claim(legacy_record=record, confirmed_by=staff)

        player.refresh_from_db()
        player.rating_profile.refresh_from_db()
        record.refresh_from_db()
        self.assertEqual(player.status, Player.Status.ACTIVE)
        self.assertEqual(player.phone, "13900000021")
        self.assertEqual(player.rating_profile.current_rank, "六段")
        self.assertEqual(player.rating_profile.current_pt, 1200)
        self.assertEqual(player.rating_profile.current_r, Decimal("1900.00"))
        statistics = player.statistics
        self.assertEqual(statistics.historical_matches, 520)
        self.assertEqual(statistics.total_matches, 520)
        self.assertEqual(statistics.first_count, 140)
        self.assertEqual(statistics.second_count, 130)
        self.assertEqual(statistics.third_count, 130)
        self.assertEqual(statistics.fourth_count, 120)
        self.assertEqual(statistics.highest_score, 68600)
        self.assertEqual(statistics.average_score, Decimal("25123.45"))
        self.assertEqual(record.claim_status, LegacyPlayerRecord.ClaimStatus.CLAIMED)
        self.assertEqual(record.confirmed_by, staff)
        self.assertTrue(
            AuditLog.objects.filter(
                player=player,
                action=AuditLog.Action.CONFIRM_LEGACY_CLAIM,
            ).exists()
        )

    def test_claimed_record_historical_statistics_cannot_change(self):
        venue = Venue.objects.create(name="历史统计锁定测试店", code="legacy-stats")
        staff = User.objects.create_user(
            username="legacy-stats-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        player = Player.objects.create(
            player_id="已认领老玩家",
            phone="13900000022",
            current_venue=venue,
            status=Player.Status.ACTIVE,
        )
        record = LegacyPlayerRecord.objects.create(
            player_id=player.player_id,
            phone=player.phone,
            source_venue=venue,
            current_rank="五段",
            current_pt=1000,
            current_r=Decimal("1850.00"),
            historical_total_matches=10,
            historical_first_count=3,
            historical_second_count=3,
            historical_third_count=2,
            historical_fourth_count=2,
            historical_highest_score=50000,
            historical_average_score=Decimal("24000.00"),
            claim_status=LegacyPlayerRecord.ClaimStatus.CLAIMED,
            claimed_player=player,
            confirmed_by=staff,
        )
        record.historical_total_matches = 11
        record.historical_first_count = 4

        with self.assertRaisesMessage(
            ValidationError,
            "初始评分和历史统计不得修改",
        ):
            record.save()

        record.refresh_from_db()
        self.assertEqual(record.historical_total_matches, 10)
        self.assertEqual(record.historical_first_count, 3)

    def test_rating_profile_admin_is_read_only(self):
        venue = Venue.objects.create(name="老玩家测试店", code="legacy-admin")
        staff = User.objects.create_user(
            username="legacy-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        request = RequestFactory().get("/venue/ratings/ratingprofile/")
        request.user = staff
        model_admin = venue_admin_site._registry[RatingProfile]

        self.assertFalse(model_admin.has_change_permission(request))
        self.assertTrue(
            {
                "initial_rank",
                "initial_pt",
                "initial_r",
                "current_rank",
                "current_pt",
                "current_r",
            }.issubset(set(model_admin.readonly_fields))
        )

        superuser = User.objects.create_superuser(
            username="rating-platform-admin",
            password="test-password",
        )
        platform_request = RequestFactory().get("/admin/ratings/ratingprofile/")
        platform_request.user = superuser
        platform_model_admin = platform_admin_site._registry[RatingProfile]
        self.assertFalse(
            platform_model_admin.has_change_permission(platform_request)
        )

    def test_legacy_rating_fields_lock_when_claim_starts(self):
        venue = Venue.objects.create(name="认领锁定测试店", code="legacy-lock")
        staff = User.objects.create_user(
            username="legacy-lock-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        player = Player.objects.create(
            player_id="认领中玩家",
            current_venue=venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        record = LegacyPlayerRecord.objects.create(
            player_id="认领中玩家",
            phone="13900000031",
            source_venue=venue,
            current_rank="五段",
            current_pt=1000,
            current_r=Decimal("1850.00"),
            historical_total_matches=0,
            historical_first_count=0,
            historical_second_count=0,
            historical_third_count=0,
            historical_fourth_count=0,
        )
        request = RequestFactory().get("/venue/accounts/legacyplayerrecord/")
        request.user = staff
        model_admin = venue_admin_site._registry[LegacyPlayerRecord]

        editable_fields = set(model_admin.get_readonly_fields(request, record))
        self.assertNotIn("current_rank", editable_fields)
        self.assertNotIn("current_pt", editable_fields)
        self.assertNotIn("current_r", editable_fields)

        record.claim_status = LegacyPlayerRecord.ClaimStatus.PENDING
        record.claimed_player = player
        locked_fields = set(model_admin.get_readonly_fields(request, record))
        self.assertTrue(
            {
                "current_rank",
                "current_pt",
                "current_r",
                "historical_total_matches",
                "historical_first_count",
                "historical_second_count",
                "historical_third_count",
                "historical_fourth_count",
                "historical_highest_score",
                "historical_average_score",
            }.issubset(locked_fields)
        )

    def test_pending_legacy_record_change_page_renders_with_locked_fields(self):
        venue = Venue.objects.create(name="认领页面测试店", code="legacy-page")
        staff = User.objects.create_user(
            username="legacy-page-staff",
            password="test-password",
            venue=venue,
            is_staff=True,
        )
        player = Player.objects.create(
            player_id="认领页面玩家",
            current_venue=venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        record = LegacyPlayerRecord.objects.create(
            player_id=player.player_id,
            phone="13900000032",
            source_venue=venue,
            current_rank="五段",
            current_pt=1000,
            current_r=Decimal("1850.00"),
            historical_total_matches=10,
            historical_first_count=3,
            historical_second_count=3,
            historical_third_count=2,
            historical_fourth_count=2,
            historical_highest_score=50000,
            historical_average_score=Decimal("24000.00"),
            claim_status=LegacyPlayerRecord.ClaimStatus.PENDING,
            claimed_player=player,
        )
        self.client.force_login(staff)

        response = self.client.get(
            reverse(
                "venue_admin:accounts_legacyplayerrecord_change",
                args=(record.pk,),
            )
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, record.player_id)
        self.assertNotContains(response, 'name="historical_total_matches"')


class PlayerAdminScopeTests(TestCase):
    def setUp(self):
        self.venue_a = Venue.objects.create(
            name="A 店",
            code="venue-a",
        )
        self.venue_b = Venue.objects.create(
            name="B 店",
            code="venue-b",
        )
        self.player_a = Player.objects.create(
            player_id="player_a",
            current_venue=self.venue_a,
        )
        self.player_b = Player.objects.create(
            player_id="player_b",
            current_venue=self.venue_b,
        )
        self.staff = User.objects.create_user(
            username="staff-a",
            password="test-password",
            venue=self.venue_a,
            is_staff=True,
        )
        self.factory = RequestFactory()

    def test_staff_only_sees_players_in_own_venue(self):
        request = self.factory.get("/venue/accounts/player/")
        request.user = self.staff
        model_admin = venue_admin_site._registry[Player]

        self.assertQuerySetEqual(
            model_admin.get_queryset(request),
            [self.player_a],
        )

    def test_staff_gets_operational_access_without_django_permissions(self):
        request = self.factory.get("/venue/")
        request.user = self.staff

        player_admin = venue_admin_site._registry[Player]
        match_admin = venue_admin_site._registry[Match]
        rating_admin = venue_admin_site._registry[RatingProfile]
        audit_admin = venue_admin_site._registry[AuditLog]

        self.assertFalse(self.staff.user_permissions.exists())
        self.assertTrue(player_admin.has_module_permission(request))
        self.assertTrue(player_admin.has_view_permission(request))
        self.assertTrue(player_admin.has_change_permission(request))
        self.assertFalse(player_admin.has_add_permission(request))
        self.assertTrue(match_admin.has_module_permission(request))
        self.assertFalse(match_admin.has_add_permission(request))
        self.assertFalse(rating_admin.has_change_permission(request))
        self.assertTrue(audit_admin.has_view_permission(request))
        self.assertFalse(audit_admin.has_change_permission(request))

    def test_staff_cannot_see_technical_models(self):
        request = self.factory.get("/venue/")
        request.user = self.staff

        self.assertNotIn(PlayerAccessToken, venue_admin_site._registry)
        self.assertNotIn(MatchParticipant, venue_admin_site._registry)
        self.assertNotIn(PlayerVenueMembership, venue_admin_site._registry)
        self.assertNotIn(PlayerVenueMembership, platform_admin_site._registry)
        self.assertIn(
            PlayerVenueMembershipInline,
            platform_admin_site._registry[Player].inlines,
        )

    def test_staff_admin_index_only_shows_operational_models(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("venue_admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "谷喵雀庄后台")
        self.assertContains(response, "A 店")
        self.assertContains(response, "玩家")
        self.assertContains(response, "历史玩家档案")
        self.assertContains(response, "对局")
        self.assertContains(response, "玩家段位")
        self.assertContains(response, "审计日志")
        self.assertContains(response, 'class="app-venues', html=False)
        self.assertNotContains(response, "玩家登录令牌")

    def test_superuser_sees_platform_admin_brand(self):
        superuser = User.objects.create_superuser(
            username="platform-owner",
            password="owner-test-password",
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse("platform_admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "谷喵平台总后台")

    def test_staff_cannot_open_platform_admin(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("platform_admin:index"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("platform_admin:login"), response.url)

    def test_staff_credentials_are_rejected_by_platform_login(self):
        response = self.client.post(
            reverse("platform_admin:login"),
            {"username": self.staff.username, "password": "test-password"},
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "该账号不能登录平台总后台")

    def test_superuser_cannot_open_venue_admin(self):
        superuser = User.objects.create_superuser(
            username="platform-only-owner",
            password="owner-test-password",
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse("venue_admin:index"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("venue_admin:login"), response.url)

    def test_superuser_credentials_are_rejected_by_venue_login(self):
        User.objects.create_superuser(
            username="venue-rejected-owner",
            password="owner-test-password",
        )

        response = self.client.post(
            reverse("venue_admin:login"),
            {
                "username": "venue-rejected-owner",
                "password": "owner-test-password",
            },
        )

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "该账号不能登录雀庄后台")

    def test_staff_without_venue_cannot_open_venue_admin(self):
        staff_without_venue = User.objects.create_user(
            username="unbound-staff",
            password="test-password",
            is_staff=True,
        )
        self.client.force_login(staff_without_venue)

        response = self.client.get(reverse("venue_admin:index"))

        self.assertEqual(response.status_code, 302)
        self.assertIn(reverse("venue_admin:login"), response.url)

    def test_platform_admin_sees_all_venues_and_players(self):
        superuser = User.objects.create_superuser(
            username="all-data-owner",
            password="owner-test-password",
        )
        request = self.factory.get("/admin/")
        request.user = superuser

        self.assertQuerySetEqual(
            platform_admin_site._registry[Venue].get_queryset(request),
            [self.venue_a, self.venue_b],
            ordered=False,
        )
        self.assertQuerySetEqual(
            platform_admin_site._registry[Player].get_queryset(request),
            [self.player_a, self.player_b],
            ordered=False,
        )

    def test_platform_venue_add_form_does_not_ask_for_code(self):
        superuser = User.objects.create_superuser(
            username="venue-form-owner",
            password="owner-test-password",
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse("platform_admin:venues_venue_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="name"', html=False)
        self.assertNotContains(response, 'name="code"', html=False)

    def test_staff_only_sees_and_changes_own_venue(self):
        request = self.factory.get("/venue/venues/venue/")
        request.user = self.staff
        venue_admin = venue_admin_site._registry[Venue]

        self.assertQuerySetEqual(
            venue_admin.get_queryset(request),
            [self.venue_a],
        )
        self.assertTrue(venue_admin.has_change_permission(request, self.venue_a))
        self.assertFalse(venue_admin.has_view_permission(request, self.venue_b))
        self.assertFalse(venue_admin.has_change_permission(request, self.venue_b))
        self.assertFalse(venue_admin.has_add_permission(request))
        self.assertFalse(venue_admin.has_delete_permission(request, self.venue_a))

    def test_staff_http_lists_only_own_venue_and_players(self):
        self.client.force_login(self.staff)

        venue_response = self.client.get(
            reverse("venue_admin:venues_venue_changelist")
        )
        player_response = self.client.get(
            reverse("venue_admin:accounts_player_changelist")
        )

        self.assertEqual(venue_response.status_code, 200)
        self.assertContains(venue_response, self.venue_a.name)
        self.assertNotContains(venue_response, self.venue_b.name)
        self.assertEqual(player_response.status_code, 200)
        self.assertContains(player_response, self.player_a.player_id)
        self.assertNotContains(player_response, self.player_b.player_id)

    def test_staff_cannot_open_other_venue(self):
        self.client.force_login(self.staff)

        response = self.client.get(
            reverse("venue_admin:venues_venue_change", args=(self.venue_b.pk,))
        )

        self.assertNotEqual(response.status_code, 200)

    def test_staff_cannot_open_other_venue_player(self):
        self.client.force_login(self.staff)

        request = self.factory.get("/venue/accounts/player/")
        request.user = self.staff
        player_admin = venue_admin_site._registry[Player]
        self.assertFalse(player_admin.has_view_permission(request, self.player_b))
        self.assertFalse(player_admin.has_change_permission(request, self.player_b))

        response = self.client.get(
            reverse("venue_admin:accounts_player_change", args=(self.player_b.pk,))
        )

        self.assertNotEqual(response.status_code, 200)

    def test_staff_can_open_staff_account_add_page(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("venue_admin:accounts_user_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"', html=False)
        self.assertContains(response, 'name="password1"', html=False)
        self.assertNotContains(response, 'name="is_superuser"', html=False)
        self.assertNotContains(response, 'name="groups"', html=False)

    def test_staff_created_by_staff_is_bound_to_same_venue(self):
        request = self.factory.post("/venue/accounts/user/add/")
        request.user = self.staff
        new_staff = User(username="staff-b", is_superuser=True, is_staff=False)
        new_staff.set_password("another-test-password")
        model_admin = venue_admin_site._registry[User]

        model_admin.save_model(request, new_staff, form=None, change=False)

        new_staff.refresh_from_db()
        self.assertEqual(new_staff.venue, self.venue_a)
        self.assertTrue(new_staff.is_staff)
        self.assertFalse(new_staff.is_superuser)

    def test_venue_account_created_by_superuser_becomes_staff(self):
        superuser = User.objects.create_superuser(
            username="owner",
            password="owner-test-password",
        )
        request = self.factory.post("/admin/accounts/user/add/")
        request.user = superuser
        new_staff = User(
            username="staff-from-owner",
            venue=self.venue_a,
            is_staff=False,
        )
        new_staff.set_password("staff-test-password")
        model_admin = platform_admin_site._registry[User]

        model_admin.save_model(request, new_staff, form=None, change=False)

        new_staff.refresh_from_db()
        self.assertTrue(new_staff.is_staff)
        self.assertEqual(new_staff.venue, self.venue_a)

    def test_read_only_operational_records_are_visible(self):
        request = self.factory.get("/venue/")
        request.user = self.staff

        transaction_admin = venue_admin_site._registry[RatingTransaction]
        statistics_admin = venue_admin_site._registry[PlayerStatistics]

        self.assertTrue(transaction_admin.has_view_permission(request))
        self.assertFalse(transaction_admin.has_change_permission(request))
        self.assertTrue(statistics_admin.has_view_permission(request))
        self.assertFalse(statistics_admin.has_change_permission(request))
