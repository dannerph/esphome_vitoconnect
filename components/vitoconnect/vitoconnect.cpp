/*
  optolink.cpp - Connect Viessmann heating devices via Optolink to ESPhome

  Copyright (C) 2023  Philipp Danner

  This program is free software: you can redistribute it and/or modify
  it under the terms of the GNU General Public License as published by
  the Free Software Foundation, either version 3 of the License, or
  (at your option) any later version.

  This program is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
  GNU General Public License for more details.

  You should have received a copy of the GNU General Public License
  along with this program.  If not, see <http://www.gnu.org/licenses/>.
*/

#include "vitoconnect.h"

namespace esphome {
namespace vitoconnect {

static const char *TAG = "vitoconnect";

void VitoConnect::setup() {

    this->check_uart_settings(4800, 2, uart::UART_CONFIG_PARITY_EVEN, 8);

    ESP_LOGD(TAG, "Starting optolink with protocol: %s", this->protocol.c_str());
    if (this->protocol.compare("P300") == 0) {
        _optolink = new OptolinkP300(this);
    } else if (this->protocol.compare("KW") == 0) {
        _optolink = new OptolinkKW(this);
    } else if (this->protocol.compare("GWG") == 0) {
        _optolink = new OptolinkGWG(this);
    } else {
      ESP_LOGW(TAG, "Unknown protocol.");
    }

    // optimize datapoint list
    _datapoints.shrink_to_fit();

    if (_optolink) {

      // add onData and onError callbacks
      _optolink->onData(&VitoConnect::_onData);
      _optolink->onError(&VitoConnect::_onError);
      
      // set initial state
      _optolink->begin();
      if (communication_paused_) {
        ESP_LOGI(TAG, "Optolink starts PAUSED (TX disabled)");
        arm_recovery_(true);
      }

    } else {
      ESP_LOGW(TAG, "Not able to initialize VitoConnect");
    }
}

void VitoConnect::register_datapoint(Datapoint *datapoint) {
    ESP_LOGD(TAG, "Adding datapoint with address %x and length %d", datapoint->getAddress(), datapoint->getLength());
    this->_datapoints.push_back(datapoint);
}

void VitoConnect::set_communication_paused(bool paused) {
    timeout_pause_pending_ = false;
    recovery_armed_ = false;
    startup_probe_allowed_ = false;
    enquiry_seen_ = false;
    if (communication_paused_ == paused) return;
    communication_paused_ = paused;
    if (_optolink) {
      if (paused) {
        // Finish bytes already handed to UART before declaring the pause active.
        this->flush();
        _optolink->cancel_pending();
      } else {
        // Discard stale replies and restart the handshake, never resume mid-frame.
        while (this->available()) this->read();
        _optolink->begin();
      }
    }
    ESP_LOGI(TAG, "Optolink communication %s", paused ? "PAUSED (TX disabled)" : "RESUMED (new handshake)");
}

void VitoConnect::arm_recovery_(bool startup) {
    recovery_armed_ = recovery_delay_ > 0 && protocol == "P300";
    startup_probe_allowed_ = startup && recovery_armed_;
    recovery_started_ = millis();
    enquiry_seen_ = false;
    if (recovery_armed_)
      ESP_LOGI(TAG, "Passive recovery: waiting for 05, then %lu ms of regular enquiries",
               static_cast<unsigned long>(recovery_delay_));
}

void VitoConnect::receive_paused_() {
    const uint32_t now = millis();
    // A gap or unexpected bytes invalidate the readiness observation.
    if (enquiry_seen_ && uint32_t(now - last_enquiry_) > 5000) {
      enquiry_seen_ = false;
      if (recovery_armed_) ESP_LOGI(TAG, "Enquiry stream interrupted; restarting recovery wait");
    }
    bool fresh_enquiry = false;
    const int count = this->available();
    for (int i = 0; i < count; ++i) {
      const int byte = this->read();
      if (!recovery_armed_) continue;
      if (byte != 0x05) {
        enquiry_seen_ = false;
        fresh_enquiry = false;
        continue;
      }
      startup_probe_allowed_ = false; // Once 05 is seen, use only passive recovery.
      if (!enquiry_seen_) {
        first_enquiry_ = now;
        enquiry_seen_ = true;
        ESP_LOGI(TAG, "First unsolicited 05; recovery safety wait started");
      }
      last_enquiry_ = now;
      fresh_enquiry = true;
    }
    if (recovery_armed_ && fresh_enquiry && enquiry_seen_ &&
        uint32_t(now - first_enquiry_) >= recovery_delay_) {
      // Resume only on a fresh enquiry, never from a timer alone.
      recovery_armed_ = false;
      enquiry_seen_ = false;
      communication_paused_ = false;
      _optolink->begin_after_enquiry();
      ESP_LOGI(TAG, "Optolink automatic recovery: safety wait complete, P300 init without reset");
    } else if (recovery_armed_ && startup_probe_allowed_ &&
               uint32_t(now - recovery_started_) >= recovery_delay_) {
      // ESP-only reboot may leave the controller in P300 with no unsolicited 05.
      startup_probe_allowed_ = false;
      recovery_armed_ = false;
      communication_paused_ = false;
      _optolink->begin_startup_probe();
      ESP_LOGI(TAG, "Optolink startup: no 05 after safety wait; single reset probe (no retries)");
    }
}

void VitoConnect::loop() {
    if (!_optolink) return;
    if (communication_paused_) {
      receive_paused_();
    } else {
      _optolink->loop();
      // The protocol invokes callbacks before popping the current request.
      // Cancel the remainder only once that callback has unwound.
      if (timeout_pause_pending_ || _optolink->startup_probe_failed()) {
        set_communication_paused(true);
        arm_recovery_();
      }
    }
}

void VitoConnect::update() {
  if (!_optolink || communication_paused_ || timeout_pause_pending_) return;
  // This will be called every "update_interval" milliseconds.
  ESP_LOGD(TAG, "Schedule sensor update");
  
  for (Datapoint* dp : this->_datapoints) {
      CbArg* arg = new CbArg(this, dp);   
      if (_optolink->read(dp->getAddress(), dp->getLength(), reinterpret_cast<void*>(arg))) {
      } else {
          delete arg;
      }
  }
}

void VitoConnect::_onData(uint8_t* data, uint8_t len, void* arg) {
  CbArg* cbArg = reinterpret_cast<CbArg*>(arg);
  cbArg->dp->decode(data, len, cbArg->dp);
  delete cbArg;
}

void VitoConnect::_onError(uint8_t error, void* arg) {
  ESP_LOGD(TAG, "Error received: %d", error);
  CbArg* cbArg = reinterpret_cast<CbArg*>(arg);
  if (error == CANCELLED) {
    delete cbArg;
    return;
  }
  if (error == TIMEOUT && cbArg->v->pause_on_timeout_)
    cbArg->v->timeout_pause_pending_ = true;
  if (cbArg->v->_onErrorCb) cbArg->v->_onErrorCb(error, cbArg->dp);
  delete cbArg;
}

}  // namespace vitoconnect
}  // namespace esphome
