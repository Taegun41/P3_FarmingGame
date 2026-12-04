"""벼 3D 메시: L-시스템 문자열을 3D 굴성 터틀로 읽어 삼각형을 만든다 (P3, Project 2 draw.js 계승).

P2는 2D 각도 a 하나로 진행 방향을 들고 다니며 마디마다 a += k·sin(a) (굴성: 옆으로 기울수록 아래로 세게 당김).
3D 일반화: 진행 방향 H를 아래 방향 T 쪽으로 k·|H×T| 만큼 돌린다. 줄기 하나를
"위쪽 U와 바깥쪽 D가 만드는 수직 평면" 안에 두면 H = cos(a)·U + sin(a)·D, |H×T| = sin(a)라서
P2 공식이 그대로 3D 굴성이 된다. 포기 안 줄기마다 이 평면의 방위각을 다르게 해 사방으로 퍼지게 한다.

그리는 방식 (P2의 선과 타원 -> 삼각형)
    줄기 마디 I : 가는 사각 기둥          잎 L R l r : 굽은 리본(양면, 너비가 끝으로 갈수록 좁아짐)
    이삭 P E X  : 축(기둥) + 가지(리본) + 낟알(작은 팔면체)
색: 작은 팔레트 텍스처(1 x 10 칸)의 칸을 UV로 가리킨다. 익은 정도(ripe)마다 팔레트를 하나씩 만든다.
한 칸(3 x 3 포기)의 모든 줄기를 메시 하나로 합친다 -> 칸 하나 = 그리기 호출 하나.
"""
import math
import random

import numpy as np

from scene import PlaneModel

UP = np.array([0.0, 1.0, 0.0])
PALETTE = ["stem", "stem_odd", "leaf_dark", "leaf", "leaf_light", "leaf_sick",
           "grain", "grain_light", "grain_empty", "grain_lodged"]
CELL = {n: k for k, n in enumerate(PALETTE)}


def clamp01(v):
    return max(0.0, min(1.0, v))


def in_range(rng_pair, r):
    return rng_pair[0] + (rng_pair[1] - rng_pair[0]) * r


def lerp(a, b, t):
    return [x + (y - x) * t for x, y in zip(a, b)]


def palette(shape, ripe):
    """익은 정도에 따른 색 팔레트 (P2의 lerpColor 계산을 칸 하나씩에 미리)."""
    S, F, G = shape["stem"], shape["leaf"], shape["grain"]
    stem = lerp(S["color"], S["colorRipe"], ripe * S["ripeMix"])
    leaf = lerp(F["color"], F["colorRipe"], ripe * F["ripeMix"])
    sick = lerp(leaf, F["sickColor"], F["sickMix"])
    ok = lerp(G["color"], G["colorRipe"], ripe)
    cols = [stem, [c * S["oddShade"] for c in stem], [c * 0.88 for c in leaf], leaf, [c * 1.12 for c in leaf],
            sick, [c * 0.92 for c in ok], [c * 1.08 for c in ok],
            lerp(G["color"], G["emptyColor"], ripe), lerp(G["color"], G["lodgedColor"], ripe)]
    img = np.zeros((1, len(cols), 4), np.uint8)
    for k, c in enumerate(cols):
        img[0, k, :3] = np.clip(c, 0, 255)
        img[0, k, 3] = 255
    return img


class MeshBuilder:
    def __init__(self, ncell):
        self.pos, self.nrm, self.uv, self.idx = [], [], [], []
        self.ncell = ncell
        self.grains = []          # (중심, 축, 폭, 길이, 칸): 모아 두었다가 finish()에서 numpy로 한꺼번에

    def _uv(self, cell):
        return ((cell + 0.5) / self.ncell, 0.5)

    def _v(self, p, n, cell):
        self.pos.append(p)
        self.nrm.append(n)
        self.uv.append(self._uv(cell))
        return len(self.pos) - 1

    def tube(self, p0, p1, r0, r1, cell, sides=4):
        d = p1 - p0
        L = np.linalg.norm(d)
        if L < 1e-6:
            return
        d = d / L
        u = np.cross(d, UP if abs(d[1]) < 0.95 else np.array([1.0, 0, 0]))
        u /= np.linalg.norm(u)
        v = np.cross(d, u)
        base = len(self.pos)
        for k in range(sides):
            a = 2 * math.pi * k / sides
            n = math.cos(a) * u + math.sin(a) * v
            self._v(p0 + n * r0, n, cell)
            self._v(p1 + n * r1, n, cell)
        for k in range(sides):
            a0, b0 = base + 2 * k, base + 2 * k + 1
            a1, b1 = base + 2 * ((k + 1) % sides), base + 2 * ((k + 1) % sides) + 1
            self.idx += [a0, a1, b1, a0, b1, b0]

    def ribbon(self, pts, widths, side, cell):
        """pts를 따라 너비 widths, 가로 방향 side인 띠 (양면 재질로 그림)."""
        base = len(self.pos)
        for k, (p, w) in enumerate(zip(pts, widths)):
            t = pts[min(k + 1, len(pts) - 1)] - pts[max(k - 1, 0)]
            n = np.cross(t, side)
            nl = np.linalg.norm(n)
            n = n / nl if nl > 1e-9 else UP
            if n[1] < 0:
                n = -n
            self._v(p - side * w / 2, n, cell)
            self._v(p + side * w / 2, n, cell)
        for k in range(len(pts) - 1):
            a, b, c, e = base + 2 * k, base + 2 * k + 1, base + 2 * k + 2, base + 2 * k + 3
            self.idx += [a, c, b, b, c, e]

    def grain(self, c, axis, w, l, cell):
        self.grains.append((c, axis, w, l, cell))

    def finish(self):
        """리스트로 만든 줄기·잎과 numpy로 한꺼번에 만든 낟알(팔면체)을 합쳐 배열로 돌려준다.
        낟알은 칸 하나에 수천 개라 하나씩 만들면 느려서(약 0.5초) 벡터로 처리한다."""
        pos = np.array(self.pos, np.float32).reshape(-1, 3)
        nrm = np.array(self.nrm, np.float32).reshape(-1, 3)
        uv = np.array(self.uv, np.float32).reshape(-1, 2)
        idx = np.array(self.idx, np.uint32)
        if self.grains:
            C = np.array([g[0] for g in self.grains], float)
            A = np.array([g[1] for g in self.grains], float)
            W = np.array([g[2] for g in self.grains], float)[:, None]
            L = np.array([g[3] for g in self.grains], float)[:, None]
            cells = np.array([g[4] for g in self.grains], float)
            ref = np.where(np.abs(A[:, 1:2]) < 0.95, UP, np.array([1.0, 0, 0]))
            U = np.cross(A, ref)
            U /= np.linalg.norm(U, axis=1, keepdims=True)
            V = np.cross(A, U)
            verts = np.stack([C + A * L, C - A * L, C + U * W, C + V * W, C - U * W, C - V * W], 1)   # (n, 6, 3)
            normals = verts - C[:, None, :]
            normals /= np.maximum(np.linalg.norm(normals, axis=2, keepdims=True), 1e-9)
            n = len(C)
            guv = np.zeros((n, 6, 2))
            guv[:, :, 0] = ((cells + 0.5) / self.ncell)[:, None]
            guv[:, :, 1] = 0.5
            tri = np.array([0, 2, 3, 1, 3, 2, 0, 3, 4, 1, 4, 3, 0, 4, 5, 1, 5, 4, 0, 5, 2, 1, 2, 5], np.uint32)
            gidx = (tri[None, :] + (len(pos) + 6 * np.arange(n, dtype=np.uint32))[:, None]).ravel()
            pos = np.vstack([pos, verts.reshape(-1, 3).astype(np.float32)])
            nrm = np.vstack([nrm, normals.reshape(-1, 3).astype(np.float32)])
            uv = np.vstack([uv, guv.reshape(-1, 2).astype(np.float32)])
            idx = np.concatenate([idx, gidx])
        return pos, nrm, uv, idx


class Turtle:
    """줄기 하나를 읽는 3D 굴성 터틀 (P2 RiceTurtle). 평면(U, D) 안의 각도 a로 진행 방향을 표현."""

    def __init__(self, mb, shape, base, azimuth, tilt, rng, look, vis):
        self.mb, self.sh, self.rng, self.look, self.vis = mb, shape, rng, look, vis
        self.p = np.array(base, float)
        self.d = np.array([math.cos(azimuth), 0.0, math.sin(azimuth)])     # 바깥쪽 (평면의 가로축)
        self.e = np.cross(UP, self.d)                                        # 평면에 수직
        self.a = tilt
        self.node, self.last_f = 0, 0.0
        self.s = shape["scale"]
        self.wb = shape["widthBoost"]

    def dir(self, a, d=None):
        return math.cos(a) * UP + math.sin(a) * (self.d if d is None else d)

    def internode(self):                                   # 'I'
        S, v = self.sh["stem"], self.vis
        r = self.rng.random()
        f = clamp01(v["nodes"] - self.node) * self.look["tiller_scale"]
        self.last_f = f
        k = S["baseGravity"] + S["gravity"] * v["ripe"] * v["head"]
        self.a += k * math.sin(self.a) * (1 + self.node * S["upperBend"]) + S["outward"]   # 굴성
        if self.look["lodged"] and self.node >= 1:
            self.a += S["lodgeBend"] * v["ripe"]
        length = S["segLen"] * in_range(S["randRange"], r) * self.look["seg_scale"] * f * self.s
        if length > 1e-4:
            p1 = self.p + self.dir(self.a) * length
            w0 = max(S["minWidth"], S["width"] - self.node * S["taper"]) * self.s * self.wb / 2
            self.mb.tube(self.p, p1, w0, w0 * 0.85, CELL["stem_odd" if self.look["odd"] else "stem"])
            self.p = p1
        self.node += 1

    def leaf(self, side, sick):                            # 'L' 'R' 'l' 'r'
        F = self.sh["leaf"]
        r1, r2, r3 = self.rng.random(), self.rng.random(), self.rng.random()
        if self.node > F["maxNode"] or self.last_f <= 0.05:
            return
        if not sick and r1 > F["chance"]:
            return
        grow = clamp01(self.last_f * 1.3 - 0.3)
        length = F["length"] * in_range(F["randRange"], r2) * self.look["seg_scale"] * grow * self.s
        if length < 0.01:
            return
        spin = (r3 - 0.5) * 0.9                            # 잎 평면을 줄기 평면에서 조금 돌림 (3D로 퍼지게)
        d = np.array([self.d[0] * math.cos(spin) - self.d[2] * math.sin(spin), 0.0,
                      self.d[0] * math.sin(spin) + self.d[2] * math.cos(spin)])
        e = np.cross(UP, d)
        a = self.a + side * F["startAngle"]
        droop = F["gravity"] + (F["sickDroop"] if sick else 0.0)
        steps, pts, widths = 12, [self.p.copy()], []
        q = self.p.copy()
        for s in range(steps):
            a += side * F["outAngle"] + droop * math.sin(a)      # 잎에도 굴성
            q = q + self.dir(a, d) * (length / steps)
            pts.append(q.copy())
        for s in range(steps + 1):
            widths.append((F["width"] * (1 - s / steps) + F["endWidth"]) * self.s * self.wb)
        cell = "leaf_sick" if sick else ("leaf_dark", "leaf", "leaf_light")[min(2, int(r3 * 3))]
        self.mb.ribbon(pts, widths, e, CELL[cell])

    def panicle(self, kind):                               # 'P' 'E' 'X'
        if self.vis["head"] <= 0 or self.last_f < 0.99:
            return
        Pc, G, v = self.sh["panicle"], self.sh["grain"], self.vis
        head, ripe = v["head"], v["ripe"]
        weight = Pc["emptyWeight"] if kind == "E" else 1.0
        kp = Pc["baseGravity"] + Pc["gravity"] * ripe * weight          # 익을수록 무거워져 고개를 숙임
        cell = {"P": "grain", "E": "grain_empty", "X": "grain_lodged"}[kind]
        size = G["emptySize"] if kind == "E" else 1.0
        a, p = self.a, self.p.copy()
        for j in range(Pc["axisNodes"]):
            a += kp * math.sin(a) + (Pc["outAngle"] + Pc["outAngleRipe"] * ripe * weight)
            nxt = p + self.dir(a) * (Pc["segLen"] * head * self.s)
            self.mb.tube(p, nxt, Pc["axisWidth"] * self.s * self.wb / 2, Pc["axisWidth"] * self.s * self.wb / 2,
                         CELL["stem"], sides=3)
            if j > 0:
                side = 1 if j % 2 else -1                                 # 좌우 번갈아 가지
                self._branch(p, a + side * (Pc["branchAngle"] - Pc["branchClose"] * ripe), j, kp, cell, size)
            p = nxt
        self._grain(p, a, cell, size)

    def _branch(self, p, a, j, kp, cell, size):
        Pc, G, head = self.sh["panicle"], self.sh["grain"], self.vis["head"]
        nodes = in_range(Pc["branchNodes"], head)
        count = max(1, round(nodes * (1 - (j / Pc["axisNodes"]) * Pc["branchTaper"])))
        pts = [p.copy()]
        for _ in range(count):
            a += kp * Pc["branchGravity"] * math.sin(a)
            p = p + self.dir(a) * (Pc["branchSeg"] * head * self.s)
            pts.append(p.copy())
            perp = -math.sin(a) * UP + math.cos(a) * self.d               # 가지 양옆 (평면 안)
            gap = G["pairGap"] * self.s * self.wb
            self._grain(p + perp * gap, a, cell, size)
            self._grain(p - perp * gap, a, cell, size)
        w = Pc["branchWidth"] * self.s * self.wb
        self.mb.ribbon(pts, [w] * len(pts), self.e, CELL["stem"])

    def _grain(self, c, a, cell, size):
        G = self.sh["grain"]
        r = self.rng.random()
        h = max(0.5, self.vis["head"])
        s = self.s * G["boost"] * size
        if cell == "grain":
            cell = "grain_light" if r > 0.5 else "grain"
        self.mb.grain(c, self.dir(a), G["size"][0] * s, G["size"][1] * s * h, CELL[cell])


def read(turtle, string):
    """문자열을 읽으며 기호마다 터틀 함수를 부른다 (P2 FINALS)."""
    for ch in string:
        if ch == "I":
            turtle.internode()
        elif ch in "LRlr":
            turtle.leaf(-1 if ch in "Ll" else 1, ch in "lr")
        elif ch in "PEX":
            turtle.panicle(ch)


class CropModel(PlaneModel):
    """칸 하나의 벼 전체 (모든 포기 · 줄기를 합친 메시 하나)."""

    def __init__(self, mb, image):
        super().__init__(1.0, (1.0, 1.0, 1.0))
        self.name = "rice"
        pr = self.meshes[0][0]
        pos, nrm, uv, idx = mb.finish()
        if len(pos):
            pr.position, pr.normal, pr.uv, pr.indices = pos, nrm, uv, idx
            self.bounds = (pos.min(0), pos.max(0))
        else:                                                  # 아직 보일 것이 없음
            pr.position = np.zeros((3, 3), np.float32)
            pr.normal = np.tile(np.float32([0, 1, 0]), (3, 1))
            pr.uv = np.zeros((3, 2), np.float32)
            pr.indices = np.array([0, 1, 2], np.uint32)
            self.bounds = (np.zeros(3), np.zeros(3))
        self.materials = [{"name": "rice", "color": np.ones(4, np.float32), "image": image,
                           "cutoff": 0.0, "double": True}]


class _Arrays:
    """이미 만든 배열을 MeshBuilder처럼 finish()로 돌려준다 (CropModel에 넘기려고)."""

    def __init__(self, pos, nrm, uv, idx):
        self.arrays = (pos, nrm, uv, idx)

    def finish(self):
        return self.arrays


def build_crop_model(crop, tile_size):
    """RiceCrop(logic) -> CropModel. 좌표는 칸 가운데 기준(인스턴스 위치 = 칸 가운데).
    P3: 보이는 포기 수(shape "visualHills" x visualHills)를 논리 포기 수(hills x hills)보다 많게 할 수 있다.
    포기 메시는 논리 포기마다 한 번만 거북이로 만들고, 보이는 자리마다 돌리고 옮긴 복사본을 붙인다.
    수확량(L-시스템 문자열)과 계산량은 그대로, 논만 빽빽하게 보인다."""
    shape, vis = crop.cfg["shape"], crop.vis()
    cond = crop.cond()
    n = crop.cfg.get("hills", 3)
    nv = shape.get("visualHills", n)
    pal = palette(shape, vis["ripe"])
    T = shape["tillers"]
    parts = []                                               # 논리 포기마다 (pos, nrm, uv, idx), 포기 중심이 원점
    for h in crop.hills:
        stems = h["stems"]
        if vis["nodes"] <= 0 or not stems:
            continue
        mb = MeshBuilder(pal.shape[1])
        shown = 1 + vis["tillers"] * (len(stems) - 1)        # 지금 보이는 줄기 수 (P2 drawHill)
        for k, st in enumerate(stems):
            tiller_scale = clamp01(shown - k)
            if tiller_scale <= 0:
                continue
            rng = random.Random(st.shape_seed)
            az = 2 * math.pi * k / T["max"] + (rng.random() - 0.5) * 0.6
            tilt = in_range(T["tilt"], rng.random())
            r0 = T["baseGap"] * shape["scale"] * 2
            base = (math.cos(az) * r0, 0.0, math.sin(az) * r0)
            look = {"tiller_scale": tiller_scale, "seg_scale": cond["seg_scale"], "odd": k % 2 == 1,
                    "lodged": "X" in st.string}
            read(Turtle(mb, shape, base, az, tilt, rng, look, vis), st.string)
        part = mb.finish()
        if len(part[0]):
            parts.append(part)
    if not parts:
        return CropModel(MeshBuilder(pal.shape[1]), ("rgba", f"rice_palette_{round(vis['ripe'] * 10)}", pal))
    gap = tile_size / nv
    rng = random.Random(crop.seed * 31 + 7)
    P, N, U, I, off = [], [], [], [], 0
    for a in range(nv):
        for b2 in range(nv):
            k = a * nv + b2
            pos, nrm, uv, idx = parts[k % len(parts)]
            th = (k // len(parts)) * 2.1 + rng.uniform(-0.6, 0.6)   # 같은 포기가 또 나오면 다른 방향으로
            c, s_ = math.cos(th), math.sin(th)
            R = np.array([[c, 0, -s_], [0, 1, 0], [s_, 0, c]], np.float32)
            hx = (a - (nv - 1) / 2) * gap + rng.uniform(-0.12, 0.12) * gap
            hz = (b2 - (nv - 1) / 2) * gap + rng.uniform(-0.12, 0.12) * gap
            P.append(pos @ R.T + np.float32([hx, 0.0, hz]))
            N.append(nrm @ R.T)
            U.append(uv)
            I.append(idx + off)
            off += len(pos)
    arrays = (np.vstack(P).astype(np.float32), np.vstack(N).astype(np.float32), np.vstack(U).astype(np.float32),
              np.concatenate(I).astype(np.uint32))
    mb = _Arrays(*arrays)
    key = f"rice_palette_{round(vis['ripe'] * 10)}"
    return CropModel(mb, ("rgba", key, pal))
