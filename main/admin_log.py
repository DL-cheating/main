"""감독관이 보낸 데이터(main/uploads/*/*/log_*.json) → 관리자 화면 '전체 기록' 형식 (yh-front admin.js 의 events.json 과 같은 모양)

    { examId, startedAt, endedAt, events: [{ time, behavior, seat, name, examNo, room }] }

- 시험(·고사실)마다 가장 최근 기록 파일 하나를 씀 (같은 시험을 여러 번 재생해 본 경우 마지막 것)
- time = 감지가 기록된 실제 시각 (HH:MM:SS)
- behavior = 관리자 화면 키. 관리자 표에 칸이 있는 것: look away glasses earL earR tilt wrist
  표에 칸이 없는 것(note pass phone write posture)은 기록에는 넣음 → 알림 건수·영상 검토 구간에는 나오고 누적 점수에는 안 들어감
- 나중에 취소된 경고(cj 귀: 끝나고 검증 탈락)는 뺌
"""
import csv
from pathlib import Path

# 서버 행동 코드 → 관리자 화면 키 (ear_touch 는 상세의 left_ear/right_ear 로 나눔)
KEY = {"tilt": "tilt", "absent": "away", "wrist_under_desk": "wrist", "glasses_on": "glasses", "glasses_off": "glasses",
       "looking_around": "look", "note": "note", "passing": "pass", "passing_suspect": "pass", "phone_use": "phone",
       "writing_after_end": "write", "posture_suspect": "posture"}
# 행동코드 열이 없던 예전 기록(12/16)용: 화면 이름 → 서버 행동 코드 (예전 이름 포함)
LABEL = {"귀 만지기": "ear_touch", "몸 기울기": "tilt", "안경 착용": "glasses_on", "안경 벗음": "glasses_off",
         "자리 비움": "absent", "손 책상 아래": "wrist_under_desk", "쪽지 사용": "note", "쪽지 의심": "note", "쪽지 사용 의심": "note", "물건 건네기 의심": "passing",
         "물건 건네기": "passing", "물건 건네기 의심": "passing", "두리번거리기": "looking_around", "두리번거림": "looking_around",
         "휴대폰 사용": "phone_use", "휴대폰 사용 의심": "phone_use", "종료 후 작성": "writing_after_end",
         "손 내리고 숙임 (휴대폰 등 의심)": "posture_suspect"}
CANCEL = " 취소"


def admin_key(code, detail):
    if code == "ear_touch":
        return "earR" if "right_ear" in (detail or "") else "earL"
    return KEY.get(code)


def read_log(path):
    """기록 파일 하나 → (examId, 고사실, 관리자 형식 dict)"""
    rows = list(csv.DictReader(open(path, encoding="utf-8-sig")))
    exam = next((r["시험"] for r in rows if r.get("시험")), "")
    room = next((r.get("고사실", "") for r in rows if r.get("고사실")), "")
    hhmmss = lambda r: r["기록시각"][-8:]
    started = next((hhmmss(r) for r in rows if r["구분"] == "시험 시작"), "")
    ended = next((hhmmss(r) for r in rows if r["구분"] == "시험 종료"), "")
    det = [r for r in rows if r["구분"] == "감지"]
    # 취소 줄 → 같은 좌석·행동·시작의 원래 경고를 뺌
    cancelled = {(r["좌석"], r["행동"][: -len(CANCEL)], r["행동 시작(초)"]) for r in det if r["행동"].endswith(CANCEL)}
    events = []
    for r in det:
        if r["행동"].endswith(CANCEL) or (r["좌석"], r["행동"], r["행동 시작(초)"]) in cancelled:
            continue
        code = r.get("행동코드") or LABEL.get(r["행동"])
        key = admin_key(code, r.get("상세"))
        if not key:
            continue
        vt = r.get("영상시각(초)") or r.get("행동 시작(초)") or ""
        events.append(dict(time=hhmmss(r), behavior=key, seat=r["좌석"], name=r["이름"], examNo=r["수험번호"], room=room,
                           t=float(vt) if vt else None))           # t = 녹화 영상 속 시각(초) → 관리자 영상 검토에서 그 장면으로 이동
    start_detail = next((r.get("상세", "") for r in rows if r["구분"] == "시험 시작"), "")
    video = start_detail[3:].strip() if start_detail.startswith("영상 ") else ""   # '영상 T1_test3' → 재생한 영상 이름
    # 감독관이 입실 체크한 수험생 (관리자 '실제 기록' 시험의 수험자 목록 = 이 사람들만)
    present = [dict(seat=r["좌석"], name=r["이름"], examNo=r["수험번호"], room=room) for r in rows if r["구분"] == "입실"]
    return exam, room, dict(examId=exam, startedAt=started, endedAt=ended or (events[-1]["time"] if events else ""), events=events,
                            video=video, present=present)


def _secs(clock):
    """'HH:MM:SS' → 초 (잘못된 값은 None)"""
    try:
        h, m, sec = (int(v) for v in clock.split(":"))
        return h * 3600 + m * 60 + sec
    except (ValueError, AttributeError):
        return None


def read_upload(path):
    """감독관 '데이터 전송'으로 받은 운영 로그(JSON) → (examId, 고사실, 관리자 형식 dict)
    경고 목록(alerts)이 행동 기록, 학생 목록(students)의 present 가 입실 여부 (입실 안 한 사람 = 결시)"""
    import datetime
    import json
    d = json.loads(Path(path).read_text(encoding="utf-8"))
    exam = d.get("supervisor", {}).get("examId", "")
    room = d.get("exam", {}).get("room", "")
    ses = d.get("session", {})
    sent = datetime.datetime.fromisoformat(d["sentAt"].replace("Z", "+00:00")).astimezone()   # 보낸 시각(이 PC 시간대)
    start = sent - datetime.timedelta(milliseconds=ses.get("elapsedMs", 0))                    # 촬영 시작 시각
    events = []
    for a in d.get("alerts", []):
        label = a.get("action", "")
        if label.endswith(CANCEL):
            continue
        code = LABEL.get(label)
        key = admin_key(code, a.get("why"))
        sec = _secs(a.get("time"))
        if not key or sec is None:
            continue
        vt = _secs(a.get("videoTime"))
        events.append(dict(time=(start + datetime.timedelta(seconds=sec)).strftime("%H:%M:%S"), behavior=key, seat=a.get("seat", ""),
                           name=a.get("name", ""), examNo=a.get("examNo", ""), room=room, t=float(vt) if vt is not None else None))
    present = [dict(seat=s["seat"], name=s["name"], examNo=s["examNo"], room=room) for s in d.get("students", []) if s.get("present")]
    return exam, room, dict(examId=exam, startedAt=start.strftime("%H:%M:%S"), endedAt=sent.strftime("%H:%M:%S"),
                            events=events, video=ses.get("video", ""), present=present)


def admin_events(uploads_dir):
    """시험별 관리자 기록 목록 — 감독관이 '데이터 전송'으로 보낸 로그만 씀 (보내기 전에는 기록 없음).
    같은 시험·고사실은 가장 최근에 받은 것, 고사실이 여러 개면 합침"""
    latest = {}
    for p in sorted(Path(uploads_dir).glob("*/*/log_*.json")):      # 파일 이름이 log_날짜_시각 → 뒤의 것이 최근
        try:
            exam, room, d = read_upload(p)
        except (KeyError, ValueError, OSError):
            continue
        if exam:
            latest[(exam, room)] = (p, d)
    out = {}
    for (exam, room), (p, d) in sorted(latest.items()):
        o = out.setdefault(exam, dict(examId=exam, startedAt=d["startedAt"], endedAt=d["endedAt"], events=[], files=[],
                                      video=d.get("video", ""), present=[]))
        o["startedAt"] = min(o["startedAt"], d["startedAt"]) if o["startedAt"] and d["startedAt"] else o["startedAt"] or d["startedAt"]
        o["endedAt"] = max(o["endedAt"], d["endedAt"])
        o["events"] += d["events"]
        o["present"] += d.get("present", [])
        o["files"].append(str(p.relative_to(Path(uploads_dir))))
    for o in out.values():
        o["events"].sort(key=lambda e: e["time"])
    return list(out.values())
