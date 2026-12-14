# Generator electrical workflow, version 1

Use for alternator, AVR and excitation, output voltage and frequency, harmonics, voltage
protection, breakers and distribution, ATS / AMF / changeover problems without a code
(categories 02, 06, 07).

## 1. Know the alternator and its control
- Alternator make and model, AVR make and model, excitation type (self-excited, auxiliary
  winding, PMG), phases and connection, rated voltage and frequency. Ask only what is needed.

## 2. Safety screening
- Live terminals while running, backfeed into the mains, auto start, stored energy, arc flash.
  Measurements on a running set only with insulated probes and a rated meter.

## 3. Measure before judging
- Actual output voltage on all three phases with an independent meter, frequency (engine speed),
  no load versus on load; compare with the controller's display.
- A voltage problem can come from speed (governor / engine), the AVR, its sensing wires, the
  excitation circuit (exciter, rotating diodes, field), residual magnetism, the windings or
  connections, the load (imbalance, nonlinear loads), or the controller's sensing.

## 4. Problem tree and tests
- AVR: supply, sensing voltage, adjustment (only per the maker's procedure), compatibility.
  Excitation: exciter field resistance and voltage, rotating diodes, field winding. Windings:
  insulation resistance (insulation tester, set stopped and isolated), continuity, balance.
- Harmonics: THDv and THDi need a power quality analyser; consider nonlinear loads, neutral
  current, alternator heating, AVR response.
- Breakers and ATS: closing and tripping, coils, auxiliary contacts, interlocks, sensing, timers,
  wiring; mains failure and restoration detection.
- Never adjust or replace the AVR at random; never bypass a breaker interlock or protection.

## 5. Root cause, repair, verify
- Test before repair. Verify voltage and frequency on all phases at no load and on load, no
  alarms, correct transfer and retransfer.

## 6. If not solved
- Recovery; specialist (power quality, winding tests, alternator maker); escalate with the report.
