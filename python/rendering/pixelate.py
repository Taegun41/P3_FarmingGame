"""픽셀 아트 후처리 (P3, Project 2 pixel.js 계승).

P2의 2D 도트 후처리(작게 그리기 -> 색 양자화 -> 외곽선 -> 최근접 확대)를 3D 파이프라인의 후처리 패스로 옮김:
  1. 메인 패스를 화면의 1/scale 크기 프레임버퍼(색 텍스처 + 깊이 텍스처)에 렌더링
  2. 화면 전체 삼각형 하나에 GL_NEAREST로 확대 (픽셀이 네모나게)
  3. 셰이더에서 색 양자화(채널당 levels 단계)
  4. 깊이 기반 외곽선: 이웃 4픽셀 중 훨씬 가까운 것이 있으면(물체의 경계 바로 뒤) 어둡게.
     P2는 "빈 픽셀 옆에 벼 픽셀이 있으면 어둡게"였고, 3D에서는 깊이 버퍼가 그 판단을 대신한다.
미니맵과 HUD는 이 뒤에 원래 해상도로 그려서 UI는 선명하게 남긴다.
"""
from OpenGL.GL import *  # noqa: F401,F403

from renderer import Program

VS = """
#version 330 core
out vec2 v_uv;
void main() {                       // 버퍼 없이 화면을 덮는 삼각형 하나
    vec2 p = vec2((gl_VertexID << 1) & 2, gl_VertexID & 2);
    v_uv = p;
    gl_Position = vec4(p * 2.0 - 1.0, 0.0, 1.0);
}
"""
FS = """
#version 330 core
in vec2 v_uv;
uniform sampler2D u_color, u_depth;
uniform vec2 u_texel;               // 작은 텍스처의 픽셀 하나 크기
uniform float u_levels, u_near, u_far, u_edge;
uniform bool u_outline;
out vec4 frag;

float linear_depth(vec2 uv) {       // 깊이 버퍼 값 -> 카메라에서의 거리
    float z = texture(u_depth, uv).r * 2.0 - 1.0;
    return 2.0 * u_near * u_far / (u_far + u_near - z * (u_far - u_near));
}

void main() {
    vec3 c = texture(u_color, v_uv).rgb;
    c = floor(c * u_levels + 0.5) / u_levels;                    // 색 양자화
    if (u_outline) {
        float d = linear_depth(v_uv);
        float n = min(min(linear_depth(v_uv + vec2(u_texel.x, 0.0)), linear_depth(v_uv - vec2(u_texel.x, 0.0))),
                      min(linear_depth(v_uv + vec2(0.0, u_texel.y)), linear_depth(v_uv - vec2(0.0, u_texel.y))));
        if (d - n > u_edge * d)                                   // 훨씬 가까운 이웃 = 물체 경계 바로 뒤
            c *= 0.35;
    }
    frag = vec4(c, 1.0);
}
"""


class PixelPass:
    def __init__(self, width, height, scale=4, near=0.1, far=300.0):
        self.width, self.height = width, height
        self.near, self.far = near, far
        self.levels = 10.0       # 채널당 색 단계 (P2 quantStep 24 ≈ 10단계)
        self.edge = 0.12         # 외곽선 문턱: 이웃이 12% 이상 가까우면
        self.outline = True
        self.prog = Program(VS, FS)
        self.vao = glGenVertexArrays(1)
        self.fbo = None
        self.set_scale(scale)

    def set_scale(self, scale):
        """작은 프레임버퍼를 (다시) 만든다. scale 4 -> 1280 x 720 화면이면 320 x 180."""
        if self.fbo is not None:
            glDeleteFramebuffers(1, [self.fbo])
            glDeleteTextures([self.color, self.depth])
        self.scale = scale
        self.w, self.h = max(1, self.width // scale), max(1, self.height // scale)
        self.color = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.color)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_RGBA8, self.w, self.h, 0, GL_RGBA, GL_UNSIGNED_BYTE, None)
        self.depth = glGenTextures(1)
        glBindTexture(GL_TEXTURE_2D, self.depth)
        glTexImage2D(GL_TEXTURE_2D, 0, GL_DEPTH_COMPONENT24, self.w, self.h, 0, GL_DEPTH_COMPONENT, GL_FLOAT, None)
        for tex in (self.color, self.depth):
            glBindTexture(GL_TEXTURE_2D, tex)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MIN_FILTER, GL_NEAREST)   # 최근접: 픽셀이 네모나게
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_MAG_FILTER, GL_NEAREST)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_S, GL_CLAMP_TO_EDGE)
            glTexParameteri(GL_TEXTURE_2D, GL_TEXTURE_WRAP_T, GL_CLAMP_TO_EDGE)
        self.fbo = glGenFramebuffers(1)
        glBindFramebuffer(GL_FRAMEBUFFER, self.fbo)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_COLOR_ATTACHMENT0, GL_TEXTURE_2D, self.color, 0)
        glFramebufferTexture2D(GL_FRAMEBUFFER, GL_DEPTH_ATTACHMENT, GL_TEXTURE_2D, self.depth, 0)
        if glCheckFramebufferStatus(GL_FRAMEBUFFER) != GL_FRAMEBUFFER_COMPLETE:
            raise RuntimeError("pixel framebuffer is not complete")
        glBindFramebuffer(GL_FRAMEBUFFER, 0)

    def begin(self, renderer):
        """메인 패스가 화면 대신 작은 프레임버퍼에 그리게 한다."""
        renderer.target_fbo, renderer.target_size = self.fbo, (self.w, self.h)

    def end(self, renderer):
        """작은 그림을 화면 전체로 확대하면서 색 양자화와 외곽선을 입힌다."""
        renderer.target_fbo, renderer.target_size = 0, (renderer.width, renderer.height)
        glBindFramebuffer(GL_FRAMEBUFFER, 0)
        glViewport(0, 0, self.width, self.height)
        glDisable(GL_DEPTH_TEST)
        p = self.prog
        glUseProgram(p.id)
        glActiveTexture(GL_TEXTURE0)
        glBindTexture(GL_TEXTURE_2D, self.color)
        glActiveTexture(GL_TEXTURE1)
        glBindTexture(GL_TEXTURE_2D, self.depth)
        p.i("u_color", 0)
        p.i("u_depth", 1)
        glUniform2f(p.u("u_texel"), 1.0 / self.w, 1.0 / self.h)
        p.f("u_levels", self.levels)
        p.f("u_near", self.near)
        p.f("u_far", self.far)
        p.f("u_edge", self.edge)
        p.i("u_outline", self.outline)
        glBindVertexArray(self.vao)
        glDrawArrays(GL_TRIANGLES, 0, 3)
        glBindVertexArray(0)
        glActiveTexture(GL_TEXTURE0)
        glEnable(GL_DEPTH_TEST)
