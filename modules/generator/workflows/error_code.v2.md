# Generator alarm / fault code workflow, version 2

Use when an alarm, shutdown, warning or fault code is shown on the generator controller (DSE,
ComAp, SmartGen, Woodward, ...) or on the engine ECM (for example SPN / FMI codes).

## 01. Confirm the code and the machine
- Exact code or alarm text as shown, warning or shutdown, active or historic, which device shows it
  (generator controller or engine ECM), controller and engine make and model.
- When it happens: at start, at no load, on load, after warming up; since when; what changed.
- Check earlier cases of this generator and project.

## 02. Look up the code
- The manual's entry for this code on this controller or ECM; the code means what the controller
  saw, not which part failed.
- No manual for this device: other generator manuals and the knowledge as ideas only; ask for a
  photo of the alarm page or the manual section when the meaning is unknown.

## 03. Problem tree, ranked
- Start from the saved tree for this fault, if any.
- Real condition (the engine really is hot / low on oil) versus the measuring chain (sensor,
  wiring, connector, ground, supply, controller input, settings).

## 04. Investigate and test
- First prove whether the condition is real with an independent check (mechanical gauge,
  thermometer, meter, dipstick, sight).
- Then test the measuring chain step by step; basic tests before expert tests.

## 05. Root cause, repair, verify
- Root cause from test results only; then the whole solution on one card.
- Verify: the alarm cleared and does not return under the same conditions; no new alarms; the
  generator runs and takes load.
- Do not reset, disable or change protection settings to make an alarm go away.

## 06. Not solved
- Recovery: revise the tree. Still unresolved: escalate with the report and the manufacturer email.
