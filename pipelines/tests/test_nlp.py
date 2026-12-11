import math

from tcm.nlp import features, topics
from tcm.nlp.clean import segment_turn, strip_procedural
from tcm.nlp.mask import Masker
from tcm.transform.bill_diff import bill_diff, normalise


def test_strip_procedural_removes_courtesies():
    cleaned, removed = strip_procedural("謝謝主席，各位委員大家好。請問部長，預算為何增加？")
    assert "謝謝主席" not in cleaned
    assert "請問部長" in cleaned
    assert removed > 0


def test_segment_lengths_and_lineage():
    s = "請問部長，依據預算法第六十二條之一，今年度宣導經費編列三億五千萬元，比去年增加百分之二十。" * 12
    segs = segment_turn([("A-1", s[: len(s) // 2]), ("A-2", s[len(s) // 2:])])
    real = [x for x in segs if x.text]
    assert all(x.chars <= 550 for x in real)
    assert all(x.chars >= 150 for x in real[:-1])
    assert {sid for x in real for sid in x.speech_ids} == {"A-1", "A-2"}


def test_masking_parties_groups_and_names():
    m = Masker(["林德福", "王定宇"])
    out = m.mask("民進黨與國民黨在藍白合之後，林委員德福和王定宇都說，賴總統應該說明。")
    assert "民進黨" not in out and "國民黨" not in out
    assert "[GROUP]" in out
    assert "林委員德福" not in out and "王定宇" not in out
    assert "賴總統" not in out
    assert out.count("[POLITICIAN]") == 3


def test_feature_labels():
    sub = ("請問部長，依據長期照顧服務法第十五條，長照基金今年短少一百二十億元，"
           "請在一個月內提出書面報告說明財源補足期程。")
    f = features.extract(sub)
    assert f.citation_count >= 2 and f.deadline_terms >= 1
    assert features.rule_label(f) == features.SUBSTANTIVE

    rhet = "這個政府真的太離譜了，人民都看在眼裡，大家都非常失望，這樣下去國家怎麼辦呢，真的令人痛心。"
    assert features.rule_label(features.extract(rhet)) == features.RHETORIC

    assert features.rule_label(features.extract("好。")) == features.PROCEDURAL


def test_topics_and_entropy():
    t = topics.LexiconTagger()
    assert t.tag("長照與健保財務吃緊，醫療人力不足")[0] == "醫療長照與社福"
    assert topics.normalized_entropy({"a": 1.0}) == 0.0
    uniform = {c: 1.0 for c in topics.categories()}
    assert math.isclose(topics.normalized_entropy(uniform), 1.0)
    assert topics.is_long_term("面對少子化與人口老化")


def test_bill_diff_punctuation_only_and_new_article():
    punct = [{"title": "修正條文對照表", "rows": [
        {"修正": "第五條　本法所稱主管機關，為內政部。", "現行": "第五條　本法所稱主管機關為內政部", "說明": "標點"}]}]
    r = bill_diff(punct)
    assert r.ratio == 0 and r.punctuation_only

    new = [{"rows": [{"增訂": "第五條之一　主管機關應每年公布統計資料。", "說明": "新增"}]}]
    assert bill_diff(new).ratio == 1.0

    changed = [{"rows": [{"修正": "罰鍰新臺幣十萬元以上五十萬元以下", "現行": "罰鍰新臺幣一萬元以上五萬元以下"}]}]
    r = bill_diff(changed)
    assert 0 < r.ratio < 0.5
    assert normalise("第三條　甲、乙。") == "甲乙"


def test_vote_date_without_year_uses_gazette_code():
    from tcm.ingest.votes import vote_date_of
    import datetime as dt
    v = {"表決時間": "中華民國年3月20日 上午11時52分30秒", "公報文件代碼": "1151901_00002"}
    assert vote_date_of(v) == dt.date(2026, 3, 20)
    assert vote_date_of({"表決時間": "中華民國114年12月19日 上午10時42分02秒"}) == dt.date(2025, 12, 19)
