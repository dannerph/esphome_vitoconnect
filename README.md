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


### Text Enumerations with Templates (lambda)

Some Data Points have values with different meanings. e.g. value 0 = "off", value 1 = "on", value 3 = ... This example shows how to display the text on, off, ... instead of the values 0, 1, 2, .. in Home Assistnant.

The information about the meaning of the different values of a Data Point in this example was taken from vcontrold documentation for KW.
- data types and meaning of the values: [vcontrold.xml](https://github.com/openv/vcontrold/blob/master/xml/kw/vcontrold.xml)
- data points using data types: [vito.xml](https://github.com/openv/vcontrold/blob/master/xml/kw/vito.xml)

The IDs used in the example below are inspierd by the abbreviations used in the vcontrold.xlm.


``` yaml
sensor:

...

# read enumerations 
  - platform: vitoconnect
    name: "HK2: Aktuelle Betriebsart des Heizkreises (temporary)"
    address: 0x3500
    length: 1
    id: ABA_enum_raw             # the template below will refer to this ID
    internal: true               # do not provide Data Point to Home Assistant
  - platform: vitoconnect
    name: "HK2: Betriebsart (temporary)"
    address: 0x3323
    length: 1
    accuracy_decimals: 0
    id: BA_enum_raw
    internal: true
  - platform: vitoconnect
    name: "Umschaltventil Warmwasser/Heizen (temporary)"
    address: 0x0A10
    length: 1
    id: USV_enum_raw
    internal: true
...
```

``` yaml
# convert enum input to text output
text_sensor:
  - platform: template
    name: "HK2: Aktuelle Betriebsart des Heizkreises"  
    icon: mdi:fire
    lambda: |-
      # use the ID as defined in the sensor section in the switch statement
      switch ((int) id(ABA_enum_raw).state) {
        #  text to be returned instead of the value of the Data Point
        case 0: return {"Abschaltbetr. (Dauernd)"};  
        case 1: return {"Red. Betrieb (Schaltuhr)"};
        case 2: return {"Normalbetrieb (Schaltuhr)"};
        case 3: return {"Normalbetrieb (Dauernd)"};
        default: return {"Unknown"};
      }
    update_interval: 30s
  - platform: template
    name: "HK2: Betriebsart des Heizkreises"
    icon: mdi:fire
    lambda: |-
      switch ((int) id(BA_enum_raw).state) {
        case 0: return {"Abscahltbetrieb"};
        case 1: return {"Warmwasserbetrieb"};
        case 2: return {"Heizbetrieb + Warmwasserbetrieb"};
        case 3: return {"Reduzierter Betrieb"};
        case 4: return {"Normalbetrieb"};
        default: return {"Unknown"};
      }
    update_interval: 30s
  - platform: template
    name: "Umschaltventil Warmwasser/Heizen"
    icon: mdi:valve
    lambda: |-
      switch ((int) id(USV_enum_raw).state) {
        case 0: return {"undefiniert"};
        case 1: return {"Heizung"};
        case 2: return {"Mittelstellung"};
        case 3: return {"Warmwasser"};
        default: return {"unknown"};
      }
    update_interval: 30s

```
Testsed with ESP8266 and ESPHome 2026.11.2 on a VScotHO.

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