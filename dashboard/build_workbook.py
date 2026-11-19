from __future__ import annotations

from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

HEADERS = [
    "Timestamp",
    "Num_Orden",
    "Num_Pallet",
    "Parametro_N40_2",
    "Etiqueta",
    "Codigo_N40_4",
    "Confianza_Pct",
    "Ciclo_Seg",
    "Modo",
]


def build_base_workbook(output_path: Path) -> None:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    wb = Workbook()

    # Hoja 1: Dashboard
    ws_dash = wb.active
    ws_dash.title = "Dashboard"
    ws_dash.views.sheetView[0].showGridLines = True

    ws_dash["B2"] = "ESTACIÓN DE VISIÓN ARTIFICIAL — MONITOREO CIM"
    ws_dash["B2"].font = Font(name="Calibri", size=16, bold=True, color="FFFFFF")
    ws_dash["B2"].fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
    ws_dash["B2"].alignment = Alignment(horizontal="left", vertical="center")
    ws_dash.row_dimensions[2].height = 28

    kpi_labels = [
        ("B4", "Total Inspecciones"),
        ("D4", "Piezas OK (Cód. 1 y 3)"),
        ("F4", "Piezas Dañadas (Cód. 2 y 4)"),
        ("H4", "Pallets Vacíos (Cód. 0)"),
        ("J4", "Ciclo Promedio (s)"),
    ]
    for cell_ref, title in kpi_labels:
        ws_dash[cell_ref] = title
        ws_dash[cell_ref].font = Font(name="Calibri", size=10, bold=True, color="1F4E78")
        ws_dash[cell_ref].alignment = Alignment(horizontal="center", vertical="center")

    kpi_formulas = [
        ("B5", "=COUNTA(BD_Inspecciones!A2:A1048576)"),
        ("D5", "=COUNTIFS(BD_Inspecciones!F2:F1048576,1)+COUNTIFS(BD_Inspecciones!F2:F1048576,3)"),
        ("F5", "=COUNTIFS(BD_Inspecciones!F2:F1048576,2)+COUNTIFS(BD_Inspecciones!F2:F1048576,4)"),
        ("H5", "=COUNTIF(BD_Inspecciones!F2:F1048576,0)"),
        ("J5", "=IFERROR(AVERAGE(BD_Inspecciones!H2:H1048576),0)"),
    ]
    for cell_ref, formula in kpi_formulas:
        ws_dash[cell_ref] = formula
        ws_dash[cell_ref].font = Font(name="Calibri", size=14, bold=True, color="000000")
        ws_dash[cell_ref].alignment = Alignment(horizontal="center", vertical="center")

    ws_dash["J5"].number_format = "0.000"

    # Resumen por código (0 a 4) en B8:E13
    ws_dash["B8"] = "Código (N40:4)"
    ws_dash["C8"] = "Clasificación"
    ws_dash["D8"] = "Cantidad"
    ws_dash["E8"] = "% del Total"

    for col in ("B", "C", "D", "E"):
        ws_dash[f"{col}8"].font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        ws_dash[f"{col}8"].fill = PatternFill(start_color="2F5597", end_color="2F5597", fill_type="solid")
        ws_dash[f"{col}8"].alignment = Alignment(horizontal="center", vertical="center")

    rows_summary = [
        (0, "Pallet vacío"),
        (1, "Cilindro OK"),
        (2, "Cilindro dañado"),
        (3, "Rectángulo OK"),
        (4, "Rectángulo dañado"),
    ]
    for idx, (code_val, desc) in enumerate(rows_summary, start=9):
        ws_dash[f"B{idx}"] = code_val
        ws_dash[f"B{idx}"].alignment = Alignment(horizontal="center", vertical="center")
        ws_dash[f"C{idx}"] = desc
        ws_dash[f"D{idx}"] = f"=COUNTIF(BD_Inspecciones!$F$2:$F$1048576,B{idx})"
        ws_dash[f"D{idx}"].alignment = Alignment(horizontal="right", vertical="center")
        ws_dash[f"E{idx}"] = f"=IFERROR(D{idx}/$B$5,0)"
        ws_dash[f"E{idx}"].number_format = "0.0%"
        ws_dash[f"E{idx}"].alignment = Alignment(horizontal="right", vertical="center")

    # Hoja 2: BD_Inspecciones
    ws_bd = wb.create_sheet(title="BD_Inspecciones")
    ws_bd.append(HEADERS)
    for col_idx in range(1, len(HEADERS) + 1):
        cell = ws_bd.cell(row=1, column=col_idx)
        cell.font = Font(name="Calibri", size=10, bold=True, color="FFFFFF")
        cell.fill = PatternFill(start_color="1F4E78", end_color="1F4E78", fill_type="solid")
        cell.alignment = Alignment(horizontal="center", vertical="center")

    for col_letter in ["A", "B", "C", "D", "E", "F", "G", "H", "I", "J", "K"]:
        ws_dash.column_dimensions[col_letter].width = 18
    for col_idx, _ in enumerate(HEADERS, start=1):
        col_letter = chr(64 + col_idx)
        ws_bd.column_dimensions[col_letter].width = 18

    wb.save(output_path)
    print(f"Libro base creado en: {output_path}")


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "Dashboard_Vision_Base.xlsx"
    build_base_workbook(target)
