"""The amo client is shared between modules (ADR-0065)."""


def test_measurements_reexports_shared_client():
    from app.amo import client as shared
    from app.measurements import amo_client as legacy

    assert legacy.AmoClient is shared.AmoClient
    assert legacy.AmoAuthError is shared.AmoAuthError
    assert legacy.AmoError is shared.AmoError
