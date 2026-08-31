import builtins
import os

import pytest

# Auto-detect worksheet file if XNEXUS_EXCEL_PATH is not set (generic discovery)
if "XNEXUS_EXCEL_PATH" not in os.environ:
    xlsx_files = [f for f in os.listdir(".") if f.endswith(".xlsx") and os.path.isfile(f)]
    if len(xlsx_files) == 1:
        os.environ["XNEXUS_EXCEL_PATH"] = xlsx_files[0]
    else:
        raise RuntimeError(
            f"Expected exactly one .xlsx file in the repository root for auto-discovery, "
            f"but found {len(xlsx_files)} ({xlsx_files}). Please set the 'XNEXUS_EXCEL_PATH' "
            f"environment variable explicitly to specify the program workbook path."
        )

@pytest.fixture(scope="session", autouse=True)
def mock_all_state_paths(tmp_path_factory):
    # Create session-wide temp directory
    temp_dir = str(tmp_path_factory.mktemp("agent_state"))
    os.makedirs(temp_dir, exist_ok=True)

    def redirect_path(path):
        if isinstance(path, str) and ".agent_state" in path:
            # Replace backslashes for windows compatibility
            normalized = path.replace("\\", "/")
            parts = normalized.split(".agent_state/")
            if len(parts) > 1:
                return os.path.join(temp_dir, parts[-1])
        return path

    # Store original functions
    orig_open = builtins.open
    orig_exists = os.path.exists
    orig_remove = os.remove
    orig_makedirs = os.makedirs

    def custom_open(file, *args, **kwargs):
        return orig_open(redirect_path(file), *args, **kwargs)

    def custom_exists(path):
        return orig_exists(redirect_path(path))

    def custom_remove(path):
        return orig_remove(redirect_path(path))

    def custom_makedirs(name, mode=0o777, exist_ok=False):
        return orig_makedirs(redirect_path(name), mode=mode, exist_ok=exist_ok)

    # Apply monkeypatching at the session level
    from _pytest.monkeypatch import MonkeyPatch
    mp = MonkeyPatch()

    mp.setattr(builtins, "open", custom_open)
    mp.setattr(os.path, "exists", custom_exists)
    mp.setattr(os, "remove", custom_remove)
    mp.setattr(os, "makedirs", custom_makedirs)

    yield temp_dir
    mp.undo()

@pytest.fixture(scope="session")
def mock_state_dir(mock_all_state_paths):
    return mock_all_state_paths
