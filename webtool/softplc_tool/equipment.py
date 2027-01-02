# SPDX-License-Identifier: Apache-2.0
"""Reads plc-tool.toml, which says where the parts of one machine are."""

import hashlib
import os
import re
import tomllib
from dataclasses import dataclass
from pathlib import Path

FILE_NAME = "plc-tool.toml"
_TEXT_KEYS = ("name", "compose_dir", "service", "settings", "devices")
_OPTIONAL_KEYS = ("signals",)
# The name goes into a docker command line, where a leading "-" would make it an option.
_SERVICE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]*")


class EquipmentError(Exception):
    """A file of the machine cannot be used. The text is for the user, in Japanese."""


@dataclass(frozen=True)
class Equipment:
    folder: Path
    id: str
    name: str
    compose_dir: Path
    service: str
    settings: Path
    devices: Path
    signals: Path | None


def load_equipment(folder: Path) -> Equipment:
    path = folder / FILE_NAME
    table = _read_toml(path)
    _check_keys(path, table)
    if not _SERVICE.fullmatch(table["service"]):
        raise EquipmentError(f"{path}: service の値が使えません。英数字で始め、英数字と _ . - だけにしてください。")
    try:
        return _equipment(folder.resolve(), path, table)
    except (OSError, RuntimeError, ValueError) as error:  # a symlink loop, a NUL in a path
        raise EquipmentError(f"{path}: 書かれた場所をたどれません。パスを直してください。({error})") from error


def _read_toml(path: Path) -> dict:
    try:
        with path.open("rb") as file:
            return tomllib.load(file)
    except FileNotFoundError as error:
        raise EquipmentError(f"{path} がありません。設備フォルダを指定するか、このファイルを作ってください。") from error
    except OSError as error:
        raise EquipmentError(f"{path} を読めません。ファイルの権限を確かめてください。({error})") from error
    except (ValueError, RecursionError) as error:  # bad TOML, not UTF-8, or nested without end
        raise EquipmentError(f"{path} の書き方が正しくありません。UTF-8 の TOML に直してください。({error})") from error


def _check_keys(path: Path, table: dict) -> None:
    for key in table:
        if key not in ("version", *_TEXT_KEYS, *_OPTIONAL_KEYS):
            raise EquipmentError(f"{path}: 知らないキー {key} があります。つづりを直すか、消してください。")
    for key in ("version", *_TEXT_KEYS):
        if key not in table:
            raise EquipmentError(f"{path}: キー {key} がありません。足してください。")
    # "true == 1" in Python, so the type is checked too.
    if type(table["version"]) is not int or table["version"] != 1:
        raise EquipmentError(f"{path}: version は 1 にしてください。このツールはほかの版を読めません。")
    for key in (*_TEXT_KEYS, *_OPTIONAL_KEYS):
        if not isinstance(table.get(key, ""), str):
            raise EquipmentError(f'{path}: {key} は "..." で囲んだ文字で書いてください。')


def _equipment(folder: Path, path: Path, table: dict) -> Equipment:
    signals = table.get("signals")
    return Equipment(
        folder=folder,
        id=f"{folder.name}-{hashlib.sha256(os.fsencode(folder)).hexdigest()[:8]}",
        name=table["name"],
        compose_dir=(folder / table["compose_dir"]).resolve(),
        service=table["service"],
        settings=_inside(folder, path, "settings", table["settings"]),
        devices=_inside(folder, path, "devices", table["devices"]),
        signals=None if signals is None else (folder / signals).resolve(),
    )


def _inside(folder: Path, path: Path, key: str, value: str) -> Path:
    """The tool writes these files, so not even a symlink may lead out of the folder."""
    target = (folder / value).resolve()
    if target == folder or not target.is_relative_to(folder):
        raise EquipmentError(f"{path}: {key} が設備フォルダの中のファイルを指していません。中のファイルにしてください。")
    return target
