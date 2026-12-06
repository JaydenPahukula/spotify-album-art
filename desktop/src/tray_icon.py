"""System tray icon menu"""

import logging
import os

import pystray
from PIL import Image
from serial.tools.list_ports_common import ListPortInfo

from src.serial_comm import (
    Msg,
    get_port_list,
    serial_send,
    set_brightness,
    update_selected_port,
)
from src.state import exit_app, state

ICON_PATH: str = os.path.join(os.path.dirname(os.path.dirname(__file__)), "assets", "disk.png")
BRIGHTNESS_LEVELS = [100, 75, 50, 25, 10]


def init_tray_icon():
    state.tray_icon = pystray.Icon(
        "SpotifyAlbumArt",
        Image.open(ICON_PATH),
        "Spotify Album Art",
        pystray.Menu(
            pystray.MenuItem("Debug", _handle_test_button),
            pystray.MenuItem(
                "Show Current Image",
                _handle_show_image,
                enabled=lambda _: state.image is not None,
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem(
                lambda _: (
                    "Connecting..."
                    if state.serial_establishing_connection
                    else (
                        f"Connected on {state.serial_connection.port}"
                        if state.serial_connection.is_open
                        else "No device connected"
                    )
                ),
                pystray.Menu(_rebuild_port_menu),
                enabled=lambda _: not state.serial_establishing_connection,
            ),
            pystray.MenuItem(
                lambda _: f"Brightness: {state.brightness}%",
                pystray.Menu(
                    *[
                        pystray.MenuItem(
                            f"{level}%",
                            _mk_handle_brightness(level),
                            checked=_mk_is_brightness_checked(level),
                            radio=True,
                        )
                        for level in BRIGHTNESS_LEVELS
                    ]
                ),
            ),
            pystray.Menu.SEPARATOR,
            pystray.MenuItem("Exit", exit_app),
        ),
    )
    state.tray_icon.run_detached()


def _rebuild_port_menu():
    ports = get_port_list()
    menu_items = []
    if len(ports) == 0:
        menu_items.append(pystray.MenuItem("No ports available", lambda: None, enabled=False))
    else:
        for port in ports:
            menu_items.append(
                pystray.MenuItem(
                    f"{port.device} - {port.description}",
                    _mk_handle_select_port(port),
                    checked=_mk_is_port_checked(port),
                    radio=True,
                )
            )
    menu_items.append(pystray.Menu.SEPARATOR)
    menu_items.append(pystray.MenuItem("Refresh List", state.tray_icon.update_menu))
    if state.serial_connection.is_open:
        menu_items.append(pystray.MenuItem("Disconnect", _handle_disconnect))
    return menu_items


def _mk_handle_select_port(port: ListPortInfo):
    return lambda icon, item: _handle_select_port(icon, port)


def _handle_select_port(icon, port: ListPortInfo):
    logging.info("User selected port: %s", port.device)
    update_selected_port(port.device)
    icon.update_menu()


def _mk_is_port_checked(port: ListPortInfo):
    return (
        lambda item: state.serial_connection.port == port.device and state.serial_connection.is_open
    )


def _handle_disconnect():
    logging.info("User selected disconnect")
    update_selected_port(None)
    state.tray_icon.update_menu()


def _mk_handle_brightness(level: int):
    return lambda icon, item: _handle_brightness(icon, level)


def _handle_brightness(icon, level: int):
    logging.info("User selected brightness: %d%%", level)
    set_brightness(level)
    icon.update_menu()


def _mk_is_brightness_checked(level: int):
    return lambda item: state.brightness == level


def _handle_test_button():
    logging.info("TEST")
    serial_send(Msg.TEST)


def _handle_show_image():
    if state.image is None:
        state.tray_icon.notify("Could not find a media thumbnail", " ")
    else:
        preview_image = state.image.resize(
            (state.image.width * 16, state.image.height * 16),
            Image.Resampling.NEAREST,
        )
        preview_image.show()
