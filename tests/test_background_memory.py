from __future__ import annotations

import pytest

from pywing import App


def test_app_background_destroy_delay_defaults_to_suspend(tmp_path, monkeypatch) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    app = App(base_dir=tmp_path)
    assert app.background_destroy_after is None

    app = App(base_dir=tmp_path, background_destroy_after=0.05)
    assert app.background_destroy_after == 0.05


@pytest.mark.parametrize("delay", [-1, float("inf"), float("nan")])
def test_app_rejects_invalid_background_destroy_delay(
    tmp_path, monkeypatch, delay: float
) -> None:
    monkeypatch.delenv("PYWING_DEV_URL", raising=False)
    with pytest.raises(ValueError, match="background_destroy_after"):
        App(base_dir=tmp_path, background_destroy_after=delay)


