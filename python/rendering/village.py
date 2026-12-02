"""마을 (P3): Quaternius Medieval Village MegaKit(CC0) 조각으로 건물을 조립해 원형 광장 둘레에 세운다.

킷은 완성된 집이 아니라 2 m 격자에 맞는 조각(벽, 모서리 기둥, 지붕, 박공)이다. 조각의 약속:
  - 벽 한 장 = 가로 2 m, 높이 3 m, 바깥면이 -z (모델 좌표)
  - 지붕 Roof_RoundTiles_WxD: 용마루가 z 방향, 박공(Roof_Front_BrickW)은 z 양 끝
build_house: 가로 w x 세로 d(2의 배수)인 집을 원점에 앞(+z)이 문 쪽이 되게 조립한 뒤 통째로 돌려 놓는다.
build_village: 광장 바닥, 가운데 나무, 둘레의 건물들(앞이 광장을 보게). 정적이라 main.py에서
건물마다 정적 배칭(rendering/batch.py)으로 합친다(그리기 호출 = 건물당 재질 수).
"""
import math

import numpy as np

from camera import rotate_y, translate
from scene import Instance, load_model

KIT = "quaternius-village/"
WALL_H = 3.0
STYLES = {   # 벽 재질별 조각 이름
    "plaster": {"wall": "Wall_Plaster_Straight", "door": "Wall_Plaster_Door_Round",
                "window": "Wall_Plaster_Window_Wide_Round", "upper": "Wall_Plaster_WoodGrid",
                "corner": "Corner_Exterior_Wood"},
    "brick": {"wall": "Wall_UnevenBrick_Straight", "door": "Wall_UnevenBrick_Door_Round",
              "window": "Wall_UnevenBrick_Window_Wide_Round", "upper": "Wall_Plaster_Window_Wide_Round",
              "corner": "Corner_Exterior_Wood"},
    "base": {"wall": "Wall_Plaster_Straight_Base", "door": "Wall_Plaster_Door_Flat",
             "window": "Wall_Plaster_Window_Wide_Flat", "upper": "Wall_Plaster_WoodGrid",
             "corner": "Corner_Exterior_Wood"},
}


def piece(name, M):
    """조각 하나를 행렬 M으로 놓은 Instance (위치·회전을 M에서 꺼낸다)."""
    inst = Instance(load_model(KIT + name + ".gltf"))
    inst.pos[:] = M[:3, 3]
    inst.heading = math.atan2(M[0, 2], M[2, 2])
    return inst


def build_house(x, z, heading, w=6, d=8, floors=1, style="plaster", chimney=False):
    """가로 w(x) x 세로 d(z), 앞(+z, 문)이 heading 쪽을 보는 집. 조각 Instance 목록."""
    S = STYLES[style]
    base = translate(x, 0.0, z) @ rotate_y(heading)
    out = []
    nx, nz = w // 2, d // 2
    # 네 변: (벽 가운데 위치 함수, 회전, 칸 수, 앞인가). 바깥면이 -z인 조각을 돌려 바깥을 향하게
    sides = [(lambda k: (-w / 2 + 1 + 2 * k, -d / 2), 0.0, nx, False),          # 북(뒤)
             (lambda k: (w / 2, -d / 2 + 1 + 2 * k), -math.pi / 2, nz, False),  # 동
             (lambda k: (w / 2 - 1 - 2 * k, d / 2), math.pi, nx, True),         # 남(앞, 문)
             (lambda k: (-w / 2, d / 2 - 1 - 2 * k), math.pi / 2, nz, False)]   # 서
    for f in range(floors):
        y = f * WALL_H
        for pos, rot, n, front in sides:
            for k in range(n):
                px, pz = pos(k)
                if f > 0:
                    name = S["upper"]
                elif front and k == n // 2:
                    name = S["door"]
                elif k % 2 == (0 if front else 1):
                    name = S["window"]
                else:
                    name = S["wall"]
                out.append(piece(name, base @ translate(px, y, pz) @ rotate_y(rot)))
        for cx, cz, rot in ((w / 2, -d / 2, 0.0), (w / 2, d / 2, -math.pi / 2),       # 모서리 기둥
                            (-w / 2, d / 2, math.pi), (-w / 2, -d / 2, math.pi / 2)):
            out.append(piece(S["corner"], base @ translate(cx, y, cz) @ rotate_y(rot)))
    top = floors * WALL_H
    out.append(piece(f"Roof_RoundTiles_{w}x{d}", base @ translate(0, top, 0)))
    out.append(piece(f"Roof_Front_Brick{w}", base @ translate(0, top, d / 2) @ rotate_y(math.pi)))
    out.append(piece(f"Roof_Front_Brick{w}", base @ translate(0, top, -d / 2)))
    if chimney:
        out.append(piece("Prop_Chimney", base @ translate(w / 2 - 1.2, top, -d / 4)))
    return out


def house_box(x, z, heading, w, d, floors):
    """충돌용 상자 (회전한 바닥 사각형을 감싸는 AABB), physics 형식 ("box", lo, hi, 높이)."""
    c, s = math.cos(heading), math.sin(heading)
    pts = [(x + c * px + s * pz, z - s * px + c * pz) for px in (-w / 2, w / 2) for pz in (-d / 2, d / 2)]
    xs, zs = [p[0] for p in pts], [p[1] for p in pts]
    return ("box", np.array([min(xs), min(zs)]), np.array([max(xs), max(zs)]), floors * WALL_H + 2.0)


def ring_spot(center, radius, angle_deg):
    """광장 중심에서 angle_deg(동쪽 0, 반시계 = 북쪽 90) 방향 radius m 지점과, 광장을 보는 heading."""
    a = math.radians(angle_deg)
    x, z = center[0] + math.cos(a) * radius, center[1] - math.sin(a) * radius   # 북쪽 = -z
    heading = math.atan2(center[0] - x, center[1] - z)                         # 앞(+z)이 중심을 보게
    return x, z, heading


def build_plaza(center, radius, tile="Floor_Brick"):
    """광장 바닥: 2 m 바닥 조각으로 원을 채운다."""
    out = []
    n = int(radius // 2) + 1
    for i in range(-n, n + 1):
        for j in range(-n, n + 1):
            x, z = center[0] + 2 * i, center[1] + 2 * j
            if math.hypot(2 * i, 2 * j) <= radius:
                out.append(piece(tile, translate(x, 0.02, z)))
    return out
