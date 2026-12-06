Spotify Album Art

This project contains the firmware (running on an ESP32) and the desktop app to drive the device.

Serial Communication Spec:
- 230400 baud
- App -> ESP32:
    - Packet layout:
        Start    Type     Payload                    Checksum
        0xABCD   1 byte   *depends on packet type*   1 byte  
    - Packet types:
        Type   Name         Payload
        0      TEST         none, draws the test pattern
        1      IMAGE        8192 bytes: 64x64 RGB565 pixels, little-endian, row by row
        2      NO_IMAGE     none, clears the panel
        3      BRIGHTNESS   1 byte: 0-255
    - Checksum = (type + sum(payload)) & 0xFF.
- ESP32 -> App:
    - Plaintext messages:
        READY                      board finished booting, app ignores everything before this
        OK <type>                  packet handled
        ERR checksum / ERR type    packet rejected, app resends the last packet (up to 3 times)
        SWITCH ON / SWITCH OFF     panel switch changed
