"""달력 (P3): 한 턴 = 한 달. 이후 이자·정산·엔딩이 여기에 붙는다.
이 모듈은 OpenGL과 pygame을 모른다.
"""
MONTH_DAYS = 30
DAY_START, DAY_END = 6 * 60, 18 * 60     # 분: 해가 떠 있는 시간 6:00 ~ 18:00 (시계 UI의 반원)
WORK_END = 22 * 60                       # 분: 22:00이 되면 너무 피곤해서 농사일을 못 한다 (행동력 대신)
TIRED_STEPS = ((16 * 60, 1.5), (19 * 60, 2.0))   # 이 시각부터 농사일에 드는 시간 배율 (저녁엔 일이 더디다)


def clock_text(minute):
    """하루 시작부터의 분 -> '오전 9:20', '오후 2:40'"""
    h, m = divmod(int(minute), 60)
    ampm = "오전" if h < 12 else "오후"
    return f"{ampm} {(h - 1) % 12 + 1}:{m:02d}"


class Calendar:
    def __init__(self, month=3):
        self.month = month
        self.passed = 0            # 지난 달 수 (12가 되면 한 판 끝: 7단계)

    def next_month(self):
        self.month = self.month % 12 + 1
        self.passed += 1
