"""Asking the router to open a port while you host (UPnP), so players can reach you
directly. Off unless the host turns it on, with a warning: while it's open, anyone on
the internet who finds the port can try to connect.

    mapping = PortMapping(7777)
    mapping.open()          # (in a helper thread: finding the router takes a few seconds)
    mapping.status_text()   # for the PARTY tab
    mapping.close()         # when hosting stops

Every port opened is written to UserData/upnp.json until it's closed, so if the game
crashes, the next launch closes it (cleanup_leftovers).
"""
import json
import os
import re
import socket
import time
import urllib.error
import urllib.parse
import urllib.request
from xml.etree import ElementTree

SSDP_ADDRESS = ("239.255.255.250", 1900)
SEARCH_TIME = 3.0
HTTP_TIMEOUT = 5.0
LEASE = 7200            # seconds; renewed while hosting (some routers only allow 0 = forever)
RENEW_EVERY = 3000
SERVICES = ("urn:schemas-upnp-org:service:WANIPConnection:2",
            "urn:schemas-upnp-org:service:WANIPConnection:1",
            "urn:schemas-upnp-org:service:WANPPPConnection:1")
DESCRIPTION = "Linked Reality"


class UPnPError(Exception):
    """Something the host should read."""


def record_file():
    from paths import USER_DIR
    return USER_DIR / "upnp.json"


def find_router(ssdp_address=None, timeout=SEARCH_TIME):
    """(control URL, service type) of the router's port-forwarding service. Raises UPnPError."""
    target = ssdp_address or SSDP_ADDRESS
    request = ("M-SEARCH * HTTP/1.1\r\n"
               f"HOST: {SSDP_ADDRESS[0]}:{SSDP_ADDRESS[1]}\r\n"
               'MAN: "ssdp:discover"\r\n'
               "MX: 2\r\n"
               "ST: urn:schemas-upnp-org:device:InternetGatewayDevice:1\r\n\r\n").encode()
    sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    sock.settimeout(0.5)
    locations = []
    try:
        sock.sendto(request, target)
        end = time.monotonic() + timeout
        while time.monotonic() < end:
            try:
                data, _ = sock.recvfrom(4096)
            except socket.timeout:
                continue
            match = re.search(rb"(?im)^location:\s*(\S+)", data)
            if match and match.group(1) not in locations:
                locations.append(match.group(1))
                break
    except OSError as err:
        raise UPnPError(f"couldn't look for a router ({err})") from None
    finally:
        sock.close()
    if not locations:
        raise UPnPError("no router answered; is UPnP on?")
    location = locations[0].decode("ascii", "replace")
    try:
        with urllib.request.urlopen(location, timeout=HTTP_TIMEOUT) as answer:
            tree = ElementTree.fromstring(answer.read(512 * 1024))
    except (OSError, ValueError, ElementTree.ParseError) as err:
        raise UPnPError(f"the router's description couldn't be read ({err})") from None
    for service in tree.iter():
        if not service.tag.endswith("service"):
            continue
        fields = {child.tag.rsplit("}", 1)[-1]: (child.text or "").strip() for child in service}
        if fields.get("serviceType") in SERVICES and fields.get("controlURL"):
            return urllib.parse.urljoin(location, fields["controlURL"]), fields["serviceType"]
    raise UPnPError("the router doesn't offer port forwarding over UPnP")


def soap(control_url, service, action, arguments):
    """Call a UPnP action; returns the answer's fields. Raises UPnPError."""
    body = "".join(f"<{k}>{v}</{k}>" for k, v in arguments.items())
    envelope = ('<?xml version="1.0"?>'
                '<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/" '
                's:encodingStyle="http://schemas.xmlsoap.org/soap/encoding/"><s:Body>'
                f'<u:{action} xmlns:u="{service}">{body}</u:{action}></s:Body></s:Envelope>')
    request = urllib.request.Request(control_url, data=envelope.encode(), method="POST", headers={
        "Content-Type": 'text/xml; charset="utf-8"', "SOAPAction": f'"{service}#{action}"'})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as answer:
            text = answer.read(64 * 1024)
    except urllib.error.HTTPError as err:
        detail = err.read(64 * 1024).decode("utf-8", "replace")
        code = re.search(r"<errorCode>(\d+)</errorCode>", detail)
        words = re.search(r"<errorDescription>([^<]*)</errorDescription>", detail)
        raise UPnPError(f"the router refused ({code.group(1) if code else err.code}"
                        f"{': ' + words.group(1) if words else ''})") from None
    except (OSError, ValueError) as err:
        raise UPnPError(f"the router didn't answer ({err})") from None
    try:
        tree = ElementTree.fromstring(text)
    except ElementTree.ParseError:
        return {}
    return {e.tag.rsplit("}", 1)[-1]: (e.text or "") for e in tree.iter()}


def local_address_for(control_url):
    """This computer's address on the router's network."""
    host = urllib.parse.urlparse(control_url).hostname
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.connect((host, 1900))
        return probe.getsockname()[0]
    finally:
        probe.close()


class PortMapping:
    def __init__(self, port, record=None, ssdp_address=None, log=print):
        self.port = port
        self.record = record or record_file()
        self.ssdp_address = ssdp_address
        self.log = log
        self.status = "opening"        # opening, open, failed, closed
        self.problem = None
        self.external_ip = None
        self.control = None
        self.opened_at = 0.0
        self.lease = LEASE

    def open(self):
        """Find the router and open the port. True if it worked."""
        try:
            self.control = find_router(self.ssdp_address)
            self._add()
            self.status = "open"
            try:
                self.external_ip = soap(*self.control, "GetExternalIPAddress", {}).get(
                    "NewExternalIPAddress") or None
            except UPnPError:
                pass
            _remember(self.record, self.port, self.control)
            self.log(f"[upnp] the router opened port {self.port}")
            return True
        except UPnPError as err:
            self.status, self.problem = "failed", str(err)
            self.log(f"[upnp] couldn't open port {self.port}: {err}")
            return False

    def _add(self):
        control_url, service = self.control
        arguments = {"NewRemoteHost": "", "NewExternalPort": self.port, "NewProtocol": "TCP",
                     "NewInternalPort": self.port, "NewInternalClient": local_address_for(control_url),
                     "NewEnabled": 1, "NewPortMappingDescription": DESCRIPTION,
                     "NewLeaseDuration": self.lease}
        try:
            soap(control_url, service, "AddPortMapping", arguments)
        except UPnPError as err:
            if "725" not in str(err) or self.lease == 0:   # 725: only permanent leases allowed
                raise
            self.lease = arguments["NewLeaseDuration"] = 0
            soap(control_url, service, "AddPortMapping", arguments)
        self.opened_at = time.monotonic()

    def due(self):
        """True when a timed lease should be renewed."""
        return self.status == "open" and self.lease and time.monotonic() - self.opened_at > RENEW_EVERY

    def renew(self):
        """Keep a timed lease going (call, in a helper thread, when due())."""
        if self.due():
            self.opened_at = time.monotonic()
            try:
                self._add()
            except UPnPError as err:
                self.log(f"[upnp] couldn't renew port {self.port}: {err}")

    def close(self):
        if self.status != "open":
            return
        try:
            _delete(self.control, self.port)
        except UPnPError as err:
            self.log(f"[upnp] couldn't close port {self.port}: {err}")
        self.status = "closed"
        _forget(self.record, self.port)

    def status_text(self):
        if self.status == "opening":
            return f"Router: opening port {self.port}..."
        if self.status == "open":
            return f"Router: port {self.port} is open while you host"
        if self.status == "failed":
            return f"Router: couldn't open port {self.port} ({self.problem})"
        return f"Router: port {self.port} closed"


def _delete(control, port):
    control_url, service = control
    soap(control_url, service, "DeletePortMapping",
         {"NewRemoteHost": "", "NewExternalPort": port, "NewProtocol": "TCP"})


def _read(record):
    try:
        data = json.loads(record.read_text(encoding="utf-8"))
        return [m for m in data.get("mappings", []) if isinstance(m, dict)]
    except (OSError, ValueError, AttributeError):
        return []


def _write(record, mappings):
    try:
        if mappings:
            temp = record.with_name(record.name + ".tmp")
            temp.write_text(json.dumps({"mappings": mappings}, indent=2), encoding="utf-8")
            os.replace(temp, record)
        elif record.exists():
            record.unlink()
    except OSError:
        pass


def _remember(record, port, control):
    mappings = [m for m in _read(record) if m.get("port") != port]
    _write(record, mappings + [{"port": port, "control": list(control)}])


def _forget(record, port):
    _write(record, [m for m in _read(record) if m.get("port") != port])


def cleanup_leftovers(record=None, log=print):
    """Close ports a crashed game left open (run at start, in a helper thread)."""
    record = record or record_file()
    for mapping in _read(record):
        try:
            _delete(tuple(mapping["control"]), int(mapping["port"]))
            log(f"[upnp] closed port {mapping['port']}, left open last time")
        except (UPnPError, KeyError, TypeError, ValueError) as err:
            log(f"[upnp] couldn't close port {mapping.get('port')} from last time: {err}")
    _write(record, [])
