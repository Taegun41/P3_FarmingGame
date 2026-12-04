"""농장의 모습: logic.farm의 칸 상태를 Kenney 모델로 바꿔 그리고, 울타리를 세운다 (P3).

- 야생 칸 하나에 모델 하나(덤불, 바위, 나무 중 하나)만 둬서 물체 수를 줄인다.
- 칸 상태가 바뀔 때만 그 칸의 인스턴스를 다시 만든다.
- P3 최적화 (W10 균일 격자 + 절두체 컬링): 칸을 CHUNK x CHUNK 덩어리로 묶어, 덩어리마다 같은 재질끼리
  메시 하나로 합친다(정적 배칭). 그리기 호출이 물체 수가 아니라 (덩어리 x 재질) 수가 되고, 시야 절두체
  컬링도 덩어리 상자 하나로 그 안의 물체를 한꺼번에 판정한다. 칸이 바뀌면 그 덩어리만 다시 합친다.
  작은 풀·꽃·자갈은 따로 합쳐 그림자 패스에서 뺀다(no_shadow). 벼는 달마다 크기가 바뀌어 따로 그린다.
- 모델 크기는 칸 크기에 맞춰 자동으로 배율을 정한다(키트마다 원래 크기가 달라서).
- 나무는 기둥 충돌(원)을 만든다. 울타리는 Kenney fence_simple을 둘레에 이어 붙인다.
"""
import copy
import math
import random

import numpy as np

from physics import make_collider
from rendering.batch import build_batches
from rendering.paddy import PaddyModel, StakeModel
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
CHUNK = 4          # P3: 정적 배칭 덩어리 = 4 x 4칸
NO_SHADOW = set(SMALL) | set(PEBBLES)   # P3: 그림자가 거의 안 보이는 작은 것들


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
        self.paddy = {}              # P3: 논 모습 -> 모델 (tilled, dry, parched, watered, flooded, ripe)
        self.colliders = []          # 나무 줄기, 바위 (처음 한 번 main.py가 scene.colliders에 더함)
        self.tile_col = {}           # (i, j) -> 그 칸의 충돌체 (바위를 깨면 빼야 해서 칸마다 기억)
        self.live = False            # 처음 이후로는 scene.colliders를 바로 고친다
        self.batching = True         # P3 (F10): 덩어리 배칭 켜기/끄기 (fps 비교, 문제 시 끄기)
        self.chunks = {}             # (ci, cj) -> 합친 Instance 목록
        self.dirty = set()           # 다시 합칠 덩어리
        self.version = 0             # 덩어리가 바뀔 때마다 1씩 (main.py의 정적 목록 캐시가 봄)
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
        if not self.batching:                              # 칸마다 따로 (예전 방식)
            return [inst for insts in self.by_tile.values() for inst in insts]
        if self.dirty:
            self._rebuild()
        crops = list(self.crop_inst.values())
        return [b for bs in self.chunks.values() for b in bs] + crops

    def _rebuild(self):
        """바뀐 덩어리만 다시 합친다: 옛 GPU 버퍼는 지우고, 작은 것(그림자 없음)과 나머지를 따로."""
        crops = {id(i) for i in self.crop_inst.values()}
        for key in self.dirty:
            for b in self.chunks.pop(key, []):
                self.renderer.free(b.model)
            ci, cj = key
            insts = [inst for i in range(ci * CHUNK, ci * CHUNK + CHUNK) for j in range(cj * CHUNK, cj * CHUNK + CHUNK)
                     for inst in self.by_tile.get((i, j), ()) if id(inst) not in crops]
            out = []
            for small in (False, True):
                part = [inst for inst in insts if getattr(inst, "no_shadow", False) == small]
                if part:
                    for b in build_batches(part, (0, 0), 1, f"farm_{ci}_{cj}{'_s' if small else ''}"):
                        b.no_shadow = small
                        self.renderer.upload(b.model)
                        out.append(b)
            self.chunks[key] = out
        self.dirty.clear()
        self.version += 1

    def _put(self, out, rel, x, z, width, rot=0.0, y=0.0):
        inst = self.scene.make({"model": rel, "pos": [x, y, z], "rotY": rot, "scale": fit(self.scene, rel, width)})
        inst.no_shadow = rel in NO_SHADOW                  # P3: 작은 풀·꽃·자갈은 그림자 패스에서 뺀다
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
            # 모 심은 논은 물 상태를 모습으로만 보여 준다(글자로 알려 주지 않음):
            # 부족 = 갈라진 마른 흙(두 달째면 더 허옇게), 정상 = 골에 물이 찬 논, 과다 = 이랑까지 잠긴 논
            if tile.state == "planted":
                kind = (("parched" if tile.dry_streak else "dry"), "watered", "flooded")[tile.moist]
            else:
                kind = tile.state
            if kind not in self.paddy:
                self.paddy[kind] = PaddyModel(kind, s)
                self.renderer.upload(self.paddy[kind])
            out.append(Instance(self.paddy[kind], (cx, 0.0, cz)))
            if getattr(tile, "staked", False):           # P3: 지지대 (폭우 대비)
                if "stakes" not in self.paddy:
                    self.paddy["stakes"] = StakeModel(s)
                    self.renderer.upload(self.paddy["stakes"])
                out.append(Instance(self.paddy["stakes"], (cx, 0.0, cz)))
            if tile.crop is not None:                     # 벼: L-시스템 문자열 -> 3D 굴성 터틀 메시 (칸당 하나)
                inst = Instance(build_crop_model(tile.crop, s), (cx, DIRT_LIFT, cz))
                self.crop_inst[(tile.i, tile.j)] = inst
                self.renderer.upload(inst.model)
                out.append(inst)
        # cleared: 아무것도 없음 (잔디 바닥 그대로)
        self.by_tile[(tile.i, tile.j)] = out
        self.dirty.add((tile.i // CHUNK, tile.j // CHUNK))  # P3: 이 칸이 든 덩어리를 다시 합친다
        self.version += 1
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


FENCE_REL, GATE_REL = "nature-kit/fence_planks.glb", "nature-kit/fence_gate.glb"
GATE_OPEN = 0.7          # 문 자리 폭 / 변 길이 (원래 모델은 0.3: 4 m 변에서 1.2 m라 좁았다 -> 2.8 m)
_gate_frame = None


def fence_piece(scene, p0, p1, kind):
    """울타리 한 조각 (Kenney nature-kit 판자 울타리, 또는 문틀)을 변 p0-p1 위에 세운다. -> (Instance, 충돌들)
    조각은 길이 방향으로만 늘여(stretch) 변 길이에 맞추므로 높이는 어디서나 같다.
    Kenney 울타리 모델은 칸 가장자리(z = -0.5)에 붙어 있어서, 울타리 선이 변 위에 오도록 그만큼 되돌린다.
    문(fence_gate)은 문짝을 뺀 문틀을 넓힌 것이라 늘 열려 있고, 가운데(폭의 GATE_OPEN)는 지나갈 수 있다."""
    global _gate_frame
    kit = scene.kit_scale.get(FENCE_REL.split("/")[0], 1.0)
    lo, hi = load_model(FENCE_REL).bounds
    length = (hi[0] - lo[0]) * kit                               # 원래 조각 길이 (3 m)
    zoff = (lo[2] + hi[2]) / 2 * kit                             # 모델 안에서 울타리 선의 z (약 -1.4 m)
    (x0, z0), (x1, z1) = p0, p1
    along_x = abs(z1 - z0) < 1e-6
    width = abs(x1 - x0) + abs(z1 - z0)
    mx, mz = (x0 + x1) / 2, (z0 + z1) / 2
    rot = 0 if along_x else 90
    r = math.radians(rot)
    pos = [mx - math.sin(r) * zoff, 0, mz - math.cos(r) * zoff]     # 모델 z = zoff 를 울타리 선으로
    if kind == "fence_gate":
        if _gate_frame is None:
            _gate_frame = gate_frame(GATE_REL)
        inst = Instance(_gate_frame, pos, rot, kit)
    else:
        inst = scene.make({"model": FENCE_REL, "pos": pos, "rotY": rot})
    inst.stretch = width / length
    if kind == "fence_gate":                                    # 문틀 양옆만 막는다
        door = GATE_OPEN * width
        cols = []
        for a, b in ((-width / 2, -door / 2), (door / 2, width / 2)):
            if along_x:
                cols.append(("box", np.array([mx + a, mz - 0.15]), np.array([mx + b, mz + 0.15]), 0.9))
            else:
                cols.append(("box", np.array([mx - 0.15, mz + a]), np.array([mx + 0.15, mz + b]), 0.9))
    else:
        col = make_collider(inst.name, *inst.aabb(), inst.pos)
        cols = [col] if col else []
    return inst, cols


def gate_frame(rel):
    """fence_gate에서 문짝(노드 "gate")을 빼고 문틀을 넓힌 모델: 늘 열려 있는 넓은 문.
    모델 좌표(폭 1, -0.5 ~ 0.5)에서 문 자리는 |x| < 0.15, 안쪽 기둥은 0.15 ~ 0.22, 그 밖은 가로대와 바깥 기둥.
    안쪽 기둥을 GATE_OPEN / 2 까지 밖으로 옮기고(굵기 그대로), 가로대와 바깥 기둥은 남은 폭에 눌러 담는다."""
    src = load_model(rel)
    m = copy.copy(src)
    m.nodes = [dict(n) for n in src.nodes]
    for n in m.nodes:
        if n["name"] == "gate":
            n["mesh"] = None
    door, post, half = 0.15, 0.22, 0.5                         # 문 자리 끝, 안쪽 기둥 바깥 면, 끝
    shift = GATE_OPEN / 2 - door                               # 안쪽 기둥을 옮기는 거리
    m.meshes = []
    for prims in src.meshes:
        out = []
        for pr in prims:
            q = copy.copy(pr)
            q.gpu = None                                         # 꼭짓점이 바뀌므로 GPU 버퍼를 따로 만든다
            p = pr.position.copy()
            a, sgn = np.abs(p[:, 0]), np.sign(p[:, 0])
            moved_post = post + shift
            p[:, 0] = sgn * np.where(a <= door, a * (door + shift) / door,
                                     np.where(a <= post, a + shift,
                                              moved_post + (a - post) * (half - moved_post) / (half - post)))
            q.position = p
            out.append(q)
        m.meshes.append(out)
    m.name = "fence_gate_frame"
    return m
