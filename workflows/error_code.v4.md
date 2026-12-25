# 11-Stage Error Code Diagnostic Workflow, version 4

Use when a fault code (and possibly a subcode) is shown or reported.

## 01. Problem confirmation
- Identify the equipment, symptoms, fault code, subcode and operating conditions (when it happens,
  which floor, direction, load, since when, what changed).
- Check earlier cases of the same project.
- Ask only what is essential; facts needed together go on one card (at most 5).

## 02. Complete problem tree
- Start from the saved tree for this fault, if there is one.
- Build the applicable possible causes and sub-causes from both knowledge sources (this
  controller's manual entry for the code and subcode, the knowledge tables, other controllers'
  documents, earlier cases, general engineering knowledge). Mark the source of each cause.
- Save the tree before any troubleshooting (rule: problem tree first).

## 03. Priority mapping
- Rank the causes using the symptoms, equipment configuration, fault and subcode information and
  history (earlier cases, how often each cause was the real one).
- Do not delete lower-priority causes.

## 04. Interactive investigation
- Facts needed together go on one card (at most 5), a deciding question alone; request the physical checks, measurements and observations that
  best separate the causes.
- Record every answer and result.

## 05. Backward root-cause analysis
- Analyse everything from stages 01-04 with both knowledge sources, earlier verified cases and the
  actual investigation results.
- Identify the suspected or confirmed root cause.
- If the evidence is not enough, go back to stage 04. Repeat until it is enough.

## 06. Complete solution tree
- Only after a suspected or confirmed cause is documented (rule: root cause before solution).
- Corrective actions from the manual, experience, technical knowledge and parts information.

## 07. Guided solution execution
- The whole solution on one card: 1 to 6 steps in the order to do them, each with its exact value and
  place and "how to do it" where needed; the lockout as a step of its own before the steps that need
  it; then the test after the repair. The technician marks each step and presses Problem Solved, Not
  Solved or New Error.
- Record each action and its result.

## 08. Verification
- Verify that the original fault is gone, the relevant parameters are right, the safety functions
  work and the lift runs normally.

## 09. Failure recovery
- If the solution fails, go back to stage 02 and make a revised tree.
- Keep all earlier evidence and the causes already ruled out.
- Search both knowledge sources for more possible causes.
- When most of the tree is ruled out and the fix still fails: internet search as the last resort.
- Repeat investigation and solution.
- At most 3 solutions for one error. Then the full report for the manufacturer (email or message).
- A new error after a solution: start again for it, keeping all values and answers.

## 10. Case closure and knowledge update
- Record the verified cause, the successful repair and the lessons learned.
- Save: the tree as it ended (to the Tree table), the experience (to the Experience table), the case
  summary (under the project).

## 11. Manufacturer escalation and technical support
- If unresolved, prepare an English technical report and a manufacturer support email.
- Include equipment details, fault codes and subcodes, parameter values, test results, suspected
  causes and the solutions tried.
- Do not invent missing information.
- The technician approves before anything is sent.

Example email:

    Subject: Technical Support Required – Door Lock Error

    Dear Technical Support Team,

    We are facing the following elevator problem:
    Problem: Door lock error
    Error Code: 232
    Subcode: 2233
    Relevant Parameter Values:
    P12.212: 5
    L1204: 5
    Other relevant values: [As applicable]

    Please advise:
    What are the possible causes?
    What should we check?
    What is the recommended solution?

    Please provide your technical guidance.

    Best regards,
    <the technician's name and company>
