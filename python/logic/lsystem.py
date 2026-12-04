"""벼 L-시스템 (P3, Project 2 grammar.js · game.js 계승).

기호 (P2와 같음)
    A, B : 생장점 (두 상태 -> 잎이 좌우로 번갈아)     I    : 줄기 마디
    L, R : 건강한 왼쪽/오른쪽 잎                      l, r : 병든 잎
    P    : 정상 이삭    E : 빈 이삭(쭉정이)            X    : 쓰러진 이삭

P2는 계절 버튼(봄 -> 여름 -> 가을)마다 규칙을 바꿔 끼웠다. P3은 한 턴이 한 달이라 단계를 달에 맞춘다:
    0 모내기(심은 달)   : A -> ILB, B -> IRA 두 번               (P2 봄)
    1 생장 1 (한 달 뒤) : 마디 2번 + 잎마다 병충해 확률          (P2 여름 3번 중 2번)
    2 생장 2           : 마디 1번 + 병충해, 이 달에 폭우가 오는지 (P2 여름 나머지)
    3 출수·등숙         : A, B -> P 또는 E, 폭우를 맞았으면 P -> X  (P2 가을)
    4 수확 가능
P2의 비옥도(비료) 자리에 일조량(0~1)이 들어간다: 그늘이면 마디·줄기가 줄고 쭉정이가 늘어난다.
문자열 다시쓰기는 라이브러리(P2: nylki/lindenmayer) 대신 직접 구현했다. 이 모듈은 OpenGL과 pygame을 모른다.
"""
import random

STAGES = ["모내기", "생장 1", "생장 2", "출수·등숙", "수확 가능"]
RIPE_STAGE = 4


class LSystem:
    """문자열 다시쓰기: 한 번 반복할 때 모든 기호를 동시에 규칙대로 바꾼다.
    규칙은 문자열이거나, 부를 때마다 다른 결과를 낼 수 있는 함수(확률 규칙)."""

    def __init__(self, axiom):
        self.string = axiom
        self.rules = {}

    def set(self, symbol, rule):
        self.rules[symbol] = rule

    def iterate(self, n=1):
        for _ in range(n):
            out = []
            for ch in self.string:
                rule = self.rules.get(ch)
                out.append(ch if rule is None else (rule() if callable(rule) else rule))
            self.string = "".join(out)
        return self.string


def count(s, symbols):
    return sum(ch in symbols for ch in s)


def conditions(cfg, sun, pest_prep=False, rain_prep=False):
    """일조량 -> L-시스템 조건 (P2 computeConditions의 비옥도 자리에 일조량)."""
    p = cfg["prob"]
    s = min(1.0, max(0.0, sun))
    return {"sun": s,
            "nodes": 2 + round(s * 3),          # 마디 수 3~5
            "tillers": 2 + round(s * 4),        # 줄기 수 2~6
            "seg_scale": 0.75 + 0.25 * s,       # 마디 길이
            "pest_rate": p["pestPrepared"] if pest_prep else p["pestBase"],
            "lodge_rate": p["lodgePrepared"] if rain_prep else p["lodgeBase"]}


class Stem:
    def __init__(self, slot, shape_seed, rng_seed):
        self.slot = slot                      # 포기 안에서의 자리 (모양 배치용)
        self.shape_seed = shape_seed          # 모양용 난수 (그릴 때마다 같은 모양)
        self.rng = random.Random(rng_seed)    # 확률 규칙용 난수
        self.sys = LSystem("A")

    @property
    def string(self):
        return self.sys.string


class RiceCrop:
    """한 칸의 벼: hills x hills 포기, 포기마다 줄기 여러 개(줄기 하나 = L-시스템 하나)."""

    def __init__(self, cfg, seed):
        self.cfg = cfg
        self.seed = seed
        self.rng = random.Random(seed)
        self.stage = 0
        self.suns = []                        # 달마다 받은 일조량
        self.rained = False
        self.pest_now = True                  # 이번 달 병충해가 돌았나 (농장이 달마다 정함)
        self.eaten = 0                        # P3: 참새가 먹은 이삭 수 (누적)
        self.eaten_last = 0                   # 지난 한 달에 먹힌 이삭 수
        self.beast_last = 0                   # 그중 짐승(울타리 밖)이 먹은 이삭 수
        self.guarded = None                   # P3: 허수아비가 지키는 칸이면 참새 피해 확률에 곱할 배율 (없으면 None)
        self.pest_prep = self.rain_prep = False   # 방제·폭우 대비 (4·7단계에서 연결)
        self.hills = []

    @property
    def sun(self):
        return sum(self.suns) / len(self.suns) if self.suns else 1.0

    def cond(self):
        return conditions(self.cfg, self.sun, self.pest_prep, self.rain_prep)

    def stems(self):
        return [s for h in self.hills for s in h["stems"]]

    # -- 0 모내기 (P2 growSpring) ------------------------------------------
    def plant(self, sun):
        self.suns.append(sun)
        c = self.cond()
        n = self.cfg.get("hills", 3)
        for j in range(n):
            for i in range(n):
                k = j * n + i
                tillers = max(2, c["tillers"] - (1 if self.rng.random() < 0.3 else 0))
                stems = []
                for t in range(tillers):
                    st = Stem(t, self.seed * 31 + k * 1000 + t * 131 + 7, self.seed * 7 + k * 997 + t * 31)
                    st.sys.set("A", "ILB")
                    st.sys.set("B", "IRA")
                    st.sys.iterate(2)
                    stems.append(st)
                self.hills.append({"i": i, "j": j, "stems": stems,
                                   "jitter": (self.rng.uniform(-1, 1), self.rng.uniform(-1, 1))})

    # -- 한 달 지나기 --------------------------------------------------------
    def advance(self, sun, rain=None, pest=None, bird=False, beast=False):
        """한 단계 자란다. 이번 달 일조량 sun(0~1). 이미 다 익었으면 아무것도 안 함.
        rain, pest (P3): 이번 달 날씨·병충해는 농장 전체가 같이 겪으므로 logic/farm.py가 정해서 넘긴다.
        None이면 P2처럼 이 칸이 스스로 정한다(폭우는 생장 2에서 rainChance, 병충해는 늘).
        bird (P3): 참새가 온 달. 이삭이 나온 뒤라면 이삭마다 birdRate로 낟알을 먹혀 빈 이삭이 된다(P -> E).
        beast (P3): 울타리 밖 칸. 짐승(멧돼지)이 매달 와서 이삭마다 beastRate로 뜯어 먹는다(같은 규칙 P -> E)."""
        self.eaten_last = self.beast_last = 0
        if self.stage >= RIPE_STAGE:
            return
        self.suns.append(sun)
        self.pest_now = True if pest is None else pest
        if rain:
            self.rained = True                # 출수 전의 폭우는 등숙 때 이삭을 쓰러뜨린다
        self.stage += 1
        if self.stage == 1:
            self._summer(2)
        elif self.stage == 2:
            self._summer(1)
            if rain is None:
                self.rained = self.rng.random() < self.cfg["prob"]["rainChance"]
        elif self.stage == 3:
            self._autumn()
        if bird and self.stage >= 3:          # 이삭(P)이 있을 때만: 출수한 달과 익어 가는 달
            self._birds()
        if beast and self.stage >= 3:
            n = self.eaten_last
            self._eat(self.cfg["prob"].get("beastRate", 0.6))
            self.beast_last = self.eaten_last - n

    def _summer(self, times):                 # P2 growSummer: 마디가 목표까지, 잎마다 병충해
        c = self.cond()
        rate = c["pest_rate"] if self.pest_now else 0.0      # P3: 병충해가 돈 달에만 잎이 병든다
        for st in self.stems():
            rng = st.rng
            st.sys.set("L", lambda rng=rng: "l" if rng.random() < rate else "L")
            st.sys.set("R", lambda rng=rng: "r" if rng.random() < rate else "R")
            for _ in range(times):
                grow = count(st.string, "I") < c["nodes"]
                st.sys.set("A", "ILB" if grow else "A")
                st.sys.set("B", "IRA" if grow else "B")
                st.sys.iterate()

    def _autumn(self):                        # P2 growAutumn: 출수(P 또는 E) -> 등숙(폭우면 P -> X)
        c, p = self.cond(), self.cfg["prob"]
        for st in self.stems():
            rng = st.rng
            sick = count(st.string, "lr")
            sick_empty = p["emptyChance"] if sick >= p["sickToEmpty"] else 0.0
            dark_empty = (1 - c["sun"]) * p["lowSunEmpty"]          # P2: 양분 부족 -> 여기서는 햇빛 부족
            empty_rate = 1 - (1 - sick_empty) * (1 - dark_empty)
            head = (lambda rng=rng: "E" if rng.random() < empty_rate else "P")
            st.sys.set("A", head)
            st.sys.set("B", head)
            st.sys.iterate()
            st.sys.set("P", (lambda rng=rng: "X" if self.rained and rng.random() < c["lodge_rate"] else "P"))
            st.sys.iterate()

    def _birds(self):                         # P3 참새: 확률 규칙 P -> E (P2의 쭉정이 기호를 그대로 쓴다)
        rate = self.cfg["prob"].get("birdRate", 0.35)
        if self.guarded:                      # 허수아비: P -> E 확률에 배율을 곱한다 (★는 약하게, farm.guarded)
            rate *= self.guarded if self.guarded is not True else self.cfg["prob"].get("scarecrowFactor", 0.2)
        self._eat(rate)

    def wilt(self, rate):                     # P3 물 부족: 확률 규칙 L -> l, R -> r (병든 잎 기호로 시든다)
        for st in self.stems():
            rng = st.rng
            for k in list(st.sys.rules):
                st.sys.set(k, k)              # 다른 기호는 그대로 (자라지 않고 잎만 시든다)
            st.sys.set("L", lambda rng=rng: "l" if rng.random() < rate else "L")
            st.sys.set("R", lambda rng=rng: "r" if rng.random() < rate else "R")
            st.sys.iterate()

    def _eat(self, rate):                     # 이삭만 다시 쓰는 확률 규칙 P -> E (참새, 짐승이 같이 씀)
        before = count("".join(st.string for st in self.stems()), "P")
        for st in self.stems():
            rng = st.rng
            for k in list(st.sys.rules):
                st.sys.set(k, k)              # 다른 기호는 그대로 (이번 다시쓰기에서는 이삭만 바뀜)
            st.sys.set("P", lambda rng=rng: "E" if rng.random() < rate else "P")
            st.sys.iterate()
        after = count("".join(st.string for st in self.stems()), "P")
        self.eaten_last += before - after
        self.eaten += before - after

    # -- 보여줄 성장 정도 (P2 visFor) ------------------------------------------
    def vis(self):
        n = self.cond()["nodes"]
        return [{"nodes": 2, "tillers": 0.0, "head": 0.0, "ripe": 0.0},
                {"nodes": n, "tillers": 0.7, "head": 0.0, "ripe": 0.0},
                {"nodes": n, "tillers": 1.0, "head": 0.0, "ripe": 0.0},
                {"nodes": n, "tillers": 1.0, "head": 1.0, "ripe": 0.6},
                {"nodes": n, "tillers": 1.0, "head": 1.0, "ripe": 1.0}][self.stage]

    # -- 수확 판정 (P2 harvest: 문자열에서 기호를 센다) -------------------------
    def counts(self):
        s = "".join(st.string for st in self.stems())
        return {"ok": count(s, "P"), "empty": count(s, "E"), "lodged": count(s, "X"),
                "leaves": count(s, "LRlr"), "sick": count(s, "lr")}
