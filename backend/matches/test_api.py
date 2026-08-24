from django.urls import reverse
from django.utils import timezone
from rest_framework import status
from rest_framework.test import APITestCase

from accounts.models import Player, PlayerAccessToken
from matches.models import Match, MatchParticipant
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
            "PENDING_RULESET",
        )
        self.players[0].statistics.refresh_from_db()
        self.assertEqual(self.players[0].statistics.total_matches, 1)
        self.assertEqual(self.players[0].statistics.first_count, 1)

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
