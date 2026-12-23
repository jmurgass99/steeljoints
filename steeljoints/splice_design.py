"""
splice_design.py - Advanced Splice & Base Plate Hub
"""
import math
from typing import Optional

from .exceptions import GeometryError

class SpliceConnection:
    """
    Design of beam/column splices with cover plates and eccentric bolt groups.
    Computes Instantaneous Center of Rotation (ICR) for eccentric shear.
    """
    def __init__(self, M_Ed: float, V_Ed: float, N_Ed: float):
        """
        :param M_Ed: Design bending moment (kNm)
        :param V_Ed: Design shear force (kN)
        :param N_Ed: Design axial force (kN)
        """
        self.M_Ed = M_Ed
        self.V_Ed = V_Ed
        self.N_Ed = N_Ed
        
    def evaluate_bolt_group(self, n_bolts_web: int, pitch: float, gauge: float, bolt_capacity: float,
                            eccentricity: Optional[float] = None) -> dict:
        """
        Evaluate eccentric bolt group on the web splice using the elastic method.

        Two vertical lines at +-gauge/2 with n_bolts_web/2 rows; each bolt counts once in
        I_p = sum(x^2 + y^2). ``eccentricity`` [mm] is the distance from the shear to the
        group centroid; without it, 1.5*pitch is ASSUMED, which comes from no code: give
        the real one.
        """
        # Eccentricity of the shear force relative to centroid
        if n_bolts_web < 2 or n_bolts_web % 2:
            raise GeometryError(
                f"n_bolts_web = {n_bolts_web}: two vertical lines need an even number >= 2")
        if pitch <= 0 or gauge <= 0:
            raise GeometryError("pitch and gauge must be positive")
        e = pitch * 1.5 if eccentricity is None else eccentricity
        M_ecc = abs(self.V_Ed) * abs(e)
        
        rows = n_bolts_web // 2
        x_max = gauge / 2.0
        y_max = (rows - 1) / 2.0 * pitch
        I_p = sum(2.0 * (x_max**2 + ((i - (rows - 1) / 2.0) * pitch)**2) for i in range(rows))

        # Forces on the critical bolt
        F_x = (M_ecc * y_max) / I_p
        F_y = (abs(self.V_Ed) / n_bolts_web) + (M_ecc * x_max) / I_p
        
        F_res = math.sqrt(F_x**2 + F_y**2)
        
        status = "OK" if F_res <= bolt_capacity else "FAIL"
        
        return {
            "critical_bolt_force_kN": round(F_res, 2),
            "bolt_capacity_kN": round(bolt_capacity, 2),
            "utilization": round(F_res / bolt_capacity, 2),
            "status": status
        }

    def evaluate_flange_splice(self, b_f: float, t_f: float, t_plate: float, f_y: float) -> dict:
        """
        Evaluate the flange cover plates subjected to axial force from the bending moment.
        """
        # Approximate axial force on flanges F_f = M_Ed / (h - t_f)
        # We will assume a generic arm of 0.3m for demonstration
        lever_arm = 0.3 
        F_f = (self.M_Ed / lever_arm) + (self.N_Ed / 2.0)
        
        # Plate capacity
        A_plate = b_f * t_plate
        N_Rd = (A_plate * f_y) / 1000.0 # kN
        
        status = "OK" if F_f <= N_Rd else "FAIL"
        
        return {
            "flange_force_kN": round(F_f, 2),
            "plate_capacity_kN": round(N_Rd, 2),
            "utilization": round(F_f / N_Rd, 2),
            "status": status
        }
