"""HUD: 3D 장면 위에 2D 글자와 사각형을 그린다 (P3).

글자는 pygame 폰트로 그린 그림을 텍스처로 올려 화면 사각형에 붙인다.
좌표는 픽셀, 원점은 창의 왼쪽 위. 반투명이라 깊이 테스트를 끄고 알파 블렌딩으로 맨 마지막에 그린다.
"""
import ctypes
import os

import numpy as np
import pygame
from OpenGL.GL import *  # noqa: F401,F403

from renderer import Program

VS = """
#version 330 core
layout(location=0) in vec2 a_pos;     // pixels, origin top-left
layout(location=1) in vec2 a_uv;
uniform vec2 u_screen;
out vec2 v_uv;
void main() {
    vec2 p = a_pos / u_screen * 2.0 - 1.0;
    gl_Position = vec4(p.x, -p.y, 0.0, 1.0);
    v_uv = a_uv;
}
"""
FS = """
#version 330 core
in vec2 v_uv;
uniform sampler2D u_tex;
uniform vec4 u_color;
out vec4 frag;
void main() { frag = texture(u_tex, v_uv) * u_color; }
"""

# 한글이 있는 시스템 글꼴 (Windows: 맑은 고딕)
FONTS = "malgungothic,맑은고딕,applegothic,nanumgothic,notosanscjkkr,notosanskr"
UI_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "ui")
FONT_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "assets", "fonts")
FONT_PREFER = ("Galmuri11.ttf", "Galmuri9.ttf", "GalmuriMono11.ttf")   # P3: pixel font if it is in assets/fonts


def font_file():
    """assets/fonts에 글꼴 파일(.ttf/.otf)이 있으면 그 경로(Galmuri 우선), 없으면 None(시스템 맑은 고딕)."""
    if os.environ.get("CG_FONT") == "system" or not os.path.isdir(FONT_DIR):
        return None
    files = [f for f in os.listdir(FONT_DIR) if f.lower().endswith((".ttf", ".otf"))]
    for name in FONT_PREFER:
        if name in files:
            return os.path.join(FONT_DIR, name)
    return os.path.join(FONT_DIR, sorted(files)[0]) if files else None


class Hud:
    def __init__(self, width, height):
        self.width, self.height = width, height
        self.prog = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.vbo = glGenBuffers(1)
        glBindVertexArray(self.vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)
        glBufferData(GL_ARRAY_BUFFER, 6 * 4 * 4, None, GL_DYNAMIC_DRAW)
        glEnableVertexAttribArray(0)
        glVertexAttribPointer(0, 2, GL_FLOAT, GL_FALSE, 16, ctypes.c_void_p(0))
        glEnableVertexAttribArray(1)
        glVertexAttribPointer(1, 2, GL_FLOAT, GL_FALSE, 16, ctypes.c_void_p(8))
        glBindVertexArray(0)
        self.white = self._texture(np.full((1, 1, 4), 255, np.uint8))
        self.fonts = {}
        self.cache = {}          # (글자, 크기) -> (텍스처, 폭, 높이)
        self.images = {}         # P3: assets/ui 그림 -> (텍스처, 폭, 높이)

    def _texture(self, rgba, nearest=False):
        h, w = rgba.shape[:2]
        tex = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, tex)
        glPixelStorei(GL_UNPACK_ALIGNMENT, 1)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, w, h, 0, GL_RGBA, GL_UNSIGNED_BYTE, rgba)
        f = GL_NEAREST if nearest else GL_LINEAR       # P3: pixel-art UI stays crisp when scaled up
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, f)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, f)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
        glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        return tex

    def font(self, size):
        if size not in self.fonts:
            path = font_file()
            self.fonts[size] = pygame.font.Font(path, size) if path else pygame.font.SysFont(FONTS, size)
        return self.fonts[size]

    # P3: Jua 폰트에 없는 글자는 그리기 직전에 바꾼다 (없으면 네모로 나온다)
    MISSING = str.maketrans({"…": "...", "·": "/", "‘": "'", "’": "'", "“": '"', "”": '"'})

    def _text(self, s, size):
        s = s.translate(self.MISSING)
        key = (s, size)
        if key not in self.cache:
            if len(self.cache) > 300:                # 바뀌는 글자가 쌓이지 않게
                glDeleteTextures([t for t, _, _ in self.cache.values()])
                self.cache.clear()
            surf = self.font(size).render(s, True, (255, 255, 255))
            w, h = surf.get_size()
            rgba = np.frombuffer(pygame.image.tobytes(surf, "RGBA", False), np.uint8).reshape(h, w, 4)
            self.cache[key] = (self._texture(rgba), w, h)
        return self.cache[key]

    def text_size(self, s, size):
        _, w, h = self._text(s, size)
        return w, h

    # -- drawing -----------------------------------------------------------
    def begin(self):
        glDisable(GL_DEPTH_TEST)
        glDisable(GL_CULL_FACE)
        glEnable(GL_BLEND)
        glBlendFunc(GL_SRC_ALPHA, GL_ONE_MINUS_SRC_ALPHA)
        glUseProgram(self.prog.id)
        glUniform2f(self.prog.u("u_screen"), float(self.width), float(self.height))
        self.prog.i("u_tex", 0)
        glActiveTexture(GL_TEXTURE0)
        glBindVertexArray(self.vao)
        glBindBuffer(GL_ARRAY_BUFFER, self.vbo)

    def end(self):
        glBindVertexArray(0)
        glDisable(GL_BLEND)
        glEnable(GL_CULL_FACE)
        glEnable(GL_DEPTH_TEST)

    def _quad(self, x, y, w, h, tex, color, uv=(0.0, 0.0, 1.0, 1.0)):
        x1, y1 = x + w, y + h
        u0, v0, u1, v1 = uv
        data = np.array([x, y, u0, v0, x1, y, u1, v0, x1, y1, u1, v1,
                         x, y, u0, v0, x1, y1, u1, v1, x, y1, u0, v1], np.float32)
        glBufferSubData(GL_ARRAY_BUFFER, 0, data.nbytes, data)
        glBindTexture(GL_TEXTURE_2D, tex)
        self.prog.vec4("u_color", color)
        glDrawArrays(GL_TRIANGLES, 0, 6)

    # -- images (P3): pixel-art UI from assets/ui, drawn at whole-number scales -----------------
    def image(self, rel):
        """assets/ui/<rel> -> (텍스처, 폭, 높이). 한 번만 읽는다."""
        if rel not in self.images:
            path = os.path.join(UI_DIR, rel)
            surf = pygame.image.load(path).convert_alpha() if pygame.display.get_surface() else pygame.image.load(path)
            w, h = surf.get_size()
            rgba = np.frombuffer(pygame.image.tobytes(surf, "RGBA", False), np.uint8).reshape(h, w, 4)
            self.images[rel] = (self._texture(rgba, nearest=True), w, h)
        return self.images[rel]

    def draw_image(self, rel, x, y, scale=3, color=(1, 1, 1, 1)):
        tex, w, h = self.image(rel)
        self._quad(x, y, w * scale, h * scale, tex, color)

    def nine(self, rel, x, y, w, h, border, scale=3, color=(1, 1, 1, 1)):
        """9-slice: 모서리(border px)는 그대로 scale배, 변과 가운데만 늘린다."""
        tex, iw, ih = self.image(rel)
        b = border * scale
        xs, ys = (x, x + b, x + w - b, x + w), (y, y + b, y + h - b, y + h)
        us = (0, border / iw, 1 - border / iw, 1)
        vs = (0, border / ih, 1 - border / ih, 1)
        for i in range(3):
            for j in range(3):
                self._quad(xs[i], ys[j], xs[i + 1] - xs[i], ys[j + 1] - ys[j], tex, color,
                           (us[i], vs[j], us[i + 1], vs[j + 1]))

    def rect(self, x, y, w, h, color=(0, 0, 0, 0.5)):
        self._quad(x, y, w, h, self.white, color)

    def frame(self, x, y, w, h, t=2, color=(1, 1, 1, 1)):
        self.rect(x, y, w, t, color)
        self.rect(x, y + h - t, w, t, color)
        self.rect(x, y, t, h, color)
        self.rect(x + w - t, y, t, h, color)

    def text(self, s, x, y, size=20, color=(1, 1, 1, 1), center=False, middle=False, shadow=True):
        """글자 하나 그리기. center: x가 가운데, middle: y가 가운데."""
        if not s:
            return
        tex, w, h = self._text(s, size)
        if center:
            x -= w / 2
        if middle:
            y -= h / 2
        if shadow:
            self._quad(x + 1, y + 1, w, h, tex, (0, 0, 0, 0.6 * color[3]))
        self._quad(x, y, w, h, tex, color)
