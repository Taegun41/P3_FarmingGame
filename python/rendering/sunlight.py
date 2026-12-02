"""칸별 일조량 측정 (P3 핵심 기법): shadow map을 측정 도구로 다시 쓴다.

1. 하루 중 여러 시각(HOURS)마다 해 위치를 정한다 (logic/daycycle.py, 타임랩스와 같은 함수).
2. 시각마다 해 시점의 직교 카메라로 가림막(나무, 숲, 집, 울타리)의 깊이를 자체 FBO에 그린다
   (renderer.depth_pass, 화면 그림자와 같은 패스) -> glReadPixels로 CPU에 읽는다.
3. 칸마다 표본점 3x3개를 같은 행렬로 투영해서, 깊이 지도에 적힌 값(가장 가까운 가림막)보다
   멀면 그림자 안, 아니면 해가 든다 (화면에서 그림자를 그릴 때의 shadow map 비교와 같다).
4. 일조량 = Σ(해가 든 비율 × 해 높이) / Σ(해 높이). 한낮 햇빛이 아침 햇빛보다 큰 비중 (일사량 근사).

벼 메시는 가림막에서 뺀다(자기 자신을 가리지 않게). 결과는 칸의 sunlight(0~1)에 넣는다.
"""
import time

import numpy as np
from OpenGL.GL import (GL_CLAMP_TO_EDGE, GL_DEPTH_ATTACHMENT, GL_DEPTH_COMPONENT, GL_DEPTH_COMPONENT24,
                       GL_FLOAT, GL_FRAMEBUFFER, GL_NEAREST, GL_NONE, GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER,
                       GL_TEXTURE_MIN_FILTER, GL_TEXTURE_WRAP_S, GL_TEXTURE_WRAP_T, glBindFramebuffer,
                       glBindTexture, glDrawBuffer, glFramebufferTexture2D, glGenFramebuffers, glGenTextures,
                       glReadBuffer, glReadPixels, glTexImage2D, glTexParameteri)

from camera import look_at, ortho
from logic.daycycle import elevation, sun_position

HOURS = (7.0, 8.5, 10.0, 11.5, 13.0, 14.5, 16.0, 17.5)
SAMPLE = (0.2, 0.5, 0.8)       # 칸 안 표본점 위치 (칸 크기 비율), 3 x 3
SAMPLE_Y = 0.4                 # m, 모 높이쯤
BIAS = 0.3                     # m, 자기 그림자(여드름) 방지 여유
EYE_BACK, FAR = 120.0, 260.0   # 해 쪽으로 물러난 거리, 깊이 범위


def sun_matrix(sun_pos, center, extent):
    """해 시점 직교 카메라 (농장 전체를 덮음)."""
    c = np.asarray(center, float)
    eye = c + np.asarray(sun_pos, float) * EYE_BACK
    up = (0, 0, 1) if abs(sun_pos[1]) > 0.99 else (0, 1, 0)
    return ortho(-extent, extent, -extent, extent, 1.0, FAR) @ look_at(eye, c, up)


def lit_mask(depth, light_vp, points, bias=BIAS):
    """depth: 깊이 지도 [행 y][열 x] (0~1, 아래 행부터). points: (N, 3) 월드 좌표.
    -> (N,) bool, 해가 들면 True. 지도 밖 점은 가림막이 없으니 해가 든다."""
    n = depth.shape[0]
    p = np.c_[points, np.ones(len(points))] @ light_vp.T
    ndc = p[:, :3] / p[:, 3:4]
    d = ndc[:, 2] * 0.5 + 0.5                                  # 점의 깊이 (0~1)
    ix = np.floor((ndc[:, 0] * 0.5 + 0.5) * n).astype(int)
    iy = np.floor((ndc[:, 1] * 0.5 + 0.5) * n).astype(int)
    inside = (ix >= 0) & (ix < n) & (iy >= 0) & (iy < n)
    stored = np.ones(len(points))
    stored[inside] = depth[iy[inside], ix[inside]]
    return d <= stored + bias / (FAR - 1.0)


def tile_points(tiles):
    """칸마다 표본점 9개 -> (칸 수 * 9, 3)"""
    pts = []
    for t in tiles:
        for a in SAMPLE:
            for b in SAMPLE:
                pts.append((t.x0 + a * t.size, SAMPLE_Y, t.z0 + b * t.size))
    return np.array(pts, float)


class SunlightMeter:
    def __init__(self, renderer, center, half, size=1024):
        self.renderer, self.size = renderer, size
        self.center = np.array([center[0], 0.0, center[1]], float)
        self.extent = max(half) + 12.0                         # 숲 띠까지
        self.tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.tex)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, size, size, 0, GL_DEPTH_COMPONENT, GL_FLOAT, None)
        for k, v in ((GL_TEXTURE_MIN_FILTER, GL_NEAREST), (GL_TEXTURE_MAG_FILTER, GL_NEAREST),
                     (GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE), (GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)):
            glTexParameteri(GL_TEXTURE_2D, k, v)
        self.fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, self.tex, 0)
        glDrawBuffer(GL_NONE)
        glReadBuffer(GL_NONE)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        self.took = 0.0

    def depth_map(self, occluders, light_vp):
        self.renderer.depth_pass(occluders, light_vp, self.fbo, self.size)
        raw = glReadPixels(0, 0, self.size, self.size, GL_DEPTH_COMPONENT, GL_FLOAT)
        return np.asarray(raw, np.float32).reshape(-1).reshape(self.size, self.size)

    def measure(self, occluders, tiles, hours=HOURS):
        """칸마다 일조량 0~1을 tile.sunlight에 넣고 그 배열을 돌려준다."""
        t0 = time.time()
        tiles = list(tiles)
        pts = tile_points(tiles)
        total, weight = np.zeros(len(tiles)), 0.0
        for h in hours:
            pos, w = sun_position(h), elevation(h)
            if pos is None or w <= 0:
                continue
            vp = sun_matrix(pos, self.center, self.extent)
            lit = lit_mask(self.depth_map(occluders, vp), vp, pts)
            total += w * lit.reshape(len(tiles), -1).mean(axis=1)
            weight += w
        glBindFramebuffer(GL_FRAMEBUFFER, self.renderer.target_fbo)
        sun = total / weight if weight else np.ones(len(tiles))
        for t, v in zip(tiles, sun):
            t.sunlight = float(v)
        self.took = time.time() - t0
        return sun
