"""SUS-A1 first-pass sizing. Momentum theory, not test data. Masses marked (est) are estimates to replace by weighing."""
from math import pi, sqrt
mass = {                       # grams
 "motors 4 x 85 (est)": 340, "props 4 x 12 (est)": 48, "4-in-1 ESC (est)": 25,
 "frame plates, tubes, clamps (est)": 230, "landing/docking frame (est)": 80, "prop guards 4 x 45 (est)": 180,
 "Pixhawk 6C Mini": 39, "GNSS + compass (est)": 35, "companion computer (est)": 45, "camera + gimbal (est)": 130,
 "rangefinder + IR sensor (est)": 30, "radio + Remote ID (est)": 40, "motor-bus switch + wiring (est)": 100,
 "battery: 6 x 70 g P45B cells": 420, "battery case, BMS, contacts (est)": 110}
m = sum(mass.values())/1000
rho, r, n, g = 1.225, 0.127, 4, 9.81
A = n*pi*r*r
E = 6*3.6*4.5                  # Wh, nominal
def hover(m, eta): return (m*g)**1.5/sqrt(2*rho*A)/eta + 15
if __name__ == "__main__":
    for k, v in mass.items(): print(f"{v:5d} g  {k}")
    print(f"take-off mass {m:.2f} kg, battery {E:.0f} Wh")
    for eta in (0.40, 0.50, 0.55):
        P = hover(m, eta); print(f"eta {eta:.2f}: hover {P:.0f} W, {P/21.6:.1f} A, {0.8*E/P*60:.0f} min on 80% of battery")
    print(f"hover thrust per motor {m*1000/4:.0f} g; 2:1 needs {m*1000/2:.0f} g per motor")
    print(f"full-thrust (2:1) power ~{(hover(m,.45)-15)*2**1.5+15:.0f} W = {((hover(m,.45)-15)*2**1.5+15)/19:.0f} A at a sagging 19 V (cells rated 45 A)")
    for dm in (0.2, 0.4): print(f"+{dm*1000:.0f} g: {0.8*E/hover(m+dm,.5)*60:.0f} min at eta 0.50")
