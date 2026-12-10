from signal_system.notify import _ntfy_kopf


def test_ohne_token_kein_kopf():
    assert _ntfy_kopf({}) == {}


def test_mit_token_bearer():
    assert _ntfy_kopf({"NTFY_TOKEN": " tk_abc "}) == {"Authorization": "Bearer tk_abc"}
