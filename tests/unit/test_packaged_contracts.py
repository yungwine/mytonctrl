import re
from pathlib import Path

import mytoncore

ROOT = Path(mytoncore.__file__).parents[1]


def test_contract_files_used_by_the_code_are_in_the_package():
    sources = [*ROOT.glob("modules/*.py"), *ROOT.glob("mytoncore/*.py")]
    used = {name for path in sources for name in re.findall(r"'(contracts/[^'{}]+)'", path.read_text(encoding="utf-8"))}
    missing = [name for name in sorted(used) if not (ROOT / "mytoncore" / name).is_file()]

    assert "contracts/nominator-pool/func/new-pool.fif" in used
    assert missing == []
