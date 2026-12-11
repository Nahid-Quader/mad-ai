"""Creates manuals/sample-elevator/manual.pdf: a short, FICTIONAL demo manual.

It exists only so the app can be tried before real manuals are added. Nothing in it describes
a real product. Run:  python scripts/make_sample_manual.py
"""

from pathlib import Path

from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table

OUT = Path(__file__).resolve().parent.parent / "manuals" / "sample-elevator" / "manual.pdf"

styles = getSampleStyleSheet()
H1, H2, P = styles["Heading1"], styles["Heading2"], styles["BodyText"]

DISCLAIMER = ("<b>FICTIONAL DEMO DOCUMENT.</b> This manual describes an imaginary controller "
              "used only to test the MAD AI prototype. Do not use it on real equipment.")


def page_number(canvas, doc):
    canvas.setFont("Helvetica", 8)
    canvas.drawString(40, 20, "DemoLift DL-1000 Service Manual (fictional) - Rev A")
    canvas.drawRightString(555, 20, f"Page {doc.page}")


story = [
    Paragraph("DemoLift DL-1000 Traction Elevator Controller", H1),
    Paragraph("Service and Troubleshooting Manual - Revision A", H2),
    Paragraph(DISCLAIMER, P), Spacer(1, 12),
    Paragraph("1. Scope", H2),
    Paragraph("This manual covers the DL-1000 controller for machine-room traction elevators, "
              "rated speed up to 1.75 m/s, 4 to 16 stops, with VVVF drive and automatic sliding doors.", P),
    Paragraph("2. Safety precautions", H2),
    Paragraph("2.1 Before any work, switch off the main switch (Q1) and lock it out with a personal "
              "padlock and tag. Verify zero voltage at terminals L1, L2, L3 with an approved tester.", P),
    Paragraph("2.2 Never bridge or bypass the safety circuit (terminals X1-1 to X1-12) or the door lock "
              "circuit (X3-1 to X3-4). Bridging these circuits can cause the car to move with doors open "
              "and lead to fatal accidents.", P),
    Paragraph("2.3 Before entering the car top or pit, switch the car to INSPECTION mode, operate the "
              "car-top stop switch and place barriers at the open landing door.", P),
    Paragraph("2.4 Passenger rescue must only be performed by trained persons following Section 7.", P),
    PageBreak(),
    Paragraph("3. Controller overview", H2),
    Paragraph("The main board (MB-10) shows a two-character fault code on the 7-segment display D1. "
              "The last 10 faults are stored in menu F-LOG. Supply voltages: safety circuit 110 V AC, "
              "control 24 V DC, door operator 230 V AC.", P),
    Table([["Terminal", "Function", "Normal value"],
           ["X1-1 / X1-12", "Safety circuit in / out", "110 V AC when all safety contacts closed"],
           ["X3-1 / X3-2", "Landing door locks", "110 V AC when all landing doors locked"],
           ["X3-3 / X3-4", "Car door contact", "110 V AC when car door closed"],
           ["X5-1 / X5-2", "Control supply", "24 V DC +/- 10%"],
           ["X7-1 / X7-2", "Brake coil", "190 V DC when brake lifted"]],
          style=[("GRID", (0, 0), (-1, -1), 0.5, "grey"), ("FONTSIZE", (0, 0), (-1, -1), 8)]),
    PageBreak(),
    Paragraph("4. Fault code table", H2),
    Table([["Code", "Meaning", "Typical causes"],
           ["E10", "Safety circuit open", "Pit stop switch, buffer switch, governor switch, car-top stop"],
           ["E21", "Landing door lock circuit open", "Dirty or misaligned door lock contact, damaged wiring"],
           ["E22", "Car door contact open", "Car door not fully closed, door contact worn"],
           ["E31", "Door open time-out", "Obstruction in sill, door operator belt slipping"],
           ["E45", "Drive overcurrent", "Brake not lifting, overload, motor cable fault"],
           ["E52", "Leveling error > 20 mm", "Leveling sensor dirty or misaligned, rope slip"],
           ["E60", "Control supply low", "24 V DC below 21.6 V, faulty power supply PS-2"]],
          style=[("GRID", (0, 0), (-1, -1), 0.5, "grey"), ("FONTSIZE", (0, 0), (-1, -1), 8)]),
    PageBreak(),
    Paragraph("5. Troubleshooting E21 - Landing door lock circuit open", H2),
    Paragraph("5.1 With the car stopped at a floor in INSPECTION mode, measure the voltage between "
              "X3-1 and N. It must be 110 V AC. If 0 V, check fuse F3 (2 A).", P),
    Paragraph("5.2 Measure between X3-2 and N. If 0 V while X3-1 is 110 V, one landing door lock "
              "is open. Check each landing door lock contact from the top floor downwards.", P),
    Paragraph("5.3 Clean contacts with a dry cloth. Check the lock engagement depth is at least 7 mm. "
              "Replace the contact block (part no. DLK-07) if burnt.", P),
    Paragraph("5.4 After repair, run the car through all floors in NORMAL mode and confirm no E21 in F-LOG.", P),
    Paragraph("6. Troubleshooting E52 - Leveling error", H2),
    Paragraph("6.1 Clean the leveling sensor (LS-1/LS-2) on the car top. Gap to magnet vane: 8 to 12 mm.", P),
    Paragraph("6.2 If the error persists, check rope slip marks on the traction sheave and contact a "
              "licensed engineer: rope or sheave replacement is not a field technician task.", P),
    PageBreak(),
    Paragraph("7. Passenger rescue (trained persons only)", H2),
    Paragraph("7.1 Inform passengers and keep communication. 7.2 Switch off main switch Q1 and lock out. "
              "7.3 Confirm car position using the rope markings. 7.4 Release the brake with the manual "
              "brake release lever in short steps until the car reaches the nearest floor level. "
              "7.5 Open the landing door with the emergency unlocking key only when the car is level "
              "within +/- 50 mm.", P),
]

OUT.parent.mkdir(parents=True, exist_ok=True)
SimpleDocTemplate(str(OUT), pagesize=A4, title="DemoLift DL-1000 Service Manual (fictional)").build(
    story, onFirstPage=page_number, onLaterPages=page_number)
print("wrote", OUT)
