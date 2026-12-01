"""常用饮片目录。

每种饮片登记：质地类别（决定吸水系数与默认煎煮类别）、
特殊处理标记（先煎/后下/包煎/另炖/烊化/冲服）。
目录没有收录的饮片按 regular 处理并给出告警，由药师复核，绝不静默猜标记。

字段说明
--------
cls: mineral 矿石 | shell 贝壳甲骨 | toxic 毒麻 | aromatic 芳香
     flower 花叶 | regular 普通根藤果 | gelatinous 胶类 | powder 冲粉
mark: None | xianjian | houxia | baojian | lingdun | yanghua | chongfu
prefry_kind: 仅先煎药有，mineral/shell/toxic，决定先煎时长
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Herb:
    name: str
    cls: str
    mark: str | None = None
    prefry_kind: str | None = None


# 先煎类
_XIANJIAN = [
    # 矿石类，先煎 20 分钟
    ("石膏", "mineral", "mineral"),
    ("磁石", "mineral", "mineral"),
    ("代赭石", "mineral", "mineral"),
    ("寒水石", "mineral", "mineral"),
    ("龙骨", "mineral", "mineral"),
    ("牡蛎", "shell", "mineral"),      # 贝壳按矿物时长先煎
    ("石决明", "shell", "mineral"),
    ("珍珠母", "shell", "mineral"),
    ("瓦楞子", "shell", "mineral"),
    ("龟甲", "shell", "shell"),        # 甲骨类先煎 15 分钟
    ("鳖甲", "shell", "shell"),
    ("穿山甲", "shell", "shell"),
    ("自然铜", "mineral", "mineral"),
    ("海浮石", "mineral", "mineral"),
    # 毒麻类，先煎 30 分钟
    ("附子", "toxic", "toxic"),
    ("川乌", "toxic", "toxic"),
    ("草乌", "toxic", "toxic"),
    ("半夏", "toxic", "toxic"),
    ("天南星", "toxic", "toxic"),
]

# 后下类（出锅前 5 分钟）
_HOUXIA = [
    ("薄荷", "aromatic"),
    ("砂仁", "aromatic"),
    ("白豆蔻", "aromatic"),
    ("藿香", "aromatic"),
    ("佩兰", "aromatic"),
    ("沉香", "aromatic"),
    ("降香", "aromatic"),
    ("大黄", "regular"),
    ("番泻叶", "flower"),
    ("钩藤", "regular"),
    ("苦杏仁", "regular"),
]

# 包煎类（毛茸/细粉/细小种子，装无纺布袋同煎）
_BAOJIAN = [
    ("车前子", "regular"),
    ("葶苈子", "regular"),
    ("旋覆花", "flower"),
    ("枇杷叶", "flower"),
    ("辛夷", "flower"),
    ("蒲黄", "powder"),
    ("海金沙", "powder"),
    ("滑石", "mineral"),
    ("青黛", "powder"),
]

# 另炖类（贵重药，隔水单独炖 2 小时，兑入煎液）
_LINGDUN = [
    ("人参", "regular"),
    ("西洋参", "regular"),
    ("红参", "regular"),
    ("鹿茸", "regular"),
    ("天麻", "regular"),
    ("冬虫夏草", "regular"),
]

# 烊化类（胶类，浓缩后熔化兑入，不进锅同煎）
_YANGHUA = [
    ("阿胶", "gelatinous"),
    ("鹿角胶", "gelatinous"),
    ("龟板胶", "gelatinous"),
    ("鳖甲胶", "gelatinous"),
    ("饴糖", "gelatinous"),
]

# 冲服类（打粉，独立小袋随药液交付，不参与煎煮）
_CHONGFU = [
    ("三七粉", "powder"),
    ("川贝粉", "powder"),
    ("琥珀粉", "powder"),
    ("朱砂", "powder"),
    ("牛黄", "powder"),
    ("麝香", "powder"),
]

# 普通饮片（无特殊处理，按质地给吸水类别）
_REGULAR = [
    ("黄芪", "regular"), ("党参", "regular"), ("白术", "regular"),
    ("茯苓", "regular"), ("甘草", "regular"), ("当归", "regular"),
    ("川芎", "regular"), ("白芍", "regular"), ("熟地黄", "regular"),
    ("生地黄", "regular"), ("柴胡", "regular"), ("黄芩", "regular"),
    ("黄连", "regular"), ("黄柏", "regular"), ("栀子", "regular"),
    ("金银花", "flower"), ("连翘", "regular"), ("板蓝根", "regular"),
    ("桔梗", "regular"), ("陈皮", "aromatic"), ("枳实", "regular"),
    ("厚朴", "aromatic"), ("泽泻", "regular"), ("猪苓", "regular"),
    ("丹参", "regular"), ("红花", "flower"), ("桃仁", "regular"),
    ("益母草", "regular"), ("山楂", "regular"), ("麦芽", "regular"),
    ("谷芽", "regular"), ("神曲", "regular"), ("莲子", "regular"),
    ("山药", "regular"), ("薏苡仁", "regular"), ("麻黄", "aromatic"),
    ("桂枝", "aromatic"), ("防风", "regular"), ("荆芥", "aromatic"),
    ("葛根", "regular"), ("升麻", "regular"), ("知母", "regular"),
    ("麦冬", "regular"), ("玄参", "regular"), ("牡丹皮", "regular"),
    ("赤芍", "regular"), ("延胡索", "regular"), ("郁金", "regular"),
    ("香附", "aromatic"), ("木香", "aromatic"), ("乌药", "regular"),
    ("酸枣仁", "regular"), ("远志", "regular"), ("五味子", "regular"),
    ("山茱萸", "regular"), ("枸杞子", "regular"), ("菊花", "flower"),
    ("桑叶", "flower"), ("杏仁", "regular"), ("百部", "regular"),
    ("紫菀", "flower"), ("款冬花", "flower"), ("瓜蒌", "regular"),
    ("半夏曲", "regular"), ("竹茹", "regular"), ("茯苓皮", "regular"),
    # 常用炮制与鲜药
    ("生姜", "regular"), ("大枣", "regular"), ("炒白术", "regular"),
    ("炙甘草", "regular"), ("法半夏", "toxic"), ("女贞子", "regular"),
    ("墨旱莲", "regular"), ("艾叶", "flower"),
]


def _build_catalog():
    catalog = {}
    for name, cls, pk in _XIANJIAN:
        catalog[name] = Herb(name, cls, "xianjian", pk)
    for name, cls in _HOUXIA:
        catalog[name] = Herb(name, cls, "houxia")
    for name, cls in _BAOJIAN:
        catalog[name] = Herb(name, cls, "baojian")
    for name, cls in _LINGDUN:
        catalog[name] = Herb(name, cls, "lingdun")
    for name, cls in _YANGHUA:
        catalog[name] = Herb(name, cls, "yanghua")
    for name, cls in _CHONGFU:
        catalog[name] = Herb(name, cls, "chongfu")
    for name, cls in _REGULAR:
        catalog[name] = Herb(name, cls)
    return catalog


HERB_CATALOG: dict[str, Herb] = _build_catalog()


def lookup(name: str) -> Herb | None:
    return HERB_CATALOG.get(name.strip())
