import re
import datetime
import hashlib
from config import CONF_FILE_PATH
import ipaddress


# =====================================================
# Helper functions: block generation, hashing, parsing
# =====================================================

def generate_reservation_block(hostname: str, mac: str, ip: str) -> str:
    """Generate a DHCP reservation block (without hash line)."""
    hostname = (hostname or "").strip()
    mac = (mac or "").strip().lower()
    ip = (ip or "").strip()
    return (
        f"host {hostname} {{\n"
        f"  hardware ethernet {mac};\n"
        f"  fixed-address {ip};\n"
        f"}}"
    )


def _normalize_block_for_hash(block: str) -> str:
    """
    Normalize block into a single-line representation for consistent MD5 hashing.
    Example:
        host phone11 {
          hardware ethernet cc:dd:ee:ff:00:11;
          fixed-address 192.168.1.103;
        }
    → "host phone11{hardware ethernet cc:dd:ee:ff:00:11;fixed-address 192.168.1.103;}"
    """
    # Remove newlines, tabs, and extra spaces
    normalized = re.sub(r"\s+", "", block)
    return normalized


def calculate_reservation_hash(block: str) -> str:
    """Return MD5 hash of the normalized reservation block."""
    normalized = _normalize_block_for_hash(block)
    return hashlib.md5(normalized.encode("utf-8")).hexdigest()


def _read_conf_text() -> str:
    with open(CONF_FILE_PATH, "r") as f:
        return f.read()


def _write_conf_text(text: str):
    with open(CONF_FILE_PATH, "w") as f:
        f.write(text)


# =====================================================
# Validation helpers
# =====================================================

def is_valid_mac(mac: str) -> bool: 
    return re.match(r"^([0-9A-Fa-f]{2}[:-]){5}([0-9A-Fa-f]{2})$", (mac or "").strip()) is not None

def is_valid_ipv4(ip: str) -> bool:
    """Return True if the string is a valid IPv4 address (RFC 791/1122)."""
    try:
        ipaddress.IPv4Address(ip.strip())
        return True
    except Exception:
        return False



def validate_reservation_fields(hostname: str, mac: str, ip: str):
    """Validate hostname, MAC, and IPv4 address syntax."""
    errors = []
    hostname = (hostname or "").strip()
    mac = (mac or "").strip()
    ip = (ip or "").strip()

    if not hostname or not mac or not ip:
        errors.append("All fields are required.")
    elif not is_valid_mac(mac):
        errors.append("Invalid MAC address format.")
    elif not is_valid_ipv4(ip):
        errors.append("Invalid IP address format.")
    return errors



def check_reservation_uniqueness(
    mac: str,
    ip: str,
    reservations,
    ignore_mac: str | None = None,
    ignore_ip: str | None = None,
    ignore_hash: str | None = None,
):
    mac_norm = (mac or "").strip().lower()
    ip_norm = (ip or "").strip()
    ignore_mac_norm = (ignore_mac or "").strip().lower() if ignore_mac else None
    ignore_ip_norm = (ignore_ip or "").strip() if ignore_ip else None

    # Exclude the record being edited (by hash)
    if ignore_hash:
        reservations = [r for r in reservations if r.get("hash") != ignore_hash]

    existing_macs = [r.get("mac", "").lower() for r in reservations]
    existing_ips = [r.get("ip", "") for r in reservations]

    errors = []
    if mac_norm in existing_macs and (ignore_mac_norm is None or mac_norm != ignore_mac_norm):
        errors.append("This MAC already has a reservation.")
    if ip_norm in existing_ips and (ignore_ip_norm is None or ip_norm != ignore_ip_norm):
        errors.append("This IP already has a reservation.")
    return errors


# =====================================================
# Parsing and hash assignment
# =====================================================

def find_reservations_with_hashes():
    """
    Parse dhcpd.conf and return a list of dicts:
    [{'hash': <hash or None>, 'hostname': ..., 'mac': ..., 'ip': ..., 'block': ..., 'start': i1, 'end': i2}]
    Skips commented-out or example host blocks (lines starting with '#').
    """
    content = _read_conf_text()

    # Pattern to match only active (non-commented) host blocks.
    # (1) optional preceding hash line
    # (2) host keyword NOT preceded by '#'
    pattern = re.compile(
        r'(?:#(?P<hash>[a-f0-9]{32})\s*\n)?\s*(?<!#)\bhost\s+(?P<hostname>[^\s{]+)\s*\{(?P<body>[^}]*)\}',
        re.IGNORECASE | re.DOTALL,
    )

    reservations = []
    for match in pattern.finditer(content):
        block = match.group(0)

        # ---- Safety filter: skip fully commented-out blocks ----
        # Handles multi-line commented examples like:
        #   # host test {
        #   #   hardware ethernet ...
        #   #   fixed-address ...
        #   # }
        if all(line.strip().startswith("#") or not line.strip() for line in block.splitlines()):
            continue

        h = match.group("hash")
        hostname = match.group("hostname")
        body = match.group("body")

        mac_match = re.search(
            r"hardware\s+ethernet\s+([0-9A-Fa-f: -]{17})\s*;", body, flags=re.IGNORECASE
        )
        ip_match = re.search(
            r"fixed-address\s+([0-9\.]+)\s*;", body, flags=re.IGNORECASE
        )

        mac = (mac_match.group(1) if mac_match else "").replace("-", ":").lower()
        ip = ip_match.group(1) if ip_match else ""

        reservations.append(
            {
                "hash": h,
                "hostname": hostname.strip(),
                "mac": mac.strip(),
                "ip": ip.strip(),
                "block": block.strip(),
                "start": match.start(),
                "end": match.end(),
            }
        )

    return reservations



def assign_missing_hashes() -> int:
    """
    Scan the config file for reservations without hashes,
    generate and insert hash comments above them.
    Return number of hashes added.
    """
    content = _read_conf_text()
    reservations = find_reservations_with_hashes()

    new_content = content
    offset = 0
    added = 0

    for r in reservations:
        if not r["hash"]:
            block = r["block"].strip()
            h = calculate_reservation_hash(block)
            insert_pos = r["start"] + offset
            new_line = f"\n#{h}\n{block}"
            new_content = (
                new_content[:insert_pos] + new_line + new_content[r["end"] + offset :]
            )
            offset += len(new_line) - (r["end"] - r["start"])
            added += 1

    if added > 0:
        _write_conf_text(new_content.strip() + "\n")
    return added


# =====================================================
# Reservation management
# =====================================================

def list_reservations():
    """
    Return list of reservations (ensuring all have hash identifiers).
    """
    # Automatically add missing hashes before parsing
    assign_missing_hashes()
    reservations = find_reservations_with_hashes()
    result = []

    for r in reservations:
        result.append(
            {
                "hash": r["hash"],
                "hostname": r["hostname"],
                "mac": r["mac"],
                "ip": r["ip"],
            }
        )
    return result


def add_reservation(hostname: str, mac: str, ip: str) -> bool:
    """Append a new reservation to the config, with hash line and clean newline spacing."""
    block = generate_reservation_block(hostname, mac, ip)
    h = calculate_reservation_hash(block)
    hashed_block = f"\n#{h}\n{block}\n"

    content = _read_conf_text()
    _write_conf_text(content.rstrip() + hashed_block)
    return True


def delete_reservation(res_hash: str) -> bool:
    """
    Delete reservation by hash comment line.
    """
    if not res_hash:
        return False
    content = _read_conf_text()

    # Regex that matches the hash line and its corresponding host block
    pattern = re.compile(
        r"#" + re.escape(res_hash) + r"\s*\n\s*host\s+[^{]+\{[^}]*\}",
        re.IGNORECASE | re.DOTALL,
    )

    new_content, n = pattern.subn("", content)
    if n > 0:
        _write_conf_text(new_content.strip() + "\n")
        return True
    return False


def update_reservation_record(res_hash: str, hostname: str, mac: str, ip: str):
    """Replace a reservation by hash with a new one (new hash generated)."""
    delete_reservation(res_hash)
    add_reservation(hostname, mac, ip)
    return True
