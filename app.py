from flask import Flask, render_template, request, redirect, url_for, flash, jsonify
from dhcp.leases import get_current_leases, form_defaults_from_lease, get_lease_by_ip, remove_lease
from config import DEBUG, PORT, SECRET_KEY, LEASE_FILE_PATH, CONF_FILE_PATH
from version import __version__
from dhcp.reservations import (
    list_reservations,
    add_reservation,
    delete_reservation,
    is_valid_mac,
    validate_reservation_fields,
    check_reservation_uniqueness,
    update_reservation_record,
)
from dhcp.server_config import extract_global_options, replace_global_options, backup_and_write_conf
from dhcp.pools import list_subnets
import datetime, re

app = Flask(__name__)
app.secret_key = SECRET_KEY


# =========================================
# Index / Leases
# =========================================
@app.route("/")
def index():
    reservations = list_reservations()
    reservation_macs = [r["mac"].lower() for r in reservations]
    leases = get_current_leases(reservation_macs)
    return render_template("leases.html", leases=leases)


@app.route("/lease/delete/<ip>")
def delete_lease(ip):
    success = remove_lease(ip)
    if success:
        flash(f"Lease for {ip} deleted.", "success")
    else:
        flash(f"Failed to delete lease for {ip}.", "danger")
    return redirect(url_for("index"))


# =========================================
# Reservations
# =========================================
@app.route("/reservations")
def reservations():
    # Automatically ensures all reservations have hashes
    entries = list_reservations()
    return render_template("reservations.html", reservations=entries)


@app.route("/reservations/new")
def new_reservation_form():
    return render_template("reservation_form.html", hostname="", mac="", ip="")


@app.route("/reservations/convert/<ip>", methods=["GET", "POST"])
def convert_lease_to_reservation(ip):
    # Use helper to fetch lease defaults
    lease_defaults = form_defaults_from_lease(ip)
    if not lease_defaults:
        flash("Lease not found for IP: " + ip, "danger")
        return redirect(url_for("index"))

    if request.method == "POST":
        hostname = request.form["hostname"].strip()
        mac = request.form["mac"].strip()
        ip_addr = request.form["ip"].strip()

        if not hostname or not mac or not ip_addr:
            flash("All fields are required.", "danger")
            return redirect(url_for("convert_lease_to_reservation", ip=ip))

        if not is_valid_mac(mac):
            flash("Invalid MAC address format.", "danger")
            return redirect(url_for("convert_lease_to_reservation", ip=ip))

        # Add reservation
        if add_reservation(hostname, mac, ip_addr):
            # Try removing the lease
            remove_lease(ip_addr)
            flash("Reservation added and lease removed.", "success")
        else:
            flash("Failed to add reservation.", "danger")

        return redirect(url_for("index"))

    # GET → prefill form
    return render_template(
        "reservation_form.html",
        hostname=lease_defaults["hostname"],
        mac=lease_defaults["mac"],
        ip=lease_defaults["ip"],
    )


@app.route("/reservations/save", methods=["POST"])
def save_reservation():
    """
    Handles saving of a new reservation (Add or Convert modal).
    Expects form fields: hostname, mac, ip.
    """
    try:
        data = request.form
        hostname = data.get("hostname", "").strip()
        mac = data.get("mac", "").strip()
        ip = data.get("ip", "").strip()
        convert_from_ip = data.get("convert_from_ip", "").strip()

        # Basic validation
        reservations = list_reservations()
        errors = validate_reservation_fields(hostname, mac, ip)
        if not errors:
            # Uniqueness for new entries
            errors = check_reservation_uniqueness(mac, ip, reservations)

        if errors:
            return jsonify({"status": "error", "messages": errors}), 400

        # Persist new reservation
        add_reservation(hostname, mac, ip)

        # If conversion: remove lease
        if convert_from_ip:
            removed = remove_lease(convert_from_ip)
            msg = f"Reservation added; lease {convert_from_ip} {'removed' if removed else 'could not be removed'}."
            return jsonify({"status": "ok", "message": msg}), 200

        return jsonify({"status": "ok", "message": "Reservation added successfully!"}), 200

    except Exception as e:
        return jsonify({"status": "error", "messages": [str(e)]}), 500


@app.route("/reservations/update", methods=["POST"])
def update_reservation_view():
    """
    Updates an existing reservation identified by its unique hash.
    """
    data = request.form
    reservation_hash = data.get("reservation_hash", "").strip()
    hostname = data.get("hostname", "").strip()
    mac = data.get("mac", "").strip()
    ip = data.get("ip", "").strip()

    # Validate
    reservations = list_reservations()
    errors = validate_reservation_fields(hostname, mac, ip)
    if not errors:
        # Uniqueness check, ignoring this same record by hash
        errors = check_reservation_uniqueness(
            mac, ip, reservations, ignore_hash=reservation_hash
        )

    if errors:
        return jsonify({"status": "error", "messages": errors}), 400

    # Apply update (deletes old block by hash and writes a new one)
    update_reservation_record(reservation_hash, hostname, mac, ip)

    return jsonify({"status": "ok", "message": "Reservation updated successfully!"})


@app.route("/reservations/delete/<hash>")
def delete_reservation_view(hash):
    """
    Deletes a reservation identified by its MD5 hash.
    """
    success = delete_reservation(hash)
    if success:
        flash(f"Reservation deleted successfully.", "success")
    else:
        flash(f"No reservation found for the provided hash.", "warning")
    return redirect(url_for("reservations"))


# =========================================
# Pools / Config (unchanged wiring)
# =========================================

@app.route("/pools", methods=["GET"])
def view_pools():
    """Display all DHCP subnets and their pools."""
    subnets = list_subnets()
    return render_template("pools.html", subnets=subnets)


@app.route("/config")
def config_view():
    """Display DHCP server global configuration options."""
    config_data = extract_global_options(CONF_FILE_PATH)
    return render_template("config_server.html", config=config_data)


@app.route("/config/update", methods=["POST"])
def update_config():
    """Update DHCP global configuration options."""
    form_data = request.form.to_dict()
    replace_global_options(CONF_FILE_PATH, form_data)
    backup_and_write_conf(CONF_FILE_PATH)
    flash("Configuration updated.", "success")
    return redirect(url_for("config_view"))


# =========================================
# Misc
# =========================================
@app.context_processor
def inject_globals():
    return dict(debug=DEBUG, version=__version__)


def inject_debug_flag():
    return dict(debug=DEBUG)


if __name__ == "__main__":
    app.run(debug=DEBUG, port=PORT, host="0.0.0.0")
