"""시야 절두체 컬링 (W10 가시성과 공간자료구조).

카메라(또는 태양 그림자 카메라)의 view-projection 행렬에서 절두체 평면 6개를 꺼내고
(Gribb-Hartmann), 물체마다 AABB의 p-꼭짓점 하나만 넣어 본다:
  각 평면 n·x + d 에서 법선 성분이 양수인 축은 최댓값, 음수인 축은 최솟값을 고른 꼭짓점(p-꼭짓점)이
  음수면 상자 전체가 그 평면 바깥 -> 그리지 않는다.
물체 수백 개를 numpy로 한 번에 판정한다(Python 반복문 없이).
"""
import numpy as np


def frustum_planes(m):
    """clip = m @ p 인 행렬 m(투영 @ 뷰)에서 평면 6개 (a, b, c, d), 법선은 안쪽."""
    m = np.asarray(m, float)
    p = np.array([m[3] + m[0], m[3] - m[0], m[3] + m[1], m[3] - m[1], m[3] + m[2], m[3] - m[2]])
    return p / np.linalg.norm(p[:, :3], axis=1, keepdims=True)


def boxes_of(instances):
    """물체들의 AABB를 (lo, hi) 배열 두 개로. P3: 움직이지 않는 물체는 한 번만 만들어 두고 다시 쓴다."""
    if not instances:
        return np.zeros((0, 3)), np.zeros((0, 3))
    boxes = [i.aabb() for i in instances]
    return np.array([b[0] for b in boxes]), np.array([b[1] for b in boxes])


def cull(instances, m, keep=(), boxes=None):
    """절두체 m 안에 걸치는 물체만 남긴다. keep의 물체(바닥 등)는 항상 남긴다.
    boxes: 미리 만든 (lo, hi) 배열 (없으면 여기서 만든다)."""
    if not instances:
        return []
    lo, hi = boxes if boxes is not None else boxes_of(instances)
    outside = np.zeros(len(instances), bool)
    for plane in frustum_planes(m):
        n, d = plane[:3], plane[3]
        pv = np.where(n >= 0, hi, lo)                # p-꼭짓점
        outside |= pv @ n + d < 0
    keep_ids = {id(k) for k in keep}
    return [inst for inst, out in zip(instances, outside) if not out or id(inst) in keep_ids]
