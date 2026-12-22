"""Live location sharing: links are private, updates need the owner, shares stop and expire."""
import pytest

from core.accounts import AccountError, validate
from core.location_share import EXPIRE_S, LocationShares, ShareError


class Clock:
    def __init__(self):
        self.t = 1_000_000.0

    def __call__(self):
        return self.t


def test_share_lifecycle_and_privacy():
    clock = Clock()
    shares = LocationShares(clock)
    token = shares.start(7, "Asha", {"lat": 12.93, "lon": 77.62, "dest": "Kendriya Sadan", "eta": "7:49 am", "mode": "Walk"})
    assert len(token) >= 20
    view = shares.view(token)
    assert view["name"] == "Asha" and view["active"] and view["dest"] == "Kendriya Sadan"
    assert "user" not in view  # no account id leaks to the link
    clock.t += 30
    shares.update(7, token, {"lat": 12.931, "lon": 77.621})
    assert shares.view(token)["lat"] == 12.931 and shares.view(token)["updated_s_ago"] == 0
    with pytest.raises(ShareError):
        shares.update(8, token, {"lat": 12.0, "lon": 77.0})  # someone else cannot move your pin
    shares.stop(7, token)
    assert shares.view(token)["active"] is False
    clock.t += EXPIRE_S + 1
    assert shares.view(token) is None


def test_new_share_replaces_old_and_bad_points_rejected():
    shares = LocationShares(Clock())
    first = shares.start(1, "A", {"lat": 1, "lon": 2})
    second = shares.start(1, "A", {"lat": 1, "lon": 2})
    assert shares.view(first) is None and shares.view(second)
    for bad in ({"lat": 91, "lon": 0}, {"lat": "x", "lon": 0}, {"lat": True, "lon": 0}, {}):
        with pytest.raises(ShareError):
            shares.start(2, "B", bad)
    assert shares.view("not-a-token") is None


def test_contacts_carry_a_share_flag():
    out = validate({"contacts": [{"name": "Amma", "phone": "+91 98765 43210"}, {"name": "Ravi", "phone": "9876543210", "share": False}]})
    assert [c["share"] for c in out["contacts"]] == [True, False]
    with pytest.raises(AccountError):
        validate({"contacts": [{"name": "X", "phone": "9876543210", "share": "yes"}]})
