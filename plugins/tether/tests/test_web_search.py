import pytest

from tether.web_search import DEFAULT_WEB_FACTS_PATH, load_web_facts


@pytest.mark.skipif(not DEFAULT_WEB_FACTS_PATH.exists(), reason="no web-facts on this machine")
def test_the_owners_web_facts_loads():
    web_facts = load_web_facts(DEFAULT_WEB_FACTS_PATH)
    assert callable(web_facts.discover) and callable(web_facts.log_union)
