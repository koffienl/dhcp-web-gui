from config import CONF_FILE_PATH
import datetime
import re

def extract_global_options(config_text):
    """Extract global dhcp options not inside any block (host/subnet)"""
    lines = config_text.splitlines()
    global_lines = []
    in_block = False

    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        if stripped.endswith("{"):
            in_block = True
        elif stripped == "}":
            in_block = False
        elif not in_block:
            global_lines.append(stripped)

    return "\n".join(global_lines)


def replace_global_options(config_text, new_globals_text):
    """Replace the global options section in the config file."""
    lines = config_text.splitlines()
    in_block = False
    updated_lines = []
    for line in lines:
        stripped = line.strip()
        if stripped.endswith("{"):
            in_block = True
        elif stripped == "}":
            in_block = False

        if not in_block and stripped and not stripped.endswith("{") and not stripped.startswith("host") and not stripped.startswith("subnet"):
            # Skip global lines — we’ll replace them
            continue
        updated_lines.append(line)

    # Insert new global options at the top
    return new_globals_text.strip() + "\n\n" + "\n".join(updated_lines)


def backup_and_write_conf(new_text):
    timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
    backup_path = f"{CONF_FILE_PATH}.bak.{timestamp}"
    
    with open(CONF_FILE_PATH, "r") as f:
        original = f.read()
    
    with open(backup_path, "w") as f:
        f.write(original)

    with open(CONF_FILE_PATH, "w") as f:
        f.write(new_text.strip() + "\n")
