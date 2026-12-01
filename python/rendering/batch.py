"""정적 배칭: 움직이지 않는 배경 물체를 큰 메시 몇 개로 합친다 (P3).

Python 렌더러는 물체(정확히는 primitive)마다 그리기 호출을 한 번씩 해서, 물체 수가 많아지면
GPU보다 호출 횟수가 병목이 된다(과제 PDF: "Python 트랙: 물체 수가 많아지면 draw 호출 비용").
숲 띠의 나무는 움직이지도, 베이지도, 클릭되지도 않으므로 시작할 때 한 번만
  1. 각 나무의 정점을 위치·회전·크기까지 반영해 월드 좌표로 바꾸고(법선은 역전치 행렬로)
  2. 같은 재질(같은 텍스처·투명·양면 설정)끼리 이어 붙이고
  3. 구역 중심을 기준으로 각도에 따라 chunks개 조각으로 나눈다(조각 단위 시야 절두체 컬링, W10)
결과: 나무가 몇 그루든 그리기 호출은 최대 (조각 수 x 재질 수).

ForestWall: 숲 띠 맨 바깥의 짙은 초록 벽. 나무 사이로 숲 너머가 비쳐 보이지 않게 한다(그리기 호출 1번).
"""
import math

import numpy as np

import gltf
from scene import Instance, PlaneModel, srgb_hex_to_linear


class BatchModel(PlaneModel):
    """여러 primitive(재질마다 하나)를 가진, 코드로 만든 정적 모델."""

    def __init__(self, name, groups):
        super().__init__(1.0, (1.0, 1.0, 1.0))
        self.name = name
        prims, mats, lo, hi = [], [], [], []
        for k, (mat, pos, nrm, uv, idx) in enumerate(groups):
            pr = gltf.Primitive()
            pr.position, pr.normal, pr.uv, pr.indices, pr.material = pos, nrm, uv, idx, k
            prims.append(pr)
            mats.append(mat)
            lo.append(pos.min(0))
            hi.append(pos.max(0))
        self.meshes, self.materials = [prims], mats
        self.bounds = (np.min(lo, 0), np.max(hi, 0))


def _material_key(mat):
    img = mat["image"]
    src = img[1] if img and img[0] == "file" else id(img)
    return src, tuple(np.round(np.asarray(mat["color"], float), 4)), mat.get("cutoff", 0.0), mat.get("double", False)


def build_batches(instances, center, chunks=8, name="forest"):
    """인스턴스들을 (각도 조각 x 재질)별로 합친 Instance 목록을 돌려준다."""
    buckets = [dict() for _ in range(chunks)]
    for inst in instances:
        ang = math.atan2(inst.pos[2] - center[1], inst.pos[0] - center[0])
        c = int((ang + math.pi) / (2 * math.pi) * chunks) % chunks
        m, world, base = inst.model, inst.node_world(), inst.matrix()
        for i, node in enumerate(m.nodes):
            if node["mesh"] is None:
                continue
            M = base @ world[i]
            R = M[:3, :3]
            N = np.linalg.inv(R).T                      # 법선 변환 = 역전치 행렬
            for pr in m.meshes[node["mesh"]]:
                mat = m.materials[pr.material]
                g = buckets[c].setdefault(_material_key(mat), [mat, [], [], [], [], 0])
                pos = pr.position @ R.T + M[:3, 3]
                nrm = pr.normal @ N.T
                nrm /= np.maximum(np.linalg.norm(nrm, axis=1, keepdims=True), 1e-9)
                g[1].append(pos.astype(np.float32))
                g[2].append(nrm.astype(np.float32))
                g[3].append(pr.uv.astype(np.float32))
                g[4].append(pr.indices.astype(np.uint32) + g[5])
                g[5] += len(pos)
    out = []
    for c, b in enumerate(buckets):
        if b:
            groups = [(g[0], np.vstack(g[1]), np.vstack(g[2]), np.vstack(g[3]), np.concatenate(g[4]))
                      for g in b.values()]
            out.append(Instance(BatchModel(f"{name}_{c}", groups)))
    return out


class ForestWall(PlaneModel):
    """사각형 둘레를 따라 세운 벽. 위쪽 가장자리는 나무 꼭대기처럼 들쭉날쭉, 앞면은 안쪽을 본다."""

    def __init__(self, center, half, height=(7.0, 10.0), color="#2c4a2a", step=2.0, gaps=(), seed=5):
        super().__init__(1.0, srgb_hex_to_linear(color))
        self.name = "forest_wall"
        cx, cz = center
        hx, hz = half
        rng = np.random.default_rng(seed)
        corners = [(cx - hx, cz - hz), (cx + hx, cz - hz), (cx + hx, cz + hz), (cx - hx, cz + hz)]
        pts = []
        for k in range(4):                               # 둘레를 step 간격으로
            (ax, az), (bx, bz) = corners[k], corners[(k + 1) % 4]
            n = max(1, int(round(math.hypot(bx - ax, bz - az) / step)))
            pts += [(ax + (bx - ax) * t / n, az + (bz - az) * t / n) for t in range(n)]
        pts.append(pts[0])
        tops = rng.uniform(*height, len(pts))
        tops[-1] = tops[0]
        pos, idx = [], []
        for k in range(len(pts) - 1):
            (ax, az), (bx, bz) = pts[k], pts[k + 1]
            mx, mz = (ax + bx) / 2, (az + bz) / 2
            if any(r[0] <= mx <= r[2] and r[1] <= mz <= r[3] for r in gaps):
                continue                                  # 버스길 출구는 비움
            v = len(pos)
            pos += [(ax, -0.2, az), (bx, -0.2, bz), (bx, tops[k + 1], bz), (ax, tops[k], az)]
            inward = np.array([cx - mx, 0.0, cz - mz])
            p0, p1, p2 = (np.array(pos[v + q]) for q in (0, 1, 2))
            if np.dot(np.cross(p1 - p0, p2 - p0), inward) < 0:   # 앞면이 안쪽을 보도록 감기 순서
                idx += [v, v + 2, v + 1, v, v + 3, v + 2]
            else:
                idx += [v, v + 1, v + 2, v, v + 2, v + 3]
        pos = np.array(pos, np.float32)
        nrm = np.zeros_like(pos)
        for q in range(0, len(pos), 4):                   # 법선: 수평으로 안쪽
            mx, mz = pos[q:q + 2, 0].mean(), pos[q:q + 2, 2].mean()
            d = np.array([cx - mx, 0.0, cz - mz])
            nrm[q:q + 4] = d / max(np.linalg.norm(d), 1e-9)
        pr = self.meshes[0][0]
        pr.position, pr.normal, pr.indices = pos, nrm, np.array(idx, np.uint32)
        pr.uv = np.zeros((len(pos), 2), np.float32)
        self.bounds = (pos.min(0), pos.max(0))
