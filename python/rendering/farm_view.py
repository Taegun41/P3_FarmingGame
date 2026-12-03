"""농장의 모습: logic.farm의 칸 상태를 Kenney 모델로 바꿔 그리고, 울타리를 세운다 (P3).

- 야생 칸 하나에 모델 하나(덤불, 바위, 나무 중 하나)만 둬서 물체 수를 줄인다.
- 칸 상태가 바뀔 때만 그 칸의 인스턴스를 다시 만든다.
- 모델 크기는 칸 크기에 맞춰 자동으로 배율을 정한다(키트마다 원래 크기가 달라서).
- 나무는 기둥 충돌(원)을 만든다. 울타리는 Kenney fence_simple을 둘레에 이어 붙인다.
"""
import copy
import math
import random

import numpy as np

from physics import make_collider
from rendering.paddy import PaddyModel
from rendering.plant_mesh import build_crop_model
from scene import Instance, load_model

DIRT_LIFT = 0.06   # m, 흙 이랑 윗면을 바닥보다 띄워 z-fighting 방지 (W10)
# 야생 칸과 숲 띠 모델: Quaternius Stylized Nature MegaKit (CC0)
Q = "quaternius-nature/"
GRASS = [Q + n + ".gltf" for n in ("Bush_Common", "Bush_Common_Flowers", "Plant_1_Big", "Plant_7_Big", "Fern_1")]
SMALL = [Q + n + ".gltf" for n in ("Grass_Common_Tall", "Grass_Wispy_Tall", "Flower_3_Group", "Flower_4_Group",
                                   "Clover_1", "Grass_Common_Short")]
ROCKS = [Q + n + ".gltf" for n in ("Rock_Medium_1", "Rock_Medium_2", "Rock_Medium_3")]
PEBBLES = [Q + n + ".gltf" for n in ("Pebble_Round_1", "Pebble_Round_3", "Pebble_Square_2", "Pebble_Square_4")]
TREES = [Q + n + ".gltf" for n in ("CommonTree_1", "CommonTree_2", "CommonTree_3", "CommonTree_4", "CommonTree_5",
                                   "Pine_1", "Pine_2", "Pine_3", "Pine_4", "Pine_5")]
TREE_RADIUS = 0.4  # m, 줄기 충돌


def fit(scene, rel, width):
    """모델의 가로 폭이 width m가 되는 배율 (키트 배율에 곱해짐)."""
    lo, hi = load_model(rel).bounds
    w = max(hi[0] - lo[0], hi[2] - lo[2]) * scene.kit_scale.get(rel.split("/")[0], 1.0)
    return width / w if w > 1e-6 else 1.0


class FarmView:
    def __init__(self, farm, scene, renderer):
        self.farm, self.scene, self.renderer = farm, scene, renderer
        self.by_tile = {}
        self.crop_inst = {}          # (i, j) -> 벼 메시 Instance (타임랩스가 크기를 키움)
        self.paddy = {}              # P3: 논 모습 -> 모델 (tilled, watered, ripe)
        self.colliders = []          # 나무 줄기, 바위 (처음 한 번 main.py가 scene.colliders에 더함)
        self.tile_col = {}           # (i, j) -> 그 칸의 충돌체 (바위를 깨면 빼야 해서 칸마다 기억)
        self.live = False            # 처음 이후로는 scene.colliders를 바로 고친다
        for t in farm.tiles:
            self.refresh(t)
        self.live = True

    def _set_collider(self, tile, col):
        """칸의 충돌체를 바꾼다(None이면 뺀다). 충돌체에는 numpy 배열이 있어 == 대신 같은 객체인지로 찾는다."""
        key = (tile.i, tile.j)
        old = self.tile_col.pop(key, None)
        if old is not None:
            for lst in (self.colliders, self.scene.colliders):
                for k, c in enumerate(lst):
                    if c is old:
                        del lst[k]
                        break
        if col is not None:
            self.tile_col[key] = col
            self.colliders.append(col)
            if self.live:
                self.scene.colliders.append(col)

    def instances(self):
        return [inst for insts in self.by_tile.values() for inst in insts]

    def _put(self, out, rel, x, z, width, rot=0.0, y=0.0):
        inst = self.scene.make({"model": rel, "pos": [x, y, z], "rotY": rot, "scale": fit(self.scene, rel, width)})
        self.renderer.upload(inst.model)
        out.append(inst)
        return inst

    def refresh(self, tile):
        rng = random.Random(tile.j * 1000 + tile.i)       # 칸마다 늘 같은 모양
        col = None                                         # 이 칸의 충돌체 (바위, 나무 줄기)
        cx, cz = tile.center
        s = self.farm.size
        jx, jz = (rng.random() - 0.5) * s * 0.3, (rng.random() - 0.5) * s * 0.3
        out = []
        if tile.state == "wild_grass":                     # 큰 덤불 하나 + 가끔 작은 풀이나 꽃
            self._put(out, rng.choice(GRASS), cx + jx, cz + jz, s * rng.uniform(0.7, 0.95), rng.uniform(0, 360))
            if rng.random() < 0.7:
                self._put(out, rng.choice(SMALL), cx - jx * 2, cz - jz * 2 + s * 0.25, s * rng.uniform(0.25, 0.35),
                          rng.uniform(0, 360))
        elif tile.state == "wild_rock":                    # 바위 하나 + 자갈 하나
            shrink = 0.7 ** tile.progress                  # 한 번 친 바위는 작아져 진행이 보임
            rock = self._put(out, rng.choice(ROCKS), cx + jx, cz + jz, s * rng.uniform(0.55, 0.75) * shrink,
                             rng.uniform(0, 360))
            lo, hi = rock.aabb()                           # 바위도 막는다: 가로세로 중 짧은 쪽 반지름의 70%
            col = ("circle", np.array([rock.pos[0], rock.pos[2]]), 0.7 * min(hi[0] - lo[0], hi[2] - lo[2]) / 2,
                   float(hi[1] - lo[1]))
            self._put(out, rng.choice(PEBBLES), cx - jx * 2 + s * 0.3, cz - jz * 2, s * rng.uniform(0.12, 0.18),
                      rng.uniform(0, 360))
        elif tile.state == "wild_tree":
            inst = self._put(out, rng.choice(TREES), cx + jx * 0.5, cz + jz * 0.5, s * rng.uniform(0.75, 0.95),
                             rng.uniform(0, 360))
            col = ("circle", np.array([inst.pos[0], inst.pos[2]]), TREE_RADIUS, 4.0)
        elif tile.state in ("tilled", "planted", "ripe"):
            # P3: 코드로 만든 논 메시(rendering/paddy.py), 상태마다 하나를 모든 칸이 같이 씀. 칸을 꽉 채워 이웃과 이어짐
            # 모만 심은 논은 갈아 둔 논 모습 그대로, 물을 주면 골에 물이 찬 논(이랑 꼭대기만 섬처럼)
            kind = ("watered" if tile.watered else "tilled") if tile.state == "planted" else tile.state
            if kind not in self.paddy:
                self.paddy[kind] = PaddyModel(kind, s)
                self.renderer.upload(self.paddy[kind])
            out.append(Instance(self.paddy[kind], (cx, 0.0, cz)))
            if tile.crop is not None:                     # 벼: L-시스템 문자열 -> 3D 굴성 터틀 메시 (칸당 하나)
                inst = Instance(build_crop_model(tile.crop, s), (cx, DIRT_LIFT, cz))
                self.crop_inst[(tile.i, tile.j)] = inst
                self.renderer.upload(inst.model)
                out.append(inst)
        # cleared: 아무것도 없음 (잔디 바닥 그대로)
        self.by_tile[(tile.i, tile.j)] = out
        self._set_collider(tile, col)
        if tile.crop is None:
            self.crop_inst.pop((tile.i, tile.j), None)

    def set_growth(self, tile, k):
        """타임랩스: 이번 달 새 벼 메시를 k배(0.6 -> 1) 크기로. 메시를 다시 만들지 않는다."""
        inst = self.crop_inst.get((tile.i, tile.j))
        if inst is not None:
            inst.scale = k


FOREST = TREES                     # 숲 띠도 Quaternius 활엽수·소나무


def build_forest(scene, center, half, inner=5.0, outer=7.0, spacing=4.0, keep_out=(), seed=11):
    """구역 경계를 따라 빽빽한 숲 띠를 두른다: 경계 안쪽 inner m ~ 바깥 outer m.
    플레이어가 갈 수 있는 경계(구역 half)가 숲 띠 안쪽 가장자리와 맞도록 farm.json에서 맞춘다.
    keep_out: 나무를 두지 않을 사각형(버스길 출구, 호수). 충돌은 만들지 않는다(구역 경계가 막음)."""
    rng = random.Random(seed)
    cx, cz = center
    hx, hz = half
    x0, z0, x1, z1 = cx - hx, cz - hz, cx + hx, cz + hz
    insts = []
    gx = x0 - outer
    while gx <= x1 + outer:
        gz = z0 - outer
        while gz <= z1 + outer:
            px = gx + rng.uniform(-0.35, 0.35) * spacing
            pz = gz + rng.uniform(-0.35, 0.35) * spacing
            d = min(px - x0, x1 - px, pz - z0, z1 - pz)      # 경계 안쪽으로의 거리 (밖이면 음수)
            if -outer <= d <= inner and not any(r[0] <= px <= r[2] and r[1] <= pz <= r[3] for r in keep_out):
                rel = rng.choice(FOREST)
                insts.append(scene.make({"model": rel, "pos": [px, 0, pz], "rotY": rng.uniform(0, 360),
                                         "scale": fit(scene, rel, rng.uniform(4.0, 5.6))}))
            gz += spacing
        gx += spacing
    return insts


def build_fence(scene, rect, gate=None, rel="nature-kit/fence_planks.glb", gate_rel="nature-kit/fence_gate.glb"):
    """울타리 사각형 rect = [x0, z0, x1, z1]을 따라 판자 울타리를 세운다 (Kenney nature-kit).
    gate = [x_a, x_b]: 남쪽 변의 문 자리. 문틀(fence_gate에서 문짝을 뺀 것)을 그 폭에 맞춰 세운다.
    조각은 길이 방향으로만 늘여(stretch) 변 길이에 맞추므로 높이는 어디서나 같다.
    Kenney 울타리 모델은 칸 가장자리(z = -0.5)에 붙어 있어서, 울타리 선이 rect 위에 오도록 그만큼 되돌린다.
    -> (인스턴스들, 충돌들)"""
    x0, z0, x1, z1 = rect
    kit = scene.kit_scale.get(rel.split("/")[0], 1.0)
    lo, hi = load_model(rel).bounds
    length = (hi[0] - lo[0]) * kit                               # 조각 하나 길이 (3 m)
    zoff = (lo[2] + hi[2]) / 2 * kit                             # 모델 안에서 울타리 선의 z (약 -1.4 m)
    insts, cols = [], []

    def put(model_or_rel, c, fixed, along_x, width):
        rot = 0 if along_x else 90
        r = math.radians(rot)
        dx, dz = -math.sin(r) * zoff, -math.cos(r) * zoff     # 모델 z = zoff 를 울타리 선으로
        pos = [c + dx, 0, fixed + dz] if along_x else [fixed + dx, 0, c + dz]
        if isinstance(model_or_rel, str):
            inst = scene.make({"model": model_or_rel, "pos": pos, "rotY": rot})
        else:
            inst = Instance(model_or_rel, pos, rot, kit)
        inst.stretch = width / length
        insts.append(inst)
        return inst

    def run(a, b, fixed, along_x):
        if b - a < 0.5:
            return
        n = max(1, round((b - a) / length))
        step = (b - a) / n
        for k in range(n):
            inst = put(rel, a + step * (k + 0.5), fixed, along_x, step)
            col = make_collider(inst.name, *inst.aabb(), inst.pos)
            if col:
                cols.append(col)

    run(x0, x1, z0, True)                                     # 북
    if gate:                                                  # 남: 문 자리 양옆 + 문틀
        run(x0, gate[0], z1, True)
        run(gate[1], x1, z1, True)
        w = gate[1] - gate[0]
        mid = (gate[0] + gate[1]) / 2
        put(gate_frame(gate_rel), mid, z1, True, w)
        door = 0.3 * w                                        # 문짝 자리(모델 폭의 30%)는 지나갈 수 있게 비운다
        for a, b in ((gate[0], mid - door / 2), (mid + door / 2, gate[1])):
            cols.append(("box", np.array([a, z1 - 0.15]), np.array([b, z1 + 0.15]), 0.9))
    else:
        run(x0, x1, z1, True)
    run(z0, z1, x0, False)                                    # 서
    run(z0, z1, x1, False)                                    # 동
    return insts, cols


def gate_frame(rel):
    """fence_gate에서 문짝(노드 "gate")만 뺀 모델: 늘 열려 있는 문틀. 메시(GPU 버퍼)는 원본과 같이 쓴다."""
    src = load_model(rel)
    m = copy.copy(src)
    m.nodes = [dict(n) for n in src.nodes]
    for n in m.nodes:
        if n["name"] == "gate":
            n["mesh"] = None
    m.name = "fence_gate_frame"
    return m
