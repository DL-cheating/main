"""여러 모델 결과를 합쳐 만드는 경고 (12/16 사용자 요청)

posture_suspect '손 내리고 숙임 (휴대폰 등 의심)':
  같은 자리에서 jh '손 책상 아래' 와 cj '깊게 숙임'(기울기 기록 중 bow_deep 포함) 이 동시에 이어지는 구간.
  휴대폰이 화면에 안 잡혀도 휴대폰을 볼 때의 자세를 잡으려는 것. 새 기준값 없음 (두 모델이 확정한 경고가 겹치는지만 봄).
  실시간 경고 시각 = 두 경고가 모두 뜬 뒤 (둘 중 늦은 alert_sec). 그 뒤에도 겹침이 이어질 때만.
  12/16 확인: test3 1건·test4 2건 중 2건이 실제 부정행위(휴대폰 아닌 쪽지·손 등), 부정행위5인 0건.
  ※ cj 기울기 이름(bow_deep)은 행동이 끝날 때 확정되므로, 실시간에선 깊게 숙임 여부를 그 순간의 숙임 특징으로 봐야 함
"""


def posture_suspect(events):
    out = []
    seats = {e["seat_id"] for e in events if e.get("seat_id")}
    f = lambda e, k: float(e[k]) if e.get(k) not in (None, "") else float(e["start_sec"])
    for s in sorted(seats):
        wr = [e for e in events if e.get("seat_id") == s and e["behavior"] == "wrist_under_desk"]
        bw = [e for e in events if e.get("seat_id") == s and e["behavior"] == "tilt" and "bow_deep" in e.get("detail", "")]
        for a in wr:
            for b in bw:
                s0, s1 = max(float(a["start_sec"]), float(b["start_sec"])), min(float(a["end_sec"]), float(b["end_sec"]))
                al = max(f(a, "alert_sec"), f(b, "alert_sec"), s0)
                if s1 > s0 and al <= s1:
                    out.append(dict(seat_id=s, behavior="posture_suspect", start_sec=s0, end_sec=s1, alert_sec=al,
                                    module="cj+jh", detail=f"손 책상 아래({a['start_sec']}~) + 깊게 숙임({b['start_sec']}~)"))
    return out
