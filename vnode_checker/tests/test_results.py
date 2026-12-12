from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

from vnode_checker.manifest import ManifestEntry, load
from vnode_checker.results import versions


def test_versions_uses_exec_start_binary_from_systemd_unit(tmp_path):
    """versions() опрашивает фактический бинарник из ExecStart юнита (включая SINGBOX_BIN)."""
    scripts_root = tmp_path / "scripts"
    (scripts_root / "singbox" / "wg").mkdir(parents=True)
    (scripts_root / "singbox" / "install.sh").write_text("#!/bin/sh\n", encoding="utf-8")
    (scripts_root / "singbox" / "wg" / "classic.sh").write_text("#!/bin/sh\n", encoding="utf-8")

    os_mock = Mock()
    os_mock.show.return_value = {
        "ExecStart": "{ path=/usr/local/bin/sing-box-custom ; argv[]=/usr/local/bin/sing-box-custom run -c /etc/sing-box.json ; }"
    }
    os_mock.run.return_value = SimpleNamespace(stdout="sing-box version 1.14.4-custom\n")

    stand = SimpleNamespace(cfg=SimpleNamespace(scripts_root=scripts_root), os=os_mock)
    entry = ManifestEntry(
        template="singbox-wg-ipv4",
        install_script="singbox/wg/classic.sh",
        core="singbox",
        tls=False,
        cdn=False,
    )
    node = {"id": 12, "service_name": "reinar-wg-12"}
    template = {
        "config2json_script": None,
        "json2config_script": None,
        "url_tmp": "wireguard://{{node___address}}#{{node___title}}",
        "sub_prepare_script": "def prepare_sub(rows): return []",
    }

    info = versions(stand, entry, template, node=node)

    os_mock.run.assert_called_once_with("/usr/local/bin/sing-box-custom", "version")
    assert info["core_binary"] == "/usr/local/bin/sing-box-custom"
    assert info["core_version"] == "sing-box version 1.14.4-custom"


def test_main_manifest_has_no_machine_specific_skips():
    """Основной manifest.yaml не содержит локальных skip, блокирующих sweep --only."""
    manifest_path = Path(__file__).resolve().parents[1] / "manifest.yaml"
    entries = load(manifest_path)
    assert len(entries) == 63
    skipped = [entry.template for entry in entries if entry.skip]
    assert skipped == []
