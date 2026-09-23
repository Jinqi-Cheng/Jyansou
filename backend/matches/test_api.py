from datetime import timedelta

from django.db import connection
from django.test import RequestFactory
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Player, PlayerAccessToken, User
from audit.models import AuditLog
from config.admin_sites import platform_admin_site
from matches.models import Match, MatchParticipant
from ratings.models import RatingTransaction
from ratings.services import initialize_player_with_defaults
from venues.models import Venue, VenueVisit


class PlayerApiTests(APITestCase):
    def setUp(self):
        self.venue = Venue.objects.create(
            name="成都店",
            code="chengdu",
        )
        self.other_venue = Venue.objects.create(
            name="重庆店",
            code="chongqing",
        )
        self.players = [
            Player.objects.create(
                player_id=f"api_player_{index}",
                current_venue=self.venue,
            )
            for index in range(1, 5)
        ]
        for player in self.players:
            initialize_player_with_defaults(player)
            VenueVisit.objects.create(
                venue=self.venue,
                player=player,
                checked_in_at=timezone.now(),
            )
        self.other_player = Player.objects.create(
            player_id="other_player",
            current_venue=self.other_venue,
        )
        _, raw_token = PlayerAccessToken.issue(self.players[0])
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

    def create_match(self):
        response = self.client.post(
            reverse("match-create"),
            {
                "players": [player.player_id for player in self.players],
                "automatic_seating": True,
            },
            format="json",
        )
        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        return response

    def test_venue_list_is_public(self):
        self.client.credentials()

        response = self.client.get(reverse("venue-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            response["Content-Type"],
            "application/json; charset=utf-8",
        )
        self.assertEqual(len(response.data), 2)

    def test_me_requires_player_token(self):
        self.client.credentials()

        response = self.client.get(reverse("player-me"))

        self.assertEqual(response.status_code, status.HTTP_401_UNAUTHORIZED)

    def test_me_returns_current_player(self):
        response = self.client.get(reverse("player-me"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["player_id"], self.players[0].player_id)
        self.assertEqual(response.data["current_venue"]["id"], self.venue.id)

    def test_player_search_is_scoped_to_current_venue(self):
        response = self.client.get(
            reverse("player-search"),
            {"keyword": "player"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        returned_ids = {item["player_id"] for item in response.data}
        self.assertEqual(
            returned_ids,
            {player.player_id for player in self.players},
        )

    def test_create_match_assigns_four_unique_seats(self):
        response = self.create_match()

        self.assertEqual(len(response.data["participants"]), 4)
        seats = {
            participant["seat"] for participant in response.data["participants"]
        }
        self.assertEqual(seats, set(MatchParticipant.Seat.values))
        self.assertEqual(Match.objects.count(), 1)

    def test_create_match_locks_players_without_nullable_venue_join(self):
        with CaptureQueriesContext(connection) as queries:
            self.create_match()

        player_selects = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "accounts_player"' in query["sql"]
        ]
        self.assertGreaterEqual(len(player_selects), 2)
        for sql in player_selects:
            self.assertNotIn('JOIN "venues_venue"', sql)
        self.assertTrue(
            any(
                'FROM "venues_venue"' in query["sql"]
                for query in queries.captured_queries
            )
        )

    def test_current_match_returns_active_match(self):
        created = self.create_match()

        response = self.client.get(reverse("match-current"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["id"], created.data["id"])

    def test_submit_scores_rejects_wrong_total(self):
        created = self.create_match()
        scores = {
            player.player_id: score
            for player, score in zip(
                self.players,
                (40_000, 30_000, 20_000, 9_000),
            )
        }

        response = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertIn("100000", str(response.data))

    def test_submit_scores_completes_match_and_updates_statistics(self):
        created = self.create_match()
        scores = {
            player.player_id: score
            for player, score in zip(
                self.players,
                (40_000, 30_000, 20_000, 10_000),
            )
        }

        response = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["status"], Match.Status.COMPLETED)
        self.assertEqual(
            response.data["rating_calculation_status"],
            "COMPLETED",
        )
        self.assertEqual(response.data["score_submitted_by"], self.players[0].player_id)
        self.players[0].statistics.refresh_from_db()
        self.players[0].rating_profile.refresh_from_db()
        self.assertEqual(self.players[0].statistics.total_matches, 1)
        self.assertEqual(self.players[0].statistics.first_count, 1)
        self.assertEqual(self.players[0].rating_profile.current_pt, 0)
        self.assertEqual(str(self.players[0].rating_profile.current_r), "1530.00")
        participant = MatchParticipant.objects.get(
            match_id=created.data["id"],
            player=self.players[0],
        )
        self.assertEqual(participant.total_matches_before, 0)
        self.assertEqual(participant.total_matches_after, 1)
        self.assertTrue(
            RatingTransaction.objects.filter(
                player=self.players[0],
                match_id=created.data["id"],
                event_type=RatingTransaction.EventType.MATCH_SETTLEMENT,
            ).exists()
        )

    def test_r_k_uses_the_same_total_match_count_as_player_statistics(self):
        for player in self.players:
            statistics = player.statistics
            statistics.historical_matches = 400
            statistics.total_matches = 400
            statistics.save(
                update_fields=("historical_matches", "total_matches", "updated_at")
            )
        created = self.create_match()
        response = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {
                "scores": dict(
                    zip(
                        [player.player_id for player in self.players],
                        (40_000, 30_000, 20_000, 10_000),
                    )
                )
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.players[0].rating_profile.refresh_from_db()
        self.players[0].statistics.refresh_from_db()
        participant = MatchParticipant.objects.get(
            match_id=created.data["id"],
            player=self.players[0],
        )
        self.assertEqual(str(self.players[0].rating_profile.current_r), "1506.00")
        self.assertEqual(self.players[0].statistics.total_matches, 401)
        self.assertEqual(participant.total_matches_before, 400)
        self.assertEqual(participant.total_matches_after, 401)

    def test_records_returns_completed_matches(self):
        created = self.create_match()
        scores = {
            player.player_id: score
            for player, score in zip(
                self.players,
                (40_000, 30_000, 20_000, 10_000),
            )
        }
        self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )

        response = self.client.get(reverse("record-list"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["count"], 1)
        self.assertEqual(
            [item["rank"] for item in response.data["results"][0]["participants"]],
            [1, 2, 3, 4],
        )

    def test_record_summary_returns_totals_rank_and_recent_placements(self):
        profiles = [player.rating_profile for player in self.players]
        for profile, pt in zip(profiles, (820, 820, 700, 900)):
            profile.current_rank = "三段"
            profile.current_pt = pt
            profile.save(update_fields=("current_rank", "current_pt", "updated_at"))
        created = self.create_match()
        self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {
                "scores": dict(
                    zip(
                        [player.player_id for player in self.players],
                        (40_000, 30_000, 20_000, 10_000),
                    )
                )
            },
            format="json",
        )
        for profile, pt in zip(profiles, (820, 820, 700, 900)):
            profile.current_rank = "三段"
            profile.current_pt = pt
            profile.save(update_fields=("current_rank", "current_pt", "updated_at"))

        response = self.client.get(reverse("record-summary"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["player_id"], self.players[0].player_id)
        self.assertEqual(response.data["venue_rank"], 2)
        self.assertEqual(response.data["rating"]["promotion_required_pt"], 1200)
        self.assertEqual(response.data["statistics"]["total_matches"], 1)
        self.assertEqual(response.data["statistics"]["first_rate"], 1.0)
        self.assertEqual(response.data["average_rank"], 1.0)
        self.assertEqual(len(response.data["recent_placements"]), 1)
        self.assertEqual(response.data["recent_placements"][0]["rank"], 1)

    def test_player_record_summary_is_public_to_authenticated_players(self):
        response = self.client.get(
            reverse(
                "player-record-summary",
                args=(self.players[1].player_id,),
            )
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["player_id"], self.players[1].player_id)

    def test_pending_legacy_player_cannot_view_record_summary(self):
        pending_player = Player.objects.create(
            player_id="pending_record_player",
            current_venue=self.venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        _, raw_token = PlayerAccessToken.issue(pending_player)
        self.client.credentials(HTTP_AUTHORIZATION=f"Bearer {raw_token}")

        response = self.client.get(reverse("record-summary"))

        self.assertEqual(response.status_code, status.HTTP_403_FORBIDDEN)

    def test_competition_ranking_skips_rank_after_tie(self):
        for player, pt, current_r in zip(
            self.players,
            (700, 700, 600, 700),
            (1500, 1500, 2000, 1600),
        ):
            profile = player.rating_profile
            profile.current_rank = "三段"
            profile.current_pt = pt
            profile.current_r = current_r
            profile.save(
                update_fields=(
                    "current_rank",
                    "current_pt",
                    "current_r",
                    "updated_at",
                )
            )

        response = self.client.get(
            reverse("player-record-summary", args=(self.players[2].player_id,))
        )

        self.assertEqual(response.data["venue_rank"], 4)

        tied_response = self.client.get(
            reverse("player-record-summary", args=(self.players[0].player_id,))
        )

        self.assertEqual(tied_response.data["venue_rank"], 2)

    def test_venue_ranking_orders_by_rank_before_pt_and_r(self):
        rating_values = (
            ("五段", 0, 1400),
            ("三段", 1100, 1200),
            ("三段", 0, 2200),
            ("1级", 90, 2300),
        )
        for player, (current_rank, current_pt, current_r) in zip(
            self.players, rating_values
        ):
            profile = player.rating_profile
            profile.current_rank = current_rank
            profile.current_pt = current_pt
            profile.current_r = current_r
            profile.save(
                update_fields=(
                    "current_rank",
                    "current_pt",
                    "current_r",
                    "updated_at",
                )
            )

        for expected_rank, player in enumerate(self.players, start=1):
            response = self.client.get(
                reverse("player-record-summary", args=(player.player_id,))
            )
            self.assertEqual(response.data["venue_rank"], expected_rank)

    def test_tenhou_players_rank_by_r_above_other_ranks(self):
        rating_values = (
            ("天凤位", None, 1500),
            ("天凤位", None, 1600),
            ("十段", 3995, 2200),
            ("九段", 3595, 2300),
        )
        for player, (current_rank, current_pt, current_r) in zip(
            self.players, rating_values
        ):
            profile = player.rating_profile
            profile.current_rank = current_rank
            profile.current_pt = current_pt
            profile.current_r = current_r
            profile.save(
                update_fields=(
                    "current_rank",
                    "current_pt",
                    "current_r",
                    "updated_at",
                )
            )

        expected_ranks = (2, 1, 3, 4)
        for player, expected_rank in zip(self.players, expected_ranks):
            response = self.client.get(
                reverse("player-record-summary", args=(player.player_id,))
            )
            self.assertEqual(response.data["venue_rank"], expected_rank)

    def test_venue_ranking_returns_all_initialized_active_players(self):
        rating_values = (
            ("三段", 700, 1500),
            ("五段", 0, 1400),
            ("三段", 700, 1500),
            ("1级", 90, 2300),
        )
        for player, (current_rank, current_pt, current_r) in zip(
            self.players,
            rating_values,
        ):
            profile = player.rating_profile
            profile.current_rank = current_rank
            profile.current_pt = current_pt
            profile.current_r = current_r
            profile.save(
                update_fields=(
                    "current_rank",
                    "current_pt",
                    "current_r",
                    "updated_at",
                )
            )

        response = self.client.get(reverse("venue-ranking"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["venue"]["name"], self.venue.name)
        self.assertEqual(
            [item["player_id"] for item in response.data["players"]],
            [
                self.players[1].player_id,
                self.players[0].player_id,
                self.players[2].player_id,
                self.players[3].player_id,
            ],
        )
        self.assertEqual(
            [item["venue_rank"] for item in response.data["players"]],
            [1, 2, 2, 4],
        )
        self.assertTrue(response.data["players"][1]["is_current_player"])

    def test_venue_ranking_can_open_the_public_players_current_venue(self):
        initialize_player_with_defaults(self.other_player)

        response = self.client.get(
            reverse("venue-ranking"),
            {"player_id": self.other_player.player_id},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(response.data["venue"]["name"], self.other_venue.name)
        self.assertEqual(len(response.data["players"]), 1)
        self.assertEqual(
            response.data["players"][0]["player_id"],
            self.other_player.player_id,
        )
        self.assertFalse(response.data["players"][0]["is_current_player"])

    def test_fortune_ranking_returns_positive_and_negative_values(self):
        match = Match.objects.create(
            venue=self.venue,
            created_by=self.players[0],
            status=Match.Status.COMPLETED,
            is_valid=True,
            completed_at=timezone.now(),
        )
        for player, seat, rank in zip(
            self.players,
            MatchParticipant.Seat.values,
            (2, 1, 3, 4),
        ):
            MatchParticipant.objects.create(
                match=match,
                player=player,
                seat=seat,
                rank=rank,
                final_score=25_000,
                is_active=False,
            )

        response = self.client.get(reverse("fortune-ranking"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        players = response.data["players"]
        self.assertEqual(
            [item["player_id"] for item in players],
            [
                self.players[2].player_id,
                self.players[3].player_id,
                self.players[1].player_id,
            ],
        )
        self.assertEqual(players[0]["fortune_value"], 9.1)
        self.assertEqual(players[0]["win_rate"], 1.0)
        self.assertEqual(players[0]["opponent_average_rank"], 3.0)
        self.assertEqual(players[0]["own_average_rank"], 2.0)
        self.assertEqual(players[-1]["fortune_value"], -9.1)

    def test_record_summary_only_returns_latest_ten_placements_oldest_first(self):
        started_at = timezone.now() - timedelta(days=1)
        expected_ranks = []
        for index in range(11):
            rank = (index % 4) + 1
            expected_ranks.append(rank)
            match = Match.objects.create(
                venue=self.venue,
                created_by=self.players[0],
                status=Match.Status.COMPLETED,
                is_valid=True,
                started_at=started_at + timedelta(minutes=index),
                completed_at=started_at + timedelta(minutes=index + 1),
            )
            MatchParticipant.objects.create(
                match=match,
                player=self.players[0],
                seat=MatchParticipant.Seat.EAST,
                rank=rank,
                final_score=25_000,
                is_active=False,
            )

        response = self.client.get(reverse("record-summary"))

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertEqual(
            [item["rank"] for item in response.data["recent_placements"]],
            expected_ranks[-10:],
        )

    def test_manual_seating_is_preserved(self):
        player_ids = [player.player_id for player in self.players]
        seats = dict(zip(player_ids, MatchParticipant.Seat.values))

        response = self.client.post(
            reverse("match-create"),
            {
                "players": player_ids,
                "automatic_seating": False,
                "seats": seats,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        returned = {
            participant["player_id"]: participant["seat"]
            for participant in response.data["participants"]
        }
        self.assertEqual(returned, seats)

    def test_tied_scores_use_east_south_west_north_order(self):
        player_ids = [player.player_id for player in self.players]
        seats = dict(zip(player_ids, MatchParticipant.Seat.values))
        created = self.client.post(
            reverse("match-create"),
            {
                "players": player_ids,
                "automatic_seating": False,
                "seats": seats,
            },
            format="json",
        )
        response = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {
                "scores": dict(zip(player_ids, (25_000, 25_000, 25_000, 25_000)))
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        ranks = {
            participant["seat"]: participant["rank"]
            for participant in response.data["participants"]
        }
        self.assertEqual(
            ranks,
            {"EAST": 1, "SOUTH": 2, "WEST": 3, "NORTH": 4},
        )

    def test_search_excludes_player_in_active_match(self):
        self.create_match()

        response = self.client.get(reverse("player-search"), {"keyword": "player"})

        self.assertEqual(response.data, [])

    def test_creator_can_open_match_without_participating(self):
        extra_players = []
        for index in range(5, 9):
            player = Player.objects.create(
                player_id=f"helper_target_{index}",
                current_venue=self.venue,
            )
            initialize_player_with_defaults(player)
            VenueVisit.objects.create(
                venue=self.venue,
                player=player,
                checked_in_at=timezone.now(),
            )
            extra_players.append(player)

        response = self.client.post(
            reverse("match-create"),
            {
                "players": [player.player_id for player in extra_players],
                "automatic_seating": True,
            },
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertNotIn(
            self.players[0].player_id,
            [item["player_id"] for item in response.data["participants"]],
        )

    def test_second_score_submission_is_rejected_without_double_settlement(self):
        created = self.create_match()
        scores = dict(
            zip(
                [player.player_id for player in self.players],
                (40_000, 30_000, 20_000, 10_000),
            )
        )
        first = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )
        second = self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )

        self.assertEqual(first.status_code, status.HTTP_200_OK)
        self.assertEqual(second.status_code, status.HTTP_400_BAD_REQUEST)
        self.assertEqual(second.data["error"]["code"], "match_already_completed")
        self.assertEqual(
            RatingTransaction.objects.filter(
                match_id=created.data["id"],
                event_type=RatingTransaction.EventType.MATCH_SETTLEMENT,
            ).count(),
            4,
        )

    def test_completed_match_releases_players_for_next_match(self):
        created = self.create_match()
        player_ids = [player.player_id for player in self.players]
        scores = dict(zip(player_ids, (40_000, 30_000, 20_000, 10_000)))
        self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )

        response = self.client.post(
            reverse("match-create"),
            {"players": player_ids, "automatic_seating": True},
            format="json",
        )

        self.assertEqual(response.status_code, status.HTTP_201_CREATED)
        self.assertFalse(
            MatchParticipant.objects.filter(
                match_id=created.data["id"],
                is_active=True,
            ).exists()
        )

    def test_platform_admin_can_invalidate_and_replay_later_matches(self):
        player_ids = [player.player_id for player in self.players]
        scores = dict(zip(player_ids, (40_000, 30_000, 20_000, 10_000)))
        first = self.create_match()
        self.client.post(
            reverse("match-submit-scores", args=(first.data["id"],)),
            {"scores": scores},
            format="json",
        )
        second = self.create_match()
        self.client.post(
            reverse("match-submit-scores", args=(second.data["id"],)),
            {"scores": scores},
            format="json",
        )
        second_participant = MatchParticipant.objects.get(
            match_id=second.data["id"],
            player=self.players[0],
        )
        self.assertEqual(str(second_participant.r_before), "1530.00")

        administrator = User.objects.create_superuser(
            username="invalidate_admin",
            password="temporary-test-password",
        )
        self.client.credentials()
        self.client.force_login(administrator)
        with CaptureQueriesContext(connection) as queries:
            response = self.client.post(
                reverse(
                    "platform_admin:matches_match_invalidate",
                    args=(first.data["id"],),
                ),
                {"reason": "确认该局为测试误录，需要整体无效化。"},
            )

        profile_selects = [
            query["sql"]
            for query in queries.captured_queries
            if 'FROM "ratings_ratingprofile"' in query["sql"]
        ]
        self.assertTrue(profile_selects)
        for sql in profile_selects:
            self.assertNotIn('JOIN "ratings_playerstatistics"', sql)

        self.assertEqual(response.status_code, status.HTTP_302_FOUND)
        first_match = Match.objects.get(pk=first.data["id"])
        self.assertEqual(first_match.status, Match.Status.COMPLETED)
        self.assertIs(first_match.is_valid, False)
        self.assertEqual(first_match.invalidated_by, administrator)
        self.assertTrue(first_match.invalidated_at)
        self.assertIn("测试误录", first_match.invalid_reason)
        second_participant.refresh_from_db()
        self.assertEqual(str(second_participant.r_before), "1500.00")
        self.players[0].rating_profile.refresh_from_db()
        self.players[0].statistics.refresh_from_db()
        self.assertEqual(str(self.players[0].rating_profile.current_r), "1530.00")
        self.assertEqual(self.players[0].statistics.total_matches, 1)
        self.assertEqual(
            RatingTransaction.objects.filter(match_id=first.data["id"]).count(),
            0,
        )
        self.assertEqual(
            RatingTransaction.objects.filter(match_id=second.data["id"]).count(),
            4,
        )
        self.assertTrue(
            AuditLog.objects.filter(
                match_id=first.data["id"],
                action=AuditLog.Action.INVALIDATE_MATCH,
            ).exists()
        )

    def test_platform_admin_cannot_invalidate_while_any_match_is_in_progress(self):
        player_ids = [player.player_id for player in self.players]
        completed = self.create_match()
        self.client.post(
            reverse("match-submit-scores", args=(completed.data["id"],)),
            {
                "scores": dict(
                    zip(player_ids, (40_000, 30_000, 20_000, 10_000))
                )
            },
            format="json",
        )
        active = self.create_match()
        administrator = User.objects.create_superuser(
            username="replay-requires-idle-admin",
            password="temporary-test-password",
        )
        self.client.credentials()
        self.client.force_login(administrator)

        response = self.client.post(
            reverse(
                "platform_admin:matches_match_invalidate",
                args=(completed.data["id"],),
            ),
            {"reason": "测试全平台空闲限制。"},
        )

        self.assertEqual(response.status_code, status.HTTP_200_OK)
        self.assertContains(response, "存在进行中对局")
        self.assertIs(Match.objects.get(pk=completed.data["id"]).is_valid, True)
        self.assertEqual(
            Match.objects.get(pk=active.data["id"]).status,
            Match.Status.IN_PROGRESS,
        )

    def test_platform_admin_cannot_add_match(self):
        administrator = User.objects.create_superuser(
            username="no-admin-match-create",
            password="temporary-test-password",
        )
        request = RequestFactory().get("/admin/matches/match/add/")
        request.user = administrator
        model_admin = platform_admin_site._registry[Match]

        self.assertFalse(model_admin.has_add_permission(request))

    def test_invalidate_button_only_appears_in_platform_admin(self):
        created = self.create_match()
        scores = dict(
            zip(
                [player.player_id for player in self.players],
                (40_000, 30_000, 20_000, 10_000),
            )
        )
        self.client.post(
            reverse("match-submit-scores", args=(created.data["id"],)),
            {"scores": scores},
            format="json",
        )
        administrator = User.objects.create_superuser(
            username="platform_only_admin",
            password="temporary-test-password",
        )
        venue_staff = User.objects.create_user(
            username="venue_only_staff",
            password="temporary-test-password",
            is_staff=True,
            venue=self.venue,
        )

        self.client.credentials()
        self.client.force_login(administrator)
        platform_response = self.client.get(
            reverse(
                "platform_admin:matches_match_change",
                args=(created.data["id"],),
            )
        )
        self.assertContains(platform_response, "将该对局设为无效")

        self.client.force_login(venue_staff)
        venue_response = self.client.get(
            reverse(
                "venue_admin:matches_match_change",
                args=(created.data["id"],),
            )
        )
        self.assertNotContains(venue_response, "将该对局设为无效")
