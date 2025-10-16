from isc_dhcp_leases import IscDhcpLeases
from config import LEASE_FILE_PATH
import re
import datetime

def remove_lease(ip):
    try:
        with open(LEASE_FILE_PATH, "r") as f:
            content = f.read()

        # Backup original lease file
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        backup_path = f"{LEASE_FILE_PATH}.bak.{timestamp}"
        with open(backup_path, "w") as f:
            f.write(content)

        # Remove lease block for the given IP
        pattern = re.compile(rf'lease\s+{re.escape(ip)}\s+\{{[^}}]*\}}\n?', re.MULTILINE)
        new_content, count = pattern.subn("", content)

        if count == 0:
            return False

        with open(LEASE_FILE_PATH, "w") as f:
            f.write(new_content.strip() + "\n")

        return True
    except Exception as e:
        print(f"[ERROR] remove_lease(): {e}")
        return False


def get_current_leases(reservation_macs=None):
    leases = IscDhcpLeases(LEASE_FILE_PATH).get_current()
    
    # Convert reservation MACs to lowercase for matching
    reservation_macs = set(mac.lower() for mac in (reservation_macs or []))

    for lease in leases.values():
        lease.is_reserved = lease.ethernet.lower() in reservation_macs if lease.ethernet else False

    return leases

def get_lease_by_ip(ip: str):
    """Return a single lease object by IP, or None if not found."""
    try:
        leases = IscDhcpLeases(LEASE_FILE_PATH).get()
        return next((l for l in leases if getattr(l, "ip", None) == ip), None)
    except Exception as e:
        print(f"[ERROR] get_lease_by_ip({ip}): {e}")
        return None


def form_defaults_from_lease(ip: str):
    """Return a dict of form defaults for converting a lease to a reservation."""
    lease = get_lease_by_ip(ip)
    if not lease:
        return None
    return {
        "hostname": (getattr(lease, "hostname", "") or "").strip(),
        "mac": (getattr(lease, "ethernet", "") or "").strip(),
        "ip": (getattr(lease, "ip", "") or "").strip(),
    }
