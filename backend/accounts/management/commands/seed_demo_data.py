from django.core.management.base import BaseCommand

from accounts.models import Player, PlayerAccessToken
from ratings.services import initialize_player_with_defaults
from venues.models import Venue


class Command(BaseCommand):
    help = "创建本地 API 测试所需的雀庄、四名玩家和登录令牌。"

    def handle(self, *args, **options):
        venue, _ = Venue.objects.update_or_create(
            code="jyansou-demo-chengdu",
            defaults={
                "name": "演示雀庄",
                "status": Venue.Status.ACTIVE,
            },
        )

        player_ids = (
            "demo_east",
            "demo_south",
            "demo_west",
            "demo_north",
        )
        players = []
        for player_id in player_ids:
            player, _ = Player.objects.update_or_create(
                player_id=player_id,
                defaults={
                    "current_venue": venue,
                    "status": Player.Status.ACTIVE,
                    "initialization_source": (
                        Player.InitializationSource.NEW_PLAYER_DEFAULT
                    ),
                },
            )
            if not player.rating_profile.is_initialized:
                player = initialize_player_with_defaults(player)
            players.append(player)

        _, raw_token = PlayerAccessToken.issue(players[0], lifetime_days=30)

        self.stdout.write(self.style.SUCCESS("演示数据已准备完成。"))
        self.stdout.write(f"雀庄：{venue.name}")
        self.stdout.write(f"玩家：{', '.join(player_ids)}")
        self.stdout.write("请复制下面的测试令牌；数据库中不会保存它的明文：")
        self.stdout.write(self.style.WARNING(raw_token))
        self.stdout.write("退出演示账号后，可在微信开发者工具 Console 执行：")
        self.stdout.write(
            f'wx.setStorageSync("gumiaomahjong_access_token", "{raw_token}"); '
            'wx.reLaunch({ url: "/pages/home/index" })'
        )
