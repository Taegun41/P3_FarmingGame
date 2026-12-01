"""호수: 물 색 사각형 판과 들어가지 못하게 막는 충돌 상자 (P3). 낚시(Could)는 나중에 붙인다."""
import numpy as np

from scene import Instance, PlaneModel, srgb_hex_to_linear

WATER_Y = 0.03     # m, 바닥(-0.02)보다 띄워 z-fighting 방지 (W10)


class WaterModel(PlaneModel):
    def __init__(self, width, depth, color="#3f86b8"):
        super().__init__(1.0, srgb_hex_to_linear(color))
        self.name = "lake"
        hx, hz = width / 2, depth / 2
        pr = self.meshes[0][0]
        pr.position = np.array([[-hx, 0, -hz], [hx, 0, -hz], [hx, 0, hz], [-hx, 0, hz]], np.float32)
        self.bounds = (np.array([-hx, 0, -hz]), np.array([hx, 0, hz]))


def make_lake(rect, color="#3f86b8"):
    """rect = [x0, z0, x1, z1] -> (인스턴스, 충돌 상자)."""
    x0, z0, x1, z1 = rect
    inst = Instance(WaterModel(x1 - x0, z1 - z0, color), ((x0 + x1) / 2, WATER_Y, (z0 + z1) / 2))
    collider = ("box", np.array([x0, z0], float), np.array([x1, z1], float), 1.0)
    return inst, collider
