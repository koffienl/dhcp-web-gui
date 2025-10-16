import re
from config import CONF_FILE_PATH

def list_subnets():
    with open(CONF_FILE_PATH, "r") as f:
        lines = f.readlines()

    subnets = []
    in_subnet = False
    current = {}
    block_lines = []

    for line in lines:
        stripped = line.strip()

        # Detect start of subnet block
        if stripped.startswith("subnet") and "netmask" in stripped and "{" in stripped:
            in_subnet = True
            current = {
                "subnet": stripped.split()[1],
                "netmask": stripped.split()[3],
                "ranges": [],
                "router": None,
                "broadcast": None,
                "dns": [],
                "domain_name": None,
                "subnet_mask": None,
                "default_lease_time": None,
                "max_lease_time": None,
                "allow_unknown": None,
                "deny_unknown": None
            }
            block_lines = []
            continue

        if in_subnet:
            if "}" in stripped:
                # End of subnet block
                block = "\n".join(block_lines)

                current["ranges"] = [
                    {"start": m[0], "end": m[1]}
                    for m in re.findall(r'range\s+([\d\.]+)\s+([\d\.]+);', block)
                ]

                if match := re.search(r'option\s+routers\s+([\d\.]+);', block):
                    current["router"] = match.group(1)

                if match := re.search(r'option\s+broadcast-address\s+([\d\.]+);', block):
                    current["broadcast"] = match.group(1)

                if match := re.search(r'option\s+subnet-mask\s+([\d\.]+);', block):
                    current["subnet_mask"] = match.group(1)

                if match := re.search(r'option\s+domain-name\s+"([^"]+)";', block):
                    current["domain_name"] = match.group(1)

                if match := re.search(r'option\s+domain-name-servers\s+([^;]+);', block):
                    current["dns"] = [ip.strip() for ip in match.group(1).split(",")]

                if match := re.search(r'default-lease-time\s+(\d+);', block):
                    current["default_lease_time"] = int(match.group(1))

                if match := re.search(r'max-lease-time\s+(\d+);', block):
                    current["max_lease_time"] = int(match.group(1))

                current["allow_unknown"] = "allow unknown-clients;" in block
                current["deny_unknown"] = "deny unknown-clients;" in block

                subnets.append(current)
                in_subnet = False
            else:
                block_lines.append(stripped)

    return subnets
