import gzip

import pytest

from marketbench.rees46 import evaluate_source, prepare


def test_first_view_label_uses_composite_user_session_and_idle_visit():
    csv = """event_time,event_type,product_id,category_id,category_code,brand,price,user_id,user_session
2020-10-01 10:00:00 UTC,view,p1,c1,appliances.kitchen,sample,100,A,S
2020-10-01 10:01:00 UTC,view,p1,c1,appliances.kitchen,sample,100,B,S
2020-10-01 10:04:00 UTC,purchase,p1,c1,appliances.kitchen,sample,100,B,S
2020-10-01 10:05:00 UTC,purchase,p1,c1,appliances.kitchen,sample,100,A,S
2020-10-01 10:50:00 UTC,view,p1,c1,appliances.kitchen,sample,100,A,S
2020-10-01 11:00:00 UTC,view,p2,c1,appliances.kitchen,sample,100,C,
"""
    examples, quality = prepare(gzip.compress(csv.encode()))
    assert quality["source_rows"] == 6
    assert quality["missing_session_rows_excluded"] == 1
    assert quality["visit_count"] == 3
    assert [(row.user_id, int(row.visit_number), int(row.label)) for row in examples.itertuples()] == [
        ("A", 1, 1), ("B", 1, 1), ("A", 2, 0),
    ]


def test_official_source_digest_is_required():
    with pytest.raises(ValueError, match="来源 SHA-256 不匹配"):
        evaluate_source(b"unverified")
