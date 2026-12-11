"""End-to-end test: synthetic LYAPI responses (shaped exactly like the field
maps in LYAPI's libraries/LYAPI/Type/*.php) → ingestion → NLP → metrics →
export. Requires a disposable Postgres with pgvector:

    TCM_TEST_DATABASE_URL=postgresql://tcm:tcm@localhost:5432/tcm_test pytest

The data below is SYNTHETIC test data, not real legislators.
"""
from __future__ import annotations

import json
import os
from urllib.parse import parse_qs, unquote, urlparse

import httpx
import psycopg
import pytest

from tcm.db import DB_DIR, migrate, run_sql_file
from tcm.ingest import bills, legislators, speeches, votes
from tcm.lyapi import LYAPI
from tcm.raw_store import RawStore
from tcm.transform import nlp_run

DB_URL = os.environ.get("TCM_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(not DB_URL, reason="set TCM_TEST_DATABASE_URL to run")

RULING = ["甲一號", "甲二號", "甲三號", "甲四號"]
OPPO = ["乙一號", "乙二號", "乙三號", "乙四號"]


def _legislators():
    out = []
    for i, n in enumerate(RULING + OPPO):
        party = "民主進步黨" if n in RULING else "中國國民黨"
        com = "社會福利及衛生環境委員會" if i % 2 == 0 else "財政委員會"
        out.append({"屆": 11, "委員姓名": n, "黨籍": party, "黨團": party, "選區名稱": f"測試選區{i}",
                    "委員會": [f"第11屆第1會期：{com}"], "是否離職": "否", "歷屆立法委員編號": 9000 + i})
    return out


COMMITTEES = [{"委員會代號": 26, "委員會名稱": "社會福利及衛生環境委員會", "委員會類別": "常設委員會"},
              {"委員會代號": 20, "委員會名稱": "財政委員會", "委員會類別": "常設委員會"}]

BILLS = [
    {"議案編號": "B001", "議案名稱": "長期照顧服務法第十五條條文修正草案", "提案人": ["甲一號"],
     "連署人": ["甲二號", "乙一號"], "提案日期": "2024-03-01", "議案狀態": "三讀",
     "議案流程": [{"狀態": "交付審查"}, {"狀態": "委員會審查"}, {"狀態": "三讀"}],
     "對照表": [{"rows": [{"修正": "長照基金來源如下：一、政府預算撥充。二、菸品健康福利捐。",
                         "現行": "長照基金來源如下：一、政府預算撥充。"}]}]},
    {"議案編號": "B002", "議案名稱": "所得稅法第五條條文修正草案", "提案人": ["乙一號"],
     "連署人": ["乙二號"], "提案日期": "2024-03-05", "議案狀態": "交付審查",
     "議案流程": [{"狀態": "交付審查"}],
     "對照表": [{"rows": [{"修正": "第五條　本法所稱主管機關，為財政部。", "現行": "第五條　本法所稱主管機關為財政部"}]}]},
    {"議案編號": "B003", "議案名稱": "某黨團提案", "提案人": ["某某立法院黨團"], "連署人": [],
     "提案日期": "2024-03-06", "議案狀態": "交付審查"},
]


def _votes():
    out = []
    for k in range(12):
        close = k < 4      # first 4 roll-calls are controversial (margin < 15%)
        yes = RULING[:] if close else RULING + OPPO[:3]
        no = OPPO[:3] if close else []
        absent = [OPPO[3]]
        # 甲四號 breaks with the caucus on roll-call 0
        if k == 0:
            yes.remove("甲四號"); no.append("甲四號")
        out.append({"表決代碼": f"V{k:03d}", "屆": 11, "會議代碼": "院會-11-1-5",
                    "表決時間": "中華民國113年3月15日 上午10時42分02秒", "表決議題": f"測試表決{k}",
                    "表決結果": {"出席人數": len(yes) + len(no), "贊成人數": len(yes), "反對人數": len(no), "棄權人數": 0},
                    "贊成": yes, "反對": no, "棄權": [], "未投票": absent})
    return out


SUB = ("請問部長，依據長期照顧服務法第十五條，長照基金今年短少一百二十億元，缺口占總預算百分之十二，"
       "請在一個月內提出書面報告說明財源補足期程，並檢討菸捐挹注的比例。")
RHET = "這個政府真的太離譜了，人民都看在眼裡，大家都非常失望，這樣下去國家怎麼辦呢，真的令人痛心，完全不能接受。"


def _speeches(meet_id):
    blocks, seq = [], 0
    for t, n in enumerate(RULING + OPPO):
        text = "謝謝主席。" + (SUB * 4 if n in ("甲一號", "乙一號") else (SUB + RHET * 10))
        blocks.append({"發言編號": f"S-{seq:04d}", "會議代碼": meet_id, "會議種類": "委員會", "會期": 1,
                       "委員會代號": [26], "日期": "2024-03-20", "順序": seq, "質詢輪次": t,
                       "發言者": n, "內文": text, "字數": len(text),
                       "來源網址": f"https://example.invalid/gazette/{seq}"})
        seq += 1
    return blocks


def _page(key, items):
    return {"total": len(items), "total_page": 1, "page": 1, "limit": 100, key: items}


def handler(request: httpx.Request) -> httpx.Response:
    u = urlparse(str(request.url))
    path = unquote(u.path).removeprefix("/v2/")
    q = {k: v[0] for k, v in parse_qs(u.query).items()}
    if path == "legislators":
        body = _page("legislators", _legislators())
    elif path == "committees":
        body = _page("committees", COMMITTEES)
    elif path == "bills":
        body = _page("bills", BILLS if q.get("會期") == "1" else [])
    elif path.startswith("bill/"):
        body = {"error": True}
    elif path == "votes":
        body = _page("votes", _votes())
    elif path == "meets":
        ok = q.get("會期") == "1" and q.get("會議種類") == "委員會"
        body = _page("meets", [{"會議代碼": "委員會-11-1-26-3", "會議種類": "委員會"}] if ok else [])
    elif path == "speeches":
        body = _page("speeches", _speeches(q["會議代碼"]))
    else:
        return httpx.Response(404, json={"error": True})
    return httpx.Response(200, content=json.dumps(body, ensure_ascii=False).encode())


@pytest.fixture()
def conn(tmp_path):
    with psycopg.connect(DB_URL) as c:
        c.execute("DROP SCHEMA public CASCADE; CREATE SCHEMA public;")
        c.commit()
        migrate(c)
        yield c


def test_full_pipeline(conn, tmp_path):
    api = LYAPI(RawStore(conn, root=tmp_path / "raw"), transport=httpx.MockTransport(handler), min_interval=0)
    legislators.upsert_committees(conn, api)
    assert legislators.upsert_legislators(conn, api, 11) == 8
    assert bills.ingest_bills(conn, api, 11, [1])["stored"] == 2          # caucus bill skipped
    assert votes.ingest_votes(conn, api, 11)["votes"] == 12
    assert speeches.ingest_speeches(conn, api, 11, [1])["blocks"] == 8
    nlp_stats = nlp_run.run(conn, 11)
    assert nlp_stats.get("SUBSTANTIVE", 0) > 0 and nlp_stats.get("RHETORIC", 0) > 0

    run_sql_file(conn, DB_DIR / "transforms" / "020_votes_alignment.sql")
    run_sql_file(conn, DB_DIR / "metrics" / "030_metrics_snapshot.sql", min_chars=50, min_votes=3)

    # lineage: every raw response archived, every fact row has a source_url
    assert conn.execute("SELECT COUNT(*) FROM raw_archive").fetchone()[0] >= 6
    for t in ("legislators", "bills", "votes", "vote_records", "speech_segments"):
        assert conn.execute(f"SELECT COUNT(*) FROM {t} WHERE source_url IS NULL OR source_url = ''").fetchone()[0] == 0

    # bills
    b1, b2 = conn.execute("SELECT bill_id, diff_char_ratio, is_bipartisan, passed_third, is_punctuation_only"
                          " FROM bills ORDER BY bill_id").fetchall()
    assert b1[2] is True and b1[3] is True and b1[1] > 0
    assert b2[1] == 0 and b2[4] is True and b2[2] is False

    m = {r[0]: r[1:] for r in conn.execute(
        """SELECT l.name, m.party_loyalty_rate, m.controversial_absence_rate, m.substance_ratio,
                  m.pr_all_legislators, m.pr_same_camp, m.committee_focus_ratio, m.topic_diversity_entropy
           FROM legislator_metrics_snapshot m JOIN legislators l USING (legislator_id)
           WHERE m.session_id = '11-1'""")}
    # 甲四號 dissented once in 12 roll-calls
    assert m["甲四號"][0] == pytest.approx(11 / 12)
    assert m["甲一號"][0] == 1.0
    # 乙四號 never voted: absent on all 4 controversial roll-calls
    assert m["乙四號"][1] == 1.0 and m["甲一號"][1] == 0.0
    # pure-substance speakers score higher than mixed speakers
    assert m["甲一號"][2] > m["甲二號"][2]
    # dual baselines exist and differ in population
    assert "substance_ratio" in m["甲一號"][3] and "substance_ratio" in m["甲一號"][4]
    assert m["甲一號"][4]["substance_ratio"] == 1.0
    # committee focus: 社福衛環 members (even index) speak in their own committee
    assert m["甲一號"][5] == 1.0 and m["甲二號"][5] == 0.0
    assert 0 <= m["甲二號"][6] <= 1

    # term-wide bucket exists too
    assert conn.execute("SELECT COUNT(*) FROM legislator_metrics_snapshot WHERE session_id='11-ALL'").fetchone()[0] == 8

    from tcm.export import export_all
    res = export_all(conn, 11, out_dir=tmp_path / "web", csv_dir=tmp_path / "csv")
    assert res["legislators"] == 8 and "11-1" in res["sessions"]
    assert (tmp_path / "csv" / "snapshot-11-1.csv").exists()
