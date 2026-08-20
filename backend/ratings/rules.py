from decimal import Decimal


RULESET_CODE = "GM-RIICHI-4P-HANCHAN"
RULESET_VERSION = "1.0"
RULESET_IDENTIFIER = "GM-RIICHI-4P-HANCHAN-V1"

RANK_RULES = (
    ("新人", 20),
    ("9级", 20),
    ("8级", 20),
    ("7级", 20),
    ("6级", 40),
    ("5级", 60),
    ("4级", 80),
    ("3级", 100),
    ("2级", 100),
    ("1级", 100),
    ("初段", 400),
    ("二段", 800),
    ("三段", 1200),
    ("四段", 1600),
    ("五段", 2000),
    ("六段", 2400),
    ("七段", 2800),
    ("八段", 3200),
    ("九段", 3600),
    ("十段", 4000),
    ("天凤位", None),
)
RANK_CHOICES = tuple((rank, rank) for rank, _ in RANK_RULES)
RANK_PROMOTION_REQUIREMENTS = dict(RANK_RULES)


def rank_pt_validation_error(rank, pt, *, allow_empty=False):
    if allow_empty and not rank and pt is None:
        return None
    if rank not in RANK_PROMOTION_REQUIREMENTS:
        return "请选择规则中存在的段位。"
    promotion_requirement = RANK_PROMOTION_REQUIREMENTS[rank]
    if rank == "天凤位":
        if pt is not None:
            return "天凤位不再计算 PT，当前 PT 应留空。"
        return None
    if pt is None:
        return "该段位必须填写当前 PT。"
    if pt < 0:
        return "当前 PT 不能为负数。"
    if pt >= promotion_requirement:
        return f"{rank}的当前 PT 必须小于升段要求 {promotion_requirement}。"
    return None

NEW_PLAYER_RANK = "新人"
NEW_PLAYER_PT = 0
NEW_PLAYER_R = Decimal("1500.00")
NEW_PLAYER_R_CALCULATION_MATCHES = 0
