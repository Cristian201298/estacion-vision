# Estación de Visión Artificial - Celda CIM

Inspecciona la pieza de cada pallet con una cámara y un modelo de **Roboflow**, y le contesta al PLC de la estación (**Allen-Bradley MicroLogix 1400 Series B**, `192.168.1.14`) si la pieza pasa o se rechaza. Incluye una **HMI web (Flask)** y un registro de cada inspección (**JSONL + CSV**).

## Arquitectura del Sistema

* **`main.py`**: Arma las piezas y corre el ciclo: lee `config.yaml`, abre cámara, HMI y PLC, y llama a `Station.poll()` cada `poll_interval_sec`.
* **`station.py`**: El ciclo de la estación. Espera `ARRANCAR`, toma las lecturas, revisa entre una y otra que la orden siga puesta y entrega el veredicto al PLC.
* **`voting.py`**: Votación por mayoría sobre las lecturas y regla de corte anticipado.
* **`verdict.py`**: Convierte la votación en "pieza bien" o en una falla con su código para `N40:6`.
* **`plc_client.py`**: Comunicación EtherNet/IP con el MicroLogix 1400 (`pycomm3`). Lee el bloque de la estación, escribe `TERMINADO` o `FALLA` y mantiene el latido en un hilo propio.
* **`detector.py`**: Captura de cámara OpenCV (prioridad `CAP_DSHOW` en Windows con `CAP_PROP_BUFFERSIZE = 1`) e inferencia vía **Roboflow Workflows** (`inference_sdk`). Redimensiona la imagen a máx. 640 px para reducir latencia y normaliza etiquetas (`ñ -> n`).
* **`hmi_server.py`**: Servidor web Flask (`http://localhost:8080`) con stream MJPEG, pestañas internas (**Operación** e **Historial**), tema Claro/Oscuro y auditoría persistente.
* **`excel_logger.py`**: Registro histórico de inspecciones en CSV y JSONL.
* **`simular_hmi.py`**: Simulador local para validar transiciones de color de la HMI y registro de auditoría sin PLC ni cámara física.
* **`tests/`**: Pruebas con `pytest`. No necesitan PLC, cámara ni internet.

## Comunicación con PLC (MicroLogix 1400)

La estación usa la **plantilla de estación del CIM**. El LAD 3 del PLC (COMUNICACION) atiende a la estación de control y es el único que escribe `N40:5`. Python hace el papel de la rutina: espera `ARRANCAR` y contesta con `TERMINADO` o `FALLA`.

| Dirección | Quién la escribe | Significado |
| :--- | :--- | :--- |
| **`N40:0`** | Control | `1` = hay orden / `0` = sin orden |
| **`N40:2`** | Control | Tipo de pieza pedido: `1` = cilindro, `2` = rectangular |
| **`N40:5`** | PLC (LAD 3) | Estado: `0` lista, `1` trabajando, **`2`** pieza bien, **`3`** pieza rechazada o falla, `4` no disponible |
| **`N40:6`** | Python y PLC (LAD 4) | Código de falla (ver tabla siguiente) |
| **`B41:0/0`** | PLC (LAD 3) | `ARRANCAR`: en `1` mientras Python debe inspeccionar |
| **`B41:0/1`** | Python | `TERMINADO`: pieza bien. LAD 3 pasa `N40:5` a `2` |
| **`B41:0/2`** | Python y PLC (LAD 4) | `FALLA`: pieza rechazada o inspección fallida. LAD 3 pasa `N40:5` a `3` |
| **`B41:0/3`** | PLC (LAD 4) | `NO_DISPONIBLE`: el latido de Python lleva 3 s sin cambiar |
| **`B3:0/3`** | Python | Latido: alterna cada 0.5 s |

Python **nunca** escribe `N40:0` a `N40:5` ni `B41:0/0`.

### Códigos de falla en `N40:6`

| Código | Quién lo pone | Significado |
| :--- | :--- | :--- |
| `0` | PLC (LAD 3) | Sin falla |
| `1` | Python | Pieza dañada |
| `2` | Python | Pallet vacío |
| `3` | Python | Pieza buena, pero de otro tipo que el pedido en `N40:2` |
| `4` | Python | Votación sin mayoría (empate) |
| `6` | PLC (LAD 4) | Control retiró la orden a media inspección |
| `101` | PLC (LAD 4) | Python no contestó en 20 s |
| `102` | Python | Error de cámara o del modelo |

### Qué debe tener el PLC

El LAD 4 del PLC vigila a Python con seis rungs: latido, límite de trabajo y orden retirada. Están en [`plc/LAD4_RUTINA.md`](plc/LAD4_RUTINA.md), con los pasos para capturarlos en RSLogix 500.

`plc/estacion_vision.RSS` todavía trae en LAD 4 el ejemplo de la plantilla, que enciende `TERMINADO` a los 5 s. Con ese ejemplo cargado, Control recibe "pieza bien" antes de que la visión decida. Hay que sustituirlo antes de usar la estación en la línea.

## Lógica de Inspección y Votación

1. **Disparo:** la inspección empieza cuando `ARRANCAR` (`B41:0/0`) está en `1` y todavía no hay respuesta.
2. **Descarte inicial:** la primera lectura se descarta, porque la pieza aún se está asentando.
3. **Muestreo:** se toman hasta `max_samples` lecturas (5). Se corta antes en cuanto una etiqueta tiene más de la mitad (3 de 5). Pasados `max_seconds` (10 s) ya no se empiezan lecturas nuevas; una lectura que ya empezó no se interrumpe.
4. **Orden retirada o cambiada:** entre lecturas, y otra vez antes de contestar, se revisa que `ARRANCAR` siga en `1` y que orden, pallet y tipo de pieza sean los mismos que al empezar. Si no, la inspección se abandona y Python no escribe nada; cuando Control retiró la orden, el PLC cierra el ciclo con el código `6`. Tampoco se contesta si pasaron `plc_work_limit_seconds` (20 s): el PLC ya cerró esa orden con el código `101`.
5. **Votación por mayoría simple:** gana la etiqueta con más lecturas. Un empate se rechaza (código `4`).
6. **Veredicto:**
   * `cilindro_ok` o `rectangulo_ok` del tipo pedido en `N40:2` -> `TERMINADO`.
   * Pieza buena de otro tipo -> `FALLA` con código `3`. Si `N40:2` no es `1` ni `2`, el tipo no se compara.
   * `cilindro_danado` o `rectangulo_danado` -> `FALLA` con código `1`.
   * `vacio` -> `FALLA` con código `2`.
7. **Entrega:** si el PLC no recibe el veredicto, Python lo guarda y reintenta sin volver a inspeccionar, mientras `ARRANCAR` siga en `1` para la misma orden y no hayan pasado los 20 s.
8. **Registro:** la inspección se guarda en la auditoría y en el CSV cuando el PLC recibe el veredicto. Si el archivo no se puede escribir (por ejemplo, el CSV abierto en Excel), se avisa en la consola y la estación sigue.

Los valores de `max_samples`, `max_seconds`, `plc_work_limit_seconds` y la tabla de tipos de pieza están en la sección `inspection` de `config.yaml`.

## Máquina de Estados de la HMI

El marco de la cámara refleja el estado de la estación:

* **`IDLE` (Gris):** Sin orden (`N40:0 == 0`).
* **`WORKING` (Amarillo):** `ARRANCAR` en `1`, tomando lecturas.
* **`DECIDED_OK` (Verde):** Veredicto "pieza bien" (`N40:5` pasa a `2`).
* **`DECIDED_DENIED` (Rojo):** Pieza rechazada o inspección fallida (`N40:5` pasa a `3`).

## Auditoría y Seguridad del Historial

* Los registros se guardan en `vision/logs/auditoria_inspecciones.jsonl`, junto al CSV de `excel_logger.py`, sin importar desde qué carpeta se lance el programa.
* La pestaña **Historial** muestra los últimos `max_history` registros y permite filtrar por rango de fechas y por etiqueta (`2` o `3`).
* Borrar registros (individual, filtrado o total) requiere la contraseña de la variable de entorno `HMI_ADMIN_PASS`. **No hay contraseña por defecto:** sin esa variable el borrado queda deshabilitado.
* Borrar un registro o los filtrados quita del archivo solo esos registros. "Borrar todo" vacía el archivo.
* Para pantallas secundarias de solo visualización, abrir la HMI con `?readonly=1` (`http://<IP>:8080/?readonly=1`).

## Ejecución

```powershell
# Activar entorno virtual
.\.venv\Scripts\Activate.ps1

# Solo la primera vez: crear config.yaml y escribir la clave de Roboflow
cd vision
Copy-Item config.example.yaml config.yaml

# (Opcional) Habilitar el borrado de auditoría
$env:HMI_ADMIN_PASS = "tu_clave_segura"

# Ejecutar estación real
python main.py

# Ejecutar simulador offline de la HMI
python simular_hmi.py
```

`config.yaml` lleva la clave de la API y no se sube al repositorio.

## Pruebas

```powershell
cd vision
pip install -r requirements-dev.txt
python -m pytest
```

Las pruebas sustituyen el PLC, la cámara y Roboflow. `tests/ladder.py` simula el PLC rung por rung (LAD 3 de la plantilla y LAD 4 de la estación), así que `tests/test_station_with_ladder.py` recorre el ciclo completo que ve Control.
