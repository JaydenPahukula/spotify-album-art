"""Serial port and connection management"""

import enum
import logging
import os
import threading
import time

import serial.tools.list_ports
from PIL import Image
from serial.serialutil import SerialException
from serial.tools.list_ports_common import ListPortInfo

from src.state import state

BAUD_RATE = 230400
LAST_PORT_PATH: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "port.txt")
BRIGHTNESS_PATH: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "brightness.txt")

PACKET_START = b"\xab\xcd"
MAX_RETRIES = 3
READY_TIMEOUT_S = 5

# flag to tell the listener thread when the serial connection is open
_connection_open_flag = threading.Event()
# set once the board has finished booting and sent READY
_device_ready_flag = threading.Event()

_write_lock = threading.Lock()


class Msg(enum.Enum):
    TEST = 0
    IMAGE = 1
    NO_IMAGE = 2
    BRIGHTNESS = 3


def initialize_serial():
    state.serial_connection.baudrate = BAUD_RATE
    # load saved brightness
    brightness = _load_setting(BRIGHTNESS_PATH)
    if brightness is not None and brightness.isdigit():
        state.brightness = min(int(brightness), 100)
    # start the background listener thread
    _connection_open_flag.clear()
    threading.Thread(target=_listener_thread, daemon=True).start()
    # check for a last used port
    port = _load_setting(LAST_PORT_PATH)
    if port is not None:
        logging.info("Selected previously used port: %s", port)
        _switch_port(port)


def set_brightness(percent: int):
    state.brightness = percent
    _save_setting(BRIGHTNESS_PATH, str(percent))
    _send_brightness()


def _send_brightness():
    serial_send(Msg.BRIGHTNESS, bytes([round(state.brightness * 255 / 100)]))


def get_port_list() -> list[ListPortInfo]:
    return sorted(serial.tools.list_ports.comports(), key=lambda port: port.device)


def update_selected_port(port: str | None) -> None:
    if port == state.serial_connection.port and state.serial_connection.is_open:
        return
    _switch_port(port, True)


def _switch_port(new_port: str | None, notify_on_fail: bool = False):
    # switch ports in the background
    threading.Thread(
        target=_switch_port_thread, args=[new_port, notify_on_fail], daemon=True
    ).start()


def _switch_port_thread(new_port: str | None, notify_on_fail: bool):
    if state.serial_establishing_connection:
        return
    state.serial_establishing_connection = True
    state.tray_icon.update_menu()

    conn = state.serial_connection

    # close current connection if needed
    if conn.is_open:
        _connection_open_flag.clear()
        _device_ready_flag.clear()
        conn.close()
        logging.info("Closed serial connection on %s", conn.port)

    conn.port = new_port

    # open new connection
    if new_port is not None:
        try:
            _device_ready_flag.clear()
            conn.open()
            _connection_open_flag.set()
            logging.info("Opened serial connection on %s", conn.port)
            # the board resets when the port opens, wait for it to boot
            if not _device_ready_flag.wait(timeout=READY_TIMEOUT_S):
                logging.warning("Device did not send READY, assuming it is ready")
                _device_ready_flag.set()
            _send_brightness()
            send_image(state.image)
        except SerialException:
            _connection_open_flag.clear()
            logging.info("Failed to open serial connection on %s", conn.port)
            if notify_on_fail:
                state.tray_icon.notify("Failed to connect to device on " + conn.port)
            conn.port = None

    _save_setting(LAST_PORT_PATH, conn.port or "")
    state.serial_establishing_connection = False
    state.tray_icon.update_menu()


def _load_setting(path: str) -> str | None:
    try:
        with open(path, "r", encoding="utf-8") as file:
            value = file.readline().strip()
        return value if len(value) > 0 else None
    except FileNotFoundError:
        return None


def _save_setting(path: str, value: str):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8") as file:
        file.write(value)


def _listener_thread():
    while True:
        # wait until serial connection is open
        _connection_open_flag.wait()
        conn = state.serial_connection
        if not conn.is_open:
            # connection isn't open, try again in a second
            time.sleep(1)
            continue
        try:
            line = conn.readline().decode(errors="replace").strip()
            if len(line) == 0:
                continue
            if not _device_ready_flag.is_set():
                # ignore boot output, which may share a line with READY
                if line.endswith("READY"):
                    logging.info("Device ready")
                    _device_ready_flag.set()
                continue
            _process_message(line)
        except (SerialException, OSError):
            _connection_open_flag.clear()
            _device_ready_flag.clear()
            conn.close()
            state.tray_icon.update_menu()
            logging.info("Lost serial connection on %s", conn.port)


def _process_message(line: str):
    if line.startswith("OK"):
        logging.info("Device: %s", line)
        state.serial_retries = 0
    elif line.startswith("ERR"):
        logging.warning("Device: %s", line)
        if state.serial_last_packet is not None and state.serial_retries < MAX_RETRIES:
            state.serial_retries += 1
            logging.info("Resending last packet (attempt %d)", state.serial_retries)
            _write(state.serial_last_packet)
    else:
        logging.info("Device: %s", line)


def send_image(image: Image.Image | None):
    if image is None:
        serial_send(Msg.NO_IMAGE)
        return
    data = bytearray()
    for r, g, b in image.getdata():
        rgb565 = ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)
        data.append(rgb565 & 0xFF)
        data.append(rgb565 >> 8)
    serial_send(Msg.IMAGE, bytes(data))


def serial_send(msg: Msg, payload: bytes = b""):
    checksum = (msg.value + sum(payload)) & 0xFF
    packet = PACKET_START + bytes([msg.value]) + payload + bytes([checksum])
    state.serial_last_packet = packet
    state.serial_retries = 0
    _write(packet)


def _write(packet: bytes):
    conn = state.serial_connection
    with _write_lock:
        if not conn.is_open or not _device_ready_flag.is_set():
            return
        try:
            conn.write(packet)
        except (SerialException, OSError):
            logging.warning("Failed to write to serial connection on %s", conn.port)
