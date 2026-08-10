# -*- coding: utf-8 -*-
"""
命运轮盘 · 斗罗大陆（第一部）—— 安卓版（Kivy，唐家三少 著）
界面层用 Kivy 重写（适配手机竖屏），命运逻辑零改动复用桌面版 fate.py / data.py / character.py。
转盘渲染复用 wheel_render.py（纯 PIL，确定性），旋转动画交给 Kivy Image.rotate。

布局（竖向单页）：
  ┌ 顶部状态栏：斗罗历 XXXX 年 · 步名 · 角色魂力 ─┐
  ├ 中央：转盘图片 + 正上方固定指针 ─────────────┤
  ├ 步骤名 / 结果 / 详情（剧情引子等）───────────┤
  ├ 按钮行：转动 / 重新抽 / 下一个 ─────────────┤
  └ 底部 Tab：势力亲和度 / 穿越者命运书 / 背包 ───┘
"""
import io

from kivy.app import App
from kivy.clock import Clock
from kivy.core.image import Image as CoreImage
from kivy.lang import Builder
from kivy.properties import StringProperty, NumericProperty, ObjectProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.button import Button
from kivy.uix.label import Label
from kivy.uix.image import Image
from kivy.uix.scrollview import ScrollView
from kivy.uix.tabbedpanel import TabbedPanel, TabbedPanelItem
from kivy.uix.gridlayout import GridLayout
from kivy.uix.widget import Widget

import data
from fate import FateRoller, format_fate, collect_rings
from character import build_character
import wheel_render

# Kivy 的 Image.rotate 角度语义：正角度=顺时针（与 PIL 数学角相反）。
# 桌面端 target_rotation_for 给出「让第 idx 扇区中心到 12 点」所需的 PIL 数学角（逆时针为正）。
# 为了复用同一目标位置，Kivy 端取 KIVY_ROT = -(pil_rotation) % 360，保持指针（固定在正上方）对准。
KIVY_BASE = -(90) % 360  # Kivy 下把 12 点当作角度 0 的基准补偿


def pil_to_kivy_target(idx, options):
    """返回 Kivy 端 Image.rotate 需要的最终角度（让 idx 扇区中心对准正上方指针）。"""
    pil_rot = wheel_render.target_rotation_for(idx, options)
    return (-pil_rot) % 360


KV = r'''
<WheelImg@Image>:
    # 固定尺寸由布局约束，旋转动画用 canvas.rotate
    allow_stretch: True
    keep_ratio: True

<RootWidget>:
    orientation: "vertical"
    padding: 8
    spacing: 6

    # ---------------- 顶部状态栏 ----------------
    BoxLayout:
        size_hint_y: None
        height: "52dp"
        padding: 6
        spacing: 6
        canvas.before:
            Color:
                rgba: 0.18, 0.43, 0.93, 1
            Rectangle:
                pos: self.pos
                size: self.size
        Label:
            id: year_label
            text: root.year_text
            size_hint_x: 0.40
            font_size: "15sp"
            bold: True
            color: 1,1,1,1
            halign: "left"
            valign: "middle"
        Label:
            id: step_label
            text: root.step_text
            size_hint_x: 0.28
            font_size: "13sp"
            color: 1,1,1,1
            halign: "center"
            valign: "middle"
        Label:
            id: char_label
            text: root.char_text
            size_hint_x: 0.24
            font_size: "12sp"
            color: 1,1,1,1
            halign: "right"
            valign: "middle"
        Button:
            id: reset_btn
            text: "重开"
            size_hint_x: 0.18
            font_size: "12sp"
            background_color: 0.95, 0.95, 0.95, 1
            color: 0.2,0.2,0.2,1
            on_release: root.on_reset()

    # ---------------- 中央转盘 ----------------
    BoxLayout:
        size_hint_y: 0.52
        orientation: "vertical"
        Label:
            id: pointer
            text: "▼"
            size_hint_y: None
            height: "18dp"
            font_size: "16sp"
            color: 0.78, 0.16, 0.16, 1
            halign: "center"
        Image:
            id: wheel
            size_hint: (1, 1)
            allow_stretch: True
            keep_ratio: True
            canvas.before:
                PushMatrix
                Rotate:
                    angle: root.wheel_angle
                    origin: self.center
            canvas.after:
                PopMatrix

    # ---------------- 步骤 / 结果 / 详情 ----------------
    BoxLayout:
        size_hint_y: None
        height: "118dp"
        orientation: "vertical"
        padding: 4
        spacing: 2
        Label:
            id: title_label
            text: "命运轮盘 · 斗罗大陆"
            size_hint_y: None
            height: "22dp"
            font_size: "14sp"
            bold: True
            color: 0.13,0.13,0.13,1
            halign: "left"
            valign: "middle"
            text_size: self.size
        Label:
            id: result_label
            text: ""
            size_hint_y: None
            height: "22dp"
            font_size: "13sp"
            color: 0.18,0.43,0.93,1
            halign: "left"
            valign: "middle"
            text_size: self.size
        ScrollView:
            size_hint_y: 1
            Label:
                id: detail_label
                text: "点击下方「转动」，天地为你旋转定数。"
                font_size: "12sp"
                color: 0.4,0.4,0.4,1
                halign: "left"
                valign: "top"
                text_size: self.width, None
                size_hint_y: None
                height: self.texture_size[1]

    # ---------------- 按钮行 ----------------
    BoxLayout:
        size_hint_y: None
        height: "48dp"
        spacing: 8
        padding: 2
        Button:
            id: spin_btn
            text: "🎯 转动命运轮盘"
            font_size: "14sp"
            background_color: 0.18, 0.43, 0.93, 1
            color: 1,1,1,1
            on_release: root.on_spin()
        Button:
            id: reroll_btn
            text: "↺ 重新抽"
            font_size: "13sp"
            background_color: 0.6, 0.6, 0.62, 1
            color: 1,1,1,1
            on_release: root.on_reroll_step()
            opacity: 0 if not root.show_reroll else 1
        Button:
            id: next_btn
            text: "下一个 ▶"
            font_size: "13sp"
            background_color: 0.18, 0.7, 0.4, 1
            color: 1,1,1,1
            on_release: root.on_next_step()
            opacity: 0 if not root.show_next else 1

    # ---------------- 底部 Tab ----------------
    TabbedPanel:
        id: tabs
        size_hint_y: 0.30
        do_default_tab: False
        tab_width: "100dp"
        TabbedPanelItem:
            text: "势力亲和度"
            ScrollView:
                GridLayout:
                    id: affinity_grid
                    cols: 1
                    size_hint_y: None
                    height: self.minimum_height
                    spacing: 3
                    padding: 6
        TabbedPanelItem:
            text: "命运书"
            ScrollView:
                Label:
                    id: book_label
                    text: ""
                    font_size: "12sp"
                    color: 0.2,0.2,0.2,1
                    halign: "left"
                    valign: "top"
                    text_size: self.width, None
                    size_hint_y: None
                    height: self.texture_size[1]
        TabbedPanelItem:
            text: "背包"
            ScrollView:
                Label:
                    id: bag_label
                    text: "（尚无物品）"
                    font_size: "12sp"
                    color: 0.2,0.2,0.2,1
                    halign: "left"
                    valign: "top"
                    text_size: self.width, None
                    size_hint_y: None
                    height: self.texture_size[1]
'''


class RootWidget(BoxLayout):
    year_text = StringProperty("斗罗历 — 年")
    step_text = StringProperty("准备开始")
    char_text = StringProperty("—")
    wheel_angle = NumericProperty(0)        # Kivy 端当前旋转角
    show_reroll = ObjectProperty(False)
    show_next = ObjectProperty(False)

    def __init__(self, **kw):
        super().__init__(**kw)
        self.roller = FateRoller()
        self.current_rotation = 0.0
        self.spinning = False
        self.step_count = 0
        self.pending = None
        self._last_opts = []
        self._anim_event = None
        self._refresh_after_init()

    # ---------------- 初始化/重置 ----------------
    def _refresh_after_init(self):
        self._last_opts = self.roller.current_options() or []
        self._redraw_wheel(0.0)
        self._refresh_top()
        wy = self.roller.current_world_year()
        self.year_text = f"斗罗历 {wy} 年" if wy else "斗罗历 — 年"
        self.ids.detail_label.text = "点击下方「转动」，天地为你旋转定数。"
        self.ids.title_label.text = "命运轮盘 · 斗罗大陆"
        self.ids.result_label.text = ""
        self.show_reroll = False
        self.show_next = False
        self.ids.book_label.text = ""
        self._refresh_affinity()

    def on_reset(self):
        if self._anim_event:
            self._anim_event.cancel()
            self._anim_event = None
        self.roller = FateRoller()
        self.current_rotation = 0.0
        self.spinning = False
        self.step_count = 0
        self.pending = None
        # 清空背包/亲和度 Tab 之外的内容
        self._refresh_after_init()

    # ---------------- 轮盘绘制 ----------------
    def _redraw_wheel(self, angle):
        png = wheel_render.render_wheel_png_bytes(self._last_opts, angle,
                                                  size=wheel_render.WHEEL_SIZE)
        # CoreImage 从内存 bytes 加载，不落盘
        cim = CoreImage(io.BytesIO(png), ext="png")
        self.ids.wheel.texture = cim.texture
        self.wheel_angle = angle

    # ---------------- 顶部状态 ----------------
    def _refresh_top(self):
        f = self.roller.fate
        innate = f.get("先天魂力")
        g = self.roller._growth
        if g and not g.get("done"):
            cur_level = g["level"]
            age = g["starting_age"] + (g["year"] - 1)
            soul_disp = f"{cur_level:.2f} 级 · {age}岁"
        else:
            cur_level = f.get("最终魂力")
            soul_disp = "—"
            if innate is not None and cur_level is not None:
                soul_disp = f"{innate}→{cur_level:.2f} 级"
            elif innate is not None:
                soul_disp = f"{innate} 级"
            age = f.get("最终年龄") or f.get("年龄", "")
            if age:
                soul_disp = f"{age} · {soul_disp}"
        self.char_text = soul_disp
        wy = self.roller.current_world_year()
        self.year_text = f"斗罗历 {wy} 年" if wy else "斗罗历 — 年"
        ns = self.roller.current_step_name() or "准备开始"
        self.step_text = f"第{self.step_count+1}步" if self.step_count == 0 else f"第{self.step_count+1}步·{ns[:6]}"

    # ---------------- 交互：转动 ----------------
    def on_spin(self):
        if self.spinning:
            return
        if self.roller.done:
            # 已到终局：提示并可重开
            self.ids.detail_label.text = "你的命运已然落定。点下方「重新投胎」再开一局。"
            return
        opts = self.roller.current_options() or []
        self._last_opts = opts
        pending = self.roller.next()
        if pending is None:
            return
        step, result, detail, picked_idx = pending
        self.pending = (step, result, detail)
        self._animate_to(picked_idx, opts, step, result, detail)

    def _animate_to(self, picked_idx, opts, step, result, detail):
        final_kivy = pil_to_kivy_target(picked_idx, opts)
        start = self.current_rotation % 360
        end = start + 8 * 360 + ((final_kivy - start) % 360)
        self.spinning = True
        self.show_reroll = False
        self.show_next = False
        self.ids.spin_btn.disabled = True
        self._anim = {"frame": 0, "total": 70, "start": start, "end": end,
                      "step": step, "result": result, "detail": detail}

        def tick(dt):
            a = self._anim
            a["frame"] += 1
            t = a["frame"] / a["total"]
            ang = a["start"] + (a["end"] - a["start"]) * wheel_render.ease_out(t)
            self._redraw_wheel(ang)
            if a["frame"] >= a["total"]:
                if self._anim_event:
                    self._anim_event.cancel()
                    self._anim_event = None
                self.current_rotation = a["end"]
                self._redraw_wheel(self.current_rotation)
                self._reveal(step, result, detail)
        self._anim_event = Clock.schedule_interval(tick, 1/40)

    # ---------------- 揭示结果 ----------------
    def _reveal(self, step, result, detail):
        if step != "魂力修炼":
            self.step_count += 1
        if step == "具体事件":
            etype = self.roller.fate.get("当前事件类型", "")
            label = f"年度事件 · {etype}" if etype else "年度事件"
        else:
            label = step
        self.ids.title_label.text = f"第 {self.step_count} 步 · {label}"
        self.ids.result_label.text = result or ""
        self.ids.detail_label.text = detail or ""
        self._append_book(step, result, detail)
        self.spinning = False
        self.ids.spin_btn.disabled = False
        self._refresh_top()
        self._refresh_affinity()

        f = self.roller.fate
        if self.roller.done:
            self.show_reroll = False
            self.show_next = False
            if f.get("游戏结束"):
                self.ids.detail_label.text += "\n\n💥 爆体而亡 · 点「重新投胎」再开一局"
            else:
                self.ids.detail_label.text += "\n\n命运落定 · 可「重新投胎」再开一局"
            self._finale()
            return

        if step == "魂力修炼":
            g = self.roller._growth
            self.ids.spin_btn.text = f"🎯 修炼第 {g['year']} 年（修炼中）"
            self.show_reroll = False
            self.show_next = False
        else:
            is_ring = step in self.roller._ring_meta
            self.ids.reroll_btn.text = "↺ 重新猎取魂环" if is_ring else "↺ 重新抽"
            self.show_reroll = True
            self.show_next = True
            self.ids.spin_btn.text = "✅ 已定"
            self.ids.spin_btn.disabled = True

    # ---------------- 下一步 / 重抽 ----------------
    def on_next_step(self):
        self.show_reroll = False
        self.show_next = False
        self.ids.spin_btn.disabled = False
        next_step = self.roller.current_step_name()
        if next_step:
            self.ids.title_label.text = f"第 {self.step_count + 1} 步 · {next_step}"
            self.ids.result_label.text = ""
            self.ids.detail_label.text = "点击下方按钮，天地为你旋转定数"
            if next_step == "魂力修炼":
                self.ids.spin_btn.text = "📈 开始逐年修炼"
            elif "·第" in next_step:
                self.ids.spin_btn.text = f"🎯 抽取「{next_step}」"
            elif next_step.startswith("势力亲和度转盘"):
                self.ids.spin_btn.text = "🎯 抽取势力奖赏"
            else:
                self.ids.spin_btn.text = "🎯 转动命运轮盘"
            # 剧情抉择步：先展示引子
            if next_step.startswith("剧情抉择"):
                intro = self.roller.fate.get("当前剧情引子", "")
                if intro:
                    self.ids.detail_label.text = intro
                    self.ids.spin_btn.text = "🎯 转动命运轮盘 · 做出你的抉择"
        self._last_opts = self.roller.current_options() or []
        self._redraw_wheel(0.0)
        self.current_rotation = 0.0
        self._refresh_top()

    def on_reroll_step(self):
        if self.spinning:
            return
        step, _, _ = self.pending if self.pending else (None, None, None)
        if self.roller.current_step_name() == "魂力修炼":
            self.roller._growth = None
            self.on_spin()
            return
        if step and step in self.roller._ring_meta:
            kind, sta = self.roller.try_reroll_ring()
            if kind == "no_stamina":
                cost = self.roller.RING_REROLL_STAMINA_COST
                self.ids.detail_label.text = (
                    f"⚠ 体力不足（{sta}/{self.roller.fate.get('体力上限',200)}），"
                    f"无法重新猎取魂环。每次重抽需 {cost} 体力。")
                return
            N, L, _ = self.roller._ring_meta[step]
            self.roller.undo_ring(N)
            self.on_spin()
            return
        if step and step.startswith("剧情抉择"):
            self.roller.undo_story_choice()
            self.on_spin()
            return
        if step and step.startswith("势力亲和度转盘"):
            self.roller.redo_affinity_wheel()
            self.on_spin()
            return
        self.roller.undo_last()
        self.on_spin()

    # ---------------- 命运书 ----------------
    def _append_book(self, step, result, detail):
        cur = self.ids.book_label.text
        block = f"【{step}】 {result}\n"
        if detail:
            # 详情去掉多余换行，保持紧凑
            block += f"　　{detail.strip()}\n"
        block += "\n"
        self.ids.book_label.text = cur + block

    def _finale(self):
        f = self.roller.fate
        lines = []
        if f.get("游戏结束"):
            lines.append("════════ 爆 体 而 亡 ════════\n")
            lines.append("魂力远超躯体承受，魂环炸裂，魂飞魄散……\n")
            rings = collect_rings(f, current_level=f.get("最终魂力"))
            if rings:
                lines.append(f"\n你已猎得 {len(rings)} 枚魂环：\n")
                for rg in rings:
                    yrs = rg.get("years") or 0
                    lines.append(f"  第{rg['index']}环（{rg['level']}级）·"
                                 f"{rg.get('beast') or '—'} · {yrs:,}年\n")
        else:
            lines.append("════════ 命 运 总 览 ════════\n")
            lines.append(format_fate(f) + "\n")
            if f.get("寿元"):
                lines.append(f"\n※ 修炼圆满，晋为「{f.get('魂师称号','魂师')}」，"
                             f"天年约 {f['寿元']} 载。\n")
        # 编年史
        ch = f.get("编年史", [])
        if ch:
            lines.append("\n════════ 斗罗大陆编年史 ════════\n")
            for e in ch:
                lines.append(f"　斗罗历{e['world_year']}年（第{e['player_year']}年·{e['era']}）：{e['text']}\n")
        # 结局
        try:
            end_title, end_desc = data.compute_ending(f)
        except Exception:
            end_title, end_desc = ("未知结局", "")
        f["结局"] = end_title
        lines.append(f"\n════════ 命 运 结 局 ════════\n【{end_title}】\n{end_desc}\n")
        st = f.get("剧情状态", {}) or {}
        lines.append(
            f"　立场：{st.get('阵营','未定')}｜唐三羁绊：{st.get('唐三关系',0)}"
            f"｜七怪羁绊：{st.get('羁绊_七怪',0)}\n")
        # 追加到命运书
        self.ids.book_label.text += "\n" + "".join(lines) + "\n—— 唐家三少 题\n"
        # 背包
        self._refresh_bag()

    # ---------------- 背包 ----------------
    def _refresh_bag(self):
        items = self.roller.fate.get("背包") or []
        names = [it.get("name", "物品") if isinstance(it, dict) else str(it) for it in items]
        if not names:
            self.ids.bag_label.text = "（尚无物品）"
        else:
            self.ids.bag_label.text = "　" + "\n　".join(names)

    # ---------------- 势力亲和度 ----------------
    def _refresh_affinity(self):
        grid = self.ids.affinity_grid
        grid.clear_widgets()
        aff = self.roller.fate.get("势力亲和度", {}) or {}
        for fid, info in data.FACTIONS.items():
            v = aff.get(fid, 0)
            color = info["color"]
            row = BoxLayout(size_hint_y=None, height="26dp", spacing=6, padding=(2, 0))
            name = Label(text=info["name"], size_hint_x=0.22, font_size="12sp",
                         color=(0.13,0.13,0.13,1), halign="left", valign="middle")
            # 进度条用自定义 Widget 画（0 居中，正向右/负向左红）
            bar = AffinityBar(value=v, color=color, size_hint_x=0.5)
            pct = Label(text=f"{v:.1f}%", size_hint_x=0.16, font_size="11sp",
                        color=(0.13,0.13,0.13,1), halign="right")
            tiers = self.roller.fate.get("势力亲和度解锁档", {}).get(fid, 0)
            tier = Label(text=("未解锁" if tiers == 0 else f"{tiers}%档"),
                         size_hint_x=0.12, font_size="10sp",
                         color=(0.5,0.5,0.5,1), halign="left")
            row.add_widget(name)
            row.add_widget(bar)
            row.add_widget(pct)
            row.add_widget(tier)
            grid.add_widget(row)


class AffinityBar(Widget):
    """亲和度水平条：0 居中，正向右（势力色），负向左（红）。"""
    def __init__(self, value=0, color="#888888", **kw):
        super().__init__(**kw)
        self.value = value
        self.color = color
        self.bind(size=self._redraw, pos=self._redraw)

    def _redraw(self, *a):
        self.canvas.clear()
        from kivy.graphics import Color, Rectangle, Line
        w, h = self.size
        if w < 4 or h < 4:
            return
        with self.canvas:
            Color(0.94, 0.95, 0.96, 1)
            Rectangle(pos=self.pos, size=self.size)
            Color(0.78, 0.80, 0.84, 1)
            Line(points=[self.x + w/2, self.y, self.x + w/2, self.y + h], width=1)
            v = max(-100, min(100, self.value))
            if v > 0:
                Color(*self._hex(self.color))
                Rectangle(pos=(self.x + w/2, self.y), size=(v/100.0 * (w/2), h))
            elif v < 0:
                Color(0.75, 0.22, 0.17, 1)
                Rectangle(pos=(self.x + w/2 - abs(v)/100.0 * (w/2), self.y),
                           size=(abs(v)/100.0 * (w/2), h))

    def _hex(self, h):
        h = h.lstrip("#")
        return (int(h[0:2],16)/255, int(h[2:4],16)/255, int(h[4:6],16)/255, 1)


class FateApp(App):
    def build(self):
        Builder.load_string(KV)
        root = RootWidget()
        # 顶部加一个「重新投胎」浮钮：用 App 级 action bar 之外，简单在标题旁放按钮
        return root

    def on_start(self):
        # 绑定「重新投胎」：在顶部状态栏 year_label 长按不便，改为双击 title 重置
        pass


if __name__ == "__main__":
    FateApp().run()
