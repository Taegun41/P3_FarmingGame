"""낮과 밤의 빛 (P3): 시각에 따라 렌더러의 해 방향, 햇빛 색, 하늘·땅 주변광, 안개(=배경)색을 바꾼다.

셰이더는 그대로 두고 렌더러가 매 프레임 읽는 값만 바꾼다. 해의 위치는 logic/daycycle.py.
밤에는 해 대신 약한 푸른 달빛 하나(서쪽 높은 곳)를 남겨 화면이 완전히 깜깜하지 않게 한다.
P3: 해가 진 뒤(18시)와 뜨기 전 두 시간은 박명(twilight): 하늘·주변광이 노을빛에서 밤으로 천천히 바뀐다.
renderer.night(0 낮 ~ 1 밤)와 renderer.cloud(구름 양)는 하늘 셰이더(renderer.py SKY_FS)가 쓴다.
"""
import numpy as np

from logic.daycycle import elevation, sun_position

WARM = np.array([1.0, 0.55, 0.32])                 # 해 뜰 녘·질 녘 햇빛
MOON_DIR = np.array([0.35, -1.0, 0.25])            # 빛이 향하는 방향
MOON_COLOR = np.array([0.22, 0.28, 0.45]) * 0.75   # P3: 밤에도 놀 수 있게 조금 밝게(전 0.55)
NIGHT_SKY = np.array([0.08, 0.10, 0.22])
NIGHT_GROUND = np.array([0.06, 0.06, 0.09])
TWILIGHT = 2.0                                      # 시간: 해가 진 뒤 밤이 될 때까지
NIGHT_FOG = np.array([0.05, 0.07, 0.15])
DUSK_FOG = np.array([0.95, 0.62, 0.45])
RAIN_FOG = np.array([0.42, 0.45, 0.50])           # 폭우: 회색 하늘, 햇빛은 약하게


class Sky:
    def __init__(self, renderer):
        r = self.renderer = renderer
        self.base = (r.sun_dir.copy(), r.sun_color.copy(), r.sky.copy(), r.ground_ambient.copy(),
                     np.array(r.fog, float).copy())

    def apply(self, hour, rain=0.0):
        r = self.renderer
        _, sun_c, sky, ground, fog = self.base
        e = elevation(hour)
        light = min(1.0, e * 3.0)                              # 해가 조금만 떠도 밝아진다
        h = hour % 24.0                                        # 박명: 해가 진 뒤 / 뜨기 전 TWILIGHT 시간
        if h >= 18.0:
            dusk = max(0.0, 1.0 - (h - 18.0) / TWILIGHT)
        elif h <= 6.0:
            dusk = max(0.0, 1.0 - (6.0 - h) / TWILIGHT)
        else:
            dusk = 0.0
        amb = max(light, 0.45 * dusk)                          # 하늘·주변광은 해가 진 뒤에도 천천히 어두워진다
        warm = 1.0 - min(1.0, e * 2.2)                         # 지평선 근처일수록 주황
        pos = sun_position(hour)
        if pos is not None and light > 0.02:
            r.sun_dir = -np.array(pos)
            r.sun_color = sun_c * light * (WARM * warm + (1 - warm)) + MOON_COLOR * (1 - light)
        else:
            r.sun_dir = MOON_DIR / np.linalg.norm(MOON_DIR)
            r.sun_color = MOON_COLOR.copy()
        r.sky = NIGHT_SKY + (sky - NIGHT_SKY) * amb
        r.ground_ambient = NIGHT_GROUND + (ground - NIGHT_GROUND) * amb
        warm = max(warm, dusk) if light < 0.5 else warm        # 박명의 하늘은 노을빛
        day_fog = fog + (DUSK_FOG - fog) * warm * 0.6
        r.fog = NIGHT_FOG + (day_fog - NIGHT_FOG) * amb
        r.night = 1.0 - amb                                    # 하늘 셰이더: 별, 하늘 꼭대기 색
        r.sun_up = pos is not None and light > 0.02            # 하늘 셰이더: 해를 그릴지(아니면 달)
        r.cloud = 0.45
        if rain > 0:                                          # rain 0..1 (rendering/rain.py의 세기)
            r.sun_color = r.sun_color * (1 - 0.75 * rain)
            r.sky = r.sky * (1 - 0.4 * rain)
            r.fog = r.fog + (RAIN_FOG * max(light, 0.25) - r.fog) * rain
            r.cloud = 0.45 + 0.5 * rain                        # 비 오는 날은 구름이 하늘을 덮는다

    def reset(self):
        r = self.renderer
        d, c, s, g, f = self.base
        r.sun_dir, r.sun_color, r.sky, r.ground_ambient, r.fog = d.copy(), c.copy(), s.copy(), g.copy(), f.copy()
        r.night, r.cloud, r.sun_up = 0.0, 0.45, True
