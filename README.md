# Control-de-movimiento-de-servomotores-por-vision-de-camara

Este proyecto mueve dos servomotores (un eje **maestro** y un eje **esclavo**) siguiendo la posición horizontal de la mano frente a la cámara del computador. Un dashboard web permite arrancar, parar, referenciar y mover los motores, y ver en tiempo real posiciones y velocidades.

Esta guía está pensada para quien quiera descargar, entender y operar el proyecto por su cuenta.



### Visión por computador (Python) → Node-RED → PLC Allen-Bradley (EtherNet/IP)

---

## Contenido

1. [¿Cómo funciona?](#1-cómo-funciona)
2. [Contenido del repositorio](#2-contenido-del-repositorio)
3. [Requisitos](#3-requisitos)
4. [Puesta en marcha rápida](#4-puesta-en-marcha-rápida)
5. [Parte 1 – PLC (Studio 5000 y ladder)](#5-parte-1--plc-studio-5000-y-ladder)
6. [Parte 2 – Node-RED](#6-parte-2--node-red)
7. [Parte 3 – Python (visión por computador)](#7-parte-3--python-visión-por-computador)
8. [Unidades y escalas](#8-unidades-y-escalas)
9. [Procedimiento de operación](#9-procedimiento-de-operación)
10. [Probar sin PLC o sin cámara](#10-probar-sin-plc-o-sin-cámara)
11. [Solución de problemas](#11-solución-de-problemas)
12. [Seguridad](#12-seguridad)
13. [Cómo modificar el proyecto](#13-cómo-modificar-el-proyecto)
14. [Glosario rápido](#14-glosario-rápido)

---

## 1. ¿Cómo funciona?

```mermaid
flowchart LR
    CAM[Cámara web] --> PY["Python<br/>MediaPipe + perfil trapezoidal"]
    PY -->|"HTTP POST /posicion (JSON, 20 Hz)"| NR[Node-RED]
    NR -->|"respuesta JSON: pos_actual_mm y T_ms"| PY
    NR <-->|"EtherNet/IP (CIP)"| PLC["PLC Allen-Bradley<br/>(Studio 5000)"]
    PLC --> DM[Drive eje Maestro]
    PLC --> DE[Drive eje Esclavo]
    NR <-->|"navegador: /ui"| DASH[Dashboard web]
```

**Ciclo de funcionamiento**

1. **Python** detecta la mano con la cámara. Si la mano está **abierta**, calcula su posición horizontal y la convierte a centímetros (borde izquierdo de la imagen = 0 cm, borde derecho = `ANCHO_MAX_CM`). Si la mano está cerrada o no se ve, conserva el último valor.
2. Con esa posición objetivo, la posición actual del eje y el tiempo `T` elegido en el dashboard, Python calcula un **perfil de velocidad trapezoidal** (velocidad máxima y aceleración).
3. Python envía todo a **Node-RED** con una petición HTTP. En la misma respuesta, Node-RED le devuelve la posición actual del eje y el valor de `T`.
4. **Node-RED** valida los datos y escribe en el PLC, por EtherNet/IP, la posición objetivo (`Posicion`), la velocidad (`VelObjetivo`) y las aceleraciones (`Accel`, `DesAccel`). También lee del PLC posiciones y velocidades reales para mostrarlas en el dashboard.
5. El **PLC** ejecuta la instrucción de movimiento (`MAM`) con esos valores **solo mientras el bit `Mover` y el bit `SetEsclavo.IP` están activos**. El estado de los bits está representado por los indicadores del dashboard, un color verde representa un `True`.

**Dashboard**
<img width="1850" height="942" alt="image" src="https://github.com/user-attachments/assets/7e00909e-1f1f-43cc-b15c-ce1e84da0562" />


```mermaid
flowchart TD
    A["Mano abierta → posición x (cm)"] --> B["objetivo_mm = cm × 10"]
    B --> C["x = |objetivo_mm − posición_actual_mm|"]
    C --> D["V = 5x / (4T)<br/>a = V / (T/5)"]
    D --> E[Node-RED]
    E --> F["Tags del PLC:<br/>Posicion, VelObjetivo, Accel, DesAccel"]
    F --> G["Ladder: MAM (si Mover = 1)"]
```

---

## 2. Contenido del repositorio

| Archivo | Descripción |
|---|---|
| `VisionCamara.py` | Script de Python: cámara, detección de mano, perfil trapezoidal y envío a Node-RED. |
| `FlowProyecto.json` | Flow de Node-RED (importable) con la comunicación y el dashboard. |
| `Prueba_Tornillos.ACD` | Proyecto de Studio 5000 con la lógica ladder y la configuración de los ejes. |
| `README.md` | Esta guía. |
| `Carpeta Archivos Tornillo` | Modelos 3D del las partes del mecanismo. |

> **Recomendación:** el `.ACD` es un archivo binario y GitHub no muestra diferencias entre versiones. Para que el repositorio sea más útil, exporta también el proyecto como **`.L5X`** (en Studio 5000: *File → Save As…* y elige el tipo `.L5X`) y súbelo junto al `.ACD`.

---

## 3. Requisitos

### Hardware
- Computador con **cámara web**.
- **PLC Allen-Bradley** que permita utilizar los servodrivers con puerto EtherNet/IP y 2 servodrivers con sus motores.

  **(En este caso se utiliaron el PAC CompactLogix 5370 (1769-L30ERM) y los drives Kinetix 350 (2097-V31PR2-LM)).**
- 2 tornillos sin fin, 2 tuercas y 2 soportes (Se proporcionan los .STEP, en este caso se imprimieron en 3D).
- 2 Rodamientos de diametro interior 1,5cm y diametro exterior 3,5cm.
- Red Ethernet que conecte el computador (donde corre Node-RED) con el PLC.

**Mecansimo**

<img width="501" height="535" alt="image" src="https://github.com/user-attachments/assets/90b80eba-99f0-4166-8c97-e0aae8b82a85" />

El tornillo sin fin tiene un paso de 20mm/revolucion, y las tuerca son capaces de desplazarse 17.5cm antes de estrellarse con el tope (esto sin que las tuercas tengan algo encima. Comprobar el nuevo rango de movimiento en caso de que se adicione una plataforma). 


### Software
| Componente | Versión / detalle |
|---|---|
| Studio 5000 Logix Designer | El proyecto fue guardado con la versión **32** (controlador con firmware 32.11). Usa la misma versión o una superior. |
| Python | 3.9 a 3.12 (según el encabezado del script). |
| Librerías de Python | `opencv-python`, `mediapipe==0.10.14`, `requests` (NumPy se instala junto con OpenCV). |
| Node-RED | Una versión reciente, con Node.js compatible. |
| Paletas de Node-RED | `node-red-dashboard` (dashboard **clásico**, no Dashboard 2.0) y `node-red-contrib-cip-ethernet-ip`. |

> La versión `0.10.14` de MediaPipe se fija a propósito: las versiones más nuevas eliminaron la API `mp.solutions` que usa el script.

---

## 4. Puesta en marcha rápida

1. **PLC:** Se recomienda crear un archivo desde 0 para evitar conflictos con los modulos de los drivers. Por lo tanto, descarga y abre `LadderTornillos`. Puedes copiar y pegar los tags de `Controller tags` y `Parameters and Local tags`, y copiar y pegar la rutina utilizada. Crea y configura nuevamente los modulos de los drivers y rectifica la configuracion de los ejes (se puede usar de guia el archivo descargado). Ajusta la configuración de comunicación a tu PLC y descárgalo (ver [Parte 1](#5-parte-1--plc-studio-5000-y-ladder)). Deja el controlador en modo **Run**.

   **En caso de que se utilicen drivers diferentes o motores diferentes, elimina los ejes y el motion group que copiaste del archivo original, y asegurate de configurar los ejes y los modulos de los drivers acorde a los equipos que poseas**

3. **Node-RED:** instala las dos paletas, importa `FlowProyecto.json`, configura la **IP del PLC** y **habilita el nodo de configuración** `PLC Allen-Bradley` (ver [Parte 2](#6-parte-2--node-red)). Pulsa *Deploy*.
4. **Python:**
   ```bash
   python -m venv venv
   # Windows:  venv\Scripts\activate      Linux/macOS:  source venv/bin/activate
   pip install opencv-python mediapipe==0.10.14 requests
   python VisionCamara.py
   ```
5. **Dashboard:** abre `http://localhost:1880/ui` y sigue el [procedimiento de operación](#9-procedimiento-de-operación).

---

## 5. Parte 1 – PLC (Studio 5000 y ladder)

### 5.1 Proyecto y hardware

- **Archivo:** `Prueba_Tornillos.ACD` (controlador `Prueba_Tornillos`, Studio 5000 v32).
- **Tarea:** una tarea continua `MainTask` con un único programa, `MainProgram`, y una rutina principal `MainRoutine` en ladder (RLL).
- **Ejes:** dos ejes de tipo `AXIS_CIP_DRIVE`: **`EjeMaestro`** y **`EjeEsclavo`**, dentro del grupo de movimiento `Ejes`. En el árbol de E/S hay dos módulos de accionamiento CIP Motion llamados `Maestro` y `Esclavo`; comprueba en *Axis Properties → General* que cada eje esté asociado al módulo que le corresponde.

Antes de descargar el proyecto a tu PLC, verifica en el *Controller Organizer*:

1. **Tipo de controlador y firmware**: deben coincidir con tu PLC físico (*Controller Properties*).
2. **Módulos `Maestro` y `Esclavo`**: la dirección IP de cada accionamiento (*Module Properties → Connection / General*) debe corresponder a tus equipos.
3. **Ejes**: en *Axis Properties* confirma las unidades de posición (el proyecto asume **milímetros**) y los parámetros de cada servomotor.
4. **Comunicación**: desde Studio 5000 (*Who Active*) selecciona la ruta al PLC y haz *Download*.

### 5.2 Tags que usa el proyecto

#### Tags que **escribe Node-RED** en el PLC

| Tag | Tipo | Descripción | Comportamiento |
|---|---|---|---|
| `ServosOn` | BOOL | Habilita los dos servos. | Pulso de 300 ms |
| `ServosOff` | BOOL | Deshabilita los dos servos. | Pulso de 300 ms |
| `ServosFR` | BOOL | Reset de fallas de los ejes. | Pulso de 300 ms |
| `ServosHome` | BOOL | Referenciado (home) de los ejes. | Pulso de 300 ms |
| `SetSlave` | BOOL | Acopla el esclavo al maestro (engranaje electrónico). | Pulso de 300 ms |
| `Mover` | BOOL | Permite que se envíen comandos de movimiento. | **Se mantiene** en 1 hasta que se oprime «Detener Movimiento» |
| `Posicion` | DINT | Posición objetivo, en **mm**. | Se actualiza continuamente con la mano |
| `VelObjetivo` | DINT | Velocidad máxima del perfil, en **mm/s**. | Se actualiza continuamente |
| `Accel` | DINT | Aceleración, en **mm/s²**. | Se actualiza continuamente |
| `DesAccel` | DINT | Desaceleración, en **mm/s²** (mismo valor que `Accel`). | Se actualiza continuamente |

#### Tags que **lee Node-RED** del PLC

| Tag | Tipo | Uso en el dashboard |
|---|---|---|
| `EjeMaestro.ActualPosition` | REAL | Slider «Posición actual motor 1». También se envía a Python como posición actual. |
| `EjeEsclavo.ActualPosition` | REAL | Slider «Posición actual motor 2». |
| `EjeMaestro.ActualVelocity` | REAL | Medidor «Velocidad motor 1». |
| `EjeEsclavo.ActualVelocity` | REAL | Medidor «Velocidad motor 2». |
| `SetEsclavo.IP` | BOOL | Indicador «Esclavo configurado» (la instrucción de engranaje está en proceso). |

#### Tags internos del PLC (no se tocan desde Node-RED)

| Tag | Tipo | Función |
|---|---|---|
| `Activo` | BOOL | Se enclava cuando los servos están habilitados. |
| `Refresh` | TIMER | Genera un pulso periódico (`Refresh.DN`) para reenviar el comando de movimiento. |
| `OnMaestro`, `OnEsclavo`, `OffMaestro`, `OffEsclavo`, `FRMaestro`, `FREsclavo`, `HMaestro`, `HEsclavo`, `SetEsclavo`, `MoveMaestro` | MOTION_INSTRUCTION | Estructuras de control de cada instrucción de movimiento. |

### 5.3 Cómo se genera el movimiento

**Si se utiliza el mismo mecanismo y los mismos equipos con los que se realizó el proyecto, puedes utilizar la misma logica ladder del archivo original, si no es el caso, revisar bien la configuración de los bloques de movimiento para que se ajusten a los equipos y mecanismo**

La instrucción `MAM` (*Motion Axis Move*) se dispara en el **flanco de subida** de las condiciones de su rung. Por eso el proyecto usa el temporizador `Refresh`:

1. Con los servos activos, `Refresh` cuenta hasta su preset.
2. Al terminar, `Refresh.DN` se pone en 1 durante **un solo scan**.
3. Si en ese scan `Mover = 1` y `SetEsclavo.IP = 1`, las condiciones del `MAM` se cumplen y se **reenvía el comando** con los valores actuales de `Posicion`, `VelObjetivo`, `Accel` y `DesAccel`.
4. La última rung hace `RES(Refresh)` y el ciclo se repite.

Es decir, mientras `Mover` esté activo, el eje se **reposiciona periódicamente** hacia la posición que marca la mano.

Parámetros del `MAM` (según el orden de operandos de la instrucción): tipo de movimiento **absoluto** (`0`), posición `Posicion`, velocidad `VelObjetivo` en unidades/s, aceleración `Accel` y desaceleración `DesAccel` en unidades/s², perfil **trapezoidal** (`0`) y el resto de parámetros en `0`.

### 5.4 Puntos importantes de la lógica actual

- **`Mover` no tiene efecto** si no se ha hecho antes **Servo On** (`Activo`) y **Set Slave** (`SetEsclavo.IP`).
- **«Detener Movimiento» solo baja `Mover`**: deja de reenviarse el `MAM`, pero la rutina **no contiene una instrucción de paro** (por ejemplo `MAS`). El movimiento ya iniciado termina de ejecutarse hacia el último destino. Para deshabilitar los ejes usa **Parada** (`ServosOff`).
- Los tags `Posicion`, `VelObjetivo`, `Accel` y `DesAccel` son **DINT** (enteros, en mm, mm/s y mm/s²), pero Python y Node-RED calculan valores con decimales. Comprueba cómo la librería convierte esos decimales al escribir (si hace falta, redondea el valor en la función de Node-RED antes de enviarlo).
- El PLC **no limita** el rango de `Posicion`. Los límites están en Python y Node-RED (ver [Seguridad](#12-seguridad)).

---

## 6. Parte 2 – Node-RED

### 6.1 Configurar la conexión con el PLC

Abre cualquier nodo `eth-ip` y edita el endpoint **PLC Allen-Bradley**:

| Campo | Valor |
|---|---|
| **Address** | IP de tu PLC. (El flow del repositorio trae la IP del equipo de pruebas: cámbiala por la tuya). |
| **Slot** | Ranura del procesador en el chasis. `0` en el flow. |
| **Cycle time** | Periodo de lectura en ms. El flow usa `50`. |
| **Variable table** | Lista de tags con su tipo (BOOL, DINT, REAL). Debe incluir todos los tags de la sección 5.2. (Excpeto los que no se tocan desde node-red, verificar que se añaden en el scope global de la lista de tags). |

> **Atención:** Revisara si el nodo de configuración `PLC Allen-Bradley` está **deshabilitado** (`"d": true`). Mientras esté así, Node-RED no se comunicará con el PLC. Para habilitarlo, abre el nodo de configuración y desmarca la opción de deshabilitado (o edita el JSON antes de importar).

Después de modificar el endpoint, pulsa **Deploy**.

### 6.2 Mapa del flow

El flow se llama **«Mano -> PLC (EtherNet/IP)»** y tiene cuatro bloques.

#### A. Entrada desde Python

`POST /posicion` (nodo `http in`) reparte cada mensaje a tres funciones y a un nodo de depuración:

| Función | Qué hace |
|---|---|
| **Validar y escalar** | Valida `cm`,  lo convierte a mm y lo escribe en el tag `Posicion`. Además arma la **respuesta HTTP** que incluye `pos_actual_mm` y `T_ms`. |
| **Datos para dashboard** | Entrega el valor al slider **Setpoint** y el estado de la mano al indicador. Si Python deja de enviar datos durante 1.5 s, el indicador pasa a rojo. |
| **Perfil trapezoidal -> PLC** | Escribe `VelMax` y `Accel`/`DesAc` (ver tabla de nodos de salida abajo). |
| **Entrada Python** (debug) | Muestra los mensajes recibidos (desactivado por defecto). |

#### B. Botones de control

Los botones **Arranque, Parada, Reset, Set Home** y **Set Slave** pasan por la función **Pulso 300 ms**, que escribe `true` en el tag correspondiente y `false` 300 ms después.

Los botones **Iniciar Movimiento** y **Detener Movimiento** pasan por **Cambiar tag Mover**: *Iniciar* deja `Mover = true` y *Detener* lo deja en `false`. El estado se refleja en el indicador «Movimiento activo / desactivado». Ese estado se guarda en la memoria de la función, así que se reinicia a «desactivado» cada vez que se vuelve a desplegar el flow, mientras el tag `Mover` del PLC conserva su último valor hasta que se pulse de nuevo un botón.

#### C. Lectura del PLC

El nodo **Lecturas PLC** (`eth-ip in`, modo *all-split*) emite un mensaje por cada variable. Dos funciones lo procesan:

- **Repartir lecturas**: manda cada valor a su slider o medidor (dividiéndolo entre 10: del PLC llega en mm y mm/s, y el dashboard muestra cm y cm/s).
- **Guardar pos actual (mm)**: guarda `EjeMaestro.ActualPosition` en el contexto del flow (`pos_actual_mm`) para devolverlo a Python.

El nodo **Esclavizado?** lee `SetEsclavo.IP` y alimenta el indicador «Esclavo configurado».

#### D. Tiempo T del perfil

El campo numérico **T (ms)** pasa por **Validar T (limite inferior)**. Esa función impone los límites, guarda `T_ms` en el contexto del flow y, si corrige el valor, lo devuelve al campo del dashboard. Un nodo `inject` fija T = 1000 ms al desplegar.

### 6.3 Valores que se pueden ajustar en las funciones

Todos están como constantes al inicio de cada función (doble clic sobre el nodo):

| Función | Constante | Valor actual | Significado |
|---|---|---|---|
| | `CM_A_MM` | 10 | Factor cm → mm. |
| | `DEADBAND_MM` | 0.1 | Cambio mínimo para volver a escribir al PLC. |
| | `REENVIO_MS` | 1000 | Reescribe el valor cada 1 s aunque no cambie. |
| Datos para dashboard | `TIMEOUT_MS` | 1500 | Tiempo sin datos de Python para poner el indicador en rojo. |
| Pulso 300 ms | `PULSO_MS` | 300 | Duración del pulso de los botones. |
| Perfil trapezoidal -> PLC | `DEADBAND_VEL`, `DEADBAND_ACC` | 0.1 | Cambio mínimo para reescribir. |
| | `REENVIO_MS` | 1000 | Latido de reescritura. |
| Validar T | `T_MIN_MS` | **100** | **Límite inferior de T (ms).** |
| | `T_MAX_MS` | 100000 | Límite superior de T (ms). |

### 6.4 Dashboard

Abre `http://localhost:1880/ui`. La pestaña **Control Servos** tiene seis grupos:

| Grupo | Contenido |
|---|---|
| **Control** | Botones Arranque, Parada, Reset, Set Home y Set Slave; indicador «Esclavo configurado». |
| **Posiciones** | Slider **Setpoint** (posición de la mano, en cm) y sliders de **Posición actual** de cada motor (cm). |
| **Velocidades** | Dos medidores circulares con la velocidad de cada motor. |
| **Mano** | Indicador **verde** si la mano está abierta y **rojo** en cualquier otro caso. |
| **Perfil trapezoidal** | Campo numérico **T (ms)**. |
| **Movimiento Servos** | Botones **Iniciar Movimiento** y **Detener Movimiento**; indicador del estado de `Mover`. |

> Los sliders son de **solo visualización**: si los arrastras no se envía nada al PLC, y vuelven al valor real en la siguiente lectura.

---

## 7. Parte 3 – Python (visión por computador)

### 7.1 Instalación y ejecución

```bash
pip install opencv-python mediapipe==0.10.14 requests
python VisionCamara.py
```

Se abren la ventana **«Posicion de la mano»** (con la imagen de la cámara en modo espejo) y, por consola, una línea por fotograma con los valores calculados.

| Tecla | Acción |
|---|---|
| `p` | Muestra u oculta la velocidad V y la aceleración a en la ventana de la cámara. |
| `g` | Abre o cierra la ventana con la **gráfica del perfil de velocidad**. |
| `q` o `ESC` | Salir. |

### 7.2 Configuración (al inicio del script)

| Constante | Valor actual | Descripción |
|---|---|---|
| `NODERED_URL` | `http://localhost:1880/posicion` | Dirección de Node-RED. Cámbiala si corre en otro equipo. |
| `FRECUENCIA_ENVIO_HZ` | 20 | Veces por segundo que se envía el dato. |
| `ANCHO_MAX_CM` | 15.4 | Posición (cm) que corresponde al **borde derecho** de la imagen. El borde izquierdo es 0 cm. Ajústala al recorrido de tu mecanismo. |
| `CM_A_MM` | 10.0 | Conversión cm → mm. |
| `T_INICIAL_MS` | 1000 | T usado mientras Node-RED no entregue uno. |
| `POS_ACTUAL_SIN_DATO_MM` | 0.0 | Posición actual asumida si no llega del PLC. |
| `MOSTRAR_PERFIL_EN_VENTANA` | `True` | Muestra V y a en la ventana de la cámara. |
| `MOSTRAR_GRAFICA_AL_INICIAR` | `False` | Abre la gráfica del perfil al arrancar. |
| `GRAFICA_MARGEN_T_MS`, `GRAFICA_MARGEN_V` | 100, 100 | Márgenes de los ejes de la gráfica. |

### 7.2 Cómo funciona el script

- **Detección de mano:** MediaPipe Hands, con una sola mano. La mano se considera **abierta** cuando los cuatro dedos largos están extendidos (la punta de cada dedo está más lejos de la muñeca que su articulación PIP).
- **Posición horizontal:** promedio en X de la muñeca y la base de los cuatro dedos (centro de la palma). La imagen se voltea como espejo, así que mover la mano a **tu derecha** aumenta el valor.
- **Mano cerrada o ausente:** se mantiene el último valor obtenido con mano abierta. Hasta la primera lectura con mano abierta no se envía nada.
- **Envío:** un hilo independiente hace el `POST` a Node-RED para no ralentizar el video. Si Node-RED no responde, o la respuesta no trae la posición actual, el script **usa 0** como posición actual; cuando Node-RED no responde, además avisa por consola (como máximo cada 3 s).

### 7.3 Perfil de velocidad trapezoidal

El movimiento se divide en tres etapas, con duración total `T`:

| Etapa | Duración |
|---|---|
| Aceleración | T/5 |
| Velocidad constante | 3T/5 |
| Desaceleración | T/5 |

Con `x = |posición objetivo − posición actual|` en mm y `T` en segundos:

```
V = 5·x / (4·T)        [mm/s]     (área del trapecio = x)
a = V / (T/5)          [mm/s²]    (misma aceleración para subir y bajar)
```

Ejemplo: `x = 90 mm` y `T = 1 s` → `V = 112.5 mm/s` y `a = 562.5 mm/s²`.

La ventana de la tecla `g` dibuja este perfil en tiempo real: eje horizontal de 0 a `T + 100 ms`; si el desplazamiento es positivo (objetivo ≥ posición actual) el eje vertical va de 0 a `V + 100 mm/s`, y si es negativo la gráfica se invierte (de −(V + 100) a 0).

**Se pueden modificar las lineas de velocidad y aceleración para cambiar el perfil de movimiento. Si se quieren tiempos de aceleración y desaceleracion diferentes, es necesario modificar más el código para que envié un valor diferente para la aceleración y desaceleración, modificar la formula de velocidad para cumplir con el nuevo perfil, y modificar el bloque de función de node red que se encarga de las asignaciones de velocidad y aceleración a los tags del PLC. También es posible cambiar las marcaciones del tiempo en las graficas del perfil de velocidad, revisar las anotaciones en el codigo para saber que linea modificar**

### 7.4 Contrato de comunicación con Node-RED

**Python → Node-RED** (`POST http://<host>:1880/posicion`, JSON):

```json
{ "cm": 9.37, "raw": 0.6084, "abierta": true, "vel_max": 112.5, "accel": 562.5 }
```

| Campo | Unidad | Descripción |
|---|---|---|
| `cm` | cm | Posición de la mano (0 a `ANCHO_MAX_CM`). |
| `raw` | – | Posición horizontal normalizada (0 a 1). |
| `abierta` | bool | `true` si la mano está abierta en este momento. |
| `vel_max` | mm/s | Velocidad del perfil. |
| `accel` | mm/s² | Aceleración y desaceleración del perfil. |

**Node-RED → Python** (respuesta, JSON):

```json
{ "ok": true, "mm": 93.7, "tag": "PosicionMano_mm", "pos_actual_mm": 42.5, "T_ms": 1000 }
```

`pos_actual_mm` es `null` si todavía no se ha leído del PLC, y `T_ms` es el valor del campo numérico del dashboard. Si `cm` no es un número, Node-RED responde con código `400`.

---

## 8. Unidades y escalas

| Dato | Python | Node-RED | PLC | Dashboard |
|---|---|---|---|---|
| Posición de la mano | cm (0–`ANCHO_MAX_CM`) | cm → mm (×10), límite 0–18 cm | `Posicion` (DINT, mm) | Setpoint (cm) |
| Posición actual del eje | mm (leída de la respuesta) | mm (`EjeMaestro.ActualPosition`) | REAL, mm | cm (÷10) |
| Velocidad máxima | mm/s | mm/s | `VelObjetivo` (DINT, mm/s) | – |
| Velocidad actual | – | mm/s | REAL, mm/s | cm/s (÷10) |
| Aceleración | mm/s² | mm/s² | `Accel` y `DesAccel` (DINT, mm/s²) | – |
| Tiempo T | ms (recibido) → s (cálculo) | ms | – | ms |

---

## 9. Procedimiento de operación

> Antes de empezar, revisa la sección de [Seguridad](#12-seguridad).

1. Verifica que el PLC esté en **Run**, Node-RED desplegado con el endpoint habilitado y `VisionCamara.py` en ejecución.
2. Abre el dashboard (`/ui`). Si hay fallas en los ejes, pulsa **Reset**.
3. Pulsa **Arranque** (`ServosOn`): los servos se habilitan.
4. Posiciona los ejes de los servomotores en la posicion que se defina como 0, teniendo en cuenta que no hay acepta valores negativos de posición.
5. Pulsa **Set Home** (`ServosHome`) para referenciar los ejes.
6. Pulsa **Set Slave** (`SetSlave`): el esclavo se acopla al maestro. El indicador **«Esclavo configurado»** debe ponerse en verde.
7. Fija el tiempo **T (ms)** en el campo del grupo «Perfil trapezoidal» (mínimo 100 ms).
8. Muestra la **mano abierta** frente a la cámara y comprueba que el indicador de mano esté en verde y que el slider **Setpoint** se mueva.
9. Pulsa **Iniciar Movimiento**: mientras `Mover` esté activo, el maestro se desplaza hacia la posición de la mano (y el esclavo lo acompaña). Si **cierras la mano**, el objetivo se queda en la última posición.
10. Pulsa **Detener Movimiento** para que dejen de enviarse nuevos comandos (ver nota de la sección 5.5).
11. Para terminar, pulsa **Parada** (`ServosOff`) y cierra el script con `q`.

---

## 10. Probar sin PLC o sin cámara

**Sin PLC:** deja deshabilitado el endpoint `PLC Allen-Bradley`. El dashboard, el indicador de mano y el slider **Setpoint** seguirán funcionando con los datos de Python, pero no habrá lecturas de posición ni velocidad, y Python usará 0 como posición actual.

**Sin cámara ni Python:** puedes simular el envío de Python con `curl`:

```bash
curl -X POST http://localhost:1880/posicion \
     -H "Content-Type: application/json" \
     -d '{"cm": 9.5, "raw": 0.6, "abierta": true, "vel_max": 100, "accel": 500}'
```

Debes recibir un JSON con `"ok": true`, y ver el slider **Setpoint** en 9.5 cm.

**Depuración en Node-RED:** activa los nodos `debug` (**Entrada Python** y **Error**) y observa la pestaña *Debug* de la barra lateral. El estado de cada función también aparece debajo del nodo (texto de color).

---

## 11. Solución de problemas

| Síntoma | Posible causa y solución |
|---|---|
| `AttributeError: module 'mediapipe' has no attribute 'solutions'` | Versión de MediaPipe distinta. Instala `mediapipe==0.10.14`. |
| «No se pudo abrir la cámara» | La cámara está en uso por otra aplicación, o no es la de índice 0. Cambia `cv2.VideoCapture(0)` por `1`, `2`… |
| Consola: «No se pudo enviar a Node-RED» | Node-RED no está en ejecución, el flow no está desplegado o `NODERED_URL` es incorrecta. |
| El indicador de mano está siempre en rojo | La mano no está abierta, Python no está enviando datos (timeout de 1.5 s) o el flow no está desplegado. |
| El dashboard no muestra posiciones ni velocidades | El endpoint `PLC Allen-Bradley` está deshabilitado, la IP o el slot son incorrectos, o no hay red entre el computador y el PLC. |
| Error de tag no encontrado | El nombre no coincide exactamente con el del PLC, no está en la *variable table* del endpoint, o el tipo declarado no es el del PLC. |
| Los botones no producen efecto | Revisa el estado del nodo `eth-ip out` correspondiente y la pestaña *Debug*. |
| «Iniciar Movimiento» no mueve el eje | Comprueba, en este orden: servos habilitados (`Activo`), **Set Slave** hecho (`SetEsclavo.IP` = 1), `Mover` = 1, fallas en los ejes (usa **Reset**), y que `Refresh` esté contando. |
| El eje sigue moviéndose después de «Detener Movimiento» | Es el comportamiento de la lógica actual: ver sección 5.5. Usa **Parada** para deshabilitar los ejes. |
| Los valores de posición, velocidad o aceleración llegan distintos a los calculados | `Posicion`, `VelObjetivo`, `Accel` y `DesAccel` son DINT: el PLC solo maneja enteros. Revisa cómo se convierten los decimales (sección 5.5). |
| Al escribir T el valor cambia solo | T está limitado por `T_MIN_MS` / `T_MAX_MS` en **Validar T**; el campo muestra el valor corregido. |
| Dashboard distinto al esperado | Se necesita `node-red-dashboard` (clásico). Dashboard 2.0 no es compatible con este flow. |

---

## 12. Seguridad

Este sistema **mueve mecanismos reales siguiendo una mano**, y un movimiento inesperado puede causar daños o lesiones.

- Mantén siempre accesible un **paro de emergencia** cableado, independiente del software.
- Antes de usar la mano como referencia, haz pruebas con `T` grande (movimientos lentos) y con la zona libre de personas y objetos.
- Los límites de recorrido de la lógica actual están **solo en software**: Python limita el valor a `0–ANCHO_MAX_CM`. El PLC **no** valida `Posicion`. Configura **límites de software y de hardware** en las propiedades de los ejes y finales de carrera físicos.
- Comprueba que `ANCHO_MAX_CM` no superen el recorrido real del mecanismo.
- «Detener Movimiento» **no frena** un movimiento en curso (sección 5.5): usa **Parada** o el paro de emergencia.
- Si se pierde la comunicación con Python, el PLC conserva los últimos valores escritos en `Posicion`, `VelObjetivo`, `Accel` y `DesAccel`; si `Mover` sigue activo, el eje seguirá yendo a esa última posición.

---

## 13. Cómo modificar el proyecto

**Cambiar el recorrido (cm).** Ajusta `ANCHO_MAX_CM` en Python, y el máximo de los sliders en node-red.

**Cambiar el límite inferior de T.** Edita `T_MIN_MS` en la función **Validar T (limite inferior)**.

**Agregar un nuevo tag del PLC al flow.**
1. Crea el tag en Studio 5000 (ámbito *Controller*).
2. Agrégalo, con su tipo, a la *variable table* del endpoint (`PLC Allen-Bradley`).
3. Para **escribirlo**, añade un nodo `eth-ip out` con ese tag. Para **leerlo**, usa `eth-ip in` (modo *single*) o añádelo al mapa de la función **Repartir lecturas**.

**Cambiar la duración del pulso de los botones.** Edita `PULSO_MS` en **Pulso 300 ms**.

**Cambiar la fórmula del perfil.** Edita `calcular_perfil()` en `VisionCamara.py`: es la única función que calcula V y a.

**Mover el sistema a otro equipo.** Cambia `NODERED_URL` en Python por la IP del equipo donde corre Node-RED, y permite el puerto `1880` en el firewall.

---
