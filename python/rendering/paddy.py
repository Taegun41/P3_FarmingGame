"""논 칸의 모습 (P3): 칸 상태마다 코드로 만든 메시 하나를 모든 칸이 같이 쓴다(절차적 메시).

  갈아 둔 논 (tilled): 칸을 꽉 채운 흙판 + 동서로 뻗은 이랑 5줄(높이를 조금씩 다르게).
                      모만 심고 물을 안 준 논도 이 모습을 쓴다.
  물 댄 논 (watered): 논두렁 + 마디마디 끊긴 이랑 + 골 높이의 물. 높은 마디만 물 위로 나와 섬처럼 보인다
  익은 벼 (ripe): 논두렁 + 물을 뺀 짙은 진흙
  물 부족 (dry / parched): 갈아 둔 논 모습 + 허연 마른 흙과 갈라진 틈. parched(두 달째)는 더 허옇다
  물 과다 (flooded): 물 댄 논인데 물 면이 높아 이랑이 거의 다 잠기고 논두렁 밑동까지 물이 찬다

흙판이 칸을 꽉 채우고, 논두렁은 칸 바깥쪽 절반 폭만 차지해서 이웃한 칸과 틈 없이 이어진다
(두 칸의 논두렁이 만나 논두렁 하나가 된다). 색은 작은 잡음 텍스처(32 x 32, 최근접 필터)로 얼룩지게 한다.
"""
import numpy as np

import gltf
from scene import PlaneModel

TOP = 0.04          # 흙판 윗면 (바닥보다 조금 위: z-fighting 방지)
WATER = TOP + 0.075  # 물 면: 이랑 마디(높이 0.04~0.13)의 중간쯤이라 높은 마디만 섬처럼 나온다
FLOOD = TOP + 0.15   # 과다: 이랑 마디보다 높아 다 잠긴다
BUND_H, BUND_W = 0.22, 0.22


def noise_texture(base, dark, light, seed, n=32, stripes=False):
    """흙·물 얼룩 텍스처: 세 색을 잡음으로 섞는다. stripes면 가로 줄(물결)을 섞는다."""
    rng = np.random.default_rng(seed)
    v = rng.random((n, n))
    v = (v + np.roll(v, 1, 0) + np.roll(v, 1, 1)) / 3            # 조금 뭉치게
    if stripes:
        v = 0.6 * v + 0.4 * (np.sin(np.arange(n)[:, None] * 0.9 + rng.random((n, 1)) * 2) * 0.5 + 0.5)
    c = np.where(v[..., None] < 0.35, dark, np.where(v[..., None] > 0.68, light, base)).astype(np.uint8)
    return np.dstack([c, np.full((n, n), 255, np.uint8)])


class Mesh:
    """사각형·상자를 모아 primitive 하나(재질 하나)로."""

    def __init__(self, size):
        self.size = size
        self.p, self.n, self.uv, self.i = [], [], [], []

    def quad(self, a, b, c, d):
        a, b, c, d = (np.asarray(v, np.float32) for v in (a, b, c, d))
        nrm = np.cross(b - a, d - a)
        nrm = nrm / (np.linalg.norm(nrm) or 1)
        k = len(self.p)
        for v in (a, b, c, d):
            self.p.append(v)
            self.n.append(nrm)
            self.uv.append((v[0] / self.size + 0.5, v[2] / self.size + 0.5))   # 위에서 내려다본 좌표
        self.i += [k, k + 1, k + 2, k, k + 2, k + 3]

    def ridge(self, x0, x1, zc, wb, wt, y0, h):
        """동서로 뻗은 사다리꼴 둔덕 (이랑, 논두렁)."""
        y1 = y0 + h
        zb0, zb1, zt0, zt1 = zc - wb / 2, zc + wb / 2, zc - wt / 2, zc + wt / 2
        self.quad((x0, y1, zt0), (x0, y1, zt1), (x1, y1, zt1), (x1, y1, zt0))           # 윗면
        self.quad((x0, y0, zb1), (x1, y0, zb1), (x1, y1, zt1), (x0, y1, zt1))           # 남쪽 비탈
        self.quad((x1, y0, zb0), (x0, y0, zb0), (x0, y1, zt0), (x1, y1, zt0))           # 북쪽 비탈
        self.quad((x0, y0, zb0), (x0, y0, zb1), (x0, y1, zt1), (x0, y1, zt0))           # 서쪽 끝
        self.quad((x1, y0, zb1), (x1, y0, zb0), (x1, y1, zt0), (x1, y1, zt1))           # 동쪽 끝

    def primitive(self, material):
        pr = gltf.Primitive()
        pr.position = np.array(self.p, np.float32)
        pr.normal = np.array(self.n, np.float32)
        pr.uv = np.array(self.uv, np.float32)
        pr.indices = np.array(self.i, np.uint32)
        pr.material = material
        return pr


def slab(m, h, top):
    """칸을 꽉 채우는 판(윗면 + 옆면 조금)."""
    m.quad((-h, top, -h), (-h, top, h), (h, top, h), (h, top, -h))
    for (ax, az, bx, bz) in ((-h, h, h, h), (h, h, h, -h), (h, -h, -h, -h), (-h, -h, -h, h)):
        m.quad((ax, -0.03, az), (bx, -0.03, bz), (bx, top, bz), (ax, top, az))


def bunds(m, size):
    """논두렁: 칸 가장자리 안쪽 절반 폭(이웃 칸과 합쳐 하나). 동서 둔덕 하나를 네 변으로 돌려 붙인다."""
    h = size / 2
    for side in range(4):
        r = Mesh(size)
        r.ridge(-h, h, h - BUND_W / 2 + 0.02, BUND_W, BUND_W * 0.45, 0.0, BUND_H)
        c, s_ = [(1, 0), (0, 1), (-1, 0), (0, -1)][side]
        R = np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]], np.float32)
        k = len(m.p)
        for v, nn in zip(r.p, r.n):
            p = R @ v
            m.p.append(p)
            m.n.append(R @ nn)
            m.uv.append((p[0] / size + 0.5, p[2] / size + 0.5))
        m.i += [k + j for j in r.i]


def islands(m, hw, size, seed, rows=5):
    """물 댄 논의 이랑: 줄마다 3~5 마디로 끊고 마디마다 높이를 다르게.
    물 면(WATER)보다 낮은 마디는 잠기고, 높은 마디만 흙섬처럼 물 위로 나온다."""
    rng = np.random.default_rng(seed + 7)
    step = 2 * hw / rows
    for k in range(rows):
        zc = -hw + step * (k + 0.5) + rng.uniform(-0.05, 0.05)
        cuts = np.sort(rng.uniform(-hw, hw, rng.integers(2, 5)))
        edges = np.concatenate([[-hw + 0.05], cuts, [hw - 0.05]])
        for x0, x1 in zip(edges[:-1], edges[1:]):
            gap = rng.uniform(0.08, 0.25)                 # 마디 사이 골(물길)
            x0, x1 = x0 + gap / 2, x1 - gap / 2
            if x1 - x0 < 0.15:
                continue
            m.ridge(x0, x1, zc, step * rng.uniform(0.5, 0.7), step * rng.uniform(0.2, 0.35), TOP,
                    rng.uniform(0.04, 0.13))


def cracks(tex, seed):
    """마른 논: 텍스처에 갈라진 틈(짙은 선) 몇 줄을 그린다."""
    rng = np.random.default_rng(seed + 11)
    t = tex.copy()
    n = t.shape[0]
    for _ in range(7):
        x, y = rng.integers(0, n, 2)
        for _ in range(rng.integers(6, 14)):        # 지그재그로 뻗는 틈
            t[y % n, x % n, :3] = (78, 56, 38)
            x += rng.integers(-1, 2)
            y += 1 if rng.random() < 0.5 else 0
            x += 1 if rng.random() < 0.5 else 0
    return t


class PaddyModel(PlaneModel):
    """kind: "tilled" | "dry" | "parched" | "watered" | "flooded" | "ripe" 한 칸(가로세로 size m)짜리 모델."""

    def __init__(self, kind, size, seed=3):
        super().__init__(size, (1, 1, 1))
        h = size / 2
        soil, other = Mesh(size), Mesh(size)
        mats = [{"name": "paddy-soil", "color": np.ones(4, np.float32), "image": None},
                {"name": "paddy-water", "color": np.ones(4, np.float32), "image": None}]
        if kind in ("tilled", "dry", "parched"):
            if kind == "tilled":
                tex = noise_texture((150, 104, 68), (122, 82, 52), (172, 126, 86), seed)
            elif kind == "dry":                          # 마른 흙: 밝고 허옇게 + 진한 틈(갈라짐)
                tex = noise_texture((182, 148, 108), (96, 70, 46), (204, 176, 138), seed + 4)
            else:                                        # 두 달째: 더 허옇게 바랜 흙
                tex = noise_texture((206, 184, 150), (110, 84, 58), (226, 210, 182), seed + 5)
            if kind != "tilled":
                tex = cracks(tex, seed)
            mats[0]["image"] = ("rgba", f"soil-{kind}", tex)
            slab(soil, h, TOP)
            rng = np.random.default_rng(seed)
            rows = 5
            step = size / rows
            for k in range(rows):                        # 이랑: 높이·폭을 조금씩 다르게(손으로 간 느낌)
                zc = -h + step * (k + 0.5)
                soil.ridge(-h + 0.12, h - 0.12, zc, step * 0.62, step * 0.3, TOP,
                           0.11 + rng.uniform(-0.025, 0.025))
            prims = [soil.primitive(0)]
        else:
            wet = kind in ("watered", "flooded")
            level = FLOOD if kind == "flooded" else WATER
            mats[0]["image"] = ("rgba", "soil-bund", noise_texture((128, 96, 62), (104, 78, 50), (146, 112, 74), seed + 1))
            bunds(soil, size)
            slab(soil, h, TOP)
            hw = h - BUND_W * 0.55
            if wet:
                islands(soil, hw, size, seed)
                mats[1]["image"] = ("rgba", "paddy-water",       # 물 면: 탁한 하늘색 + 물결 줄무늬
                                    noise_texture((112, 150, 158), (92, 128, 138), (150, 186, 190), seed + 2, stripes=True))
                ew = hw + (BUND_W * 0.25 if kind == "flooded" else 0)    # 과다: 논두렁 비탈까지 물이 올라옴
                other.quad((-ew, level, -ew), (-ew, level, ew), (ew, level, ew), (ew, level, -ew))
            else:                                        # 익은 벼: 물을 뺀 짙은 진흙
                mats[1]["image"] = ("rgba", "paddy-mud", noise_texture((96, 72, 50), (80, 60, 42), (114, 88, 62), seed + 3))
                other.quad((-hw, TOP + 0.03, -hw), (-hw, TOP + 0.03, hw), (hw, TOP + 0.03, hw), (hw, TOP + 0.03, -hw))
            prims = [soil.primitive(0), other.primitive(1)]
        self.name = f"paddy-{kind}"
        self.meshes = [prims]
        self.materials = mats
        allp = np.vstack([p.position for p in prims])
        self.bounds = (allp.min(0), allp.max(0))


class StakeModel(PlaneModel):
    """P3 지지대 (폭우 대비): 논 네 귀퉁이의 가는 말뚝 4개 + 둘레를 두른 끈. 지지대를 세운 칸마다 같이 쓴다."""

    POST_H, POST_W, ROPE_Y = 0.95, 0.06, 0.55

    def __init__(self, size, seed=9):
        super().__init__(size, (1, 1, 1))
        hw = size / 2 - BUND_W * 0.8
        m = Mesh(size)
        pw = self.POST_W
        for sx in (-1, 1):
            for sz in (-1, 1):                               # 말뚝: 아주 가는 상자
                m.ridge(sx * hw - pw / 2, sx * hw + pw / 2, sz * hw, pw, pw * 0.7, 0.0, self.POST_H)
        for side in range(4):                               # 끈: 동서로 뻗은 가는 띠를 네 변으로 돌려 붙인다
            r = Mesh(size)
            r.ridge(-hw, hw, hw, 0.025, 0.025, self.ROPE_Y, 0.025)
            c, s_ = [(1, 0), (0, 1), (-1, 0), (0, -1)][side]
            R = np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]], np.float32)
            k = len(m.p)
            for v, nn in zip(r.p, r.n):
                p = R @ v
                m.p.append(p)
                m.n.append(R @ nn)
                m.uv.append((p[0] / size + 0.5, p[2] / size + 0.5))
            m.i += [k + j for j in r.i]
        self.name = "paddy-stakes"
        self.materials = [{"name": "stake-wood", "color": np.ones(4, np.float32),
                           "image": ("rgba", "stake-wood", noise_texture((150, 112, 66), (118, 86, 50), (176, 138, 88), seed))}]
        prims = [m.primitive(0)]
        self.meshes = [prims]
        allp = np.vstack([p.position for p in prims])
        self.bounds = (allp.min(0), allp.max(0))


class SprinklerModel(PlaneModel):
    """P3 스프링클러: 땅에 박힌 파이프 + 머리 + 좌우로 뻗은 분사 팔 (코드로 만든 메시).
    main.py가 머리를 빙글빙글 돌리고(heading), 물줄기는 선으로 따로 그린다."""

    HEAD_Y = 0.72

    def __init__(self, seed=13):
        super().__init__(1.0, (1.0, 1.0, 1.0))
        m = Mesh(1.0)
        m.ridge(-0.05, 0.05, 0.0, 0.1, 0.1, 0.0, 0.62)                  # 파이프
        m.ridge(-0.13, 0.13, 0.0, 0.26, 0.2, 0.0, 0.08)                  # 땅에 닿는 받침
        m.ridge(-0.1, 0.1, 0.0, 0.2, 0.16, 0.6, 0.1)                     # 머리
        m.ridge(-0.34, 0.34, 0.0, 0.05, 0.05, self.HEAD_Y - 0.03, 0.05)  # 분사 팔 (동서로)
        for sx in (-1, 1):                                               # 팔 끝 노즐
            m.ridge(sx * 0.34 - 0.04, sx * 0.34 + 0.04, 0.0, 0.08, 0.06, self.HEAD_Y - 0.04, 0.08)
        self.name = "sprinkler"
        self.materials = [{"name": "sprinkler-metal", "color": np.ones(4, np.float32),
                           "image": ("rgba", "sprinkler-metal",
                                     noise_texture((112, 128, 136), (86, 100, 108), (150, 164, 170), seed))}]
        prims = [m.primitive(0)]
        self.meshes = [prims]
        allp = np.vstack([p.position for p in prims])
        self.bounds = (allp.min(0), allp.max(0))
