"""달력 (P3): 한 턴 = 한 달. 이후 이자·정산·엔딩이 여기에 붙는다.
이 모듈은 OpenGL과 pygame을 모른다.
"""
MONTH_DAYS = 30


class Calendar:
    def __init__(self, month=3):
        self.month = month
        self.passed = 0            # 지난 달 수 (12가 되면 한 판 끝: 7단계)

    def next_month(self):
        self.month = self.month % 12 + 1
        self.passed += 1
