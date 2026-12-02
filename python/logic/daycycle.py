"""하루의 해 (P3): 시각 -> 해의 방향.

해는 6시에 동쪽(+x) 지평선에서 떠서 12시에 남쪽(+z) 하늘 높이 있다가 18시에 서쪽(-x)으로 진다.
타임랩스(main.py)와 일조량 측정(3·5단계)이 같은 함수를 쓰므로, 화면의 그림자와 측정값이 일치한다.
이 모듈은 OpenGL과 pygame을 모른다.
"""
import math

SUNRISE, SUNSET = 6.0, 18.0
SOUTH_TILT = 0.45      # 한낮에도 해가 남쪽으로 기울어 있다(그림자가 북쪽으로)


def sun_position(hour):
    """해가 있는 쪽을 가리키는 단위 벡터. 밤이면 None."""
    if not SUNRISE <= hour <= SUNSET:
        return None
    a = (hour - SUNRISE) / (SUNSET - SUNRISE) * math.pi        # 0(동) .. pi(서)
    p = (math.cos(a), max(math.sin(a), 0.06), SOUTH_TILT)      # 지평선 근처에서도 그림자가 너무 길어지지 않게
    n = math.sqrt(sum(c * c for c in p))
    return tuple(c / n for c in p)


def elevation(hour):
    """해의 높이 0(지평선·밤) .. 1(한낮)."""
    if not SUNRISE <= hour <= SUNSET:
        return 0.0
    return math.sin((hour - SUNRISE) / (SUNSET - SUNRISE) * math.pi)


def timelapse_hour(u, day_share=0.75):
    """타임랩스 하루 안의 진행 u(0~1) -> 시각. 낮(6~18시)에 day_share만큼 시간을 쓰고 밤은 빨리 지나간다."""
    if u < day_share:
        return SUNRISE + u / day_share * (SUNSET - SUNRISE)
    return (SUNSET + (u - day_share) / (1 - day_share) * 12.0) % 24.0
