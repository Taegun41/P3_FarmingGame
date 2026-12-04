"""가게 창의 품목 (P3): data/shops.json의 한 가게 -> 화면에 보일 줄(글자, 고를 수 있나)과 고른 뒤의 결과.

규칙(값, 개수, 빚)은 logic/economy.py와 logic/inventory.py가 맡고, 여기는 가게 품목을 그 규칙에 잇는다.
이 모듈은 OpenGL과 pygame을 모른다. 화면은 main.py의 draw_shop이 lines()를 그린다.
"""
from logic.farm import josa


def eul(w):
    return w + josa(w, "을", "를")


def eun(w):
    return w + josa(w, "은", "는")


def iga(w):
    return w + josa(w, "이", "가")


def lines(shop, items, inv, eco):
    """[(글자, 고를 수 있나)]"""
    out = []
    for e in shop["entries"]:
        k = e["kind"]
        if k == "buy":
            it = items[e["item"]]
            cost = e.get("n", 1) * it["buy"]
            if e.get("once") and inv.count(e["item"]) > 0:
                out.append((f"{it['name']}   (이미 가지고 있어요)", False))
            else:
                have = f"   (가진 것 {inv.count(e['item'])}{it['unit']})" if not e.get("once") else ""
                out.append((f"{it['name']} {e.get('n', 1)}{it['unit']} 사기   {cost:,}원{have}", eco.money >= cost))
        elif k == "sell_all":
            it = items[e["item"]]
            n = inv.count(e["item"])
            out.append((f"{it['name']} 전부 팔기   {n}{it['unit']} x {it['sell']:,}원 = {n * it['sell']:,}원", n > 0))
        elif k == "sell_fish":                   # P3: every fish the player has, at once
            fish = [(key, inv.count(key)) for key, v in items.items() if "fish" in v and inv.count(key) > 0]
            n = sum(c for _, c in fish)
            gain = sum(c * items[key]["sell"] for key, c in fish)
            out.append((f"물고기 전부 팔기   {n}마리 = {gain:,}원", n > 0))
        elif k == "repay":
            a = e.get("amount")
            text = f"빚 {a:,}원 갚기" if a else "가진 돈으로 빚 최대한 갚기"
            out.append((f"{text}   (남은 빚 {eco.debt:,}원)", eco.debt > 0 and eco.money > 0))
        elif k == "loan":
            amt = eco.loan["amount"] if eco.loan else 0
            ok = eco.can_extra_loan()
            out.append((f"추가 대출 {amt:,}원   " + ("(가능)" if ok else "(빌린 돈의 절반 이상 갚으면 가능)"), ok))
        elif k == "land":
            out.append(("농장 땅 지도 보기 (칸을 골라 구매)", True))
        elif k == "car":                         # P3: 박씨의 중고차 (사면 집 앞 차를 탈 수 있다)
            if eco.has_car:
                out.append(("중고차   (이미 내 차예요)", False))
            else:
                out.append((f"중고차 사기   {e['price']:,}원", eco.money >= e["price"]))
        else:
            out.append((f"{e.get('label', '?')}   (준비 중)", False))
    return out


def choose(shop, idx, items, inv, eco):
    """idx번 품목을 고른다. (결과 문구, 다음에 할 일) 다음에 할 일: None, "land"(땅 지도 열기), "car"(차를 샀음)."""
    if not 0 <= idx < len(shop["entries"]):
        return None, None
    e = shop["entries"][idx]
    k = e["kind"]
    if k == "buy":
        it = items[e["item"]]
        if e.get("once") and inv.count(e["item"]) > 0:
            return f"{eun(it['name'])} 이미 있어요", None
        ok, cost = eco.buy(inv, items, e["item"], e.get("n", 1))
        return (f"{it['name']} {eul(str(e.get('n', 1)) + it['unit'])} {cost:,}원에 샀어요" if ok
                else f"돈이 모자라요 ({cost:,}원 필요)"), None
    if k == "sell_all":
        it = items[e["item"]]
        n, gain = eco.sell_all(inv, items, e["item"])
        return (f"{it['name']} {eul(str(n) + it['unit'])} 팔아 {gain:,}원을 받았어요" if n else f"팔 {iga(it['name'])} 없어요"), None
    if k == "sell_fish":
        n = gain = 0
        for key, v in items.items():
            if "fish" in v and inv.count(key) > 0:
                c, g = eco.sell_all(inv, items, key)
                n, gain = n + c, gain + g
        return (f"물고기 {n}마리를 팔아 {gain:,}원을 받았어요" if n else "팔 물고기가 없어요"), None
    if k == "repay":
        pay = eco.repay(e.get("amount"))
        if pay:
            return f"빚 {pay:,}원을 갚았어요 (남은 빚 {eco.debt:,}원)", None
        return ("갚을 빚이 없어요" if eco.debt == 0 else "갚을 돈이 없어요"), None
    if k == "loan":
        amt = eco.extra_loan()
        return (f"추가 대출 {amt:,}원을 받았어요 (빚 {eco.debt:,}원)" if amt
                else "아직 추가 대출을 받을 수 없어요 (빌린 돈의 절반 이상 갚아야 해요)"), None
    if k == "land":
        return None, "land"
    if k == "car":
        if eco.has_car:
            return "이미 내 차예요", None
        ok, price = eco.buy_car(e["price"])
        return ((f"중고차를 {price:,}원에 샀어요! 차 옆에서 E로 탈 수 있어요" if ok
                 else f"돈이 모자라요 ({price:,}원 필요)"), "car" if ok else None)
    return f"{eun(e.get('label', ''))} 준비 중이에요", None
