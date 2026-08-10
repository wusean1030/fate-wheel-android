# -*- coding: utf-8 -*-
"""
命运轮盘 · 斗罗大陆  —— 命运逻辑（与 GUI 无关，可独立测试）
作者视角：唐家三少

流程（按顺序转动，v31.0 起移除年龄转盘，玩家永远从 0 岁开始）：
  1. 性别        男45 / 女45 / 无性别10
  2. 魅力值      十档（见 data.CHARM）
  3. 出生地      原著地点均匀抽
  4. 所处时代    25 条剧情时间线，各 ~4%
  5. 幼年事件类型  机缘/造化/劫难/无事（各 25%）  ← 取代原「年龄」步
       └ 抽中后：从该类型 5平凡(15%)+3较好(5%)+2极佳(4%)+1极品(2%) 选一具体事件
  6. 武魂类型    七类加权抽
  7. 本命武魂    该类型内抽具体武魂（50个均匀）；5% 概率额外双生第二武魂
  8. 先天魂力    1~10 衰减概率

剧情抉择按年龄分级（v31.0）：
  infant 0-5  → 幼年/家庭  tick 3   (USER 原话: 12 岁不该去协助天斗帝国)
  academy 6-11 → 学院启蒙  tick 5
  youth 12-17  → 少年历练  tick 8
  adult 18-49  → 势力抉择  tick 10  (原 STORY_FACTION_PAIRS 逻辑)
  elder 50+    → 晚年传承  tick 5
"""
import random
import copy

from data import (
    GENDER, CHARM, BIRTH_PLACES, TIMELINE, CHARM_SCORES,
    AGE_NORMAL, AGE_OTHER, CHILD_EVENT_KINDS,
    MARTIAL_TYPE_WEIGHTS, MARTIAL_SOULS, TWIN_CHANCE, SOUL_POWER,
    BIRTH_PLACE_CATEGORY, martial_quality, soul_tier, soul_growth_range,
    soul_growth_brackets, SOUL_POWER_CAP, SOUL_GROWTH_BASE,
    CHILD_REWARD_POOL,
    soul_growth_ticks, soul_growth_tick_weights, soul_growth_bracket_label,
    RING_LEVELS, BEAST_TYPE_WEIGHTS, EMPEROR_BEAST,
    beast_options, beast_info, LEVEL_YEAR_CONFIG, YEAR_BUCKET_WEIGHTS,
    year_draw, crisis_probs, crisis_options,
    BONE_JUDGE_WEIGHTS, BONE_WHEEL, MUTATION_WHEEL, BACKLASH_WHEEL,
    EVENT_GATE, EVENT_TYPE_WEIGHTS, NORMAL_EVENTS, SPECIAL_EVENTS,
    MISSION_EVENTS, FATE_EVENTS, BACKLASH_EVENTS,
    HERB_WHEEL, HERB_EFFECTS, DOMAIN_WHEEL, GOD_RANK_WHEEL, GODS_BY_RANK,
    GOD_EXAM_REWARD_WHEEL, GOD_EXAM_REWARD_DESC, god_exam_goals, _CHINESE_ORDINAL,
    YEAR_100K_RANGE,
    herb_options, domain_options, god_rank_options, god_specific_options,
    year_100k_draw,
    # v30.6 剧情引擎
    TIMELINE_INFO, timeline_era_of, ERA_CHRONICLE, ERA_DECISIONS, compute_ending,
    # v30.7 势力亲和度
    FACTIONS, AFFINITY_TIERS, AFFINITY_REWARD_POOLS, STORY_FACTION_PAIRS,
    AFFINITY_BASE,
    # v31.0 分龄剧情抉择
    STORY_CHOICES_BY_AGE, AFFINITY_TICK_BY_AGE, age_tier_of,
)


def weighted_choice(pairs, rng=random):
    items = [p[0] for p in pairs]
    weights = [p[1] for p in pairs]
    return rng.choices(items, weights=weights, k=1)[0]


def pick_index(options, rng=random):
    if not options:
        return 0
    total = sum(w for _, w in options)
    if total <= 0:
        return 0
    r = rng.random() * total
    cum = 0
    for i, (_, w) in enumerate(options):
        cum += w
        if r < cum:
            return i
    return len(options) - 1


_TIER_NAME = {"普": "普通(1-5级)", "良": "优良(6-9级)", "满": "先天满魂力"}


def soul_age_title(level):
    """斗罗大陆魂师等级称号（用于结局风味展示）。"""
    if level < 10:   return "魂士"
    if level < 20:   return "魂师"
    if level < 30:   return "大魂师"
    if level < 40:   return "魂尊"
    if level < 50:   return "魂宗"
    if level < 60:   return "魂王"
    if level < 70:   return "魂帝"
    if level < 80:   return "魂圣"
    if level < 90:   return "魂斗罗"
    if level < 95:   return "封号斗罗"
    if level < 99:   return "超级斗罗"
    return "极限斗罗"


def level_lifespan(level):
    """魂师天年随修为递增——斗罗大陆铁律：魂师等级越高，寿元越悠长。
    这是世界观设定，体现「修炼等级越高活得越久」，而非固定寿命。"""
    if level < 10:   return 70    # 魂士：与常人相仿
    if level < 20:   return 110   # 魂师：初窥门径，寿过百年
    if level < 30:   return 150   # 大魂师
    if level < 40:   return 200   # 魂尊
    if level < 50:   return 280   # 魂宗
    if level < 60:   return 380   # 魂王
    if level < 70:   return 520   # 魂帝
    if level < 80:   return 700   # 魂圣
    if level < 90:   return 950   # 魂斗罗
    if level < 95:   return 1200  # 封号斗罗：天年千载
    if level < 99:   return 1600  # 超级斗罗
    return 2000              # 极限斗罗：寿元两千载


def _bracket_label(a0, a1):
    return f"{a0}岁+" if a1 >= 999 else f"{a0}-{a1}岁"


# 每个步骤在 fate 中写入的字段，用于「重新抽本步」时回退
_STEP_CLEAN = {
    "性别": ["性别"],
    "魅力值": ["魅力"],
    "出生地": ["出生地"],
    "所处时代": ["所处时代"],
    "年龄": ["年龄", "投生角色", "幼年分支"],
    "幼年事件类型": ["幼年事件类型", "幼年事件", "幼年事件等级"],
    "幼年事件·详情": ["幼年事件", "幼年事件等级"],
    "武魂类型": ["武魂类型"],
    "本命武魂": ["本命武魂", "第二武魂", "双生武魂"],
    "先天魂力": ["先天魂力"],
    "魂力修炼": ["修炼类别", "修炼档位", "最终魂力", "最终年龄", "修炼封顶", "修炼分段", "寿元", "魂师称号"],
    # 年度事件系统（v28）
    "年度事件": ["年度事件"],
    "事件类型": ["当前事件类型"],
    # 注意：「当前事件类型」由「事件类型」步写入，重抽「具体事件」时不能清掉它，
    # 否则重跑具体事件会因类型缺失而拿到空选项（崩溃）。故具体事件仅清自身字段。
    "具体事件": ["当前事件"],
    "仙草转盘": ["仙草_本次"],
    "领域转盘": ["领域_本次"],
    "神等级转盘": ["神位_阶"],
    # 「神位_阶」由「神等级转盘」写入，重抽「具体神位转盘」不能清掉它，否则崩溃。
    "具体神位转盘": ["神位资格"],
    "魂兽类型·十万年魂环": ["事件魂环_类型"],
    "魂兽·十万年魂环": ["事件魂环_魂兽"],
    "年限·十万年魂环": ["事件魂环_年限"],
    "魂骨部位·十万年魂骨": ["事件魂骨_部位"],
    "魂骨年限·十万年魂骨": ["事件魂骨_年限"],
    # 神考系统（v30）：任务步仅显示、判定步可能致死、奖励步落地增益。
    # 任务/判定步不写持久命运字段（目标由年龄反推），重抽时由级联移除后代步即可。
    "神考·奖励": [],
    "神考1·判定": ["游戏结束", "结束原因"],
    "神考2·判定": ["游戏结束", "结束原因"],
    "神考3·判定": ["游戏结束", "结束原因"],
    "神考4·判定": ["游戏结束", "结束原因"],
    "神考5·判定": ["游戏结束", "结束原因"],
    "神考6·判定": ["游戏结束", "结束原因"],
    "神考7·判定": ["游戏结束", "结束原因"],
    "神考8·判定": ["游戏结束", "结束原因"],
    "神考9·判定": ["游戏结束", "结束原因"],
}

# 事件步写入「列表型」命运字段（回退时需 pop 末项），单独记录
_EVENT_LIST_STEPS = {
    "年限·十万年魂环": ("事件魂环",),
    "魂骨年限·十万年魂骨": ("事件魂骨",),
}

# 子轮盘步名（用于 undo 时清理连锁子步）
_SUBWHEEL_NAMES = {
    "仙草转盘", "领域转盘", "神等级转盘", "具体神位转盘",
    "魂兽类型·十万年魂环", "魂兽·十万年魂环", "年限·十万年魂环",
    "魂骨部位·十万年魂骨", "魂骨年限·十万年魂骨", "魂骨年限·外附魂骨",
}


class FateRoller:
    """逐步投胎命运生成器。每次 next() 推进一个步骤。"""

    # 魂环猎取阶段每次「重新猎取」消耗的体力（涵盖 魂兽类型/魂兽/年限/魂骨判定）。
    RING_REROLL_STAMINA_COST = 20

    def __init__(self, rng=None):
        self.rng = rng or random
        self.fate = {}
        # v31.0：年龄从 0 岁开始（移除年龄转盘）
        self.fate['年龄'] = "0岁"
        self.fate['投生角色'] = None
        self.fate['幼年分支'] = 'child'  # 永远进 child 分支
        self._fixed_pre_age = [
            ("性别", self._gender, lambda: GENDER),
            ("魅力值", self._charm, lambda: CHARM),
            ("出生地", self._place,
                lambda: [(p, 1) for p in BIRTH_PLACES]),
            ("所处时代", self._era,
                lambda: [(t, 5) for t in TIMELINE]),
        ]
        # v31.0：保留 _age_step 仅供内部引用（如测试），不再放入主步骤流
        self._age_step = ("年龄", self._age, self._age_options)
        self._child_kind_step = (
            "幼年事件类型", self._child_event_kind,
            lambda: [(k, 25) for k, _, _ in CHILD_EVENT_KINDS],
        )
        self._child_detail_step = (
            "幼年事件·详情", self._child_event_detail, self._child_event_options,
        )
        self._martial_type_step = (
            "武魂类型", self._martial_type, lambda: MARTIAL_TYPE_WEIGHTS,
        )
        self._martial_soul_step = (
            "本命武魂", self._martial_soul, self._martial_soul_options,
        )
        self._soul_power_step = (
            "先天魂力", self._soul_power, lambda: SOUL_POWER,
        )
        self._soul_growth_step = (
            "魂力修炼", self._soul_growth, self._soul_growth_options,
        )
        # 年度事件系统（v28）：每年修炼前先抽事件转盘
        self._soul_event_step = ("年度事件", self._soul_event, self._soul_event_options)
        # v30.6 剧情抉择：每年一个由斗罗历剧情驱动的抉择转盘（步骤名按年份动态生成）
        self._story_choice_func = self._story_choice
        self._story_choice_opt_func = self._story_choice_options
        self._story_map = {}
        self._event_type_step = ("事件类型", self._event_type, self._event_type_options)
        self._event_detail_step = ("具体事件", self._event_detail, self._event_detail_options)
        # 事件触发的子轮盘（普通·紫芝仙品 / 改命·领域 / 改命·神位 / 改命·十万年环骨 等）
        self._herb_step = ("仙草转盘", self._herb_roll, self._herb_options)
        self._domain_step = ("领域转盘", self._domain_roll, self._domain_options)
        self._god_rank_step = ("神等级转盘", self._god_rank_roll, self._god_rank_options)
        self._god_specific_step = ("具体神位转盘", self._god_specific_roll, self._god_specific_options)
        self._ev_btype_step = ("魂兽类型·十万年魂环", self._ev_btype_roll, self._ev_btype_options)
        self._ev_beast_step = ("魂兽·十万年魂环", self._ev_beast_roll, self._ev_beast_options)
        self._ev_year100k_step = ("年限·十万年魂环", self._ev_year100k_roll, self._ev_year100k_options)
        self._ev_bone_part_step = ("魂骨部位·十万年魂骨", self._ev_bone_part_roll, self._ev_bone_part_options)
        self._ev_bone_year_step = ("魂骨年限·十万年魂骨", self._ev_bone_year_roll, self._ev_bone_year_options)
        self._ev_external_year_step = ("魂骨年限·外附魂骨", self._ev_external_year_roll, self._ev_external_year_options)
        # 神考系统（v30）：每 5 年一考，每考一个「5 年内达成的目标」，
        # 到年限自动判定（达成→奖励转盘+下一考；未达成→身死道消）；9 考全过→继承神位。
        # 步骤名随考次变化：神考N·任务 / 神考N·判定 / 神考N·奖励（N=1..9）。
        # 当前第几考完全由年龄反推（fate['神考状态']['window_start_age']），撤销/重抽天然一致。
        self._god_exam_reward_step = ("神考·奖励", self._god_exam_reward, self._god_exam_reward_options)
        # 魂环猎取阶段：固定子步（类型/魂兽/年限/魂骨判定）+ 懒插入的条件子步（危机/反噬/魂骨部位/变异）
        # 9 环步骤改为"按等级节点动态插入"——不再预置于 _steps 末尾；
        # 每次 _soul_growth 抽完一年后检查新等级，按需把跨过节点（10/20/.../90）
        # 的环步插入到 _steps[index+1] 处，让下一次 next() 直接进入环流程。
        _, self._ring_lib, self._ring_keys = self._make_ring_steps()
        self._rings_done = [False] * len(RING_LEVELS)
        self._parent = []     # 与 _steps 对齐：每步的「父步索引」(-1=原始步骤)
        self._bag_iids = []   # 与 _steps 对齐：每步「已加入背包物品的 iid 列表」（撤销时精确回退）
        self._item_seq = 0    # 背包物品唯一序号（每次加入自增）
        self._missions = []   # 任务事件：待判定/已判定的任务列表
        self._init_meta()
        self._rebuild_steps()
        self.index = 0
        self._growth = None  # 魂力修炼逐年状态（首次进入时初始化）
        self.done = (self.index >= len(self._steps))

    def _rebuild_steps(self):
        # v31.0：永远不放入年龄步；幼年事件（child 分支）总是触发
        self._steps = list(self._fixed_pre_age)
        self._steps.append(self._child_kind_step)
        self._steps.append(self._child_detail_step)
        self._steps.append(self._martial_type_step)
        self._steps.append(self._martial_soul_step)
        self._steps.append(self._soul_power_step)
        self._steps.append(self._soul_growth_step)
        # 每年修炼前先插一个「年度事件」步（第 1 年事件在首次进入修炼时先抽）
        self._steps.insert(len(self._steps) - 1, self._soul_event_step)
        # 9 环步骤不再预置于此处；改为按等级节点在魂力修炼完成后懒插入。
        # 条件子步（危机 / 反噬 / 魂骨部位 / 变异）仍在 next() 中按抽取结果懒插入。
        self._parent = [-1] * len(self._steps)
        self._bag_iids = [[] for _ in self._steps]

    def _sinsert(self, idx, step, parent):
        """插入一个步骤，同时保持 _steps / _parent / _bag_iids 三列表对齐。
        _bag_iids 为本步预留一个空列表，用于记录本步加入背包的物品 iid（撤销时精确移除）。"""
        self._steps.insert(idx, step)
        self._parent.insert(idx, parent)
        self._bag_iids.insert(idx, [])

    def _add_item(self, name, desc, source, cat):
        """把抽到的一件物品追加进背包，并登记本步的 iid 以便撤销时精确回退。
        每件抽取得一条独立记录（不合并数量），重抽/级联撤销按 iid 精确移除，
        保证「数量对得上」。显示层的 ×N 由 GUI 按 (cat,name) 分组计算。"""
        iid = self._item_seq
        self._item_seq += 1
        self.fate.setdefault('背包物品', []).append(
            {"name": name, "desc": desc, "source": source, "cat": cat, "iid": iid})
        if 0 <= self.index < len(self._bag_iids):
            self._bag_iids[self.index].append(iid)

    def _maybe_insert_rings(self, new_level):
        """等级提升后检查节点（10/20/30/40/50/60/70/80/90）：
        把跨过但尚未插入的环步（4 个固定子步）插入到 self._steps[index+1] 处。
        返回插入的环数（0 表示未触发）。"""
        if not hasattr(self, '_rings_done'):
            return 0
        inserted = 0
        insert_at = self.index + 1
        for k, threshold in enumerate(RING_LEVELS):
            if self._rings_done[k]:
                continue
            if new_level < threshold:
                continue
            t_idx = insert_at
            b_idx = insert_at + 1
            y_idx = insert_at + 2
            bj_idx = insert_at + 3
            self._sinsert(t_idx, self._ring_lib[(k + 1, '类型')], self.index)
            self._sinsert(b_idx, self._ring_lib[(k + 1, '魂兽')], t_idx)
            self._sinsert(y_idx, self._ring_lib[(k + 1, '年限')], b_idx)
            self._sinsert(bj_idx, self._ring_lib[(k + 1, '魂骨判定')], y_idx)
            insert_at += 4
            self._rings_done[k] = True
            inserted += 1
        return inserted

    # ---------------- 魂环猎取阶段（9 环 × 子转盘）----------------
    def _make_ring_steps(self):
        """构建 9 枚魂环的所有子步。

        返回：
          fixed : 固定子步列表（类型 / 魂兽 / 年限 / 魂骨判定），直接进主步骤流
          lib   : {(N, kind): (name, roll, opts)} —— 条件子步（危机/反噬/魂骨部位/变异）按需懒插入
          keys  : {name: [fate字段...]} —— 用于「重新抽本步」时精准回退
        并把 self._ring_meta[name] = (N, L, kind) 记下，供 next() 派发懒插入。
        """
        fixed, lib, keys, self._ring_meta = [], {}, {}, {}
        for N, L in enumerate(RING_LEVELS, start=1):
            tag = f"第{N}环（{L}级）"

            # —— 魂兽类型 ——
            def _t_opts(N=N, L=L):
                return BEAST_TYPE_WEIGHTS
            def _t_roll(idx, opts, N=N, L=L):
                t = opts[idx][0]
                self.fate[f'环{N}_类型'] = t
                return (t, f"解锁第 {N} 枚魂环（{L}级）—— 魂兽类型转盘")
            name_t = f"魂兽类型·{tag}"
            lib[(N, '类型')] = (name_t, _t_roll, _t_opts)
            keys[name_t] = [f'环{N}_类型']
            fixed.append(lib[(N, '类型')])

            # —— 魂兽 ——
            def _b_opts(N=N, L=L):
                return beast_options(self.fate.get(f'环{N}_类型'))
            def _b_roll(idx, opts, N=N, L=L):
                name = opts[idx][0]
                info = beast_info(self.fate.get(f'环{N}_类型'), name)
                self.fate[f'环{N}_魂兽'] = name
                self.fate[f'环{N}_魂兽稀有'] = info.get('rarity')
                self.fate[f'环{N}_魂兽强度'] = info.get('strength')
                return (name, f"【{info.get('rarity')}】强度 {info.get('strength')} —— 收入魂环")
            name_b = f"魂兽·{tag}"
            lib[(N, '魂兽')] = (name_b, _b_roll, _b_opts)
            keys[name_b] = [f'环{N}_魂兽', f'环{N}_魂兽稀有', f'环{N}_魂兽强度']
            fixed.append(lib[(N, '魂兽')])

            # —— 年限 ——
            def _y_opts(N=N, L=L):
                return YEAR_BUCKET_WEIGHTS
            def _y_roll(idx, opts, N=N, L=L):
                label = opts[idx][0]
                if label == "基准安全年限":
                    bk, years = "基准", self.rng.randint(*LEVEL_YEAR_CONFIG[L]["safe"])
                elif label == "十万年献祭":
                    bk, years = "献祭", 100000
                else:
                    bk, years = "超限", self.rng.randint(*LEVEL_YEAR_CONFIG[L]["above"])
                self.fate[f'环{N}_年限'] = years
                self.fate[f'环{N}_年限档'] = bk
                self.fate[f'环{N}_危机待触发'] = (bk == "超限")
                if bk in ("基准", "献祭"):
                    # v30.4 修复：安全年份 / 十万年献祭 自动获得该环，
                    # 不再依赖「危机」步的 roll 设置 环{N}_已获得；
                    # 否则 v30.4 之前 重新猎取 步骤会被错误插入（已获得=False）。
                    self.fate[f'环{N}_已获得'] = True
                    self.fate[f'环{N}_反噬待触发'] = False
                note = ("超出安全上限，需渡「危机」！" if bk == "超限"
                        else "十万年献祭，天降机缘，安然必得！" if bk == "献祭"
                        else "落在安全年限，安然吸收。")
                return (f"{years:,} 年（{bk}）", f"第 {N} 环年限 —— {note}")
            name_y = f"年限·{tag}"
            lib[(N, '年限')] = (name_y, _y_roll, _y_opts)
            keys[name_y] = [f'环{N}_年限', f'环{N}_年限档', f'环{N}_危机待触发',
                f'环{N}_已获得', f'环{N}_反噬待触发']  # v30.4：安全年份自动设置 已获得，重抽时需清掉
            fixed.append(lib[(N, '年限')])

            # —— 危机（条件：年限超限）——
            def _c_opts(N=N, L=L):
                base = crisis_options(
                    L, self.fate.get(f'环{N}_年限', 0),
                    self.fate.get('爆体概率减免', 0),
                    self.fate.get('失败概率减免', 0))
                cost = self.RING_REROLL_STAMINA_COST
                sta = self.fate.get('体力', 0)
                # v30.5：用户要求危机转盘上加「重新猎取魂环」按钮。
                # 体力充足时附加一个等权 1 选项，玩家可反复 spin 选纯想要的结果。
                if sta >= cost:
                    base = list(base) + [
                        (f"↺ 重新猎取魂环（消耗{cost}体力，回到本环「魂兽类型」步完整重抽）", 1)
                    ]
                return base
            def _c_roll(idx, opts, N=N, L=L):
                outcome = opts[idx][0]
                self.fate[f'环{N}_危机'] = outcome
                # v30.5：危机转盘内的「重新猎取魂环」分支——
                # 扣体力，回类型步；不再走「爆体 / 失败 / 成功」真正判定
                if isinstance(outcome, str) and outcome.startswith("↺ 重新猎取魂环"):
                    cost = self.RING_REROLL_STAMINA_COST
                    sta = self.fate.get('体力', 0)
                    if sta < cost:
                        # 走到这里说明 opts 已过滤；保留为兜底
                        return ("⚠ 体力不足",
                                f"体力 {sta}/{cost}，无法在危机转盘中重新猎取。")
                    self.fate['体力'] = sta - cost
                    self.undo_ring(N)
                    return (f"↺ 重新猎取魂环（-{cost}体力）",
                            f"从危机转盘中放弃本环，"
                            f"消耗 {cost} 体力、回到「魂兽类型」步完整重抽。")
                if outcome == "爆体而亡":
                    self.fate['游戏结束'] = True
                    self.done = True
                    return ("💥 爆体而亡！", "魂力远超承受，魂环炸裂——游戏结束。")
                if outcome == "吸取失败":
                    self.fate[f'环{N}_反噬待触发'] = True
                    self.fate.pop(f'环{N}_已获得', None)  # 失败不落锁
                    return ("吸取失败", "魂环反噬将至——进入「反噬」转盘")
                # 吸取成功（含基准年限与十万年献祭的安全路径）→ 真正落锁该环
                self.fate[f'环{N}_反噬待触发'] = False
                self.fate[f'环{N}_已获得'] = True
                return ("吸取成功", "魂环安稳融入，魂力大涨！")
            name_c = f"危害·{tag}吸取"   # v30.5：用户截图显示为「危害」而非「危机」
            lib[(N, '危机')] = (name_c, _c_roll, _c_opts)
            keys[name_c] = [f'环{N}_危机', f'环{N}_反噬待触发', f'环{N}_已获得']
            # 注意：危机不是「固定子步」（只在超限时懒插入），不能 fixed.append

            # —— 反噬（条件：吸取失败）——
            def _r_opts(N=N, L=L):
                return BACKLASH_WHEEL
            def _r_roll(idx, opts, N=N, L=L):
                res = opts[idx][0]
                self.fate[f'环{N}_反噬'] = res
                return (res, "吸取失败后的反噬后果")
            name_r = f"反噬·{tag}"
            lib[(N, '反噬')] = (name_r, _r_roll, _r_opts)
            keys[name_r] = [f'环{N}_反噬']

            # —— 魂骨判定 ——
            def _bj_opts(N=N, L=L):
                return BONE_JUDGE_WEIGHTS
            def _bj_roll(idx, opts, N=N, L=L):
                res = opts[idx][0]
                self.fate[f'环{N}_魂骨判定'] = res
                self.fate[f'环{N}_魂骨待触发'] = (res == "掉落魂骨")
                self.fate[f'环{N}_变异待触发'] = (res == "魂兽变异")
                if res == "获取领域":
                    # v30.5：抽取一个领域（与原「双领域」任务同源 DOMAIN_WHEEL），
                    # append 到 fate['领域']，确保 collect_rings / 神位任务 / 展示都能识别。
                    dom = weighted_choice(DOMAIN_WHEEL, self.rng)[0]
                    self.fate.setdefault('领域', []).append(dom)
                    self.fate[f'环{N}_获取领域'] = dom
                    detail = (f"炼化魂兽余韵，悟得领域：「{dom}」！"
                              f"（此环仍按安全吸收获得，可继续向下推进）")
                else:
                    detail = "魂环猎取后的额外机缘判定"
                return (res, detail)
            name_bj = f"魂骨判定·{tag}"
            lib[(N, '魂骨判定')] = (name_bj, _bj_roll, _bj_opts)
            keys[name_bj] = [f'环{N}_魂骨判定', f'环{N}_魂骨待触发',
                             f'环{N}_变异待触发', f'环{N}_获取领域']
            fixed.append(lib[(N, '魂骨判定')])

            # —— 魂骨部位（条件：掉落魂骨）——
            def _bn_opts(N=N, L=L):
                return BONE_WHEEL
            def _bn_roll(idx, opts, N=N, L=L):
                bone = opts[idx][0]
                self.fate[f'环{N}_魂骨'] = bone
                return (bone, "获得一块魂骨！")
            name_bn = f"魂骨部位·{tag}"
            lib[(N, '魂骨部位')] = (name_bn, _bn_roll, _bn_opts)
            keys[name_bn] = [f'环{N}_魂骨']

            # —— 魂兽变异（条件：魂兽变异）——
            def _m_opts(N=N, L=L):
                return MUTATION_WHEEL
            def _m_roll(idx, opts, N=N, L=L):
                res = opts[idx][0]
                yrs = self.fate.get(f'环{N}_年限', 0) or 0
                if res == "等级提升1级":
                    self.fate[f'环{N}_等级调整'] = self.fate.get(f'环{N}_等级调整', 0) + 1
                    self.fate[f'环{N}_变异'] = "等级+1"
                elif res == "等级提升3级":
                    self.fate[f'环{N}_等级调整'] = self.fate.get(f'环{N}_等级调整', 0) + 3
                    self.fate[f'环{N}_变异'] = "等级+3"
                elif res == "等级下降1级":
                    self.fate[f'环{N}_等级调整'] = self.fate.get(f'环{N}_等级调整', 0) - 1
                    self.fate[f'环{N}_变异'] = "等级-1"
                elif res == "魂环年限上升15%":
                    new = int(yrs * 1.15)
                    self.fate[f'环{N}_年限'] = new
                    self.fate[f'环{N}_变异'] = f"年限↑15%→{new:,}年"
                elif res == "魂环年限上升5%":
                    new = int(yrs * 1.05)
                    self.fate[f'环{N}_年限'] = new
                    self.fate[f'环{N}_变异'] = f"年限↑5%→{new:,}年"
                else:  # 魂环年限下降10%
                    new = int(yrs * 0.90)
                    self.fate[f'环{N}_年限'] = new
                    self.fate[f'环{N}_变异'] = f"年限↓10%→{new:,}年"
                return (res, f"魂兽变异 —— {self.fate[f'环{N}_变异']}")
            name_m = f"魂兽变异·{tag}"
            lib[(N, '魂兽变异')] = (name_m, _m_roll, _m_opts)
            keys[name_m] = [f'环{N}_变异', f'环{N}_等级调整', f'环{N}_年限']

            # —— 重新猎取（条件：吸取失败 + 反噬/魂骨判定后环仍未获得）——
            # v30.4：在魂骨判定 / 魂骨部位 / 魂兽变异 之后若 环{N}_已获得=False
            # 懒插入本步；玩家可选择「重新猎取」扣 20 体力走 undo_ring(N) 回到
            # 「魂兽类型」步整环重抽，或「放弃本环」继续推进。
            def _rr_opts(N=N, L=L):
                cost = self.RING_REROLL_STAMINA_COST
                sta = self.fate.get('体力', 0)
                if sta < cost:
                    # 体力不足：仅显示「放弃本环」
                    return [("放弃本环（继续）", 1)]
                # 等权 1:1：玩家可反复 spin 至中意项
                return [
                    (f"重新猎取（消耗{cost}体力）", 1),
                    ("放弃本环（继续）", 1),
                ]
            def _rr_roll(idx, opts, N=N, L=L):
                choice = opts[idx][0]
                if choice.startswith("重新猎取"):
                    cost = self.RING_REROLL_STAMINA_COST
                    sta = self.fate.get('体力', 0)
                    if sta < cost:
                        return ("⚠ 体力不足",
                                f"体力 {sta}/{cost}，无法重新猎取本环。")
                    self.fate['体力'] = sta - cost
                    # 找到本环「类型」步位置
                    start = None
                    for i, s in enumerate(self._steps):
                        meta = self._ring_meta.get(s[0])
                        if meta and meta[0] == N and meta[2] == '类型':
                            start = i
                            break
                    if start is None:
                        return ("⚠ 重新猎取失败",
                                "未找到本环类型步，状态异常。")
                    # 清空本环状态 + 移除条件子步
                    # （危机/反噬/魂骨部位/魂兽变异/重新猎取本身 都会被 undo_ring 移除）
                    self.undo_ring(N)
                    # 调整 index 使 next() 落在「类型」步：
                    # undo_ring 把 self.index = start，下一次 += 1 会跳到魂兽，
                    # 故先回退 1。
                    self.index = start - 1
                    cap = self.fate.get('体力上限', 200)
                    return ("🔄 重新猎取",
                            f"已重新猎取第{N}环（扣{cost}体力，"
                            f"剩余{sta - cost}/{cap}），回到「魂兽类型」步整环重抽。")
                return ("放弃本环",
                        f"放弃第{N}环的重新猎取机会，继续推进。")
            name_rr = f"重新猎取·{tag}"
            lib[(N, '重新猎取')] = (name_rr, _rr_roll, _rr_opts)
            keys[name_rr] = []  # 自身不写 fate 字段；undo_ring 已清本环所有字段

            # 记录 meta 供 next() 派发懒插入
            for kind in ('类型', '魂兽', '年限', '危机', '反噬',
                         '魂骨判定', '魂骨部位', '魂兽变异', '重新猎取'):
                nm, _, _ = lib[(N, kind)]
                self._ring_meta[nm] = (N, L, kind)
        return fixed, lib, keys

    def _age_options(self):
        # 1~10 岁各 5% + 12/15/18/24/50/99 按指定占比 = 16 个扇区
        opts = list(AGE_NORMAL)
        opts.extend(AGE_OTHER)
        return opts

    def _child_event_options(self):
        kind = self.fate.get('幼年事件类型')
        if not kind or kind == "无事发生":
            return [("无事发生", 1)]
        lst = dict((k, l) for k, w, l in CHILD_EVENT_KINDS)[kind]
        return [(n, p) for n, t, p in lst]

    def _martial_soul_options(self):
        t = self.fate.get('武魂类型')
        if t and t in MARTIAL_SOULS:
            return [(s, 1) for s in MARTIAL_SOULS[t]]
        return []

    def current_step_name(self):
        if self.index >= len(self._steps):
            return None
        return self._steps[self.index][0]

    def current_options(self):
        if self.index >= len(self._steps):
            return None
        return self._steps[self.index][2]()

    def _gender(self, idx, opts):
        g = opts[idx][0]
        self.fate['性别'] = g
        return (g, "天地旋转，定你皮囊阴阳。")

    def _charm(self, idx, opts):
        c = opts[idx][0]
        self.fate['魅力'] = c
        return (c, "镜中容颜，众生眼中所见。")

    def _place(self, idx, opts):
        p = opts[idx][0]
        self.fate['出生地'] = p
        return (p, "你降生于此方水土。")

    def _era(self, idx, opts):
        e = opts[idx][0]
        self.fate['所处时代'] = e
        info = TIMELINE_INFO.get(e)
        if info:
            self.fate['所处时代年份'] = info[0]
            self.fate['所处时代纪元'] = info[1]
        # 重抽时间线时重置剧情进度（避免旧编年串味）
        self.fate['编年史'] = []
        self.fate['剧情抉择记录'] = []
        self.fate['剧情状态'] = {
            "阵营": "未定", "唐三关系": 0, "羁绊_七怪": 0,
            "上三宗声望": 0, "武魂殿声望": 0,
        }
        # v30.7：跨世清零（用户要求「重开清零」）；可同时被 on_reroll 主动 reset
        self.fate['势力亲和度'] = {fid: AFFINITY_BASE for fid in FACTIONS}
        self.fate['势力亲和度解锁档'] = {fid: 0 for fid in FACTIONS}
        self.fate['势力亲和度记录'] = []
        if info:
            return (f"斗罗历{info[0]}年 · {e}", info[2])
        return (e, "你坠入这条剧情长河的时间节点。")

    def _age(self, idx, opts):
        label = opts[idx][0]
        if label.startswith("投生·"):
            ch = label[3:]
            self.fate['年龄'] = "刚出生（投生原著角色）"
            self.fate['投生角色'] = ch
            self.fate['幼年分支'] = 'child'
            return (f"刚出生 · 投生为「{ch}」",
                    "你承了此人的躯壳，甫一落地。")
        else:
            a = int(label.replace("岁", ""))
            self.fate['年龄'] = f"{a}岁"
            self.fate['投生角色'] = None
            self.fate['幼年分支'] = 'normal' if a >= 6 else 'child'
            return (f"{a}岁", "你落地时的年岁。")

    def _child_event_kind(self, idx, opts):
        kind = opts[idx][0]
        self.fate['幼年事件类型'] = kind
        if kind == "无事发生":
            self.fate['幼年事件'] = "平淡无波，童年至此安然"
            self.fate['幼年事件等级'] = "—"
            self.fate['幼年事件魂力加成'] = 0.0
            self.fate['幼年事件奖励'] = "无"
            return (kind, "童年至此，无风无浪。")
        return (kind, "命运于此类别中再落一子。")

    def _child_event_detail(self, idx, opts):
        item = opts[idx][0]
        tier = "—"
        kind = self.fate.get('幼年事件类型')
        # v31.0 修复：「无事发生」在 CHILD_EVENT_KINDS 中值为 None，旧版 .get(kind, [])
        # 直接返回 None → for 循环崩溃。现改为：无事发生直接走"无奖励"分支。
        if kind and kind != "无事发生":
            lst = dict((k, l) for k, w, l in CHILD_EVENT_KINDS).get(kind) or []
            for n, t, p in lst:
                if n == item:
                    tier = t
                    break
        self.fate['幼年事件'] = item
        self.fate['幼年事件等级'] = tier

        # --- 幼年事件奖励：魂力 +/- 与宝物入背包 ---
        soul_delta = 0.0
        treasure = None
        reward_label = "命运于此埋下伏笔。"
        pool = CHILD_REWARD_POOL.get((kind, tier), []) if kind and tier != "—" else []
        if pool:
            r = self.rng.choice(pool)
            soul_delta = float(r.get("soul_delta", 0.0))
            treasure = r.get("treasure")  # (name, desc) or None
            reward_label = r.get("label", reward_label)
        if treasure:
            # 奖励行直接点出「具体得到了什么物件」，而非笼统剧情文案
            name = treasure[0]
            sign = "+" if soul_delta >= 0 else "-"
            reward_label = f"获得【{name}】（先天魂力 {sign}{abs(soul_delta):.1f}）"
        self.fate['幼年事件魂力加成'] = soul_delta
        self.fate['幼年事件奖励'] = reward_label
        if treasure:
            # 宝物入包（cat=宝物）；撤销时按 iid 精确回退
            self._add_item(treasure[0], treasure[1], f"幼年事件·{kind}·{tier}", "宝物")
        return (f"{item}（{tier}）", reward_label)

    def _martial_type(self, idx, opts):
        t = opts[idx][0]
        self.fate['武魂类型'] = t
        return (t, "觉醒的方向已定。")

    def _martial_soul(self, idx, opts):
        s = opts[idx][0]
        self.fate['本命武魂'] = s
        twin = None
        if self.rng.random() * 100 < TWIN_CHANCE:
            others = [x for x in MARTIAL_TYPE_WEIGHTS
                      if x[0] != self.fate.get('武魂类型')]
            if others:
                t2 = weighted_choice(others, self.rng)
                s2 = self.rng.choice(MARTIAL_SOULS[t2])
                twin = s2
                self.fate['第二武魂'] = s2
        self.fate['双生武魂'] = twin is not None
        extra = f"　更觉醒双生武魂「{twin}」" if twin else ""
        flavor = ("你借其躯壳降生，却觉醒独属自己的武魂。"
                  if self.fate.get('投生角色') else "你的本命武魂。")
        return (s + (f" + 双生·{twin}" if twin else ""), flavor + extra)

    def _soul_power(self, idx, opts):
        base = opts[idx][0]
        delta = float(self.fate.get('幼年事件魂力加成', 0.0) or 0.0)
        final = max(1, min(10, int(base) + delta))
        self.fate['先天魂力'] = final
        self.fate['先天魂力_基础'] = int(base)
        self.fate['先天魂力_加成'] = round(delta, 2)
        if delta >= 0:
            extra = f"　（幼年事件 +{delta:+.1f}）" if abs(delta) >= 0.05 else ""
        else:
            extra = f"　（幼年事件 {delta:+.1f}）"
        return (f"{final}级", "先天魂力，定你修炼上限之基。" + (extra or ""))

    # ---- 魂力修炼：逐年抽取提升（依赖 年龄 / 出生地 / 先天魂力）----
    # 机制（Lisa 指定 2026-08-05）：每年抽一次，从「当前年龄段」的离散档位里抽
    # 一个提升值；档位越高越难抽中（权重线性递减）。年龄跨段后自动换下一档转盘。
    def _soul_growth_options(self):
        # fate 已含 年龄/出生地/先天魂力（本步在先天魂力之后）
        age_raw = self.fate.get('年龄', '0岁')
        try:
            starting_age = int(str(age_raw).replace('岁', '').replace('刚出生', '0')) or 0
        except Exception:
            starting_age = 0
        place = self.fate.get('出生地') or ''
        cat = BIRTH_PLACE_CATEGORY.get(place, '普通')
        innate = self.fate.get('先天魂力') or 0
        tier = soul_tier(innate)
        # 当前要抽的「年」：已初始化则用 g['year']，否则第 1 年
        year = self._growth['year'] if self._growth else 1
        # 当前年龄 = 起始年龄 + (第几年 - 1)
        current_age = starting_age + (year - 1)
        ticks = soul_growth_ticks(cat, tier, current_age)
        weights = soul_growth_tick_weights(ticks)
        return [(f"+{t:.1f}", w) for t, w in zip(ticks, weights)]

    def _soul_growth(self, idx, opts):
        # —— 首次进入：初始化逐年修炼状态 ——
        if self._growth is None:
            age_raw = self.fate.get('年龄', '0岁')
            try:
                starting_age = int(str(age_raw).replace('岁', '')
                                .replace('刚出生', '0')) or 0
            except Exception:
                starting_age = 0
            place = self.fate.get('出生地') or ''
            cat = BIRTH_PLACE_CATEGORY.get(place, '普通')
            innate = self.fate.get('先天魂力') or 0
            tier = soul_tier(innate)
            # 起始年龄 = 命运中的"年龄"（= 修炼开始时的岁数，用户感知为"我现在 X 岁"）
            # 修为时长不再写死：魂师修炼至魂力封顶（SOUL_POWER_CAP=100 级）自然圆满；
            # 而「等级越高活得越久」由 level_lifespan() 决定其天年（寿元），结局展示。
            self._growth = {
                "year": 1,
                "starting_age": starting_age,
                "level": float(innate), "cat": cat, "tier": tier,
                "capped": False, "segments": {}, "done": False,
            }
        g = self._growth

        # —— 本年度抽取（opts 已是当前年的离散加权档位）——
        tick = opts[idx][0]              # "+1.1"
        val = float(tick.replace("+", ""))
        # 改命事件「每年的修炼速度加0.5」：永久加成（v28）
        val += float(self.fate.get("修炼速度加成", 0.0) or 0.0)
        year = g["year"]
        # 当前年龄 = 起始 + (year-1)（year=1 时等于起始年龄，对应用户看到的"现在 X 岁"）
        current_age = g["starting_age"] + (year - 1)
        cur_b = soul_growth_bracket_label(g["cat"], current_age)
        before = g["level"]
        new_level = before + val
        if new_level >= SOUL_POWER_CAP:
            # 触及封顶：只加剩余部分，之后不再增长
            g["level"] = SOUL_POWER_CAP
            g["segments"][cur_b] = g["segments"].get(cur_b, 0.0) \
                + (SOUL_POWER_CAP - before)
            g["capped"] = True
        else:
            g["level"] = new_level
            g["segments"][cur_b] = g["segments"].get(cur_b, 0.0) + val

        # —— 推进年份；修炼至魂力封顶（100 级）即圆满 ——
        g["year"] += 1
        if g["capped"]:
            g["done"] = True
            final_age = g["starting_age"] + (g["year"] - 1)
            self.fate['修炼类别'] = g["cat"]
            self.fate['修炼档位'] = g["tier"]
            self.fate['最终魂力'] = round(g["level"], 2)
            self.fate['最终年龄'] = final_age   # 修炼圆满时之年龄
            self.fate['修炼封顶'] = True
            life = level_lifespan(g["level"])
            self.fate['寿元'] = life            # 天年：等级越高寿元越悠长
            title = soul_age_title(g["level"])
            self.fate['魂师称号'] = title
            parts = []
            for b in soul_growth_brackets(g["cat"]):
                s = g["segments"].get(b, 0.0)
                if s > 0.001:
                    parts.append(f"{b} +{s:.1f}")
            self.fate['修炼分段'] = "　".join(parts) if parts else "无提升"
            gained = g["level"] - float(self.fate.get('先天魂力') or 0)
            result = f"最终魂力 {g['level']:.2f} 级（{title}·修炼圆满）"
            detail = (f"{g['cat']}·{_TIER_NAME[g['tier']]}，修炼至 {final_age} 岁贯通 "
                      f"{int(g['level'])} 级，共提升 {gained:.1f} 级；"
                      f"天年约 {life} 载（{title}之寿，等级越高活得越久）")
        else:
            # 不再使用 "X岁:" 前缀（用户反馈：会与"年龄"混淆）
            result = f"+{val:.1f} 级 → 当前 {g['level']:.2f} 级"
            detail = f"第 {year} 年修炼（{current_age}岁），抽中 +{val:.1f} 级"
        # 神考：每满 5 年（边界年）标记一次判定，由魂力修炼控制器插入「判定」步
        st = self.fate.get('神考状态')
        if st:
            ws = st.get('window_start_age', 25)
            rel = current_age - ws
            if 4 <= rel <= 44 and (rel - 4) % 5 == 0:
                self.fate['_god_exam_pending'] = ('judge',)
        # v30.6：写入本年的斗罗大陆编年史
        self._write_chronicle(year)
        return (result, detail)

    # ===== 年度事件系统（v28） =====
    def _init_meta(self):
        """初始化命运中的「新属性」默认值（金魂币/体力/领域/神位/各类修饰符）。"""
        f = self.fate
        f.setdefault('金魂币', 0)
        f.setdefault('体力', 100)
        f.setdefault('体力上限', 200)
        f.setdefault('领域', [])
        f.setdefault('事件魂环', [])
        f.setdefault('事件魂骨', [])
        f.setdefault('魂骨计数', 0)
        f.setdefault('爆体概率减免', 0.0)
        f.setdefault('失败概率减免', 0.0)
        f.setdefault('魂环年限加成', 1.0)
        f.setdefault('修炼速度加成', 0.0)
        f.setdefault('保命道具', 0)
        f.setdefault('神位资格', None)
        f.setdefault('免死记录', [])
        f.setdefault('任务列表', [])
        # v30.6 剧情引擎：逐年编年史 + 剧情抉择累积状态
        f.setdefault('编年史', [])
        f.setdefault('剧情抉择记录', [])
        f.setdefault('剧情状态', {
            "阵营": "未定", "唐三关系": 0, "羁绊_七怪": 0,
            "上三宗声望": 0, "武魂殿声望": 0,
        })
        # v30.7 势力亲和度（每世重置；初值全 0，首个剧情抉择后开始分化）
        f.setdefault('势力亲和度', {fid: AFFINITY_BASE for fid in FACTIONS})
        f.setdefault('势力亲和度解锁档', {fid: 0 for fid in FACTIONS})
        f.setdefault('势力亲和度记录', [])
        f.setdefault('所处时代年份', None)
        f.setdefault('所处时代纪元', None)

    # ===== v30.6 剧情引擎：编年史 + 剧情抉择转盘 + 多结局 =====
    def _world_year_of(self, player_year):
        """玩家第 player_year 年对应的斗罗历绝对年份（锚点 + 偏移）。"""
        anchor = self.fate.get('所处时代年份') or 2626
        return anchor + (player_year - 1)

    def current_world_year(self):
        """返回当前显示的斗罗历年份（v30.9 顶部 UI 用）。
        - 修炼中：锚点 + 当前玩家年 - 1
        - 修炼已结：最后一个编年条目的 world_year
        - 二者都无：锚点（如 2631）
        """
        anchor = self.fate.get('所处时代年份')
        if anchor is None:
            return None
        g = self._growth
        if g:
            lived = g.get('year', 1)  # current_yielded_year
            return anchor + (lived - 1)
        ch = self.fate.get('编年史') or []
        if ch:
            return ch[-1].get('world_year', anchor)
        return anchor

    def _write_chronicle(self, player_year):
        """写入某一年的编年史条目（里程碑用原文，否则按纪元池程序化生成）。
        去重：同一 player_year 已有条目则跳过（修炼重抽时不重复）。"""
        if self.fate.get('所处时代年份') is None:
            return
        ch = self.fate.get('编年史', [])
        if any(e['player_year'] == player_year for e in ch):
            return
        wy = self._world_year_of(player_year)
        era = timeline_era_of(wy)
        milestone_text = None
        for _name, (my, _me, mt) in TIMELINE_INFO.items():
            if my == wy:
                milestone_text = mt
                break
        if milestone_text:
            text = milestone_text
        else:
            pool = ERA_CHRONICLE.get(era, {})
            chars = pool.get('主角团', [])
            macro = pool.get('大势', [])
            c = self.rng.choice(chars) if chars else ""
            m = self.rng.choice(macro) if macro else ""
            if c and m:
                text = f"{c}；{m}"
            else:
                text = c or m
        ch.append({
            "player_year": player_year, "world_year": wy,
            "era": era, "text": text,
        })

    def _story_choice_step_named(self, lived_year):
        """生成带斗罗历年份的剧情抉择步骤（名称用于命运书/轮盘显示）。"""
        wy = self._world_year_of(lived_year)
        tier = age_tier_of(lived_year)
        # 幼儿/学院/少年/晚年分档名，让玩家一眼看出当前年龄段
        tier_cn = {"infant": "幼年", "academy": "学院", "youth": "少年",
                   "adult": "江湖", "elder": "暮年"}.get(tier, "")
        if tier_cn:
            return (f"剧情抉择·{tier_cn}·斗罗历{wy}年",
                    self._story_choice, self._story_choice_options)
        return (f"剧情抉择·斗罗历{wy}年", self._story_choice, self._story_choice_options)

    def _story_stats(self):
        """汇总剧情抉择门槛判定所需的角色属性。"""
        f = self.fate
        g = self._growth or {}
        mtype = f.get('武魂类型')
        mname = f.get('本命武魂')
        birth = f.get('出生地')
        return {
            "innate": f.get('先天魂力') or 0,
            "level": g.get('level', 0) or 0,
            "mtype": mtype,
            "quality": martial_quality(mname, mtype) if mname else "凡",
            "birth": birth,
            "birth_cat": BIRTH_PLACE_CATEGORY.get(birth),
        }

    @staticmethod
    def _meets(req, stats):
        """判定选项门槛是否达成（AND 关系）；req 为空则永远满足。"""
        if not req:
            return True
        if "innate" in req and stats["innate"] < req["innate"]:
            return False
        if "level" in req and stats["level"] < req["level"]:
            return False
        if "quality" in req and stats["quality"] not in req["quality"]:
            return False
        if "mtype" in req and stats["mtype"] not in req["mtype"]:
            return False
        if "birth" in req and stats["birth_cat"] not in req["birth"]:
            return False
        return True

    def _conflict_intro(self, fa, fb, wy, era, chron):
        """生成成年档「为何要选边」的剧情引子（严守原著冲突脉络）。"""
        a = FACTIONS[fa]["name"]
        b = FACTIONS[fb]["name"]
        if fa == "wuhundian" or fb == "wuhundian":
            other = fb if fa == "wuhundian" else fa
            oname = FACTIONS[other]["name"]
            head = (f"斗罗历{wy}年，武魂殿借「一统大陆魂师界」之名肆意扩张，"
                    f"与{oname}的积怨已无可转圜。")
        elif {fa, fb} == {"tiandou", "xingluo"}:
            head = (f"斗罗历{wy}年，天斗与星罗两大帝国在边境与附庸上明争暗斗，暗流汹涌。")
        elif {fa, fb} == {"tangmen", "haishen"}:
            head = (f"斗罗历{wy}年，唐门与海神岛因理念与神位之别渐生分歧。")
        elif {fa, fb} == {"haotian", "haishen"}:
            head = (f"斗罗历{wy}年，昊天宗与海神岛分踞北疆与南海，偶有摩擦。")
        elif {fa, fb} == {"qibao", "landian"}:
            head = (f"斗罗历{wy}年，七宝琉璃宗与蓝电霸王龙宗这两家上三宗暗自较劲。")
        else:
            head = f"斗罗历{wy}年，{a}与{b}因立场相悖而对立。"
        tail = f"\n　{chron}\n　你身陷这桩纷争，必须抉择立场。" if chron else \
               f"\n　你身陷这桩纷争，必须抉择立场。"
        return f"{head}{tail}"

    def _adult_options(self, lived, wy, era, chron, stats):
        """18-49 岁：原 STORY_FACTION_PAIRS 二选一 +10/-10 守恒 100%，
        并生成「剧情引子」说明为何要选边（不再凭空出现）。"""
        pairs = STORY_FACTION_PAIRS.get(era) or STORY_FACTION_PAIRS.get("崛起前", [])
        if not pairs:
            return [("（风平浪静）", 1)]
        fa_id, fb_id = pairs[lived % len(pairs)]
        a_name = FACTIONS[fa_id]["name"]
        b_name = FACTIONS[fb_id]["name"]
        self._story_faction_pair = (fa_id, fb_id)
        self._story_tier = "adult"
        ctx = self._conflict_intro(fa_id, fb_id, wy, era, chron)
        opts = [
            {"label": f"协助{a_name}", "faction": fa_id, "context": ctx},
            {"label": f"协助{b_name}", "faction": fb_id},
        ]
        self._story_current_options = opts
        self.fate['当前剧情引子'] = ctx
        return [(o["label"], 1) for o in opts]

    def _story_choice_options(self):
        """v31.1：按玩家当前年龄分档，并据「资质」门槛过滤选项。
        - infant/academy/youth/elder：固定叙事池，选项带 req 门槛；
          不满足门槛的选项不出现在转盘上；每档保留无条件兜底，逻辑自洽。
        - adult(18-49)：原 STORY_FACTION_PAIRS 二选一 +10/-10 守恒 100%，
          且附带「剧情引子」(conflict_intro) 说明为何要选边。
        同纪元按 lived_year 序轮换，保证多年覆盖各选项。
        """
        g = self._growth
        if not g:
            return [("（暂无可抉择）", 1)]
        lived = g['year'] - 1
        tier = age_tier_of(lived)
        wy = self._world_year_of(lived)
        era = timeline_era_of(wy)
        stats = self._story_stats()

        # 今年编年史（主线），用于引子与详情
        ch_list = self.fate.get('编年史', [])
        chron = ""
        if ch_list and ch_list[-1].get('player_year') == lived:
            chron = ch_list[-1]['text']

        if tier == "adult":
            return self._adult_options(lived, wy, era, chron, stats)

        # 幼年/学院/少年/晚年：固定池 + 资质门槛过滤
        pool = (STORY_CHOICES_BY_AGE.get(tier, {}).get(era)
                or STORY_CHOICES_BY_AGE.get(tier, {}).get("default")
                or [])
        avail = [e for e in pool if self._meets(e.get("req", {}), stats)]
        if not avail:
            avail = [e for e in pool if not e.get("req")] \
                or [{"label": "随遇而安，平淡度日", "faction": None, "neutral": True}]
        self._story_tier = tier
        self._story_current_options = avail
        # 剧情引子：以今年编年史为人生背景
        self.fate['当前剧情引子'] = (
            f"斗罗历{wy}年 · {era}\n　{chron}\n"
            f"　你{lived}岁，行至人生岔路——"
        )
        return [(e["label"], 1) for e in avail]

    def _affinity_wheel_step_named(self, faction_id, tier):
        """生成「势力亲和度转盘·<势力名>·<tier>%」步骤。tier ∈ {50,70,90,100}。"""
        f_name = FACTIONS[faction_id]["name"]
        step_name = f"势力亲和度转盘·{f_name}·{tier}%"
        return (step_name, self._affinity_wheel_apply,
                lambda fid=faction_id, t=tier: self._affinity_wheel_options(fid, t))

    def _affinity_wheel_options(self, faction_id, tier):
        """按 (faction_id, tier) 取该档奖励池；返回转盘选项。"""
        pool = AFFINITY_REWARD_POOLS.get(faction_id, {}).get(tier, [])
        if not pool:
            return [("（该档暂无奖励）", 1)]
        return [(p[0], 1) for p in pool]

    def _affinity_wheel_apply(self, idx, opts):
        """执行亲和度奖励抽取：把抽到的一件物品按 iid 入背包，并写详情。"""
        pending = self.fate.pop('_affinity_pending', None) or {}
        fid = pending.get("fid")
        tier = pending.get("tier")
        if not fid or not tier:
            return ("（无效奖励）", "")
        pool = AFFINITY_REWARD_POOLS.get(fid, {}).get(tier, [])
        if not pool or idx >= len(pool):
            return ("（无效奖励）", "")
        name, desc, kind = pool[idx]
        f_name = FACTIONS[fid]["name"]
        self._add_item(name, desc, f"{f_name}·亲和度{tier}%", "势力奖赏")
        self.fate.setdefault("势力亲和度记录", []).append((fid, tier, name, kind))
        # 撤销优先级：奖励落地后，本剧情抉择步不可整体撤销
        if self.fate.get("_story_undo"):
            self.fate.pop("_story_undo", None)
        detail = (f"【势力亲和度转盘·{f_name}·{tier}%】\n"
                f"　羁绊等级：{tier}%\n"
                f"　抽中奖励：{name}\n"
                f"　效果：{desc}")



        return (f"获得【{name}】", detail)


    def _story_choice(self, idx, opts):
        """v31.1 剧情抉择：按年龄分档 + 资质门槛。
        - adult(18-49)：势力二选一 +10/-10 守恒 100%，并写入阵营 flag
        - infant/academy/youth/elder：固定叙事池
            · 绑定势力的选项按档位 tick 增减（chosen +tick / rival -tick，守恒 100）
            · neutral=True 的选项不改变任何势力亲和度（中性人生选择，总和仍 100）
        """
        g = self._growth
        lived = (g['year'] - 1) if g else 1
        tier = age_tier_of(lived)
        wy = self._world_year_of(lived)
        era = timeline_era_of(wy)

        meta = getattr(self, "_story_current_options", None) or []
        if idx >= len(meta):
            idx = 0
        chosen = meta[idx]
        label = chosen["label"]
        bound_fid = chosen.get("faction")
        neutral = chosen.get("neutral", False)
        tick = chosen.get("tick") or AFFINITY_TICK_BY_AGE.get(tier, 5)

        # 撤销快照（含亲和度全套）
        self.fate['_story_undo'] = {
            "剧情状态": copy.deepcopy(self.fate.get('剧情状态', {})),
            "势力亲和度": copy.deepcopy(self.fate.get('势力亲和度', {})),
            "势力亲和度解锁档": copy.deepcopy(self.fate.get('势力亲和度解锁档', {})),
            "势力亲和度记录": [r[:] for r in self.fate.get('势力亲和度记录', [])],
        }

        tier_cn = {"infant": "幼年", "academy": "学院",
                   "youth": "少年", "elder": "暮年", "adult": "江湖"}.get(tier, "")
        age_word = f"你{lived}岁"
        battle_word = {
            "崛起前": "风起云涌", "史莱克": "群英荟萃", "大战": "烽火漫天",
            "神界": "双神争锋", "新纪元": "新纪元开篇",
        }.get(era, "斗罗长河")
        chron = ""
        ch_list = self.fate.get('编年史', [])
        if ch_list and ch_list[-1].get('player_year') == lived:
            chron = ch_list[-1]['text']

        aff = self.fate['势力亲和度']
        tiers = self.fate['势力亲和度解锁档']

        # —— 中性人生选择：不改动任何势力亲和度（总和仍恒为 100%）——
        if neutral or not bound_fid:
            rec_text = f"{label}（未牵动任何势力）"
            self.fate.setdefault('剧情抉择记录', []).append((wy, rec_text))
            detail = (
                f"【斗罗历{wy}年·{era}·{tier_cn}·{battle_word}】\n"
                f"　主线：{chron}\n"
                f"　{age_word}，{label}。\n"
                f"　此乃你个人的人生抉择，未牵动任何势力亲疏。"
            )
            return (f"剧情抉择：{label}", detail)

        # —— 绑定势力的选项：chosen +tick / rival -tick（守恒 100）——
        chosen_id = bound_fid
        if tier == "adult" and getattr(self, "_story_faction_pair", None):
            # 成年档：对手必须是「剧情引子」里的对立势力（严守原著冲突配对）
            fa, fb = self._story_faction_pair
            rival_id = fb if chosen_id == fa else fa
        else:
            others = [f for f in FACTIONS if f != chosen_id]
            rival_id = self.rng.choice(others) if others else chosen_id
        new_val = aff.get(chosen_id, 0) + tick
        rival_val = aff.get(rival_id, 0) - tick
        aff[chosen_id] = new_val
        aff[rival_id] = rival_val
        # 阈值检测
        prev_tier = tiers.get(chosen_id, 0)
        next_tier = prev_tier
        for thresh in AFFINITY_TIERS:
            if new_val >= thresh:
                next_tier = thresh
        unlocked = next_tier > prev_tier
        if unlocked:
            tiers[chosen_id] = next_tier
        # 阵营 flag（供多结局判定）
        st = self.fate.setdefault('剧情状态', {})
        if chosen_id == 'wuhundian':
            st['阵营'] = '武魂殿'
        elif chosen_id in ('tangmen', 'haotian', 'qibao', 'landian'):
            st['阵营'] = '上三宗'
        elif chosen_id in ('tiandou', 'xingluo'):
            st['阵营'] = '帝国'
        chosen_name = FACTIONS[chosen_id]["name"]
        rival_name = FACTIONS[rival_id]["name"]
        rec_text = f"{label}"
        if unlocked:
            rec_text += f"（{chosen_name}亲和突破 {next_tier}%）"
        self.fate.setdefault('剧情抉择记录', []).append((wy, rec_text))
        if tier == "adult":
            detail = (
                f"【斗罗历{wy}年·{era}·{battle_word}】\n"
                f"　主线：{chron}\n"
                f"　抉择：协助{chosen_name}，与{rival_name}分道扬镳。\n"
                f"　{chosen_name}亲和度 +{tick} → 当前 {new_val}%\n"
                f"　{rival_name}亲和度 -{tick} → 当前 {rival_val}%"
                + (f"\n　🎁 解锁【{chosen_name}·{next_tier}%档】奖励转盘！" if unlocked else "")
            )
        else:
            detail = (
                f"【斗罗历{wy}年·{era}·{tier_cn}·{battle_word}】\n"
                f"　主线：{chron}\n"
                f"　{age_word}，{label}。\n"
                f"　{chosen_name}亲和度 +{tick} → 当前 {new_val}%\n"
                f"　{rival_name}亲和度 -{tick} → 当前 {rival_val}%"
                + (f"\n　🎁 解锁【{chosen_name}·{next_tier}%档】奖励转盘！" if unlocked else "")
            )
        if unlocked:
            self.fate['_affinity_pending'] = {"fid": chosen_id, "tier": next_tier}
            self._sinsert(self.index + 1,
                          self._affinity_wheel_step_named(chosen_id, next_tier),
                          self.index)
        return (f"剧情抉择：{label}", detail)

    def undo_story_choice(self):
        """重抽剧情抉择：仅回退本步的 flag/记录，保留编年史（属修炼步）。步骤原位保留，on_spin 重转即重抽。"""
        snap = self.fate.pop('_story_undo', None)
        if snap:
            self.fate['剧情状态'] = snap['剧情状态']
            if '势力亲和度' in snap:
                self.fate['势力亲和度'] = snap['势力亲和度']
            if '势力亲和度解锁档' in snap:
                self.fate['势力亲和度解锁档'] = snap['势力亲和度解锁档']
            if '势力亲和度记录' in snap:
                self.fate['势力亲和度记录'] = snap['势力亲和度记录']
        rec = self.fate.get('剧情抉择记录')
        if isinstance(rec, list) and rec:
            rec.pop()
        # 步骤仍指向剧情抉择本身，外部 on_spin 重跑它

    def redo_affinity_wheel(self):
        """重抽「势力亲和度转盘」本步：仅回退本步奖励（背包物品 + 亲和度记录），
        并把 index 指回该步、还原 _affinity_pending，供外部 on_spin 重跑本步。
        注意：绝不重跑当年的「剧情抉择」——否则会二次 +10/-10 并重复插入转盘。"""
        if self.index <= 0:
            return
        # index 当前指向「势力亲和度转盘」步之后；回退到该步本身
        self.index -= 1
        name = self._steps[self.index][0]
        if not name.startswith("势力亲和度转盘"):
            # 防御：并非亲和度转盘，回退一步由调用方自行处理
            self.index += 1
            return
        # 移除本步已入背包的物品（精确按 iid）
        iids = self._bag_iids[self.index] if 0 <= self.index < len(self._bag_iids) else []
        if iids:
            bag = self.fate.get('背包物品')
            if isinstance(bag, list):
                self.fate['背包物品'] = [it for it in bag
                                         if it.get('iid') not in set(iids)]
            self._bag_iids[self.index] = []
        # 移除本步写入的「势力亲和度记录」末条（重跑时会重新追加）
        rec = self.fate.get('势力亲和度记录')
        if isinstance(rec, list) and rec:
            rec.pop()
        # 从步名反解 fid / tier，还原 _affinity_pending，使 apply 能取到正确奖励池
        parts = name.split("·", 2)
        if len(parts) == 3:
            f_name = parts[1]
            tier = int(parts[2].replace("%", ""))
            fid = None
            for k, v in FACTIONS.items():
                if v["name"] == f_name:
                    fid = k
                    break
            if fid:
                self.fate['_affinity_pending'] = {"fid": fid, "tier": tier}

    def _ensure_growth(self):
        if self._growth is not None:
            return
        age_raw = self.fate.get('年龄', '0岁')
        try:
            starting_age = int(str(age_raw).replace('岁', '')
                              .replace('刚出生', '0')) or 0
        except Exception:
            starting_age = 0
        place = self.fate.get('出生地') or ''
        cat = BIRTH_PLACE_CATEGORY.get(place, '普通')
        innate = self.fate.get('先天魂力') or 0
        tier = soul_tier(innate)
        self._growth = {
            "year": 1, "starting_age": starting_age,
            "level": float(innate), "cat": cat, "tier": tier,
            "capped": False, "segments": {}, "done": False,
        }
        self.fate.setdefault('修炼速度加成', 0.0)
        if '魅力' in self.fate:
            self.fate['颜值'] = CHARM_SCORES.get(self.fate['魅力'], 5)

    def _appearance(self):
        return int(self.fate.get('颜值',
                       CHARM_SCORES.get(self.fate.get('魅力'), 5)))

    def _add_bone(self):
        self.fate['魂骨计数'] = self.fate.get('魂骨计数', 0) + 1

    def _apply_ring_year_mult(self, factor):
        """所有已有魂环（交互环 + 事件环/骨）年限 ×factor，并更新累积加成。"""
        for N in range(1, len(RING_LEVELS) + 1):
            y = self.fate.get(f'环{N}_年限')
            if y:
                self.fate[f'环{N}_年限'] = int(round(y * factor))
        for r in self.fate.get('事件魂环', []):
            r['years'] = int(round(r['years'] * factor))
        for b in self.fate.get('事件魂骨', []):
            b['years'] = int(round(b['years'] * factor))
        self.fate['魂环年限加成'] = self.fate.get('魂环年限加成', 1.0) * factor

    def _charm_down(self):
        """信誉受损：魅力降一档（更丑）。"""
        order = [c[0] for c in CHARM]
        cur = self.fate.get('魅力')
        if cur in order:
            i = order.index(cur)
            if i < len(order) - 1:
                self.fate['魅力'] = order[i + 1]
                self.fate['颜值'] = CHARM_SCORES.get(self.fate['魅力'], 5)

    def _soul_event_options(self):
        self._ensure_growth()
        return EVENT_GATE

    def _soul_event(self, idx, opts):
        res = opts[idx][0]
        self.fate['年度事件'] = res
        if res == "有事件发生":
            return ("⚡ 有事件发生", "天地异动，命运生出涟漪——进入事件类型转盘")
        return ("🌿 风平浪静", "今年无事发生，安心修炼。")

    def _event_type_options(self):
        return EVENT_TYPE_WEIGHTS

    def _event_type(self, idx, opts):
        t = opts[idx][0]
        self.fate['当前事件类型'] = t
        return (t, "命运在此分类下再落一子。")

    def _event_detail_options(self):
        t = self.fate.get('当前事件类型')
        if t == "普通事件":
            return NORMAL_EVENTS
        if t == "特殊事件":
            return SPECIAL_EVENTS
        if t == "任务事件":
            return MISSION_EVENTS
        if t == "改命事件":
            return FATE_EVENTS
        if t == "反噬事件":
            return BACKLASH_EVENTS
        return []

    def _event_detail(self, idx, opts):
        name = opts[idx][0]
        etype = self.fate.get('当前事件类型')
        self.fate['当前事件'] = name
        result, detail, substeps = self._apply_event_effect(etype, name)
        if substeps:
            self.fate['_pending_substeps'] = substeps
        return (result, detail)

    def _apply_event_effect(self, etype, name):
        f = self.fate
        g = self._growth
        substeps = []
        def lvl_add(v):
            if g:
                g['level'] = min(SOUL_POWER_CAP, g['level'] + v)
        if etype == "普通事件":
            if name == "凝魂草":
                add = int(round(g['level'])) if g else 0
                f['体力'] = f.get('体力', 0) + add
                return ("凝魂草", f"凝魂草滋养，每个魂力加体力，体力 +{add}（现 {f['体力']}）", substeps)
            if name == "紫芝仙品":
                return ("紫芝仙品", "使用紫芝仙品，进入仙草转盘。", [self._herb_step])
            if name == "低阶聚魂丹":
                lvl_add(0.5)
                return ("低阶聚魂丹", f"魂力 +0.5（现 {g['level']:.2f} 级）", substeps)
            if name == "闭关认真修炼":
                lvl_add(0.5)
                return ("闭关认真修炼", f"闭关苦修，魂力 +0.5（现 {g['level']:.2f} 级）", substeps)
            if name == "捡到100金魂币":
                f['金魂币'] = f.get('金魂币', 0) + 100
                return ("路上捡到100金魂币", f"金魂币 +100（现 {f['金魂币']}）", substeps)
            if name == "捡到魂铁石":
                self._add_item("魂铁石", "一小块魂铁石，可锻造魂导器", "年度事件", "宝物")
                return ("捡到魂铁石", "获得【魂铁石】。", substeps)
            if name == "颜值太高被点":
                ap = self._appearance()
                if ap >= 7:
                    f['金魂币'] = f.get('金魂币', 0) + 500
                    return ("颜值太高被点", f"颜值 {ap}，被贵人看中点拨，金魂币 +500（现 {f['金魂币']}）", substeps)
                f['_pending_redo'] = True
                return ("颜值不足，重新抽取", f"颜值 {ap}（需≥7），重新抽取事件。", substeps)
            if name == "魂环年限秘籍":
                self._apply_ring_year_mult(1.05)
                self._add_item("魂环年限秘籍", "秘籍：所有魂环年限 +5%", "年度事件·普通", "秘籍")
                return ("魂环年限秘籍", "秘籍加持：所有魂环年限 +5%。", substeps)
            if name == "神秘紫气":
                lvl_add(0.5)
                return ("神秘紫气", f"吸收神秘紫气，魂力 +0.5（现 {g['level']:.2f} 级）", substeps)
            if name == "街边石头":
                self._add_item("街边石头", "街边老板不要的石头，可售值5金币", "年度事件", "宝物")
                return ("捡到街边石头", "获得【街边石头】（值5金币）。", substeps)
        elif etype == "特殊事件":
            if name.startswith("月光泉眼"):
                best = None; best_n = None
                for N in range(1, len(RING_LEVELS) + 1):
                    y = f.get(f'环{N}_年限')
                    if y and (best is None or y < best):
                        best = y; best_n = N
                if best_n:
                    f[f'环{best_n}_年限'] = best + 300
                    return ("月光泉眼", f"途经月光泉眼，第{best_n}环年限 +300（现 {best + 300} 年）", substeps)
                return ("月光泉眼", "尚无魂环可涨（先去猎环）。", substeps)
            if name.startswith("奇茸通天菊"):
                f['爆体概率减免'] = f.get('爆体概率减免', 0) + 3
                return ("奇茸通天菊", "爆体概率永久 -3%。", substeps)
            if name.startswith("雪碧仙草"):
                f['失败概率减免'] = f.get('失败概率减免', 0) + 3
                return ("雪碧仙草", "失败概率永久 -3%。", substeps)
            if name.startswith("等级提升1"):
                lvl_add(1); self._apply_ring_year_mult(1.05)
                return ("等级提升1 + 年限5%", f"等级 +1（现 {g['level']:.2f}），所有魂环年限 +5%。", substeps)
            if name.startswith("等级提升2"):
                lvl_add(2)
                return ("等级提升2", f"等级 +2（现 {g['level']:.2f} 级）", substeps)
            if name.startswith("金魂币+1000"):
                f['金魂币'] = f.get('金魂币', 0) + 1000
                return ("金魂币+1000", f"金魂币 +1000（现 {f['金魂币']}）", substeps)
            if name.startswith("体力回复药"):
                f['体力'] = f.get('体力上限', 200)
                return ("体力回复药", f"体力回满（{f['体力']}）。", substeps)
            if name.startswith("紫芝仙品x3"):
                return ("紫芝仙品x3", "三株紫芝仙品，各进入一次仙草转盘。",
                        [self._herb_step, self._herb_step, self._herb_step])
            if name.startswith("金魂币+3000"):
                f['金魂币'] = f.get('金魂币', 0) + 3000
                return ("金魂币+3000", f"金魂币 +3000（现 {f['金魂币']}）", substeps)
        elif etype == "任务事件":
            self._add_mission(name)
            return ("📜 任务降临", f"接受任务：「{name}」。达成有赏，违期则殒。", substeps)
        elif etype == "改命事件":
            if name == "等级+10":
                lvl_add(10)
                return ("🌟 等级+10", f"逆天改命，等级 +10（现 {g['level']:.2f} 级）", substeps)
            if name.startswith("修炼速度"):
                f['修炼速度加成'] = f.get('修炼速度加成', 0) + 0.5
                return ("🌟 修炼速度+0.5/年", "往后每年修炼速度永久 +0.5。", substeps)
            if name.startswith("解锁双生武魂"):
                if not f.get('双生武魂'):
                    others = [x for x in MARTIAL_TYPE_WEIGHTS if x[0] != f.get('武魂类型')]
                    t2 = weighted_choice(others, self.rng) if others else None
                    s2 = self.rng.choice(MARTIAL_SOULS[t2]) if t2 else None
                    f['第二武魂'] = s2; f['双生武魂'] = s2 is not None
                return ("🌟 解锁双生武魂", f"觉醒双生武魂：{f.get('第二武魂')}。", substeps)
            if name.startswith("随机神位传承"):
                return ("🌟 随机神位传承", "踏入神位传承——先抽神等级。", [self._god_rank_step])
            if name.startswith("十万年魂环"):
                return ("🌟 十万年魂环", "直接获取一枚十万年魂环——选魂兽类型。",
                        [self._ev_btype_step, self._ev_beast_step, self._ev_year100k_step])
            if name.startswith("十万年魂骨"):
                return ("🌟 十万年魂骨", "获取十万年魂骨——选部位。",
                        [self._ev_bone_part_step, self._ev_bone_year_step])
            if name.startswith("外附魂骨"):
                return ("🌟 外附魂骨", "获取外附魂骨——定年限。", [self._ev_external_year_step])
            if name.startswith("获得领域"):
                return ("🌟 获得领域", "领悟领域——抽取其一。", [self._domain_step])
        elif etype == "反噬事件":
            if name.startswith("魂力倒退2级"):
                lvl_add(-2)
                return ("💢 魂力倒退2级", f"魂力 -2（现 {g['level']:.2f} 级）", substeps)
            if name.startswith("武魂暗伤"):
                lvl_add(-1)
                return ("💢 武魂暗伤", f"武魂暗伤，魂力 -1（现 {g['level']:.2f} 级）", substeps)
            if name.startswith("金魂币损失一半"):
                f['金魂币'] = f.get('金魂币', 0) // 2
                return ("💢 金魂币损失一半", f"金魂币减半（现 {f['金魂币']}）", substeps)
            if name.startswith("体力透支"):
                f['体力'] = max(0, f.get('体力', 0) - 50)
                return ("💢 体力透支", f"体力 -50（现 {f['体力']}）", substeps)
            if name.startswith("随机失去一件宝物"):
                bag = f.get('背包物品') or []
                if bag:
                    lost = bag.pop(self.rng.randrange(len(bag)))
                    # 同步从 _bag_iids 移除该 iid，保持「撤销 = 背包精确回退」一致
                    liid = lost.get('iid')
                    if liid is not None:
                        for slot in self._bag_iids:
                            if liid in slot:
                                slot.remove(liid)
                                break
                    return ("💢 失去宝物", f"失去【{lost['name']}】。", substeps)
                return ("💢 无物可失", "背包空空，反噬无功而返。", substeps)
            if name.startswith("魂环年限-10%"):
                self._apply_ring_year_mult(0.9)
                return ("💢 魂环年限-10%", "所有魂环年限 -10%。", substeps)
            if name.startswith("遭遇邪魂师"):
                return ("💢 邪魂师追杀", "惊险脱身，有惊无险。", substeps)
            if name.startswith("信誉受损"):
                self._charm_down()
                return ("💢 信誉受损", f"魅力降一档（现 {f.get('魅力')}）。", substeps)
            if name.startswith("修炼受阻"):
                f['修炼速度加成'] = f.get('修炼速度加成', 0) - 0.2
                return ("💢 修炼受阻", "修炼速度 -0.2/年（持续）。", substeps)
            if name.startswith("走火入魔"):
                return ("💢 走火入魔", "走火入魔，但侥幸无碍。", substeps)
        return (name, "未知事件。", substeps)

    # ---- 子轮盘（仙草/领域/神位/十万年环骨）----
    def _herb_options(self):
        return herb_options()

    def _herb_roll(self, idx, opts):
        name = opts[idx][0]
        code, desc = HERB_EFFECTS[name]
        f = self.fate; g = self._growth
        def lvl_add(v):
            if g:
                g['level'] = min(SOUL_POWER_CAP, g['level'] + v)
        if code == "stamina_level":
            add = int(round(g['level'])) if g else 0
            f['体力'] = f.get('体力', 0) + add
        elif code == "item_zizhi":
            # 紫芝仙品：不在此直接入包（下面统一记录），仅作为进入仙草转盘的入口
            pass
        elif code == "stamina20":
            f['体力'] = f.get('体力', 0) + 20
        elif code == "soul05":
            lvl_add(0.5)
        elif code == "explode2":
            f['爆体概率减免'] = f.get('爆体概率减免', 0) + 2
        elif code == "fail2":
            f['失败概率减免'] = f.get('失败概率减免', 0) + 2
        elif code == "fail1":
            f['失败概率减免'] = f.get('失败概率减免', 0) + 1
        elif code == "explode3":
            f['爆体概率减免'] = f.get('爆体概率减免', 0) + 3
        elif code == "gold500":
            f['金魂币'] = f.get('金魂币', 0) + 500
        elif code == "soul10":
            lvl_add(1.0)
        elif code == "ring_year5":
            self._apply_ring_year_mult(1.05)
        # —— 背包记录：每一株抽到的仙草都入包（效果仍按 code 正常生效）——
        herb_desc = "仙草，可进入仙草转盘再抽一株" if code == "item_zizhi" else desc
        self._add_item(name, herb_desc, "仙草转盘", "仙草")
        f['仙草_本次'] = name
        return (name, desc)

    def _domain_options(self):
        return domain_options()

    def _domain_roll(self, idx, opts):
        name = opts[idx][0]
        if name not in self.fate.get('领域', []):
            self.fate.setdefault('领域', []).append(name)
        self.fate['领域_本次'] = name
        return (name, f"领悟领域：「{name}」。")

    def _god_rank_options(self):
        return god_rank_options()

    def _god_rank_roll(self, idx, opts):
        rank = opts[idx][0]
        self.fate['神位_阶'] = rank
        return (rank, f"神等级：{rank}——再抽具体神位。")

    def _god_specific_options(self):
        return god_specific_options(self.fate.get('神位_阶'))

    def _god_specific_roll(self, idx, opts):
        god = opts[idx][0]
        rank = self.fate.get('神位_阶')
        self.fate['神位资格'] = (rank, god)
        # v30 神考：取得资格当年若已满 25 岁，立即开考；否则资格待 25 岁开启。
        g = self._growth
        if g:
            age = g['starting_age'] + (g['year'] - 1)
            start_age = max(25, age)
            self._init_god_exam(rank, god, start_age)
            return (f"获得{rank}·{god} 继承资格",
                    f"得「{rank}·{god}」神位继承资格——神考将于 {start_age} 岁开启，第一考降临！")
        self.fate['神考_待开启'] = True
        self.fate['神考_神位'] = (rank, god)
        return (f"获得{rank}·{god} 继承资格",
                f"得「{rank}·{god}」神位继承资格（神考将于 25 岁时开启）。")

    # ---- 神考系统（v30）：每 5 年一考，目标达成判定，不过则死 ----
    def _init_god_exam(self, rank, god, start_age):
        """初始化神考状态并插入第一考「任务」步（显示目标）。
        start_age = 第一考开启年龄（资格≥25 时为 25，否则为取得资格的当年）。
        后续考核完全由年龄反推（window_start_age），不保存可变的当前考索引，撤销天然一致。
        幂等：已开启则不再重复初始化（避免再次取得神位资格时覆盖进度、重头开考）。"""
        if self.fate.get('神考状态'):
            return
        goals = god_exam_goals(god)
        self.fate['神考状态'] = {
            'rank': rank, 'god': god,
            'window_start_age': start_age,
            'goals': goals,   # list[(name, desc, cond)]
        }
        self.fate.pop('神考_待开启', None)
        self.fate.pop('神考_神位', None)
        # 立即把第一考「任务」步插到当前步之后
        self._sinsert(self.index + 1, self._build_god_exam_task_step(1, goals[0]), self.index)

    def _current_exam_idx(self):
        """根据当前年龄反推「正在/刚结束」的第几考（1-based）。仅在修炼步后调用。"""
        g = self._growth
        st = self.fate.get('神考状态')
        if not g or not st:
            return 1
        age = g['starting_age'] + (g['year'] - 2)  # 刚玩完的那一年
        ws = st['window_start_age']
        return max(1, (age - ws + 1) // 5)

    def _build_god_exam_task_step(self, n, goal):
        """构建「神考N·任务」步骤：显示本考目标（窗口起止 + 达成/失败后果）。"""
        name, desc, cond = goal
        def _roll(idx, opts, n=n, name=name, desc=desc):
            st = self.fate.get('神考状态') or {}
            ws = st.get('window_start_age', 25)
            win0 = ws + 5 * (n - 1)
            judge = ws + 5 * n
            return (f"神考{_CHINESE_ORDINAL[n - 1]}·开启",
                    f"【{st.get('god', '?')}·第 {n} 考】{name}\n"
                    f"目标：{desc}\n"
                    f"考核窗口：{win0} 岁 ~ {judge - 1} 岁（共 5 年），至 {judge} 岁判定。\n"
                    f"达成 → 神考奖励转盘；未达成 → 身死道消。")
        return (f"神考{n}·任务", _roll, lambda: [("接受考核", 1)])

    def _build_god_exam_judge_step(self, n):
        """构建「神考N·判定」步骤：按当时真实属性判定第 n 考目标是否达成。"""
        def _roll(idx, opts, n=n):
            st = self.fate.get('神考状态')
            if not st:
                return ("神考判定", "神考状态丢失", 0)
            goals = st['goals']
            if n - 1 >= len(goals):
                return ("神考判定", "无对应考核", 0)
            gname, gdesc, gcond = goals[n - 1]
            ok = self._eval_exam_cond(gcond, self.fate, self._growth)
            if ok:
                self.fate['_god_exam_after'] = ('pass', n)
                return (f"✅ 神考{_CHINESE_ORDINAL[n - 1]}·通过",
                        f"【{gname}】达成！{gdesc}\n进入神考奖励转盘。")
            # 未达成 → 死亡（保命道具可免死一次，视为勉力续命、继续神考）
            died = self._kill(
                f"神考失败：第 {n} 考「{gname}」（{st.get('god')}）未在 5 年内达成")
            if not died:
                self.fate['_god_exam_after'] = ('pass', n)
                return (f"⚠️ 神考{_CHINESE_ORDINAL[n - 1]}·险过",
                        f"【{gname}】未达成，但保命道具触发——勉力续命，继续神考。")
            self.fate['_god_exam_after'] = ('fail', n)
            return (f"💀 神考{_CHINESE_ORDINAL[n - 1]}·失败",
                    f"【{gname}】未在 5 年内达成（{gdesc}）。神考失败，身死道消。", 0)
        return (f"神考{n}·判定", _roll, lambda: [("（神考判定）", 1)])

    def _eval_exam_cond(self, cond, fate, growth):
        """求值神考目标条件。"""
        if cond[0] == 'level':
            lvl = growth['level'] if growth else fate.get('最终魂力', 0)
            return lvl >= cond[2]
        if cond[0] == 'domain':
            return len(fate.get('领域', []) or []) > 0
        if cond[0] == 'bone':
            return len(fate.get('事件魂骨', []) or []) > 0
        if cond[0] == 'ring100k':
            return any((r.get('years') or 0) >= 100000
                       for r in (fate.get('事件魂环') or []))
        if cond[0] == 'exbone':
            return any(bool(b.get('external')) for b in (fate.get('事件魂骨') or []))
        if cond[0] == 'ringcount':
            return len(fate.get('事件魂环') or []) >= cond[2]
        if cond[0] == 'or':
            return (self._eval_exam_cond(cond[1], fate, growth)
                    or self._eval_exam_cond(cond[2], fate, growth))
        return False

    def _god_exam_reward_options(self):
        # options 必须为 (label, weight) 二元组；第 9 考才能抽「最终传承·成神」
        g = self._growth
        st = self.fate.get('神考状态') or {}
        ws = st.get('window_start_age', 25)
        # 优先用判定步写入的「真实考号」；修炼封顶后年龄冻结，按年龄反推会错位
        n = self.fate.get('_god_exam_reward_n')
        if n is None:
            n = ((g['starting_age'] + (g['year'] - 2) - ws + 1) // 5) if g else 1
        opts = [(x[0], x[2]) for x in GOD_EXAM_REWARD_WHEEL]
        if n < 9:
            opts = [o for o in opts if o[0] != "最终传承·成神"]
        return opts

    def _god_exam_reward(self, idx, opts):
        """抽神考奖励。前 8 考各发一次奖；第 9 考通过直接继承神位。"""
        st = self.fate.get('神考状态')
        if not st:
            return ("奖励", "异常", 0)
        g = self._growth
        ws = st.get('window_start_age', 25)
        # 优先用判定步写入的真实考号（封顶后年龄冻结，不可反推）
        n = self.fate.get('_god_exam_reward_n')
        if n is None:
            age = g['starting_age'] + (g['year'] - 2) if g else 0
            n = (age - ws + 1) // 5
        if n >= 9:
            return self._god_exam_complete_inheritance()[:2]
        label = opts[idx][0]
        result, detail = self._apply_god_exam_reward(label)
        return (f"🎁 神考{_CHINESE_ORDINAL[n - 1]}·奖励",
                f"{result}\n\n{detail}\n\n进入第 {n + 1} 考。")

    def _apply_god_exam_reward(self, label):
        """神考奖励落地；返回 (result, detail)。"""
        f = self.fate
        g = self._growth
        def lvl_add(v):
            if g:
                g['level'] = min(SOUL_POWER_CAP, g['level'] + v)
        if label.startswith("神力加持"):
            lvl_add(1.0)
            return (label, f"魂力永久 +1 级（现 {g['level']:.2f} 级）" if g else (label, "魂力永久 +1 级"))
        if label.startswith("神性护体·爆体"):
            f['爆体概率减免'] = f.get('爆体概率减免', 0) + 2
            return (label, f"爆体概率永久 -2%（现 - {f['爆体概率减免']:.0f}%）")
        if label.startswith("神性护体·失败"):
            f['失败概率减免'] = f.get('失败概率减免', 0) + 2
            return (label, f"失败概率永久 -2%（现 - {f['失败概率减免']:.0f}%）")
        if label.startswith("神赐魂骨"):
            from data import BONE_WHEEL as _BW
            part = weighted_choice(_BW, self.rng)[0]
            years = self.rng.randint(30000, 50000)  # 三~五万年魂骨
            f.setdefault('事件魂骨', []).append(
                {"part": part, "years": years, "external": False})
            self._add_bone()
            return (label, f"获得一枚 {years:,} 年【{part}】")
        if label.startswith("神赐魂环"):
            # 按当前等级取万年起；直接加进事件魂环
            if g:
                base = int(g['level'])
                base = max(base, 10)
                cfg = LEVEL_YEAR_CONFIG.get(base, LEVEL_YEAR_CONFIG[90])
                lo = max(10000, cfg["safe"][1])
                hi = max(cfg["above"][1], 50000)   # 至少 5 万年起，避免低阶上限倒挂
                years = self.rng.randint(lo, hi)
            else:
                years = self.rng.randint(10000, 50000)
            f.setdefault('事件魂环', []).append(
                {"type": "神赐魂兽", "beast": "神赐之兽", "years": years})
            return (label, f"获得一枚 {years:,} 年神赐魂环")
        if label.startswith("神念外放"):
            f['神念外放'] = True
            return (label, "解锁神念探查——周身百米魂力波动皆可洞察")
        if label.startswith("神位共鸣"):
            self._apply_ring_year_mult(1.05)
            return (label, f"所有魂环年限 +5%（乘数累计 {f.get('魂环年限加成', 1.0):.2f}）")
        if label.startswith("金魂币"):
            f['金魂币'] = f.get('金魂币', 0) + 10000
            return (label, f"金魂币 +10000（现 {f['金魂币']}）")
        if label.startswith("最终传承"):
            return self._god_exam_complete_inheritance()[:2]
        return (label, f"奖励【{label}】已生效")

    def _god_exam_complete_inheritance(self):
        """九考全过 → 继承神位 → 结束游戏。"""
        state = self.fate.get('神考状态')
        if not state:
            return ("🎊 继承神位", "异常")
        rank = state.get('rank', '?')
        god = state.get('god', '?')
        self.fate['继承神位'] = (rank, god)
        self.fate.setdefault('免死记录', []).append(f"九考全过·继承{rank}·{god}")
        # 终局：标记游戏结束（但不是死亡结局）
        self.fate['游戏结局'] = 'god_inheritance'
        self.fate['游戏结束'] = True
        self.done = True
        # 终极属性：成神后不再有魂师上限
        if self._growth:
            self._growth['done'] = True
            self._growth['capped'] = True
            self.fate['最终魂力'] = round(self._growth['level'], 2)
        # 天年：成神不朽
        self.fate['寿元'] = 99999
        return ("🎊 继承神位",
                f"九考全过——{rank}·{god} 神位已继承！\n你已成神，天年无尽。")

    def _flush_remaining_god_exams(self, start_at=None):
        """修炼封顶（100 级）后，把尚未到年限的剩余考核按序插入「判定」步，使游戏能收尾。"""
        st = self.fate.get('神考状态')
        if not st:
            return
        g = self._growth
        if not g:
            return
        age = g['starting_age'] + (g['year'] - 2)
        ws = st['window_start_age']
        n_done = (age - ws + 1) // 5   # 已/正判定的考数
        goals = st['goals']
        at = start_at if start_at is not None else self.index + 1
        for n in range(n_done + 1, len(goals) + 1):
            self._sinsert(at, self._build_god_exam_judge_step(n), self.index)
            at += 1

    def _ev_btype_options(self):
        return BEAST_TYPE_WEIGHTS

    def _ev_btype_roll(self, idx, opts):
        t = opts[idx][0]
        self.fate['事件魂环_类型'] = t
        return (t, f"十万年魂环·魂兽类型：{t}。")

    def _ev_beast_options(self):
        return beast_options(self.fate.get('事件魂环_类型'))

    def _ev_beast_roll(self, idx, opts):
        name = opts[idx][0]
        self.fate['事件魂环_魂兽'] = name
        return (name, f"十万年魂环·魂兽：{name}。")

    def _ev_year100k_options(self):
        return [("十万年魂环年限(10万-19万)", 1)]

    def _ev_year100k_roll(self, idx, opts):
        years = year_100k_draw(self.rng)
        self.fate['事件魂环_年限'] = years
        self.fate.setdefault('事件魂环', []).append({
            "type": self.fate.get('事件魂环_类型'),
            "beast": self.fate.get('事件魂环_魂兽'),
            "years": years})
        return (f"{years:,} 年",
                f"得十万年魂环（{self.fate.get('事件魂环_类型')}·"
                f"{self.fate.get('事件魂环_魂兽')}，{years:,} 年）。")

    def _ev_bone_part_options(self):
        return BONE_WHEEL

    def _ev_bone_part_roll(self, idx, opts):
        part = opts[idx][0]
        self.fate['事件魂骨_部位'] = part
        return (part, f"十万年魂骨·部位：{part}。")

    def _ev_bone_year_options(self):
        return [("十万年魂骨年限(10万-19万)", 1)]

    def _ev_bone_year_roll(self, idx, opts):
        years = year_100k_draw(self.rng)
        part = self.fate.get('事件魂骨_部位')
        self.fate.setdefault('事件魂骨', []).append(
            {"part": part, "years": years, "external": False})
        self._add_bone()
        return (f"{years:,} 年", f"得十万年魂骨（{part}，{years:,} 年）。")

    def _ev_external_year_options(self):
        return [("外附魂骨年限(10万-19万)", 1)]

    def _ev_external_year_roll(self, idx, opts):
        years = year_100k_draw(self.rng)
        self.fate.setdefault('事件魂骨', []).append(
            {"part": "外附魂骨", "years": years, "external": True})
        self._add_bone()
        return (f"{years:,} 年", f"得外附魂骨（{years:,} 年）。")

    # ---- 任务事件（带死亡判定）----
    def _add_mission(self, name):
        g = self._growth
        age = g['starting_age'] + (g['year'] - 1) if g else 0
        lvl = g['level'] if g else 0
        # 截止后抽到则不算（用户明确「如果……则不算」）
        if name == "封号斗罗(90岁前)" and age >= 90:
            return
        if name == "神位资格(95级前)" and lvl >= 95:
            return
        if name == "60级(25岁前)" and age >= 25:
            return
        if name == "双领域(90级前)" and lvl >= 90:
            return
        if name == "双魂骨(90级前)" and lvl >= 90:
            return
        if name == "第四魂环万年" and self.fate.get('环4_类型'):
            return
        if name == "第八魂环十万年" and self.fate.get('环8_类型'):
            return
        if name not in self._missions:
            self._missions.append(name)
        if name not in self.fate.get('任务列表', []):
            self.fate.setdefault('任务列表', []).append(name)
        if name == "第四魂环万年":
            self.fate['任务_第四魂环'] = True
        if name == "第八魂环十万年":
            self.fate['任务_第八魂环'] = True

    def _resolve_ring_missions(self):
        """结算「第四魂环万年」「第八魂环十万年」任务（带死亡判定）：
        · 第四魂环：年限 >=10000 → 等级+5 且 保命道具+1（达成）；否则 等级-10（失败）。
        · 第八魂环：年限 >=100000 → 第7环年限 ×1.5（达成）；否则 死亡（失败）。
        任务可在环抽出「前」或「后」接受——只要「任务标记存在 且 该环年限已定」即结算，
        两种顺序都覆盖。结算后清除标记并从待办移除。"""
        g = self._growth
        f = self.fate
        still = []
        for name in self._missions:
            if name == "第四魂环万年":
                if not f.get('任务_第四魂环') or f.get('环4_年限') is None:
                    still.append(name)
                    continue
                yrs = f.get('环4_年限') or 0
                if yrs >= 10000:
                    if g:
                        g['level'] = min(SOUL_POWER_CAP, g['level'] + 5)
                    f['保命道具'] = f.get('保命道具', 0) + 1
                    f.setdefault('任务达成', []).append(name)
                else:
                    if g:
                        g['level'] = max(0.0, g['level'] - 10)
                    f.setdefault('任务失败', []).append(name)
                f['任务_第四魂环'] = False
            elif name == "第八魂环十万年":
                if not f.get('任务_第八魂环') or f.get('环8_年限') is None:
                    still.append(name)
                    continue
                yrs = f.get('环8_年限') or 0
                if yrs >= 100000:
                    y7 = f.get('环7_年限')
                    if y7:
                        f['环7_年限'] = int(round(y7 * 1.5))
                    f.setdefault('任务达成', []).append(name)
                else:
                    self._kill("任务失败：第八魂环未满十万年")
                    f.setdefault('任务失败', []).append(name)
                f['任务_第八魂环'] = False
            else:
                still.append(name)
        self._missions = still

    def _check_missions(self):
        g = self._growth
        if not g:
            return
        age = g['starting_age'] + (g['year'] - 1)
        lvl = g['level']
        bones = self.fate.get('魂骨计数', 0)
        doms = len(self.fate.get('领域', []))
        qual = self.fate.get('神位资格') is not None
        still = []
        for name in self._missions:
            if name in ("第四魂环万年", "第八魂环十万年"):
                still.append(name)
                continue  # 由 _resolve_ring_missions 统一结算
            resolved = False
            if name == "双魂骨(90级前)":
                if bones >= 2:
                    self._mission_reward(name); resolved = True
                elif lvl >= 90:
                    self._kill("任务失败：90级前未集齐两块魂骨"); resolved = True
            elif name == "封号斗罗(90岁前)":
                if lvl >= 90:
                    self._mission_reward(name); resolved = True
                elif age >= 90:
                    self._kill("任务失败：90岁前未达封号斗罗"); resolved = True
            elif name == "神位资格(95级前)":
                if qual:
                    self._mission_reward(name); resolved = True
                elif lvl >= 95:
                    self._kill("任务失败：95级前未获神位资格"); resolved = True
            elif name == "60级(25岁前)":
                if lvl >= 60:
                    self._mission_reward(name); resolved = True
                elif age >= 25:
                    self._kill("任务失败：25岁前未达60级"); resolved = True
            elif name == "双领域(90级前)":
                if doms >= 2:
                    self._mission_reward(name); resolved = True
                elif lvl >= 90:
                    self._kill("任务失败：90级前未拥双领域"); resolved = True
            if not resolved:
                still.append(name)
        self._missions = still
        # 环类任务（第四/第八魂环）在此统一结算（覆盖「先抽环后接任务」的逆序）
        self._resolve_ring_missions()

    def _mission_reward(self, name):
        g = self._growth
        f = self.fate
        if name == "双魂骨(90级前)":
            part = weighted_choice(BONE_WHEEL, self.rng)[0]
            f.setdefault('事件魂骨', []).append(
                {"part": part, "years": self.rng.randint(1000, 9000), "external": False})
            self._add_bone()
        elif name == "封号斗罗(90岁前)":
            if g:
                g['level'] = min(SOUL_POWER_CAP, g['level'] + 5)
        elif name == "神位资格(95级前)":
            self._apply_ring_year_mult(1.30)
        elif name == "60级(25岁前)":
            if g:
                g['level'] = min(SOUL_POWER_CAP, g['level'] + 10)
        elif name == "双领域(90级前)":
            dom = weighted_choice(DOMAIN_WHEEL, self.rng)[0]
            if dom not in f.get('领域', []):
                f.setdefault('领域', []).append(dom)

    def _kill(self, reason):
        """致死判定；若有保命道具则免死一次。返回 True=已死，False=免死。"""
        if self.fate.get('保命道具', 0) > 0:
            self.fate['保命道具'] -= 1
            self.fate.setdefault('免死记录', []).append(reason)
            return False
        self.fate['游戏结束'] = True
        self.fate['结束原因'] = reason
        self.done = True
        return True

    def next(self):
        if self.index >= len(self._steps):
            self.done = True
            return None
        name, roll_func, opts_func = self._steps[self.index]
        opts = opts_func()
        if not opts:
            # 防御：状态不一致导致选项为空（极端情况下字段被误清），跳过该步避免崩溃
            self.index += 1
            if self.index >= len(self._steps):
                self.done = True
            return (name, "（跳过）", "选项为空，已跳过该步", 0)
        idx = pick_index(opts, self.rng)

        if name == "幼年事件类型":
            kind = opts[idx][0]
            _ret = roll_func(idx, opts)
            result, detail = _ret[0], _ret[1]
            if kind != "无事发生":
                # 把详情步插到当前位置之后（下次 next() 会先跑它）
                self._sinsert(self.index + 1, self._child_detail_step, self.index)
        else:
            _ret = roll_func(idx, opts)
            result, detail = _ret[0], _ret[1]

        if name == "年龄":
            # 重建步骤列表（保留已插入的详情步）
            self._steps = self._steps[:self.index + 1]
            self._rebuild_steps()

        # —— 年度事件系统（v28）懒插入 ——
        if name == "年度事件" and self.fate.get("年度事件") == "有事件发生":
            self._sinsert(self.index + 1, self._event_type_step, self.index)
        elif name == "事件类型":
            self._sinsert(self.index + 1, self._event_detail_step, self.index)
        elif name == "具体事件":
            pend = self.fate.pop('_pending_substeps', None)
            if pend:
                for i, st in enumerate(pend):
                    self._sinsert(self.index + 1 + i, st, self.index)
            if self.fate.pop('_pending_redo', False):
                # 颜值不足：重新抽取具体事件（同池）
                self._sinsert(self.index + 1, self._event_detail_step, self.index)
        elif name == "神等级转盘":
            self._sinsert(self.index + 1, self._god_specific_step, self.index)

        if name == "魂力修炼" and self._growth and not self._growth.get("done"):
            # 仍在魂力修炼阶段：本年抽完后检查是否触发了新的等级节点（10/20/.../90）。
            inserted = self._maybe_insert_rings(self._growth["level"])
            # 任务事件：每年检查截止/达成条件（可能在成长中致死）
            self._check_missions()
            # 神考待开启：年满 25 岁则启动 9 考（若尚未开始）
            if self.fate.get('神考_待开启') and not self.fate.get('神考状态'):
                age = self._growth['starting_age'] + (self._growth['year'] - 1)
                if age >= 25:
                    rank, god = self.fate.get('神考_神位')
                    # 窗口起点 = 实际取得资格的当年（≥25），与神等级转盘即时开启保持一致；
                    # 这样无论几岁开考，九考窗口都从开考年起向后排，不会漏掉已过去的考。
                    self._init_god_exam(rank, god, age)
            if self.done:
                self.index += 1
                if self.index >= len(self._steps):
                    self.done = True
                return (name, result, detail, idx)
            # 下一年步骤：神考判定(若有) → 剧情抉择(K) → 年度事件(K+1) → 魂力修炼(K+1)
            # 关键修复：剧情抉择(K) 必须排在下一年「魂力修炼(K+1)」之前。
            # 原顺序 event→story→growth 会让 growth(K+1) 落在最前，导致后续每年修炼步
            # 不断把抉择步往后挤成「连续修炼」长队；一旦某年猎环致死，所有抉择步被整体跳过（0 执行）。
            # 改为逆序插入（最后插入者落在最前）：先 修炼(最靠后) → 事件 → 抉择，
            # 最后若有神考判定则插到最前，保证每年抉择步紧跟当年修炼、立即结算。
            at = self.index + 1 + 4 * inserted
            self._sinsert(at, self._soul_growth_step, self.index)
            self._sinsert(at, self._soul_event_step, self.index)
            self._sinsert(at, self._story_choice_step_named(self._growth['year'] - 1), self.index)
            pending = self.fate.pop('_god_exam_pending', None)
            if pending and self.fate.get('神考状态'):
                self._sinsert(at, self._build_god_exam_judge_step(self._current_exam_idx()), self.index)
            self.index += 1
            if self.index >= len(self._steps):
                self.done = True
            return (name, result, detail, idx)

        if name == "魂力修炼" and self._growth and self._growth.get("done"):
            # 修为圆满（100 级）：结算神考剩余考核并收尾
            self._check_missions()
            self._maybe_insert_rings(self._growth["level"])
            at = self.index + 1
            # 最后一年（lived = 当前 year-1）的剧情抉择，置于神考收尾之前
            self._sinsert(at, self._story_choice_step_named(self._growth['year'] - 1), self.index)
            at += 1
            pending = self.fate.pop('_god_exam_pending', None)
            if pending and self.fate.get('神考状态'):
                self._sinsert(at, self._build_god_exam_judge_step(self._current_exam_idx()), self.index)
                at += 1
            if self.fate.get('神考状态'):
                self._flush_remaining_god_exams(at)
            self.index += 1
            if self.index >= len(self._steps):
                self.done = True
            return (name, result, detail, idx)

        # 神考·判定 步跑完后：根据结果插入「奖励 + 下一考任务」（第 9 考→继承神位）
        if "神考" in name and "判定" in name and self.fate.get('神考状态'):
            after = self.fate.pop('_god_exam_after', None)
            if after:
                kind, n = after
                if kind == 'pass':
                    self.fate['_god_exam_reward_n'] = n  # 让奖励步用真实考号（封顶后年龄冻结）
                    self._sinsert(self.index + 1, self._god_exam_reward_step, self.index)
                    if n < 9:
                        goals = self.fate['神考状态']['goals']
                        if n < len(goals):
                            self._sinsert(self.index + 2,
                                          self._build_god_exam_task_step(n + 1, goals[n]),
                                          self.index)

        # 魂环阶段：按 meta 懒插入条件子步（危机 / 反噬 / 魂骨部位 / 变异 / 重新猎取）
        meta = self._ring_meta.get(name)
        if meta:
            N, L, kind = meta
            if kind == '年限':
                # 第四/第八魂环任务判定（在危机插入前结算）
                self._resolve_ring_missions()
                if self.fate.get(f'环{N}_危机待触发'):
                    self._sinsert(self.index + 1, self._ring_lib[(N, '危机')], self.index)
            elif kind == '危机' and self.fate.get(f'环{N}_反噬待触发'):
                self._sinsert(self.index + 1, self._ring_lib[(N, '反噬')], self.index)
            elif kind == '魂骨判定':
                if self.fate.get(f'环{N}_魂骨待触发'):
                    self._sinsert(self.index + 1, self._ring_lib[(N, '魂骨部位')], self.index)
                elif self.fate.get(f'环{N}_变异待触发'):
                    self._sinsert(self.index + 1, self._ring_lib[(N, '魂兽变异')], self.index)
                elif not self.fate.get(f'环{N}_已获得'):
                    # 魂骨判定 = "无事发生" 且本环未获得 → 尾部插入「重新猎取」
                    self._sinsert(self.index + 1, self._ring_lib[(N, '重新猎取')], self.index)
            elif kind == '魂骨部位':
                # 魂骨部位已抽出，链尾追加「重新猎取」（若本环未获得）
                if not self.fate.get(f'环{N}_已获得'):
                    self._sinsert(self.index + 1, self._ring_lib[(N, '重新猎取')], self.index)
            elif kind == '魂兽变异':
                # 魂兽变异已结算，链尾追加「重新猎取」（若本环未获得）
                if not self.fate.get(f'环{N}_已获得'):
                    self._sinsert(self.index + 1, self._ring_lib[(N, '重新猎取')], self.index)

        # 各 roll_func 内部已 self.fate[name]=... 设置了字段；不重复覆盖
        self.index += 1
        if self.index >= len(self._steps):
            self.done = True
        return (name, result, detail, idx)

    def try_reroll_ring(self):
        """魂环猎取阶段「重新猎取」的体力结算（不负责 undo/重抽）。
        返回 ('ok', remain) 或 ('no_stamina', remain)。仅当 'ok' 时调用方才执行 undo/重抽。"""
        cost = self.RING_REROLL_STAMINA_COST
        sta = self.fate.get('体力', 0)
        if sta < cost:
            return ('no_stamina', sta)
        self.fate['体力'] = sta - cost
        return ('ok', self.fate['体力'])

    def undo_last(self):
        """回退最后一步（用于「重新抽本步」）。清除该步写入的 fate 字段，
        并级联移除其懒插入的后代步骤（事件子轮盘 / pending_substeps 多子步 /
        魂环条件子步），同时清理这些后代步写入的 fate 字段与列表型字段。"""
        if self.index <= 0:
            return
        self.index -= 1
        self.done = False
        name = self._steps[self.index][0]
        # 收集本步所有后代（含嵌套）并清理其 fate 字段
        remove_set = set()
        stack = [self.index]
        while stack:
            cur = stack.pop()
            for j, p in enumerate(self._parent):
                if p == cur and j not in remove_set:
                    remove_set.add(j)
                    stack.append(j)
        # —— 背包物品精确回退：收集本步及其后代写入的 iid，待会儿从背包中移除 ——
        remove_iids = set()
        for j in remove_set:
            if 0 <= j < len(self._bag_iids):
                remove_iids.update(self._bag_iids[j])
        if 0 <= self.index < len(self._bag_iids):
            remove_iids.update(self._bag_iids[self.index])
        for j in sorted(remove_set, reverse=True):
            dname = self._steps[j][0]
            for k in _STEP_CLEAN.get(dname, []):
                self.fate.pop(k, None)
            for k in self._ring_keys.get(dname, []):
                self.fate.pop(k, None)
            for lst_key in _EVENT_LIST_STEPS.get(dname, ()):
                lst = self.fate.get(lst_key)
                if isinstance(lst, list) and lst:
                    lst.pop()
        for j in sorted(remove_set, reverse=True):
            if 0 <= j < len(self._steps):
                del self._steps[j]
                del self._parent[j]
                if 0 <= j < len(self._bag_iids):
                    del self._bag_iids[j]
        # 清理本步自身写入的 fate 字段
        for k in _STEP_CLEAN.get(name, []):
            self.fate.pop(k, None)
        for k in self._ring_keys.get(name, []):
            self.fate.pop(k, None)
        for lst_key in _EVENT_LIST_STEPS.get(name, ()):
            lst = self.fate.get(lst_key)
            if isinstance(lst, list) and lst:
                lst.pop()
        # 背包物品：按收集到的 iid 精确移除本步及其后代写入的条目
        if remove_iids:
            bag = self.fate.get('背包物品')
            if isinstance(bag, list):
                self.fate['背包物品'] = [it for it in bag if it.get('iid') not in remove_iids]
        # 若本步是「危机」且曾置游戏结束，撤销之
        if name in self._ring_meta and self._ring_meta[name][2] == '危机' \
                and '游戏结束' in self.fate:
            self.fate.pop('游戏结束', None)
        # v30.6 剧情抉择：回退本步的 flag/记录（编年史属修炼步，不留在此回退）
        if name.startswith("剧情抉择"):
            snap = self.fate.pop('_story_undo', None)
            if snap:
                self.fate['剧情状态'] = snap['剧情状态']
            rec = self.fate.get('剧情抉择记录')
            if isinstance(rec, list) and rec:
                rec.pop()
        # 年龄步：按（已清除的）幼年分支重建后续步骤
        if name == "年龄":
            self._steps = self._steps[:self.index + 1]
            self._rebuild_steps()

    def undo_ring(self, N):
        """整环重抽：把第 N 环的所有子步命运字段清空，并从步骤流中移除「条件子步」
        （危机/反噬/魂骨部位/魂兽变异），但**保留 4 个固定子步**（类型/魂兽/年限/魂骨判定）
        在步骤流中，使重抽能从「类型」步重新开始（类型→魂兽→年限→魂骨判定→条件子步）。

        不能用 undo_last 反复级联：级联会把后面的固定子步（年限/魂骨判定）也从步骤流删掉，
        导致重抽后「年限」步消失、直接跳到年度事件（即用户反馈的 bug）。这里只清 fate +
        移除条件子步，固定子步原位保留以待重抽。
        """
        fixed_kinds = {'类型', '魂兽', '年限', '魂骨判定'}
        # 1) 找到本环「类型」步位置
        start = None
        for i, s in enumerate(self._steps):
            meta = self._ring_meta.get(s[0])
            if meta and meta[0] == N and meta[2] == '类型':
                start = i
                break
        if start is None:
            return
        # 2) 收集本环所有连续子步索引（N 相同）
        ring_idxs = []
        i = start
        while i < len(self._steps):
            meta = self._ring_meta.get(self._steps[i][0])
            if meta and meta[0] == N:
                ring_idxs.append(i)
                i += 1
            else:
                break
        # 3) 清空 fate + 收集条件子步待移除 + 背包 iid
        remove_positions = []
        remove_iids = set()
        for i in ring_idxs:
            nm = self._steps[i][0]
            meta = self._ring_meta[nm]
            for k in _STEP_CLEAN.get(nm, []):
                self.fate.pop(k, None)
            for k in self._ring_keys.get(nm, []):
                self.fate.pop(k, None)
            for lst_key in _EVENT_LIST_STEPS.get(nm, ()):
                lst = self.fate.get(lst_key)
                if isinstance(lst, list) and lst:
                    lst.pop()
            if 0 <= i < len(self._bag_iids):
                remove_iids.update(self._bag_iids[i])
            if meta[2] not in fixed_kinds:
                remove_positions.append(i)
        # 4) 移除条件子步（高→低，保持索引稳定）
        for i in sorted(remove_positions, reverse=True):
            del self._steps[i]
            del self._parent[i]
            del self._bag_iids[i]
        # 5) 背包物品精确回退（条件子步加入的）
        if remove_iids:
            bag = self.fate.get('背包物品')
            if isinstance(bag, list):
                self.fate['背包物品'] = [it for it in bag
                                         if it.get('iid') not in remove_iids]
        # 6) 定位到「类型」步，等待重抽
        self.index = start
        self.done = False

    def roll_all(self):
        history = []
        while not self.done:
            r = self.next()
            if r is None:
                break
            history.append(r)
        return self.fate, history


def format_fate(fate):
    lines = []
    for key in ["性别", "魅力", "出生地", "所处时代", "年龄"]:
        if key in fate:
            lines.append(f"· {key}：{fate[key]}")
    if fate.get('幼年事件类型'):
        lines.append(
            f"· 幼年事件：{fate.get('幼年事件类型')} —— {fate.get('幼年事件')}"
        )
        if fate.get('幼年事件奖励') and fate['幼年事件奖励'] not in ("无", "命运于此埋下伏笔。"):
            lines.append(f"　　奖励：{fate.get('幼年事件奖励')}")
    lines.append(f"· 武魂类型：{fate.get('武魂类型')}")
    soul = fate.get('本命武魂', '')
    if fate.get('双生武魂'):
        soul += f"　（双生：{fate.get('第二武魂')}）"
    lines.append(f"· 本命武魂：{soul}")
    if fate.get('先天魂力') is not None:
        base = fate.get('先天魂力_基础')
        delta = fate.get('先天魂力_加成', 0.0) or 0.0
        if base is not None and abs(delta) >= 0.05:
            lines.append(f"· 先天魂力：{fate.get('先天魂力')} 级　（基础 {base} {delta:+.1f}）")
        else:
            lines.append(f"· 先天魂力：{fate.get('先天魂力')} 级")
    if '最终魂力' in fate:
        tier = fate.get('修炼档位')
        tname = _TIER_NAME.get(tier, tier)
        lines.append(
            f"· 魂力修炼：{fate.get('最终魂力')} 级　"
            f"（{fate.get('修炼类别')}·{tname}，{fate.get('修炼分段')}）"
        )
    return "\n".join(lines)


def collect_rings(fate, current_level=None):
    """从 fate 中读取交互猎取得到的魂环记录（按环序）。

    返回 list[dict]，每枚环含：index/level/type/beast/beast_rarity/
    beast_strength/years/years_tier/crisis/backlash/bone_judge/bone/mutation/level_adj/acquired。

    current_level: 若提供，则过滤掉「当前魂力 < 该环等级阈值」的不应显示环。
    用途：魂力可被改命/反噬事件上下浮动，若曾到过 10 级拿到第 1 环、之后被反噬
    压到 1.80 级，fate 里仍存着环数据，但此时不应再展示「第 1 环」。

    acquired: 吸取成功才置 True；吸取失败 / 爆体而亡皆未置位 → 被过滤掉。
    用途：抽到超限年限进入「危机」转盘，若抽中「吸取失败」进入反噬，
    不论反噬结果（魂力倒退 / 武魂暗伤 / 无事情发生），按游戏逻辑都需重抽
    本环（升回等级后会再次插入魂兽类型 → 魂兽 → 年限 → 危机 完整流程）；
    命运书仍保留全部历史，本过滤只影响「魂环配置」面板的可视性。
    """
    rings = []
    for N in range(1, len(RING_LEVELS) + 1):
        if not fate.get(f'环{N}_类型'):
            continue
        # 未真正吸收成功 → 不显示（fate 历史保留，命运书仍可见）
        if not fate.get(f'环{N}_已获得'):
            continue
        L = RING_LEVELS[N - 1]
        if current_level is not None and current_level < L:
            # 魂力不达该环阈值，过滤掉（fate 数据保留，便于升级后重新显示）
            continue
        rings.append({
            'index': N, 'level': L,
            'type': fate.get(f'环{N}_类型'),
            'beast': fate.get(f'环{N}_魂兽'),
            'beast_rarity': fate.get(f'环{N}_魂兽稀有'),
            'beast_strength': fate.get(f'环{N}_魂兽强度'),
            'years': fate.get(f'环{N}_年限'),
            'years_tier': fate.get(f'环{N}_年限档'),
            'crisis': fate.get(f'环{N}_危机'),
            'backlash': fate.get(f'环{N}_反噬'),
            'bone_judge': fate.get(f'环{N}_魂骨判定'),
            'bone': fate.get(f'环{N}_魂骨'),
            'mutation': fate.get(f'环{N}_变异'),
            'level_adj': fate.get(f'环{N}_等级调整', 0),
            'acquired': True,
        })
    return rings


if __name__ == "__main__":
    r = FateRoller()
    f, h = r.roll_all()
    print("=== 命运总览 ===")
    print(format_fate(f))
    print("\n=== 步骤明细 ===")
    for name, result, detail, idx in h:
        print(f"[{name}] idx={idx}  {result}  | {detail}")