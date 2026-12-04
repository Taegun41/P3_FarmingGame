"""호수 (P3): 코드로 만든 둥근 호수 메시 + 물 셰이더(renderer.py WATER_VS/FS) + 물가 소품.

모양: 사각형 rect 안에 들어가는 둥근 호수. 가장자리 반지름 r(θ) = 기본 반지름 x (1 + 사인 몇 개의 합)으로
      울퉁불퉁하게(잡음 대신 같은 씨앗이면 늘 같은 모양).
메시 세 개(그리기 호출 세 번):
  1. 바닥(LakeBed): 물 밑 진흙 원판. 물이 반투명이라 물가 쪽은 비쳐 보인다
  2. 물가(같은 모델의 둘째 primitive): 물 가장자리 안쪽 0.6 m부터 바깥 1.5 m까지 모래·자갈 띠
  3. 물(WaterModel): 고리 x 각도 격자. 재질 "water"는 일반 셰이더 대신 물 셰이더로 마지막에 그린다.
     uv.x = 가운데 0 -> 가장자리 1 (셰이더가 물가에서 물결을 줄이고 색을 밝게, 거품을 그린다)
충돌: 가장자리를 따라 원 여러 개 + 가운데 원 하나 (사각형 상자 대신 물가 모양대로 막힌다).
"""
import math

import numpy as np

import gltf
from rendering.paddy import noise_texture
from scene import Instance, PlaneModel

WATER_Y = 0.12      # m, 물 면 (물결은 +-0.05)
BED_Y = 0.0         # m, 물 밑 바닥 (땅 -0.02보다 조금 위)
SHORE_Y = 0.015     # m, 물가 모래 띠
SHORE_IN, SHORE_OUT = 0.6, 1.5   # 물가 띠: 가장자리 안쪽, 바깥쪽 폭 (m)
RINGS, SEGS = 10, 72


def lake_shape(rect, seed=5):
    """(가운데 (x, z), 각도 배열, 각도마다 반지름 배열). rect 안에 물가 띠까지 들어가게."""
    x0, z0, x1, z1 = rect
    cx, cz = (x0 + x1) / 2, (z0 + z1) / 2
    hx, hz = (x1 - x0) / 2 - SHORE_OUT - 0.3, (z1 - z0) / 2 - SHORE_OUT - 0.3
    rng = np.random.default_rng(seed)
    a = np.linspace(0, 2 * math.pi, SEGS, endpoint=False)
    wob = 1 + sum(rng.uniform(0.03, 0.07) * np.sin(k * a + rng.uniform(0, 6.28)) for k in (2, 3, 5))
    base = 1 / np.sqrt((np.cos(a) / hx) ** 2 + (np.sin(a) / hz) ** 2)     # rect에 맞춘 타원
    return (cx, cz), a, base * 0.88 * wob


class _Mesh:
    def __init__(self):
        self.p, self.uv, self.i = [], [], []

    def ring_grid(self, center, ang, r_in, r_out, y, n, uv_r=None):
        """각도 x 반지름 격자. r_in, r_out: 각도마다 반지름 배열(또는 0). uv: (반지름 비율, 0) 또는 위에서 본 좌표."""
        cx, cz = center
        k0 = len(self.p)
        for t in np.linspace(0, 1, n + 1):
            r = r_in + (r_out - r_in) * t
            for a, rr, re in zip(ang, np.broadcast_to(r, ang.shape), np.broadcast_to(r_out, ang.shape)):
                x, z = cx + math.cos(a) * rr, cz + math.sin(a) * rr
                self.p.append((x, y, z))
                self.uv.append((rr / re if uv_r else x / 6.0, 0.0 if uv_r else z / 6.0))
        m = len(ang)
        for s in range(n):
            for j in range(m):
                a0, a1 = k0 + s * m + j, k0 + s * m + (j + 1) % m
                b0, b1 = a0 + m, a1 + m
                self.i += [a0, b1, b0, a0, a1, b1]          # 위에서 볼 때 반시계(앞면이 +y)

    def primitive(self, material):
        pr = gltf.Primitive()
        pr.position = np.array(self.p, np.float32)
        pr.normal = np.tile(np.float32([0, 1, 0]), (len(self.p), 1))
        pr.uv = np.array(self.uv, np.float32)
        pr.indices = np.array(self.i, np.uint32)
        pr.material = material
        return pr


class LakeBedModel(PlaneModel):
    """물 밑 바닥(진흙) + 물가 모래 띠. 일반 셰이더로 그린다."""

    def __init__(self, center, ang, r):
        super().__init__(1.0, (1, 1, 1))
        bed, shore = _Mesh(), _Mesh()
        bed.ring_grid(center, ang, 0.0, r, BED_Y, 3)
        shore.ring_grid(center, ang, r - SHORE_IN, r + SHORE_OUT, SHORE_Y, 2)
        self.name = "lake-bed"
        self.materials = [
            {"name": "lake-mud", "color": np.ones(4, np.float32), "cutoff": 0.0, "double": False,
             "image": ("rgba", "lake-mud", noise_texture((70, 62, 48), (56, 50, 40), (88, 78, 60), 11))},
            {"name": "lake-sand", "color": np.ones(4, np.float32), "cutoff": 0.0, "double": False,
             "image": ("rgba", "lake-sand", noise_texture((196, 176, 132), (168, 150, 112), (214, 198, 158), 12))}]
        self.meshes = [[bed.primitive(0), shore.primitive(1)]]
        allp = np.vstack([p.position for p in self.meshes[0]])
        self.bounds = (allp.min(0), allp.max(0))


class WaterModel(PlaneModel):
    """물 면: 고리 RINGS x 각도 SEGS 격자(셰이더가 꼭짓점을 물결로 움직이므로 잘게). 재질 "water"."""

    def __init__(self, center, ang, r):
        super().__init__(1.0, (1, 1, 1))
        m = _Mesh()
        m.ring_grid(center, ang, 0.0, r, WATER_Y, RINGS, uv_r=True)
        self.name = "lake"
        self.materials = [{"name": "water", "color": np.array([0.05, 0.22, 0.32, 1.0], np.float32),   # 셰이더가 없을 때 색
                           "image": None, "cutoff": 0.0,
                           "double": False, "water": True}]
        self.meshes = [[m.primitive(0)]]
        p = self.meshes[0][0].position
        self.bounds = (p.min(0) - (0, 0.1, 0), p.max(0) + (0, 0.1, 0))


def lake_props(scene, center, ang, r, seed=9):
    """물가 소품(갈대 풀, 바위, 돌, 그루터기)과 물 위 연잎. 정적 배칭으로 합칠 인스턴스 목록."""
    rng = np.random.default_rng(seed)
    cx, cz = center
    out = []

    def put(rel, x, z, s, y=0.0):
        out.append(scene.make({"model": rel, "pos": [x, y, z], "rotY": float(rng.uniform(0, 360)), "scale": s}))

    n = len(ang)
    for k in rng.choice(n, 9, replace=False):                       # 물가: 풀, 바위
        a, rr = ang[k], r[k] + rng.uniform(0.3, 1.2)
        x, z = cx + math.cos(a) * rr, cz + math.sin(a) * rr
        rel = rng.choice(["nature-kit/grass_large.glb", "nature-kit/grass_large.glb", "nature-kit/rock_smallA.glb",
                          "nature-kit/stone_smallFlatA.glb", "nature-kit/rock_smallFlatB.glb"])
        put(str(rel), x, z, float(rng.uniform(0.9, 1.3)))
    k = int(rng.integers(n))                                         # 그루터기 하나
    put("nature-kit/stump_old.glb", cx + math.cos(ang[k]) * (r[k] + 1.0), cz + math.sin(ang[k]) * (r[k] + 1.0), 1.0)
    for _ in range(6):                                               # 물 위 연잎
        a = rng.uniform(0, 2 * math.pi)
        j = int(round(a / (2 * math.pi) * n)) % n
        rr = r[j] * rng.uniform(0.45, 0.8)
        put(str(rng.choice(["nature-kit/lily_large.glb", "nature-kit/lily_small.glb"])),
            cx + math.cos(a) * rr, cz + math.sin(a) * rr, float(rng.uniform(1.0, 1.4)), WATER_Y + 0.07)
    return out


def make_lake(rect, scene=None):
    """rect = [x0, z0, x1, z1] -> (그릴 인스턴스들, 충돌들, 물가 소품 인스턴스들)."""
    center, ang, r = lake_shape(rect)
    insts = [Instance(LakeBedModel(center, ang, r)), Instance(WaterModel(center, ang, r))]
    cx, cz = center
    cols = [("circle", np.array([cx, cz], float), float(r.min()) - 1.5, 1.0)]
    for k in range(0, len(ang), 3):                                  # 가장자리를 따라 원 (반지름 1.6 m)
        rr = r[k] - 1.0
        cols.append(("circle", np.array([cx + math.cos(ang[k]) * rr, cz + math.sin(ang[k]) * rr]), 1.6, 1.0))
    props = lake_props(scene, center, ang, r) if scene is not None else []
    return insts, cols, props
