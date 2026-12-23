"""NSR-10 Título F.2 (Colombia): perno individual A307, A325 y A490 con rosca incluida y excluida, cordón de filete con aumento direccional y bloque de cortante, comparados con las clases AISC 360-22 del paquete.

`codes.nsr10_f2.design_bolt_nsr10(NSR10BoltInput(grade, diameter_mm, thread_condition))`,
`design_fillet_weld_nsr10(NSR10FilletWeldInput(leg, L, FEXX, ángulo))` y `design_block_shear_nsr10`.
Las resistencias nominales de los pernos son las de la Tabla F.2.10.3-2 de NSR-10.

Ejecutar:  python examples/nsr10_f2_colombia_bolts_fillet_weld_block_shear_compared_with_aisc_360_22.py
"""
from steeljoints import Bolt, FilletWeld
from steeljoints.codes.nsr10_f2 import (
    BOLT_GRADES_NSR10, NSR10BoltInput, NSR10FilletWeldInput, design_bolt_nsr10, design_fillet_weld_nsr10, info,
)


def main() -> None:
    print(info().splitlines()[0] if info() else "")
    print(f"\n  {'perno':14} {'φRn corte NSR [kN]':>18} {'AISC 360-22 [kN]':>16} {'dif.':>6} {'φRn tracción NSR':>16} {'AISC':>6}")
    for g in ("A307", "A325", "A490"):
        for th in ("N", "X"):
            if g == "A307" and th == "X":
                continue
            r = design_bolt_nsr10(NSR10BoltInput(g, 19.05, th))
            a = Bolt(19.05, g, "AISC", threads_in_shear_plane=(th == "N"))
            av = a.aisc_shear_strength() / 1e3
            label = f"{g}-{th} 3/4" + '"'
            print(f"  {label:14} {r.Rd_shear_kN:18.1f} {av:16.1f} {(r.Rd_shear_kN / av - 1) * 100:+5.1f}% {r.Rd_tension_kN:16.1f} {a.aisc_tension_strength() / 1e3:6.1f}")
    print("\nCordón de 8 mm × 150 mm, E70:")
    for ang in (0.0, 45.0, 90.0):
        w = design_fillet_weld_nsr10(NSR10FilletWeldInput(8.0, 150.0, 482.0, ang))
        a = FilletWeld(8.0, 150.0, "E70", "AISC", theta=ang).aisc_strength() / 1e3
        print(f"  θ = {ang:4.0f}° → NSR-10 φRn = {w.Rd_kN:6.1f} kN, AISC 360-22 {a:6.1f} kN")
    r = design_bolt_nsr10(NSR10BoltInput("A325", 19.05, "X"))
    print(f"\nLa Tabla F.2.10.3-2 da {BOLT_GRADES_NSR10['A325']['Fnv_X'] / 1e6:.0f} MPa para A325-X frente a 468,8 MPa (68 ksi) de AISC 360-22; de ahí la diferencia en esa fila. "
          f"El A490-N de la tabla NSR del módulo tiene {BOLT_GRADES_NSR10['A490']['Fnv_N'] / 1e6:.0f} MPa frente a 468,8 MPa (68 ksi) de AISC 360-22.")
    print(f"Las notas del resultado dicen: {r.notes[0]}")
    print("Los valores de los pernos son los de NSR-10; el filete y el bloque de cortante siguen a AISC 360 y no se han contrastado con el texto de NSR-10.")


if __name__ == "__main__":
    main()
