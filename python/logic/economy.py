"""돈, 빚, 거래 (P3).

가격은 data/items.json: "sell"은 상인이 사 주는 값, "buy"는 상인에게 사는 값(개당).
대출은 data/loans.json: 시작할 때 고른 대출(난이도)의 돈을 받고, 갚지 않은 빚에 달마다 이자가 붙는다(복리).
엔딩 조건은 아직 없다(빚을 계속 갚아 나간다).
이 모듈은 OpenGL과 pygame을 모른다.
"""


class Economy:
    def __init__(self, money=0):
        self.money = int(money)
        self.debt = 0
        self.rate = 0.0                # 월 이자율
        self.loan = None               # 고른 대출 정보 (loans.json 한 항목)
        self.paid_interest = 0         # 지금까지 붙은 이자 합계

    # -- 대출 -----------------------------------------------------------------
    def take_loan(self, loan):
        self.loan = loan
        self.money += int(loan["amount"])
        self.debt += int(loan["amount"])
        self.rate = float(loan["rate"])

    def month_interest(self):
        """한 달 이자를 빚에 더한다. 붙은 이자를 돌려준다."""
        interest = round(self.debt * self.rate)
        self.debt += interest
        self.paid_interest += interest
        return interest

    def repay(self, amount=None):
        """빚을 갚는다(None이면 가진 만큼 전부). 실제로 갚은 돈을 돌려준다."""
        pay = min(self.money, self.debt, self.money if amount is None else int(amount))
        self.money -= pay
        self.debt -= pay
        return pay

    # -- 거래 -----------------------------------------------------------------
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
