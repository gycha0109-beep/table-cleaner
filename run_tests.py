#!/usr/bin/env python3
"""
표 정리기(disquiet-tool/index.html) 동작 테스트.

헤드리스 Chromium(Playwright)으로 file:// 페이지를 열어 세 표본을 실제로 붙여넣고
"표 정리하기"를 누른 뒤, 화면의 요약·미리보기 표·다운로드된 CSV를 검사한다.

실행:
  LD_LIBRARY_PATH=<chromium libs> python3 disquiet-tool/test/run_tests.py
결과:
  disquiet-tool/test/results.json, disquiet-tool/test/results.md
  disquiet-tool/screenshot.png
"""
import csv
import io
import json
import os
import sys
from datetime import datetime, timezone, timedelta
from pathlib import Path

from playwright.sync_api import sync_playwright

TEST_DIR = Path(__file__).resolve().parent
TOOL_DIR = TEST_DIR.parent
ROOT = TOOL_DIR.parent
FIX = TEST_DIR / "fixtures"
PAGE_URL = (TOOL_DIR / "index.html").as_uri()

results = []


def record(name, passed, detail, numbers=None):
    results.append({
        "name": name,
        "passed": bool(passed),
        "detail": detail,
        "numbers": numbers or {},
    })
    print(("PASS  " if passed else "FAIL  ") + name + " — " + detail)


def set_options(page, **opts):
    """opts: header, dedupe, trim, fix, drop_empty, dates, phones (True/False)"""
    mapping = {
        "header": "#optHeader",
        "dedupe": "#optDedupe",
        "trim": "#optTrim",
        "fix": "#optFix",
        "drop_empty": "#optDropEmpty",
        "dates": "#optDates",
        "phones": "#optPhones",
    }
    for key, sel in mapping.items():
        if key not in opts:
            continue
        want = bool(opts[key])
        if page.is_checked(sel) != want:
            if want:
                page.check(sel)
            else:
                page.uncheck(sel)


def load_sample(page, path, **opts):
    set_options(page, **opts)
    text = Path(path).read_text(encoding="utf-8")
    page.fill("#inputText", text)
    page.wait_for_timeout(350)  # 입력 디바운스(refreshMeta) 대기
    page.click("#btnProcess")
    page.wait_for_timeout(120)
    return page.evaluate("() => window.__lastResult")


def main():
    started = datetime.now(timezone(timedelta(hours=9))).isoformat(timespec="seconds")
    with sync_playwright() as p:
        browser = p.chromium.launch()
        ctx = browser.new_context(viewport={"width": 1280, "height": 950})
        page = ctx.new_page()
        console_errors = []
        page.on("pageerror", lambda e: console_errors.append(str(e)))
        page.goto(PAGE_URL)
        page.wait_for_timeout(200)

        # ---------- (a) 중복 3행 포함 10행 CSV ----------
        res = load_sample(page, FIX / "sample-a.csv",
                          header=True, dedupe=True, trim=True, fix=True,
                          drop_empty=True, dates=False, phones=False)
        st = res["stats"]
        names = [r[0] for r in res["rows"]]
        tbody_rows = page.locator("#resultTable tbody tr").count()
        note = page.inner_text("#summaryNote")
        ok_a = (
            st["input"] == 10 and st["output"] == 7 and st["dup"] == 3
            and len(res["rows"]) == 7
            and names == ["김민수", "이지은", "박서준", "최유나", "정도윤", "한소희", "오세훈"]
            and tbody_rows == 7
            and "7행" in note
        )
        record(
            "A. 중복 3행 포함 10행 CSV — 전체 열 기준 중복 제거",
            ok_a,
            f"입력 {st['input']}행 → 출력 {st['output']}행, 중복 {st['dup']}행 제거, 화면 표 {tbody_rows}행",
            {"input_rows": st["input"], "output_rows": st["output"], "removed_duplicates": st["dup"],
             "preview_rows": tbody_rows, "note": note},
        )

        # ---------- (a-2) 선택한 열(부서)만 기준으로 중복 제거 ----------
        chips = page.locator("#columnChips input.dedupe-col")
        # index 0=이름, 1=부서, 2=이메일, 3=입사일 → 부서만 남기고 해제
        chips.nth(0).uncheck()
        chips.nth(2).uncheck()
        chips.nth(3).uncheck()
        page.wait_for_timeout(150)
        res2 = page.evaluate("() => window.__lastResult")
        st2 = res2["stats"]
        depts = [r[1] for r in res2["rows"]]
        ok_a2 = (
            st2["output"] == 5 and st2["dup"] == 5
            and depts == ["영업팀", "마케팅팀", "개발팀", "인사팀", "재무팀"]
        )
        record(
            "A-2. 선택한 열(부서) 기준 중복 제거",
            ok_a2,
            f"입력 {st2['input']}행 → 출력 {st2['output']}행, 중복 {st2['dup']}행 제거, 남은 부서 {depts}",
            {"input_rows": st2["input"], "output_rows": st2["output"], "removed_duplicates": st2["dup"]},
        )
        # 열 선택 원복
        for i in (0, 2, 3):
            chips.nth(i).check()
        page.wait_for_timeout(120)

        # ---------- (b) 쉼표·따옴표로 깨진 CSV ----------
        b_text = (FIX / "sample-b.csv").read_text(encoding="utf-8")
        naive_counts = [len(line.split(",")) for line in b_text.strip("\n").split("\n")]
        res_b = load_sample(page, FIX / "sample-b.csv",
                            header=True, dedupe=True, trim=True, fix=True,
                            drop_empty=True, dates=False, phones=False)
        stb = res_b["stats"]
        expected_b = [
            ["무선 키보드, 블랙", "기본", "32900", "배송비 별도, 제주 제외"],
            ["USB-C 케이블 2m", '1개, "특가" 세트', "5900", "재고 있음"],
            ["마우스 패드", "대형, 90x40cm", "12900", '선물 포장 "가능"'],
            ["모니터 받침대", "원목", "24900", "조립 필요"],
            ["스탠드 조명", "화이트", "19900", "서울, 강남 배송"],
        ]
        ok_b = (
            res_b["header"] == ["상품명", "옵션", "가격", "비고"]
            and res_b["rows"] == expected_b
            and res_b["colCount"] == 4
            and stb["input"] == 5 and stb["output"] == 5 and stb["repaired"] == 1
            and all(len(r) == 4 for r in res_b["rows"])
        )
        record(
            "B. 쉼표·따옴표로 깨진 CSV 복구",
            ok_b,
            f"입력 {stb['input']}행 → 출력 {stb['output']}행(4열), CSV 복구 {stb['repaired']}건. "
            f"단순 쉼표 분리(split)로는 행별 열 수가 {naive_counts}로 어긋나지만 따옴표 인식 파서는 모두 4열",
            {"input_rows": stb["input"], "output_rows": stb["output"], "repaired_rows": stb["repaired"],
             "columns": res_b["colCount"], "naive_split_column_counts": naive_counts,
             "output_rows_data": res_b["rows"]},
        )

        # (b) CSV 다운로드가 같은 데이터를 담는지 확인
        with page.expect_download(timeout=5000) as dl_info:
            page.click("#btnDownload")
        dl = dl_info.value
        dl_bytes = Path(dl.path()).read_bytes()
        dl_text = dl_bytes.decode("utf-8-sig")
        parsed_dl = list(csv.reader(io.StringIO(dl_text)))
        ok_b_dl = (
            dl_bytes.startswith(b"\xef\xbb\xbf")
            and parsed_dl[0] == ["상품명", "옵션", "가격", "비고"]
            and parsed_dl[1:] == expected_b
            and dl.suggested_filename.endswith(".csv")
        )
        record(
            "B-2. 결과 CSV 다운로드(UTF-8 BOM) 내용 일치",
            ok_b_dl,
            f"다운로드 파일 {dl.suggested_filename}, {len(parsed_dl) - 1}개 데이터 행, 헤더+행 모두 화면 결과와 일치",
            {"download_rows": len(parsed_dl) - 1, "bom": dl_bytes[:3] == b"\xef\xbb\xbf",
             "filename": dl.suggested_filename},
        )

        # ---------- (c) 빈칸·공백 섞인 표(탭 구분) ----------
        res_c = load_sample(page, FIX / "sample-c.tsv",
                            header=True, dedupe=True, trim=True, fix=True,
                            drop_empty=True, dates=True, phones=True)
        stc = res_c["stats"]
        expected_c = [
            ["김민수", "010-1234-5678", "2024-03-02", "영업팀 신규"],
            ["이지은", "010-1234-5678", "2024-11-05", ""],
            ["박서준", "010-1234-5678", "2023-11-15", "신규 고객"],
        ]
        info = page.inner_text("#inputInfo")
        ok_c = (
            res_c["header"] == ["이름", "전화번호", "날짜", "메모"]
            and res_c["rows"] == expected_c
            and res_c["delimiter"] == "\t"
            and stc["input"] == 4 and stc["output"] == 3
            and stc["empty"] == 1 and stc["dup"] == 0 and stc["repaired"] == 0
            and "탭" in info
        )
        record(
            "C. 빈칸·공백 섞인 탭 표 — 탭 자동 감지 + 공백 정리 + 빈 행 삭제 + 날짜·전화번호 통일",
            ok_c,
            f"탭 구분 자동 감지, 입력 {stc['input']}행(공백뿐인 행 포함) → 출력 {stc['output']}행, "
            f"빈 행 {stc['empty']}개 삭제, 날짜 3개·전화번호 3개 형식 통일",
            {"input_rows": stc["input"], "output_rows": stc["output"], "empty_rows_removed": stc["empty"],
             "repaired_rows": stc["repaired"], "delimiter": "tab", "input_info": info,
             "output_rows_data": res_c["rows"]},
        )

        # ---------- (d) 모바일 뷰포트 가로 넘침 없음 ----------
        m = browser.new_context(viewport={"width": 390, "height": 844})
        mp = m.new_page()
        mp.goto(PAGE_URL)
        mp.fill("#inputText", b_text)
        mp.wait_for_timeout(350)
        mp.click("#btnProcess")
        mp.wait_for_timeout(150)
        overflow = mp.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
        ok_m = overflow <= 1
        record(
            "D. 모바일(390px) 반응형 — 가로 넘침 없음",
            ok_m,
            f"390px 뷰포트에서 가로 넘침 {overflow}px",
            {"overflow_px": overflow},
        )
        m.close()

        # ---------- 스크린샷 (디스콰이엇 제품 등록용) ----------
        shot = ctx.new_page()
        shot.set_viewport_size({"width": 1280, "height": 950})
        shot.goto(PAGE_URL)
        shot.wait_for_timeout(200)
        shot.click('[data-sample="dup"]')
        shot.wait_for_timeout(500)
        shot.screenshot(path=str(TOOL_DIR / "screenshot.png"), full_page=True)
        shot.close()

        # 콘솔 페이지 오류 없음
        record(
            "E. 페이지 스크립트 오류 없음",
            len(console_errors) == 0,
            "pageerror 0건" if not console_errors else "; ".join(console_errors),
            {"page_errors": console_errors},
        )

        browser.close()

    passed = sum(1 for r in results if r["passed"])
    summary = {
        "started_at": started,
        "page": str(TOOL_DIR / "index.html"),
        "passed": passed,
        "failed": len(results) - passed,
        "total": len(results),
        "all_passed": passed == len(results),
        "tests": results,
    }
    (TEST_DIR / "results.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    lines = [
        "# 표 정리기 테스트 결과",
        "",
        f"- 실행 시각: {started}",
        f"- 대상: `{TOOL_DIR.name}/index.html` (헤드리스 Chromium / Playwright)",
        f"- 요약: **{passed}/{len(results)} 통과**" + (" — 전부 통과" if passed == len(results) else " — 실패 있음"),
        "",
        "| 테스트 | 결과 | 실제 숫자·내용 |",
        "|---|---|---|",
    ]
    for r in results:
        d = r["detail"].replace("|", "\\|")
        lines.append(f"| {r['name']} | {'통과' if r['passed'] else '실패'} | {d} |")
    lines += [
        "",
        "## 표본 파일",
        "- `fixtures/sample-a.csv` — 중복 3행 포함 10행 CSV",
        "- `fixtures/sample-b.csv` — 쉼표·따옴표가 든 값을 따옴표로 감싼 행 + 열이 넘친 행 1개",
        "- `fixtures/sample-c.tsv` — 빈칸·공백·공백뿐인 행이 섞인 탭 구분 표",
        "",
        "## 다시 실행",
        "```bash",
        "python3 disquiet-tool/test/run_tests.py",
        "```",
    ]
    (TEST_DIR / "results.md").write_text("\n".join(lines) + "\n", encoding="utf-8")

    print(f"\n{passed}/{len(results)} passed")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
