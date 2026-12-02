"""오프닝 (P3): 주가 폭락 -> 귀농 결심 -> 정착금 대출(난이도) 선택 -> 하늘에서 버스 정류장으로.

    chart (그래픽스 주가 그래프가 오르다 '매수!' 직후 폭락) -> story (한 줄씩 타자 치듯)
    -> choose (A/B/C 또는 1/2/3) -> arrive (하늘에서 농장을 내려다보다 정류장으로, 버스가 들어옴) -> 끝

Esc: 그래프·이야기는 건너뛰고 바로 선택 화면으로, 도착 장면은 바로 끝. 선택은 건너뛸 수 없다(난이도).
대출 규칙은 logic/economy.py(take_loan), 대출 목록은 data/loans.json. 여기는 보여 주기만 한다.
모든 화면은 HUD(사각형과 글자)로 그린다: 그림 에셋 없이 그래프도 점으로 찍는다.
"""
import math
import random

import numpy as np

CHART_TIME = 5.0           # s, 그래프를 다 그리는 시간
CRASH_AT = 0.72            # 그래프 진행 중 고점(매수) 위치
CHART_HOLD = 1.6           # s, 폭락 뒤 잠깐 멈춤
STORY = ["전 재산을 '그래픽스(GRPX)' 고점에 넣었다.",
         "…모든 걸 잃었다. 남은 건 할아버지가 물려주신 시골 땅 하나.",
         "그래, 귀농하자. 먼저 정착금부터 빌려야 한다."]
TYPE_SPEED = 24.0          # 글자 / s
LINE_PAUSE = 0.8           # s
ARRIVE_TIME = 6.0          # s, 하늘 -> 정류장
FADE = 0.6
BUS_IN = (3.2, 5.2)        # s, 버스가 숲 틈에서 정류장까지 들어오는 구간
BUS_FROM = 28.0            # m, 정류장보다 동쪽에서 출발
TIP = "북쪽 집에서 E: 한 달 자기 · 논에서 농사 · 상인에게 판매 · I: 인벤토리"


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def price_series(n=140, seed=4):
    """오르다가(고점에서 '매수!') 곧바로 폭락하는 가짜 주가."""
    rng = random.Random(seed)
    peak = int(n * CRASH_AT)
    p, out = 100.0, []
    for i in range(n):
        if i <= peak:
            p *= 1.0 + 0.012 + rng.uniform(-0.03, 0.035)
        elif i <= peak + 14:
            p *= 0.72 + rng.uniform(-0.05, 0.05)
        else:
            p *= 1.0 + rng.uniform(-0.04, 0.03)
        out.append(p)
    return np.array(out), peak


class Intro:
    def __init__(self, game, loans):
        self.g, self.loans = game, loans
        self.phase, self.t = "chart", 0.0
        self.prices, self.peak = price_series()
        self.story_t = 0.0
        self.choice = None
        self.hide_actors = True
        g = game                                         # the camera ends where the game camera starts
        self.cam_end = (g.cam.yaw, g.cam.pitch, g.cam.dist)
        self.van = next((i for i in g.scene.props if "van" in i.name and i.pos[0] > 300), None)
        self.van_home = self.van.pos.copy() if self.van is not None else None
        fa = (g.areas or {}).get("farm")
        c = fa["center"] if fa else (g.player.pos[0], g.player.pos[2])
        self.sky_target = np.array([c[0], 0.0, c[1]], float)
        self.place_camera(0.0)

    # -- input ---------------------------------------------------------------
    def skip(self):
        if self.phase in ("chart", "story"):
            self.phase, self.t = "choose", 0.0
        elif self.phase == "arrive":
            self.finish()

    def on_key(self, key):
        import pygame
        pick = {pygame.K_1: 0, pygame.K_2: 1, pygame.K_3: 2, pygame.K_a: 0, pygame.K_b: 1, pygame.K_c: 2}
        if self.phase == "choose" and key in pick:
            k = self.loans["order"][pick[key]]
            self.choice = k
            self.g.economy.take_loan(self.loans["loans"][k])
            self.g.sound.play("select")
            self.phase, self.t = "arrive", 0.0
        elif self.phase in ("chart", "story") and key in (pygame.K_SPACE, pygame.K_RETURN):
            if self.phase == "chart":
                self.phase, self.t = "story", 0.0
            else:
                self.story_t += 99.0                        # 이번 줄을 바로 다 보이게

    # -- time ----------------------------------------------------------------
    def update(self, dt):
        self.t += dt
        if self.phase == "chart" and self.t >= CHART_TIME + CHART_HOLD:
            self.phase, self.t = "story", 0.0
        elif self.phase == "story":
            self.story_t += dt
            if self.story_t >= self.story_length() + 1.2:
                self.phase, self.t = "choose", 0.0
        elif self.phase == "arrive":
            self.place_camera(smooth((self.t - 0.3) / (ARRIVE_TIME - 1.0)))
            if self.van is not None:
                s = smooth((self.t - BUS_IN[0]) / (BUS_IN[1] - BUS_IN[0]))
                self.van.pos[:] = self.van_home + np.array([BUS_FROM * (1 - s), 0.0, 0.0])
            self.hide_actors = self.t < BUS_IN[1]
            if self.t >= ARRIVE_TIME:
                self.finish()

    def story_length(self):
        return sum(len(s) / TYPE_SPEED + LINE_PAUSE for s in STORY)

    def place_camera(self, s):
        """s = 0: high above the farm, 1: the normal view behind the player at the bus stop."""
        c, g = self.g.cam, self.g
        yaw0, pitch0, dist0 = -0.7, 1.22, 125.0
        yaw1, pitch1, dist1 = self.cam_end
        c.yaw = yaw0 + (yaw1 - yaw0) * s
        c.pitch = pitch0 + (pitch1 - pitch0) * s
        c.dist = dist0 + (dist1 - dist0) * s
        end = g.player.pos + np.array([0.0, 1.4, 0.0])
        c.target = self.sky_target + (end - self.sky_target) * s

    def finish(self):
        if self.van is not None:
            self.van.pos[:] = self.van_home
        self.place_camera(1.0)
        self.hide_actors = False
        self.g.intro = None
        self.g.say(TIP, 6.0)

    # -- drawing -------------------------------------------------------------
    def draw(self, h, W, H):
        if self.phase == "chart":
            self.draw_chart(h, W, H)
        elif self.phase == "story":
            self.draw_story(h, W, H)
        elif self.phase == "choose":
            self.draw_choose(h, W, H)
        elif self.phase == "arrive":
            if self.t < 2.6:
                a = min(1.0, (2.6 - self.t) / 0.6)
                h.text("그렇게, 시골로 가는 버스에 올랐다.", W / 2, H - 120, 26, (1, 1, 1, a), center=True)
            if self.t < FADE:
                h.rect(0, 0, W, H, (0, 0, 0, 1 - self.t / FADE))
            h.text("Esc: 건너뛰기", W - 140, H - 34, 16, (1, 1, 1, 0.6))

    def draw_chart(self, h, W, H):
        h.rect(0, 0, W, H, (0.04, 0.05, 0.08, 1))
        x0, y0, cw, ch = 200, 150, W - 400, 380
        h.rect(x0, y0, cw, ch, (1, 1, 1, 0.04))
        for k in range(1, 4):
            h.rect(x0, y0 + ch * k / 4, cw, 1, (1, 1, 1, 0.08))
        h.text("그래픽스 (GRPX)", x0, y0 - 46, 28)
        p, n = self.prices, len(self.prices)
        prog = min(1.0, self.t / CHART_TIME)
        shown = max(2, int(n * prog))
        lo, hi = 0.0, p.max() * 1.08
        crashed = shown > self.peak + 2
        for i in range(1, shown):                       # line from dots
            xa, xb = x0 + cw * (i - 1) / (n - 1), x0 + cw * i / (n - 1)
            ya = y0 + ch * (1 - (p[i - 1] - lo) / (hi - lo))
            yb = y0 + ch * (1 - (p[i] - lo) / (hi - lo))
            col = (0.95, 0.3, 0.3, 1) if p[i] >= p[i - 1] else (0.3, 0.55, 1.0, 1)   # 한국식: 오르면 빨강
            steps = max(1, int(abs(yb - ya) / 3) + 1)
            for k in range(steps + 1):
                f = k / steps
                h.rect(xa + (xb - xa) * f - 1.5, ya + (yb - ya) * f - 1.5, 3, 3, col)
        last = p[shown - 1]
        h.text(f"{last * 1000:,.0f}원", x0 + cw + 12, y0 + ch * (1 - (last - lo) / (hi - lo)) - 10, 18)
        if shown > self.peak:                           # 고점에 '매수!' 표시
            px = x0 + cw * self.peak / (n - 1)
            py = y0 + ch * (1 - (p[self.peak] - lo) / (hi - lo))
            h.rect(px - 1, py, 2, 40, (1, 0.9, 0.3, 1))
            h.text("전 재산 매수!", px, py - 34, 20, (1, 0.9, 0.3, 1), center=True)
        if crashed:
            k = min(1.0, (self.t - CHART_TIME * (self.peak + 2) / n) / 0.8)
            flash = 0.25 * abs(math.sin(self.t * 9.0)) * (1 - min(1.0, self.t / (CHART_TIME + CHART_HOLD)))
            h.rect(0, 0, W, H, (0.8, 0.0, 0.0, flash))
            drop = (1 - last / p[self.peak]) * 100
            h.text(f"-{drop:.1f}%", W / 2, y0 + ch + 30, 44, (0.4, 0.65, 1.0, k), center=True)
            h.text("잔고 0원", W / 2, y0 + ch + 88, 24, (1, 1, 1, k), center=True)
        h.text("Esc: 건너뛰기", W - 140, H - 34, 16, (1, 1, 1, 0.6))

    def draw_story(self, h, W, H):
        h.rect(0, 0, W, H, (0.03, 0.03, 0.04, 1))
        t, y = self.story_t, H / 2 - 70
        for line in STORY:
            n = int(max(0.0, t) * TYPE_SPEED)
            h.text(line[:n], W / 2, y, 26, center=True)
            t -= len(line) / TYPE_SPEED + LINE_PAUSE
            y += 52
        h.text("Space: 넘기기   Esc: 건너뛰기", W - 260, H - 34, 16, (1, 1, 1, 0.6))

    def draw_choose(self, h, W, H):
        h.rect(0, 0, W, H, (0.05, 0.06, 0.05, 1))
        h.text("정착금을 어디서 빌릴까?", W / 2, 90, 32, center=True)
        h.text("(난이도: 갚지 않은 빚에 달마다 이자가 붙어요)", W / 2, 140, 18, (1, 1, 1, 0.7), center=True)
        cw, chh, gap = 340, 260, 30
        x = (W - (3 * cw + 2 * gap)) / 2
        for i, k in enumerate(self.loans["order"]):
            L = self.loans["loans"][k]
            cx, cy = x + i * (cw + gap), 200
            hot = (0.55, 0.9, 0.45, 1), (1.0, 0.8, 0.25, 1), (1.0, 0.4, 0.35, 1)
            h.rect(cx, cy, cw, chh, (1, 1, 1, 0.06))
            h.frame(cx, cy, cw, chh, 3, hot[i])
            h.text(f"{k}  ({i + 1})", cx + 18, cy + 14, 26, hot[i])
            h.text(L["level"], cx + cw - 18 - h.text_size(L["level"], 20)[0], cy + 18, 20, hot[i])
            h.text(L["name"], cx + 18, cy + 64, 21)
            h.text(f"정착금 {L['amount']:,}원", cx + 18, cy + 108, 18, (1, 1, 1, 0.85))
            h.text(f"월 이자 {L['rate'] * 100:g}%", cx + 18, cy + 136, 18, (1, 1, 1, 0.85))
            for j, part in enumerate(s for s in L["desc"].split(". ") if s):
                h.text(part if part.endswith(".") else part + ".", cx + 18, cy + 184 + j * 26, 15, (1, 1, 1, 0.6))
        h.text("A / B / C 또는 1 / 2 / 3 으로 고르기", W / 2, H - 80, 20, (1, 1, 1, 0.8), center=True)
