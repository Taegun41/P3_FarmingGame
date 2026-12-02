"""폭우 연출 (P3): 빗줄기 파티클.

논 위 상자(가로세로 2*HALF, 높이 TOP) 안에 빗방울 N개를 두고, 매 프레임 같은 속도로 떨어뜨려
바닥에 닿으면 꼭대기로 되돌린다(재활용 파티클). 빗방울 하나 = 바람에 기운 짧은 선분.
그리기는 렌더러의 선 그리기(draw_shapes, GL_LINES, 깊이 검사 켬)를 그대로 쓴다.
비의 세기(intensity)는 시작과 끝에서 서서히 변하고, 하늘 어둡기(rendering/sky.py)도 같은 값을 쓴다.
"""
import numpy as np
from OpenGL.GL import GL_LINES

N = 1800
HALF, TOP = 34.0, 26.0
SPEED = 26.0                       # m/s (타임랩스 속도와 상관없이 실제 비처럼)
LENGTH = 1.1                       # m, 빗줄기 길이
WIND = np.array([0.18, 0.0, 0.08])
COLOR = (0.70, 0.76, 0.85)


class Rain:
    def __init__(self, seed=3):
        self.rng = np.random.default_rng(seed)
        self.drops = None
        self.center = np.zeros(3)
        self.t0, self.days = None, 0.0

    def start(self, center, day, days=2.2):
        self.center = np.array([center[0], 0.0, center[2]], float)
        r = self.rng
        self.drops = np.c_[r.uniform(-HALF, HALF, N), r.uniform(0, TOP, N), r.uniform(-HALF, HALF, N)]
        self.t0, self.days = day, days

    def stop(self):
        self.t0, self.drops = None, None

    def intensity(self, day):
        """0(맑음) .. 1(폭우): 0.35일 동안 거세지고, 끝나기 0.5일 전부터 그친다."""
        if self.t0 is None:
            return 0.0
        t = day - self.t0
        if t < 0 or t > self.days:
            return 0.0
        return min(1.0, t / 0.35, (self.days - t) / 0.5)

    def update(self, dt):
        if self.drops is None:
            return
        d = self.drops
        d[:, 1] -= SPEED * dt
        d[:, [0, 2]] += WIND[[0, 2]] * SPEED * dt
        low = d[:, 1] < 0
        d[low, 1] += TOP                                  # 바닥에 닿으면 꼭대기로
        d[:, 0] = (d[:, 0] + HALF) % (2 * HALF) - HALF   # 바람에 밀려 나간 것은 반대편으로
        d[:, 2] = (d[:, 2] + HALF) % (2 * HALF) - HALF

    def draw(self, renderer, view, proj, day):
        k = self.intensity(day)
        if self.drops is None or k <= 0:
            return
        n = int(N * k)
        top = self.drops[:n] + self.center
        tail = top - (np.array([0, 1.0, 0]) + WIND) * LENGTH
        segs = np.empty((2 * n, 3), np.float32)
        segs[0::2], segs[1::2] = top, tail
        renderer.draw_shapes(segs, GL_LINES, view, proj, COLOR, depth=True)
