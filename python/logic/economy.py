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
        self.borrowed = 0              # 지금까지 빌린 원금 합계 (추가 대출 조건)
        self.has_car = False           # P3: 박씨에게 중고차를 샀나 (사야 탈 수 있다)

    def buy_car(self, price):
        """중고차를 산다. (샀나, 값)"""
        if self.has_car or self.money < price:
            return False, price
        self.money -= price
        self.has_car = True
        return True, price

    # -- 대출 -----------------------------------------------------------------
    def take_loan(self, loan):
        self.loan = loan
        self.money += int(loan["amount"])
        self.debt += int(loan["amount"])
        self.rate = float(loan["rate"])
        self.borrowed += int(loan["amount"])

    EXTRA_RULE = 0.5               # 추가 대출: 남은 빚이 빌린 원금의 이 비율 이하일 때 (추후 조정)

    def can_extra_loan(self):
        return self.loan is not None and self.debt <= self.borrowed * self.EXTRA_RULE

    def extra_loan(self):
        """은행 추가 대출: 처음 대출과 같은 금액·이자율. 받은 돈(못 받으면 0)."""
        if not self.can_extra_loan():
            return 0
        amt = int(self.loan["amount"])
        self.money += amt
        self.debt += amt
        self.borrowed += amt
        return amt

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
