import re
import io
import numpy as np
import pandas as pd
import streamlit as st
import altair as alt

st.set_page_config(page_title="인바디 분석 대시보드", layout="wide")
st.title("인바디 분석 대시보드")

# -----------------------------
# 유틸: 체형/체지방률 파싱
# -----------------------------
SHAPES = ["C자", "D자", "I자", "J자", "/자"]

def extract_shapes(text: str):
    if not isinstance(text, str):
        return []
    # 쉼표/슬래시/공백 분리도 함께 처리
    s = re.split(r"[,\s/]+", text.strip())
    # 원문 안에 형태 기호가 문장 중간에 있을 수도 있어서 보강 탐색
    found = set()
    for token in s:
        for key in SHAPES:
            if key in token:
                found.add(key)
    # 문장 전체에서도 재확인
    for key in SHAPES:
        if key in text:
            found.add(key)
    return list(found)

def extract_last_bodyfat(text: str):
    """문자열에서 마지막 등장하는 괄호/문장 내 퍼센트 수치(3~60 사이)를 우선 추출"""
    if not isinstance(text, str):
        return np.nan
    # 숫자(소수) + 선택적 % 기호
    nums = re.findall(r"([0-9]+(?:[.,][0-9]+)?)\s*%?", text)
    cands = []
    for m in nums:
        try:
            v = float(m.replace(",", ""))
            cands.append(v)
        except:
            pass
    if not cands:
        return np.nan
    # 뒤에서부터 3~60% 범위 우선, 없으면 마지막 값
    for v in cands[::-1]:
        if 3 <= v <= 60:
            return v
    return cands[-1]

# -----------------------------
# 파일 업로드
# -----------------------------
st.sidebar.header("데이터 업로드")
f = st.sidebar.file_uploader("엑셀(.xlsx) 또는 CSV 업로드", type=["xlsx", "csv"])
sheet = st.sidebar.text_input("엑셀 시트명 (비우면 첫 시트)", "")
st.sidebar.caption("※ 열 이름 예: '인바디 점수', '체형', '체지방률(%)' \n또는 '인바디 측정결과'(한 셀에 문장형 기록)")

if not f:
    st.info("왼쪽에서 파일을 올려주세요. (예: 점수·체형기호·체지방률 열 또는 인바디 측정결과 텍스트)")
    st.stop()

# 읽기
try:
    if f.name.lower().endswith(".xlsx"):
        if sheet.strip():
            df = pd.read_excel(f, sheet_name=sheet.strip())
        else:
            df = pd.read_excel(f)
    else:
        df = pd.read_csv(f)
except Exception as e:
    st.error(f"파일을 읽는 중 오류: {e}")
    st.stop()

st.subheader("원본 미리보기")
st.dataframe(df.head(20), use_container_width=True)

# -----------------------------
# 열 매핑(자동/수동)
# -----------------------------
with st.expander("열 매핑(필요시 수정)"):
    cols = list(df.columns)
    score_col = st.selectbox("인바디 점수 열", options=["(자동감지)"] + cols, index=0)
    shape_col = st.selectbox("체형 기호 열(없으면 비워두기)", options=["(자동감지/없음)"] + cols, index=0)
    fat_col   = st.selectbox("체지방률(%) 열(없으면 비워두기)", options=["(자동감지/없음)"] + cols, index=0)
    text_col  = st.selectbox("문장형 기록 열(예: '인바디 측정결과')", options=["(자동감지/없음)"] + cols, index=0)

def auto_pick(name_ko_list, fallback=None):
    # 이름 후보에 포함되는 첫 매칭
    lower_map = {c:str(c).lower():c for c in df.columns}
    for c in df.columns:
        cl = str(c).lower()
        for key in name_ko_list:
            if key in cl:
                return c
    return fallback

if score_col == "(자동감지)":
    score_col = auto_pick(["점수","score"], fallback=None)
if shape_col == "(자동감지/없음)":
    shape_col = auto_pick(["체형","기호","shape"], fallback=None)
if fat_col == "(자동감지/없음)":
    fat_col = auto_pick(["체지방","체지방률","body","fat","%"], fallback=None)
if text_col == "(자동감지/없음)":
    text_col = auto_pick(["측정결과","메모","비고","결과","inbody"], fallback=None)

# -----------------------------
# 정제: 체형/체지방률/점수 생성
# -----------------------------
work = df.copy()

# 점수
if score_col and score_col in work.columns:
    work["인바디 점수"] = pd.to_numeric(work[score_col], errors="coerce")
else:
    work["인바디 점수"] = np.nan

# 체형
if shape_col and shape_col in work.columns:
    # 콤마/슬래시/공백으로 분리 가능한 경우
    work["체형기호_raw"] = work[shape_col].astype(str).fillna("").apply(lambda s: ", ".join(extract_shapes(s)) if s else np.nan)
else:
    work["체형기호_raw"] = np.nan

# 체지방률
if fat_col and fat_col in work.columns:
    # % 기호 제거 후 숫자화
    work["체지방률(%)"] = pd.to_numeric(
        work[fat_col].astype(str).str.replace("%","",regex=False).str.strip(),
        errors="coerce"
    )
elif text_col and text_col in work.columns:
    work["체지방률(%)"] = work[text_col].apply(extract_last_bodyfat)
else:
    work["체지방률(%)"] = np.nan

# 텍스트에서 체형 보강
if (text_col and text_col in work.columns):
    txt_shapes = work[text_col].apply(lambda x: ", ".join(extract_shapes(str(x))) if pd.notna(x) else np.nan)
    work["체형기호_raw"] = work["체형기호_raw"].fillna(txt_shapes)

# 주요 체형(첫 항목)
def first_shape(x):
    if not isinstance(x, str) or not x.strip():
        return np.nan
    return re.split(r"\s*,\s*", x)[0]
work["체형기호_주요"] = work["체형기호_raw"].apply(first_shape)

# -----------------------------
# 사이드바 파라미터
# -----------------------------
st.sidebar.header("분석 파라미터")
bf_high = st.sidebar.number_input("고체지방 기준(%)", min_value=3.0, max_value=60.0, value=25.0, step=0.5)
score_bins = st.sidebar.text_input("점수 구간(콤마로 경계 나열)", "0,50,70,90,100")
score_edges = sorted(set([float(s) for s in score_bins.split(",") if s.strip() != ""]))

# -----------------------------
# 1) 체지방률 중심 분석
# -----------------------------
st.markdown("## 1️⃣ 체지방률 중심 분석")

bf = pd.to_numeric(work["체지방률(%)"], errors="coerce")
score = pd.to_numeric(work["인바디 점수"], errors="coerce")

bf_mean = float(np.nanmean(bf)) if bf.notna().any() else np.nan
bf_med  = float(np.nanmedian(bf)) if bf.notna().any() else np.nan
bf_min, bf_max = (float(np.nanmin(bf)), float(np.nanmax(bf))) if bf.notna().any() else (np.nan, np.nan)

c1, c2, c3, c4 = st.columns(4)
c1.metric("체지방률 평균(%)", f"{bf_mean:.2f}" if not np.isnan(bf_mean) else "N/A")
c2.metric("체지방률 중앙값(%)", f"{bf_med:.2f}" if not np.isnan(bf_med) else "N/A")
c3.metric("체지방률 최솟값(%)", f"{bf_min:.2f}" if not np.isnan(bf_min) else "N/A")
c4.metric("체지방률 최댓값(%)", f"{bf_max:.2f}" if not np.isnan(bf_max) else "N/A")

# 고체지방 그룹
high_mask = bf >= bf_high
n_all = int(bf.notna().sum())
n_high = int(high_mask.fillna(False).sum())
ratio_high = (n_high / n_all * 100) if n_all > 0 else np.nan

st.write(f"**고체지방(≥ {bf_high:.1f}%)**: {n_high}명 / 유효 {n_all}명 ({ratio_high:.1f}%)")

# 산점도 + 추세선
st.write("### 점수-체지방률 산점도(+추세선)")
sc_df = pd.DataFrame({"체지방률": bf, "인바디점수": score}).dropna()
if len(sc_df) >= 2:
    # 상관계수
    r = float(np.corrcoef(sc_df["체지방률"], sc_df["인바디점수"])[0,1])
    st.caption(f"상관계수 r = {r:.3f}")
    scatter = alt.Chart(sc_df).mark_point().encode(
        x=alt.X("체지방률:Q", title="체지방률(%)"),
        y=alt.Y("인바디점수:Q", title="인바디 점수")
    )
    trend = scatter.transform_regression("체지방률", "인바디점수").mark_line(color="red")
    st.altair_chart(scatter + trend, use_container_width=True)
else:
    st.warning("산점도를 그릴 충분한 유효 데이터가 없습니다.")

# -----------------------------
# 2) 체형 기호별 비교
# -----------------------------
st.markdown("## 2️⃣ 체형 기호(C/D/I/J)별 비교")

shape_counts = work["체형기호_주요"].value_counts(dropna=False).rename_axis("체형").reset_index(name="명수")
shape_counts["체형"] = shape_counts["체형"].astype(str)

col_a, col_b = st.columns(2)
with col_a:
    st.write("### 체형 분포")
    chart = alt.Chart(shape_counts).mark_bar().encode(
        x=alt.X("체형:N", sort="-y"),
        y=alt.Y("명수:Q"),
        tooltip=["체형","명수"]
    )
    st.altair_chart(chart, use_container_width=True)
with col_b:
    total = int(work["체형기호_주요"].notna().sum())
    st.dataframe(shape_counts.assign(비율=lambda d: (d["명수"]/total*100).round(1) if total>0 else np.nan),
                 use_container_width=True)

st.write("### 체형별 평균 체지방률 및 점수")
grp = work.groupby("체형기호_주요", dropna=False).agg(
    n=("체형기호_주요","size"),
    체지방률_평균=("체지방률(%)","mean"),
    점수_평균=("인바디 점수","mean")
).reset_index().rename(columns={"체형기호_주요":"체형"})
st.dataframe(grp, use_container_width=True)

# 복합 체형(원본 보관) 비교용 표
st.write("#### (참고) 복합 체형 원본 열")
st.dataframe(work[["체형기호_raw","체형기호_주요","체지방률(%)","인바디 점수"]].head(30), use_container_width=True)

# -----------------------------
# 3) 인바디 점수 & 위험지표
# -----------------------------
st.markdown("## 3️⃣ 인바디 점수와 건강 위험 지표")

if len(score_edges) >= 2:
    # 점수 구간 라벨 만들기
    bins = pd.IntervalIndex.from_breaks(score_edges, closed="left")
    work["점수구간"] = pd.cut(work["인바디 점수"], bins=bins)
    by_bin = work.groupby("점수구간").agg(
        인원수=("인바디 점수","size"),
        체지방률_평균=("체지방률(%)","mean")
    ).reset_index()
    st.write("### 점수 구간별 비교")
    st.dataframe(by_bin, use_container_width=True)

    # 구간별 체형 분포 시각화
    st.write("### 구간별 체형 분포(스택 가로 막대)")
    tmp = work.copy()
    tmp["체형"] = tmp["체형기호_주요"].astype(str)
    ct = tmp.pivot_table(index="점수구간", columns="체형", values="인바디 점수", aggfunc="count").fillna(0)
    ct_norm = (ct.T / ct.sum(axis=1)).T * 100
    ct_norm = ct_norm.reset_index().melt("점수구간", var_name="체형", value_name="비율")
    bar = alt.Chart(ct_norm).mark_bar().encode(
        y=alt.Y("점수구간:N", sort=None),
        x=alt.X("비율:Q", title="구성비(%)", stack="normalize"),
        color="체형:N",
        tooltip=["점수구간","체형","비율"]
    )
    st.altair_chart(bar, use_container_width=True)
else:
    st.warning("점수 구간 경계를 2개 이상 입력해 주세요. 예: 0,50,70,90,100")

# 저점수(≤60) & 고체지방(≥30%) 교집합
st.write("### 저점수 고위험군 (예: 점수 ≤ 60 & 체지방률 ≥ 30%)")
low_thr = st.number_input("저점수 기준(≤)", value=60, step=1)
highfat_thr = st.number_input("고체지방 기준(≥)", value=30, step=1)
risk = work[(work["인바디 점수"] <= low_thr) & (work["체지방률(%)"] >= highfat_thr)]
st.write(f"대상자: {len(risk)}명")
st.dataframe(risk, use_container_width=True)

# -----------------------------
# 다운로드
# -----------------------------
st.markdown("## ⬇️ 결과 다운로드")
out = work.copy()
buf = io.BytesIO()
with pd.ExcelWriter(buf, engine="xlsxwriter") as writer:
    out.to_excel(writer, index=False, sheet_name="정제데이터")
    grp.to_excel(writer, index=False, sheet_name="체형별집계")
    if len(score_edges) >= 2:
        by_bin.to_excel(writer, index=False, sheet_name="점수구간비교")
st.download_button("엑셀 다운로드 (정제데이터/집계 포함)", data=buf.getvalue(),
                   file_name="inbody_analysis.xlsx", mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")

st.success("완료! 사이드바 파라미터로 기준을 바꿔가며 확인해 보세요.")

