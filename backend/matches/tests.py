from django.core.exceptions import ValidationError
from django.test import TestCase
from django.utils import timezone

from accounts.models import Player
from matches.models import Match, MatchParticipant
from venues.models import Venue, VenueVisit


class MatchModelTests(TestCase):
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
                player_id=f"player_{index}",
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
        self.match = Match.objects.create(
            venue=self.venue,
            created_by=self.players[0],
        )

    def create_participants(self, scores):
        seats = [
            MatchParticipant.Seat.EAST,
            MatchParticipant.Seat.SOUTH,
            MatchParticipant.Seat.WEST,
            MatchParticipant.Seat.NORTH,
        ]
        for player, seat, score in zip(self.players, seats, scores):
            MatchParticipant.objects.create(
                match=self.match,
                player=player,
                seat=seat,
                final_score=score,
            )

    def test_completion_requires_total_of_100000(self):
        self.create_participants((40_000, 30_000, 20_000, 9_900))

        with self.assertRaisesMessage(ValidationError, "100000"):
            self.match.validate_completion()

    def test_assign_ranks_uses_score_order(self):
        self.create_participants((25_000, 40_000, 10_000, 25_000 + 0))
        self.match.assign_ranks()

        ranks = {
            participant.player_id: participant.rank
            for participant in self.match.participants.all()
        }
        self.assertEqual(ranks[self.players[1].id], 1)
        self.assertEqual(ranks[self.players[0].id], 2)
        self.assertEqual(ranks[self.players[3].id], 3)
        self.assertEqual(ranks[self.players[2].id], 4)

    def test_cross_venue_player_cannot_join(self):
        other_player = Player.objects.create(
            player_id="other_player",
            current_venue=self.other_venue,
        )
        participant = MatchParticipant(
            match=self.match,
            player=other_player,
            seat=MatchParticipant.Seat.EAST,
        )

        with self.assertRaisesMessage(ValidationError, "当前雀庄"):
            participant.full_clean()

    def test_pending_legacy_player_cannot_join(self):
        pending_player = Player.objects.create(
            player_id="pending_player",
            current_venue=self.venue,
            status=Player.Status.PENDING_LEGACY_RATING,
        )
        participant = MatchParticipant(
            match=self.match,
            player=pending_player,
            seat=MatchParticipant.Seat.EAST,
        )

        with self.assertRaisesMessage(ValidationError, "状态正常"):
            participant.full_clean()

    def test_active_match_locks_player_profile_fields(self):
        MatchParticipant.objects.create(
            match=self.match,
            player=self.players[0],
            seat=MatchParticipant.Seat.EAST,
        )
        self.players[0].phone = "13800000001"

        with self.assertRaisesMessage(ValidationError, "玩家在对局内"):
            self.players[0].save()
