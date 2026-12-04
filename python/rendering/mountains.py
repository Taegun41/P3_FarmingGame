"""먼 산줄기: 농장을 멀리서 둘러싸는 낮은 산을 코드로 만든다 (P3).

지평선의 딱딱한 선을 가리되 갇힌 느낌이 들지 않게,
  - 멀리(110~160 m) 두어 안개에 흐리게 보이고(공기 원근법),
  - 한 방향(버스길이 나가는 동쪽)은 뚫어 바깥으로 이어진 느낌을 남긴다.

둘레를 seg 조각으로 나누고, 단면은 산기슭 -> 능선 -> 뒷사면 4줄의 점으로 만든다.
능선 높이 = 주기가 서로 다른 사인파 세 개의 합(반복이 눈에 띄지 않음).
산줄기 전체가 메시 하나라 draw call도 하나다.
"""
import math

import numpy as np

from scene import PlaneModel, srgb_hex_to_linear


def smoothstep(e0, e1, x):
    t = min(1.0, max(0.0, (x - e0) / (e1 - e0)))
    return t * t * (3 - 2 * t)


class MountainRing(PlaneModel):
    def __init__(self, r_in=110.0, r_out=160.0, height=(15.0, 35.0), gap_deg=50.0, gap_dir_deg=90.0,
                 color="#5f7f6a", seed=3, seg=128):
        """gap_dir_deg: 뚫린 방향. 0 = 남(+z), 90 = 동(+x), 180 = 북, 270 = 서."""
        super().__init__(1.0, srgb_hex_to_linear(color))
        self.name = "mountains"
        rng = np.random.default_rng(seed)
        phase = rng.uniform(0, 2 * math.pi, 3)
        d = r_out - r_in
        rows = [(r_in, -0.02, 0.0), (r_in + 0.35 * d, 0.65, 0.7), (r_in + 0.6 * d, 1.0, 0.0), (r_out, 0.55, 1.9)]
        hmin, hmax = height
        half_gap, gap_dir = math.radians(gap_deg) / 2, math.radians(gap_dir_deg)
        pos = []
        for k in range(seg + 1):                      # 마지막 열 = 첫 열 (둘레를 닫음)
            th = 2 * math.pi * k / seg - math.pi       # x = r sin(th), z = r cos(th)
            off_gap = abs((th - gap_dir + math.pi) % (2 * math.pi) - math.pi)
            open_ = smoothstep(half_gap, half_gap + math.radians(25), off_gap)   # 틈에서 0
            for r, f, off in rows:
                n = (0.5 * math.sin(3 * th + phase[0] + off) + 0.3 * math.sin(7 * th + phase[1] + off)
                     + 0.2 * math.sin(13 * th + phase[2] + off))          # -1..1
                hgt = (hmin + (hmax - hmin) * (0.5 + 0.5 * n)) * f * open_ if f > 0 else -0.5
                pos.append((r * math.sin(th), hgt, r * math.cos(th)))
        pos = np.array(pos, np.float32)
        nr = len(rows)
        idx = []
        for k in range(seg):
            for q in range(nr - 1):
                a, b = k * nr + q, k * nr + q + 1
                c, e = (k + 1) * nr + q, (k + 1) * nr + q + 1
                for tri in ((a, c, b), (b, c, e)):
                    p0, p1, p2 = pos[list(tri)]
                    if np.cross(p1 - p0, p2 - p0)[1] < 0:  # 앞면이 위(안쪽)를 보도록: 뒷면 제거(W10) 대비
                        tri = (tri[0], tri[2], tri[1])
                    idx += tri
        idx = np.array(idx, np.uint32)
        nrm = np.zeros_like(pos)                       # 정점 법선 = 이웃 삼각형 법선의 합
        t = idx.reshape(-1, 3)
        fn = np.cross(pos[t[:, 1]] - pos[t[:, 0]], pos[t[:, 2]] - pos[t[:, 0]])
        for c in range(3):
            np.add.at(nrm, t[:, c], fn)
        nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
        pr = self.meshes[0][0]
        pr.position, pr.normal, pr.indices = pos, nrm.astype(np.float32), idx
        pr.uv = np.zeros((len(pos), 2), np.float32)
        self.bounds = (pos.min(0), pos.max(0))


def ramp_texture(stops, seed, n=64, speckle=None, below=1.0, chance=0.0):
    """높이별 색 띠 텍스처 (행 = 높이 비율 0 -> 1, 열 = 둘레 방향 잡음). stops: [(높이 비율, (r, g, b))].
    speckle: 높이 비율 below 아래 칸을 chance 확률로 이 색들 중 하나로 (단풍잎, 눈 사이 바위)."""
    rng = np.random.default_rng(seed)
    hs = np.array([s[0] for s in stops])
    cols = np.array([s[1] for s in stops], float)
    img = np.zeros((n, n, 4), np.uint8)
    jitter = rng.uniform(-0.06, 0.06, (n, n))                     # 경계가 줄무늬처럼 곧지 않게
    shade = rng.uniform(0.9, 1.05, (n, n))                        # 나무숲·바위 얼룩
    for y in range(n):
        for x in range(n):
            v = min(1.0, max(0.0, y / (n - 1) + jitter[y, x]))
            c = np.array([np.interp(v, hs, cols[:, k]) for k in range(3)])
            if speckle and v < below and rng.random() < chance:
                c = np.array(speckle[rng.integers(len(speckle))], float)
            img[y, x, :3] = np.clip(c * shade[y, x], 0, 255)
    img[..., 3] = 255
    return img


SEASONS = ("spring", "summer", "autumn", "winter")
TEX_W, TEX_H, U_REPEAT = 128, 64, 3.0    # 텍스처 크기, 둘레를 몇 번 되풀이하나 (적을수록 반복이 안 보임)


def smooth_noise(w, h, cells, seed):
    """가로로 이어지는(둘레를 한 바퀴 돌아 맞물리는) 부드러운 값 잡음 0..1.
    cells x cells 격자의 난수를 쌍선형으로 늘리고, 크기가 다른 두 겹을 섞는다 -> 덩어리 진 얼룩."""
    rng = np.random.default_rng(seed)
    out = np.zeros((h, w))
    for k, (c, amp) in enumerate(((cells, 0.65), (cells * 3, 0.35))):
        g = rng.random((c + 1, c + 1))
        g[:, -1] = g[:, 0]                                       # 가로로 이어지게
        ys = np.linspace(0, c, h, endpoint=False)
        xs = np.linspace(0, c, w, endpoint=False)
        y0, x0 = ys.astype(int), xs.astype(int)
        fy, fx = (ys - y0)[:, None], (xs - x0)[None, :]
        fy, fx = fy * fy * (3 - 2 * fy), fx * fx * (3 - 2 * fx)
        a = g[y0][:, x0]
        b = g[y0][:, x0 + 1]
        c_ = g[y0 + 1][:, x0]
        d = g[y0 + 1][:, x0 + 1]
        out += amp * ((a * (1 - fx) + b * fx) * (1 - fy) + (c_ * (1 - fx) + d * fx) * fy)
    lo, hi = out.min(), out.max()
    return (out - lo) / max(hi - lo, 1e-9)


def _ramp(stops, v):
    hs = np.array([s[0] for s in stops])
    cols = np.array([s[1] for s in stops], float)
    return np.stack([np.interp(v, hs, cols[:, k]) for k in range(3)], -1)


def _pick(n, bands):
    """잡음 값 n(0..1)을 [(경계, 색)] 띠로 골라 색으로 (경계 근처는 조금 섞어 부드럽게)."""
    edges = np.array([b[0] for b in bands])
    cols = np.array([b[1] for b in bands], float)
    k = np.clip(np.searchsorted(edges, n), 0, len(bands) - 1)
    return cols[k]


def season_texture(stops, season, seed):
    """계절마다 산 색 (행 = 높이 비율 0 -> 1, 열 = 둘레). 진짜 산처럼 보이게
      - 색을 면마다 제멋대로 고르지 않고 부드러운 잡음으로 골라 이웃 면끼리 같은 색 덩어리(숲 군락)가 되게,
      - 늘 푸른 소나무(짙은 초록)를 어느 계절에나 섞고, 높이에 따라 색이 바뀌게(가을은 위에서부터 물듦),
      - 채도는 낮게(안개가 더해져도 촌스럽지 않게) 한다."""
    w, h = TEX_W, TEX_H
    v = np.linspace(0, 1, h)[:, None] * np.ones((1, w))
    rng = np.random.default_rng(seed)
    v = np.clip(v + rng.uniform(-0.04, 0.04, (h, w)), 0, 1)      # 띠 경계가 곧지 않게
    base = _ramp(stops, v)                                       # 여름 기준: 숲 -> 바위 -> (눈)
    n = smooth_noise(w, h, 6, seed + 1)                          # 숲 군락 얼룩
    pine = (44, 70, 46)                                          # 늘 푸른 침엽수
    forest = v < 0.68                                            # 숲이 있는 높이
    if season == "summer":
        col = np.where((n < 0.4)[..., None], np.array(pine, float), base * (0.92 + 0.16 * n[..., None]))
    elif season == "spring":
        fresh = base * np.array([0.95, 1.12, 0.82])              # 연두
        col = np.where((n < 0.32)[..., None], np.array(pine, float), fresh)
        blossom = (n > 0.9) & (v < 0.45)                         # 아래쪽 군데군데 산벚꽃 (연분홍, 연두에 섞이게)
        col = np.where(blossom[..., None], col * 0.4 + np.array((200, 178, 176), float) * 0.6, col)
    elif season == "autumn":
        m = np.clip(n + (v - 0.35) * 0.45, 0, 1)                 # 위쪽부터 먼저 물든다
        col = _pick(m, [(0.30, pine), (0.46, (88, 96, 50)), (0.62, (150, 116, 52)),
                        (0.78, (156, 84, 40)), (1.01, (118, 52, 36))])
    else:                                                        # winter: 눈 + 눈 쌓인 소나무 + 드러난 바위
        snow = _ramp([(0.0, (206, 212, 218)), (1.0, (244, 246, 250))], v)
        col = np.where(((n < 0.34) & (v < 0.55))[..., None], np.array((70, 86, 76), float), snow)
        col = np.where(((n > 0.8) & (v > 0.45))[..., None], np.array((112, 112, 116), float), col)
        forest = np.ones_like(forest)                            # 위쪽까지 겨울 색
    if season != "winter":
        col = np.where(forest[..., None], col, base)             # 숲 위쪽(바위, 눈)은 그대로
    col = col * rng.uniform(0.95, 1.04, (h, w, 1))               # 아주 작은 얼룩
    img = np.zeros((h, w, 4), np.uint8)
    img[..., :3] = np.clip(col, 0, 255)
    img[..., 3] = 255
    return img


class MountainRange(PlaneModel):
    """P3 (마을): 입체감 있는 로우폴리 산줄기. MountainRing과 같은 고리 모양이지만
      - 뾰족한 봉우리 몇 개를 둘레에 흩어 놓아 '산 하나하나'가 보이고,
      - 단면을 8줄로 나누고 점을 조금씩 흔든 뒤 삼각형마다 면 법선을 써서(플랫 셰이딩)
        해를 받는 면은 밝고 반대 면은 어두운 각진 면들로 입체감을 낸다(마을의 Kenney 로우폴리와 같은 느낌),
      - 높이에 따라 숲 -> 바위 -> (눈) 색 띠 텍스처를 입힌다(uv의 v = 면의 평균 높이 비율).
    가까운 줄과 먼 줄을 두 겹으로 두면 먼 줄이 안개에 더 묻혀 공기 원근법으로 깊이가 생긴다."""

    PROFILE = [(0.00, -0.02), (0.10, 0.16), (0.22, 0.42), (0.36, 0.76), (0.50, 1.00),
               (0.64, 0.84), (0.80, 0.52), (1.00, 0.18)]          # (안쪽 -> 바깥 비율, 능선 높이 비율)

    def __init__(self, r_in, r_out, height, peaks=7, stops=None, seed=3, seg=110, name="mountains", gap=None):
        """gap = (방향 도, 폭 도): 그쪽은 산을 낮춰 길이 빠져나가게 (0 = 남(+z), 90 = 동(+x))."""
        super().__init__(1.0, (1.0, 1.0, 1.0))
        self.name = name
        rng = np.random.default_rng(seed)
        hmin, hmax = height
        bumps = [(rng.uniform(0, 2 * math.pi), rng.uniform(0.55, 1.0), rng.uniform(0.18, 0.34))
                 for _ in range(peaks)]                           # (방향, 높이, 폭 rad)
        phase = rng.uniform(0, 2 * math.pi, 3)

        def opening(th):                                          # 틈 쪽에서 0 -> 바깥에서 1
            if not gap:
                return 1.0
            off = abs((th - math.radians(gap[0]) + math.pi) % (2 * math.pi) - math.pi)
            return smoothstep(math.radians(gap[1]) / 2, math.radians(gap[1]) / 2 + math.radians(25), off)

        def ridge(th):
            n = (0.5 * math.sin(5 * th + phase[0]) + 0.3 * math.sin(11 * th + phase[1])
                 + 0.2 * math.sin(23 * th + phase[2]))            # 잔물결 -1..1
            b = max(a * max(0.0, 1 - abs(((th - c + math.pi) % (2 * math.pi) - math.pi) / w)) ** 1.6
                    for c, a, w in bumps)                         # 뾰족한 봉우리
            return (hmin + (hmax - hmin) * min(1.0, 0.15 + 0.08 * n + 0.85 * b)) * max(0.08, opening(th))

        grid = []
        d = r_out - r_in
        for k in range(seg):
            th = 2 * math.pi * k / seg
            for q, (t, f) in enumerate(self.PROFILE):
                th_j = th + (rng.uniform(-0.25, 0.25) * 2 * math.pi / seg if 0 < q < len(self.PROFILE) - 1 else 0)
                h = ridge(th_j) * f * rng.uniform(0.9, 1.08) if f > 0 else f * 20
                r = r_in + (t + (rng.uniform(-0.03, 0.03) if 0 < q < len(self.PROFILE) - 1 else 0)) * d
                grid.append((r * math.sin(th_j), h, r * math.cos(th_j)))
        grid = np.array(grid, np.float32)
        nr = len(self.PROFILE)
        tris = []
        for k in range(seg):
            k2 = (k + 1) % seg                                    # 둘레를 닫음
            for q in range(nr - 1):
                a, b = k * nr + q, k * nr + q + 1
                c, e = k2 * nr + q, k2 * nr + q + 1
                for tri in ((a, c, b), (b, c, e)):
                    p0, p1, p2 = grid[list(tri)]
                    if np.cross(p1 - p0, p2 - p0)[1] < 0:          # 앞면이 위를 보도록 (뒷면 제거)
                        tri = (tri[0], tri[2], tri[1])
                    tris.append(tri)
        tris = np.array(tris)
        pos = grid[tris.reshape(-1)]                              # 플랫 셰이딩: 삼각형마다 점을 따로
        p = pos.reshape(-1, 3, 3)
        fn = np.cross(p[:, 1] - p[:, 0], p[:, 2] - p[:, 0])
        fn /= np.maximum(np.linalg.norm(fn, axis=1, keepdims=True), 1e-9)
        nrm = np.repeat(fn, 3, axis=0)
        v = np.clip(p[:, :, 1].mean(1) / hmax, 0.02, 0.98)       # 면의 평균 높이 -> 색 띠
        u = (np.arctan2(p[:, :, 0].mean(1), p[:, :, 2].mean(1)) / (2 * math.pi) + 0.5) * U_REPEAT
        uv = np.repeat(np.stack([u, v], 1), 3, axis=0)
        pr = self.meshes[0][0]
        pr.position, pr.normal = pos.astype(np.float32), nrm.astype(np.float32)
        pr.indices = np.arange(len(pos), dtype=np.uint32)
        pr.uv = uv.astype(np.float32)
        stops = stops or [(0.0, (62, 98, 60)), (0.45, (74, 108, 64)), (0.7, (112, 112, 96)), (1.0, (140, 136, 120))]
        self.season_images = {s: ("rgba", f"{name}-{seed}-{s}", season_texture(stops, s, seed)) for s in SEASONS}
        self.materials[0]["image"] = self.season_images["summer"]   # main.py가 달마다 바꿔 낀다
        self.bounds = (pos.min(0), pos.max(0))
