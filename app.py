import os
from pathlib import Path
from datetime import date
import streamlit as st
from dotenv import load_dotenv
from core import CITIES, retrieve, validate_request, example_plan, generate_plan, export_markdown

# 현재 프로젝트 범위 안에서만 .env를 탐색합니다. 배포에서는 st.secrets를 사용합니다.
root = Path(__file__).resolve().parent
for parent in (root, *list(root.parents)[:2]):
    if (parent / ".env").is_file():
        load_dotenv(parent / ".env", override=False, encoding="utf-8-sig")
        break

st.set_page_config(page_title="전북 한바퀴", page_icon="🌿", layout="wide")
st.markdown("### 🌿 전북 한바퀴")
st.title("하루부터 일주일까지, 나의 전북 여행")
st.write("전주 전통문화, 군산 근대문화, 익산 역사유적을 여행 일정으로 연결하세요.")
st.caption("공식 자료 요약 10곳 · 자료 확인일 2026-11-23 · 실시간 운영·교통·예약 정보 미제공")

def setting(name):
    try:
        return st.secrets.get(name, "") or os.getenv(name, "")
    except Exception:
        return os.getenv(name, "")

with st.sidebar:
    st.header("실행 설정")
    mode = st.radio("실행 모드", ["화면 확인용 예시", "Gemini AI"])
    key = setting("GOOGLE_API_KEY") or setting("GEMINI_API_KEY")
    if key:
        st.success("API 키 설정을 불러왔습니다.")
    elif mode == "Gemini AI":
        key = st.text_input("Gemini API 키", type="password")
    model = st.text_input("Gemini 모델 ID", value=setting("GEMINI_MODEL") or "gemini-3.1-pro-preview")
    st.caption("본인 계정에서 사용 가능한 모델을 선택하세요. API 사용 요금과 한도가 적용될 수 있습니다.")
    st.link_button("Google AI Studio", "https://aistudio.google.com/")
    st.info("예시 모드는 화면 확인용입니다. AI 호출을 수행하지 않습니다.")

with st.form("trip"):
    cities = st.multiselect("여행할 도시", CITIES, default=["전주"])
    a,b = st.columns(2)
    start = a.date_input("출발일", value=date.today(), min_value=date.today())
    end = b.date_input("종료일", value=date.today(), min_value=date.today())
    a,b,c = st.columns(3)
    people = a.number_input("인원", 1, 10, 1)
    budget = b.number_input("1인 전체 여행 예산 (숙박 포함, 원)", 0, 5000000, 150000, step=10000)
    transport = c.selectbox("이동수단", ["도보·대중교통", "자가용"])
    interests = st.multiselect("관심사", ["역사","문화","산책","사진"], default=["역사","산책"])
    note = st.text_area("추가 조건", max_chars=1000, placeholder="예: 부모님과 함께, 하루 방문 장소는 두 곳으로")
    st.caption("1~7일, 하루 한 도시 기준입니다. 한 도시에서 여러 날 머물 수도 있습니다.")
    submitted = st.form_submit_button("여행 일정 만들기", type="primary")

def run(r, docs, revision="", previous=""):
    if mode == "화면 확인용 예시":
        return example_plan(r, docs)
    if not key:
        raise ValueError(".env 또는 서버 Secrets에 Gemini API 키를 설정해 주세요.")
    if not model.strip():
        raise ValueError("Gemini 모델 ID를 입력해 주세요.")
    return generate_plan(r, docs, key, model.strip(), revision, previous)

if submitted:
    request = dict(cities=cities, start_date=str(start), end_date=str(end),
        people=int(people), budget=int(budget), transport=transport, interests=interests, note=note)
    try:
        validate_request(request)
        docs = retrieve(cities, interests, note)
        with st.spinner("선택한 날짜에 맞춰 여행을 구성하고 있습니다…"):
            plan = run(request, docs)
        st.session_state["result_v2"] = dict(request=request, docs=docs, plan=plan, mode=mode)
    except ValueError as exc:
        st.error(str(exc))
    except Exception:
        st.error("AI 호출에 실패했습니다. 키·모델 권한·사용 한도·네트워크를 확인해 주세요. 기존 결과는 유지됩니다.")

result = st.session_state.get("result_v2")
if result:
    st.divider()
    r, plan, docs = result["request"], result["plan"], result["docs"]
    source = {p["id"]:p for p in docs}
    a,b,c = st.columns(3)
    a.metric("여행 기간", f"{len(plan.days)-1}박 {len(plan.days)}일" if len(plan.days)>1 else "당일")
    b.metric("여행 도시", " · ".join(r["cities"]))
    c.metric("1인 전체 예산 한도", f"{r['budget']:,}원")
    st.caption(f"생성 모드: {result['mode']} · 입력을 바꾼 경우 다시 생성해 주세요.")
    st.write(plan.summary)
    for i, day in enumerate(plan.days, 1):
        with st.expander(f"{i}일차 · {day.date} · {day.city}", expanded=True):
            rows = [dict(구간=a.period, 장소=source[a.source_id]["name"] if a.source_id else "식사·휴식",
                         활동=a.description, 출처=a.source_id or "별도 확인") for a in day.activities]
            st.dataframe(rows, hide_index=True, use_container_width=True)
            st.write("숙박 지역 제안:", day.lodging_area)
    st.subheader("예산과 이동")
    st.write(plan.budget_note)
    st.write(plan.transport_note)
    st.subheader("방문 전 확인사항")
    for check in plan.checks:
        st.write("- "+check)
    if result["mode"] == "Gemini AI":
        with st.form("revision"):
            revision = st.text_input("일정 수정 요청", max_chars=1000, placeholder="예: 하루 일정을 더 여유롭게 바꿔 주세요")
            update = st.form_submit_button("일정 수정")
        if update:
            if mode != "Gemini AI" or not revision.strip():
                st.warning("Gemini AI 모드에서 수정 요청을 입력해 주세요.")
            else:
                try:
                    with st.spinner("기존 조건을 유지하면서 일정을 수정하고 있습니다…"):
                        updated = run(r, docs, revision, plan.model_dump_json())
                    result["plan"] = updated
                    st.session_state["result_v2"] = result
                    st.rerun()
                except ValueError as exc:
                    st.error(str(exc))
                except Exception:
                    st.error("수정에 실패했습니다. 기존 일정은 유지됩니다.")
    with st.expander("공식 참고 자료와 출처"):
        st.caption("모델에 전달한 자료입니다. 인용 일치 검사는 수행하지만 생성 설명의 모든 사실을 자동 검증하지는 않습니다.")
        for p in docs:
            st.markdown(f"**[{p['id']}] {p['name']}** — {p['summary']}")
            st.link_button(p["name"]+" 공식 자료", p["url"])
    md = export_markdown(plan, r, docs)
    st.download_button("일정 저장 (.md)", md, "jeonbuk_trip.md", "text/markdown")
    st.download_button("일정 데이터 저장 (.json)", plan.model_dump_json(indent=2),
                       "jeonbuk_trip.json", "application/json")
else:
    for col, title, body in zip(st.columns(3), CITIES,
            ["한옥과 전통문화","근대문화유산","백제 역사와 유적"]):
        col.subheader(title)
        col.write(body)

