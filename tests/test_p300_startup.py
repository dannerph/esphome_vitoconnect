"""Exercise the real hub, queue and protocols against a deterministic UART/clock.

Run: python3 -m unittest discover -s tests -v (requires g++).
"""
from pathlib import Path
import os
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]


class P300StartupTest(unittest.TestCase):
    def test_controller_restart_and_esp_restart(self):
        with tempfile.TemporaryDirectory() as directory:
            work = Path(directory)

            def stub(name, text):
                path = work / name
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_text(text)

            stub('esphome/core/component.h', '''
#pragma once
#include <cstdint>
#include <vector>
#include <string>
#define ESP_LOGD(...) ((void)0)
#define ESP_LOGI(...) ((void)0)
#define ESP_LOGW(...) ((void)0)
namespace esphome {
class PollingComponent {
 public:
 explicit PollingComponent(uint32_t) {}
 virtual void setup() {} virtual void loop() {} virtual void update() {}
};
}
''')
            stub('esphome/components/uart/uart.h', '''
#pragma once
#include <cassert>
#include <cstdint>
#include <cstddef>
#include <deque>
#include <vector>
#include "esphome/core/component.h"
extern uint32_t test_now;
inline uint32_t millis() { return test_now; }
namespace esphome { namespace uart {
enum { UART_CONFIG_PARITY_EVEN };
class UARTDevice {
 public:
 std::deque<uint8_t> rx;
 std::vector<uint8_t> tx;
 void check_uart_settings(int, int, int, int) {}
 int available() { return rx.size(); }
 int peek() { assert(!rx.empty()); return rx.front(); }
 int read() { assert(!rx.empty()); auto b = rx.front(); rx.pop_front(); return b; }
 void flush() {}
 void write_array(const uint8_t *bytes, size_t length) {
   tx.insert(tx.end(), bytes, bytes + length);
 }
};
}}
''')
            stub('esphome/components/uart/uart_component.h', '#pragma once\n')
            stub('esphome/components/sensor/sensor.h', '#pragma once\n')
            stub('test.cpp', r'''
#include "components/vitoconnect/vitoconnect.h"
#include <cassert>
#include <initializer_list>
uint32_t test_now = 0;
using namespace esphome::vitoconnect;
struct Value : Datapoint {
 unsigned replies = 0;
 Value(uint16_t address) { setAddress(address); setLength(1); }
 void decode(uint8_t *data, uint8_t len, Datapoint *) override {
   assert(len == 1 && data[0] == 42); ++replies;
 }
};
void guarded(VitoConnect &hub, uint32_t delay = 120000) {
 hub.set_protocol("P300"); hub.set_start_paused(true);
 hub.set_pause_on_timeout(true); hub.set_recovery_delay(delay); hub.setup();
}
void receive(VitoConnect &hub, std::initializer_list<uint8_t> bytes) {
 for (auto byte : bytes) hub.rx.push_back(byte);
 hub.loop();
}
void enquiries(VitoConnect &hub) {
 receive(hub, {5});
 for (int i = 0; i < 60; ++i) { test_now += 2000; receive(hub, {5}); }
 assert(!hub.is_communication_paused());
}
void complete_read(VitoConnect &hub, Value &value) {
 hub.update(); hub.loop(); // IDLE -> SEND
 hub.loop(); // send actual read request
 receive(hub, {6});
 // One-byte P300 reply, value 42, address from the registered datapoint.
 uint8_t high = value.getAddress() >> 8, low = value.getAddress() & 255;
 uint8_t checksum = uint8_t(6 + 1 + 1 + high + low + 1 + 42);
 receive(hub, {0x41, 6, 1, 1, high, low, 1, 42, checksum});
 hub.loop(); // acknowledge reply
}
int main() {
 // Defaults: immediate reset and original retry behavior, no empty UART reads.
 VitoConnect normal; normal.set_protocol("P300"); normal.setup();
 normal.loop(); assert(normal.tx == std::vector<uint8_t>({4}));
 test_now += 1001; normal.loop(); normal.loop();
 assert(normal.tx == std::vector<uint8_t>({4, 4}));

 // Start paused: no reads queued and no transmissions, including across rollover.
 VitoConnect cold; Value first(1), second(2);
 cold.register_datapoint(&first); cold.register_datapoint(&second);
 test_now = UINT32_MAX - 90000; guarded(cold);
 cold.update(); cold.loop(); assert(cold.tx.empty());
 receive(cold, {5});
 for (int i = 0; i < 59; ++i) {
   test_now += 2000; receive(cold, {5}); cold.update();
   assert(cold.is_communication_paused() && cold.tx.empty());
 }
 test_now += 2000; cold.loop(); // Timer alone cannot release passive waiting.
 assert(cold.is_communication_paused() && cold.tx.empty());
 receive(cold, {5}); assert(!cold.is_communication_paused());
 cold.loop(); assert(cold.tx == std::vector<uint8_t>({0x16, 0, 0}));
 receive(cold, {6}); // handshake accepted
 // Two outstanding reads: timeout must cancel the remaining callback safely.
 cold.update(); cold.loop(); cold.loop();
 auto sent = cold.tx.size();
 test_now += 5001; cold.loop();
 assert(cold.is_communication_paused());
 cold.update(); cold.loop(); assert(cold.tx.size() == sent);
 assert(first.replies == 0 && second.replies == 0);
 test_now += 200000; cold.loop(); // No fallback after request timeout.
 assert(cold.is_communication_paused() && cold.tx.size() == sent);
 cold.tx.clear(); enquiries(cold); cold.loop(); receive(cold, {6});
 // Cancelled requests were not replayed; a new request can complete normally.
 cold.loop(); assert(cold.tx == std::vector<uint8_t>({0x16, 0, 0}));
 complete_read(cold, first); assert(first.replies == 1 && second.replies == 0);
 cold.set_communication_paused(true); // Cancels the second outstanding read.
 sent = cold.tx.size();
 for (int i = 0; i < 70; ++i) { test_now += 2000; receive(cold, {5}); }
 assert(cold.is_communication_paused() && cold.tx.size() == sent);
 cold.rx.push_back(6); cold.set_communication_paused(false);
 assert(cold.rx.empty()); cold.loop(); assert(cold.tx.back() == 4);

 // Gaps/other bytes restart observation; seeing 05 permanently disables fallback.
 VitoConnect interrupted; test_now = 0; guarded(interrupted);
 receive(interrupted, {5});
 test_now = 119000; receive(interrupted, {5}); // long gap resets the timer
 test_now = 120000; receive(interrupted, {6, 5}); // unexpected byte resets it again
 for (int i = 0; i < 59; ++i) { test_now += 2000; receive(interrupted, {5}); }
 assert(interrupted.is_communication_paused() && interrupted.tx.empty());
 test_now += 2000; receive(interrupted, {5});
 assert(!interrupted.is_communication_paused());
 interrupted.loop(); assert(interrupted.tx == std::vector<uint8_t>({0x16, 0, 0}));

 // ESP-only reboot: exactly one reset probe, even with no configured datapoints.
 VitoConnect silent; test_now = 0; guarded(silent);
 test_now = 119999; silent.loop(); assert(silent.tx.empty());
 test_now = 120000; silent.loop(); silent.loop();
 assert(silent.tx == std::vector<uint8_t>({4}));
 test_now += 5001; silent.loop(); assert(silent.is_communication_paused());
 for (int i = 0; i < 10; ++i) { test_now += 120000; silent.update(); silent.loop(); }
 assert(silent.tx == std::vector<uint8_t>({4}));
 // A failed probe can still recover on a subsequent sustained enquiry stream.
 enquiries(silent); silent.loop();
 assert(silent.tx == std::vector<uint8_t>({4, 0x16, 0, 0}));

 // Successful startup probe: normal P300 handshake and actual read response.
 VitoConnect warm; Value warm_value(3); warm.register_datapoint(&warm_value);
 test_now = 0; guarded(warm); test_now = 120000;
 warm.loop(); warm.loop(); receive(warm, {5}); warm.loop(); receive(warm, {6});
 assert(warm.tx == std::vector<uint8_t>({4, 0x16, 0, 0}));
 complete_read(warm, warm_value); assert(warm_value.replies == 1);

 // No automatic recovery without a configured delay, or on other protocols.
 VitoConnect manual; manual.set_protocol("P300"); manual.set_start_paused(true);
 manual.setup(); receive(manual, {5}); test_now += 1000000; receive(manual, {5});
 assert(manual.is_communication_paused() && manual.tx.empty());
 for (const auto &protocol : {"KW", "GWG"}) {
   VitoConnect other; other.set_protocol(protocol); other.set_start_paused(true);
   other.set_recovery_delay(10000); other.setup();
   for (int i = 0; i < 10; ++i) { test_now += 2000; receive(other, {5}); }
   assert(other.is_communication_paused() && other.tx.empty());
 }
 VitoConnect invalid; invalid.set_protocol("invalid");
 invalid.setup(); invalid.update(); invalid.loop();
}
''')
            component = ROOT / 'components/vitoconnect'
            sources = [component / name for name in (
                'vitoconnect.cpp', 'vitoconnect_datapoint.cpp',
                'vitoconnect_optolink.cpp', 'vitoconnect_optolinkDP.cpp',
                'vitoconnect_optolinkP300.cpp', 'vitoconnect_optolinkKW.cpp',
                'vitoconnect_optolinkGWG.cpp')]
            executable = work / 'test'
            compiled = subprocess.run([
                'g++', '-std=c++11', '-Wall', '-Wextra',
                '-fsanitize=address,undefined', '-fno-omit-frame-pointer',
                '-I', str(work), '-I', str(ROOT), str(work / 'test.cpp'),
                *map(str, sources), '-o', str(executable),
            ], capture_output=True, text=True)
            self.assertEqual(compiled.returncode, 0, compiled.stderr)
            # Hub instances have device lifetime; this test targets invalid access/UB.
            env = dict(os.environ, ASAN_OPTIONS='detect_leaks=0')
            subprocess.run([str(executable)], check=True, env=env)
