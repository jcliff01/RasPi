"""Home-network HTTPS for the TV Hub (step 1.15).

Phones only allow the microphone, a real home-screen app and offline "not at home" pages on
https. There is no public name for the Pi, so the Pi makes its own small certificate
authority (CA) once, and each phone trusts it once (Settings > Security > Install a
certificate > CA certificate).

The CA is *name-constrained*: it can only vouch for private home-network addresses
(192.168.x.x, 10.x.x.x, 172.16-31.x.x) and the Pi's own names. Even if someone copied its key,
it could not be used to fake google.com or a bank on a family phone.

Files, in ~/.config/tv-hub/tls/ (owner-only, never in the repo):
  ca.key ca.crt          the CA, made once, valid 10 years
  server.key server.crt  the Pi's certificate, remade by itself when the Pi's address changes
  server.json            which names/addresses server.crt covers, and when it expires
Uses the `openssl` command, which Raspberry Pi OS includes.
"""
from __future__ import annotations

import ipaddress
import json
import os
import shutil
import ssl
import subprocess
import tempfile
import time
from pathlib import Path

CA_DAYS = 3650
LEAF_DAYS = 800
RENEW_BEFORE_S = 30 * 86400
PERMITTED_NETS = ("10.0.0.0/255.0.0.0", "172.16.0.0/255.240.0.0", "192.168.0.0/255.255.0.0")
PRIVATE_NETS = [ipaddress.ip_network(n) for n in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")]


def _openssl(args: list[str], cwd: Path) -> None:
    r = subprocess.run(["openssl", *args], cwd=cwd, capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError(f"openssl {args[0]} failed: {r.stderr.strip()[:300]}")


def _private(path: Path) -> None:
    os.chmod(path, 0o600)


def covered_ips(ips: list[str]) -> list[str]:
    """Only private IPv4 addresses can go in the certificate (the CA's constraint)."""
    out = []
    for ip in ips:
        try:
            addr = ipaddress.ip_address(ip)
        except ValueError:
            continue
        if addr.version == 4 and any(addr in net for net in PRIVATE_NETS) and ip not in out:
            out.append(ip)
    return out


def ensure_ca(tls_dir: Path, hostname: str) -> None:
    if (tls_dir / "ca.key").exists() and (tls_dir / "ca.crt").exists():
        return
    tls_dir.mkdir(parents=True, exist_ok=True)
    os.chmod(tls_dir, 0o700)
    permitted = [f"permitted;IP:{n}" for n in PERMITTED_NETS]
    permitted += [f"permitted;DNS:{hostname}", f"permitted;DNS:{hostname}.local", "permitted;DNS:.local"]
    conf = f"""[req]
distinguished_name = dn
prompt = no
x509_extensions = v3_ca
[dn]
CN = {hostname} TV Remote (home network only)
O = {hostname} home
[v3_ca]
basicConstraints = critical, CA:TRUE, pathlen:0
keyUsage = critical, keyCertSign, cRLSign
subjectKeyIdentifier = hash
nameConstraints = critical, {", ".join(permitted)}
"""
    with tempfile.TemporaryDirectory() as tmp:
        (Path(tmp) / "ca.cnf").write_text(conf)
        _openssl(["req", "-x509", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                  "-keyout", str(tls_dir / "ca.key"), "-out", str(tls_dir / "ca.crt"),
                  "-days", str(CA_DAYS), "-sha256", "-config", "ca.cnf"], Path(tmp))
    _private(tls_dir / "ca.key")
    _openssl(["x509", "-in", "ca.crt", "-outform", "DER", "-out", "ca.der"], tls_dir)


def ensure_leaf(tls_dir: Path, hostname: str, ips: list[str]) -> bool:
    """Make server.crt if it's missing, expiring soon, or doesn't cover an address. True if made."""
    ips = covered_ips(ips)
    names = [hostname, f"{hostname}.local"]
    meta_path = tls_dir / "server.json"
    try:
        meta = json.loads(meta_path.read_text())
    except (OSError, ValueError):
        meta = {}
    if ((tls_dir / "server.crt").exists() and (tls_dir / "server.key").exists()
            and set(ips) <= set(meta.get("ips", [])) and meta.get("names") == names
            and meta.get("expires", 0) - time.time() > RENEW_BEFORE_S):
        return False
    keep = [ip for ip in meta.get("ips", []) if ip not in ips][:4]  # old addresses keep working
    all_ips = ips + keep
    san = ", ".join([f"DNS:{n}" for n in names] + [f"IP:{ip}" for ip in all_ips])
    conf = f"""[req]
distinguished_name = dn
prompt = no
[dn]
CN = {hostname}
[ext]
basicConstraints = critical, CA:FALSE
keyUsage = critical, digitalSignature
extendedKeyUsage = serverAuth
subjectAltName = {san}
subjectKeyIdentifier = hash
authorityKeyIdentifier = keyid
"""
    with tempfile.TemporaryDirectory() as tmp:
        t = Path(tmp)
        (t / "leaf.cnf").write_text(conf)
        _openssl(["req", "-new", "-newkey", "ec", "-pkeyopt", "ec_paramgen_curve:P-256", "-nodes",
                  "-keyout", "server.key", "-out", "server.csr", "-config", "leaf.cnf"], t)
        _openssl(["x509", "-req", "-in", "server.csr", "-CA", str(tls_dir / "ca.crt"),
                  "-CAkey", str(tls_dir / "ca.key"), "-CAcreateserial", "-CAserial", "ca.srl",
                  "-out", "server.crt", "-days", str(LEAF_DAYS), "-sha256",
                  "-extfile", "leaf.cnf", "-extensions", "ext"], t)
        for name in ("server.key", "server.crt"):
            shutil.copyfile(t / name, tls_dir / (name + ".new"))
            _private(tls_dir / (name + ".new"))
            os.replace(tls_dir / (name + ".new"), tls_dir / name)
    meta = {"names": names, "ips": all_ips, "expires": int(time.time()) + LEAF_DAYS * 86400}
    meta_path.write_text(json.dumps(meta))
    return True


def make_context(config_dir: Path, hostname: str, ips: list[str], log) -> ssl.SSLContext | None:
    """An https context for the hub, or None (then it simply stays http-only)."""
    if not shutil.which("openssl"):
        log("https off: the openssl command is missing")
        return None
    tls_dir = config_dir / "tls"
    try:
        ensure_ca(tls_dir, hostname)
        if ensure_leaf(tls_dir, hostname, ips):
            log(f"https: made a new certificate for {hostname} {' '.join(covered_ips(ips))}")
        ctx = ssl.create_default_context(ssl.Purpose.CLIENT_AUTH)
        ctx.minimum_version = ssl.TLSVersion.TLSv1_2
        ctx.load_cert_chain(tls_dir / "server.crt", tls_dir / "server.key")
        return ctx
    except (OSError, RuntimeError, ssl.SSLError, subprocess.TimeoutExpired) as err:
        log(f"https off: {err}")
        return None


def ca_der(config_dir: Path) -> bytes | None:
    try:
        return (config_dir / "tls" / "ca.der").read_bytes()
    except OSError:
        return None
