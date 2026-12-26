import pytest

from app.services import normalise
from app.services.correlate import lookalike_reason
from app.services.extract import extract


def pairs(text):
    return {(f.type, f.value) for f in extract(text)}


def test_defanged_variants_become_one_domain():
    found = pairs("hxxps://Fake-Trade[.]com/login and www.fake-trade.com and FAKE-TRADE(dot)COM.")
    assert {v for t, v in found if t == "domain"} == {"fake-trade.com"}


def test_identifiers():
    found = pairs(
        "Called +91 98765-43210, paid ravi.k@okaxis and mailed help@gmail.com. "
        "A/c no: 123456789012 IFSC SBIN0001234. Joined https://t.me/CryptoKing, "
        "instagram id @shop_deals and https://wa.me/919812345678"
    )
    assert {
        ("phone", "+919876543210"),
        ("upi", "ravi.k@okaxis"),
        ("email", "help@gmail.com"),
        ("bank_account", "123456789012"),
        ("ifsc", "SBIN0001234"),
        ("telegram", "cryptoking"),
        ("instagram", "shop_deals"),
        ("whatsapp", "+919812345678"),
    } <= found
    assert not {f for f in found if f[0] == "domain"}


@pytest.mark.parametrize(
    "text",
    ["Sent the report.pdf file", "Lost Rs.5000 today", "UTR 412345678901 failed", "i.e. nothing"],
)
def test_no_false_positives(text):
    assert pairs(text) == set()


def test_bad_input_does_not_crash():
    assert normalise.url("http://[not-a-host") is None
    assert pairs("see http://[oops and http://x:999999/") == set()


@pytest.mark.parametrize(
    "a,b",
    [("flipkart.com", "flipkart.shop"), ("amazon.in", "arnazon.in"), ("paytm.com", "paytrn.com"),
     ("google.com", "g00gle.com"), ("flipkart.com", "flipkrat.com")],
)
def test_lookalike_pairs(a, b):
    assert lookalike_reason(a, b)


def test_unrelated_domains():
    assert lookalike_reason("amazon.in", "flipkart.com") is None


def test_www_mention_is_a_domain_not_a_url():
    assert pairs("see www.shop-demo.com") == {("domain", "shop-demo.com")}


def test_link_to_a_raw_ip_address():
    assert pairs("go to http://203.0.113.7/login now") == {("url", "http://203.0.113.7/login")}
