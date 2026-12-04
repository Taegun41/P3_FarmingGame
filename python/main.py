"""P3 Starter: walk around a Kenney town with a dog that greets you and plays fetch.

Controls
  W A S D        move (relative to the camera)      Shift   sprint
  F              throw the ball                     E       wave
  Left click     select an object / walk to a spot on the ground or on the minimap
  Left drag      turn the camera                    Wheel   zoom
  B              show colliders                     F12     screenshot
  M              mute sound
  P3: 1-4 / wheel tools, E use / bus / talk, Space next line, I inventory, Ctrl+wheel zoom
  Esc            close a window, otherwise the menu (sound, quit)
"""
import json
import copy
import math
import random
import os
import subprocess
import time

import OpenGL
OpenGL.ERROR_CHECKING = False   # PyOpenGL checks glGetError after every call; off = about 2x faster.
                                # Turn it back on (True) while debugging a GL error.
import numpy as np
import pygame
from OpenGL.GL import GL_LINES, GL_RGB, GL_UNSIGNED_BYTE, glReadPixels

from actors import Dog, Player, heading_of
from camera import FollowCamera
from minimap import RANGE, Minimap
from minimap import SIZE as MAP_SIZE
from physics import Ball, mouse_ray, ray_aabb, ray_ground
from renderer import Renderer
from scene import Instance, Scene, SphereModel, load_model
from sound import Sound
from logic.farm import TIRED, Farm
from logic.fishing import ZONE, ReelGame, pick_fish
from logic.economy import Economy
from logic.inventory import Inventory
from logic import shop as shoplib
from logic import report as reportlib
from logic.daycycle import timelapse_hour
from logic.turn import MONTH_DAYS, Calendar, clock_text
from rendering.culling import boxes_of, cull
from rendering.batch import ForestWall, build_batches
from rendering.farm_view import FarmView, build_forest, fence_piece, fit
from rendering.paddy import PaddyModel, SprinklerModel
from rendering.hud import UI_DIR, Hud
from rendering.mountains import MountainRange, MountainRing
from rendering.pixelate import PixelPass
from rendering.sky import Sky
from rendering.sunlight import SunlightMeter
from rendering.critters import Swarm
from rendering.rain import Rain
from rendering.intro import Intro
from rendering.npcs import Npc
from rendering.held import HeadHat, HeldItem
from rendering.water import WATER_Y, lake_shape, make_lake
from rendering.village import build_house, build_plaza, house_box, ring_spot

W, H = 1280, 720
HOTBAR_N = 4                                   # P3: four hotbar slots, filled from the inventory (click or drag)
SCARECROWS = ["scarecrow_1", "scarecrow_2", "scarecrow_3"]
FENCES = ["fence", "fence_gate"]
HIDE = {k for k in os.environ.get("CG_HIDE", "").split(",") if k}   # P3 debug: hide downloaded scenery
CLICK_PIXELS = 5        # a press that moves less than this is a click, not a camera drag


def setup_window():
    pygame.init()
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MAJOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_MINOR_VERSION, 3)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_PROFILE_MASK, pygame.GL_CONTEXT_PROFILE_CORE)
    pygame.display.gl_set_attribute(pygame.GL_CONTEXT_FLAGS, pygame.GL_CONTEXT_FORWARD_COMPATIBLE_FLAG)  # macOS
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLEBUFFERS, 1)
    pygame.display.gl_set_attribute(pygame.GL_MULTISAMPLESAMPLES, 4)
    flags = pygame.OPENGL | pygame.DOUBLEBUF
    if os.environ.get("CG_SHOT") or os.environ.get("CG_REC"):
        flags |= pygame.HIDDEN
    pygame.display.set_mode((W, H), flags, vsync=1)
    if not flags & pygame.HIDDEN:
        pygame.event.set_grab(True)            # P3: keep the mouse inside the game window


def read_frame():
    return glReadPixels(0, 0, W, H, GL_RGB, GL_UNSIGNED_BYTE)


def screenshot(path):
    img = pygame.image.frombytes(read_frame(), (W, H), "RGB", True)   # GL rows start at the bottom
    pygame.image.save(img, path)
    print("saved", path)


def collider_boxes(colliders):
    """Colliders as 3D boxes, for drawing."""
    boxes = []
    for c in colliders:
        h = c[3]
        if c[0] == "box":
            boxes.append((np.array([c[1][0], 0, c[1][1]]), np.array([c[2][0], h, c[2][1]])))
        else:
            (x, z), r = c[1], c[2]
            boxes.append((np.array([x - r, 0, z - r]), np.array([x + r, h, z + r])))
    return boxes


class Game:
    def __init__(self):
        self.scene = scene = Scene()
        self.renderer = Renderer(W, H)
        self.renderer.set_environment(scene.sun)
        d = scene.data
        self.player = Player(scene.make(d["player"]), scene.colliders)
        self.dog = Dog(scene.make(d["dog"]), d["dog"].get("home", d["dog"]["pos"]),
                       d["dog"].get("wanderRadius", 4.0), scene.colliders)
        self.ball = Ball(Instance(SphereModel(Ball.RADIUS, (0.85, 0.08, 0.06))))
        # observers: the player waves back when greeted, the dog chases a thrown ball
        self.dog.on_greet.append(lambda dg: self.player.wave(toward=dg.pos.copy()))
        self.player.on_throw.append(lambda pl: self.dog.ball_thrown(self.ball, pl.pos))
        # sound effects are observers too: they react to the same events
        self.sound = snd = Sound()
        self.player.on_step.append(lambda pl: snd.play("step_" + scene.surface(pl.pos), pl.pos))
        self.player.on_throw.append(lambda pl: snd.play("throw", pl.pos + (0, 1.2, 0)))
        self.ball.on_hit.append(lambda b, kind, v: snd.play("bounce" if kind == "ground" else "wall",
                                                            b.pos, min(1.0, v / 5.0)))
        self.dog.on_bark.append(lambda dg: snd.play("bark", dg.pos + (0, 0.5, 0)))

        self.everything = [scene.ground] + scene.props + [self.player.inst, self.dog.inst, self.ball.inst]
        # P3: village people (farm.json "npcs"): talk, or open a shop window after one line
        self.npcs = [Npc(scene, c) for c in d.get("npcs", [])]
        for n in self.npcs:
            self.everything.append(n.inst)
        self.npc_colliders = {}
        for n in self.npcs:                      # a small circle, moved along when the chief moves
            col = ("circle", np.array([n.pos[0], n.pos[2]]), 0.45, 2.0)
            scene.colliders.append(col)
            self.npc_colliders[n.id] = col
        self.dialog = None                       # P3: {"npc", "lines", "i"} while a conversation is open
        # P3: 박씨's used car in front of his house in the village: buy it from him (logic/shop.py "car"),
        # then E to get in/out, much faster than walking, and T drives to the other area from anywhere
        self.vehicle = None
        self.riding = False
        vc = d.get("vehicle")
        if vc:
            self.vehicle = scene.make(vc)
            self.vehicle_cfg = vc
            self.everything.append(self.vehicle)
            self.vehicle_col = ("circle", np.array([vc["pos"][0], vc["pos"][2]]), 1.6, 1.8)
            scene.colliders.append(self.vehicle_col)
        self.shop_npc = None                     # P3: whose shop window is open
        for inst in self.everything:
            self.renderer.upload(inst.model)
        self.pickable = scene.props + [self.dog.inst]

        self.cam = FollowCamera(yaw=math.radians(d.get("camera", {}).get("yaw", 0)))
        self.cam.target = self.player.pos + (0, 1.4, 0)
        cc = d.get("camera", {})                  # P3: Stardew-like fixed top-down view (farm.json "camera")
        self.cam_fixed = bool(cc.get("fixed"))
        self.zoom_range = tuple(cc.get("zoom", (3.0, 30.0))) if self.cam_fixed else (3.0, 30.0)   # free view: starter range
        if self.cam_fixed:
            self.cam.pitch = math.radians(cc.get("pitch", 55))
            self.cam.dist = cc.get("dist", 16)
            self.cam.fovy = cc.get("fov", 35)    # narrow view: less perspective, no horizon on screen
        self.selected = None        # picked Instance
        self.walk_target = None     # click-to-move goal on the ground
        self.stuck = 0.0
        self.show_boxes = False
        self.minimap = Minimap(W, H)

        # P3: areas and bus (farm.json). The village and the farm are far apart in one world;
        # a bus stop moves the player between them behind a fog fade. Without "areas"
        # (the original scene.json) nothing below changes the starter behaviour.
        self.areas = d.get("areas")              # {"village": {"center": [x, z], "half": [hx, hz]}, ...}
        self.bus_stops = d.get("busStops", {})   # {"village": [x, z], "farm": [x, z]}
        self.area = self.area_of(self.player.pos)
        self.bus_t = None                        # seconds into the bus ride, None when not riding
        self.bus_moved = False
        self.base_fog = self.renderer.fog_density  # starter value, used where an area sets no "fog"
        self.apply_area_fog()
        self.hint = ""                           # interaction hint (HUD and window title)

        # P3: farm tiles, tools and action points (farm.json "farm"), fence and lake
        fc = d.get("farm")
        crops_path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data", "crops.json")
        with open(crops_path, encoding="utf-8") as f:
            crops = json.load(f)                 # P3: rice numbers (from Project 2 config.js)
        with open(os.path.join(os.path.dirname(crops_path), "items.json"), encoding="utf-8") as f:
            self.items = json.load(f)            # P3: item names, prices, starting inventory
        with open(os.path.join(os.path.dirname(crops_path), "shops.json"), encoding="utf-8") as f:
            self.shops = json.load(f)            # P3: what each village shop sells (logic/shop.py)
        self.inventory = Inventory(self.items["start"])
        self.farm = Farm(fc, crops, self.inventory) if fc else None
        if self.farm:
            self.farm.items = self.items["items"]        # P3: scarecrow ranges
        self.held = HeldItem(self.player.inst, self.renderer, UI_DIR, self.cam)   # P3: item in the right hand
        self.hat = HeadHat(self.player.inst, self.renderer).inst                    # P3: straw hat on the head bone
        self.fence_insts = {}                    # P3: edge -> (Instance, colliders), follows farm.fences
        self.lake = None                         # P3: (center, angles, shore radii) for fishing
        self.fishing, self.fish_spot = None, None   # P3: fishing state, where a cast would land
        self.bobber = Instance(SphereModel(0.09, (0.9, 0.15, 0.1)))
        self.fish_inst = Instance(load_model("cube-pets/animal-fish.glb"), (0, -10, 0), 0.0, 0.5)
        self.fish_models = {}                    # P3: fish key -> tinted Instance
        self.renderer.upload(self.bobber.model)
        self.renderer.upload(self.fish_inst.model)
        self.target_edge = None
        self.scare_insts = {}                    # corner -> (Instance, collider)
        self.target_corner = None
        self.farm_view = None
        extra = []
        if self.farm:
            self.farm_view = FarmView(self.farm, scene, self.renderer)
            scene.colliders += self.farm_view.colliders          # tree trunks on wild tiles
            self.sync_fences()                                   # P3: the starting fence is fence pieces too
            if "lake" in fc:                                     # P3: round lake, water shader, shore props
                lake, cols, props = make_lake(fc["lake"], scene)
                self.lake = lake_shape(fc["lake"])
                extra += lake + build_batches(props, (0.0, 0.0), 1, "lakeside")   # props: one static batch
                scene.colliders += cols
        # P3: a dense forest belt along an area's edge, so the walkable limit is something you can see
        for a in (self.areas or {}).values():
            fo = a.get("forest")
            if fo:                               # background only: no collision, no picking, merged once
                trees = build_forest(scene, a["center"], a["half"], fo.get("inner", 5), fo.get("outer", 7),
                                     fo.get("spacing", 4.0), fo.get("keepOut", ()))
                self.forest_insts = build_batches(trees, a["center"], fo.get("chunks", 8))   # static batching
                extra += self.forest_insts
                w = fo.get("wall")
                if w:                            # dark wall behind the last row: nothing shows through
                    out = fo.get("outer", 7)
                    extra.append(Instance(ForestWall(a["center"], (a["half"][0] + out, a["half"][1] + out),
                                                     tuple(w.get("height", (7, 10))), w.get("color", "#2c4a2a"),
                                                     gaps=fo.get("keepOut", ()))))
                self.forest_trees = len(trees)
        # P3: the village (village.json "village"): a round plaza and buildings assembled from Quaternius
        # Medieval Village pieces around it, each building merged into a few meshes (static batching)
        vc = d.get("village")
        self.village_spots = {}                  # building id -> (name, npc spot x, z, heading)
        if vc:
            c = vc["center"]
            extra += build_batches(build_plaza(c, vc.get("plaza", 16)), c, 1, "plaza")
            for b in vc["buildings"]:
                x, z, hd = ring_spot(c, vc.get("ring", 29), b["angle"])
                w, dd = b["size"]
                parts = build_house(x, z, hd, w, dd, b.get("floors", 1), b.get("style", "plaster"),
                                    b.get("chimney", False))
                extra += build_batches(parts, (x, z), 1, b["id"])
                scene.colliders.append(house_box(x, z, hd, w, dd, b.get("floors", 1)))
                front = dd / 2 + 2.5                     # NPC stands in front of the door, on the plaza side
                self.village_spots[b["id"]] = (b["name"], x + math.sin(hd) * front, z + math.cos(hd) * front, hd)
        # P3: distant scenery per area (a ring of low mountains around the farm), one mesh each
        for a in (self.areas or {}).values():
            m = a.get("mountains")
            if isinstance(m, dict):
                extra.append(Instance(MountainRing(m.get("rIn", 110), m.get("rOut", 160),
                                                   tuple(m.get("height", (15, 35))), m.get("gap", 50),
                                                   m.get("gapDir", 90), m.get("color", "#5f7f6a")),
                                      (a["center"][0], 0.0, a["center"][1])))
            for n, r in enumerate(a.get("ranges", [])):  # P3: layered 3D ranges (rendering/mountains.py)
                stops = [(h, tuple(c)) for h, c in r["colors"]] if "colors" in r else None
                extra.append(Instance(MountainRange(r["rIn"], r["rOut"], tuple(r["height"]), r.get("peaks", 7),
                                                    stops, r.get("seed", 3 + n), name=f"mountains-{n}",
                                                    gap=r.get("gap")),
                                      (a["center"][0], 0.0, a["center"][1])))
        for inst in extra:
            self.renderer.upload(inst.model)
        self.everything += extra
        self.ranges = [i for i in extra if hasattr(i.model, "season_images")]   # P3: mountains change color by season
        # P3 (W10): static batching for the village too. The Starter Pack town and the road pieces never move,
        # so they are merged once into a few meshes per material (8 angle chunks, still frustum-culled).
        # The original instances stay in scene.props for collisions and picking; F10 swaps them back to compare.
        self.village_props, self.village_batch, self.village_batching = [], [], False
        if self.areas and "village" in self.areas:
            vp = [i for i in scene.props if i.animator is None and self.area_of(i.pos) == "village"]
            if vp:
                self.village_props = vp
                self.village_batch = build_batches(vp, self.areas["village"]["center"], 8, "village")
                for inst in self.village_batch:
                    self.renderer.upload(inst.model)
                self.set_village_batching(True)

        self.tool = 0                            # P3: selected hotbar slot (0..3)
        self.hotbar = [None] * HOTBAR_N          # P3: item key per slot, the player fills it from the inventory
        self.drag = None                         # P3: item being dragged onto the hotbar
        self.report = None                       # P3: month report on parchment after sleeping (logic/report.py)
        self.menu = None                         # P3: Esc menu {"page": "main" | "sound"}, the game pauses
        self.target_tile = None                  # tile in front of the player
        self.message, self.message_t = "", 0.0   # short result message
        self.tired_t, self.tired_seen = 0.0, False   # P3: "too tired" banner in the middle of the screen (22:00)
        self.swing = None                        # P3: tool work in progress {t, tile, tool, done, k}
        self.debris = []                         # P3: chips that fly off at each strike [[inst, vel, life]]
        self.chip_models = {}                    # P3: tinted chip models (dirt)
        self.shown_minute = None                 # P3: the clock the sky and the HUD show, winds toward farm.minute
        self.calendar = Calendar(3)              # P3: one turn = one month (logic/turn.py)
        self.season_mountains()
        self.economy = Economy(0)                # P3: money and debt; the loan comes from the opening
        with open(os.path.join(os.path.dirname(crops_path), "loans.json"), encoding="utf-8") as f:
            self.loans = json.load(f)            # P3: settlement loans = difficulty (A easy, B normal, C hard)
        self.last_interest = 0
        self.sky = Sky(self.renderer)            # P3: day and night light for the time-lapse
        self.house = d.get("house")              # P3: {"door": [x, z], "reach": m}, E there = sleep a month
        self.sleep = None                        # P3: time-lapse in progress (see start_sleep)
        self.swarm = Swarm(scene, self.renderer)  # P3: caterpillars and sparrows on event days
        self.rain = Rain()                       # P3: heavy rain particles
        # P3: opening (stock crash -> choose a loan -> down from the sky to the bus stop). Esc skips.
        # CG_INTRO=0 starts at the bus stop with loan CG_LOAN (default A), for testing.
        self.intro = None
        if self.farm and os.environ.get("CG_INTRO", "1") != "0":
            self.intro = Intro(self, self.loans)
        else:
            self.economy.take_loan(self.loans["loans"][os.environ.get("CG_LOAN", "A")])
        if self.farm and os.environ.get("CG_EVENTS") == "all":
            self.farm.force_events = True        # test: rain, pests and sparrows every month
            print("CG_EVENTS=all: rain, pests and sparrows every month (test)")
        self.hud = Hud(W, H)
        self.shop_open = False                   # P3: merchant window (E at the merchant)
        self.inv_open = False                    # P3: inventory window (I)
        self.land_open = False                   # P3: the realtor's farm map (click tiles to buy)
        self.land_sel = set()                    # selected tiles (i, j)
        self.land_drag = None                    # P3: rectangle being dragged on the map {a, b, remove}
        self.debug_overlay = False               # P3 debug (F2): tile numbers, position, compass, counts (off in play)
        self.culling = True                      # P3 (F3): view-frustum and shadow culling, for fps comparison
        self.counts = (0, 0, 0)                  # drawn in main pass, shadow pass, candidates
        self.fps = 0.0
        self.pixel = PixelPass(W, H, scale=4)    # P3: pixel-art post-process (F4), from P2 pixel.js
        self.pixel_on = False                    # P3: off by default (F4 turns it on); see commit message
        self.renderer.toon = True                # P3: toon shading (F5)
        # P3 core technique: sunlight per farm tile measured with the shadow map (rendering/sunlight.py)
        self.sun_overlay = False                 # F6: show the measured sunlight on the tiles
        self.meter = None
        fa = (self.areas or {}).get("farm")
        if self.farm and fa:
            self.meter = SunlightMeter(self.renderer, fa["center"], fa["half"])
            self.measure_sunlight()
        # P3 (testing): CG_START=village starts at the village bus stop instead of the farm
        start = os.environ.get("CG_START")
        if start and self.areas and start in self.areas and start != self.area:
            self.teleport_to(start)
            if self.farm:
                self.farm.refill()                   # no bus hour spent at the start

    # -- areas and bus (P3) ------------------------------------------------
    BUS_RADIUS = 3.0        # m, how close to the stop the player must be
    BUS_FADE = 0.6          # s, fog in; the same time again to fog out
    BUS_MINUTES = 60        # P3: the clock moves on while riding
    BUS_FOG = 0.5           # fog density at the darkest moment (the screen is all fog)

    def set_village_batching(self, on):
        """P3 (W10): draw the merged village meshes (on) or the original pieces one by one (off)."""
        ids = {id(i) for i in self.village_props} | {id(i) for i in self.village_batch}
        self.everything = ([i for i in self.everything if id(i) not in ids]
                           + (self.village_batch if on else self.village_props))
        self.village_batching = on
        self.static_ver = getattr(self, "static_ver", 0) + 1     # the cached static list must be rebuilt

    def area_of(self, p):
        if not self.areas:
            return None
        for name, a in self.areas.items():
            if all(abs(p[i] - a["center"][j]) <= a["half"][j] for i, j in ((0, 0), (2, 1))):
                return name
        return None

    def apply_area_fog(self):
        """Each area may set its own fog density ("fog" in farm.json)."""
        a = self.areas.get(self.area) if self.areas and self.area else None
        self.fog_density = a.get("fog", self.base_fog) if a else self.base_fog
        self.renderer.fog_density = self.fog_density

    def in_area(self, inst, margin=10.0):
        """Draw only what is in the current area (the ground is always drawn).
        "margin" in farm.json widens it for distant scenery (the farm's mountains and road)."""
        if not self.areas or inst is self.scene.ground or self.area is None:
            return True
        a = self.areas[self.area]
        margin = a.get("margin", margin)
        # P3: test the world box, not inst.pos: merged meshes (static batches) sit at the origin
        # with their vertices already in world space
        lo, hi = inst.aabb()
        (cx, cz), (hx, hz) = a["center"], a["half"]
        return (lo[0] <= cx + hx + margin and hi[0] >= cx - hx - margin and
                lo[2] <= cz + hz + margin and hi[2] >= cz - hz - margin)

    def near_stop(self):
        stop = self.bus_stops.get(self.area)
        if stop is None:
            return False
        return math.hypot(self.player.pos[0] - stop[0], self.player.pos[2] - stop[1]) < self.BUS_RADIUS

    def near_npc(self):
        """The closest NPC within reach in the current area, or None."""
        best, best_d = None, math.inf
        for n in self.npcs:
            if self.area_of(n.pos) != self.area or not n.near(self.player.pos):
                continue
            dd = math.hypot(self.player.pos[0] - n.pos[0], self.player.pos[2] - n.pos[2])
            if dd < best_d:
                best, best_d = n, dd
        return best

    def remove_collider(self, col):
        """Remove this exact collider. list.remove() compares with ==, and colliders hold numpy arrays:
        comparing two circles raises "truth value of an array is ambiguous", so match by identity."""
        cols = self.scene.colliders
        for i, c in enumerate(cols):
            if c is col:
                del cols[i]
                return

    def near_vehicle(self):
        v = self.vehicle
        if v is None or self.riding or not self.economy.has_car or self.area_of(v.pos) != self.area:   # P3: bought?
            return False
        return math.hypot(self.player.pos[0] - v.pos[0], self.player.pos[2] - v.pos[2]) < 2.6

    # P3: the sedan is about 2.1 m wide and 3.6 m long (car-kit x 1.4): three 1 m circles along it
    CAR_BODY = [(-0.8, 1.0), (0.0, 1.0), (0.8, 1.0)]

    def ride(self, on):
        """P3: get in or out of the car. Driving = faster walking, the car follows the player (who is hidden)."""
        p, v = self.player, self.vehicle
        self.riding = on
        if on:
            self.remove_collider(self.vehicle_col)
            p.inst.pos[0], p.inst.pos[2] = v.pos[0], v.pos[2]
            p.inst.heading = v.heading
            p.WALK, p.SPRINT = self.vehicle_cfg.get("speed", (10.0, 18.0))
            p.body = self.CAR_BODY                  # collide as the car, not as a person
            self.say(f"{self.vehicle_cfg.get('name', '탈것')}에 탔어요 (T: 마을/농장 오가기, Shift: 더 빠르게, E: 내리기)")
        else:
            del p.WALK, p.SPRINT                    # back to the class values (walking)
            p.body = None
            p.inst.pos[0] += math.cos(p.inst.heading) * 2.2   # step out on the driver's side
            p.inst.pos[2] -= math.sin(p.inst.heading) * 2.2
            p.push()                                # not inside a wall or a tree
            self.vehicle_col[1][:] = (v.pos[0], v.pos[2])
            self.scene.colliders.append(self.vehicle_col)
            self.say("내렸어요")
        self.sound.play("select")

    def drive_travel(self):
        """P3: T while driving: go to the other area with the same fog fade as the bus, car included."""
        if not self.riding or self.bus_t is not None or not self.areas or self.area not in self.bus_stops:
            return
        self.bus_t, self.bus_moved = 0.0, False
        self.sound.play("select")

    def start_dialog(self, npc):
        self.player.inst.heading = heading_of(npc.pos - self.player.pos)   # face each other
        npc.face(self.player.pos)
        self.walk_target = None
        lines = npc.next_lines()
        self.dialog = {"npc": npc, "lines": lines, "i": 0, "intro": npc.talks == 1 and bool(npc.intro),
                       "choices": npc.choices()}         # P3: questions to pick after the first line
        self.sound.play("select")

    def asking(self):
        """P3: the dialog is at its last line and waits for a question to be picked."""
        dg = self.dialog
        return dg is not None and dg.get("choices") and dg["i"] == len(dg["lines"]) - 1

    def choose_topic(self, k):
        dg = self.dialog
        if not self.asking() or not 0 <= k < len(dg["choices"]):
            return
        t = dg["choices"][k]
        dg["lines"], dg["i"], dg["choices"] = list(t.get("a") or ["..."]), 0, None
        self.sound.play("select")

    def choice_rects(self):
        """[(x, y, w, h)] of the questions in the dialog box (see draw_dialog)."""
        x, y, w, hh = self.dialog_rect()
        return [(x + 40, y + 86 + 34 * k, w - 80, 30) for k in range(len(self.dialog["choices"]))]

    def dialog_rect(self):
        extra = 34 * len(self.dialog["choices"]) + 10 if self.asking() else 0
        return 140, H - 200 - extra, W - 280, 150 + extra

    def advance_dialog(self):
        dg = self.dialog
        if self.asking():                        # pick a question first (click or number key)
            return
        dg["i"] += 1
        if dg["i"] < len(dg["lines"]):
            return
        self.dialog = None
        npc = dg["npc"]
        npc.inst.heading = npc.home_heading
        if dg["intro"]:                          # the chief goes to the village hall after his welcome
            npc.move_after_intro()
            col = self.npc_colliders.get(npc.id)
            if col is not None:
                col[1][:] = (npc.pos[0], npc.pos[2])
        if npc.role == "shop":                   # shopkeepers open their window after a line
            self.shop_npc = npc
            self.shop_open = True

    def interact(self):
        """E key: bus at a stop > merchant > work on the farm tile in front > wave like the starter did."""
        if self.bus_t is not None or self.sleep is not None or self.intro is not None:
            return
        if self.dialog is not None:              # E: next line
            self.advance_dialog()
            return
        if self.report is not None:              # P3: E closes the month report
            self.report = None
            return
        if self.fishing is not None:             # P3: strike or reel in
            self.fishing_press()
            return
        if self.riding:                          # P3: E while riding = get off
            self.ride(False)
            return
        if self.shop_open or self.land_open:     # E again closes the shop window or the farm map
            self.shop_open = self.land_open = False
            return
        npc = self.near_npc()
        if self.near_vehicle():
            self.ride(True)
        elif self.near_stop():
            self.bus_t, self.bus_moved = 0.0, False
        elif npc is not None:
            self.start_dialog(npc)
        elif self.near_house():
            self.start_sleep()
        elif self.target_corner is not None or self.target_edge is not None:   # P3: E = put up (like a left click)
            self.build(take=False)
        elif self.fish_spot is not None:         # P3: holding the rod at the lake: cast
            self.start_fishing(self.fish_spot)
        elif self.target_tile is not None:
            self.start_swing(self.target_tile, self.held_key() or "")
        else:
            self.player.wave()

    # -- P3: scarecrows and fences go where the mouse points (within BUILD_REACH m of the player) ----------
    BUILD_REACH = 4.5

    def mouse_ground(self):
        """The ground point under the mouse, or None if it is farther than BUILD_REACH from the player."""
        mx, my = pygame.mouse.get_pos()
        o, d = mouse_ray(mx, my, W, H, self.cam.view(), self.cam.proj(W / H))
        t = ray_ground(o, d)
        if t is None:
            return None
        p = o + d * t
        return p if math.hypot(p[0] - self.player.pos[0], p[2] - self.player.pos[2]) <= self.BUILD_REACH else None

    def build(self, take):
        """Left click / E puts a scarecrow or fence up on the empty spot under the mouse,
        right click (take) pulls out the one that is there."""
        if self.target_corner is not None:
            c = self.target_corner
            if (c in self.farm.scarecrows) != take:
                return
            ok, msg, _ = self.farm.place_or_take(c, self.held_scarecrow())
            if ok:
                self.sync_scarecrows()
                for t in self.farm.tiles:                # P3: a new sprinkler waters the dry paddies at once
                    if t.state == "planted":
                        self.farm_view.refresh(t)
                self.sound.play("tool_seed", self.player.pos)
            self.say(msg)
        elif self.target_edge is not None:
            e = self.target_edge
            if (e in self.farm.fences) != take:
                return
            ok, msg = self.farm.place_or_take_fence(e, self.held_key())
            if ok:
                self.sync_fences()
                self.sound.play("tool_hoe", self.player.pos)
            self.say(msg)

    def build_hint(self, ok_msg, there):
        """The farm's 'E: ...' text with the mouse buttons: right click pulls out, left click / E puts up."""
        return ok_msg.replace("E:", "우클릭:") if there else ok_msg.replace("E:", "좌클릭 / E:")

    def near_house(self):
        hs = self.house
        if not hs or self.area not in (None, "farm"):
            return False
        return math.hypot(self.player.pos[0] - hs["door"][0], self.player.pos[2] - hs["door"][1]) < hs.get("reach", 2.5)

    # -- sleeping: a month goes by as a time-lapse seen from the sky (P3) -------------------
    # out (fade to black) -> work (the month is computed while the screen is black)
    # -> in (fade in, sky view) -> days (the date runs 1..30 while the sky turns slowly, one day and night
    #    every 10 days; each event plays on its date; the rice grows a third every 10 days)
    # -> out2 (fade to black, camera back) -> in2 (fade in) -> done
    # What happens in the month is decided in logic/ (farm.advance_month, farm.events);
    # this part only shows it.
    FADE = 0.6              # s
    CHAPTERS = 3            # one slow day and night of the sky for every 10 days of the month
    CHAPTER = 5.6           # s per 10 days (Space: 8x)
    UNITS = 4.0             # animation days per 10 days (rain and animals are timed in these units)
    GROW_FROM = 0.6         # this month's new rice mesh starts at this size and reaches 1
    SKY_VIEW = (34, 26)     # camera pitch (deg) and distance (m) over the paddies (lower and closer)

    def occluders(self):
        """What can shade a tile: everything except the rice itself, the ground and the moving actors."""
        skip = {id(i) for i in (self.scene.ground, self.player.inst, self.dog.inst, self.ball.inst)}
        skip |= {id(n.inst) for n in self.npcs}
        skip |= {id(i) for i in self.farm_view.crop_inst.values()}
        return [i for i in self.everything + self.farm_view.instances() if id(i) not in skip]

    def measure_sunlight(self):
        if self.meter is None:
            return None
        sun = self.meter.measure(self.occluders(), self.farm.tiles)
        print(f"sunlight: {len(sun)} tiles in {self.meter.took:.2f} s, "
              f"min {sun.min():.0%} mean {sun.mean():.0%} max {sun.max():.0%}, "
              f"under 60%: {(sun < 0.6).sum()} tiles")
        return sun

    def pass_month(self):
        """The month itself, without any show (F7 debug uses it too). (old month, grown tiles, events)"""
        self.measure_sunlight()                  # this month's sunlight, just before the rice grows
        changed = self.farm.advance_month() if self.farm else []
        for t in changed:
            self.farm_view.refresh(t)
        if self.farm:
            self.farm.refill()
        self.last_interest = self.economy.month_interest()   # P3: interest is added to the debt
        old = self.calendar.month
        self.calendar.next_month()
        self.season_mountains()                  # P3: autumn leaves / snow on the mountains
        return old, changed, (self.farm.events if self.farm else [])

    SEASON_KEY = {1: "spring", 2: "summer", 3: "autumn", 4: "winter"}

    def season_mountains(self):
        """P3: swap the mountains' texture for the season of the month (spring, summer, autumn leaves, snow)."""
        key = self.SEASON_KEY[self.SEASONS.get(self.calendar.month, (2, ""))[0]]
        for inst in self.ranges:
            img = inst.model.season_images[key]
            for prims in inst.model.meshes:
                for pr in prims:
                    if pr.gpu is not None:
                        pr.gpu["tex"] = self.renderer.texture(img)

    def dry_out(self):
        """P3: after sleeping every planted paddy gets a new random water state (dry / ok / overflowing)."""
        if self.farm:
            for t in self.farm.new_moisture():
                self.farm_view.refresh(t)

    def start_sleep(self):
        self.walk_target, self.shop_open, self.inv_open = None, False, False
        self.sleep = {"phase": "out", "t": 0.0, "drawn": False}
        self.sound.play("select")

    def sleep_alpha(self):
        s = self.sleep
        if s is None:
            return 0.0
        k = min(1.0, s["t"] / self.FADE)
        return {"out": k, "work": 1.0, "in": 1 - k, "days": 0.0, "out2": k, "in2": 1 - k}[s["phase"]]

    def update_sleep(self, dt):
        s = self.sleep
        if s is None:
            return
        if s["phase"] == "work":                     # one black frame is on screen first
            if not s["drawn"]:
                s["drawn"] = True
                return
            t0 = time.time()
            s["month"], s["tiles"], s["events"] = self.pass_month()
            s["fired"] = set()
            s["c"], s["ct"], s["vday"] = 0, 0.0, 0.0                # 10-day part, time in it, animation day
            same = {}
            for e in s["events"]:                                 # an event starts when the date shows its day
                e["start"] = (e["day"] - 1) * self.UNITS / 10 + 0.3 * same.get(e["day"], 0)
                same[e["day"]] = same.get(e["day"], 0) + 1
            s["took"] = time.time() - t0
            for t in s["tiles"]:
                self.farm_view.set_growth(t, self.GROW_FROM)
            c = self.cam                             # remember the player's view, then go up
            s["cam"] = (c.yaw, c.pitch, c.dist, c.target.copy())
            pl = (self.farm.cfg_plots if self.farm else None) or (self.player.pos[0] - 8, self.player.pos[2] - 8,
                                                                  self.player.pos[0] + 8, self.player.pos[2] + 8)
            c.target = np.array([(pl[0] + pl[2]) / 2, 0.0, (pl[1] + pl[3]) / 2])
            c.yaw, c.pitch, c.dist = 0.0, math.radians(self.SKY_VIEW[0]), self.SKY_VIEW[1]
            self.sky.apply(timelapse_hour(0.0))
            s["phase"], s["t"] = "in", 0.0
            return
        fast = 8.0 if s["phase"] == "days" and pygame.key.get_pressed()[pygame.K_SPACE] else 1.0
        s["t"] += dt * fast
        if s["phase"] == "days":
            s["ct"] += dt * fast
            c = s["c"]
            u = min(1.0, s["ct"] / self.CHAPTER)                 # one slow day and night per chapter
            s["vday"] += dt * fast * self.UNITS / self.CHAPTER
            day = s["vday"]
            self.cam.yaw += 0.02 * dt * fast             # a slow turn around the paddies
            night = max(0.0, (u - 0.75) / 0.25)          # rice grows at night
            k = self.GROW_FROM + (1 - self.GROW_FROM) * min(1.0, (c + night) / self.CHAPTERS)
            for t in s["tiles"]:
                self.farm_view.set_growth(t, k)
            for i, e in enumerate(s["events"]):          # show the chapter's events at their time
                if i not in s["fired"] and day >= e["start"]:
                    s["fired"].add(i)
                    self.say(self.event_text(s["month"], e), 3.0)
                    self.play_event(e, day)
            self.swarm.update(day, dt * fast)
            self.rain.update(dt)                         # rain falls at real speed
            self.sky.apply(timelapse_hour(u % 1.0), self.rain.intensity(day))
            if s["ct"] >= self.CHAPTER:                  # the next 10 days
                s["c"], s["ct"] = c + 1, 0.0
                if s["c"] >= self.CHAPTERS:
                    s["phase"], s["t"] = "out2", 0.0
            return
        if s["t"] < self.FADE:
            return
        if s["phase"] == "out":
            s["phase"], s["t"] = "work", 0.0
        elif s["phase"] == "in":
            s["phase"], s["t"] = "days", 0.0
        elif s["phase"] == "out2":                       # back to the player's view
            self.sky.reset()
            self.swarm.clear()
            self.rain.stop()
            self.dry_out()                               # P3: woke up: new water state for each paddy
            for t in s["tiles"]:
                self.farm_view.set_growth(t, 1.0)
            c = self.cam
            c.yaw, c.pitch, c.dist, c.target = s["cam"]
            s["phase"], s["t"] = "in2", 0.0
        elif s["phase"] == "in2":
            self.sleep = None
            n = len(s["tiles"])
            if self.farm and self.farm.report is not None:   # P3: month report on parchment
                rows, one = reportlib.lines(self.farm.report, self.last_interest, self.economy.debt)
                self.report = {"title": f"{s['month']}월 농사 결산", "rows": rows, "verdict": one}
            else:
                self.say(f"{self.calendar.month}월이 되었어요. 이자 {self.last_interest:,}원이 빚에 붙었어요", 3.5)
            print(f"sleep: month computed in {s['took']:.2f} s, {n} rice tiles")

    def play_event(self, e, day):
        """Show one event of the month: animals go to the tiles it hit, or it rains over the paddies."""
        if e["kind"] == "rain":
            self.rain.start(self.cam.target, day)
            return
        by_number = {t.number: t for t in self.farm.tiles}
        tiles = [by_number[n] for n in e["tiles"] if n in by_number]
        c = self.cam.target
        self.swarm.spawn(e["kind"], tiles, day, (c[0], c[2]),
                         self.outside_fence if e["kind"] == "beast_away" else None)

    def outside_fence(self, start, target):
        """P3: where a boar coming from `start` toward `target` stops: just outside the fenced tiles on its way."""
        d = start - target
        d[1] = 0.0
        n = np.linalg.norm(d)
        if n < 1e-6:
            return start
        d /= n
        for s in np.arange(0.0, n, 0.5):                 # walk back from the tile until we leave the fence
            p = target + d * s
            t = self.farm.tile_at(p[0], p[2])
            if t is None or not t.fenced:
                return target + d * min(n, s + 2.0)       # a couple of metres outside it
        return start

    def event_text(self, month, e):
        day = min(MONTH_DAYS, e["day"])
        n = len(e["tiles"])
        if e["kind"] == "rain":
            return f"{month}월 {day}일: 폭우! 벼 {n}칸이 비바람을 맞았어요"
        if e["kind"] == "pest":
            return f"{month}월 {day}일: 병충해! 벼 {n}칸에 벌레가 생겼어요"
        if e["kind"] == "bird":
            return f"{month}월 {day}일: 참새 떼! 벼 {n}칸의 이삭을 쪼아 먹었어요"
        if e["kind"] == "beast":
            return f"{month}월 {day}일: 멧돼지! 울타리 밖 벼 {n}칸을 뜯어 먹었어요"
        if e["kind"] == "beast_away":
            return f"{month}월 {day}일: 멧돼지가 왔다가 울타리에 막혀 돌아갔어요"
        if e["kind"] == "bird_away":
            return f"{month}월 {day}일: 참새 떼가 허수아비에 놀라 대부분 달아났어요"
        return f"{month}월 {day}일: {e['kind']}"

    def focus(self):
        """Center of the shadow map: the player, or the paddies during the time-lapse."""
        if self.sleep is not None and self.sleep["phase"] in ("in", "days", "out2"):
            return self.cam.target
        if self.intro is not None:
            return self.cam.target
        return self.player.pos

    # -- merchant and inventory windows (P3) -----------------------------------------------
    # Buying and selling rules live in logic/economy.py; this part is keys and messages only.
    def current_shop(self):
        sid = self.shop_npc.shop if self.shop_npc else None
        return self.shops.get(sid) if sid else None

    def shop_key(self, k):
        """Number key in a shop window: choose entry k (rules in logic/shop.py and logic/economy.py)."""
        shop = self.current_shop()
        if shop is None:
            return
        debt_before = self.economy.debt
        msg, then = shoplib.choose(shop, k, self.items["items"], self.inventory, self.economy)
        paid_off = debt_before > 0 and self.economy.debt == 0     # P3: the last won of the debt
        if then == "land":
            self.open_land_map()
            return
        if then == "car":                        # P3: the used car is the player's now: close the window
            self.shop_open = False
        if msg is None:
            return
        self.say(msg)
        self.sound.play("select")
        if paid_off:                             # P3: close the window and celebrate (the message says it too)
            self.shop_open = False
            self.start_cheer()

    # -- P3: all debt repaid -> the player turns to the camera, hops three times and nods "yes" ----------------
    CHEER_HOPS, CHEER_HOP_T, CHEER_HOP_H = 3, 0.42, 0.55      # hops, seconds per hop, metres high

    def start_cheer(self):
        p = self.player
        self.cheer = {"t": 0.0, "y": float(p.inst.pos[1]), "hop": -1}
        eye = self.cam.eye
        p.inst.heading = heading_of(np.array([eye[0] - p.pos[0], 0.0, eye[2] - p.pos[2]]))
        p.look_at = None
        p.emote = 1e9                                          # hold our own clips until the cheer ends
        self.say("빚을 다 갚았다!! 이제 이 땅은 온전히 내 거야!", 3.5)

    def update_cheer(self, dt, moving):
        c = getattr(self, "cheer", None)
        if c is None:
            return
        p, hop_end = self.player, self.CHEER_HOPS * self.CHEER_HOP_T
        c["t"] += dt
        t = c["t"]
        if moving or t >= hop_end + 1.6:                        # walking away (or the end) stops it
            p.inst.pos[1] = c["y"]
            p.emote = 0.0
            self.cheer = None
            return
        if t < hop_end:                                        # hops: a parabola per hop, the jump pose in the air
            k, u = int(t / self.CHEER_HOP_T), (t % self.CHEER_HOP_T) / self.CHEER_HOP_T
            p.inst.pos[1] = c["y"] + self.CHEER_HOP_H * 4 * u * (1 - u)
            if k != c["hop"]:
                c["hop"] = k
                if p.anim.has("jump"):
                    p.anim.play("jump", fade=0.05, loop=False, restart=True)
                self.sound.play("bounce", tuple(p.pos), 0.8)
        else:                                                  # landed: nod "yes" twice
            p.inst.pos[1] = c["y"]
            if c["hop"] != "yes":
                c["hop"] = "yes"
                if p.anim.has("emote-yes"):
                    p.anim.play("emote-yes", fade=0.1, loop=True, restart=True)

    # -- the realtor's farm map (P3): a 2D grid of the farm, click tiles to select, Enter to buy ---------
    LAND_CELL = 17

    def open_land_map(self):
        if not self.farm:
            return
        self.shop_open, self.land_open, self.land_sel, self.land_drag = False, True, set(), None

    LAND_PANEL = 220                             # P3: the column right of the map (count, price, buttons)

    def land_rect(self):
        f, c = self.farm, self.LAND_CELL
        w, h = f.cols * c, f.rows * c
        return (W - w - self.LAND_PANEL) / 2, (H - h) / 2 + 10, c

    def land_buttons(self):
        """{"buy" | "close": (x, y, w, h)} in the right column of the map window."""
        x0, y0, c = self.land_rect()
        bx = x0 + self.farm.cols * c + 30
        by = y0 + self.farm.rows * c - 110
        return {"buy": (bx, by, self.LAND_PANEL - 50, 44), "close": (bx, by + 56, self.LAND_PANEL - 50, 44)}

    def land_cell(self, mx, my):
        x0, y0, c = self.land_rect()
        i, j = int((mx - x0) // c), int((my - y0) // c)
        return (i, j) if 0 <= i < self.farm.cols and 0 <= j < self.farm.rows else None

    # P3: mouse on the realtor's map: press on a tile and drag = a rectangle of tiles (added, or taken off the
    # selection when the first tile was already chosen); a click is a 1 x 1 rectangle. The camera never turns here.
    def land_press(self, mx, my):
        for name, (bx, by, bw, bh) in self.land_buttons().items():
            if bx <= mx <= bx + bw and by <= my <= by + bh:
                if name == "buy":
                    self.land_buy()
                else:
                    self.land_open = False
                return
        cell = self.land_cell(mx, my)
        if cell is not None:
            self.land_drag = {"a": cell, "b": cell, "remove": cell in self.land_sel}

    def land_motion(self, mx, my):
        if self.land_drag is not None:
            cell = self.land_cell(mx, my)
            if cell is not None:
                self.land_drag["b"] = cell

    def land_drag_cells(self):
        d = self.land_drag
        (i0, j0), (i1, j1) = d["a"], d["b"]
        return [(i, j) for i in range(min(i0, i1), max(i0, i1) + 1) for j in range(min(j0, j1), max(j0, j1) + 1)
                if self.farm.for_sale(self.farm.grid.get((i, j)))]

    def land_release(self):
        if self.land_drag is None:
            return
        cells = set(self.land_drag_cells())
        if self.land_drag["remove"]:
            self.land_sel -= cells
        else:
            self.land_sel |= cells
        self.land_drag = None
        self.sound.play("select")


    def land_buy(self):
        price = self.shops.get("realtor", {}).get("landPrice", 0)
        tiles = [self.farm.grid[k] for k in self.land_sel]
        ok, cost = self.farm.buy_tiles(tiles, self.economy, price)
        if ok:
            self.say(f"땅 {len(tiles)}칸을 {cost:,}원에 샀어요")
            self.land_sel = set()
        else:
            self.say("고른 칸이 없어요" if not tiles else f"돈이 모자라요 ({cost:,}원 필요)")

    def close_panel(self):
        """Esc: close an open window first. True if something was closed (otherwise Esc opens the menu)."""
        if self.land_open:
            self.land_open = False
            return True
        if self.report is not None:
            self.report = None
            return True
        if self.dialog is not None:               # skip to the end of the conversation
            self.dialog["i"] = len(self.dialog["lines"]) - 1
            self.dialog["choices"] = None
            self.advance_dialog()
            return True
        if self.shop_open or self.inv_open:
            self.shop_open = self.inv_open = False
            return True
        return False

    # -- tool swing (P3): one E press = one swing, the tile changes when the tool lands -------
    # tool -> (character clip, sound role). Planting rules live in logic/farm.py (ACTIONS);
    # this part is only the motion and sound, so either can change without the other.
    SWING = {"sickle": ("attack-melee-right", "tool_sickle"), "pickaxe": ("attack-melee-right", "tool_pickaxe"),
             "hoe": ("attack-melee-right", "tool_hoe"), "seed": ("pick-up", "tool_seed"),
             "watering_can": ("pick-up", "tool_water"), "pesticide": ("pick-up", "tool_water"),
             "stake": ("attack-melee-right", "tool_pickaxe")}
    # P3 work animation: the swing clip is restarted for each strike, chips fly at each hit, the tile changes
    # at the last hit. tool -> (clips in turn, seconds per strike, chips)
    WORK = {"pickaxe": (["attack-melee-right"] * 3, 0.33, "rock"),
            "hoe": (["pick-up"] * 3, 0.36, "dirt"),            # bend down and drag the hoe back (HOE_PULL)
            "sickle": (["attack-melee-right", "attack-melee-left"], 0.42, "grass"),
            "seed": (["pick-up"], 0.5, None),
            "watering_can": (["pick-up"], 0.6, None),
            "pesticide": (["pick-up", "pick-up"], 0.4, "mist"),     # P3: spray twice, a green mist rises
            "stake": (["attack-melee-right"] * 2, 0.33, None)}      # P3: knock the stakes in
    CONTACT = 0.2           # s into a strike when the tool lands
    HOE_PULL = 0.55         # m/s the player steps back while dragging the hoe through the soil
    CHIPS = {"rock": ("Pebble_Round_1", 0.16, None), "dirt": ("Pebble_Square_2", 0.14, (0.55, 0.36, 0.22)),
             "grass": ("Grass_Wispy_Tall", 0.3, None),
             "mist": ("Pebble_Round_1", 0.09, (0.62, 0.86, 0.45))}   # model, width, tint (dirt, mist = tinted pebbles)

    def start_swing(self, tile, tool):
        ok, msg = self.farm.check(tile, tool)
        if not ok:
            self.say(msg)
            return
        if self.swing is not None:
            return
        self.swing = {"t": 0.0, "tile": tile, "tool": tool, "done": False, "k": -1, "patch": None}
        p = self.player
        c = np.array([tile.center[0], 0.0, tile.center[1]])
        p.inst.heading = heading_of(c - p.pos)                # face the tile
        p.look_at = None
        self.walk_target = None

    # -- fishing (P3): hold the rod at the lake, E to cast -> wait -> bite (E) -> reel minigame -> the fish flies out --
    CAST_DIST, CAST_TIME, BITE_TIME, REEL_TIME = 5.0, 0.7, 1.2, 1.0
    FISH_MIN = 15                                # minutes of work per cast

    def lake_r(self, x, z):
        """Distance from the lake center and the shore radius in that direction (None without a lake)."""
        if self.lake is None:
            return None
        (cx, cz), ang, r = self.lake
        a = math.atan2(z - cz, x - cx) % (2 * math.pi)
        f = a / (2 * math.pi) * len(ang)
        i = int(f) % len(ang)
        rr = r[i] + (r[(i + 1) % len(ang)] - r[i]) * (f - int(f))
        return math.hypot(x - cx, z - cz), rr

    def fish_target(self):
        """Where the bobber would land if the player cast now, or None (not at the lake / not facing it)."""
        if self.held_key() != "fishing_rod" or self.lake is None or self.area not in (None, "farm"):
            return None
        p, h = self.player.pos, self.player.inst.heading
        here = self.lake_r(p[0], p[2])
        if here is None or here[0] > here[1] + 3.5:       # not near the shore
            return None
        tx, tz = p[0] + math.sin(h) * self.CAST_DIST, p[2] + math.cos(h) * self.CAST_DIST
        d, rr = self.lake_r(tx, tz)
        return np.array([tx, WATER_Y, tz]) if d < rr - 1.2 else None

    def rod_tip(self):
        held = self.held.instance("fishing_rod", self.items["items"]["fishing_rod"]["held"])
        if held is None:
            return self.player.pos + (0, 1.6, 0)
        return (held.matrix() @ np.array([0.0, 1.8, 0.0, 1.0]))[:3]

    def start_fishing(self, target):
        if self.farm.tired:
            self.say(TIRED)
            return
        self.farm.spend(self.farm.work_cost(self.FISH_MIN))
        p = self.player
        p.inst.heading = heading_of(target - p.pos)
        p.look_at = None
        if p.anim.has("attack-melee-right"):
            p.anim.play("attack-melee-right", fade=0.05, loop=False, restart=True)
        p.emote = 1e9                                     # stand still and keep the pose while fishing
        self.walk_target = None
        self.fishing = {"phase": "cast", "t": 0.0, "target": target, "start": self.rod_tip(),
                        "wait": random.uniform(1.5, 4.0), "game": None, "fish": None}
        self.sound.play("tool_seed", p.pos)

    def stop_fishing(self, msg=None):
        self.fishing = None
        self.player.emote = 0.0
        if msg:
            self.say(msg)

    def fishing_press(self):
        """E while fishing: strike when it bites, otherwise reel in empty."""
        f = self.fishing
        if f["phase"] == "bite":
            key, info = pick_fish(self.items["items"], random, self.farm.minute / 60)
            f.update(phase="game", t=0.0, fish=key, game=ReelGame(info))
            if self.player.anim.has("holding-right"):
                self.player.anim.play("holding-right", fade=0.1)
            self.sound.play("select")
        elif f["phase"] in ("cast", "wait"):
            self.stop_fishing("낚싯줄을 감았다.")

    def update_fishing(self, dt):
        f = self.fishing
        if f is None:
            return
        f["t"] += dt
        ph = f["phase"]
        if ph == "cast" and f["t"] >= self.CAST_TIME:
            f["phase"], f["t"] = "wait", 0.0
            self.sound.play("tool_water", tuple(f["target"]))
            if self.player.anim.has("holding-right"):
                self.player.anim.play("holding-right", fade=0.2)
        elif ph == "wait" and f["t"] >= f["wait"]:
            f["phase"], f["t"] = "bite", 0.0            # no text: a "!" pops up over the rod (draw_bite_mark)
            self.sound.play("select")
        elif ph == "bite" and f["t"] >= self.BITE_TIME:
            self.stop_fishing("놓쳤다... 너무 늦었다.")
        elif ph == "game":
            keys = pygame.key.get_pressed()
            pressed = bool(keys[pygame.K_SPACE]) or bool(pygame.mouse.get_pressed()[0])
            g = f["game"]
            g.update(dt, pressed)
            if g.done == "escape":
                self.stop_fishing("물고기가 도망갔다...")
            elif g.done == "catch":
                f["phase"], f["t"] = "reel", 0.0
                if self.player.anim.has("pick-up"):
                    self.player.anim.play("pick-up", fade=0.05, loop=False, restart=True)
        elif ph == "reel" and f["t"] >= self.REEL_TIME:
            key = f["fish"]
            self.inventory.add(key, 1)
            self.sound.play("select")
            it = self.items["items"][key]
            self.stop_fishing(f"{shoplib.eul(it['name'])} 낚았다! (농협에서 {it['sell']:,}원)")

    def bobber_pos(self):
        """Bobber: flies from the rod tip to the target (parabola), bobs while waiting, dips on a bite,
        then is pulled back to the rod with the fish."""
        f = self.fishing
        tgt = f["target"]
        if f["phase"] == "cast":
            u = min(1.0, f["t"] / self.CAST_TIME)
            p = f["start"] + (tgt - f["start"]) * u
            p[1] += 2.5 * 4 * u * (1 - u)
            return p
        if f["phase"] == "reel":
            u = min(1.0, f["t"] / self.REEL_TIME)
            return tgt + (self.rod_tip() - tgt) * u
        dip = -0.12 if f["phase"] == "bite" and int(f["t"] * 8) % 2 == 0 else 0.0
        if f["phase"] == "game":
            dip = -0.08 + 0.05 * math.sin(f["t"] * 15)
        return tgt + (0.0, 0.05 * math.sin(f["t"] * 3.0) + dip, 0.0)

    def fishing_insts(self):
        f = self.fishing
        if f is None:
            return []
        b = self.bobber_pos()
        self.bobber.pos[:] = b
        out = [self.bobber]
        if f["phase"] == "reel":                          # the fish jumps out in an arc toward the player
            u = min(1.0, f["t"] / self.REEL_TIME)
            p = f["target"] + (self.player.pos + (0, 1.0, 0) - f["target"]) * u
            p[1] += 3.0 * 4 * u * (1 - u)
            inst = self.fish_instance(f["fish"])
            inst.pos[:] = p
            inst.heading = u * 12.0                          # spinning
            out.append(inst)
        return out

    def fish_instance(self, key):
        """P3: the jumping fish: the cube-pets fish model tinted and sized per kind (items.json "fish")."""
        if key not in self.fish_models:
            info = self.items["items"][key]["fish"]
            src = self.fish_inst.model
            m = copy.copy(src)
            m.materials = [dict(mt, color=np.asarray(mt["color"], np.float32) * np.array([*info["tint"], 1.0], np.float32))
                           for mt in src.materials]
            m.meshes = [[copy.copy(pr) for pr in prims] for prims in src.meshes]
            for prims in m.meshes:
                for pr in prims:
                    pr.gpu = None                    # its own color: a separate upload (same vertices)
            self.renderer.upload(m)
            lo, hi = m.bounds
            self.fish_models[key] = Instance(m, (0, -10, 0), 0.0, info["size"] / (hi[1] - lo[1]))
        return self.fish_models[key]

    # P3 sprinkler spray: water keeps flying out of the two nozzles of the turning arm. Each drop leaves the
    # nozzle in the direction the arm pointed WHEN it left and flies a parabola for FLIGHT s, so the drops in
    # the air trace a curving spiral behind the turning arm and keep moving outward (not a rigid line).
    # Drop k of N is at age (t + k/N * FLIGHT) mod FLIGHT; all sprinklers' drops are one GL_LINES call.
    SPRAY_R, SPRAY_UP, SPRAY_TURN = 3.0, 1.1, 2.4      # m reach, m rise, rad/s
    SPRAY_FLIGHT, SPRAY_DROPS = 0.9, 16                 # s in the air, drops per nozzle

    def spray_point(self, head, a, s):
        """Where a drop that left at angle a is after the fraction s (0..1) of its flight."""
        d = np.array([math.cos(a), 0.0, -math.sin(a)])
        return head + d * (self.SPRAY_R * s) + np.array([0.0, self.SPRAY_UP * 4 * s * (1 - s) - head[1] * s * s, 0.0])

    def draw_sprinklers(self, view, proj):
        if not self.farm or self.area not in (None, "farm") or self.sleep is not None:
            return
        sprinklers = [(c, inst) for c, (inst, _) in self.scare_insts.items()
                      if self.items["items"][self.farm.scarecrows[c]]["scarecrow"].get("sprinkler")]
        if not sprinklers:
            return
        t = time.perf_counter()
        segs = []
        for n, (c, inst) in enumerate(sprinklers):
            a0 = t * self.SPRAY_TURN + n * 1.3
            inst.heading = a0                           # the arm turns
            x, z = self.farm.corner_xz(c)
            head = np.array([x, SprinklerModel.HEAD_Y * inst.scale, z])
            for side in (0.0, math.pi):                # two nozzles at the ends of the arm
                tip = head + np.array([math.cos(a0 + side), 0.0, -math.sin(a0 + side)]) * 0.34 * inst.scale
                for k in range(self.SPRAY_DROPS):
                    age = (t + k / self.SPRAY_DROPS * self.SPRAY_FLIGHT + n * 0.37) % self.SPRAY_FLIGHT
                    s = age / self.SPRAY_FLIGHT
                    a = a0 + side - age * self.SPRAY_TURN          # the direction when this drop left
                    ln = 0.05 + 0.04 * (1 - s)                     # drops stretch near the nozzle
                    segs += [self.spray_point(tip, a, s), self.spray_point(tip, a, min(1.0, s + ln))]
        self.renderer.draw_shapes(segs, GL_LINES, view, proj, (0.62, 0.84, 1.0), depth=True)

    def draw_fishing_line(self, view, proj):
        f = self.fishing
        if f is None:
            return
        a, b = self.rod_tip(), self.bobber_pos()
        pts = []
        sag = 0.0 if f["phase"] in ("game", "reel") else 0.6   # tight while reeling, hanging while waiting
        for k in range(13):
            u = k / 12
            q = a + (b - a) * u
            q[1] -= sag * 4 * u * (1 - u)
            pts.append(q)
        segs = [x for i in range(12) for x in (pts[i], pts[i + 1])]
        self.renderer.draw_shapes(segs, GL_LINES, view, proj, (0.92, 0.92, 0.88), depth=True)
        if f["phase"] in ("bite", "game"):                 # splash rings around the bobber
            r = 0.3 + 0.25 * ((f["t"] * 2) % 1)
            ring = [b + (math.cos(t) * r, -0.04, math.sin(t) * r) for t in np.linspace(0, 2 * math.pi, 17)]
            self.renderer.draw_shapes([x for i in range(16) for x in (ring[i], ring[i + 1])], GL_LINES, view, proj,
                                      (0.85, 0.95, 1.0), depth=True)

    def draw_bite_mark(self, view, proj):
        """P3: a bite = a "!" in a speech bubble popping up over the rod tip (no text message)."""
        f = self.fishing
        if f is None or f["phase"] != "bite":
            return
        s = self.world_to_screen(self.rod_tip() + (0, 0.5, 0), view, proj)
        if s is None:
            return
        h = self.hud
        pop = min(1.0, f["t"] / 0.12)                     # quick pop-in, then a small bounce
        size = (30 + 8 * math.sin(f["t"] * 14)) * pop
        x, y = s[0], s[1] - 10 * math.sin(min(1.0, f["t"] * 4) * math.pi)
        self.pixel_disc(x, y, max(2, int(size * 0.75)), (1.0, 0.97, 0.88, 1), (0.3, 0.19, 0.14, 1))
        h.text("!", x, y, max(8, int(size * 1.2)), (0.85, 0.2, 0.12, 1), center=True, middle=True, shadow=False)

    def draw_fishing(self):
        """The reel minigame: a tall bar with the fish and the green zone, and the catch gauge next to it."""
        f = self.fishing
        if f is None or f["phase"] != "game":
            return
        h, g = self.hud, f["game"]
        bx, by, bw, bh = W - 260, H / 2 - 190, 70, 360
        h.nine(self.UI + "Inventory_background.png", bx - 28, by - 50, bw + 110, bh + 100, 5)
        h.text("낚시", bx - 8, by - 36, 20, self.INK, shadow=False)
        h.rect(bx, by, bw, bh, (0.25, 0.45, 0.6, 1))                       # water column
        zy = by + bh * (1 - g.zone_y - ZONE)
        h.rect(bx + 3, zy, bw - 6, bh * ZONE, (0.45, 0.85, 0.35, 0.85 if g.inside() else 0.55))
        icon = self.icon_of(f["fish"])
        fy = by + bh * (1 - g.fish_y) - 24
        if icon:
            h.draw_image(icon, bx + bw / 2 - 24, fy, 1.5)
        else:
            h.rect(bx + bw / 2 - 10, fy + 14, 20, 20, (0.9, 0.6, 0.2, 1))
        gx = bx + bw + 14                                                    # catch gauge
        h.rect(gx, by, 16, bh, (0.2, 0.15, 0.12, 0.6))
        k = g.progress
        h.rect(gx + 2, by + bh * (1 - k) + 2, 12, bh * k - 4, (1 - k, 0.55 + 0.4 * k, 0.25, 1))
        h.text("Space / 클릭: 올리기", bx - 8, by + bh + 14, 15, self.INK, shadow=False)

    def update_swing(self, dt):
        """P3: one work action = a few strikes (WORK); each strike restarts the clip, makes the tool sound and
        throws chips; the farm changes at the last hit. The hoe also grows a tilled patch strike by strike."""
        self.update_debris(dt)
        s = self.swing
        if s is None:
            return
        clips, step, chips = self.WORK.get(s["tool"], (["attack-melee-right"], 0.5, None))
        s["t"] += dt
        k = min(int(s["t"] / step), len(clips) - 1)
        p, tile = self.player, s["tile"]
        spot = (tile.center[0], 0.3, tile.center[1])
        if k != s["k"]:                                       # a new strike: swing again
            s["k"], s["hit"] = k, False
            if p.anim.has(clips[k]):
                p.anim.play(clips[k], fade=0.05, loop=False, restart=True)
                p.emote = step + 0.1
        if s["tool"] == "hoe" and not s["done"]:              # hoeing: step back while the blade scrapes the soil
            back = p.pos - np.array([tile.center[0], 0.0, tile.center[1]])
            back[1] = 0.0
            n = np.linalg.norm(back)
            if n > 1e-6:
                p.inst.pos += back / n * self.HOE_PULL * dt
        if not s["hit"] and s["t"] >= k * step + self.CONTACT:   # the tool lands
            s["hit"] = True
            self.sound.play(self.SWING[s["tool"]][1], spot, volume=0.8 if k < len(clips) - 1 else 1.0)
            if chips:
                self.throw_chips(chips, tile)
            if s["tool"] == "hoe" and k < len(clips) - 1:     # the tilled soil spreads from the far side
                s["patch"] = self.tilled_patch(tile, (k + 1) / len(clips))
            if k == len(clips) - 1 and not s["done"]:
                s["done"] = True
                s["patch"] = None
                ok, msg, _ = self.farm.act(tile, s["tool"])
                if ok:
                    self.farm_view.refresh(tile)
                self.say(msg)
        if s["t"] >= len(clips) * step + 0.1:
            self.swing = None

    def tilled_patch(self, tile, u):
        """P3: the hoe's half-done soil: the tilled paddy mesh scaled u, pushed to the far side of the tile
        (the player drags the hoe from there toward himself)."""
        fv = self.farm_view
        if "tilled" not in fv.paddy:
            fv.paddy["tilled"] = PaddyModel("tilled", self.farm.size)
            self.renderer.upload(fv.paddy["tilled"])
        c = np.array([tile.center[0], 0.0, tile.center[1]])
        to_player = self.player.pos - c
        to_player[1] = 0.0
        d = to_player / (np.linalg.norm(to_player) or 1)
        sc = 0.4 + 0.6 * u
        return Instance(fv.paddy["tilled"], c - d * self.farm.size * (1 - sc) / 2, s=sc)

    def throw_chips(self, kind, tile):
        """P3: 3-4 small chips (pebbles, clods, grass) jump up from the hit spot toward the player and fall."""
        name, width, tint = self.CHIPS[kind]
        p = self.player.pos
        c = np.array([tile.center[0], 0.15, tile.center[1]])
        c += (p - c) * np.array([0.35, 0, 0.35])               # the side of the tile facing the player
        for _ in range(random.randint(3, 4)):
            inst = self.scene.make({"model": "quaternius-nature/" + name + ".gltf", "pos": list(c),
                                    "rotY": random.uniform(0, 360),
                                    "scale": fit(self.scene, "quaternius-nature/" + name + ".gltf", width)})
            if tint is not None:                               # a tinted copy, made once (like fish_instance)
                if kind not in self.chip_models:
                    m = copy.copy(inst.model)
                    m.materials = [dict(mt, color=np.array([*tint, 1.0], np.float32), image=None) for mt in m.materials]
                    m.meshes = [[copy.copy(pr) for pr in prims] for prims in m.meshes]
                    for prims in m.meshes:
                        for pr in prims:
                            pr.gpu = None
                    self.chip_models[kind] = m
                inst.model = self.chip_models[kind]
            self.renderer.upload(inst.model)
            if kind == "mist":                                 # pesticide: little green drops drift up and fall slowly
                vel = np.array([random.uniform(-0.8, 0.8), random.uniform(3.0, 3.8), random.uniform(-0.8, 0.8)])
            elif kind == "dirt":                               # clods are pulled low along the ground toward the player
                d = (p - c) * np.array([1, 0, 1])
                d = d / (np.linalg.norm(d) or 1)
                vel = d * random.uniform(1.2, 2.2) + np.array([random.uniform(-0.6, 0.6), random.uniform(1.0, 1.6),
                                                               random.uniform(-0.6, 0.6)])
            else:
                vel = np.array([random.uniform(-1.6, 1.6), random.uniform(2.2, 3.4), random.uniform(-1.6, 1.6)])
            self.debris.append([inst, vel, 0.7])

    def update_debris(self, dt):
        for d in self.debris:
            inst, vel = d[0], d[1]
            vel[1] -= 9.8 * dt
            inst.pos += vel * dt
            inst.heading += 6 * dt
            d[2] -= dt
        self.debris = [d for d in self.debris if d[2] > 0 and d[0].pos[1] > -0.1]

    def work_insts(self):
        s = self.swing
        return [d[0] for d in self.debris] + ([s["patch"]] if s is not None and s.get("patch") else [])

    def say(self, msg, seconds=1.8):
        if msg == TIRED:                              # P3: shown as the big banner, not the small message
            self.tired_t = 3.5
            return
        self.message, self.message_t = msg, seconds

    def select_tool(self, k):
        self.tool = k % HOTBAR_N

    def holding_scarecrow(self):
        """P3: anything put up on a tile corner: scarecrows and the sprinkler (items.json "scarecrow" block)."""
        return "scarecrow" in self.items["items"].get(self.held_key() or "", {})

    def held_scarecrow(self):
        """The scarecrow in hand, or None if it is not a scarecrow or none is left."""
        key = self.held_key()
        return key if self.holding_scarecrow() and self.inventory.count(key) else None

    def holding_fence(self):
        return self.held_key() in FENCES

    def movers(self):
        """P3: things in self.everything that move (their boxes are computed every frame, not cached)."""
        if not hasattr(self, "_movers"):
            vans = [i for i in self.scene.props if "van" in i.name]        # the bus of the opening and travel
            self._movers = [self.player.inst, self.dog.inst, self.ball.inst] + [n.inst for n in self.npcs] + vans
            if self.vehicle is not None:
                self._movers.append(self.vehicle)
        return self._movers

    def static_scene(self, farm_insts):
        """P3 (W10): what does not move in the current area, with its AABBs as two numpy arrays, made once and
        reused until the area, a farm chunk, a fence or a scarecrow changes. Saves recomputing hundreds of
        boxes (and the area test) every frame."""
        fv = self.farm_view
        key = (self.area, fv.version if fv else 0, fv.batching if fv else None, len(self.fence_insts),
               len(self.scare_insts), self.static_ver)
        if getattr(self, "_static_key", None) != key:
            moving = {id(i) for i in self.movers()}
            crops = {id(i) for i in fv.crop_inst.values()} if fv else set()
            insts = [i for i in self.everything + farm_insts
                     if id(i) not in moving and id(i) not in crops and self.in_area(i)]
            self._static, self._static_boxes, self._static_key = insts, boxes_of(insts), key
        return self._static, self._static_boxes

    def sync_fences(self):
        """P3: fence models and colliders follow farm.fences (logic)."""
        self.static_ver = getattr(self, "static_ver", 0) + 1   # P3: the cached static list must be rebuilt
        for e in list(self.fence_insts):
            if self.farm.fences.get(e) != self.fence_insts[e][2]:
                inst, cols, _ = self.fence_insts.pop(e)
                for c in cols:
                    self.remove_collider(c)
        for e, kind in self.farm.fences.items():
            if e in self.fence_insts:
                continue
            inst, cols = fence_piece(self.scene, *self.farm.edge_xz(e), kind)
            self.renderer.upload(inst.model)
            self.scene.colliders.extend(cols)
            self.fence_insts[e] = (inst, cols, kind)

    def sync_scarecrows(self):
        """P3: scarecrow models and colliders follow farm.scarecrows (logic)."""
        self.static_ver = getattr(self, "static_ver", 0) + 1   # P3: the cached static list must be rebuilt
        for c in list(self.scare_insts):
            if c not in self.farm.scarecrows:
                inst, col = self.scare_insts.pop(c)
                self.remove_collider(col)
        for c, kind in self.farm.scarecrows.items():
            if c in self.scare_insts:
                continue
            sc = self.items["items"][kind]["scarecrow"]
            if sc.get("sprinkler"):                      # P3: the sprinkler is a mesh made in code
                if not hasattr(self, "sprinkler_model"):
                    self.sprinkler_model = SprinklerModel()
                model = self.sprinkler_model
            else:
                model = load_model(sc["model"])
            lo, hi = model.bounds
            k = sc["height"] / (hi[1] - lo[1])
            x, z = self.farm.corner_xz(c)
            inst = Instance(model, (x, -lo[1] * k, z), 180.0, k)
            self.renderer.upload(model)
            col = ("circle", np.array([x, z]), 0.4, sc["height"])
            self.scene.colliders.append(col)
            self.scare_insts[c] = (inst, col)

    def teleport_to(self, area):
        """Move the player, the dog and the ball next to the bus stop of another area."""
        sx, sz = self.bus_stops[area]
        if self.farm:                                # P3: the bus ride takes an hour, the car less
            self.farm.spend(self.vehicle_cfg.get("travelMinutes", 30) if self.riding else self.BUS_MINUTES)
        ax, az = (self.areas.get(area) or {}).get("arrive", (sx, sz + 2.0))   # P3: arrive off the exit zone
        self.player.pos[:] = (ax, 0.0, az)
        if self.riding:                              # P3: the car arrives with the player
            self.vehicle.pos[0], self.vehicle.pos[2] = ax, az
        self.walk_target, self.selected = None, None
        dog = self.dog
        dog.inst.pos[:] = (ax + 1.2, 0.0, az + 0.5)
        dog.home = dog.inst.pos.copy()           # wander here, do not walk back to the old area
        dog.goal, dog.ball, dog.greeted = None, None, True
        dog.set_state("FOLLOW")
        self.ball.hold_at((0.0, -10.0, 0.0))     # hidden, like at the start
        self.area = area
        self.apply_area_fog()                    # the fade continues from the new area's fog
        self.cam.target = self.player.pos + (0, 1.4, 0)   # no smooth follow across 400 m

    def update_bus(self, dt):
        if self.bus_t is None:
            return
        self.bus_t += dt
        k = max(0.0, 1.0 - abs(self.bus_t / self.BUS_FADE - 1.0))   # 0 -> 1 -> 0
        self.renderer.fog_density = self.fog_density + k * self.BUS_FOG
        if self.bus_t >= self.BUS_FADE and not self.bus_moved:
            self.bus_moved = True
            self.teleport_to("farm" if self.area == "village" else "village")
        if self.bus_t >= 2 * self.BUS_FADE:
            self.bus_t = None
            self.renderer.fog_density = self.fog_density

    def keep_in_area(self):
        if self.area is None:
            return
        a = self.areas[self.area]
        p = self.player.pos
        p[0] = float(np.clip(p[0], a["center"][0] - a["half"][0], a["center"][0] + a["half"][0]))
        p[2] = float(np.clip(p[2], a["center"][1] - a["half"][1], a["center"][1] + a["half"][1]))

    # -- input -------------------------------------------------------------
    def click(self, mx, my):
        """Pick the nearest object under the mouse; if it is the ground, walk there."""
        if self.land_open:                            # P3: the map handles its own mouse (land_press)
            return
        if self.report is not None:                   # P3: a click closes the month report
            self.report = None
            return
        if self.dialog is not None:                   # P3: a click anywhere = next line (not a walk)
            if self.asking():                         # or a click on one of the questions
                for k, (cx, cy, cw, ch) in enumerate(self.choice_rects()):
                    if cx <= mx <= cx + cw and cy <= my <= cy + ch:
                        self.choose_topic(k)
                return
            self.advance_dialog()
            return
        if self.shop_open:                            # P3: click a row of the shop window to choose it
            k = self.shop_row_at(mx, my)
            if k is not None:
                self.shop_key(k)
            return
        if self.inv_open and self.inventory_click(mx, my):   # P3: clicks on the inventory grid
            return
        if self.minimap.contains(mx, my):             # a click on the minimap: walk there
            self.walk_target = self.minimap.to_world(mx, my)
            self.stuck = 0.0
            self.sound.play("move")
            return
        if self.target_corner is not None or self.target_edge is not None:   # P3: left click = put up
            self.build(take=False)
            return
        t = self.target_tile                          # P3: left click on a tile the held tool can work = swing
        if t is not None and self.held_key() and self.farm.check(t, self.held_key())[0]:
            self.start_swing(t, self.held_key())
            return
        o, d = mouse_ray(mx, my, W, H, self.cam.view(), self.cam.proj(W / H))
        best, best_t = None, math.inf
        for inst in self.pickable:
            t = ray_aabb(o, d, *inst.aabb())
            if t is not None and t < best_t:
                best, best_t = inst, t
        tg = ray_ground(o, d)
        if tg is not None and tg < best_t:
            self.walk_target = o + d * tg
            self.walk_target[1] = 0.0
            self.stuck = 0.0
            self.selected = None
            self.sound.play("move")
        else:
            self.selected = best
            self.sound.play("select")
        if self.selected is not None:
            print("selected", self.selected.name)

    def throw(self):
        self.player.throw(self.ball, self.cam.forward_xz())

    def move_input(self, keys):
        fwd = self.cam.forward_xz()
        right = np.array([-fwd[2], 0, fwd[0]])
        move = (fwd * (keys[pygame.K_w] - keys[pygame.K_s])
                + right * (keys[pygame.K_d] - keys[pygame.K_a])).astype(float)
        if np.linalg.norm(move) > 0:
            self.walk_target = None                   # keys override click-to-move
        elif self.walk_target is not None:
            move = self.walk_target - self.player.pos
            move[1] = 0
            if np.linalg.norm(move) < 0.2:
                self.walk_target = None
                move[:] = 0
        n = np.linalg.norm(move)
        return move / n if n > 0 else move

    # -- frame -------------------------------------------------------------
    def update(self, dt, move, sprint):
        if (self.bus_t is not None or self.swing is not None or self.shop_open or self.sleep is not None
                or self.intro is not None or self.dialog is not None or self.land_open or self.fishing is not None
                or self.report is not None):
            move = move * 0                           # P3: bus, tool swing, shop window, sleeping, opening, fishing
        before = self.player.pos.copy()
        self.player.update(dt, move, sprint)
        self.update_cheer(dt, bool(np.linalg.norm(move) > 1e-6))   # P3: debt-free celebration
        self.keep_in_area()                           # P3: areas are separate places
        if self.farm and not self.riding and self.sleep is None and self.intro is None and self.bus_t is None:
            step = float(np.hypot(*(self.player.pos - before)[[0, 2]]))
            if step < 3.0:                            # P3: walking makes the clock tick a little (not teleports)
                self.farm.walk(step)
        if self.farm:                                 # P3: 22:00 -> the banner once, again when trying to work
            if self.farm.tired and not self.tired_seen and self.sleep is None:
                self.tired_seen, self.tired_t = True, 3.5
            elif not self.farm.tired:
                self.tired_seen = False
        self.tired_t = max(0.0, self.tired_t - dt)
        if self.riding:                               # P3: the scooter goes where the player goes
            self.vehicle.pos[0], self.vehicle.pos[2] = self.player.pos[0], self.player.pos[2]
            self.vehicle.heading = self.player.inst.heading
        self.update_bus(dt)
        self.update_swing(dt)
        self.update_fishing(dt)
        self.update_sleep(dt)
        if self.intro is not None:
            self.intro.update(dt)
        ex = (self.areas.get(self.area) or {}).get("exit") if self.areas and self.area else None
        if ex and self.bus_t is None and self.sleep is None and ex[0] <= self.player.pos[0] <= ex[2] and ex[1] <= self.player.pos[2] <= ex[3]:
            self.bus_t, self.bus_moved = 0.0, False   # P3: walking to the end of the road = taking the bus
        self.target_tile = self.target_corner = self.target_edge = None
        self.fish_spot = self.fish_target() if self.fishing is None and self.bus_t is None else None
        if self.farm and self.bus_t is None and self.sleep is None and self.area in (None, "farm"):
            if self.holding_scarecrow() or self.holding_fence():   # P3: the spot under the mouse, if near
                p = self.mouse_ground()
                if p is not None and self.holding_scarecrow():     # a scarecrow goes on a corner
                    self.target_corner = self.farm.corner_at(p[0], p[2])
                elif p is not None:                                # a fence goes on an edge between two tiles
                    self.target_edge = self.farm.edge_at(p[0], p[2])
            else:                                 # P3: tools work on the tile under the mouse (or pull out a fence)
                p = self.mouse_ground()
                if p is not None:
                    self.target_corner, self.target_edge = self.farm.removable_at(p[0], p[2])
                    if self.target_corner is None and self.target_edge is None:
                        self.target_tile = self.farm.tile_at(p[0], p[2])
        for n in self.npcs:
            n.update(dt)
        if self.farm and self.sleep is None and self.intro is None:   # P3: the sun follows the clock
            self.sky.apply(self.wind_clock(dt) / 60)  # P3: game clock = sun clock (dark after 18:00)
        chief = next((n for n in self.npcs if n.intro and n.talks == 0), None)
        if (chief is not None and self.intro is None and self.dialog is None and self.sleep is None
                and self.bus_t is None and self.area_of(chief.pos) == self.area):
            self.start_dialog(chief)              # P3: the chief welcomes the player right after the opening
        npc = None if self.bus_t is not None else self.near_npc()
        if (self.shop_open or self.land_open or self.sleep is not None or self.intro is not None
                or self.dialog is not None or self.report is not None):
            self.hint = ""
        elif self.riding:
            other = {"farm": "마을", "village": "농장"}.get(self.area, "")
            self.hint = f"E: 내리기   T: {other}로 가기   (Shift: 더 빠르게)"
        elif self.bus_t is None and self.near_vehicle():
            self.hint = f"E: {self.vehicle_cfg.get('name', '탈것')} 타기"
        elif self.bus_t is None and self.near_stop():
            self.hint = "E: 버스 타기"
        elif npc is not None:
            self.hint = f"E: {npc.name}에게 말 걸기"
        elif self.bus_t is None and self.near_house():
            self.hint = "E: 잠자기 (한 달 지나기)"
        elif self.target_corner is not None:
            self.hint = self.build_hint(self.farm.check_corner(self.target_corner, self.held_scarecrow())[1],
                                        self.target_corner in self.farm.scarecrows)
        elif self.fishing is not None:
            self.hint = ("Space / 클릭을 눌러 초록 칸으로 물고기를 잡아라" if self.fishing["phase"] == "game"
                         else "" if self.fishing["phase"] == "reel" else "E: 챔질 / 낚싯줄 감기")   # same before and at the bite
        elif self.fish_spot is not None:
            self.hint = f"E: 낚싯대 던지기 ({self.farm.work_cost(self.FISH_MIN)}분)" if not self.farm.tired else TIRED
        elif self.target_edge is not None:
            self.hint = self.build_hint(self.farm.check_edge(self.target_edge, self.held_key())[1],
                                        self.target_edge in self.farm.fences)
        elif self.target_tile is not None:
            num = f"[{self.target_tile.number}번] " if self.debug_overlay else ""   # P3: tile numbers only in debug
            self.hint = num + self.farm.check(self.target_tile, self.held_key() or "")[1]
        else:
            self.hint = ""
        self.message_t = max(0.0, self.message_t - dt)
        if self.walk_target is not None:              # blocked by a wall for a while: give up
            moved = np.linalg.norm((self.player.pos - before)[[0, 2]])
            self.stuck = self.stuck + dt if moved < 0.3 * Player.WALK * dt else 0.0
            if self.stuck > 0.6:
                self.walk_target = None
        self.dog.update(dt, self.player.pos)
        self.ball.update(dt, self.scene.colliders)
        if self.sleep is None and self.intro is None:  # P3: the time-lapse and the opening move the camera
            self.cam.follow(self.player.pos, dt)
        # third-person games put the ears on the character and turn them with the camera
        f = self.cam.forward_xz()
        self.sound.listener(self.player.pos + (0, 1.4, 0), np.array([-f[2], 0.0, f[0]]))

    def draw(self):
        view, proj = self.cam.view(), self.cam.proj(W / H)
        farm_insts = self.farm_view.instances() if self.farm_view else []
        hide = HIDE
        if hide and self.farm_view:                   # P3 debug CG_HIDE=grass,rock,tree,forest (screenshots)
            states = {f"wild_{k}" for k in hide}
            farm_insts = [i for key, insts in self.farm_view.by_tile.items()
                          if self.farm.grid[key].state not in states for i in insts]
        statics = farm_insts + [i for i, _ in self.scare_insts.values()]      # P3: scarecrows
        statics = statics + [v[0] for v in self.fence_insts.values()]          # P3: fences
        moving = self.movers() + (list(self.farm_view.crop_inst.values()) if self.farm_view else [])
        moving = moving + self.swarm.instances() + self.fishing_insts() + self.work_insts()   # P3: animals, fish, chips
        if hide:                                      # debug path: no cache
            visible = [i for i in self.everything + farm_insts + moving if self.in_area(i)]
            static, sboxes = [], None
        else:                                         # P3 (W10): static list and boxes cached, movers every frame
            static, sboxes = self.static_scene(statics)
            visible = static + [i for i in moving if self.in_area(i)]
        if "forest" in HIDE:
            forest = {id(i) for i in getattr(self, "forest_insts", ())}
            visible = [i for i in visible if id(i) not in forest]
        if self.intro is not None and self.intro.hide_actors:   # P3: the player arrives with the bus
            gone = (self.player.inst, self.dog.inst, self.ball.inst)
            visible = [i for i in visible if all(i is not g for g in gone)]
        if self.riding or (self.sleep is not None and self.sleep["phase"] in ("work", "in", "days", "out2")):   # P3: car / asleep
            visible = [i for i in visible if i is not self.player.inst]
        elif not (self.intro is not None and self.intro.hide_actors) and self.sleep is None:
            key = self.held_key()                     # P3: the tool / seed / scarecrow in the right hand
            if self.inventory.count(key):
                held = self.held.instance(key, self.items["items"].get(key, {}).get("held"))
                if held is not None:
                    visible.append(held)
            if self.hat is not None:                  # P3: the farmer's straw hat
                visible.append(self.hat)
        shadow = visible
        if self.culling:                              # P3 (W10): view frustum and sun-box culling
            keep = (self.scene.ground,)
            dyn = visible[len(static):]               # movers: boxes this frame; statics: cached boxes
            light = self.renderer.light_view_proj(self.focus())
            if sboxes is not None:
                shadow = cull(static, light, keep, sboxes) + cull(dyn, light, keep)
                visible_main = cull(static, proj @ view, keep, sboxes) + cull(dyn, proj @ view, keep)
            else:
                shadow = cull(visible, light, keep)
                visible_main = cull(visible, proj @ view, keep)
        else:
            visible_main = visible
        shadow = [i for i in shadow if not getattr(i, "no_shadow", False)]   # P3: small plants cast no shadow
        self.counts = (len(visible_main), len(shadow), len(visible))
        if self.pixel_on:                             # P3: the main pass goes to a small framebuffer
            self.pixel.begin(self.renderer)
        self.renderer.render(visible_main, view, proj, self.cam.eye, self.focus(), self.selected,
                             shadow_instances=shadow)
        if self.show_boxes:
            self.renderer.draw_boxes(collider_boxes(self.scene.colliders), view, proj, (1.0, 0.25, 0.2))
        if self.walk_target is not None:
            p = self.walk_target
            self.renderer.draw_boxes([(p - (0.25, 0, 0.25), p + (0.25, 0.05, 0.25))], view, proj, (0.2, 1.0, 0.4))
        c = self.target_corner                        # P3: scarecrow spot and the tiles it would guard
        if c is not None:
            kind = self.farm.scarecrows.get(c) or self.held_key()
            r = self.farm.radius(kind)
            ok = self.farm.check_corner(c, self.held_scarecrow())[0]
            x0, z0 = self.farm.corner_xz((c[0] - r, c[1] - r))
            x1, z1 = self.farm.corner_xz((c[0] + r, c[1] + r))
            x, z = self.farm.corner_xz(c)
            col = (1.0, 0.85, 0.2) if c in self.farm.scarecrows else (0.3, 1.0, 0.4) if ok else (1.0, 0.4, 0.3)
            self.renderer.draw_boxes([(np.array([x0, 0.0, z0]), np.array([x1, 0.1, z1])),
                                      (np.array([x - 0.3, 0.0, z - 0.3]), np.array([x + 0.3, 2.0, z + 0.3]))],
                                     view, proj, col)
        e = self.target_edge                          # P3: the edge a fence would go on (yellow: one is there)
        if e is not None:
            (ex0, ez0), (ex1, ez1) = self.farm.edge_xz(e)
            ok = self.farm.check_edge(e, self.held_key())[0]
            col = (1.0, 0.85, 0.2) if e in self.farm.fences else (0.3, 1.0, 0.4) if ok else (1.0, 0.4, 0.3)
            self.renderer.draw_boxes([(np.array([min(ex0, ex1) - 0.12, 0.0, min(ez0, ez1) - 0.12]),
                                       np.array([max(ex0, ex1) + 0.12, 1.0, max(ez0, ez1) + 0.12]))], view, proj, col)
        t = self.target_tile                          # P3: outline the tile in front of the player
        if t is not None:
            ok = self.farm.check(t, self.held_key() or "")[0]
            x0, z0, x1, z1 = t.bounds()
            self.renderer.draw_boxes([(np.array([x0, 0.0, z0]), np.array([x1, 0.15, z1]))], view, proj,
                                     (0.3, 1.0, 0.4) if ok else (1.0, 0.8, 0.2))
        self.draw_fishing_line(view, proj)
        self.draw_sprinklers(view, proj)              # P3: turning heads and arcs of water            # P3: fishing line and splash rings
        if self.sleep is not None and self.sleep["phase"] == "days":   # P3: rain streaks over the paddies
            self.rain.draw(self.renderer, view, proj, self.sleep["vday"])
        if self.pixel_on:                             # P3: scale up with colour steps and outlines
            self.pixel.end(self.renderer)
        self.minimap.draw(self)                       # minimap (full resolution, after the post-process)
        self.draw_hud(view, proj)                     # P3: 2D HUD, drawn last on top

    def world_to_screen(self, p, view, proj):
        """World point -> window pixels (origin top left), None if behind the camera."""
        c = proj @ view @ np.array([p[0], p[1], p[2], 1.0])
        if c[3] <= 1e-6:
            return None
        return (c[0] / c[3] + 1) / 2 * W, (1 - c[1] / c[3]) / 2 * H

    def draw_sun_overlay(self, view, proj):
        """P3 (F6): measured sunlight on the tiles near the player, red (shade) -> yellow -> green (sun)."""
        h, p = self.hud, self.player.pos
        if not self.farm or self.area not in (None, "farm"):
            return
        for t in self.farm.near(p[0], p[2], 18.0):
            s = self.world_to_screen((t.center[0], 0.4, t.center[1]), view, proj)
            if s is None or not (0 <= s[0] <= W and 0 <= s[1] <= H):
                continue
            v = t.sunlight
            col = (1.0, 0.25 + 0.75 * v / 0.5, 0.2, 1) if v < 0.5 else (1.0 - (v - 0.5) / 0.5 * 0.7, 1.0, 0.3, 1)
            label = f"{v:.0%}"
            w, th = h.text_size(label, 16)
            h.rect(s[0] - w / 2 - 4, s[1] + 10, w + 8, th + 2, (0, 0, 0, 0.55))
            h.text(label, s[0], s[1] + 11, 16, col, center=True)
        h.text("F6: 일조량 표시 (빨강 그늘 -> 초록 양지)", W - 330, H - 34, 16, (1, 1, 0.8, 0.9))

    def draw_debug_overlay(self, view, proj):
        """P3 debug (F2): tile numbers near the player, compass labels, position, draw counts.
        Only for talking about the scene while developing; turn off or remove at the end."""
        h = self.hud
        p = self.player.pos
        if self.farm and self.area in (None, "farm"):
            for t in self.farm.near(p[0], p[2], 14.0):
                cx, cz = t.center
                s = self.world_to_screen((cx, 0.4, cz), view, proj)
                if s is None or not (0 <= s[0] <= W and 0 <= s[1] <= H):
                    continue
                label = str(t.number)
                w, th = h.text_size(label, 18)
                sel = t is self.target_tile
                h.rect(s[0] - w / 2 - 5, s[1] - th / 2 - 2, w + 10, th + 4,
                       (0.9, 0.7, 0.1, 0.85) if sel else (0, 0, 0, 0.5))
                h.text(label, s[0], s[1], 18, (0, 0, 0, 1) if sel else (1, 1, 1, 1),
                       center=True, middle=True, shadow=not sel)
        if self.areas and self.area:                  # compass at the four edges (north is -Z, like the minimap)
            a = self.areas[self.area]
            (cx, cz), (hx, hz) = a["center"], a["half"]
        else:
            (cx, cz), (hx, hz) = (p[0], p[2]), (30, 30)
        for name, (dx, dz) in (("북 N", (0, -hz)), ("남 S", (0, hz)), ("동 E", (hx, 0)), ("서 W", (-hx, 0))):
            s = self.world_to_screen((cx + dx, 2.0, cz + dz), view, proj)
            if s is not None and 0 <= s[0] <= W and 0 <= s[1] <= H:
                h.text(name, s[0], s[1], 22, (1.0, 0.55, 0.55, 1), center=True, middle=True)
        m = self.minimap
        h.text("북 N", m.left + MAP_SIZE / 2, m.top + 4, 16, (1.0, 0.6, 0.6, 1), center=True)
        under = self.farm.tile_at(p[0], p[2]) if self.farm else None
        h.text(f"위치 ({p[0]:.1f}, {p[2]:.1f})" + (f"   발밑 {under.number}번 칸" if under else ""),
               18, H - 34, 16, (1, 1, 1, 0.9))
        main_n, shadow_n, total = self.counts
        bat = "켬" if self.farm_view and self.farm_view.batching else "끔"
        h.text(f"{self.fps:.0f} fps   그리기 {main_n}/{total}, 그림자 {shadow_n}   컬링 {'켬' if self.culling else '끔'} (F3)"
               f"   배칭 {bat} (F10)",
               18, H - 56, 14, (1, 1, 1, 0.75))
        h.text(f"픽셀 {'켬' if self.pixel_on else '끔'} (F4)   툰 {'켬' if self.renderer.toon else '끔'} (F5)"
               f"   F2: 디버그 표시 끄기", 18, H - 76, 14, (1, 1, 1, 0.6))

    def draw_hud(self, view, proj):
        """P3: status panel (top left), hotbar (bottom), hint and message."""
        h = self.hud
        h.begin()
        if self.sleep is not None:                    # P3: time-lapse screen only
            self.draw_sleep()
            h.end()
            return
        if self.intro is not None:                    # P3: opening screens
            self.intro.draw(h, W, H)
            h.end()
            return
        if self.debug_overlay:
            self.draw_debug_overlay(view, proj)
        if self.sun_overlay:
            self.draw_sun_overlay(view, proj)
        x = 16
        if self.farm:                                 # P3: wooden panels (ElvGames 9-slice): clock | month, money, debt
            self.draw_clock(x, 16)
            x += self.CLOCK_W + 6
        self.draw_status(x, 16)
        for k in range(HOTBAR_N):                     # P3: hotbar (ElvGames slots, 20 px x 3.5), filled by the player
            x, y0, sz = self.hotbar_rect(k)
            h.draw_image(self.UI + "Inventory_Slot.png", x - 1, y0 - 1, 3.5)
            if k == self.tool:
                h.draw_image(self.UI + "Inventory_select.png", x - 1, y0 - 1, 3.5)
            h.text(str(k + 1), x + 7, y0 + 4, 14, self.INK, shadow=False)
            key = self.hotbar[k]
            if key is not None and not (self.drag and self.drag.get("from") == k and self.drag["moved"]):
                self.draw_item(key, x - 1, y0 - 1, sz, dim=not self.inventory.count(key))
        y0 = self.hotbar_rect(0)[1]
        if self.hint:                                 # hint above the hotbar
            w, th = h.text_size(self.hint, 20)
            h.rect(W / 2 - w / 2 - 12, y0 - 48, w + 24, th + 10, (0, 0, 0, 0.5))
            h.text(self.hint, W / 2, y0 - 43, 20, center=True)
        self.draw_name_tags(view, proj)
        self.draw_bite_mark(view, proj)               # P3: "!" over the rod when a fish bites
        if self.dialog is not None:
            self.draw_dialog()
        if self.inv_open:
            self.draw_inventory()
        self.draw_fishing()                           # P3: the reel minigame
        self.draw_drag()
        if self.shop_open:
            self.draw_shop()
        if self.land_open:
            self.draw_land_map()
        if self.report is not None:
            self.draw_report()
        if self.menu is not None:
            self.draw_menu()
        if self.message_t > 0:                        # result message, upper middle
            a = min(1.0, self.message_t / 0.4)
            h.text(self.message, W / 2, 110, 26, (1, 1, 0.85, a), center=True)
        if self.tired_t > 0:                          # P3: 22:00, too tired to work
            a = min(1.0, self.tired_t / 0.4)
            w, th = h.text_size(TIRED, 32)
            h.nine(self.UI + "Inventory_background.png", W / 2 - w / 2 - 40, H / 2 - 120, w + 80, th + 56, 6, 3,
                   (1, 1, 1, a))
            h.text(TIRED, W / 2, H / 2 - 92, 32, (self.INK[0], self.INK[1], self.INK[2], a), center=True, shadow=False)
        h.end()


    # P3: windows. Plain rectangles for now; a UI skin later only changes these two functions.
    PANEL = (0.06, 0.09, 0.07, 0.88)
    GOLD = (0.98, 0.78, 0.2, 1.0)
    DIM = (1, 1, 1, 0.35)

    def draw_sleep(self):
        h, s = self.hud, self.sleep
        if s["phase"] == "days":                     # P3: the date runs 1, 2, 3 ... 30
            day = min(MONTH_DAYS, 1 + int(s["vday"] * 10 / self.UNITS))
            h.rect(W / 2 - 120, 18, 240, 52, (0, 0, 0, 0.45))
            h.text(f"{s['month']}월 {day}일", W / 2, 26, 28, center=True)
            h.text("Space: 빨리 감기", W / 2, H - 52, 24, (0, 0, 0, 0.9), center=True, shadow=False)
        if self.message_t > 0:
            a = min(1.0, self.message_t / 0.4)
            h.text(self.message, W / 2, 110, 26, (1, 1, 0.85, a), center=True)
        a = self.sleep_alpha()
        if a > 0:
            h.rect(0, 0, W, H, (0, 0, 0, a))
            if s["phase"] == "work":
                h.text("잠드는 중...", W / 2, H / 2, 26, (1, 1, 1, 0.9), center=True, middle=True)

    # P3 status panels: ElvGames wooden frame (9-slice) with dark ink, like the hotbar and inventory.
    # HUD_K scales both panels (positions, text, icons) together; 0.7 = 70 % of the first layout.
    HUD_K = 0.7
    SEASONS = {3: (1, "봄"), 4: (1, "봄"), 5: (1, "봄"), 6: (2, "여름"), 7: (2, "여름"), 8: (2, "여름"),
               9: (3, "가을"), 10: (3, "가을"), 11: (3, "가을"), 12: (4, "겨울"), 1: (4, "겨울"), 2: (4, "겨울")}
    RED_INK = (0.66, 0.2, 0.16, 1)

    @property
    def CLOCK_W(self):
        return round(196 * self.HUD_K)

    def pixel_disc(self, cx, cy, r, fill, rim):
        """A small pixel-art disc (sun, coin) made of 2 px squares."""
        for iy in range(-r, r + 1, 2):
            for ix in range(-r, r + 1, 2):
                d = math.hypot(ix, iy)
                if d <= r:
                    self.hud.rect(cx + ix - 1, cy + iy - 1, 2, 2, rim if d > r - 3 else fill)

    def hud_panel(self, x, y, w, hh):
        k = self.HUD_K
        self.hud.nine(self.UI + "Inventory_background.png", x, y, w * k, hh * k, 6, max(1, round(3 * k)))

    # P3: time winds forward instead of jumping: the rules use farm.minute at once, the sky, shadows and the
    # HUD clock show shown_minute, which runs after it at 1 hour per 2 s and never takes longer than 2 s.
    WIND_SPEED = 30.0       # game minutes per second (1 hour in 2 s)
    WIND_MAX = 2.0          # s, a bigger jump is wound faster

    def wind_clock(self, dt):
        target = self.farm.minute
        if self.shown_minute is None or target < self.shown_minute:   # a new day (sleep, F9): no rewinding
            self.shown_minute = float(target)
        gap = target - self.shown_minute
        self.shown_minute = min(float(target), self.shown_minute + max(self.WIND_SPEED, gap / self.WIND_MAX) * dt)
        return self.shown_minute

    def draw_clock(self, x, y):
        """P3: the day as a half circle from 6:00 (left) to 22:00 (right): the sun until 18:00, then the moon.
        Orange ticks at 16:00 and 19:00 (work gets slower), red at 22:00 (too tired, go to sleep).
        Numbers are in the 100 % layout and multiplied by HUD_K."""
        h, ink, k = self.hud, self.INK, self.HUD_K
        self.hud_panel(x, y, 196, 172)
        minute = int(self.shown_minute if self.shown_minute is not None else self.farm.minute)   # P3: wound clock
        cx, cy, R = x + 98 * k, y + 104 * k, 68 * k
        dot, tick = max(2, round(4 * k)), max(4, round(8 * k))
        ang = lambda hour: math.pi * (1 - (hour - 6) / 16)  # noqa: E731
        for n in range(65):                                  # the path: day, evening, night
            hr = 6 + n / 4
            a = ang(hr)
            col = (0.78, 0.58, 0.36, 1) if hr <= 18 else (0.55, 0.45, 0.6, 1)
            h.rect(cx + R * math.cos(a) - dot / 2, cy - R * math.sin(a) - dot / 2, dot, dot, col)
        for hr in (6, 9, 12, 15, 16, 18, 19, 22):
            a = ang(hr)
            col = self.RED_INK if hr == 22 else (0.85, 0.5, 0.15, 1) if hr in (16, 19) else ink
            h.rect(cx + R * math.cos(a) - tick / 2, cy - R * math.sin(a) - tick / 2, tick, tick, col)
        a = ang(min(minute / 60, 22))
        tired = self.farm.tired
        if minute < 18 * 60:                                 # the sun
            self.pixel_disc(cx + R * math.cos(a), cy - R * math.sin(a), round(11 * k),
                            (0.99, 0.82, 0.25, 1), (0.8, 0.4, 0.12, 1))
        else:                                                # the moon
            self.pixel_disc(cx + R * math.cos(a), cy - R * math.sin(a), round(10 * k),
                            (0.97, 0.95, 0.8, 1), (0.45, 0.45, 0.6, 1))
        h.text(clock_text(minute), cx, cy + 12 * k, round(24 * k), self.RED_INK if tired else ink,
               center=True, shadow=False)
        small = max(11, round(14 * k))
        h.text("6시", cx - R, cy + 16 * k, small, ink, center=True, shadow=False)
        h.text("22시", cx + R, cy + 16 * k, small, ink, center=True, shadow=False)

    def draw_status(self, x, y):
        """P3: month and season, where the player is, money and debt."""
        h, ink, eco, k = self.hud, self.INK, self.economy, self.HUD_K
        w = 280 * k
        self.hud_panel(x, y, 280, 172)
        n, name = self.SEASONS.get(self.calendar.month, (1, "봄"))
        h.draw_image(f"icons/MV Icons Farm Tools/Individual Icons/season{n}.png", x + 20 * k, y + 20 * k,
                     max(1, round(1.3 * k)))
        h.text(f"{self.calendar.month}월 {name}", x + 72 * k, y + 26 * k, round(26 * k), ink, shadow=False)
        place = {"farm": "농장", "village": "마을"}.get(self.area, "")
        if place:
            ps = max(11, round(16 * k))
            pw, _ = h.text_size(place, ps)
            h.text(place, x + w - 24 * k - pw, y + 34 * k, ps, (0.35, 0.5, 0.25, 1), shadow=False)
        self.pixel_disc(x + 34 * k, y + 94 * k, round(11 * k), (0.93, 0.72, 0.24, 1), (0.6, 0.38, 0.1, 1))   # coin
        h.text(f"{eco.money:,}원", x + 54 * k, y + 80 * k, round(26 * k), ink, shadow=False)
        h.text(f"빚 {eco.debt:,}원", x + 22 * k, y + 116 * k, round(19 * k), self.RED_INK, shadow=False)
        h.text(f"월 이자 {eco.rate * 100:g}%", x + 22 * k, y + 140 * k, max(11, round(15 * k)), self.RED_INK,
               shadow=False)

    LAND_COLORS = {"wild_grass": (0.45, 0.68, 0.35), "wild_rock": (0.55, 0.55, 0.55), "wild_tree": (0.18, 0.42, 0.2),
                   "cleared": (0.72, 0.62, 0.42), "tilled": (0.5, 0.36, 0.22), "planted": (0.4, 0.6, 0.25),
                   "ripe": (0.9, 0.78, 0.3)}

    def draw_land_map(self):
        """P3: the realtor's map. Owned tiles are bright with a gold rim, tiles for sale are dimmed by kind.
        Right column: how many tiles are chosen, what they cost, buy and close buttons."""
        h, f, ink = self.hud, self.farm, self.INK
        x0, y0, c = self.land_rect()
        w, hh = f.cols * c, f.rows * c
        h.nine(self.UI + "Inventory_background.png", x0 - 24, y0 - 64, w + self.LAND_PANEL + 48, hh + 88, 5)
        h.text("공인중개사 / 농장 땅 지도", x0 - 4, y0 - 46, 22, ink, shadow=False)
        h.rect(x0, y0, w, hh, (0.12, 0.1, 0.08, 1))           # yard, lake, road: no tiles
        drag = set(self.land_drag_cells()) if self.land_drag is not None else set()
        for (i, j), t in f.grid.items():
            col = self.LAND_COLORS.get(t.state, (0.5, 0.5, 0.5))
            k = 1.0 if t.owned else 0.45
            x, y = x0 + i * c, y0 + j * c
            h.rect(x + 1, y + 1, c - 2, c - 2, (col[0] * k, col[1] * k, col[2] * k, 1))
            if t.owned:
                h.frame(x, y, c, c, 1, (1, 0.85, 0.3, 0.9))
            chosen = (i, j) in self.land_sel
            if (i, j) in drag:                                  # the rectangle being dragged
                chosen = not self.land_drag["remove"]
            if chosen:
                h.rect(x + 3, y + 3, c - 6, c - 6, (1, 0.9, 0.2, 0.85))
        p = self.player.pos                                     # where the player stands (on the farm)
        if self.area == "farm":
            px, pz = (p[0] - f.ox) / f.size * c, (p[2] - f.oz) / f.size * c
            h.rect(x0 + px - 3, y0 + pz - 3, 6, 6, (1, 0.2, 0.2, 1))
        price = self.shops.get("realtor", {}).get("landPrice", 0)
        n = len(self.land_sel)
        rx = x0 + w + 30
        h.text("선택한 칸", rx, y0 + 6, 18, ink, shadow=False)
        h.text(f"{n}칸", rx, y0 + 32, 30, ink, shadow=False)
        h.text("가격", rx, y0 + 90, 18, ink, shadow=False)
        h.text(f"{n * price:,}원", rx, y0 + 116, 30,
               (0.66, 0.2, 0.16, 1) if n * price > self.economy.money else ink, shadow=False)
        mx, my = pygame.mouse.get_pos()
        for name, (bx, by, bw, bh) in self.land_buttons().items():
            over = bx <= mx <= bx + bw and by <= my <= by + bh
            base = (0.42, 0.62, 0.3) if name == "buy" else (0.55, 0.42, 0.3)
            k = 1.15 if over else 1.0
            h.rect(bx, by, bw, bh, (base[0] * k, base[1] * k, base[2] * k, 1))
            h.text("사기" if name == "buy" else "닫기", bx + bw / 2, by + bh / 2, 20, (1, 1, 1, 1),
                   center=True, middle=True, shadow=False)

    def draw_name_tags(self, view, proj):
        """P3: names above the NPCs near the player."""
        h, p = self.hud, self.player.pos
        for n in self.npcs:
            if self.area_of(n.pos) != self.area or math.hypot(p[0] - n.pos[0], p[2] - n.pos[2]) > 16:
                continue
            s = self.world_to_screen((n.pos[0], 2.7, n.pos[2]), view, proj)
            if s is None or not (0 <= s[0] <= W and 0 <= s[1] <= H):
                continue
            w, th = h.text_size(n.name, 16)
            h.rect(s[0] - w / 2 - 6, s[1] - th - 4, w + 12, th + 6, (0, 0, 0, 0.5))
            h.text(n.name, s[0], s[1] - th - 2, 16, (1, 0.95, 0.75, 1), center=True)

    def draw_dialog(self):
        """P3: conversation box at the bottom: name tag, the current line, how to go on."""
        h, dg = self.hud, self.dialog
        x, y, w, hh = self.dialog_rect()
        h.rect(x, y, w, hh, self.PANEL)
        h.frame(x, y, w, hh, 3, self.GOLD)
        name = dg["npc"].name
        nw, _ = h.text_size(name, 20)
        h.rect(x + 20, y - 18, nw + 24, 34, (0.35, 0.22, 0.1, 0.95))
        h.text(name, x + 32, y - 13, 20, (1, 0.95, 0.75, 1))
        line = dg["lines"][dg["i"]]
        h.text(line, x + 28, y + 44, 21)
        if self.asking():                             # P3: questions to click (or press their number)
            mx, my = pygame.mouse.get_pos()
            for k, (cx, cy, cw, ch) in enumerate(self.choice_rects()):
                over = cx <= mx <= cx + cw and cy <= my <= cy + ch
                if over:
                    h.rect(cx, cy, cw, ch, (1, 0.85, 0.3, 0.2))
                h.text(f"{k + 1}.  {dg['choices'][k]['q']}", cx + 12, cy + 4, 19,
                       (1, 0.92, 0.6, 1) if over else (1, 1, 1, 0.9))
            h.text("클릭 / 숫자: 묻기   Esc: 그만두기", x + w - 300, y + hh - 34, 16, (1, 1, 1, 0.6))
            return
        more = "다음" if dg["i"] + 1 < len(dg["lines"]) else "닫기"
        h.text(f"클릭 / E / Space: {more}   ({dg['i'] + 1}/{len(dg['lines'])})", x + w - 300, y + hh - 34, 16, (1, 1, 1, 0.6))

    # P3: inventory window = an 8 x 4 grid of slots (ElvGames pixel-art UI), click a slot to hold it
    INV_COLS, INV_ROWS, SLOT, SLOT_GAP = 8, 4, 70, 4   # slot = 20 px picture x 3.5, icons 32 px x 2
    INK = (0.30, 0.19, 0.14, 1)                  # dark brown text on the cream UI
    UI = "elv-inventory/"

    def inventory_slots(self):
        """Items the player has, in items.json order (one slot each), then empty slots."""
        keys = [k for k in self.items["items"] if self.inventory.count(k) > 0]
        return (keys + [None] * (self.INV_COLS * self.INV_ROWS))[:self.INV_COLS * self.INV_ROWS]

    def inventory_rect(self):
        c, r, s, g = self.INV_COLS, self.INV_ROWS, self.SLOT, self.SLOT_GAP
        gw, gh = c * (s + g) - g, r * (s + g) - g
        w, hh = gw + 60, gh + 94
        return (W - w) / 2, (H - hh) / 2 - 20, w, hh

    def held_key(self):
        """The inventory key of what is in hand (hotbar)."""
        return self.hotbar[self.tool]

    def inventory_at(self, mx, my):
        """The item key under the mouse in the inventory window, None for an empty slot, False outside the grid."""
        x, y, w, hh = self.inventory_rect()
        s, g = self.SLOT, self.SLOT_GAP
        i, j = int((mx - x - 30) // (s + g)), int((my - y - 64) // (s + g))
        if not (0 <= i < self.INV_COLS and 0 <= j < self.INV_ROWS):
            return False
        return self.inventory_slots()[j * self.INV_COLS + i]

    def hotbar_rect(self, k):
        """(x, y, size) of hotbar slot k."""
        s, gap = 70, 6
        x0 = (W - (HOTBAR_N * s + (HOTBAR_N - 1) * gap)) / 2
        return x0 + k * (s + gap), H - s - 22, s

    def hotbar_at(self, mx, my):
        for k in range(HOTBAR_N):
            x, y, s = self.hotbar_rect(k)
            if x <= mx < x + s and y <= my < y + s:
                return k
        return None

    def register(self, key, slot=None):
        """P3: put an item on the hotbar. slot None (a click in the inventory): the first empty slot,
        or the last slot when all four are full. An item is on the hotbar at most once (moved, not copied)."""
        if key in self.hotbar and slot is None:
            self.tool = self.hotbar.index(key)
        else:
            if slot is None:
                slot = self.hotbar.index(None) if None in self.hotbar else HOTBAR_N - 1
            if key in self.hotbar:                   # dragged onto another slot: swap the two
                old = self.hotbar.index(key)
                self.hotbar[old] = self.hotbar[slot]
            self.hotbar[slot] = key
            self.tool = slot
        self.say(f"{shoplib.eul(self.items['items'][key]['name'])} {self.tool + 1}번 칸에 넣었어요")
        self.sound.play("select")

    def inventory_click(self, mx, my):
        key = self.inventory_at(mx, my)
        if key is False:
            return False
        if key is not None:
            self.register(key)
        return True

    # P3: drag an item from the inventory (or a hotbar slot) onto a hotbar slot.
    # Dropping a hotbar item outside the hotbar while the inventory is open takes it off the hotbar.
    def drag_start(self, mx, my):
        k = self.hotbar_at(mx, my)
        if k is not None:
            self.drag = {"key": self.hotbar[k], "from": k, "moved": False, "pos": (mx, my)}
            return True
        if self.inv_open:
            key = self.inventory_at(mx, my)
            if key is not False:
                self.drag = {"key": key, "from": None, "moved": False, "pos": (mx, my)}
                return True
        return False

    def drag_move(self, mx, my):
        d = self.drag
        if abs(mx - d["pos"][0]) + abs(my - d["pos"][1]) > 6:
            d["moved"] = True
        d["mouse"] = (mx, my)

    def drag_end(self, mx, my):
        d, self.drag = self.drag, None
        if not d["moved"]:                           # a click
            if d["from"] is not None:
                self.tool = d["from"]
            elif d["key"] is not None:
                self.register(d["key"])
            return
        if d["key"] is None:
            return
        k = self.hotbar_at(mx, my)
        if k is not None:
            if d["from"] is not None:                # hotbar -> hotbar: swap
                self.hotbar[d["from"]], self.hotbar[k] = self.hotbar[k], self.hotbar[d["from"]]
                self.tool = k
                self.sound.play("select")
            else:
                self.register(d["key"], k)
        elif d["from"] is not None and self.inv_open:   # hotbar -> back into the inventory window
            self.hotbar[d["from"]] = None
            self.sound.play("select")

    def draw_drag(self):
        d = self.drag
        if d and d["moved"] and d["key"] is not None and "mouse" in d:
            mx, my = d["mouse"]
            self.draw_item(d["key"], mx - 35, my - 35, 70)

    def draw_inventory(self):
        h = self.hud
        x, y, w, hh = self.inventory_rect()
        s, g = self.SLOT, self.SLOT_GAP
        h.nine(self.UI + "Inventory_background.png", x, y, w, hh, 5)
        h.text("인벤토리", x + 30, y + 22, 22, self.INK, shadow=False)
        h.text("I: 닫기", x + w - 100, y + 26, 16, self.INK, shadow=False)
        held = self.held_key()
        slots = self.inventory_slots()
        for n, key in enumerate(slots):
            i, j = n % self.INV_COLS, n // self.INV_COLS
            sx, sy = x + 30 + i * (s + g), y + 64 + j * (s + g)
            h.draw_image(self.UI + "Inventory_Slot.png", sx, sy, 3.5)
            if key is None:
                continue
            self.draw_item(key, sx, sy, s)
            if key == held:
                h.draw_image(self.UI + "Inventory_select.png", sx, sy, 3.5)

    def icon_of(self, key):
        """assets/ui path of an item's icon, or None (then its name is written instead)."""
        rel = self.items["items"].get(key, {}).get("icon")
        return rel if rel and os.path.isfile(os.path.join(UI_DIR, rel)) else None

    def draw_item(self, key, sx, sy, s, dim=False):
        """P3: one item in a slot: its icon (x2) or its name, and the count for things that stack."""
        h, info = self.hud, self.items["items"][key]
        ink = (0.3, 0.19, 0.14, 0.35) if dim else self.INK
        icon = self.icon_of(key)
        if icon:
            h.draw_image(icon, sx + s / 2 - 32, sy + s / 2 - 32, 2, (1, 1, 1, 0.35) if dim else (1, 1, 1, 1))
        else:
            name = info["name"].replace("허수아비", "허수")
            h.text(name, sx + s / 2, sy + s / 2 - 4, 13 if len(name) > 3 else 16, ink, center=True, middle=True,
                   shadow=False)
        if not info.get("tool"):                     # tools are one of a kind: no count
            cnt = str(self.inventory.count(key))
            cw, _ = h.text_size(cnt, 15)
            h.text(cnt, sx + s - cw - 7, sy + s - 23, 15, (0.75, 0.2, 0.1, 1) if cnt == "0" else ink, shadow=False)

    # P3: shop window = cards for things to buy (icon, name, price) + text rows for the rest (sell, repay, loan, map)
    CARD_W, CARD_H, CARD_GAP, CARD_COLS = 118, 146, 10, 4

    def shop_layout(self):
        """(x, y, w, h of the window, [(entry index, "card" | "row", (x, y, w, h))]) for the open shop."""
        shop = self.current_shop()
        entries = shop["entries"] if shop else []
        cards = [n for n, e in enumerate(entries) if e["kind"] in ("buy", "soon")]
        rows = [n for n, e in enumerate(entries) if e["kind"] not in ("buy", "soon")]
        cw, ch, g, nc = self.CARD_W, self.CARD_H, self.CARD_GAP, self.CARD_COLS
        w = nc * cw + (nc - 1) * g + 56
        n_card_rows = (len(cards) + nc - 1) // nc
        hh = 70 + n_card_rows * (ch + g) + len(rows) * 44 + 46
        x, y = (W - w) / 2, (H - hh) / 2 - 30
        out = []
        for m, n in enumerate(cards):
            out.append((n, "card", (x + 28 + (m % nc) * (cw + g), y + 64 + (m // nc) * (ch + g), cw, ch)))
        ry = y + 64 + n_card_rows * (ch + g)
        for m, n in enumerate(rows):
            out.append((n, "row", (x + 20, ry + m * 44, w - 40, 38)))
        return (x, y, w, hh), out

    def shop_row_at(self, mx, my):
        """P3: which entry of the shop window is under the mouse (None if none)."""
        if self.current_shop() is None:
            return None
        for n, _, (x, y, w, hh) in self.shop_layout()[1]:
            if x <= mx <= x + w and y <= my <= y + hh:
                return n
        return None

    def draw_shop(self):
        h, ink = self.hud, self.INK
        shop = self.current_shop()
        if shop is None:
            return
        items, inv, eco = self.items["items"], self.inventory, self.economy
        texts = shoplib.lines(shop, items, inv, eco)
        (x, y, w, hh), layout = self.shop_layout()
        h.nine(self.UI + "Inventory_background.png", x, y, w, hh, 5)
        h.text(shop.get("title", "가게"), x + 28, y + 22, 24, ink, shadow=False)
        money = f"가진 돈 {eco.money:,}원"
        h.text(money, x + w - 28 - h.text_size(money, 17)[0], y + 26, 17, ink, shadow=False)
        hover = self.shop_row_at(*pygame.mouse.get_pos())
        for n, kind, (cx, cy, cw, ch) in layout:
            e = shop["entries"][n]
            text, ok = texts[n]
            if kind == "row":
                h.rect(cx, cy, cw, ch, (0.55, 0.36, 0.2, 0.28 if n == hover and ok else 0.12))
                h.text(text, cx + 14, cy + 9, 18, ink if ok else (0.3, 0.19, 0.14, 0.4), shadow=False)
                continue
            if n == hover and ok:                     # card: slot with the icon, then name and price under it
                h.rect(cx - 4, cy - 4, cw + 8, ch + 8, (0.95, 0.75, 0.3, 0.35))
            sx = cx + (cw - 70) / 2
            h.draw_image(self.UI + "Inventory_Slot.png", sx, cy, 3.5)
            if e["kind"] == "soon":
                h.text("준비 중", cx + cw / 2, cy + 31, 14, (0.3, 0.19, 0.14, 0.45), center=True, shadow=False)
                h.text(e.get("label", "?"), cx + cw / 2, cy + 80, 14, (0.3, 0.19, 0.14, 0.45), center=True,
                       shadow=False)
                continue
            it = items[e["item"]]
            have = inv.count(e["item"]) > 0
            self.draw_item(e["item"], sx, cy, 70, dim=not ok)
            name = it["name"]
            h.text(name, cx + cw / 2, cy + 78, 15 if len(name) <= 5 else 13, ink, center=True, shadow=False)
            cnt = e.get("n", 1)
            price = f"{cnt * it['buy']:,}원" + (f" ({cnt}{it['unit']})" if cnt > 1 else "")
            if e.get("once") and have:
                price = "가지고 있음"
            h.text(price, cx + cw / 2, cy + 100, 15, (0.66, 0.2, 0.16, 1) if not ok and not have else ink,
                   center=True, shadow=False)
        h.text("클릭 / 숫자: 고르기   E / Esc: 닫기", x + 28, y + hh - 34, 14, (0.3, 0.19, 0.14, 0.6),
               shadow=False)


    # -- Esc menu (P3): 소리 / 종료, the game pauses while it is open -------------------------------
    MENU_MAIN = [("resume", "계속하기"), ("sound", "소리"), ("quit", "종료")]
    MENU_SOUND = [("master", "전체 음량"), ("sfx", "효과음"), ("step", "발소리"), ("ui", "버튼 소리")]
    SLIDER_W = 190

    def menu_box(self):
        n = len(self.MENU_MAIN) if self.menu["page"] == "main" else len(self.MENU_SOUND) + 1
        w, hh = 420, 110 + 56 * n
        return (W - w) / 2, (H - hh) / 2, w, hh

    def menu_rows(self):
        """[(key, label, (x, y, w, h))]: buttons on the main page, sliders + 뒤로 on the sound page."""
        x, y, w, hh = self.menu_box()
        items = self.MENU_MAIN if self.menu["page"] == "main" else self.MENU_SOUND + [("back", "뒤로")]
        return [(k, label, (x + 40, y + 84 + 56 * i, w - 80, 44)) for i, (k, label) in enumerate(items)]

    def slider_rect(self, rect):
        rx, ry, rw, rh = rect
        return rx + rw - self.SLIDER_W - 12, ry + rh / 2 - 10, self.SLIDER_W, 20

    def open_menu(self):
        self.menu = {"page": "main"}
        self.walk_target = None
        self.sound.play("select")

    def menu_back(self):
        """Esc in the menu: sound page -> main page -> closed."""
        if self.menu["page"] == "sound":
            self.menu["page"] = "main"
        else:
            self.menu = None

    def menu_choose(self, key):
        """A button: returns "quit" when the game should end."""
        if key == "resume":
            self.menu = None
        elif key == "sound":
            self.menu["page"] = "sound"
        elif key == "back":
            self.menu["page"] = "main"
        elif key == "quit":
            return "quit"
        self.sound.play("select")
        return None

    def menu_press(self, mx, my, drag=False):
        """Mouse in the menu: a button, or a volume slider (click or drag). Returns "quit" to end."""
        if not drag:
            self.menu["slider"] = None
        for key, _, rect in self.menu_rows():
            if key in self.sound.vol:
                sx, sy, sw, sh = self.slider_rect(rect)
                hit = sx - 8 <= mx <= sx + sw + 8 and sy - 14 <= my <= sy + sh + 14
                if (not drag and hit) or (drag and self.menu.get("slider") == key):   # keep the grabbed bar
                    self.menu["slider"] = key
                    self.sound.vol[key] = round(min(max((mx - sx) / sw, 0.0), 1.0), 2)
                    return None
            elif not drag:
                rx, ry, rw, rh = rect
                if rx <= mx <= rx + rw and ry <= my <= ry + rh:
                    return self.menu_choose(key)
        return None

    def draw_menu(self):
        h, ink = self.hud, self.INK
        h.rect(0, 0, W, H, (0, 0, 0, 0.45))
        x, y, w, hh = self.menu_box()
        h.nine(self.UI + "Inventory_background.png", x, y, w, hh, 5)
        title = "메뉴" if self.menu["page"] == "main" else "소리"
        h.text(title, x + w / 2, y + 30, 26, ink, center=True, shadow=False)
        mx, my = pygame.mouse.get_pos()
        for i, (key, label, (rx, ry, rw, rh)) in enumerate(self.menu_rows()):
            if key in self.sound.vol:                         # volume slider row
                h.text(label, rx + 12, ry + 11, 19, ink, shadow=False)
                sx, sy, sw, sh = self.slider_rect((rx, ry, rw, rh))
                v = self.sound.vol[key]
                h.rect(sx, sy, sw, sh, (0.42, 0.28, 0.16, 0.35))
                h.rect(sx, sy, sw * v, sh, (0.55, 0.36, 0.2, 0.9))
                h.rect(sx + sw * v - 4, sy - 5, 8, sh + 10, ink)
                h.text(f"{round(v * 100)}", sx + sw / 2, sy + 1, 15, (1, 0.97, 0.88, 1), center=True)   # on the bar
                continue
            hover = rx <= mx <= rx + rw and ry <= my <= ry + rh
            h.rect(rx, ry, rw, rh, (0.55, 0.36, 0.2, 0.3 if hover else 0.14))
            h.text(f"{i + 1}. {label}" if self.menu["page"] == "main" else label,
                   rx + rw / 2, ry + 11, 20, ink, center=True, shadow=False)
        tip = "Esc: 닫기" if self.menu["page"] == "main" else "막대를 클릭 / 드래그   Esc: 뒤로"
        h.text(tip, x + w / 2, y + hh - 28, 14, (0.3, 0.19, 0.14, 0.6), center=True, shadow=False)

    def draw_report(self):
        """P3: the month report: a parchment sheet, the month's results listed plainly, a one-line verdict last."""
        h, ink, r = self.hud, self.INK, self.report
        w, lh = 520, 32
        hh = 150 + lh * len(r["rows"]) + 70
        x, y = (W - w) / 2, (H - hh) / 2
        h.rect(0, 0, W, H, (0, 0, 0, 0.35))
        h.rect(x + 6, y + 8, w, hh, (0.18, 0.11, 0.05, 0.35))                       # shadow
        h.rect(x, y, w, hh, (0.93, 0.86, 0.68, 1))                                  # parchment
        for k, a in enumerate((0.16, 0.10, 0.05)):                                  # darker, burnt edges
            d = 6 * (k + 1)
            h.rect(x, y, w, d, (0.55, 0.38, 0.18, a))
            h.rect(x, y + hh - d, w, d, (0.55, 0.38, 0.18, a))
            h.rect(x, y, d, hh, (0.55, 0.38, 0.18, a))
            h.rect(x + w - d, y, d, hh, (0.55, 0.38, 0.18, a))
        h.text(r["title"], x + w / 2, y + 34, 26, ink, center=True, shadow=False)
        h.rect(x + 40, y + 78, w - 80, 2, (0.42, 0.28, 0.16, 0.5))
        yy = y + 96
        for left, right in r["rows"]:
            h.text(left, x + 48, yy, 18, ink, shadow=False)
            h.text(right, x + w - 48 - h.text_size(right, 18)[0], yy, 18, ink, shadow=False)
            yy += lh
        yy += 10
        h.rect(x + 40, yy, w - 80, 2, (0.42, 0.28, 0.16, 0.5))
        h.text("한줄 평 : " + r["verdict"], x + 48, yy + 18, 18, ink, shadow=False)
        h.text("클릭 / E: 닫기", x + w / 2, y + hh - 30, 14, (0.3, 0.19, 0.14, 0.6), center=True, shadow=False)


class Demo:
    """CG_DEMO=demo.json plays timed actions (used to record the demo video):
    {"t": 0, "walk": [x, z]}  {"t": 5, "throw": [x, z]}  {"t": 9, "click": [x, y, z]}
    {"t": 12, "cam": [yaw_deg, pitch, dist]}  {"t": 20, "boxes": true}  {"t": 30, "end": true}
    {"t": 25, "mapclick": [x, z]} clicks the minimap where that ground point is drawn"""

    def __init__(self, path, game):
        with open(path, encoding="utf-8") as f:
            self.events = sorted(json.load(f), key=lambda e: e["t"])
        self.game = game
        self.cam_goal = None
        self.done = False

    def step(self, t, dt):
        g = self.game
        while self.events and self.events[0]["t"] <= t:
            e = self.events.pop(0)
            if "walk" in e:
                g.walk_target = np.array([e["walk"][0], 0.0, e["walk"][1]])
                g.stuck = 0.0
            if "throw" in e:
                g.player.throw(g.ball, np.array([e["throw"][0], 0.0, e["throw"][1]]))
            if "click" in e:                           # click where a world point appears on screen
                c = g.cam.proj(W / H) @ g.cam.view() @ np.array([*e["click"], 1.0])
                g.click((c[0] / c[3] + 1) / 2 * W, (1 - c[1] / c[3]) / 2 * H)
            if "mapclick" in e:
                m = g.minimap
                x, z = e["mapclick"]
                c = g.player.pos
                u = (x - c[0] + RANGE) / (2 * RANGE)
                v = (z - c[2] + RANGE) / (2 * RANGE)
                g.click(m.left + u * MAP_SIZE, m.top + v * MAP_SIZE)
            if "cam" in e:
                y, p, r = e["cam"]
                self.cam_goal = (math.radians(y), p, r)
                if e.get("cut"):
                    g.cam.yaw, g.cam.pitch, g.cam.dist = self.cam_goal
            if "boxes" in e:
                g.show_boxes = e["boxes"]
            if e.get("deselect"):
                g.selected = None
            if e.get("end"):
                self.done = True
        if self.cam_goal:                              # ease the camera toward the goal
            k = 1 - math.exp(-2.5 * dt)
            c = g.cam
            c.yaw += ((self.cam_goal[0] - c.yaw + math.pi) % (2 * math.pi) - math.pi) * k
            c.pitch += (self.cam_goal[1] - c.pitch) * k
            c.dist += (self.cam_goal[2] - c.dist) * k


def main():
    setup_window()
    game = Game()
    cam = game.cam
    if os.environ.get("CG_CAM"):
        y, p, r = (float(v) for v in os.environ["CG_CAM"].split(","))
        cam.yaw, cam.pitch, cam.dist = math.radians(y), p, r
    demo = Demo(os.environ["CG_DEMO"], game) if os.environ.get("CG_DEMO") else None
    shot = os.environ.get("CG_SHOT")
    shot_sec = float(os.environ.get("CG_SHOT_SEC", "1.0"))
    rec = None
    if os.environ.get("CG_REC"):           # pipe frames to ffmpeg (30 fps H.264)
        rec = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                                "-s", f"{W}x{H}", "-r", "30", "-i", "-", "-vf", "vflip",
                                "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "21",
                                "-movflags", "+faststart", os.environ["CG_REC"]],
                               stdin=subprocess.PIPE)
    fixed_step = bool(shot or rec)
    if rec:
        game.sound.log = []                 # record sound events, mixed into the video afterwards

    clock = pygame.time.Clock()
    sim_t, fps_t, frame = 0.0, 0.0, 0
    press, dragged = None, 0
    print(__doc__)
    running = True
    while running:
        dt = min(clock.tick(60) / 1000.0, 0.05)
        if fixed_step:
            dt = 1 / 60                     # fixed step so test shots and videos are repeatable
        sim_t += dt
        game.sound.time = sim_t
        for e in pygame.event.get():
            if e.type == pygame.QUIT:
                running = False
            elif e.type == pygame.KEYDOWN and e.key == pygame.K_ESCAPE:
                if game.intro is not None:           # P3: Esc skips the opening
                    game.intro.skip()
                elif game.menu is not None:          # P3: Esc menu: back / close
                    game.menu_back()
                elif not game.close_panel():         # P3: Esc closes a window first, otherwise opens the menu
                    game.open_menu()
            elif game.menu is not None:              # P3: the menu takes the keys and the mouse, the game pauses
                if (e.type == pygame.KEYDOWN and game.menu["page"] == "main"
                        and pygame.K_1 <= e.key < pygame.K_1 + len(game.MENU_MAIN)):
                    running = game.menu_choose(game.MENU_MAIN[e.key - pygame.K_1][0]) != "quit"
                elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                    running = game.menu_press(*e.pos) != "quit"
                elif e.type == pygame.MOUSEMOTION and e.buttons[0]:
                    game.menu_press(*e.pos, drag=True)
                press = None
            elif e.type == pygame.KEYDOWN and game.intro is not None:
                game.intro.on_key(e.key)             # P3: opening (choose a loan)
            elif e.type == pygame.KEYDOWN:
                if e.key == pygame.K_b:
                    game.show_boxes = not game.show_boxes
                elif e.key == pygame.K_f:
                    game.throw()
                elif e.key == pygame.K_t:
                    game.drive_travel()                       # P3: drive to the village / farm
                elif e.key == pygame.K_e:
                    game.interact()                   # P3: bus at a stop, otherwise wave
                elif pygame.K_1 <= e.key <= pygame.K_9 and game.asking():
                    game.choose_topic(e.key - pygame.K_1)     # P3: a question to the chief
                elif pygame.K_1 <= e.key <= pygame.K_9 and game.shop_open:
                    game.shop_key(e.key - pygame.K_1)         # P3: shop window choices
                elif pygame.K_1 <= e.key <= pygame.K_1 + HOTBAR_N - 1:
                    game.select_tool(e.key - pygame.K_1)      # P3: hotbar slots 1-4
                elif e.key in (pygame.K_RETURN, pygame.K_KP_ENTER) and game.land_open:   # P3: buy the tiles
                    game.land_buy()
                elif e.key == pygame.K_SPACE and game.dialog is not None:   # P3: next line
                    game.advance_dialog()
                elif e.key == pygame.K_i:                     # P3: inventory window
                    game.inv_open = not game.inv_open
                elif e.key == pygame.K_F2:                    # P3 debug overlay
                    game.debug_overlay = not game.debug_overlay
                elif e.key == pygame.K_F3:                    # P3: culling on/off (compare fps)
                    game.culling = not game.culling
                elif e.key == pygame.K_F4:                    # P3: pixel-art post-process on/off
                    game.pixel_on = not game.pixel_on
                elif e.key == pygame.K_F10:                   # P3: static batching on/off, farm and village (fps comparison)
                    on = not game.village_batching if game.village_props else not game.farm_view.batching
                    if game.farm_view:
                        game.farm_view.batching = on
                    if game.village_props:
                        game.set_village_batching(on)
                    game.say(f"정적 배칭(농장 덩어리·마을) {'켬' if on else '끔'}")
                elif e.key == pygame.K_F5:                    # P3: toon shading on/off
                    game.renderer.toon = not game.renderer.toon
                elif e.key == pygame.K_F6 and game.meter is not None:   # P3: measured sunlight per tile
                    game.sun_overlay = not game.sun_overlay
                    if game.sun_overlay:
                        sun = game.measure_sunlight()
                        game.say(f"일조량 측정 {game.meter.took:.2f}초: 평균 {sun.mean():.0%}, 최저 {sun.min():.0%}")
                elif e.key == pygame.K_F7 and game.farm and game.sleep is None:      # P3 debug: one month passes (until sleeping exists)
                    t0 = time.time()
                    _, changed, _ = game.pass_month()
                    game.dry_out()
                    game.say(f"디버그: {game.calendar.month}월 (벼 {len(changed)}칸, {time.time() - t0:.1f}초)")
                elif e.key == pygame.K_F8 and game.target_tile is not None:   # P3 debug: sunlight of a tile
                    t = game.target_tile
                    t.sunlight = {1.0: 0.6, 0.6: 0.3}.get(round(t.sunlight, 1), 1.0)
                    game.say(f"디버그: {t.number}번 칸 일조량 {t.sunlight:.0%}")
                elif e.key == pygame.K_F9 and game.farm:      # P3 debug: refill action points
                    game.farm.refill()
                    game.say("디버그: 시계를 6:00으로")
                elif e.key == pygame.K_m:
                    game.sound.toggle_mute()
                elif e.key == pygame.K_F12:
                    screenshot(f"shot_{time.strftime('%H%M%S')}.png")
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1 and game.land_open:
                game.land_press(*e.pos)                      # P3: the realtor's map takes the mouse
                press = None
            elif e.type == pygame.MOUSEMOTION and game.land_open:
                game.land_motion(*e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1 and game.land_open:
                game.land_release()
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 3:   # P3: right click pulls out a fence / scarecrow
                if not (game.shop_open or game.inv_open or game.dialog is not None or game.report is not None):
                    game.build(take=True)
            elif e.type == pygame.MOUSEBUTTONDOWN and e.button == 1:
                press, dragged = e.pos, 0
                if game.drag_start(*e.pos):                  # P3: an item picked up from the hotbar/inventory
                    press = None
            elif e.type == pygame.MOUSEMOTION and game.drag is not None:
                game.drag_move(*e.pos)
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1 and game.drag is not None:
                game.drag_end(*e.pos)
            elif e.type == pygame.MOUSEMOTION and e.buttons[0]:
                dragged += abs(e.rel[0]) + abs(e.rel[1])
                if dragged >= CLICK_PIXELS:
                    if not game.cam_fixed:                     # P3: fixed top-down view does not turn
                        cam.rotate(*e.rel)
            elif e.type == pygame.MOUSEBUTTONUP and e.button == 1:
                if press is not None and dragged < CLICK_PIXELS:
                    game.click(*e.pos)
                press = None
            elif e.type == pygame.MOUSEWHEEL:
                if pygame.key.get_mods() & pygame.KMOD_CTRL:   # P3: Ctrl + wheel zooms
                    cam.zoom(e.y)
                    cam.dist = min(max(cam.dist, game.zoom_range[0]), game.zoom_range[1])   # P3: keep it close
                elif not game.shop_open:                       # P3: wheel changes the tool
                    game.select_tool(game.tool - e.y)

        game.fps = clock.get_fps()
        keys = pygame.key.get_pressed()
        if demo:
            demo.step(sim_t, dt)
            running = running and not demo.done
        if game.menu is None:                    # P3: the Esc menu pauses the game
            game.update(dt, game.move_input(keys), keys[pygame.K_LSHIFT] or keys[pygame.K_RSHIFT])
        game.draw()

        if rec and frame % 2 == 0:
            rec.stdin.write(read_frame())
        frame += 1
        if shot and sim_t >= shot_sec:
            screenshot(shot)
            print("dog state:", game.dog.state, "dog pos:", np.round(game.dog.pos, 2))
            running = False
        pygame.display.flip()

        fps_t += dt
        if fps_t > 0.5:
            fps_t = 0
            sel = f"  |  selected: {game.selected.name}" if game.selected else ""
            where = f"  |  {game.area}" if game.area else ""
            hint = f"  |  {game.hint}" if game.hint else ""
            pygame.display.set_caption(f"P3 Starter  |  {clock.get_fps():.0f} fps  |  dog: {game.dog.state}{sel}{where}{hint}")
    if rec:
        rec.stdin.close()
        rec.wait()
        # mix the logged sound events and put them into the video
        wav = os.environ["CG_REC"] + ".wav"
        game.sound.write_mix(wav, sim_t)
        tmp = os.environ["CG_REC"] + ".tmp.mp4"
        os.replace(os.environ["CG_REC"], tmp)
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", tmp, "-i", wav, "-c:v", "copy",
                        "-af", "loudnorm=I=-20:TP=-1.5:LRA=11", "-ar", "44100", "-c:a", "aac", "-b:a", "160k", "-shortest", "-movflags", "+faststart",
                        os.environ["CG_REC"]], check=True)
        os.remove(tmp)
    pygame.quit()


if __name__ == "__main__":
    main()
