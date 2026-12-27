from __future__ import annotations

from pathlib import Path

from .programme_adapters.registry import PROGRAMME_ADAPTERS

ADAPTER_ROOT = Path("src/gradwindow/programme_adapters")


def adapter_keys_for_paths(paths: list[str]) -> list[str]:
    changed_modules = {
        Path(path).stem
        for path in paths
        if Path(path).parent.as_posix() == ADAPTER_ROOT.as_posix()
        and Path(path).suffix == ".py"
    }
    owners: dict[str, set[str]] = {}
    selected = set()
    for key, factory in PROGRAMME_ADAPTERS.items():
        name = factory.__module__.rsplit(".", 1)[-1]
        owners.setdefault(name, set()).add(key)
        if "detail_queue" in changed_modules and getattr(
            factory, "uses_shared_detail_queue", False
        ):
            selected.add(key)

    for module in changed_modules:
        # A school name can contain another complete school name. Resolve
        # ntu_taiwan_windows to ntu_taiwan before considering ntu.
        while module:
            if module in owners:
                selected.update(owners[module])
                break
            module = module.rpartition("_")[0]
    return sorted(selected)
