import numpy as np
import pandas as pd
import pytest


def make_trend(n: int = 300, slope: float = 1.0, noise: float = 0.5, seed: int = 1, start: float = 2000.0,
               freq: str = "1h") -> pd.DataFrame:
    """Xətti trend + kiçik zigzag: slope>0 yüksəliş, <0 eniş."""
    rng = np.random.default_rng(seed)
    base = start + slope * np.arange(n) + 3 * np.sin(np.arange(n) / 4)
    close = base + rng.normal(0, noise, n)
    open_ = np.concatenate([[close[0]], close[:-1]])
    high = np.maximum(open_, close) + np.abs(rng.normal(0, noise, n)) + 0.2
    low = np.minimum(open_, close) - np.abs(rng.normal(0, noise, n)) - 0.2
    idx = pd.date_range("2026-01-05", periods=n, freq=freq, tz="UTC")
    return pd.DataFrame({"open": open_, "high": high, "low": low, "close": close}, index=idx)


@pytest.fixture
def uptrend():
    return make_trend(slope=1.0)


@pytest.fixture
def downtrend():
    return make_trend(slope=-1.0)


@pytest.fixture(autouse=True)
def gold_instrument():
    """Hər test qızılın standart alət parametrləri ilə başlayır (testlər başqa parametrlər aktivləşdirə bilər)."""
    from goldbt import instrument

    instrument.reset()
    yield
    instrument.reset()
