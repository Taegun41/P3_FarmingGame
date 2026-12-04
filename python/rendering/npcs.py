"""마을 사람들 (P3): farm.json "npcs" 목록으로 NPC를 세우고, 가까이 가서 E를 누르면 대화하거나 가게 창을 연다.

NPC 한 명 = {id, name, model, pos, rotY, role, lines, shop, intro, moveTo}
  role: "talk"(대사만), "shop"(대사 한 줄 뒤 가게 창, shop = data/shops.json의 가게 id)
  intro: 처음 만났을 때 한 번 하는 긴 대사(이장님), lines: 그 뒤로 번갈아 하는 짧은 대사
  moveTo: intro가 끝나면 옮겨 갈 자리(이장님: 농장 정류장 -> 마을 회관)
대화창은 main.py가 그린다(draw_dialog). 여기는 NPC의 상태만 갖는다.
"""
import math

import numpy as np

REACH = 2.6       # m, 이만큼 가까우면 E로 말을 걸 수 있다


class Npc:
    def __init__(self, scene, cfg):
        self.cfg = cfg
        self.id, self.name = cfg["id"], cfg["name"]
        self.role = cfg.get("role", "talk")
        self.shop = cfg.get("shop")
        self.inst = scene.make(cfg)
        self.inst.name = cfg["name"]
        self.home_heading = self.inst.heading
        self.lines = cfg.get("lines", [])
        self.ask = cfg.get("ask")                    # P3: 물어볼 것을 고르게 하는 첫마디 (topics와 함께)
        self.topics = cfg.get("topics", [])          # P3: [{"q": 고를 말, "a": [대답 대사들]}]
        self.intro = list(cfg.get("intro", []))
        self.talks = 0
        a = self.inst.animator
        if a is not None and a.has("idle"):
            a.play("idle")

    @property
    def pos(self):
        return self.inst.pos

    def near(self, p, reach=REACH):
        return math.hypot(p[0] - self.pos[0], p[2] - self.pos[2]) < reach

    def choices(self):
        """지금 대화 끝에 고를 질문들 (처음 소개가 아닐 때만)."""
        return self.topics if self.topics and self.ask and self.talks > (1 if self.intro else 0) else None

    def next_lines(self):
        """이번에 말을 걸었을 때 할 대사 목록. 처음이고 intro가 있으면 intro 전부."""
        if self.talks == 0 and self.intro:
            out = self.intro
        elif self.topics and self.ask:               # P3: 첫마디 뒤에 물어볼 것을 고른다(main.py가 고르기 창)
            out = [self.ask]
        elif self.lines:
            out = [self.lines[(self.talks - (1 if self.intro else 0)) % len(self.lines)]]
        else:
            out = ["..."]
        self.talks += 1
        return out

    def face(self, p):
        d = np.asarray(p, float) - self.pos
        self.inst.heading = math.atan2(d[0], d[2])

    def move_after_intro(self):
        """intro를 마친 뒤 moveTo 자리로 옮긴다(화면 밖에서 일어나는 일이라 순간 이동)."""
        mv = self.cfg.get("moveTo")
        if mv:
            self.inst.pos[:] = mv["pos"]
            self.inst.heading = math.radians(mv.get("rotY", 0.0))
            self.home_heading = self.inst.heading
            self.cfg = {**self.cfg, "moveTo": None}

    def update(self, dt):
        if self.inst.animator is not None:
            self.inst.animator.update(dt)
