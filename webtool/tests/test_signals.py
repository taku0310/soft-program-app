# SPDX-License-Identifier: Apache-2.0
import json
from pathlib import Path

import pytest

from softplc_tool.equipment import EquipmentError
from softplc_tool.signals import Signal, load_signals, mismatch

SAMPLE = Path(__file__).parent / "data" / "equipment" / "signals.json"


def test_load_signals():
    names = load_signals(SAMPLE)
    assert (names.input_bytes, names.output_bytes) == (3, 2)
    assert names.signals == (
        Signal("I", 1, 0, "IN_A", "入力A"),
        Signal("Q", 1, 7, "OUT_B", "出力B"),
    )


def test_signals_match():
    hello = {"input_bytes": 3, "output_bytes": 2}
    assert mismatch(load_signals(SAMPLE), hello) is None


def test_signals_mismatch():
    message = mismatch(load_signals(SAMPLE), {"input_bytes": 4, "output_bytes": 2})
    assert "3" in message and "4" in message


def refusal(tmp_path, text):
    path = tmp_path / "signals.json"
    path.write_text(text, encoding="utf-8")
    with pytest.raises(EquipmentError) as caught:
        load_signals(path)
    assert str(path) in str(caught.value)
    return str(caught.value)


def test_broken_signals(tmp_path):
    refusal(tmp_path, "{not json")


def test_no_signals_file(tmp_path):
    with pytest.raises(EquipmentError):
        load_signals(tmp_path / "signals.json")


def document(**change):
    signal = {"area": "I", "byte": 0, "bit": 0, "name": "A", "desc": ""}
    signal.update(change.pop("signal", {}))
    return json.dumps({"version": 1, "input_bytes": 1, "output_bytes": 1, "signals": [signal]} | change)


@pytest.mark.parametrize("text", [
    "[]",
    "[" * 100_000,
    document(version=2),
    document(input_bytes="1"),
    document(input_bytes=-1),
    document(signals={}),
    document(signals=[1]),
    document(signal={"area": "M"}),
    document(signal={"byte": 1}),
    document(signal={"bit": 8}),
    document(signal={"bit": True}),
    document(signal={"name": None}),
])
def test_signals_of_another_shape(tmp_path, text):
    refusal(tmp_path, text)
