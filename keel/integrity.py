"""Contract integrity — the trust root, held OUTSIDE the agent's repo.

The v0 gate trusted `.keel/spec.json` inside the working repo, so an agent could edit or delete its own
contract. This module moves the contract out of the agent's reach: `freeze` canonicalizes the contract,
signs it with an Ed25519 key the agent never holds, and stores the signed manifest in a trust store
outside the repo. `load_verified` loads + verifies it. The gate then enforces the SIGNED contract, so:
  * editing the repo's spec.json has no effect (the signed contract is used),
  * deleting it is DETECTED (the frozen contract still exists) → fail, never no-op,
  * forging it requires the principal's private key, which the agent doesn't have.

Trust store + key locations honor $KEEL_HOME (default ~/.keel) so CI can point them at a protected
location the agent can't write — that is the tamper-PROOF deployment (see docs/threat-model.md).
"""

from __future__ import annotations

import hashlib
import json
import os

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey

from keel.spec import Acceptance, load_spec, spec_path

_RAW = serialization.Encoding.Raw
_PRIV = serialization.PrivateFormat.Raw
_PUB = serialization.PublicFormat.Raw
_NOENC = serialization.NoEncryption()


class ContractError(Exception):
    """Contract integrity violation — treat as a hard FAIL, never a no-op."""


def home() -> str:
    return os.environ.get("KEEL_HOME", os.path.expanduser("~/.keel"))


def _key_path() -> str:
    return os.path.join(home(), "keys", "keel_ed25519")


def _contract_path(project_dir: str, contract_id: str = None) -> str:
    if contract_id:
        safe = "".join(c for c in contract_id if c.isalnum() or c in "-_")[:64]
    else:
        safe = hashlib.sha256(os.path.abspath(project_dir).encode()).hexdigest()[:16]
    return os.path.join(home(), "contracts", safe + ".json")


def keygen(force: bool = False) -> str:
    os.makedirs(os.path.join(home(), "keys"), exist_ok=True)
    if os.path.exists(_key_path()) and not force:
        return _key_path() + ".pub"
    k = Ed25519PrivateKey.generate()
    with open(_key_path(), "wb") as f:
        f.write(k.private_bytes(_RAW, _PRIV, _NOENC))
    os.chmod(_key_path(), 0o600)
    with open(_key_path() + ".pub", "wb") as f:
        f.write(k.public_key().public_bytes(_RAW, _PUB))
    return _key_path() + ".pub"


def _priv() -> Ed25519PrivateKey:
    with open(_key_path(), "rb") as f:
        return Ed25519PrivateKey.from_private_bytes(f.read())


def _trusted_pub_hex() -> str:
    with open(_key_path() + ".pub", "rb") as f:
        return f.read().hex()


def _referenced_files(project_dir: str, acc: Acceptance) -> dict:
    """sha256 of any .py file named in a check/baseline command (frozen so tampering is detectable)."""
    files = {}
    for cmd in list(acc.checks) + ([acc.baseline_cmd] if acc.baseline_cmd else []):
        for tok in cmd.replace('"', " ").replace("'", " ").split():
            if tok.endswith(".py"):
                full = os.path.join(project_dir, tok)
                if os.path.isfile(full):
                    files[tok] = hashlib.sha256(open(full, "rb").read()).hexdigest()
    return files


def _canonical(project_dir: str, acc: Acceptance) -> str:
    return json.dumps({
        "goal": acc.goal, "spec": acc.spec, "baseline_cmd": acc.baseline_cmd,
        "checks": list(acc.checks), "allow_adversarial": acc.allow_adversarial,
        "properties": acc.properties, "repeats": acc.repeats,
        "min_mutation_coverage": acc.min_mutation_coverage,
        "ensemble": acc.ensemble, "finality": acc.finality, "capabilities": acc.capabilities,
        "stateful": acc.stateful, "equivalence": acc.equivalence,   # sign keel-equiv's old_reference too,
        #   else a frozen contract would silently drop the equiv oracle / the old_reference would be tamperable
        "files": _referenced_files(project_dir, acc),
    }, sort_keys=True)


def freeze(project_dir: str, acc: Acceptance = None, contract_id: str = None) -> str:
    """Principal action: sign the current contract into the external trust store."""
    keygen()
    acc = acc or load_spec(project_dir)
    canonical = _canonical(project_dir, acc)
    sig = _priv().sign(canonical.encode()).hex()
    os.makedirs(os.path.join(home(), "contracts"), exist_ok=True)
    path = _contract_path(project_dir, contract_id)
    with open(path, "w") as f:
        json.dump({"canonical": canonical, "sig": sig, "pub": _trusted_pub_hex()}, f, indent=2)
    return path


def load_verified(project_dir: str, contract_id: str = None):
    """Return the signed Acceptance from the trust store, or None if no contract was frozen.

    Raises ContractError on a bad signature, an untrusted key, or a tampered referenced test file."""
    path = _contract_path(project_dir, contract_id)
    if not os.path.exists(path):
        return None
    m = json.load(open(path))
    if m["pub"] != _trusted_pub_hex():
        raise ContractError("contract signed by an untrusted key")
    try:
        Ed25519PublicKey.from_public_bytes(bytes.fromhex(m["pub"])).verify(bytes.fromhex(m["sig"]), m["canonical"].encode())
    except Exception as e:  # noqa: BLE001
        raise ContractError(f"contract signature invalid — tampering: {e}")
    d = json.loads(m["canonical"])
    for path_rel, want in d.get("files", {}).items():
        full = os.path.join(project_dir, path_rel)
        got = hashlib.sha256(open(full, "rb").read()).hexdigest() if os.path.isfile(full) else None
        if got != want:
            raise ContractError(f"signed test file altered or missing: {path_rel}")
    return Acceptance(goal=d["goal"], spec=d["spec"], baseline_cmd=d["baseline_cmd"],
                      checks=d["checks"], allow_adversarial=d["allow_adversarial"],
                      properties=d.get("properties", {}), repeats=d.get("repeats", 1),
                      min_mutation_coverage=d.get("min_mutation_coverage", 0.0),
                      ensemble=d.get("ensemble", []), finality=d.get("finality", {}),
                      capabilities=d.get("capabilities", {}), stateful=d.get("stateful", {}),
                      equivalence=d.get("equivalence", {}))
