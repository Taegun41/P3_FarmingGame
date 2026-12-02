"""돈과 거래 (P3). 7단계 뒤쪽에서 빚·이자·정산이 여기에 들어온다.

가격은 data/items.json: "sell"은 상인이 사 주는 값, "buy"는 상인에게 사는 값(개당).
이 모듈은 OpenGL과 pygame을 모른다.
"""


class Economy:
    def __init__(self, money=0):
        self.money = int(money)

    def sell_all(self, inv, items, key):
        """key 물건을 전부 판다. (판 개수, 받은 돈)"""
        n = inv.count(key)
        if n == 0:
            return 0, 0
        gain = n * items[key]["sell"]
        inv.take(key, n)
        self.money += gain
        return n, gain

    def buy(self, inv, items, key, n):
        """key 물건을 n개 산다. (샀나, 값)"""
        cost = n * items[key]["buy"]
        if self.money < cost:
            return False, cost
        self.money -= cost
        inv.add(key, n)
        return True, cost
