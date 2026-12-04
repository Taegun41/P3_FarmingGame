"""농장 칸: 야생 땅을 도구로 정리하고 경작해서 모를 심는다 (P3).

칸 상태:
    wild_grass --낫(1)--------------> cleared --괭이(1)--> tilled --볍씨(1)--> planted (물 상태: 부족/정상/과다)
    wild_rock  --곡괭이(1) x 2번 친다--^
    wild_tree  (지금은 벨 수 없음. 도끼와 그늘 제거는 Should)

농장 구역 전체를 4 m 격자로 덮고, 제외 영역(호수, 도로, 울타리 안 마당)에는 칸이 없다.
울타리 안 논(plots)은 처음부터 정리돼 있고 fenced = True (야생 동물 로직에서 안전한 칸).
모심기는 볍씨 1개를 쓰고, 심은 논은 잘 때마다 물뿌리개로 물을 줘야 자란다(물을 안 준 칸은 그달 자라지 않고,
자고 일어나면 물이 마른다. 스프링클러는 추후).  수확한 정상 이삭은 벼로 인벤토리에 들어간다(logic/inventory.py).
행동마다 시간이 흐른다(행동력 대신 시계): 하루 6:00~22:00, 걸어도 아주 조금씩 흐른다(WALK_M).
저녁에는 농사일이 더디다(16시부터 1.5배, 19시부터 2배 시간, work_cost). 22:00이 되면 너무 피곤해서 농사일만
막히고(거래·이동은 됨), 잠들면 다시 6:00.
칸 찾기는 균일 격자(W10): 칸 번호 = floor((x - 원점) / 칸 크기), O(1).
이 모듈은 OpenGL과 pygame을 모른다.
"""
import math
import random
from collections import deque

from logic.lsystem import RIPE_STAGE, STAGES, RiceCrop
from logic.turn import DAY_START, TIRED_STEPS, WORK_END, clock_text

WILD_GRASS, WILD_ROCK, WILD_TREE = "wild_grass", "wild_rock", "wild_tree"
CLEARED, TILLED, PLANTED, RIPE = "cleared", "tilled", "planted", "ripe"

TOOLS = [("sickle", "낫"), ("pickaxe", "곡괭이"), ("hoe", "괭이"), ("seed", "볍씨"),
         ("watering_can", "물뿌리개")]                 # 핫바 순서
WATER_MIN = 15                                       # 물 주기에 드는 시간(분)
CARE_MIN = 10                                        # 농약 치기, 지지대 세우기에 드는 시간(분)
# P3 대비 (P2 L-시스템의 pest_prep, rain_prep 스위치를 켠다): 확률은 crops.json pestPrepared, lodgePrepared
CARE = {"pesticide": ("농약", "농약 치기", "농협", "sprayed", "이번 달은 이미 농약을 쳤다."),
        "stake": ("지지대", "지지대 세우기", "고물상", "staked", "지지대가 이미 서 있다.")}

# 논의 물 상태 (P3): 모를 심으면 부족에서 시작하고, 물을 줄 때마다 한 칸 오른다(과다가 끝).
# 잘 때의 상태로 그달 결과가 정해지고, 깨어나면 칸마다 새 상태가 무작위로 정해진다(폭우 뒤엔 물이 많은 쪽으로).
#   부족: 자라지 않고 잎이 시든다, 두 달 연속이면 말라 죽는다 / 정상: 자란다 / 과다: 성장만 멈춘다
# 플레이어에게는 글자가 아니라 논 모습(rendering/paddy.py)으로만 보인다.
DRY, OK, WET = 0, 1, 2
MOIST_ODDS = (0.45, 0.35, 0.20)                      # 다음 달 상태 확률: 부족, 정상, 과다
MOIST_ODDS_RAIN = (0.15, 0.45, 0.40)                 # 폭우가 온 달 뒤
TIRED = "너무 피곤하다... 이제 들어가서 쉬자."             # 22:00 이후 농사일을 하려 할 때
TOOL_NAME = dict(TOOLS)
TOOL_SLOT = {k: n + 1 for n, (k, _) in enumerate(TOOLS)}

# 칸 상태 -> (필요한 도구, 다음 상태, 한 번에 걸리는 시간(분), 동작 이름, 쳐야 하는 횟수)
# 심는 방식·횟수·비용을 바꾸려면 이 표만 고치면 된다(동작·소리 연출은 main.py가 따로 맡음).
ACTIONS = {
    WILD_GRASS: ("sickle", CLEARED, 20, "풀 베기", 1),
    WILD_ROCK: ("pickaxe", CLEARED, 30, "돌 깨기", 1),     # P3: 곡괭이 연출(세 번 내리치기) 한 번에 깨진다
    CLEARED: ("hoe", TILLED, 20, "땅 갈기", 1),
    TILLED: ("seed", PLANTED, 15, "모 심기", 1),
    RIPE: ("sickle", TILLED, 20, "벼 베기", 1),        # 수확하면 다시 갈아 둔 논
}

LOOK = {WILD_GRASS: "풀이 무성하다...", WILD_ROCK: "돌이 박혀 있다...", CLEARED: "평평한 땅이다...",
        TILLED: "잘 갈아 놨다...", RIPE: "벼가 누렇게 익었다!"}     # P3: 독백 (도구가 맞지 않을 때)
STATE_NAME = {WILD_GRASS: "풀숲", WILD_ROCK: "돌밭", WILD_TREE: "나무", CLEARED: "정리된 땅",
              TILLED: "갈아 둔 논", PLANTED: "모를 심은 논", RIPE: "익은 벼"}


def josa(word, with_final="이", without_final="가"):
    """받침이 있으면 '이', 없으면 '가' (낫이, 괭이가)."""
    c = ord(word[-1]) - 0xAC00
    return with_final if 0 <= c < 11172 and c % 28 else without_final


def inside(rect, x, z):
    return rect[0] <= x <= rect[2] and rect[1] <= z <= rect[3]


class Tile:
    def __init__(self, i, j, state, x0, z0, size, cols, fenced=False):
        self.i, self.j = i, j              # 열(x 방향), 행(z 방향)
        self.number = j * cols + i + 1     # 1번부터: 북쪽 줄부터 서 -> 동 (지시용 번호)
        self.state = state
        self.x0, self.z0, self.size = x0, z0, size
        self.fenced = fenced               # 울타리 안 (야생 동물로부터 안전)
        self.owned = fenced                # 내 땅인가: 처음엔 울타리 안 논만, 나머지는 공인중개사에게 산다
        self.progress = 0                  # 여러 번 쳐야 하는 칸에서 지금까지 친 횟수
        self.crop = None                   # 심은 벼 (logic.lsystem.RiceCrop)
        self.moist = DRY                   # 논의 물 상태 (모 심은 논만): DRY 부족 / OK 정상 / WET 과다
        self.dry_streak = 0                # 부족인 채로 넘긴 달 수 (2가 되면 벼가 말라 죽는다)
        self.sprayed = False               # P3: 이번 달 농약을 쳤나 (병충해 대비, 자고 나면 다시)
        self.staked = False                # P3: 지지대를 세웠나 (폭우 대비, 수확할 때까지)
        self.sunlight = 1.0                # 이번 달 일조량 0~1 (3·4단계에서 shadow map으로 측정, 지금은 F8로 시험)

    @property
    def center(self):
        return (self.x0 + self.size / 2, self.z0 + self.size / 2)

    def bounds(self):
        return self.x0, self.z0, self.x0 + self.size, self.z0 + self.size


class Farm:
    AP_MAX = WORK_END - DAY_START      # 하루에 쓸 수 있는 분 (ap = 22:00까지 남은 분)
    WALK_M = 10.0      # m, 이만큼 걸으면 1분이 흐른다 (걷기 2.2 m/s -> 약 4.5초에 1분)
    REACH = 1.6        # m, 플레이어 앞 이만큼 떨어진 점이 든 칸을 대상으로

    def __init__(self, cfg, crops=None, inventory=None):
        """crops = data/crops.json (벼 수치). inventory = logic.inventory.Inventory (볍씨·벼). cfg = farm.json의 "farm":
        origin, tile, cols, rows: 격자 / plots: 처음부터 정리된 논 [x0, z0, x1, z1]
        houseLot: 울타리 안에서 칸을 두지 않는 집터들 / yardWild: 울타리 안 마당의 [x, z, "tree"|"rock"|"grass"]
        fence: 울타리 [x0, z0, x1, z1] (그 안에서 plots 밖은 마당이라 칸 없음)
        exclude: 칸을 두지 않을 사각형들 (호수, 도로) / lake도 자동으로 제외
        wild: {"grass": 0.55, "rock": 0.30, "tree": 0.15} / noTreeNear: [[x, z, r], ...]"""
        self.ox, self.oz = cfg["origin"]
        self.size = float(cfg.get("tile", 4))
        self.cols, self.rows = int(cfg["cols"]), int(cfg["rows"])
        plots, fence = cfg.get("plots"), cfg.get("fence")
        self.cfg_plots = plots                             # 타임랩스 카메라가 내려다볼 곳
        exclude = list(cfg.get("exclude", [])) + ([cfg["lake"]] if "lake" in cfg else [])
        w = cfg.get("wild", {"grass": 0.55, "rock": 0.30, "tree": 0.15})
        kinds = [(WILD_GRASS, w.get("grass", 0)), (WILD_ROCK, w.get("rock", 0)), (WILD_TREE, w.get("tree", 0))]
        total = sum(p for _, p in kinds)
        no_tree = cfg.get("noTreeNear", [])
        within = cfg.get("within")                         # 칸을 둘 범위 (숲 띠 안쪽)
        rng = random.Random(cfg.get("seed", 7))
        self.grid, self.tiles = {}, []
        self.yard = set()                                  # 칸이 없는 내 마당 자리 (i, j): 울타리를 세울 수 있음
        for j in range(self.rows):
            for i in range(self.cols):
                x0, z0 = self.ox + i * self.size, self.oz + j * self.size
                cx, cz = x0 + self.size / 2, z0 + self.size / 2
                if (within and not inside(within, cx, cz)) or any(inside(r, cx, cz) for r in exclude):
                    continue
                if plots and inside(plots, cx, cz):
                    state, fenced = CLEARED, True
                elif fence and inside(fence, cx, cz):          # P3: 울타리 안 마당도 내 땅 칸 (집터만 빼고)
                    if any(inside(r, cx, cz) for r in cfg.get("houseLot", [])):
                        self.yard.add((i, j))                  # 집이 선 자리: 칸은 없지만 내 땅
                        continue
                    state, fenced = CLEARED, True
                    for x, z, kind in cfg.get("yardWild", []):   # 마당의 나무·바위·풀은 처음부터 치울 거리
                        if x0 <= x < x0 + self.size and z0 <= z < z0 + self.size:
                            state = {"tree": WILD_TREE, "rock": WILD_ROCK}.get(kind, WILD_GRASS)
                else:
                    u, state, fenced = rng.random() * total, WILD_GRASS, False
                    for kind, p in kinds:
                        if u < p:
                            state = kind
                            break
                        u -= p
                    if state == WILD_TREE and any(math.hypot(cx - x, cz - z) < r for x, z, r in no_tree):
                        state = WILD_GRASS                     # 문 앞, 정류장 앞은 나무로 막지 않음
                t = Tile(i, j, state, x0, z0, self.size, self.cols, fenced)
                self.grid[(i, j)] = t
                self.tiles.append(t)
        self.ap = self.AP_MAX
        self.walked = 0.0          # 아직 1분이 되지 않은 걸은 거리 (m)
        self.crops = crops or {}
        self.inventory = inventory
        self.harvested = {"ok": 0, "empty": 0, "lodged": 0}
        self.months = 0            # 지난 달 수 (사건 날짜의 난수 씨앗)
        self.water_result = {"dry": 0, "wet": 0, "dead": 0}   # 지난달 물 때문에 못 자란 칸, 죽은 칸
        self.report = None         # 지난달 결산 (advance_month)
        self.last_rain = False     # 지난달 폭우가 왔나 (이번 달 물 상태 확률)
        self.force_events = False  # 시험용: 폭우·병충해·참새가 매달 온다 (main.py가 CG_EVENTS=all이면 켬)
        self.scarecrows = {}       # 교점 (ci, cj) -> 허수아비 물건 id (data/items.json "scarecrow")
        self.fences = {}           # 변 ("h"|"v", i, j) -> "fence" | "fence_gate" (처음 울타리는 farm.json "fence")
        self.items = {}            # 물건 정보 (main.py가 data/items.json의 "items"를 넣음, 허수아비 범위)
        self.events = []           # 지난 한 달의 사건: [{"day": 1~10, "kind": "rain"|"pest", "tiles": [번호]}]
        if fence:                  # 처음 울타리(집 앞)도 같은 울타리 변들: 뽑아서 옮길 수 있다
            self.start_fences(fence, cfg.get("gate"))

    # -- 칸 찾기 (균일 격자) ------------------------------------------------
    def tile_at(self, x, z):
        return self.grid.get((math.floor((x - self.ox) / self.size), math.floor((z - self.oz) / self.size)))

    def target(self, pos, heading):
        """플레이어가 바라보는 칸 (발밑이 아니라 손이 닿는 앞쪽)."""
        return self.tile_at(pos[0] + math.sin(heading) * self.REACH, pos[2] + math.cos(heading) * self.REACH)

    def near(self, x, z, r):
        """(x, z)에서 r m 안의 칸들 (디버그 번호 표시용)."""
        return [t for t in self.tiles if math.hypot(t.center[0] - x, t.center[1] - z) < r]

    # -- 행동 ---------------------------------------------------------------
    def check(self, tile, tool):
        """(할 수 있나, 안내 문구)"""
        if not tile.owned:
            return False, "남의 땅이다... 마을 공인중개사에게 사야겠다."
        if tile.state == WILD_TREE:
            return False, "큰 나무다... 지금은 벨 방법이 없다."
        if tile.state == PLANTED and tile.crop is not None:     # 물 상태는 글자로 알려 주지 않는다(논 모습으로)
            info = f"(벼 {STAGES[tile.crop.stage]}, 일조량 {tile.sunlight:.0%})"
            if tool in CARE:                                     # P3: 농약(병충해), 지지대(폭우)
                name, verb, shop, flag, done = CARE[tool]
                if self.inventory is not None and self.inventory.count(tool) < 1:
                    return False, f"{name}{josa(name)} 없다... 마을 {shop}에 가 봐야겠다."
                if getattr(tile, flag):
                    return False, f"{done} {info}"
                if self.tired:
                    return False, TIRED
                return True, f"E: {verb} ({self.work_cost(CARE_MIN)}분)"
            if tool != "watering_can":
                return False, f"벼가 자라고 있다... 논 물을 잘 살펴보자. {info}"
            if self.inventory is not None and self.inventory.count(tool) < 1:
                return False, "물뿌리개가 없다... 마을 고물상에 가 봐야겠다."
            if self.tired:
                return False, TIRED
            return True, f"E: 물 주기 ({self.work_cost(WATER_MIN)}분)"
        if tile.state not in ACTIONS:
            return False, "지금은 할 일이 없다."
        need, _, cost, verb, hits = ACTIONS[tile.state]
        if tool == need and self.inventory is not None and self.inventory.count(tool) < 1:
            name = TOOL_NAME[tool]                     # P3: tools and seed must be bought in the village
            if tool == "seed":
                return False, "볍씨가 다 떨어졌다... 마을 농협에 가 봐야겠다."
            return False, f"{name}{josa(name)} 없다... 마을 고물상에 가 봐야겠다."
        if tool != need:                               # P3: the player's own thoughts, the tool the tile needs
            name = TOOL_NAME[need]
            return False, f"{LOOK[tile.state]} {name}{josa(name)} 필요할 것 같다..."
        if self.tired:                                 # 22:00 전에 시작한 일은 끝낸다 (22:00에서 멈춤)
            return False, TIRED
        step = f" {tile.progress + 1}/{hits}번째" if hits > 1 else ""
        return True, f"E: {verb}{step} ({self.work_cost(cost)}분)"

    def act(self, tile, tool):
        """도구로 한 번 친다. (성공 여부, 메시지, 상태가 바뀌었나)를 돌려준다."""
        ok, text = self.check(tile, tool)
        if not ok:
            return False, text, False
        if tile.state == PLANTED and tool in CARE:           # 농약 치기, 지지대 세우기 (물건 1개)
            name, verb, _, flag, _ = CARE[tool]
            self.spend(self.work_cost(CARE_MIN))
            if self.inventory is not None:
                self.inventory.take(tool, 1)
            setattr(tile, flag, True)
            return True, f"{verb} 완료! 지금 {self.now()}", True
        if tile.state == PLANTED:                            # 물 주기 (check에서 물뿌리개·시간 확인)
            self.spend(self.work_cost(WATER_MIN))
            tile.moist = min(WET, tile.moist + 1)            # 물을 줄 때마다 한 칸 (과다가 끝)
            return True, f"물 주기 완료! 지금 {self.now()}", True
        _, nxt, cost, verb, hits = ACTIONS[tile.state]
        self.spend(self.work_cost(cost))
        tile.progress += 1
        if tile.progress < hits:
            return True, f"{verb} {tile.progress}/{hits}! 지금 {self.now()}", False
        msg = f"{verb} 완료! 지금 {self.now()}"
        if nxt == PLANTED and self.inventory is not None:    # 모심기는 볍씨 1개 (check에서 개수 확인)
            self.inventory.take("seed", 1)
        if nxt == PLANTED:                                   # 갓 심은 논은 물이 부족한 상태에서 시작
            tile.moist, tile.dry_streak = DRY, 0
        if nxt == PLANTED and "rice" in self.crops:          # 모심기: 칸마다 벼 L-시스템을 만든다
            tile.crop = RiceCrop(self.crops["rice"], seed=tile.number * 7919 + 17)
            tile.crop.plant(tile.sunlight)
            tile.state = PLANTED
            self.sprinkle()                                  # P3: 스프링클러 범위면 바로 물이 찬다
        if tile.state == RIPE and tile.crop is not None:     # 수확: 문자열에서 이삭을 센다 (P2 harvest)
            c = tile.crop.counts()
            for k in self.harvested:
                self.harvested[k] += c[k]
            if self.inventory is not None:
                self.inventory.add("rice", c["ok"])            # 팔 수 있는 것은 정상 이삭만
            eaten = tile.crop.eaten                          # 먹힌 이삭도 빈 이삭(E)이라 쭉정이에서 뺀다
            bird = f", 참새·짐승 {eaten}" if eaten else ""
            msg = (f"수확! 벼 {c['ok']}개 (쭉정이 {c['empty'] - eaten}{bird}, 쓰러짐 {c['lodged']}) "
                   f"지금 {self.now()}")
            tile.crop = None
            tile.staked = False                              # 지지대도 같이 걷는다
        tile.state, tile.progress = nxt, 0
        return True, msg, True

    # -- 허수아비: 칸 네 개가 만나는 교점에 세운다 --------------------------------
    # 교점 (ci, cj) = 칸 (ci-1..ci, cj-1..cj)의 공통 꼭짓점. 반경 r이면 칸 (ci-r .. ci+r-1)^2 = (2r)^2칸을 지킨다.
    PLACE_MIN, TAKE_MIN = 10, 5      # 세우기, 뽑기에 드는 시간(분)

    def corner_target(self, pos, heading):
        """플레이어 앞 손이 닿는 점에서 가장 가까운 교점."""
        x = pos[0] + math.sin(heading) * self.REACH
        z = pos[2] + math.cos(heading) * self.REACH
        return round((x - self.ox) / self.size), round((z - self.oz) / self.size)

    def corner_xz(self, c):
        return self.ox + c[0] * self.size, self.oz + c[1] * self.size

    def radius(self, kind):
        return self.items.get(kind, {}).get("scarecrow", {}).get("radius", 1)

    def covered(self, c, r):
        """교점 c, 반경 r이 지키는 칸 좌표 (i, j) 목록."""
        return [(i, j) for i in range(c[0] - r, c[0] + r) for j in range(c[1] - r, c[1] + r)]

    def is_sprinkler(self, kind):
        """P3: 스프링클러도 허수아비처럼 교점에 세우지만 참새는 막지 않고 둘레 논에 물을 준다."""
        return bool(self.items.get(kind, {}).get("scarecrow", {}).get("sprinkler"))

    def sprinkle(self):
        """P3 스프링클러: 둘레(2r x 2r칸)의 모 심은 논이 물 부족이면 정상으로. 바뀐 칸 목록을 돌려준다.
        물이 넘치는 칸은 그대로(더 넣지 않는다). 세울 때, 모를 심을 때, 아침에 깰 때 부른다."""
        out = []
        for c, k in self.scarecrows.items():
            if not self.is_sprinkler(k):
                continue
            for key in self.covered(c, self.radius(k)):
                t = self.grid.get(key)
                if t is not None and t.state == PLANTED and t.crop is not None and t.moist == DRY:
                    t.moist = OK
                    out.append(t)
        return out

    def factor(self, kind):
        """허수아비가 참새 피해 확률에 곱하는 배율 (items.json "scarecrow" "factor", 없으면 crops.json 기본값)."""
        return self.items.get(kind, {}).get("scarecrow", {}).get("factor")

    def guarded(self, tile):
        """이 칸을 지키는 허수아비들 중 가장 센 배율 (지키는 허수아비가 없으면 None)."""
        fs = [self.factor(k) or self.crops.get("rice", {}).get("prob", {}).get("scarecrowFactor", 0.2)
              for c, k in self.scarecrows.items() if not self.is_sprinkler(k)
              if tile.i in range(c[0] - self.radius(k), c[0] + self.radius(k)) and
              tile.j in range(c[1] - self.radius(k), c[1] + self.radius(k))]
        return min(fs) if fs else None

    def check_corner(self, c, kind):
        """(할 수 있나, 안내). kind = 손에 든 허수아비 (없으면 None)."""
        if c in self.scarecrows:
            name = self.items.get(self.scarecrows[c], {}).get("name", "허수아비")
            return True, f"E: {name} 뽑기 ({self.work_cost(self.TAKE_MIN)}분)"
        if kind is None or self.inventory is None or self.inventory.count(kind) < 1:
            return False, "허수아비가 없다... 농협에서 팔던데."
        near = [self.grid.get(k) for k in self.covered(c, 1)]
        if not any(t is not None and t.owned for t in near):
            return False, "여긴 내 땅이 아니라 세울 수 없다."
        if self.tired:
            return False, TIRED
        name = self.items.get(kind, {}).get("name", "허수아비")
        r = self.radius(kind)
        if self.is_sprinkler(kind):
            return True, f"E: {name} 세우기 ({2 * r}x{2 * r}칸 물 주기, {self.work_cost(self.PLACE_MIN)}분)"
        f = self.factor(kind)
        weak = ", 약하게" if f and f > self.crops.get("rice", {}).get("prob", {}).get("scarecrowFactor", 0.2) else ""
        return True, f"E: {name} 세우기 ({2 * r}x{2 * r}칸 보호{weak}, {self.work_cost(self.PLACE_MIN)}분)"

    def place_or_take(self, c, kind):
        """교점에 허수아비를 세우거나(없으면) 뽑는다(있으면). (성공, 문구, 세운/뽑은 물건 id)"""
        ok, msg = self.check_corner(c, kind)
        if not ok:
            return False, msg, None
        if c in self.scarecrows:
            k = self.scarecrows.pop(c)
            self.inventory.add(k, 1)
            self.spend(self.work_cost(self.TAKE_MIN))
            return True, f"{self.items.get(k, {}).get('name', '허수아비')}를 뽑았어요", k
        self.inventory.take(kind, 1)
        self.scarecrows[c] = kind
        self.spend(self.work_cost(self.PLACE_MIN))
        self.sprinkle()                                      # P3: 스프링클러는 세우자마자 물을 준다
        return True, f"{self.items.get(kind, {}).get('name', '허수아비')}를 세웠어요. 지금 {self.now()}", kind

    # -- 울타리: 칸과 칸 사이의 변에 세운다 ------------------------------------------
    # 변 ("h", i, j) = 칸 (i, j-1)과 (i, j) 사이의 가로 변(z = 원점 + j x 칸), ("v", i, j) = 칸 (i-1, j)와 (i, j) 사이의 세로 변.
    # 울타리 안(tile.fenced)은 맵 바깥에서 칸 격자를 따라 퍼지는 BFS(홍수 채우기)로 정한다:
    # 울타리와 문은 지나가지 못하는 변이고, 바깥에서 닿지 못하는 칸이 울타리 안이다(문은 사람만 지나간다).
    FENCES = ("fence", "fence_gate")
    FENCE_MIN, FENCE_TAKE_MIN = 10, 5

    def edge_target(self, pos, heading):
        """플레이어 앞 손이 닿는 점에서 가장 가까운 변 (격자 밖이면 None)."""
        x = (pos[0] + math.sin(heading) * self.REACH - self.ox) / self.size
        z = (pos[2] + math.cos(heading) * self.REACH - self.oz) / self.size
        # 바라보는 방향에 수직인 변: 동서를 보면 세로 변(x = 일정), 남북을 보면 가로 변(z = 일정)
        e = ("v", round(x), math.floor(z)) if abs(math.sin(heading)) > abs(math.cos(heading)) else \
            ("h", math.floor(x), round(z))
        _, i, j = e
        if e[0] == "h" and 0 <= i < self.cols and 0 <= j <= self.rows:
            return e
        if e[0] == "v" and 0 <= i <= self.cols and 0 <= j < self.rows:
            return e
        return None

    def edge_at(self, x, z):
        """P3 마우스: 땅의 점 (x, z)에서 가장 가까운 변 (격자 밖이면 None)."""
        fx, fz = (x - self.ox) / self.size, (z - self.oz) / self.size
        if abs(fx - round(fx)) < abs(fz - round(fz)):       # 세로 선(x = 일정)이 더 가깝다
            e = ("v", round(fx), math.floor(fz))
            return e if 0 <= e[1] <= self.cols and 0 <= e[2] < self.rows else None
        e = ("h", math.floor(fx), round(fz))
        return e if 0 <= e[1] < self.cols and 0 <= e[2] <= self.rows else None

    def removable_at(self, x, z, near=0.6):
        """P3 마우스(아무거나 들고 있을 때): 점 가까이 서 있는 허수아비 교점이나 울타리 변. (교점, 변), 없으면 None."""
        c = self.corner_at(x, z)
        cx, cz = self.corner_xz(c)
        if c in self.scarecrows and math.hypot(x - cx, z - cz) < near + 0.3:
            return c, None
        e = self.edge_at(x, z)
        if e in self.fences:
            (x0, z0), _ = self.edge_xz(e)
            if abs((x - x0) if e[0] == "v" else (z - z0)) < near:
                return None, e
        return None, None

    def corner_at(self, x, z):
        """P3 마우스: 땅의 점 (x, z)에서 가장 가까운 교점."""
        return round((x - self.ox) / self.size), round((z - self.oz) / self.size)

    def edge_xz(self, e):
        """변의 두 끝점 ((x0, z0), (x1, z1))."""
        kind, i, j = e
        x, z = self.ox + i * self.size, self.oz + j * self.size
        return ((x, z), (x + self.size, z)) if kind == "h" else ((x, z), (x, z + self.size))

    def edge_cells(self, e):
        kind, i, j = e
        return [(i, j - 1), (i, j)] if kind == "h" else [(i - 1, j), (i, j)]

    def mine(self, cell):
        """내 땅인 자리: 산 칸, 또는 칸이 없는 집 마당."""
        t = self.grid.get(cell)
        return cell in self.yard or (t is not None and t.owned)

    def check_edge(self, e, kind):
        """(할 수 있나, 안내). kind = 손에 든 울타리 물건 (fence, fence_gate)."""
        if e in self.fences:
            name = self.items.get(self.fences[e], {}).get("name", "울타리")
            if self.tired:
                return False, TIRED
            return True, f"E: {name} 뽑기 ({self.work_cost(self.FENCE_TAKE_MIN)}분)"
        name = self.items.get(kind, {}).get("name", "울타리")
        if kind not in self.FENCES or self.inventory is None or self.inventory.count(kind) < 1:
            return False, f"{name}{josa(name)} 없다... 마을 고물상에 가 봐야겠다."
        if not any(self.mine(c) for c in self.edge_cells(e)):
            return False, "여긴 내 땅이 아니라 세울 수 없다."
        if self.tired:
            return False, TIRED
        return True, f"E: {name} 세우기 ({self.work_cost(self.FENCE_MIN)}분)"

    def place_or_take_fence(self, e, kind):
        """변에 울타리를 세우거나(없으면) 뽑는다(있으면). (성공, 문구) 그 뒤 울타리 안을 다시 정한다."""
        ok, msg = self.check_edge(e, kind)
        if not ok:
            return False, msg
        if e in self.fences:
            k = self.fences.pop(e)
            self.inventory.add(k, 1)
            self.spend(self.work_cost(self.FENCE_TAKE_MIN))
            msg = f"{self.items.get(k, {}).get('name', '울타리')}를 뽑았어요"
        else:
            self.inventory.take(kind, 1)
            self.fences[e] = kind
            self.spend(self.work_cost(self.FENCE_MIN))
            msg = f"{self.items.get(kind, {}).get('name', '울타리')}를 세웠어요. 지금 {self.now()}"
        n = self.update_fenced()
        return True, f"{msg} (울타리 안 {n}칸)"

    def update_fenced(self):
        """BFS 홍수 채우기로 tile.fenced를 다시 정한다. 울타리 안 칸 수를 돌려준다."""
        cols, rows, f = self.cols, self.rows, self.fences
        seen, queue = set(), deque()
        for i in range(cols):                       # 바깥에서 들어오는 칸: 그 바깥 변에 울타리가 없으면
            for j, e in ((0, ("h", i, 0)), (rows - 1, ("h", i, rows))):
                if e not in f and (i, j) not in seen:
                    seen.add((i, j))
                    queue.append((i, j))
        for j in range(rows):
            for i, e in ((0, ("v", 0, j)), (cols - 1, ("v", cols, j))):
                if e not in f and (i, j) not in seen:
                    seen.add((i, j))
                    queue.append((i, j))
        while queue:
            i, j = queue.popleft()
            for ni, nj, e in ((i + 1, j, ("v", i + 1, j)), (i - 1, j, ("v", i, j)),
                              (i, j + 1, ("h", i, j + 1)), (i, j - 1, ("h", i, j))):
                if 0 <= ni < cols and 0 <= nj < rows and (ni, nj) not in seen and e not in f:
                    seen.add((ni, nj))
                    queue.append((ni, nj))
        for t in self.tiles:
            t.fenced = (t.i, t.j) not in seen
        return sum(t.fenced for t in self.tiles)

    def start_fences(self, rect, gate=None):
        """farm.json "fence" 사각형(격자선 위)을 처음 울타리 변들로 바꾼다. gate = [x_a, x_b]: 남쪽 변의 문 자리."""
        i0, j0 = round((rect[0] - self.ox) / self.size), round((rect[1] - self.oz) / self.size)
        i1, j1 = round((rect[2] - self.ox) / self.size), round((rect[3] - self.oz) / self.size)
        gate_i = math.floor(((gate[0] + gate[1]) / 2 - self.ox) / self.size + 1e-6) if gate else None
        for i in range(i0, i1):
            self.fences[("h", i, j0)] = "fence"
            self.fences[("h", i, j1)] = "fence_gate" if i == gate_i else "fence"
        for j in range(j0, j1):
            self.fences[("v", i0, j)] = "fence"
            self.fences[("v", i1, j)] = "fence"
        self.update_fenced()

    # -- 땅 사기 (공인중개사) ---------------------------------------------------
    def for_sale(self, tile):
        return tile is not None and not tile.owned

    def buy_tiles(self, tiles, economy, price):
        """칸들을 산다(칸당 price원). (샀나, 값)"""
        tiles = [t for t in tiles if self.for_sale(t)]
        cost = price * len(tiles)
        if not tiles or economy.money < cost:
            return False, cost
        economy.money -= cost
        for t in tiles:
            t.owned = True
        return True, cost

    def refill(self):
        """새 날(잠에서 깸): 다시 6:00."""
        self.ap = self.AP_MAX

    def spend(self, minutes):
        """시간을 쓴다(농사일, 버스 등). 16:00에서 멈추므로 0 아래로는 내려가지 않는다."""
        self.ap = max(0, self.ap - minutes)

    def work_cost(self, minutes):
        """농사일에 실제로 드는 분: 저녁일수록 더디다 (TIRED_STEPS: 16시부터 1.5배, 19시부터 2배)."""
        k = 1.0
        for start, mult in TIRED_STEPS:
            if self.minute >= start:
                k = mult
        return int(round(minutes * k))

    def walk(self, meters):
        """걸은 거리만큼 시간이 아주 조금씩 흐른다 (WALK_M마다 1분, 남은 거리는 모아 둔다)."""
        self.walked += meters
        n = int(self.walked // self.WALK_M)
        if n:
            self.walked -= n * self.WALK_M
            self.spend(n)

    @property
    def tired(self):
        """22:00: 너무 피곤해서 농사일을 못 한다."""
        return self.ap <= 0

    @property
    def minute(self):
        """지금 시각(하루 0시부터의 분)."""
        return WORK_END - self.ap

    def now(self):
        return clock_text(self.minute)

    # 사건 날 (한 달 30일 중). 타임랩스의 날짜가 그날이 되면 연출한다 (24일까지: 연출이 30일 안에 끝나게)
    EVENT_DAYS = {"pest": (2, 18), "rain": (3, 24), "bird": (12, 24), "beast": (11, 24),
                  "beast_away": (11, 24), "bird_away": (12, 24)}   # P3: 울타리에 막힌 멧돼지, 허수아비에 놀란 참새
    BEAST_VISIT = 0.5      # P3: 이삭이 있는 달에 멧돼지가 울타리 안 논까지 노려 볼 확률 (막혀서 돌아감)

    def advance_month(self):
        """모든 벼가 한 단계 자란다(그 칸의 일조량으로). 바뀐 칸 목록을 돌려준다.
        이번 달 사건(폭우, 병충해)은 L-시스템이 정한 결과를 보고 self.events에 남긴다.
        타임랩스(main.py)는 이 목록을 읽어 보여 주기만 하고 결과를 바꾸지 않는다."""
        rng = random.Random(1000 + self.months)
        self.months += 1
        p = self.crops.get("rice", {}).get("prob", {})
        rain = rng.random() < p.get("rainChance", 0.35)      # 이번 달 날씨: 농장 전체가 같이 겪는다
        pest = rng.random() < p.get("pestChance", 0.35)      # 이번 달 병충해가 돌았나
        bird = rng.random() < p.get("birdChance", 0.3)       # 이번 달 참새 떼가 왔나 (이삭이 있는 칸만 피해)
        if self.force_events:
            rain = pest = bird = True
        changed, hit = [], {"rain": [], "pest": [], "bird": [], "beast": [], "beast_away": [], "bird_away": []}
        beast_visit = rng.random() < self.BEAST_VISIT        # P3: 이번 달 멧돼지가 울타리 안 논도 노려 봤나
        self.water_result = {"dry": 0, "wet": 0, "dead": 0}  # 이번 달 물 때문에 못 자란 칸, 죽은 칸
        self.last_rain = rain
        # 한 달 결산 (logic/report.py가 글로 만든다): 그달 초에 벼가 있던 칸 기준
        rep = {"tiles": 0, "grown": 0, "wet": 0, "dry": 0, "dead": 0, "bird": 0, "bird_open": 0,
               "bird_ears": 0, "beast": 0, "beast_ears": 0, "pest": 0, "pest_open": 0, "rain": rain, "ripe": 0,
               "lodged": 0, "lodged_open": 0, "sprayed": 0, "staked": 0}
        self.report = rep
        for t in self.tiles:
            if t.state == PLANTED and t.crop is not None:
                rep["tiles"] += 1
                rep["sprayed"] += t.sprayed
                rep["staked"] += t.staked
            if t.state == PLANTED and t.crop is not None and t.moist != OK:
                if t.moist == WET:                           # 과다: 성장만 멈춘다
                    t.dry_streak = 0
                    self.water_result["wet"] += 1
                    continue
                t.dry_streak += 1                            # 부족: 잎이 시들고, 두 달 연속이면 말라 죽는다
                if t.dry_streak >= 2:
                    t.state, t.crop, t.dry_streak, t.staked = TILLED, None, 0, False
                    self.water_result["dead"] += 1
                else:
                    t.crop.wilt(p.get("wiltRate", 0.35))
                    self.water_result["dry"] += 1
                changed.append(t)
                continue
            if t.state == PLANTED and t.crop is not None:
                t.dry_streak = 0
                sick = t.crop.counts()["sick"]
                t.crop.guarded = self.guarded(t)
                beast = not t.fenced                        # 울타리 밖: 짐승이 늘(100%) 와서 뜯어 먹는다
                eaten = t.crop.eaten
                t.crop.pest_prep, t.crop.rain_prep = t.sprayed, t.staked   # P3 대비: 병드는/쓰러지는 확률이 준다
                lodged = t.crop.counts()["lodged"]
                t.crop.advance(t.sunlight, rain=rain, pest=pest, bird=bird, beast=beast)
                rep["grown"] += 1
                birds = t.crop.eaten - eaten - t.crop.beast_last
                if beast:
                    hit["beast"].append(t.number)
                    rep["beast"] += t.crop.beast_last > 0
                    rep["beast_ears"] += t.crop.beast_last
                ears = t.crop.counts()["ok"] > 0             # P3: 노릴 이삭이 있나 (막힌 동물 연출)
                if not beast and beast_visit and ears:
                    hit["beast_away"].append(t.number)       # 울타리에 막혀 돌아간다 (피해 없음)
                if bird and t.crop.guarded and ears:
                    hit["bird_away"].append(t.number)        # 허수아비를 보고 대부분 달아난다 (피해는 줄어든 확률로만)
                elif birds > 0:
                    hit["bird"].append(t.number)
                if birds > 0:
                    rep["bird"] += 1
                    rep["bird_open"] += not t.crop.guarded        # 허수아비가 지키지 않는 칸
                    rep["bird_ears"] += birds
                if rain:
                    hit["rain"].append(t.number)
                if t.crop.counts()["sick"] > sick:
                    hit["pest"].append(t.number)
                    rep["pest"] += 1
                    rep["pest_open"] += not t.sprayed
                if t.crop.counts()["lodged"] > lodged:          # 폭우에 이삭이 쓰러졌다
                    rep["lodged"] += 1
                    rep["lodged_open"] += not t.staked
                if t.crop.stage >= RIPE_STAGE:
                    t.state = RIPE
                    rep["ripe"] += 1
                changed.append(t)
        if self.force_events and changed:                    # 시험용: 이삭이 없는 달에도 참새 연출을 본다
            hit["bird"] = hit["bird"] or [t.number for t in changed if t.crop is not None]
        rep.update(self.water_result)
        self.events = sorted(({"day": rng.randint(*self.EVENT_DAYS[k]), "kind": k, "tiles": v}
                              for k, v in hit.items() if v), key=lambda e: e["day"])
        return changed

    def new_moisture(self):
        """자고 일어남: 모 심은 논마다 이번 달 물 상태를 무작위로 정한다(폭우가 온 달 뒤엔 물이 많은 쪽으로).
        모습이 바뀐 칸 목록을 돌려준다."""
        rng = random.Random(5000 + self.months)
        odds = MOIST_ODDS_RAIN if getattr(self, "last_rain", False) else MOIST_ODDS
        out = []
        for t in self.tiles:
            t.sprayed = False                                # 농약은 한 달만 간다
            if t.state == PLANTED and t.crop is not None:
                u, m = rng.random(), DRY
                if u >= odds[0]:
                    m = OK if u < odds[0] + odds[1] else WET
                t.moist = m
                out.append(t)
        self.sprinkle()                                      # P3: 스프링클러 범위의 마른 논은 아침에 물이 찬다
        return out

    def count(self, state):
        return sum(t.state == state for t in self.tiles)
