from django.test import TestCase

from accounts.models import Player
from venues.models import Venue


class RatingProfileTests(TestCase):
    def test_profile_starts_uninitialized(self):
        venue = Venue.objects.create(
            name="成都店",
            code="chengdu",
        )
        player = Player.objects.create(
            player_id="new_player",
            current_venue=venue,
        )

        self.assertFalse(player.rating_profile.is_initialized)
