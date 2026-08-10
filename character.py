# -*- coding: utf-8 -*-
"""命运角色扩展数据：魂环配置 / 魂骨 / 背包物品。
根据 fate（轮盘结果）自动生成，用 fate 做随机种子保证同一命运结果稳定可复现。

斗罗设定参考：
  · 魂师每 10 级获得一枚魂环（封号斗罗 9 环，神级第 10 环）。
    本程序以「先天魂力」直接决定魂环数量（先天魂力 N → N 枚环），阶位随环序递增。
  · 魂骨分六部位：头骨 / 躯干骨 / 左臂 / 右臂 / 左腿 / 右腿。由魂兽掉落，按掉率随机获得。
  · 背包物品：仙草、暗器、魂导器、资源等。
"""
import random
from fate import collect_rings
from data import RING_LEVELS

# 环序 → 阶位（封号斗罗前 9 环 + 神级第 10 环）
RING_TIER = {
    1: "百年", 2: "百年", 3: "千年", 4: "千年",
    5: "万年", 6: "万年", 7: "万年", 8: "十万年", 9: "十万年", 10: "神级",
}

# 各阶位年限区间（闭区间随机），用于显示「魂环年限」
RING_YEARS = {
    "百年": (100, 900),
    "千年": (1000, 9000),
    "万年": (10000, 99000),
    "十万年": (100000, 990000),
    "神级": (1000000, 1000000),   # 神赐 / 百万年
}

# 各阶位可取来源的魂兽池
SOUL_BEASTS = {
    "百年": ["曼陀罗蛇", "鬼藤", "独狼", "风狒狒", "赤焰虎", "碧水灵蛇",
             "粉红娘娘", "尖刺猪", "四眼猫鹰", "土甲熊"],
    "千年": ["人面魔蛛", "地穴魔蛛", "银月狼王", "赤王", "冰碧帝皇蝎",
             "翡翠天鹅", "鬼豹", "暗魔邪神虎", "幻境水晶", "暗金恐爪熊"],
    "万年": ["泰坦巨猿(二明)", "天青牛蟒(大明)", "冰帝", "雪帝", "魔魂大白鲨",
             "邪魔虎鲸王", "暗魔邪神虎", "暗金恐爪熊", "三头赤魔獒", "千钧蚁皇"],
    "十万年": ["小舞(柔骨兔)", "天青牛蟒", "泰坦巨猿", "雪帝", "冰帝",
               "暗金恐爪熊", "邪眼暴君", "天梦冰蚕", "海神·波赛西(献祭)"],
    "神级": ["神赐魂环", "深海魔鲸王(百万年)", "龙神之血", "修罗神眷顾", "罗刹神力"],
}

# 魂骨六部位：(显示名, 内部key)
BONE_TYPES = [
    ("头骨", "head"),
    ("躯干骨", "torso"),
    ("左臂骨", "left_arm"),
    ("右臂骨", "right_arm"),
    ("左腿骨", "left_leg"),
    ("右腿骨", "right_leg"),
]

BONE_DROP_CHANCE = 0.4   # 每个部位获得魂骨的概率

# 外附魂骨（独立于六部位，由特殊魂兽/献祭掉落，可进化，极稀有）
EXTERNAL_BONE_POOL = [
    ("八蛛矛", "人面魔蛛变异体，蛛矛如臂，可随修为进化、攻防一体的经典外附魂骨"),
    ("六翼紫翼", "极致速度类外附魂骨，双翼展开如紫晶，展翅可瞬息千里"),
    ("邪神钩", "暗魔邪神虎所化，钩刃带吞噬之力，撕裂空间"),
    ("暗金三头獒外附骨", "暗金恐爪熊一族传承，三颗獒首骨，撕咬与防御兼备"),
    ("天青牛蟒外附骨", "大明献祭所化，缠绕如蟒的脊骨，水木双属性"),
    ("海神鲛鲨鳍", "极致水属性外附骨，背鳍化刃，海中战力倍增"),
    ("光明圣龙翼", "光明属性外附骨，龙翼遮天，圣光涤荡邪祟"),
]
BONE_EXTERNAL_CHANCE = 0.7   # 外附魂骨获取概率（通常都有、偶尔没有，便于体验且保留稀有感）

# 交互猎取得到的魂骨部位名 → 人形标记 key
_BONE_KEY_MAP = {
    "左腿魂骨": "left_leg", "右腿魂骨": "right_leg",
    "左手魂骨": "left_arm", "右手魂骨": "right_arm",
    "躯干骨": "torso", "头部骨": "head",
}


def _year_to_tier(years, hint=None):
    """按年限（与交互猎取档位提示）给出阶位标签。"""
    if hint == "献祭":
        return "十万年"
    if years >= 100000:
        return "十万年"
    if years >= 10000:
        return "万年"
    if years >= 1000:
        return "千年"
    if years >= 100:
        return "百年"
    return "十年"

# 背包物品池：(名称, 描述)
ITEM_POOL = [
    ("相思断肠红", "仙草之王，服之可洗髓伐骨、根基大涨"),
    ("八角玄冰草", "极寒仙草，冰属性体质者服之有大造化"),
    ("烈火杏娇疏", "极致火属性仙草，与玄冰草互斥"),
    ("奇茸通天菊", "仙草，强筋壮骨、提升体质"),
    ("幽香绮罗仙品", "解毒圣品，可解世间百毒"),
    ("水晶血龙参", "温养气血的顶级药材"),
    ("望穿秋水露", "提升精神力的仙草"),
    ("诸葛神弩", "暗器，穿透力极强，克制成蹊魂师"),
    ("含沙射影", "机括类暗器，阴毒难防"),
    ("观音有泪", "暗器绝技，泪化箭，无坚不摧"),
    ("佛怒唐莲", "暗器之王，范围毁灭性杀伤"),
    ("暴雨梨花针", "一次性暗器，瞬间爆发"),
    ("定装魂导炮弹", "魂导武器，破坏力惊人"),
    ("九级定装魂导器", "顶级魂导器，战略级"),
    ("海神三叉戟", "超神器，重十万八千斤，海神传承"),
    ("修罗魔剑", "超神器，杀戮之神传承"),
    ("外附魂骨·八蛛矛", "外附魂骨，可进化，攻防一体"),
    ("神秘残卷", "记载失传秘法的残页"),
    ("金币×10000", "通用货币，可在大陆采买"),
    ("高阶魂导核心", "魂导器核心组件"),
]


def _seed(fate):
    try:
        return hash(tuple(sorted((k, str(v)) for k, v in fate.items()))) & 0xFFFFFFFF
    except Exception:
        return 12345


def _parse_age(age_str):
    if not age_str:
        return "—"
    if "刚出生" in age_str:
        return "刚出生"
    return age_str


def build_character(fate, current_level=None):
    """根据命运结果生成完整角色扩展数据。返回 dict。

    current_level: 当前魂力（修炼中取 g['level']，完结后取最终魂力）。
    若提供，则魂环列表会按「当前等级 ≥ 该环阈值」过滤——
    否则一旦曾被改命/反噬事件把魂力压回去，就会出现「1 级却有 1 枚魂环」的怪现象。
    """
    rng = random.Random(_seed(fate))
    innate = int(fate.get("先天魂力", 1) or 1)
    age_str = fate.get("年龄", "")

    # —— 魂环配置（优先用交互猎取结果；无则回退到按先天魂力确定性生成）——
    rings_interactive = collect_rings(fate, current_level=current_level)
    if rings_interactive:
        rings = []
        for rg in rings_interactive:
            yrs = rg.get("years") or 0
            tier = _year_to_tier(yrs, rg.get("years_tier"))
            beast = rg.get("beast") or "—"
            src = beast
            if rg.get("years_tier") == "献祭":
                src = f"{beast}·十万年献祭"
            rings.append({
                "index": rg["index"], "tier": tier,
                "years": yrs, "source": src,
            })
        # 魂骨来自交互猎取（魂骨判定 / 魂骨部位）
        bones = []
        external = None
        for rg in rings_interactive:
            b = rg.get("bone")
            if not b:
                continue
            if b == "外附魂骨":
                external = {
                    "type": "外附魂骨", "name": b, "key": "external",
                    "tier": _year_to_tier(rg.get("years") or 0, rg.get("years_tier")),
                    "years": rg.get("years") or 0,
                    "source": rg.get("beast") or "魂兽掉落",
                    "desc": "交互猎取所得之外附魂骨",
                }
            else:
                bones.append({
                    "type": b, "key": _BONE_KEY_MAP.get(b),
                    "tier": _year_to_tier(rg.get("years") or 0, rg.get("years_tier")),
                    "years": rg.get("years") or 0,
                    "source": rg.get("beast") or "魂兽掉落",
                })
    else:
        # 回退：按先天魂力确定性生成（旧逻辑，兼容无交互猎取数据的 fate）
        rings = []
        for i in range(1, innate + 1):
            tier = RING_TIER.get(i, "神级")
            lo, hi = RING_YEARS[tier]
            years = rng.randint(lo, hi)
            beast = rng.choice(SOUL_BEASTS[tier])
            rings.append({"index": i, "tier": tier, "years": years, "source": beast})

        # —— 魂骨（六部位，按掉率）——
        bones = []
        for bname, bkey in BONE_TYPES:
            if rng.random() < BONE_DROP_CHANCE:
                tier = rng.choice(["万年", "十万年"])
                lo, hi = RING_YEARS[tier]
                years = rng.randint(lo, hi)
                beast = rng.choice(SOUL_BEASTS[tier])
                bones.append({
                    "type": bname, "key": bkey, "tier": tier,
                    "years": years, "source": beast,
                })

        # —— 外附魂骨（独立掉落，可进化）——
        external = None
        if rng.random() < BONE_EXTERNAL_CHANCE:
            ex_name, ex_desc = rng.choice(EXTERNAL_BONE_POOL)
            ex_tier = rng.choice(["万年", "十万年"])
            lo, hi = RING_YEARS[ex_tier]
            ex_years = rng.randint(lo, hi)
            external = {
                "type": "外附魂骨", "name": ex_name, "key": "external",
                "tier": ex_tier, "years": ex_years, "source": ex_name,
                "desc": ex_desc,
            }

    # —— 背包物品 ——
    # 只显示命运中实际获得的物品（不再随机补足到 3~6 件）。
    # 之前会从 ITEM_POOL 随机抽几个「大陆流通」物品塞进去，但用户从未真正得到过它们，
    # 会让「抽奖抽到魂铁石」结果里多出含沙射影、海神三叉戟等莫名其妙的物品，违反直觉。
    items = list(fate.get("背包物品", []) or [])

    # —— 按当前魂力过滤魂环（兜底处理「回退」分支的先天魂力生成）——
    # 交互猎取分支已在 collect_rings() 内按 current_level 过滤；此处只兜底 else 分支。
    if current_level is not None:
        rings = [r for r in rings
                 if current_level >= RING_LEVELS[r["index"] - 1]]

    # —— 年度事件带来的「额外魂环 / 魂骨」（v28）——
    ev_rings = []
    for rr in fate.get("事件魂环", []) or []:
        yrs = rr.get("years") or 0
        ev_rings.append({
            "type": rr.get("type"), "beast": rr.get("beast"),
            "years": yrs, "tier": _year_to_tier(yrs),
        })
    ev_bones = []
    for bb in fate.get("事件魂骨", []) or []:
        part = bb.get("part")
        yrs = bb.get("years") or 0
        ext = bb.get("external", False)
        key = "external" if ext else _BONE_KEY_MAP.get(part)
        ev_bones.append({
            "type": part, "key": key, "external": ext,
            "tier": _year_to_tier(yrs), "years": yrs,
            "source": "年度事件",
        })

    return {
        "age": _parse_age(age_str),
        "innate": innate,
        "rings": rings,
        "bones": bones,
        "external": external,
        "items": items,
        "gold": fate.get("金魂币", 0),
        "stamina": fate.get("体力", 0),
        "stamina_max": fate.get("体力上限", 200),
        "domains": list(fate.get("领域", []) or []),
        "god": fate.get("神位资格"),
        "event_rings": ev_rings,
        "event_bones": ev_bones,
    }


if __name__ == "__main__":
    sample = {
        "性别": "男", "魅力": "俊美", "出生地": "圣魂村",
        "所处时代": "唐三时代", "年龄": "8岁",
        "武魂类型": "兽武魂", "本命武魂": "蓝银草", "先天魂力": 9,
        "双生武魂": False,
    }
    ch = build_character(sample)
    print("年龄:", ch["age"], " 先天魂力:", ch["innate"])
    print(f"魂环 {len(ch['rings'])} 枚:")
    for r in ch["rings"]:
        print(f"  第{r['index']}环 {r['tier']} {r['years']}年 来源:{r['source']}")
    print(f"魂骨 {len(ch['bones'])} 块:")
    for b in ch["bones"]:
        print(f"  {b['type']} {b['tier']} {b['years']}年 来源:{b['source']}")
    print("背包:")
    for it in ch["items"]:
        print(f"  {it['name']} — {it['desc']}")
