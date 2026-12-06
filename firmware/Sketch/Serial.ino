// receives packets from the desktop app, see README.txt for the protocol

#define START_BYTE_1 0xAB
#define START_BYTE_2 0xCD
#define PACKET_TIMEOUT_MS 500

#define MSG_TEST 0
#define MSG_IMAGE 1
#define MSG_NO_IMAGE 2
#define MSG_BRIGHTNESS 3

const size_t IMAGE_BYTES = PANEL_WIDTH * PANEL_HEIGHT * 2;

enum RxState { WAIT_START_1, WAIT_START_2, READ_TYPE, READ_PAYLOAD, READ_CHECKSUM };

RxState rx_state = WAIT_START_1;
uint8_t rx_type = 0;
uint8_t rx_checksum = 0;
uint8_t rx_buf[IMAGE_BYTES];
size_t rx_len = 0;
size_t rx_expected_len = 0;
unsigned long last_byte_ms = 0;

// payload size for each message type, or -1 if the type is unknown
long payload_size(uint8_t type) {
  switch (type) {
    case MSG_TEST: return 0;
    case MSG_IMAGE: return IMAGE_BYTES;
    case MSG_NO_IMAGE: return 0;
    case MSG_BRIGHTNESS: return 1;
    default: return -1;
  }
}

void read_serial() {
  while (Serial.available() > 0) {
    uint8_t b = Serial.read();

    unsigned long now = millis();
    if (rx_state != WAIT_START_1 && now - last_byte_ms > PACKET_TIMEOUT_MS) {
      rx_state = WAIT_START_1;
    }
    last_byte_ms = now;

    switch (rx_state) {
      case WAIT_START_1:
        if (b == START_BYTE_1) rx_state = WAIT_START_2;
        break;

      case WAIT_START_2:
        if (b == START_BYTE_2) rx_state = READ_TYPE;
        else if (b != START_BYTE_1) rx_state = WAIT_START_1;
        break;

      case READ_TYPE: {
        long size = payload_size(b);
        if (size < 0) {
          // a stray start byte may have come right before a real packet
          if (b == START_BYTE_1) {
            rx_state = WAIT_START_2;
          } else {
            Serial.println("ERR type");
            rx_state = WAIT_START_1;
          }
          break;
        }
        rx_type = b;
        rx_checksum = b;
        rx_len = 0;
        rx_expected_len = size;
        rx_state = size > 0 ? READ_PAYLOAD : READ_CHECKSUM;
        break;
      }

      case READ_PAYLOAD:
        rx_buf[rx_len++] = b;
        rx_checksum += b;
        if (rx_len == rx_expected_len) rx_state = READ_CHECKSUM;
        break;

      case READ_CHECKSUM:
        if (b == rx_checksum) handle_packet();
        else Serial.println("ERR checksum");
        rx_state = WAIT_START_1;
        break;
    }
  }
}

void handle_packet() {
  bool panel_on = digitalRead(RELAY_READ_PIN) == HIGH;
  switch (rx_type) {
    case MSG_TEST:
      drawTest();
      break;

    case MSG_IMAGE:
      for (size_t i = 0; i < PANEL_WIDTH * PANEL_HEIGHT; i++) {
        image[i] = rx_buf[2 * i] | (rx_buf[2 * i + 1] << 8);
      }
      has_image = true;
      if (panel_on) drawImage();
      break;

    case MSG_NO_IMAGE:
      has_image = false;
      if (panel_on) drawImage();
      break;

    case MSG_BRIGHTNESS:
      dma_display->setBrightness8(rx_buf[0]);
      break;
  }
  Serial.print("OK ");
  Serial.println(rx_type);
}
