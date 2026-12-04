# Logica de Estacion - LAD 4 (RUTINA)

LAD 2 llama en cada scan a LAD 3 (COMUNICACION) y despues a LAD 4 (RUTINA). LAD 3 es el de la plantilla de estacion del CIM y no se modifica.

En esta estacion la rutina es el programa de Python: el decide si la pieza pasa y enciende TERMINADO o FALLA. LAD 4 solo vigila a Python.

> **Estado.** `plc/estacion_vision.RSS` todavia trae en LAD 4 el ejemplo de la plantilla: un temporizador de 5 s que enciende TERMINADO. Con ese ejemplo cargado, Control recibe "pieza bien" a los 5 s sin esperar a la vision. Hay que sustituirlo por los seis rungs de abajo. Los rungs estan probados en simulacion (`vision/tests/ladder.py`), todavia no en el PLC.

## Quien escribe cada direccion

| Direccion | Simbolo | La escribe | Uso |
| :--- | :--- | :--- | :--- |
| `N40:0` a `N40:4` | CTRL_... | Control | Orden, numero de orden, tipo de pieza, pallet |
| `N40:5` | EST_ESTADO | LAD 3 | 0 lista, 1 trabajando, 2 terminado, 3 falla, 4 no disponible |
| `N40:6` | EST_COD_ERROR | Python y LAD 4 | Codigo de falla |
| `B41:0/0` | ARRANCAR | LAD 3 | En 1 mientras Python debe inspeccionar |
| `B41:0/1` | TERMINADO | Python | Pieza bien |
| `B41:0/2` | FALLA | Python y LAD 4 | Pieza rechazada o inspeccion fallida |
| `B41:0/3` | NO_DISPONIBLE | LAD 4 | Python no esta corriendo |
| `B3:0/3` | VIS_HB_PC | Python | Latido: alterna cada 0.5 s |
| `T4:0` | TMR_TRABAJO | LAD 4 | Limite de una inspeccion (20 s) |
| `T4:1` | TMR_HB_EN_1 | LAD 4 | Tiempo con el latido fijo en 1 (3 s) |
| `T4:2` | TMR_HB_EN_0 | LAD 4 | Tiempo con el latido fijo en 0 (3 s) |

## Rungs de LAD 4

El texto de cada rung se puede pegar en RSLogix 500: doble clic en el numero del rung y escribirlo en la linea de texto.

### Rungs 0000 a 0002: latido de Python

```
0000  XIC B3:0/3 TON T4:1 0.01 300 0
0001  XIO B3:0/3 TON T4:2 0.01 300 0
0002  BST XIC T4:1/DN NXB XIC T4:2/DN BND OTE B41:0/3
```

Python alterna `B3:0/3` cada 0.5 s. Cada temporizador mide cuanto lleva el bit sin cambiar, uno en 1 y otro en 0, y se reinicia solo cuando el bit cambia. Si cualquiera llega a 3 s (300 x 0.01 s), Python esta apagado, colgado o sin red: se enciende NO_DISPONIBLE y LAD 3 pone `N40:5` en 4. Control deja de mandar ordenes a la estacion.

Al volver el latido, NO_DISPONIBLE se apaga en ese scan y LAD 3 regresa a 0 cuando no hay orden pendiente.

### Rungs 0003 y 0004: limite de trabajo

```
0003  XIC B41:0/0 TON T4:0 1.0 20 0
0004  XIC T4:0/DN BST MOV 101 N40:6 NXB OTL B41:0/2 BND
```

El latido corre en un hilo aparte, asi que puede seguir vivo aunque la inspeccion se haya quedado esperando a la camara o a internet. Si ARRANCAR lleva 20 s encendido sin respuesta, el PLC enciende FALLA con el codigo 101. LAD 3 pasa a 3, apaga ARRANCAR y Control suelta el pallet.

Python deja de empezar lecturas nuevas a los 10 s (`inspection.max_seconds` en `config.yaml`) y no contesta una orden que lleve mas de 20 s (`inspection.plc_work_limit_seconds`): para entonces el PLC ya la cerro con el 101, y si ARRANCAR esta encendido es por la orden siguiente. Si se cambia el preset de `T4:0`, hay que poner el mismo valor en `plc_work_limit_seconds`.

### Rung 0005: orden retirada a media inspeccion

```
0005  EQU N40:5 1 XIO B41:0/0 XIO B41:0/1 XIO B41:0/2 BST MOV 6 N40:6 NXB OTL B41:0/2 BND
```

Si Control retira la orden mientras la estacion trabaja, LAD 3 (rung 4) apaga ARRANCAR pero deja `N40:5` en 1. Sin este rung la estacion se queda en "trabajando" y no vuelve a recibir ordenes hasta reiniciar el PLC. El rung detecta esa combinacion (estado 1, sin ARRANCAR, sin respuesta) y enciende FALLA con el codigo 6. LAD 3 pasa a 3 y, como la orden ya esta en 0, regresa a 0 en el scan siguiente.

Python hace su parte: al ver que ARRANCAR se apago, abandona la inspeccion y no escribe nada.

## Codigos en N40:6

| Codigo | Lo pone | Significado |
| :--- | :--- | :--- |
| 0 | LAD 3 | Sin falla |
| 1 | Python | Pieza danada |
| 2 | Python | Pallet vacio |
| 3 | Python | Pieza buena, pero de otro tipo que el pedido en `N40:2` |
| 4 | Python | Votacion sin mayoria (empate) |
| 6 | LAD 4 | Control retiro la orden a media inspeccion |
| 101 | LAD 4 | Python no contesto en 20 s |
| 102 | Python | Error de camara o del modelo |

## Pasos en RSLogix 500

1. Abrir el proyecto fuera de linea y guardar una copia antes de cambiar nada.
2. En *Data Files*, abrir `T4` y comprobar que tiene al menos 3 elementos (`T4:0`, `T4:1`, `T4:2`). Si no, ampliarlo en *Properties*.
3. Abrir LAD 4 y borrar los tres rungs del ejemplo: el temporizador `T4:0` de 5 s, el que enciende TERMINADO con `T4:0/DN` y el de `B3:0/0`.
4. Capturar los seis rungs de arriba, en ese orden. LAD 3 no se toca.
5. *Edit > Verify Project*. Guardar.
6. Descargar al PLC y pasarlo a RUN.

## Como comprobarlo en el PLC

Con el PLC en RUN y la tabla de datos `N40` y `B41` abierta en linea:

1. **Sin Python.** A los 3 s, `B41:0/3` = 1 y `N40:5` = 4.
2. **Arrancar Python.** `B3:0/3` empieza a alternar, `B41:0/3` = 0 y `N40:5` = 0.
3. **Orden con una pieza buena del tipo pedido.** `N40:5` pasa a 1 y despues a 2. Cuando Control retira la orden vuelve a 0.
4. **Orden con una pieza danada.** `N40:5` pasa a 3 y `N40:6` = 1.
5. **Orden retirada a mano durante la inspeccion** (poner `N40:0` en 0). `N40:6` = 6 y `N40:5` vuelve a 0 sin reiniciar el PLC.
6. **Cerrar Python durante una inspeccion.** A los 3 s `N40:5` = 4.
