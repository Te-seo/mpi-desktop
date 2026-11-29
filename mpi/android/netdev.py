"""Reference parser for Android interface byte counters."""

from typing import Optional, Tuple


def parse_proc_net_dev(text: str) -> Tuple[Optional[int], Optional[int]]:
    """Return aggregate non-loopback RX/TX byte counters from ``/proc/net/dev``.

    The kernel format carries eight RX fields followed by eight TX fields.  A
    malformed interface line is ignored instead of making a partially readable
    device look like it has zero traffic; ``(None, None)`` means no usable
    interface was present.
    """
    rx_total = 0
    tx_total = 0
    found = False
    for line in text.splitlines():
        if ":" not in line:
            continue
        iface, fields_text = line.split(":", 1)
        if iface.strip() == "lo":
            continue
        fields = fields_text.split()
        if len(fields) < 9:
            continue
        try:
            rx = int(fields[0])
            tx = int(fields[8])
        except ValueError:
            continue
        if rx < 0 or tx < 0:
            continue
        rx_total += rx
        tx_total += tx
        found = True
    return (rx_total, tx_total) if found else (None, None)
