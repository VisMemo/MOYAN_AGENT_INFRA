from modules.memory.application.topic_normalizer import normalize_topic_text


def test_topic_normalizer_ascii():
    res = normalize_topic_text("Customer Demo")
    assert res.topic_path == "customer/demo"
    assert res.topic_id == "customer/demo"


def test_topic_normalizer_non_ascii():
    res = normalize_topic_text("客户演示 海城银行")
    assert res.topic_path == "客户演示/海城银行"
    assert res.topic_id == "客户演示/海城银行"
    assert res.tags and "客户演示" in res.tags
