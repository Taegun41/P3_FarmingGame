"""낚시 (P3): 물고기 고르기와 낚시 미니게임(스타듀밸리식 막대). 이 모듈은 OpenGL과 pygame을 모른다.

미니게임: 세로 막대(0 아래 ~ 1 위) 안에서 물고기가 제멋대로 오르내리고, 플레이어는 초록 영역을 움직인다.
  - 버튼(Space/클릭)을 누르고 있으면 영역이 위로 가속, 떼면 중력으로 떨어진다(바닥과 천장에서 튕김이 약하게).
  - 물고기가 영역 안에 있으면 게이지가 차고, 밖에 있으면 줄어든다. 1이면 성공, 0이면 놓침.
  - 물고기마다 움직임 빠르기(speed)와 방향을 바꾸는 잦기(dart)가 다르다(data/items.json "fish").
"""
import random

ZONE = 0.34          # 초록 영역 높이 (막대 대비): 넉넉하게
LIFT, GRAVITY = 4.4, 3.2     # 누르고 있을 때 위로, 뗐을 때 아래로 가속 (막대/초^2): 빠르게 반응
FILL, DRAIN = 0.24, 0.12     # 게이지가 차는/주는 빠르기 (1/초): 놓쳐도 천천히 줄어듦


def pick_fish(items, rng, hour=12.0):
    """items.json의 "fish" 정보가 있는 물건 중 하나를 확률(chance)대로 고른다. night 물고기는 18시~6시에만."""
    night = hour >= 18 or hour < 6
    pool = [(k, v["fish"]) for k, v in items.items() if "fish" in v and (night or not v["fish"].get("night"))]
    u = rng.random() * sum(f["chance"] for _, f in pool)
    for k, f in pool:
        if u < f["chance"]:
            return k, f
        u -= f["chance"]
    return pool[-1]


class ReelGame:
    def __init__(self, fish, seed=None):
        self.rng = random.Random(seed)
        self.speed = fish.get("speed", 0.5)       # 물고기가 목표로 가는 빠르기
        self.dart = fish.get("dart", 0.8)         # 목표를 바꾸는 평균 간격(초)
        self.fish_y, self.goal, self.next = 0.5, 0.5, 0.0
        self.zone_y, self.vel = 0.3, 0.0          # 영역 아래 끝, 속도
        self.progress = 0.3
        self.done = None                          # None, "catch", "escape"

    def inside(self):
        return self.zone_y <= self.fish_y <= self.zone_y + ZONE

    def update(self, dt, pressed):
        if self.done:
            return
        self.next -= dt                           # 물고기: 가끔 새 목표로 휙
        if self.next <= 0:
            self.goal = self.rng.uniform(0.05, 0.95)
            self.next = self.rng.uniform(0.4, 1.6) * self.dart
        self.fish_y += (self.goal - self.fish_y) * min(1.0, self.speed * 4.0 * dt)
        self.vel += (LIFT if pressed else -GRAVITY) * dt
        self.zone_y += self.vel * dt
        if self.zone_y < 0:
            self.zone_y, self.vel = 0.0, -self.vel * 0.3
        if self.zone_y > 1 - ZONE:
            self.zone_y, self.vel = 1 - ZONE, -self.vel * 0.3
        self.progress += (FILL if self.inside() else -DRAIN) * dt
        if self.progress >= 1:
            self.progress, self.done = 1.0, "catch"
        elif self.progress <= 0:
            self.progress, self.done = 0.0, "escape"
