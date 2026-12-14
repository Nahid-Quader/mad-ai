# Generator control workflow, version 1

Use for controller and ECM/ECU problems, sensors and inputs, communication, operation and load,
synchronisation and load sharing, without a code (categories 03, 04, 05).

## 1. Know the control system
- Controller make and model (DSE, ComAp, SmartGen, Woodward, ...), engine ECM make and model, mode
  (manual, auto), single set, sets in parallel, or parallel with the mains.

## 2. Safety screening
- Auto start, live sensing circuits, breakers that close on a live bus, reverse power.

## 3. Problem tree
- Controller: power supply and ground, display, configuration and parameters, inputs (emergency
  stop, remote start), outputs (start, fuel, breaker), sensing (voltage, current via CT, frequency).
- Sensors: is the reading plausible? (an engine stopped overnight cannot be at 95 °C). Sensor,
  wiring, connector, ground, supply or reference voltage, controller input, or a real condition.
- ECM: power, ground, CAN link, fault codes, derate or shutdown commands, start permission.
- Operation and load: does not take load, stops on load, overload, low frequency on load, unstable.
- Synchronisation: voltage, frequency, phase angle, phase sequence, breaker and feedback, kW and
  kVAR sharing, reverse power, governor and AVR control, communication between sets.

## 4. Investigate and test
- Independent measurements to compare with what the controller shows. Basic checks of power,
  ground, connectors and wiring before suspecting the controller itself.
- Parameter changes, programming, calibration and firmware: only from the applicable manual, with
  the right software, by an authorised person; never invent passwords or values.

## 5. Root cause, repair, verify
- Test before repair; verify start, stop, auto mode, load acceptance, sharing and protections.

## 6. If not solved
- Recovery; specialist or manufacturer; escalate with the report.
