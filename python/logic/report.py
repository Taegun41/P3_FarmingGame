"""한 달 결산 (P3): 잠에서 깨면 양피지에 지난달 농사 결과를 쭉 적고, 맨 밑에 한줄 평을 단다.

Farm.advance_month가 남긴 숫자(farm.report)를 글로만 바꾼다(그리기는 main.py draw_report).
퍼센트는 그달 초에 벼가 있던 칸 기준이고, 한 칸이 여러 일을 겪을 수 있어 더해도 100이 아니다.

한줄 평은 플레이어가 막을 수 있었던 피해만 본다:
  물 부족 1, 말라 죽음 2, 물 과다 1, 멧돼지 1, 허수아비 없는 칸의 참새 0.5,
  농약을 안 친 칸의 병충해 0.5, 지지대 없는 칸의 쓰러짐 0.5 (칸마다 점수)
  칸 수로 나눈 값이 CAREFUL 이상이면 "조금 더 주의가 필요하다", 아니면 "잘 하고 있다".
  가장 큰 원인에 맞춰 한 마디를 붙인다.
"""

CAREFUL = 0.3

TIPS = {                       # 가장 큰 원인 -> 한 마디 (주인공 독백 말투)
    "dry": "논 물을 아침마다 살펴보자.",
    "dead": "마른 논은 바로 물을 줘야겠다.",
    "wet": "물이 찰랑하면 더 주지 말자.",
    "beast": "울타리부터 둘러쳐야겠다.",
    "bird": "논 귀퉁이에 허수아비를 세워 보자.",
    "pest": "벌레가 돌기 전에 농약을 쳐 두자.",
    "rain": "지지대를 세워 비바람에 대비하자.",
}


def pct(k, n):
    return f"{round(100 * k / n)}%"


def verdict(r):
    """(한줄 평, 점수). 벼가 없으면 점수 None."""
    n = r["tiles"]
    if n == 0:
        return "아직 심은 벼가 없다... 벼부터 심어 보자.", None
    loss = {"dry": r["dry"], "dead": 2 * r["dead"], "wet": r["wet"], "beast": r["beast"],
            "bird": 0.5 * r["bird_open"], "pest": 0.5 * r.get("pest_open", 0), "rain": 0.5 * r.get("lodged_open", 0)}
    score = sum(loss.values()) / n
    if score >= CAREFUL:
        worst = max(loss, key=loss.get)
        return f"조금 더 주의가 필요하다. {TIPS[worst]}", score
    if score > 0:
        return "잘 하고 있다. 조금만 더 신경 쓰면 되겠다.", score
    return "잘 하고 있다. 이대로만 가자.", score


def lines(r, interest, debt):
    """양피지에 적을 [(왼쪽, 오른쪽)] 줄과 한줄 평."""
    n = r["tiles"]
    out = []
    if n:
        out.append(("벼를 심은 논", f"{n}칸"))
        out.append(("잘 자람", pct(r["grown"], n) + (f" (다 익음 {r['ripe']}칸)" if r["ripe"] else "")))
        out.append(("물 과다 - 성장 멈춤", pct(r["wet"], n)))
        out.append(("물 부족 - 잎 시듦", pct(r["dry"], n)))
        if r["dead"]:
            out.append(("말라 죽음", f"{r['dead']}칸"))
        out.append(("참새 피해", pct(r["bird"], n) + (f" (이삭 {r['bird_ears']}개)" if r["bird_ears"] else "")))
        out.append(("멧돼지 피해", pct(r["beast"], n) + (f" (이삭 {r['beast_ears']}개)" if r["beast_ears"] else "")))
        out.append(("병충해", pct(r["pest"], n)))
        if r.get("lodged"):
            out.append(("비바람에 쓰러짐", pct(r["lodged"], n)))
        out.append(("농약 친 논 / 지지대 세운 논", f"{pct(r.get('sprayed', 0), n)} / {pct(r.get('staked', 0), n)}"))
    out.append(("폭우", "왔음" if r["rain"] else "없음"))
    out.append(("이자", f"+{interest:,}원 (빚 {debt:,}원)"))
    return out, verdict(r)[0]
