from django.contrib import admin
from django.core.exceptions import ValidationError
from django.test import RequestFactory, TestCase
from django.urls import reverse
from unittest.mock import patch

from accounts.models import (
    Player,
    PlayerAccessToken,
    PlayerVenueMembership,
    User,
    WeChatIdentity,
    WeChatRegistrationSession,
)
from audit.models import AuditLog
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
        request = self.factory.get("/admin/accounts/player/")
        request.user = self.staff
        model_admin = admin.site._registry[Player]

        self.assertQuerySetEqual(
            model_admin.get_queryset(request),
            [self.player_a],
        )

    def test_staff_gets_operational_access_without_django_permissions(self):
        request = self.factory.get("/admin/")
        request.user = self.staff

        player_admin = admin.site._registry[Player]
        match_admin = admin.site._registry[Match]
        rating_admin = admin.site._registry[RatingProfile]
        audit_admin = admin.site._registry[AuditLog]

        self.assertFalse(self.staff.user_permissions.exists())
        self.assertTrue(player_admin.has_module_permission(request))
        self.assertTrue(player_admin.has_view_permission(request))
        self.assertTrue(player_admin.has_change_permission(request))
        self.assertFalse(player_admin.has_add_permission(request))
        self.assertTrue(match_admin.has_module_permission(request))
        self.assertFalse(match_admin.has_add_permission(request))
        self.assertTrue(rating_admin.has_change_permission(request))
        self.assertTrue(audit_admin.has_view_permission(request))
        self.assertFalse(audit_admin.has_change_permission(request))

    def test_staff_cannot_see_technical_models(self):
        request = self.factory.get("/admin/")
        request.user = self.staff

        token_admin = admin.site._registry[PlayerAccessToken]
        participant_admin = admin.site._registry[MatchParticipant]
        membership_admin = admin.site._registry[PlayerVenueMembership]

        self.assertFalse(token_admin.has_module_permission(request))
        self.assertFalse(participant_admin.has_module_permission(request))
        self.assertFalse(membership_admin.has_module_permission(request))

    def test_staff_admin_index_only_shows_operational_models(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "谷喵雀庄助手运营后台")
        self.assertContains(response, "玩家")
        self.assertContains(response, "对局")
        self.assertContains(response, "玩家段位")
        self.assertContains(response, "审计日志")
        self.assertNotContains(response, "玩家登录令牌")
        self.assertNotContains(response, 'class="app-venues', html=False)

    def test_superuser_sees_platform_admin_brand(self):
        superuser = User.objects.create_superuser(
            username="platform-owner",
            password="owner-test-password",
        )
        self.client.force_login(superuser)

        response = self.client.get(reverse("admin:index"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "谷喵雀庄助手总后台")

    def test_staff_cannot_open_other_venue_player(self):
        self.client.force_login(self.staff)

        response = self.client.get(
            reverse("admin:accounts_player_change", args=(self.player_b.pk,))
        )

        self.assertNotEqual(response.status_code, 200)

    def test_staff_can_open_staff_account_add_page(self):
        self.client.force_login(self.staff)

        response = self.client.get(reverse("admin:accounts_user_add"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'name="username"', html=False)
        self.assertContains(response, 'name="password1"', html=False)
        self.assertNotContains(response, 'name="is_superuser"', html=False)
        self.assertNotContains(response, 'name="groups"', html=False)

    def test_staff_created_by_staff_is_bound_to_same_venue(self):
        request = self.factory.post("/admin/accounts/user/add/")
        request.user = self.staff
        new_staff = User(username="staff-b", is_superuser=True, is_staff=False)
        new_staff.set_password("another-test-password")
        model_admin = admin.site._registry[User]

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
        model_admin = admin.site._registry[User]

        model_admin.save_model(request, new_staff, form=None, change=False)

        new_staff.refresh_from_db()
        self.assertTrue(new_staff.is_staff)
        self.assertEqual(new_staff.venue, self.venue_a)

    def test_read_only_operational_records_are_visible(self):
        request = self.factory.get("/admin/")
        request.user = self.staff

        transaction_admin = admin.site._registry[RatingTransaction]
        statistics_admin = admin.site._registry[PlayerStatistics]

        self.assertTrue(transaction_admin.has_view_permission(request))
        self.assertFalse(transaction_admin.has_change_permission(request))
        self.assertTrue(statistics_admin.has_view_permission(request))
        self.assertFalse(statistics_admin.has_change_permission(request))
