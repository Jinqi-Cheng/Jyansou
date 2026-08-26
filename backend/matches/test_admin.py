from datetime import timedelta
from io import BytesIO

from django.test import TestCase
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from accounts.models import Player, User
from matches.models import Match, MatchParticipant
from venues.models import Venue


class MatchAdminExportTests(TestCase):
    def setUp(self):
        self.venue_a = Venue.objects.create(name="成都店", code="chengdu-export")
        self.venue_b = Venue.objects.create(name="重庆店", code="chongqing-export")
        self.players_a = [
            Player.objects.create(
                player_id=f"chengdu_{index}",
                current_venue=self.venue_a,
            )
            for index in range(1, 5)
        ]
        self.players_b = [
            Player.objects.create(
                player_id=f"chongqing_{index}",
                current_venue=self.venue_b,
            )
            for index in range(1, 5)
        ]
        self.superuser = User.objects.create_superuser(
            username="export-owner",
            password="test-password",
        )
        self.venue_staff = User.objects.create_user(
            username="export-staff",
            password="test-password",
            is_staff=True,
            venue=self.venue_a,
        )
        self.range_start = timezone.now().replace(microsecond=0)
        self.range_end = self.range_start + timedelta(days=2)

    def create_completed_match(
        self,
        *,
        venue,
        players,
        completed_at,
        scores=(40_000, 30_000, 20_000, 10_000),
        is_valid=True,
    ):
        match = Match.objects.create(
            venue=venue,
            created_by=players[0],
            status=Match.Status.COMPLETED,
            started_at=completed_at - timedelta(hours=2),
            completed_at=completed_at,
            is_valid=is_valid,
        )
        seats = (
            MatchParticipant.Seat.EAST,
            MatchParticipant.Seat.SOUTH,
            MatchParticipant.Seat.WEST,
            MatchParticipant.Seat.NORTH,
        )
        for rank, (player, seat, score) in enumerate(
            zip(players, seats, scores),
            start=1,
        ):
            MatchParticipant.objects.create(
                match=match,
                player=player,
                seat=seat,
                final_score=score,
                rank=rank,
                is_active=False,
            )
        return match

    def range_params(self):
        return {
            "completed_at_from": timezone.localtime(self.range_start).strftime(
                "%Y-%m-%dT%H:%M:%S"
            ),
            "completed_at_to": timezone.localtime(self.range_end).strftime(
                "%Y-%m-%dT%H:%M:%S"
            ),
        }

    def workbook_rows(self, response):
        workbook = load_workbook(BytesIO(response.content), read_only=True)
        worksheet = workbook["对局数据"]
        return list(worksheet.iter_rows(values_only=True))

    def test_platform_export_has_exact_two_rows_per_valid_completed_match(self):
        first_match = self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start,
        )
        second_match = self.create_completed_match(
            venue=self.venue_b,
            players=self.players_b,
            completed_at=self.range_end,
            scores=(120_000, -5_000, -5_000, -10_000),
        )
        self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start - timedelta(seconds=1),
        )
        self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start + timedelta(hours=1),
            is_valid=False,
        )
        self.client.force_login(self.superuser)

        response = self.client.get(
            reverse("platform_admin:matches_match_export"),
            self.range_params(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response["Content-Type"],
            "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        )
        self.assertTrue(response["Content-Disposition"].endswith('.xlsx"'))
        self.assertEqual(
            self.workbook_rows(response),
            [
                tuple(player.player_id for player in self.players_a),
                (400, 300, 200, 100),
                tuple(player.player_id for player in self.players_b),
                (1_200, -50, -50, -100),
            ],
        )
        self.assertEqual(first_match.status, Match.Status.COMPLETED)
        self.assertEqual(second_match.status, Match.Status.COMPLETED)

    def test_venue_export_is_limited_to_staff_venue(self):
        self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start + timedelta(hours=1),
        )
        self.create_completed_match(
            venue=self.venue_b,
            players=self.players_b,
            completed_at=self.range_start + timedelta(hours=2),
        )
        self.client.force_login(self.venue_staff)

        response = self.client.get(
            reverse("venue_admin:matches_match_export"),
            self.range_params(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            self.workbook_rows(response),
            [
                tuple(player.player_id for player in self.players_a),
                (400, 300, 200, 100),
            ],
        )

    def test_export_requires_both_range_boundaries(self):
        self.client.force_login(self.superuser)

        response = self.client.get(
            reverse("platform_admin:matches_match_export"),
            {"completed_at_from": self.range_params()["completed_at_from"]},
        )

        self.assertEqual(response.status_code, 302)
        follow_response = self.client.get(response.url)
        self.assertContains(follow_response, "必须同时选择")

    def test_changelist_filters_by_completed_at_and_shows_export_button(self):
        included_match = self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start + timedelta(hours=1),
        )
        self.create_completed_match(
            venue=self.venue_b,
            players=self.players_b,
            completed_at=self.range_end + timedelta(seconds=1),
        )
        self.client.force_login(self.superuser)

        response = self.client.get(
            reverse("platform_admin:matches_match_changelist"),
            self.range_params(),
        )

        self.assertEqual(response.status_code, 200)
        self.assertQuerySetEqual(response.context["cl"].queryset, [included_match])
        self.assertContains(response, "对局结束时间（起）")
        self.assertContains(response, "对局结束时间（止）")
        self.assertContains(response, "导出对局数据")

    def test_short_match_id_is_searchable_in_both_admin_sites(self):
        match = self.create_completed_match(
            venue=self.venue_a,
            players=self.players_a,
            completed_at=self.range_start + timedelta(hours=1),
        )
        short_id = str(match.id)[:8]

        self.client.force_login(self.superuser)
        platform_response = self.client.get(
            reverse("platform_admin:matches_match_changelist"),
            {"q": short_id},
        )
        self.assertEqual(platform_response.status_code, 200)
        self.assertQuerySetEqual(platform_response.context["cl"].queryset, [match])

        self.client.force_login(self.venue_staff)
        venue_response = self.client.get(
            reverse("venue_admin:matches_match_changelist"),
            {"q": short_id},
        )
        self.assertEqual(venue_response.status_code, 200)
        self.assertQuerySetEqual(venue_response.context["cl"].queryset, [match])
