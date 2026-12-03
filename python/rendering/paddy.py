"""논 칸의 모습 (P3): 칸 상태마다 코드로 만든 메시 하나를 모든 칸이 같이 쓴다(절차적 메시).

  갈아 둔 논 (tilled): 칸을 꽉 채운 흙판 + 동서로 뻗은 이랑 5줄(높이를 조금씩 다르게)
  모 심은 논 (planted): 칸 가장자리의 낮은 논두렁 + 안쪽에 물(모내기 때 논에 물을 댄다)
  익은 벼 (ripe): 논두렁 + 물을 뺀 짙은 진흙

흙판이 칸을 꽉 채우고, 논두렁은 칸 바깥쪽 절반 폭만 차지해서 이웃한 칸과 틈 없이 이어진다
(두 칸의 논두렁이 만나 논두렁 하나가 된다). 색은 작은 잡음 텍스처(32 x 32, 최근접 필터)로 얼룩지게 한다.
"""
import numpy as np

import gltf
from scene import PlaneModel

TOP = 0.04          # 흙판 윗면 (바닥보다 조금 위: z-fighting 방지)
WATER = 0.10        # 물 면 (벼 메시는 0.06에서 시작하므로 줄기가 물 위로 나온다)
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


class PaddyModel(PlaneModel):
    """kind: "tilled" | "planted" | "ripe" 한 칸(가로세로 size m)짜리 모델."""

    def __init__(self, kind, size, seed=3):
        super().__init__(size, (1, 1, 1))
        h = size / 2
        soil, other = Mesh(size), Mesh(size)
        mats = [{"name": "paddy-soil", "color": np.ones(4, np.float32), "image": None},
                {"name": "paddy-water", "color": np.ones(4, np.float32), "image": None}]
        if kind == "tilled":
            mats[0]["image"] = ("rgba", "soil-dry", noise_texture((150, 104, 68), (122, 82, 52), (172, 126, 86), seed))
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
            wet = kind == "planted"
            mats[0]["image"] = ("rgba", "soil-bund", noise_texture((128, 96, 62), (104, 78, 50), (146, 112, 74), seed + 1))
            for side in range(4):                       # 논두렁: 칸 가장자리 안쪽 절반 폭(이웃 칸과 합쳐 하나)
                r = Mesh(size)
                r.ridge(-h, h, h - BUND_W / 2 + 0.02, BUND_W, BUND_W * 0.45, 0.0, BUND_H)
                c, s_ = [(1, 0), (0, 1), (-1, 0), (0, -1)][side]
                R = np.array([[c, 0, s_], [0, 1, 0], [-s_, 0, c]], np.float32)   # 동서 둔덕을 네 변으로 돌림
                for v, nn in zip(r.p, r.n):
                    soil.p.append(R @ v)
                    soil.n.append(R @ nn)
                    p = R @ v
                    soil.uv.append((p[0] / size + 0.5, p[2] / size + 0.5))
                soil.i += [len(soil.p) - len(r.p) + j for j in r.i]
            slab(soil, h, TOP)
            if wet:                                      # 물 면: 탁한 하늘색 + 물결 줄무늬
                mats[1]["image"] = ("rgba", "paddy-water",
                                    noise_texture((112, 150, 158), (92, 128, 138), (150, 186, 190), seed + 2, stripes=True))
                hw = h - BUND_W * 0.55
                other.quad((-hw, WATER, -hw), (-hw, WATER, hw), (hw, WATER, hw), (hw, WATER, -hw))
            else:                                        # 물을 뺀 짙은 진흙
                mats[1]["image"] = ("rgba", "paddy-mud", noise_texture((96, 72, 50), (80, 60, 42), (114, 88, 62), seed + 3))
                hw = h - BUND_W * 0.55
                other.quad((-hw, TOP + 0.03, -hw), (-hw, TOP + 0.03, hw), (hw, TOP + 0.03, hw), (hw, TOP + 0.03, -hw))
            prims = [soil.primitive(0), other.primitive(1)]
        self.name = f"paddy-{kind}"
        self.meshes = [prims]
        self.materials = mats
        allp = np.vstack([p.position for p in prims])
        self.bounds = (allp.min(0), allp.max(0))
