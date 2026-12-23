"""Correcciones de la auditoría de diciembre de 2026.

Cada oráculo es un cálculo a mano escrito en el test, una condición de equilibrio o una tabla
normativa; ninguno se ha obtenido ejecutando steeljoints.
"""
from __future__ import annotations

import subprocess
import sys
from math import exp, hypot, pi, sqrt

import pytest

from steeljoints._common.audit_status import CalculationStatus
from steeljoints.base_plate import BasePlate
from steeljoints.codes.nsr10_f2 import NSR10BoltInput, design_bolt_nsr10
from steeljoints.end_plate import EndPlate
from steeljoints.services.rbs import RBSInput, design_rbs
from steeljoints.services.wuf import WUFInput, design_wuf
from steeljoints.splice_design import SpliceConnection
from steeljoints.wuf_w import WUFWInput, design_wuf_w


class TestRBS:
    """W610 x 125 (d=612, bf=229, tf=19.6, Zx=3.67e6 mm3), Fy=345, L=6 m, wu=30 kN/m."""

    @staticmethod
    def _rbs(c: float, mu: float | None):
        return design_rbs(RBSInput(d_mm=612, bf_mm=229, tf_mm=19.6, tw_mm=11.9, Zx_mm3=3.67e6, Fy_MPa=345,
                                   Fu_MPa=450, a_mm=140, b_mm=460, c_mm=c, L_clear_m=6, wu_kN_per_m=30,
                                   Mu_demand_kNm=mu))

    def test_demand_above_the_plastic_moment_never_passes(self):
        """1300 kN.m supera Fy.Zx = 345 x 3.67e6 = 1266 kN.m de la viga SIN recortar. Antes: OK."""
        r = self._rbs(40.0, 1300.0)
        assert r.calculation_status is CalculationStatus.CALCULADO_FALLA

    def test_demand_ratio_uses_reduced_section_strength(self):
        z = 3.67e6 - 2 * 40 * 19.6 * (612 - 19.6)
        assert self._rbs(40.0, 700.0).DCR == pytest.approx(700.0 / (0.9 * 345 * z / 1e6))

    def test_probable_face_moment_is_a_demand_on_the_full_section(self):
        """c = 23 mm (0,10 bf): Mpr = 1355.5, Vpr = 660.7, Mf = 1600 aprox. frente a Mpe = 1392.8 kN.m."""
        z = 3.67e6 - 2 * 23 * 19.6 * (612 - 19.6)
        mpr = 1.15 * 1.1 * 345 * z / 1e6
        sh = 0.140 + 0.460 / 2
        mf = mpr + (2 * mpr / (6 - 2 * sh) + 30 * 6 / 2) * sh
        mpe = 1.1 * 345 * 3.67
        assert mf > mpe
        r = self._rbs(23.0, 500.0)
        assert r.is_geometry_ok
        assert r.calculation_status is CalculationStatus.CALCULADO_FALLA
        assert r.DCR_face == pytest.approx(mf / mpe)

    def test_deeper_cut_relieves_the_column_face(self):
        assert self._rbs(55.0, None).DCR_face < self._rbs(30.0, None).DCR_face


class TestSeismodynBridge:
    @pytest.mark.parametrize("m,safe", [(800.0, True), (1000.0, False)])
    def test_bridge_uses_the_design_strength(self, m, safe):
        """0,9 Fy Z_RBS = 851 kN.m con c = 40 mm; 1000 kN.m pasaba porque Mpr = 1196 kN.m."""
        from steeljoints.integration.seismodyn_bridge import (
            BeamDynamicDemand, RBSConnectionDefinition, verify_connections_vs_demand)
        conn = RBSConnectionDefinition("B", 612, 229, 19.6, 3.67e6, 140, 460, 40, 8.0, 10.0)
        row = verify_connections_vs_demand([conn], [BeamDynamicDemand("B", m, 100)]).rows[0]
        phi_mn = 0.9 * 345 * (3.67e6 - 2 * 40 * 19.6 * (612 - 19.6)) / 1e6
        assert row.utilization_ratio == pytest.approx(m / phi_mn)
        assert row.is_safe is safe


class TestWUFW:
    """Cpr = 1,4 (AISC 358-16 §8.7, fuente secundaria; sin contrastar con 358-22)."""

    BEAM = dict(beam_d_mm=612, beam_bf_mm=229, beam_tf_mm=19.6, beam_tw_mm=11.9, beam_Zx_mm3=3.67e6, beam_length_m=8)
    COL = dict(col_d_mm=400, col_bf_mm=400, col_tf_mm=40, col_tw_mm=40, col_Zx_mm3=9e6, col_Fy_MPa=345,
               Pu_col_kN=1000, Py_col_kN=13000)

    def test_service_probable_moment(self):
        assert design_wuf(WUFInput(**self.BEAM)).M_pr_kNm == pytest.approx(1.4 * 1.1 * 345 * 3.67)

    def test_simplified_probable_moment(self):
        assert design_wuf_w(WUFWInput(beam_Zx_mm3=2e6)).Mpr_kNm == pytest.approx(1.4 * 1.1 * 345 * 2.0)

    def test_demand_above_the_plastic_moment_never_passes(self):
        """1500 kN.m > Fy.Zx = 1266 kN.m, con un pilar sobrado en todo lo demas. Antes: OK."""
        r = design_wuf(WUFInput(**self.BEAM, **self.COL, Mu_demand_kNm=1500))
        assert r.scwb_ratio > 1 and r.pz_DCR < 1
        assert r.calculation_status is CalculationStatus.CALCULADO_FALLA
        assert r.DCR == pytest.approx(1500 / (0.9 * 345 * 3.67))


class TestSplice:
    def test_four_bolts_by_hand(self):
        """2x2, paso 75, gramil 100, V=400 kN, e=1,5 x 75=112,5 mm:
        Ip = 4(50²+37,5²) = 15625 mm²; Fx = 45000·37,5/15625 = 108; Fy = 100 + 45000·50/15625 = 244."""
        r = SpliceConnection(0, 400, 0).evaluate_bolt_group(4, 75, 100, 300)
        assert r["critical_bolt_force_kN"] == pytest.approx(hypot(108.0, 244.0), abs=0.01)

    @pytest.mark.parametrize("n", [2, 6, 8, 10, 12])
    def test_every_bolt_counted_once(self, n):
        rows = n // 2
        pts = [(x, (i - (rows - 1) / 2) * 75.0) for i in range(rows) for x in (-50.0, 50.0)]
        ip = sum(x * x + y * y for x, y in pts)
        m = 400 * 112.5
        expected = max(hypot(-m * y / ip, 400 / n + m * x / ip) for x, y in pts)
        r = SpliceConnection(0, 400, 0).evaluate_bolt_group(n, 75, 100, 300)
        assert r["critical_bolt_force_kN"] == pytest.approx(expected, abs=0.01)

    def test_odd_bolt_count_is_rejected(self):
        with pytest.raises(ValueError):
            SpliceConnection(0, 400, 0).evaluate_bolt_group(5, 75, 100, 300)


class TestBasePlate:
    def test_lambda_n_prime_at_full_bearing(self):
        """Pilar cuadrado con la placa al limite de aplastamiento: X = 1, lambda = 1, l = n' = 300/4 = 75 mm."""
        fp = 0.65 * 0.85 * 25
        r = BasePlate(Pu=fp * 320 * 320 / 1000, column_d=300, column_bf=300, plate_B=320, plate_N=320,
                      plate_Fy=250, fc_concrete=25).required_thickness()
        assert r["lambda_n_prime_mm"] == pytest.approx(75.0, abs=0.01)
        assert r["tp_required_mm"] == pytest.approx(75 * sqrt(2 * fp / (0.9 * 250)), abs=0.01)

    def test_lambda_at_three_quarters_bearing(self):
        """X = 0,75 -> lambda = 2·sqrt(0,75)/(1+0,5) = 1,1547, acotado a 1."""
        fp = 0.75 * 0.65 * 0.85 * 25
        r = BasePlate(Pu=fp * 320 * 320 / 1000, column_d=300, column_bf=300, plate_B=320, plate_N=320,
                      plate_Fy=250, fc_concrete=25).required_thickness()
        assert r["lambda_n_prime_mm"] == pytest.approx(75.0, abs=0.01)

    def test_lambda_at_low_bearing(self):
        """X = 0,19 -> lambda = 2·sqrt(0,19)/(1+0,9)."""
        fp = 0.19 * 0.65 * 0.85 * 25
        r = BasePlate(Pu=fp * 320 * 320 / 1000, column_d=300, column_bf=300, plate_B=320, plate_N=320,
                      plate_Fy=250, fc_concrete=25).required_thickness()
        assert r["lambda_n_prime_mm"] == pytest.approx(75 * 2 * sqrt(0.19) / 1.9, abs=0.01)


class TestEndPlate:
    def test_web_weld_in_vertical_shear_is_longitudinal(self):
        """Cordon vertical y cortante vertical: theta = 0, sin el 1,5 de los cordones transversales."""
        ep = EndPlate(Mu=100, Vu=900, beam_depth=500, beam_tf=16, beam_bf=200)
        by_hand = 2 * 0.75 * 0.6 * 482.6 * 5 / sqrt(2) * (500 - 32) / 1000
        assert ep.weld_check(weld_size=5)["phi_Rn_web_kN"] == pytest.approx(by_hand, abs=0.05)

    def test_seismic_without_zx_is_not_silently_static(self):
        with pytest.raises(ValueError, match="Zx"):
            EndPlate(Mu=100, Vu=100, beam_depth=500, beam_tf=16, beam_bf=200, seismic=True)


class TestBoltGroupICR:
    @pytest.mark.parametrize("ex", [100.0, 150.0, 300.0, -150.0])
    def test_unsymmetric_group_is_in_equilibrium(self, ex):
        """L asimetrica con carga vertical: las fuerzas de los pernos alrededor del centro publicado
        no pueden tener resultante horizontal y su resultante vertical es Pn."""
        pytest.importorskip("scipy")
        from steeljoints.bolt_group import BoltGroupICR
        pts = [(0, 0), (0, 75), (0, 150), (0, 225), (75, 0), (150, 0)]
        r = BoltGroupICR(pts, 1.0, ex).solve()
        rel = [(x - r["IC_x_mm"], y - r["IC_y_mm"]) for x, y in pts]
        rmax = max(hypot(*p) for p in rel)
        f = [(1 - exp(-10 * 0.34 * hypot(*p) / rmax)) ** 0.55 for p in rel]
        fx = sum(-fi * y / hypot(x, y) for fi, (x, y) in zip(f, rel))
        fy = sum(fi * x / hypot(x, y) for fi, (x, y) in zip(f, rel))
        assert abs(fx) < 0.005 * abs(fy)
        assert r["C_coefficient"] == pytest.approx(abs(fy), rel=0.005)


class TestNSR10BoltTable:
    """NSR-10, Tabla F.2.10.3-2 (texto oficial): Fnv en MPa."""

    @pytest.mark.parametrize("grade,cond,fnv", [("A307", "N", 188), ("A307", "X", 188), ("A325", "N", 372),
                                                ("A325", "X", 457), ("A490", "N", 457), ("A490", "X", 579)])
    def test_shear(self, grade, cond, fnv):
        r = design_bolt_nsr10(NSR10BoltInput(grade, 20.0, cond))
        assert r.Rn_shear_kN == pytest.approx(fnv * pi * 20 ** 2 / 4 / 1000)


def test_rbs_memo_computes_without_handcalcs():
    """`memos` es un extra: sin el (o con handcalcs 2.x, que quito handcalcs.decorator) el calculo sale igual."""
    code = ("import sys; sys.modules['handcalcs'] = None; sys.modules['handcalcs.decorator'] = None\n"
            "from steeljoints.memos.rbs_aisc358 import rbs_aisc358_memo as m\n"
            "_, r = m(612., 229., 19.6, 3.67e6, 140., 460., 40., 6.0, 30.0)\n"
            "print(r.M_pr_kNm)")
    out = subprocess.run([sys.executable, "-c", code], capture_output=True, text=True, timeout=60)
    assert out.returncode == 0, out.stderr[-500:]
    z = 3.67e6 - 2 * 40 * 19.6 * (612 - 19.6)
    assert float(out.stdout) == pytest.approx(1.15 * 1.1 * 345 * z / 1e6)


class TestClipAngleBlockShear:
    """2L 100 x 100 x 9,5 A36 (Fy 248, Fu 400), 3 pernos de 19,05 (dh = 21,05), Leh = 38 al borde libre."""

    def test_by_hand(self):
        """Agv = 188·9,5; Anv = (188 − 2,5·21,05)·9,5; Ant = (38 − 10,525)·9,5."""
        from steeljoints.clip_angle import ClipAngle
        agv, anv, ant = 188 * 9.5, (188 - 2.5 * 21.05) * 9.5, (38 - 21.05 / 2) * 9.5
        rn = min(0.6 * 400 * anv, 0.6 * 248 * agv) + 400 * ant
        assert ClipAngle(Vu=250.0).angle_block_shear()["phi_Rn_kN"] == pytest.approx(2 * 0.75 * rn / 1e3, abs=0.01)

    def test_a_longer_leg_does_not_add_tension_area(self):
        """Con el mismo Leh, alargar el ala solo aleja el talon: el bloque no cambia."""
        from steeljoints.clip_angle import ClipAngle
        short, long = (ClipAngle(Vu=250.0, angle_leg=leg).angle_block_shear()["phi_Rn_kN"] for leg in (90.0, 150.0))
        assert short == long

    def test_drawing_places_the_bolts_at_the_checked_edge_distance(self, tmp_path):
        ezdxf = pytest.importorskip("ezdxf")
        from steeljoints import dxf_detail
        from steeljoints.clip_angle import ClipAngle
        path = dxf_detail.clip_angle_dxf(ClipAngle(Vu=250.0), str(tmp_path / "a.dxf"))
        xs = {round(c.dxf.center.x, 3) for c in ezdxf.readfile(path).modelspace().query("CIRCLE")}
        assert xs == {62.0}


class TestPanelZoneDoubler:
    KW = dict(Vu_col_kN=0.0, Pr_kN=0.0, Py_kN=13000.0, db_mm=600.0, bf_b_mm=228.0, tf_b_mm=20.0,
              dc_mm=400.0, tw_c_mm=13.0, bcf_mm=400.0, tcf_mm=24.0)

    def _pz(self, left, right=0.0, **kw):
        from steeljoints.panel_zone import PanelZone
        return PanelZone(Mu_left_kNm=left, Mu_right_kNm=right, **{**self.KW, **kw})

    def test_insufficient_maximum_is_not_a_solution(self):
        """V = 5800/0,58 = 10000 kN; con 50 mm, 0,9·0,6·345·400·63 = 4695 kN. Antes: «50 mm»."""
        r = self._pz(5800.0).required_doubler()
        assert r["is_sufficient"] is False
        assert r["t_doubler_mm"] is None and r["t_doubler_governing_mm"] is None
        assert r["phi_Rn_with_doubler_kN"] == pytest.approx(0.9 * 0.6 * 345 * 400 * 63 / 1e3)

    def test_sufficient_plate_by_hand(self):
        """V = 1160/0,58 = 2000 kN -> tw total = 2000e3/(0,9·0,6·345·400) = 26,84; refuerzo 13,84 mm."""
        r = self._pz(1160.0).required_doubler()
        assert r["is_sufficient"] is True
        assert r["t_doubler_mm"] == pytest.approx(2000e3 / (0.9 * 0.6 * 345 * 400) - 13, abs=0.11)

    def test_reversed_moments_are_the_same_demand(self):
        """Invertir el sentido del sismo no quita el cortante del panel. Antes: utilizacion negativa, OK."""
        pos, neg = self._pz(1160.0).design(), self._pz(-1160.0).design()
        assert neg["utilization"] == pytest.approx(pos["utilization"])
        assert neg["is_ok"] is False

    def test_impossible_lever_arm_is_rejected(self):
        """db <= tf daba demanda 0 y «cumple»."""
        with pytest.raises(ValueError):
            self._pz(1160.0, tf_b_mm=600.0).design()


class TestSpliceServiceEccentricity:
    def test_service_uses_the_given_eccentricity(self):
        """2x2, paso 75, gramil 100, V=400, e=200: Fx = 80000·37,5/15625 = 192; Fy = 100 + 80000·50/15625 = 356."""
        from steeljoints.services.splice import SpliceInput, design_splice
        r = design_splice(SpliceInput(Mu_kNm=0.0, Vu_kN=400.0, n_bolts_web=4, eccentricity_mm=200.0,
                                      bolt_capacity_kN=500.0))
        assert r.bolt_demand_max_kN == pytest.approx(hypot(192.0, 356.0), abs=0.01)

    def test_assumed_eccentricity_is_declared(self):
        from steeljoints.services.splice import SpliceInput, design_splice
        r = design_splice(SpliceInput(Mu_kNm=0.0, Vu_kN=400.0, n_bolts_web=4))
        assert any("supuesta" in n for n in r.notes)

    def test_http_checks_the_web_bolts(self):
        """La API aceptaba Vu y no comprobaba nada con el."""
        pytest.importorskip("fastapi")
        pytest.importorskip("httpx")
        from fastapi.testclient import TestClient
        from steeljoints.api.app import app
        body = dict(Mu_kNm=0.0, Vu_kN=400.0, n_bolts_web=4, eccentricity_mm=200.0, bolt_capacity_kN=200.0)
        d = TestClient(app).post("/api/connections/splice", json=body).json()
        assert d["bolt_demand_max_kN"] == pytest.approx(hypot(192.0, 356.0), abs=0.01)
        assert d["DCR"] == pytest.approx(hypot(192.0, 356.0) / 200, abs=0.01)
