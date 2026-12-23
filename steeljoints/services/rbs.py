"""Servicio: RBS (Reduced Beam Section) AISC 358-22 cap. 5."""
from __future__ import annotations
from dataclasses import dataclass, field

from steeljoints._common.audit_status import CalculationStatus, resolve_status

from ._demanda import clasificar_momento, estado_heredado, nota_de_signo


@dataclass(frozen=True)
class RBSInput:
    d_mm: float               # peralte viga
    bf_mm: float              # ancho ala viga
    tf_mm: float              # espesor ala viga
    tw_mm: float              # espesor alma viga
    Zx_mm3: float             # modulo plastico seccion completa
    Fy_MPa: float             # limite elastico
    Fu_MPa: float             # resistencia a traccion
    a_mm: float               # distancia cara columna a inicio corte
    b_mm: float               # longitud zona reducida
    c_mm: float               # profundidad corte cada lado
    L_clear_m: float = 6.0    # luz libre entre caras de columna
    wu_kN_per_m: float = 0.0  # carga gravitacional uniforme factorada
    Ry: float = 1.1           # factor expected/nominal AISC 341 Tabla A3.1
    # Momento de demanda para el DCR. `None` = no suministrado (AC-03): antes el
    # default era 0.0, y un cero es indistinguible de "no lo se" -- el DCR salia
    # 0.0 y el estado "OK" para una demanda ausente, nula, negativa o NaN. Se
    # acepta con signo: la RBS es simetrica y se evalua |Mu| (ver `_demanda`).
    Mu_demand_kNm: float | None = None


@dataclass(frozen=True)
class RBSResult:
    Z_RBS_mm3: float          # modulo plastico reducido
    M_pr_kNm: float           # momento probable en rotula plastica
    V_pr_kN: float            # cortante probable en rotula plastica
    M_f_kNm: float            # momento probable en cara de columna (es una DEMANDA)
    DCR: float | None         # |Mu| / (0,9 Fy Z_RBS); None si no hay demanda evaluable
    status: str               # "OK" | "NG" | "UNKNOWN" (heredado; sigue al canonico)
    is_geometry_ok: bool      # cumple limites a, b, c AISC 358 s5.8
    notes: list[str] = field(default_factory=list)
    # Veredicto canonico (Proof Obligation closed-by-default). Nace NO_CALCULADO.
    calculation_status: CalculationStatus = CalculationStatus.NO_CALCULADO
    missing_inputs: list[str] = field(default_factory=list)
    phi_Mn_RBS_kNm: float = 0.0   # 0,9 Fy Z_RBS, resistencia de diseno de la seccion reducida
    Mpe_kNm: float = 0.0          # Ry Fy Zx, capacidad en cara de columna (phi_d = 1,0)
    DCR_face: float | None = None # M_f / (phi_d Mpe)


def design_rbs(inp: RBSInput) -> RBSResult:
    """Diseno RBS segun AISC 358-22 s5.8.

    Z_RBS = Z_x - 2*c*t_f*(d - t_f)       Eq. 5.8-4
    M_pr  = C_pr * R_y * F_y * Z_RBS       C_pr = 1.15
    V_pr  = 2*M_pr / L_h + wu*L_clear/2
    M_f   = M_pr + V_pr * S_h
    DCR   = |Mu| / (0,9 F_y Z_RBS)        solo con demanda finita y no nula
    DCR_face = M_f / (phi_d R_y F_y Z_x)   phi_d = 1,0

    M_f es la demanda por capacidad que la rotula manda a la cara de la columna, no
    una resistencia. Hasta la version 1.2 el DCR era |Mu| / M_f: aprobaba demandas por
    encima del momento plastico de la viga, y un M_f mayor (peor) bajaba el DCR.
    El DCR compara Mu, sea cual sea la seccion donde se haya calculado, con la seccion
    reducida: con Mu en la cara de la columna queda del lado seguro. Solo plastificacion;
    el pandeo lateral no se comprueba. DCR_face > 1 es CALCULADO_FALLA aunque falte Mu.

    Estados de la demanda (contrato AC-03, ver `_demanda.clasificar_momento`):
    MISSING y ZERO -> NO_CALCULADO con el motivo en `missing_inputs`;
    INVALID (NaN, +-inf) -> REQUIERE_REVISION y `DCR=None`;
    POSITIVE -> comparacion real. La geometria fuera de s5.8.1 deja la conexion
    fuera del alcance de la precalificacion -> REQUIERE_REVISION, nunca CUMPLE.
    """
    if inp.d_mm <= 0 or inp.bf_mm <= 0 or inp.tf_mm <= 0:
        raise ValueError("d, bf, tf deben ser positivos")
    if inp.Zx_mm3 <= 0:
        raise ValueError("Zx debe ser positivo")
    if inp.b_mm <= 0 or inp.c_mm <= 0:
        raise ValueError("b y c deben ser positivos")
    if inp.a_mm < 0:
        raise ValueError("a debe ser >= 0")
    if inp.Fy_MPa <= 0 or inp.Fu_MPa <= 0:
        raise ValueError("Fy y Fu deben ser positivos")
    if inp.L_clear_m <= 0:
        raise ValueError("L_clear debe ser positivo")

    # Modulo plastico reducido  AISC 358 Eq. 5.8-4
    Z_RBS = inp.Zx_mm3 - 2.0 * inp.c_mm * inp.tf_mm * (inp.d_mm - inp.tf_mm)
    if Z_RBS <= 0:
        # Capacidad INVALIDA, no "muy pequena": el corte se lleva la seccion. Aqui
        # habia un `DCR = 99.0` fabricado para M_f <= 0; un numero inventado no
        # es un veredicto.
        raise ValueError(
            f"Z_RBS = {Z_RBS:.0f} mm3 <= 0: el corte c={inp.c_mm} mm vacia la seccion "
            f"(Zx={inp.Zx_mm3:.0f}); la capacidad no es calculable")

    # Momento probable  C_pr = 1.15 (AISC 358 s2.4.3)
    C_pr = 1.15
    M_pr_Nmm = C_pr * inp.Ry * inp.Fy_MPa * Z_RBS  # N*mm
    M_pr_kNm = M_pr_Nmm / 1e6  # kN*m

    # Distancia centro RBS desde cara columna
    S_h_mm = inp.a_mm + inp.b_mm / 2.0
    # Distancia entre centros de rotulas plasticas
    L_h_m = inp.L_clear_m - 2.0 * S_h_mm / 1000.0

    # Cortante probable en rotula plastica
    if L_h_m > 0:
        V_pr_kN = 2.0 * M_pr_kNm / L_h_m + inp.wu_kN_per_m * inp.L_clear_m / 2.0
    else:
        V_pr_kN = 2.0 * M_pr_kNm / 0.5 + inp.wu_kN_per_m * inp.L_clear_m / 2.0

    # Momento en cara de columna
    M_f_kNm = M_pr_kNm + V_pr_kN * (S_h_mm / 1000.0)

    # Resistencias: seccion reducida (AISC 360 F2.1) y cara de columna (AISC 358, Mf <= phi_d Mpe)
    phi_Mn_RBS_kNm = 0.90 * inp.Fy_MPa * Z_RBS / 1e6
    Mpe_kNm = inp.Ry * inp.Fy_MPa * inp.Zx_mm3 / 1e6
    DCR_face = M_f_kNm / Mpe_kNm

    # Verificacion geometria AISC 358 s5.8.1
    a_min, a_max = 0.5 * inp.bf_mm, 0.75 * inp.bf_mm
    b_min, b_max = 0.65 * inp.d_mm, 0.85 * inp.d_mm
    c_min, c_max = 0.10 * inp.bf_mm, 0.25 * inp.bf_mm
    is_geometry_ok = (
        a_min <= inp.a_mm <= a_max
        and b_min <= inp.b_mm <= b_max
        and c_min <= inp.c_mm <= c_max
    )

    # ------- DCR: estado de la demanda declarado junto al calculo -------
    dem = clasificar_momento(inp.Mu_demand_kNm, nombre="Mu_demand_kNm")
    missing_inputs: list[str] = [] if dem.presente else [dem.motivo]
    capacidad_ok = phi_Mn_RBS_kNm > 0.0
    if dem.es_evaluable and capacidad_ok:
        util: float | None = dem.magnitud / phi_Mn_RBS_kNm
        DCR: float | None = util
    elif dem.estado == "INVALID":
        util, DCR = float("nan"), None      # no finito -> REQUIERE_REVISION
    else:
        util, DCR = None, None
    if not capacidad_ok:
        missing_inputs.append(f"phi Mn (RBS) = {phi_Mn_RBS_kNm:.1f} kN.m no es una capacidad positiva")

    # Proof Obligation closed-by-default. `reinforcement_present=True` esta
    # documentado: una conexion de acero no toma armadura como input, asi que no
    # puede faltar aqui. `geometry_present`/`material_present` son las
    # validaciones de arriba (todas las magnitudes se exigen positivas).
    calculation_status = resolve_status(
        util,
        missing_inputs=missing_inputs,
        demand_present=dem.presente,
        capacity_present=capacidad_ok,
        analysis_executed=True,
        geometry_present=True,
        material_present=True,
        reinforcement_present=True,
        unsupported_calc=not is_geometry_ok,
    )
    if is_geometry_ok and DCR_face > 1.0:
        # Fallo probado de la conexion, con o sin demanda externa (mismo criterio que WUF-W).
        calculation_status = CalculationStatus.CALCULADO_FALLA
    status = estado_heredado(calculation_status)

    sin_veredicto = list(missing_inputs)
    if dem.estado == "INVALID":
        sin_veredicto.append(dem.motivo)
    notes = [
        f"Z_RBS = {Z_RBS:.0f} mm3 ({Z_RBS / inp.Zx_mm3 * 100:.1f}% Z_x)",
        f"M_pr = {M_pr_kNm:.1f} kN.m (C_pr={C_pr}, Ry={inp.Ry})",
        f"V_pr = {V_pr_kN:.1f} kN",
        f"M_f (cara columna) = {M_f_kNm:.1f} kN.m vs phi_d Mpe = {Mpe_kNm:.1f} kN.m, "
        f"DCR = {DCR_face:.3f} " + ("OK" if DCR_face <= 1.0 else "NO CUMPLE: aumentar c"),
        f"phi Mn (seccion reducida, 0,9 Fy Z_RBS) = {phi_Mn_RBS_kNm:.1f} kN.m",
        "Geometria s5.8.1: " + ("OK" if is_geometry_ok else
                                "FUERA DE LIMITES (fuera del alcance de la precalificacion)"),
        *nota_de_signo(dem, nombre="Mu_demand_kNm"),
        *[f"Sin veredicto: {m}" for m in sin_veredicto],
    ]

    return RBSResult(
        Z_RBS_mm3=Z_RBS,
        M_pr_kNm=M_pr_kNm,
        V_pr_kN=V_pr_kN,
        M_f_kNm=M_f_kNm,
        DCR=DCR,
        status=status,
        is_geometry_ok=is_geometry_ok,
        notes=notes,
        calculation_status=calculation_status,
        missing_inputs=missing_inputs,
        phi_Mn_RBS_kNm=phi_Mn_RBS_kNm,
        Mpe_kNm=Mpe_kNm,
        DCR_face=DCR_face,
    )
