Attribute VB_Name = "modDashboard"
Option Explicit

Public Sub ActualizarDashboard()
    Dim wsDash As Worksheet
    Dim wsBD As Worksheet
    Dim lastRow As Long
    Dim totalInsp As Long
    Dim piezasOK As Long
    Dim piezasDanadas As Long
    Dim tasaRechazo As Double

    On Error GoTo ErrHandler

    Set wsDash = ThisWorkbook.Worksheets("Dashboard")
    Set wsBD = ThisWorkbook.Worksheets("BD_Inspecciones")

    Application.ScreenUpdating = False
    Application.Calculate

    lastRow = wsBD.Cells(wsBD.Rows.Count, "A").End(xlUp).Row
    If lastRow < 2 Then
        totalInsp = 0
    Else
        totalInsp = lastRow - 1
    End If

    piezasOK = NzLong(wsDash.Range("D5").Value)
    piezasDanadas = NzLong(wsDash.Range("F5").Value)

    If (piezasOK + piezasDanadas) > 0 Then
        tasaRechazo = CDbl(piezasDanadas) / CDbl(piezasOK + piezasDanadas)
    Else
        tasaRechazo = 0#
    End If

    wsDash.Range("L4").Value = "Tasa de Rechazo"
    wsDash.Range("L4").Font.Bold = True
    wsDash.Range("L5").Value = tasaRechazo
    wsDash.Range("L5").NumberFormat = "0.0%"
    wsDash.Range("L5").Font.Bold = True

    ' Resaltado visual si la tasa de rechazo supera el 15%
    If tasaRechazo > 0.15 Then
        wsDash.Range("L5").Interior.Color = RGB(255, 199, 206)
        wsDash.Range("L5").Font.Color = RGB(156, 0, 6)
    Else
        wsDash.Range("L5").Interior.Color = RGB(198, 239, 206)
        wsDash.Range("L5").Font.Color = RGB(0, 97, 0)
    End If

    wsDash.Range("N2").Value = "Última actualización: " & Format(Now, "yyyy-mm-dd hh:nn:ss")
    wsDash.Range("N2").Font.Italic = True

    ThisWorkbook.RefreshAll

CleanExit:
    Application.ScreenUpdating = True
    Exit Sub

ErrHandler:
    Application.ScreenUpdating = True
    MsgBox "Error al actualizar el Dashboard: " & Err.Description, vbExclamation, "Visión CIM"
End Sub

Private Function NzLong(ByVal v As Variant) As Long
    If IsError(v) Or IsEmpty(v) Or Not IsNumeric(v) Then
        NzLong = 0
    Else
        NzLong = CLng(v)
    End If
End Function
