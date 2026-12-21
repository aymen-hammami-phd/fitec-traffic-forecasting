"""Provision only the four frozen private evidence files; never commit them."""
import argparse
import hashlib
from pathlib import Path
from zipfile import ZipFile

ARCHIVE_SHA = "fca808224626576380ce5d31f677d2e50a385923de12f1e8ce77d4254b291e98"
ROOT = Path(__file__).resolve().parents[1]
PREFIX = "fitec-traffic-forecasting/"
EXPECTED = {'evidence/november_freeze_v1.json': '41ad7dbd6cb53bf3e44c89dade263f088138a6dd400faf73b3a1b19a6f549513', 'evidence/training_selection_real_v1.json': '5305101807515d92325560fe12b923360bf13525c2d28653d12863e10d90499c', 'evidence/validation_real_v1/validation_report.json': '725896bd18823b6c7e92fc12828b31be1de313e83e753b7418a968a0eea65e48', 'evidence/validation_real_v1/batch_manifest.json': '4e404019038b3f3c641cc78d809dac1ea58f147774913af19e2f71e9db6a3238'}

def sha(data):
    return hashlib.sha256(data).hexdigest()

def provision(archive, root=ROOT):
    archive = Path(archive)
    if sha(archive.read_bytes()) != ARCHIVE_SHA:
        raise ValueError("Wrong V15 archive digest")
    with ZipFile(archive) as z:
        payload = {name: z.read(PREFIX + name) for name in EXPECTED}
    for name, content in payload.items():
        if sha(content) != EXPECTED[name]:
            raise ValueError(f"Evidence mismatch: {name}")
        target = root / name
        if target.exists() and target.read_bytes() != content:
            raise FileExistsError(f"Will not overwrite: {name}")
    for name, content in payload.items():
        target = root / name
        target.parent.mkdir(parents=True, exist_ok=True)
        if not target.exists():
            with target.open("xb") as h:
                h.write(content)
        if sha(target.read_bytes()) != EXPECTED[name]:
            raise ValueError(f"Post-write mismatch: {name}")
    return len(payload)

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("archive", type=Path)
    a = p.parse_args()
    print(f"Verified private evidence files: {provision(a.archive)}")
