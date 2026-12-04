"""타임랩스 사건 연출 (P3): 병충해 애벌레, 참새 떼.

로직(logic/farm.py)이 한 달의 결과와 사건 목록을 먼저 정하고, 여기서는 그 칸으로 동물을 보냈다가
돌려보내기만 한다. 동물 한 마리는 시간(타임랩스의 '날' 단위)에 대한 함수로 움직인다:

    숨음 --delay--> 등장해서 칸으로 이동(go) --> 머묾(stay, 먹기) --> 떠남(leave) --> 사라짐

위치를 시간에서 바로 계산하므로(적분하지 않음) Space 빨리 감기에도 경로가 같다.
모델은 Kenney cube-pets(CC0, 저장소에 원래 있음): walk / eat / run 애니메이션을 쓴다.
참새는 Poly by Google "Sparrow"(CC-BY): 애니메이션이 없어서 몸 기울기(pitch/roll)와 날갯짓처럼 보이는
폭 떨림, 쪼기를 코드로 만든다(BirdInstance, Critter._bird).
"""
import math
import random

import numpy as np

from actors import heading_of
from camera import rotate_y, scale, translate
from scene import Instance, load_model

# 종류 -> 모델, 크기(하늘 시점에서 보이도록 실제보다 크게), 날기, 단계별 길이(일), 떠나는 방식
KINDS = {
    "pest": {"model": "cube-pets/animal-caterpillar.glb", "scale": 1.2, "fly": False,
             "go": 1.3, "stay": 1.0, "leave": 0.6, "leave_by": "burrow", "from": 13.0},
    "beast": {"model": "cube-pets/animal-hog.glb", "scale": 1.6, "fly": False,     # 멧돼지: 울타리 밖 칸
              "go": 1.0, "stay": 1.0, "leave": 0.8, "leave_by": "run", "from": 22.0},
    "bird": {"model": "sparrow/sparrow.glb", "scale": 0.24, "fly": True, "proc": True,
             "go": 0.8, "stay": 1.0, "leave": 0.8, "leave_by": "fly", "from": 30.0},
    # P3: 막힌 동물: 칸까지 가지 못하고 길의 stop 비율에서 멈칫했다가(stay) 온 쪽으로 달아난다(피해 없음)
    "beast_away": {"model": "cube-pets/animal-hog.glb", "scale": 1.6, "fly": False, "stop": 0.5, "hover": 0.0,
                   "go": 0.9, "stay": 0.6, "leave": 0.7, "leave_by": "run", "from": 22.0},
    "bird_away": {"model": "sparrow/sparrow.glb", "scale": 0.24, "fly": True, "proc": True, "stop": 0.62, "hover": 4.5,
                  "go": 0.7, "stay": 0.35, "leave": 0.6, "leave_by": "fly", "from": 30.0},
}
MAX_CRITTERS = 16
FLY_HEIGHT = 14.0


def smooth(x):
    x = min(1.0, max(0.0, x))
    return x * x * (3 - 2 * x)


def rotate_x(rad):
    c, s = math.cos(rad), math.sin(rad)          # +rad: 부리(+Z)가 아래로
    return np.array([[1, 0, 0, 0], [0, c, -s, 0], [0, s, c, 0], [0, 0, 0, 1]])


def rotate_z(rad):
    c, s = math.cos(rad), math.sin(rad)
    return np.array([[c, -s, 0, 0], [s, c, 0, 0], [0, 0, 1, 0], [0, 0, 0, 1]])


class BirdInstance(Instance):
    """애니메이션 없는 참새: heading 뒤에 pitch(앞뒤 기울기), roll(좌우 기울기), flap(몸 폭 떨림)을 더한다.

    M = T(pos) · Ry(heading) · Rx(pitch) · Rz(roll) · S(scale) · diag(1+flap, 1-flap/2, 1)
    """

    def __init__(self, *a, **kw):
        super().__init__(*a, **kw)
        self.pitch = self.roll = self.flap = 0.0

    def matrix(self):
        key = (*self.pos, self.heading, self.scale, self.pitch, self.roll, self.flap)
        if key != getattr(self, "_key", None):
            self._key = key
            self._matrix = (translate(*self.pos) @ rotate_y(self.heading) @ rotate_x(self.pitch)
                            @ rotate_z(self.roll) @ scale(self.scale)
                            @ np.diag([1 + self.flap, 1 - 0.5 * self.flap, 1.0, 1.0]))
        return self._matrix


class Critter:
    def __init__(self, kind, inst, start, target, leave, t0):
        self.k, self.inst = KINDS[kind], inst
        self.start, self.target, self.leave = (np.array(p, float) for p in (start, target, leave))
        self.t0 = t0                    # 등장하는 날 (타임랩스 날 단위)
        self.clip = None
        self.visible = False
        self.done = False
        self.clock = 0.0                # 실제 초: 날갯짓/쪼기 박자 (타임랩스 날과 무관하게 일정)

    def play(self, clip):
        a = self.inst.animator
        if a is not None and clip != self.clip and a.has(clip):
            a.play(clip, fade=0.1)
            self.clip = clip

    def update(self, day, dt):
        k = self.k
        t = day - self.t0
        go, stay, leave = k["go"], k["stay"], k["leave"]
        self.visible = 0.0 <= t < go + stay + leave
        self.done = t >= go + stay + leave
        if not self.visible:
            return
        inst = self.inst
        base = KINDS_SCALE[id(k)]
        if t < go:                                       # 등장해서 칸으로
            s = smooth(t / go)
            p = self.start + (self.target - self.start) * s
            if k["fly"]:                                 # 하늘에서 내려오는 곡선 (막힌 참새는 hover 높이에서 멈춤)
                p[1] = self.target[1] + (self.start[1] - self.target[1]) * (1 - s) ** 1.6
            inst.pos[:] = p
            inst.heading = heading_of(self.target - self.start)
            inst.scale = base
            self.play("run" if k["fly"] else "walk")
        elif t < go + stay:                              # 칸 위에서 먹기 (막힌 동물: 멈칫하며 두리번)
            u = t - go
            inst.pos[:] = self.target
            if "stop" in k:
                inst.heading = heading_of(self.target - self.start) + 0.9 * math.sin(u * 14.0)
                if k["fly"]:
                    inst.pos[1] = self.target[1] + 0.4 * math.sin(u * 30.0)   # 허공에서 퍼덕
                self.play("run" if k["fly"] else "gesture-negative")   # 멧돼지: 고개를 젓는다
            else:
                inst.heading = heading_of(self.target - self.start) + 0.4 * math.sin(u * 9.0)
                self.play("eat")
            inst.scale = base
        else:                                            # 떠남
            s = smooth((t - go - stay) / leave)
            if k["leave_by"] == "burrow":                # 애벌레: 땅속으로 들어가듯 작아진다
                inst.pos[:] = self.target
                inst.scale = base * (1 - s)
                self.play("walk")
            else:                                        # 참새: 날아올라 멀어진다 / 멧돼지: 땅 위로 달아난다
                p = self.target + (self.leave - self.target) * s
                p[1] = self.target[1] + (self.leave[1] - self.target[1]) * s ** 0.7
                inst.pos[:] = p
                inst.heading = heading_of(self.leave - self.target)
                inst.scale = base
                self.play("run")
        if k.get("proc"):
            self._bird(t, dt)
        if inst.animator is not None:
            inst.animator.update(dt)

    def _bird(self, t, dt):
        """참새 절차적 동작. 단계: go(내려옴) / stay(쪼기 또는 허공에서 퍼덕) / leave(날아오름)."""
        k, inst = self.k, self.inst
        self.clock += dt
        c = self.clock
        beat = math.sin(c * 30.0)                        # 날갯짓 박자 (약 5Hz)
        if t < k["go"]:                                  # 내려오며 활공: 부리를 조금 숙이고 퍼덕
            inst.pitch, inst.roll, inst.flap = 0.3, 0.12 * math.sin(c * 3.0), 0.14 * beat
            inst.pos[1] += 0.06 * beat
        elif t < k["go"] + k["stay"]:
            if "stop" in k:                              # 막힘: 고개를 들고 제자리에서 급하게 퍼덕
                inst.pitch, inst.roll, inst.flap = -0.35, 0.25 * math.sin(c * 7.0), 0.2 * beat
            else:                                        # 먹기: 콕콕 쪼고 가끔 깡충
                inst.pitch = 0.7 * max(0.0, math.sin(c * 11.0)) ** 3
                inst.roll, inst.flap = 0.0, 0.0
                inst.pos[1] += 0.12 * max(0.0, math.sin(c * 4.0)) ** 8
        else:                                            # 떠남: 머리를 들고 날아오름
            inst.pitch, inst.roll, inst.flap = -0.45, 0.0, 0.16 * beat


KINDS_SCALE = {}


class Swarm:
    """한 달 동안의 동물 연출 모음. spawn(사건), update(날, dt), instances(), clear()."""

    def __init__(self, scene, renderer, seed=5):
        self.scene, self.renderer = scene, renderer
        self.rng = random.Random(seed)
        self.critters = []
        for k in KINDS.values():                         # 미리 GPU에 올려 사건 날 끊기지 않게
            renderer.upload(load_model(k["model"]))
            kit = k["model"].split("/")[0]
            KINDS_SCALE[id(k)] = k["scale"] * scene.kit_scale.get(kit, 1.0)

    def spawn(self, kind, tiles, day, center, stop_at=None):
        """kind 사건: tiles(Tile 목록) 쪽으로 동물을 보낸다. center: 논 가운데 (애벌레가 바깥에서 오도록)."""
        k = KINDS.get(kind)
        if k is None or not tiles:
            return
        tiles = list(tiles)
        self.rng.shuffle(tiles)
        per = 2 if len(tiles) <= MAX_CRITTERS // 2 else 1
        cx, cz = center
        for t in tiles[:MAX_CRITTERS // per]:
            tx, tz = t.center
            for n in range(per):
                jx, jz = (self.rng.uniform(-0.3, 0.3) * t.size for _ in range(2))
                target = (tx + jx, 0.0, tz + jz)
                if k["fly"]:
                    a = self.rng.uniform(0, 2 * math.pi)
                    start = (tx + math.cos(a) * k["from"], FLY_HEIGHT, tz + math.sin(a) * k["from"])
                    b = a + math.pi + self.rng.uniform(-0.8, 0.8)          # 대충 반대쪽으로 날아간다
                    leave = (tx + math.cos(b) * k["from"], FLY_HEIGHT + 4, tz + math.sin(b) * k["from"])
                else:
                    d = np.array([tx - cx, tz - cz], float)                 # 논 가운데에서 바깥쪽
                    d = d / (np.linalg.norm(d) or 1.0)
                    a = math.atan2(d[1], d[0]) + self.rng.uniform(-0.5, 0.5)
                    start = (tx + math.cos(a) * k["from"], 0.0, tz + math.sin(a) * k["from"])
                    leave = start if k["leave_by"] == "run" else target    # 멧돼지는 온 쪽으로 달아난다
                if "stop" in k:                                             # P3: 막힌 동물은 중간에서 멈춘다
                    st = np.array(start, float)
                    if stop_at is not None:                                 # 울타리 바로 바깥 (main.py가 농장을 보고 정함)
                        target = tuple(stop_at(st, np.array(target, float)))
                    else:
                        target = tuple(st + (np.array(target, float) - st) * k["stop"])
                    target = (target[0], k["hover"], target[2])
                    if not k["fly"]:
                        leave = start                                       # 온 쪽으로 달아난다
                cls = BirdInstance if k.get("proc") else Instance
                inst = cls(load_model(k["model"]), start, 0.0, KINDS_SCALE[id(k)])
                self.critters.append(Critter(kind, inst, start, target, leave,
                                             day + self.rng.uniform(0.0, 0.45)))

    def update(self, day, dt):
        for c in self.critters:
            c.update(day, dt)
        self.critters = [c for c in self.critters if not c.done]

    def instances(self):
        return [c.inst for c in self.critters if c.visible]

    def clear(self):
        self.critters = []
