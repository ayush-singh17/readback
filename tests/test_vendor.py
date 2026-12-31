import hashlib

from test_v01 import ROOT

MERMAID_11_17_2 = "581ed7d74bd9048d0e3a91363927d72ef22942d7722546b27f7cc29e35390eb8"


def test_vendored_mermaid_is_the_unmodified_release():
    data = (ROOT / "export" / "vendor" / "mermaid.min.js").read_bytes()
    assert hashlib.sha256(data).hexdigest() == MERMAID_11_17_2
