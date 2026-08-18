from django.db.models.signals import post_save
from django.dispatch import receiver

from accounts.models import Player
from ratings.models import PlayerStatistics, RatingProfile


@receiver(post_save, sender=Player)
def create_player_rating_records(sender, instance, created, **kwargs):
    if not created:
        return
    RatingProfile.objects.get_or_create(player=instance)
    PlayerStatistics.objects.get_or_create(player=instance)
