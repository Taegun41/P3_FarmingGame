"""P3: 아이콘이 없는 물건(울타리, 울타리 문, 허수아비 3종, 물고기, 지지대, 스프링클러)의 32 px 아이콘을 3D 모델에서 만든다.
모델을 비스듬히 위에서 소프트웨어로 그리고(z 버퍼, 람베르트 음영, 텍스처) 28 px로 줄여 진한 외곽선을 두른다.
실행: python 폴더에서 python ../tools/make_icons.py -> assets/ui/icons/models/*.png"""
import sys, io, math, numpy as np
from PIL import Image
sys.path.insert(0, '.')
import gltf
from rendering.farm_view import gate_frame

def tex_of(mat):
    im = mat.get('image')
    if not im: return None
    if im[0] == 'file': img = Image.open(im[1])
    elif im[0] == 'bytes': img = Image.open(io.BytesIO(im[1]))
    else: return None
    return np.asarray(img.convert('RGBA').resize((256, 256)), np.float32) / 255

def render(m, size=128, yaw=35, pitch=28, tint=(1.0, 1.0, 1.0)):
    W = m.world_matrices(m.rest_pose())
    tris = []
    for ni, nd in enumerate(m.nodes):
        if nd['mesh'] is None: continue
        for pr in m.meshes[nd['mesh']]:
            P = (np.c_[pr.position, np.ones(len(pr.position))] @ W[ni].T)[:, :3]
            tris.append((P, pr, m.materials[pr.material]))
    allp = np.vstack([t[0] for t in tris]); lo, hi = allp.min(0), allp.max(0); c = (lo + hi) / 2
    a, b = math.radians(yaw), math.radians(pitch)
    Ry = np.array([[math.cos(a), 0, -math.sin(a)], [0, 1, 0], [math.sin(a), 0, math.cos(a)]])
    Rx = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    R = Rx @ Ry
    V = [((t[0] - c) @ R.T) for t in tris]
    allv = np.vstack(V); ext = max(np.ptp(allv[:, 0]), np.ptp(allv[:, 1]))
    s = (size * 0.9) / ext
    img = np.zeros((size, size, 4), np.float32); zb = np.full((size, size), -1e9)
    L = np.array([0.5, 0.8, 0.6]); L /= np.linalg.norm(L)
    for (P, pr, mat), Q in zip(tris, V):
        t = tex_of(mat); col = np.array(mat['color'][:3]) ** (1 / 2.2) * np.array(tint)
        for ia, ib, ic in pr.indices.reshape(-1, 3):
            q = Q[[ia, ib, ic]]; u = size / 2 + q[:, 0] * s; v = size / 2 - q[:, 1] * s
            x0, x1 = int(max(0, u.min())), int(min(size - 1, u.max()) + 1); y0, y1 = int(max(0, v.min())), int(min(size - 1, v.max()) + 1)
            if x1 <= x0 or y1 <= y0: continue
            xs, ys = np.meshgrid(np.arange(x0, x1) + .5, np.arange(y0, y1) + .5)
            d = (v[1] - v[2]) * (u[0] - u[2]) + (u[2] - u[1]) * (v[0] - v[2])
            if abs(d) < 1e-9: continue
            l0 = ((v[1] - v[2]) * (xs - u[2]) + (u[2] - u[1]) * (ys - v[2])) / d
            l1 = ((v[2] - v[0]) * (xs - u[2]) + (u[0] - u[2]) * (ys - v[2])) / d; l2 = 1 - l0 - l1
            ins = (l0 >= -1e-3) & (l1 >= -1e-3) & (l2 >= -1e-3)
            if not ins.any(): continue
            z = l0 * q[0, 2] + l1 * q[1, 2] + l2 * q[2, 2]
            n = np.cross(P[ib] - P[ia], P[ic] - P[ia]); nn = np.linalg.norm(n)
            sh = 0.55 + 0.45 * abs(np.dot(n / nn, L)) if nn > 0 else 1.0
            if t is not None and pr.uv is not None:
                uv = pr.uv[[ia, ib, ic]]; uu = (l0 * uv[0, 0] + l1 * uv[1, 0] + l2 * uv[2, 0]) % 1; vv = (l0 * uv[0, 1] + l1 * uv[1, 1] + l2 * uv[2, 1]) % 1
                rgb = t[(vv * 255).astype(int), (uu * 255).astype(int), :3] * col
            else:
                rgb = np.broadcast_to(col, z.shape + (3,))
            reg, zr = img[y0:y1, x0:x1], zb[y0:y1, x0:x1]
            upd = ins & (z >= zr)
            reg[..., :3][upd] = (rgb * sh)[upd]; reg[..., 3][upd] = 1; zr[upd] = z[upd]
    return img

def icon32(img):
    im = Image.fromarray((np.clip(img, 0, 1) * 255).astype(np.uint8), 'RGBA')
    small = np.array(im.resize((28, 28), Image.LANCZOS))
    small[..., 3] = np.where(small[..., 3] > 100, 255, 0)
    can = np.zeros((32, 32, 4), np.uint8); can[2:30, 2:30] = small
    m = can[..., 3] > 0; out = np.zeros_like(m)
    for dy in (-1, 0, 1):
        for dx in (-1, 0, 1):
            out |= np.roll(np.roll(m, dy, 0), dx, 1)
    can[out & ~m] = [52, 36, 40, 255]
    return Image.fromarray(can, 'RGBA')

M = '../assets/models/'
jobs = [('fence', gltf.Model(M + 'nature-kit/fence_planks.glb'), 35),
        ('fence_gate', gltf.Model(M + 'nature-kit/fence_gate.glb'), 20),
        ('scarecrow_1', gltf.Model(M + 'scarecrow/scarecrow_typeB.glb'), 200),
        ('scarecrow_2', gltf.Model(M + 'scarecrow/scarecrow_typeA.glb'), 200),
        ('scarecrow_3', gltf.Model(M + 'scarecrow/scarecrow_typeC.glb'), 160),
]
import json                                                       # 물고기: items.json "fish"의 tint 색으로
_items = json.load(open('data/items.json', encoding='utf-8'))['items']
jobs += [(k, gltf.Model(M + 'cube-pets/animal-fish.glb'), 70, tuple(v['fish']['tint']))
         for k, v in _items.items() if 'fish' in v]
from rendering.paddy import StakeModel                            # 지지대: 코드로 만든 말뚝 + 끈, 나무색으로
from rendering.paddy import SprinklerModel
jobs += [('stake', StakeModel(1.4), 35, (0.62, 0.43, 0.24)),
         ('sprinkler', SprinklerModel(), 30, (0.55, 0.66, 0.74))]
import os
OUT = '../assets/ui/icons/models/'
os.makedirs(OUT, exist_ok=True)
for name, m, yaw, *tint in jobs:
    icon32(render(m, yaw=yaw, tint=tint[0] if tint else (1.0, 1.0, 1.0))).save(OUT + f'{name}.png')
print('ok')
