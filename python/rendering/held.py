"""손에 든 물건 (P3): 핫바에서 고른 도구·볍씨·허수아비를 캐릭터 오른팔 뼈(arm-right)에 붙여 그린다.

캐릭터 모델(Kenney mini-characters)은 뼈마다 애니메이션된 월드 행렬을 준다(Instance.node_world).
물건의 행렬 = 플레이어 행렬 x 오른팔 뼈 x 손끝까지 이동 x (물건 자루를 손 방향에 맞추는 회전) x 크기 x (쥐는 점을 원점으로)
그래서 걷거나 휘두를 때 팔을 따라 물건도 같이 움직인다(계층 변환, 장면 그래프).

data/items.json "held":
  도구·허수아비 {"model", "axis": 자루 방향(모델 좌표), "blade": 날 방향, "grip": 쥐는 점(자루 끝이면 손에서 시작),
               "length": 월드 길이 m, "thick": 굵기 배율(선택, 자루에 수직 방향만),
               "bladeScale": 날이 뻗는 방향(blade)의 배율(선택, 없으면 thick과 같음)}
  볍씨 {"card": 아이콘 그림, "size": m}  -> 늘 카메라를 보는 작은 판(빌보드)에 아이콘을 붙인다
"""
import math
import os

import numpy as np
import pygame

import gltf
from camera import rotate_y, translate
from scene import Instance, PlaneModel, load_model

HAND = np.array([-0.26, 0.0, 0.0])            # 오른팔 뼈 좌표에서 손끝 (모델 단위)
UP = np.array([0.6, 0.6, 0.5])                # 뼈 좌표에서 자루 방향. 서 있을 때(idle) 팔이 45도 벌어져 있어서,
                                              # 이 방향이 월드에서 "위로, 조금 앞으로"(약 0, 0.85, 0.5)가 된다
UP = UP / np.linalg.norm(UP)


def frame(a, b):
    """첫 축 a, 둘째 축(b를 a에 수직으로 맞춤)으로 만든 3 x 3 정규 직교 기저(열)."""
    a = np.asarray(a, float) / np.linalg.norm(a)
    b = np.asarray(b, float) - a * np.dot(a, b)
    b /= np.linalg.norm(b)
    return np.column_stack([a, b, np.cross(a, b)])


class CardModel(PlaneModel):
    """세로로 선 사각형 판 하나에 그림을 붙인 모델 (아래 가운데가 원점, 높이 1)."""

    def __init__(self, rgba, key):
        super().__init__(1.0, (1.0, 1.0, 1.0))
        pr = self.meshes[0][0]
        pr.position = np.array([[-0.5, 0, 0], [0.5, 0, 0], [0.5, 1, 0], [-0.5, 1, 0]], np.float32)
        pr.normal = np.tile(np.float32([0, 0, 1]), (4, 1))
        pr.uv = np.array([[0, 1], [1, 1], [1, 0], [0, 0]], np.float32)
        pr.indices = np.array([0, 1, 2, 0, 2, 3], np.uint32)
        self.name = "held-card"
        self.materials = [{"name": "card", "color": np.ones(4, np.float32), "image": ("rgba", key, rgba),
                           "cutoff": 0.5, "double": True}]
        self.bounds = (np.array([-0.5, 0, -0.01]), np.array([0.5, 1, 0.01]))


class HeldInstance(Instance):
    """행렬을 매 프레임 바깥(HeldItem)에서 계산하는 Instance."""

    def __init__(self, model, fn):
        super().__init__(model)
        self.fn = fn

    def matrix(self):
        return self.fn()

    def aabb(self):
        lo, hi = self.model.bounds
        corners = np.array([[x, y, z, 1] for x in (lo[0], hi[0]) for y in (lo[1], hi[1]) for z in (lo[2], hi[2])])
        w = (corners @ self.matrix().T)[:, :3]
        return w.min(0), w.max(0)


class HeldItem:
    def __init__(self, player_inst, renderer, ui_dir, camera):
        self.player, self.renderer, self.ui_dir, self.cam = player_inst, renderer, ui_dir, camera
        m = player_inst.model
        names = [n["name"] for n in m.nodes]
        self.arm = names.index("arm-right") if "arm-right" in names else None
        self.cache = {}                              # item key -> HeldInstance
        self.key = None

    def _make(self, key, spec):
        if "card" in spec:                          # 아이콘 판 (빌보드)
            surf = pygame.image.load(os.path.join(self.ui_dir, spec["card"]))
            w, h = surf.get_size()
            rgba = np.frombuffer(pygame.image.tobytes(surf, "RGBA", False), np.uint8).reshape(h, w, 4).copy()
            model = CardModel(rgba, "held-" + key)
            size = spec.get("size", 0.5)
            inst = HeldInstance(model, lambda: self._card_matrix(size))
        else:
            model = load_model(spec["model"])
            lo, hi = model.bounds
            a = np.asarray(spec["axis"], float)
            length = float(np.abs((hi - lo) @ (a / np.linalg.norm(a))))
            grip = np.asarray(spec.get("grip", lo), float)
            R = np.eye(4)
            R[:3, :3] = frame(UP, (0, 0, 1)) @ frame(a, spec.get("blade", (0, 0, 1))).T   # 자루 -> UP, 날 -> 앞
            kit = self.player.scale                          # 플레이어 행렬에 이미 들어 있는 크기
            s = spec.get("length", 1.0) / length / kit
            t = s * spec.get("thick", 1.0)                   # thick: 자루에 수직인 방향만 더 키워 굵게(통통하게)
            bl = s * spec.get("bladeScale", spec.get("thick", 1.0))   # bladeScale: 날이 뻗는 방향만 따로
            ax = np.abs(a / np.linalg.norm(a))
            bx = np.abs(np.asarray(spec.get("blade", (0, 0, 1)), float))
            bx = bx / np.linalg.norm(bx) * (1 - ax)
            S = np.diag([*(s * ax + bl * bx + t * (1 - ax - bx)), 1.0])
            local = translate(*HAND) @ R @ S @ translate(*(-grip))
            inst = HeldInstance(model, lambda: self._bone() @ local)
        self.renderer.upload(model)
        return inst

    def _bone(self):
        return self.player.matrix() @ self.player.node_world()[self.arm]

    def _card_matrix(self, size):
        hand = (self._bone() @ np.array([*HAND, 1.0]))[:3]
        return translate(*hand) @ rotate_y(self.cam.yaw) @ np.diag([size, size, size, 1.0])   # 판의 아래 끝 = 손

    def instance(self, key, spec):
        """지금 손에 든 물건의 Instance (없으면 None)."""
        if self.arm is None or key is None or not spec:
            return None
        if key not in self.cache:
            self.cache[key] = self._make(key, spec)
        return self.cache[key]


# -- P3 밀짚모자: 플레이어 머리 뼈(head)에 붙여 그리는, 코드로 만든 모자 ----------------------------------
def _lathe(profile, seg=18):
    """(반지름, 높이) 단면을 y축으로 돌려 만든 면. (위치, 법선, 인덱스), 앞면은 바깥/위."""
    pos, idx = [], []
    for k in range(seg + 1):
        a = 2 * math.pi * k / seg
        for r, y in profile:
            pos.append((r * math.cos(a), y, r * math.sin(a)))
    n = len(profile)
    for k in range(seg):
        for q in range(n - 1):
            a, b, c, d = k * n + q, k * n + q + 1, (k + 1) * n + q, (k + 1) * n + q + 1
            idx += [a, b, c, b, d, c]
    pos = np.array(pos, np.float32)
    idx = np.array(idx, np.uint32)
    nrm = np.zeros_like(pos)
    t = idx.reshape(-1, 3)
    fn = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
    for c in range(3):
        np.add.at(nrm, t[:, c], fn)
    nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
    return pos, nrm, idx


class StrawHatModel(PlaneModel):
    """밀짚모자: 넓은 챙 + 둥근 꼭대기 + 붉은 띠. 크기 1 = 머리 폭 (HeadHat이 머리에 맞춰 키운다).
    챙은 윗면과 아랫면을 따로 만들어 아래에서 봐도 보인다(뒷면 제거)."""

    def __init__(self):
        super().__init__(1.0, (1.0, 1.0, 1.0))
        self.name = "straw_hat"
        crown = [(0.0, 0.30), (0.30, 0.29), (0.45, 0.24), (0.49, 0.12), (0.50, 0.02)]   # 꼭대기 -> 아래
        brim_top = [(0.50, 0.02), (0.66, -0.01), (0.80, -0.06)]                         # 챙 윗면 (안 -> 밖)
        brim_bot = [(0.80, -0.07), (0.66, -0.025), (0.50, 0.0)]                         # 챙 아랫면 (밖 -> 안)
        band = [(0.505, 0.11), (0.505, 0.03)]                                           # 띠 (위 -> 아래)
        groups = [((0.86, 0.72, 0.42), crown + [], brim_top, brim_bot), ((0.62, 0.16, 0.12), band)]
        prims, mats, allp = [], [], []
        for k, (color, *profiles) in enumerate(groups):
            P, N, I, off = [], [], [], 0
            for prof in profiles:
                p, n_, i = _lathe(prof)
                P.append(p)
                N.append(n_)
                I.append(i + off)
                off += len(p)
            pr = gltf.Primitive()
            pr.position, pr.normal = np.vstack(P), np.vstack(N)
            pr.uv = np.zeros((len(pr.position), 2), np.float32)
            pr.indices, pr.material = np.concatenate(I), k
            prims.append(pr)
            mats.append({"name": f"hat-{k}", "color": np.array([*[c ** 2.2 for c in color], 1.0], np.float32),
                         "image": None, "double": True})
            allp.append(pr.position)
        self.meshes, self.materials = [prims], mats
        allp = np.vstack(allp)
        self.bounds = (allp.min(0), allp.max(0))


class HeadHat:
    """플레이어 머리 뼈(head)에 모자를 붙인다: 쉬는 자세의 머리 메시 꼭대기와 폭을 재서 그 위에 얹는다."""

    def __init__(self, player_inst, renderer, sink=0.12, tilt_deg=-8.0):
        self.player = player_inst
        m = player_inst.model
        names = [n["name"] for n in m.nodes]
        self.head = names.index("head") if "head" in names else None
        self.inst = None
        if self.head is None:
            return
        rest = m.world_matrices(m.rest_pose())
        H = rest[self.head]
        pts = []
        for i, node in enumerate(m.nodes):                      # 머리 메시 정점을 머리 뼈 좌표로
            if node["mesh"] is None or "head" not in node["name"]:
                continue
            for pr in m.meshes[node["mesh"]]:
                v = np.c_[pr.position, np.ones(len(pr.position))]
                if node["skin"] is None:
                    v = v @ rest[i].T
                pts.append((v @ np.linalg.inv(H).T)[:, :3])
        if not pts:
            self.head = None
            return
        pts = np.vstack(pts)
        lo, hi = pts.min(0), pts.max(0)
        w = max(hi[0] - lo[0], hi[2] - lo[2])                   # 머리 폭
        top = hi[1] - (hi[1] - lo[1]) * sink                    # 정수리보다 조금 아래에 쓴다
        c = (lo + hi) / 2
        t = math.radians(tilt_deg)
        tilt = np.array([[1, 0, 0, 0], [0, math.cos(t), -math.sin(t), 0], [0, math.sin(t), math.cos(t), 0], [0, 0, 0, 1]])
        self.local = translate(c[0], top, c[2]) @ tilt @ np.diag([w, w, w, 1.0])
        model = StrawHatModel()
        renderer.upload(model)
        self.inst = HeldInstance(model, lambda: self.player.matrix() @ self.player.node_world()[self.head] @ self.local)
