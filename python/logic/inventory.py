"""인벤토리: 물건 이름 -> 개수 (P3).

물건의 이름·가격은 data/items.json에 있고, 여기는 개수만 센다.
이 모듈은 OpenGL과 pygame을 모른다. 화면은 main.py의 draw_inventory가 이 값을 읽어서 그린다.
"""


class Inventory:
    def __init__(self, start=None):
        self.items = {k: int(n) for k, n in (start or {}).items()}

    def count(self, key):
        return self.items.get(key, 0)

    def add(self, key, n=1):
        if n > 0:
            self.items[key] = self.count(key) + n

    def take(self, key, n=1):
        """n개를 꺼낸다. 모자라면 아무것도 꺼내지 않고 False."""
        if self.count(key) < n:
            return False
        self.items[key] -= n
        return True
