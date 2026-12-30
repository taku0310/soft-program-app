# SPDX-License-Identifier: Apache-2.0
import hashlib
import shutil
from pathlib import Path

import pytest

from softplc_tool.equipment import EquipmentError, load_equipment

SAMPLE = Path(__file__).parent / "data" / "equipment"


@pytest.fixture
def folder(tmp_path):
    """A copy of the sample that a test may break."""
    return Path(shutil.copytree(SAMPLE, tmp_path / "rig"))


def edit(folder, old, new):
    path = folder / "plc-tool.toml"
    text = path.read_text(encoding="utf-8")
    assert old in text
    path.write_text(text.replace(old, new), encoding="utf-8")


def refusal(folder):
    """The message without the folder, which pytest names after the test, key and all."""
    with pytest.raises(EquipmentError) as caught:
        load_equipment(folder)
    return str(caught.value).replace(str(folder), "")


def test_load():
    equipment = load_equipment(SAMPLE)
    assert equipment.service == "softplc"
    assert equipment.name == "試験設備"
    assert equipment.folder == SAMPLE.resolve()
    assert equipment.settings.is_absolute()
    assert equipment.settings == SAMPLE.resolve() / "softplc.conf"
    assert equipment.devices == SAMPLE.resolve() / "scanner-devices.conf"
    assert equipment.signals == SAMPLE.resolve() / "signals.json"
    assert equipment.compose_dir == SAMPLE.resolve().parents[1]


def test_id_tells_folders_of_the_same_name_apart(tmp_path):
    first = Path(shutil.copytree(SAMPLE, tmp_path / "a" / "rig"))
    second = Path(shutil.copytree(SAMPLE, tmp_path / "b" / "rig"))
    digest = hashlib.sha256(str(first.resolve()).encode()).hexdigest()[:8]
    assert load_equipment(first).id == f"rig-{digest}"
    assert load_equipment(second).id != load_equipment(first).id


def test_signals_may_be_left_out(folder):
    edit(folder, 'signals = "signals.json"', "")
    assert load_equipment(folder).signals is None


def test_missing_file(tmp_path):
    with pytest.raises(EquipmentError) as caught:
        load_equipment(tmp_path)
    assert str(tmp_path / "plc-tool.toml") in str(caught.value)


def test_unknown_key(folder):
    edit(folder, "version = 1", "version = 1\nportt = 8100")
    message = refusal(folder)
    assert "portt" in message and "plc-tool.toml" in message


def test_wrong_version(folder):
    edit(folder, "version = 1", "version = 2")
    assert "version" in refusal(folder)


def test_missing_key(folder):
    edit(folder, 'service = "softplc"', "")
    message = refusal(folder)
    assert "service" in message and "plc-tool.toml" in message


@pytest.mark.parametrize(("old", "new"), [
    ('name = "試験設備"', "name = 5"),
    ('name = "試験設備"', "name ="),
    ('settings = "softplc.conf"', 'settings = "a\\u0000b"'),
])
def test_unreadable_value(folder, old, new):
    edit(folder, old, new)
    assert "plc-tool.toml" in refusal(folder)


@pytest.mark.parametrize("key", ["settings", "devices"])
def test_settings_outside_the_folder(folder, key):
    original = {"settings": "softplc.conf", "devices": "scanner-devices.conf"}[key]
    (folder.parent / "x.conf").write_text("", encoding="utf-8")
    edit(folder, f'{key} = "{original}"', f'{key} = "../x.conf"')
    assert key in refusal(folder)

    (folder / "link.conf").symlink_to(folder.parent / "x.conf")
    edit(folder, f'{key} = "../x.conf"', f'{key} = "link.conf"')
    assert key in refusal(folder)


@pytest.mark.parametrize("key", ["settings", "devices"])
def test_settings_is_the_folder_itself(folder, key):
    original = {"settings": "softplc.conf", "devices": "scanner-devices.conf"}[key]
    edit(folder, f'{key} = "{original}"', f'{key} = "."')
    assert key in refusal(folder)


@pytest.mark.parametrize("service", ["--privileged", "soft plc", "", "softplc\\n"])
def test_service_looks_like_an_option(folder, service):
    edit(folder, 'service = "softplc"', f'service = "{service}"')
    assert "service" in refusal(folder)


def test_toml_nested_without_end(folder):
    (folder / "plc-tool.toml").write_text("x = " + "[" * 100_000 + "]" * 100_000)
    message = refusal(folder)
    assert "plc-tool.toml" in message and "書き方が正しくありません" in message
