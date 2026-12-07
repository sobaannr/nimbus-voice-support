import pytest
from support import db

@pytest.fixture(autouse=True)
def isolated(tmp_path,monkeypatch):
    monkeypatch.setenv('SUPPORT_DB',str(tmp_path/'test.db'))
    monkeypatch.setenv('SUPPORT_OPERATOR_TOKEN','operator-test-credential-12345678')
    monkeypatch.setenv('SUPPORT_REVIEWER_TOKEN','reviewer-test-credential-12345678')
    from support.api import guard
    guard.reset()
    db.init()
    from support.voice import store
    store.init()
