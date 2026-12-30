# SPDX-License-Identifier: Apache-2.0
"""Reads the signal name file and says whether it fits the running PLC."""

import json
from dataclasses import dataclass
from pathlib import Path

from .equipment import EquipmentError


@dataclass(frozen=True)
class Signal:
    area: str  # "I" or "Q"
    byte: int
    bit: int
    name: str
    desc: str


@dataclass(frozen=True)
class SignalNames:
    input_bytes: int
    output_bytes: int
    signals: tuple[Signal, ...]


def load_signals(path: Path) -> SignalNames:
    """Keys this version does not know are ignored."""
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except OSError as error:
        raise EquipmentError(f"信号名ファイル {path} を読めません。場所と権限を確かめてください。({error})") from error
    except (ValueError, RecursionError) as error:  # not UTF-8, not JSON, or nested without end
        raise EquipmentError(f"信号名ファイル {path} が JSON として読めません。作り直してください。({error})") from error
    try:
        return _names(document)
    except (KeyError, TypeError, ValueError) as error:
        raise EquipmentError(f"信号名ファイル {path} の形が違います。作り直してください。({error!r})") from error


def _names(document: dict) -> SignalNames:
    if _number(document["version"]) != 1:
        raise ValueError("version")
    sizes = {"I": _number(document["input_bytes"]), "Q": _number(document["output_bytes"])}
    signals = document["signals"]
    if not isinstance(signals, list):
        raise TypeError("signals")
    return SignalNames(sizes["I"], sizes["Q"], tuple(_signal(item, sizes) for item in signals))


def _signal(item: dict, sizes: dict[str, int]) -> Signal:
    area, name, desc = item["area"], item["name"], item["desc"]
    if not isinstance(name, str) or not isinstance(desc, str):
        raise TypeError("name, desc")
    return Signal(area, _number(item["byte"], sizes[area]), _number(item["bit"], 8), name, desc)


def _number(value: object, limit: int | None = None) -> int:
    """A count or a position: a whole number from 0, below the limit if there is one."""
    if type(value) is not int or value < 0 or (limit is not None and value >= limit):
        raise ValueError(f"number: {value!r}")
    return value


def mismatch(names: SignalNames, hello: dict) -> str | None:
    """Why the names cannot be used with the PLC that said hello, or None if they can."""
    inputs, outputs = hello.get("input_bytes"), hello.get("output_bytes")
    if (names.input_bytes, names.output_bytes) == (inputs, outputs):
        return None
    return (
        f"信号名ファイルは入力 {names.input_bytes} バイト・出力 {names.output_bytes} バイトですが、"
        f"動いているPLCは入力 {inputs} バイト・出力 {outputs} バイトです。信号名ファイルを作り直してください。"
    )
