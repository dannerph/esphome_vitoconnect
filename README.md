# Vitoconnect for ESPHome

Integration of Viessmann Optolink protocols [GWG], KW and P300 into [ESPHome]. This component is named after the cloud reading unit of Viessmann: Vitoconnect.

## Usage

For usage, simply add the following to your config file. Example: V200WO1.
Address, length and post processing can be retrieved from <https://github.com/openv/openv/wiki/Adressen>. Length of 2 bytes is by default interpreted as int16, 4 bytes as uint32. Both values are then converted to float.

```yaml
external_components:
  - source: github://dannerph/esphome_vitoconnect

esphome:
  name: viessmann-reader
  friendly_name: vitoconnect

esp32:
  board: esp32doit-devkit-v1

# esp8266:
  # board: nodemcuv2

uart:
  - id: uart_vitoconnect
    rx_pin: GPIO16              # ESP32 RX2
    tx_pin: GPIO17              # ESP32 TX2
    #rx_pin: GPIO03             # ESP8266 RX
    #tx_pin: GPIO01             # ESP8266 TX
    baud_rate: 4800
    data_bits: 8
    parity: EVEN
    stop_bits: 2
    # debug:
    #   direction: BOTH
    #   dummy_receiver: false
    #   after:
    #     delimiter: [0x06]
    #   sequence:
    #     - lambda: UARTDebug::log_hex(direction, bytes, ':');

vitoconnect:
  uart_id: uart_vitoconnect
  protocol: P300                # set protocol to GWG, KW or P300
  update_interval: 30s

sensor:
  - platform: vitoconnect
    name: "Außentemperatur"
    address: 0x01C1             # vitoconnect: address of the value
    length: 2                   # vitoconnect: length of the value
    unit_of_measurement: "°C"
    accuracy_decimals: 1
    filters:
      - multiply: 0.1
  - platform: vitoconnect
    name: "Betriebsstunden Verdichter"
    address: 0x0580
    length: 4
    unit_of_measurement: "h"
    accuracy_decimals: 1
    filters:
      # - multiply: 0.000277777777777778 # use multiply filter for ESP8266
      - lambda: return x / 3600.0;
  - platform: vitoconnect
    name: "Brennerleistung"
    address: 0xA38F
    length: 1
    unit_of_measurement: "%"
    accuracy_decimals: 1
    filters:
      - multiply: 0.5
binary_sensor:
  - platform: vitoconnect
    name: "Status Verdichter"
    address: 0x0400
```

Tested with OptoLink ESP32 adapter from here:
<https://github.com/openv/openv/wiki/Bauanleitung-ESP32-Adafruit-Feather-Huzzah32-and-Proto-Wing>

## Credits

Built based on [VitoWifi] by [Bert Melis] and inspired by [vitowifi_esphome] by [Philipp Hack].

## License

MIT License
Copyright (c) 2025 Philipp Danner

## Support Development

### Paypal

[![](https://www.paypalobjects.com/en_US/i/btn/btn_donateCC_LG.gif)](https://www.paypal.com/cgi-bin/webscr?cmd=_s-xclick&hosted_button_id=848P2G8EA68PJ)

[ESPHome]: https://esphome.io/
[VitoWifi]: https://github.com/bertmelis/VitoWifi
[vitowifi_esphome]: https://github.com/phha/vitowifi_esphome
[Bert Melis]: https://github.com/bertmelis
[Philipp Hack]: https://github.com/phha
[GWG]: README_GWG.md
## Optional P300 startup and timeout pause

On one Vitocal 200-S / Vitotronic 200 WO1C installation, switching controller
power on while the Optolink ESP remained running produced a display startup
loop (progress reaches 100%, then starts again). A manual trial with ESP
transmission paused allowed startup; the operating mode was also changed, so
reconnect traffic has not been isolated as the cause.

For installations requiring a quieter reconnect policy, opt in with:

```yaml
vitoconnect:
  uart_id: uart_vitoconnect
  protocol: P300
  start_paused: true
  pause_on_timeout: true
  recovery_delay: 120s
```

Both pause options default to `false`. `start_paused` suppresses transmission
at ESP setup. `pause_on_timeout` cancels outstanding requests after a detected
request timeout, before the next protocol loop can send a reset. While paused,
new reads are skipped and RX continues to be consumed for UART debug logging.
After recovery, reads resume at the next normal hub polling interval.

With `recovery_delay`, automatic P300 pauses wait for unsolicited `05` enquiries.
The delay starts at the first enquiry; a gap over five seconds or any other
received byte restarts that observation. A fresh enquiry after the delay allows
P300 initialization with `16 00 00`, without a preceding `04` reset.

If no enquiry was received during the initial delay after ESP setup, exactly
one `04` probe is allowed, to recover after an ESP-only restart with the
controller still running. No reply within five seconds returns to passive
waiting, even if no datapoints are configured. This probe is never re-armed
by a timeout. Receiving any `05` during the initial wait disables it.

Without a recovery delay, a pause requires explicit release using
`id(your_hub).set_communication_paused(false)`. An explicit
`set_communication_paused(true)` holds the pause until manual release, even
if automatic recovery was already pending. Automatic recovery is P300-only;
other protocols support manual pause/release.

This policy cannot detect controller power directly: an active transaction
continues until its timeout. Regular enquiries show serial-interface activity,
not completion of controller startup. The example's 120 seconds is an unvalidated
local starting value; a single fallback probe can still occur during an unusually
long silent startup. Hardware validation of the automatic policy is pending.

Host regression test (requires g++):
`python3 -m unittest discover -s tests -v`. It compiles the actual hub, queue and
protocol code with a simulated UART and clock, using AddressSanitizer and
UndefinedBehaviorSanitizer. Leak detection is disabled for device-lifetime hub
instances; this is not a firmware build or a hardware test.
