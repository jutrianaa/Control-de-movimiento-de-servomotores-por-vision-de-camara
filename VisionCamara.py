"""
Posición horizontal de la mano (cámara) -> perfil trapezoidal -> Node-RED -> PLC.

Instalación (Python 3.9 - 3.12):
    pip install opencv-python mediapipe==0.10.14 requests

  - Borde izquierdo de la imagen -> 0 cm | borde derecho -> 18 cm (lineal)
  - Solo se actualiza con la mano ABIERTA; si está cerrada o no hay mano,
    se conserva el último valor.
  - El valor se envía a Node-RED por HTTP POST en un hilo aparte (20 Hz),
    para que la red no ralentice el video.

Perfil de velocidad trapezoidal (se recalcula en cada fotograma):
    x = | posición objetivo (mano, mm) - posición actual del eje (mm) |
    V = 5x / (4T)        [mm/s]   (T en segundos)
    a = V / T            [mm/s^2] (ver FACTOR_ACEL)
    Aceleración: T/5  |  velocidad constante: 3T/5  |  desaceleración: T/5

  - V y a se envían a Node-RED, que los escribe en el PLC:
        V -> VelMax  |  a -> Accel y DesAc
  - La posición actual (EjeMaestro.ActualPosition, en mm) y T (en ms, desde el
    input del dashboard) llegan de Node-RED en la respuesta del mismo POST.
    Si NO llega la posición actual (sin PLC, sin Node-RED, etc.), se usa 0.

Teclas:  'p' = mostrar/ocultar V y a en la ventana de la cámara
         'g' = abrir/cerrar la ventana con la gráfica del perfil de velocidad
         'q' o ESC = salir
"""

import math
import threading
import time

import cv2
import mediapipe as mp
import numpy as np
import requests

# ---------------- Configuración ----------------
NODERED_URL = "http://localhost:1880/posicion"   # cambia la IP si Node-RED está en otro equipo
FRECUENCIA_ENVIO_HZ = 20
ANCHO_MAX_CM = 15.4             #Verificar el rango de movimiento disponible del mecanismo y cambia esta linea (se pueden verificar los valores en cm del rango de movimiento con el dashboard de node-red y los servomotores apagados) 
CM_A_MM = 10.0                  # 1 cm = 10 mm

T_INICIAL_MS = 1000.0           # T usado mientras Node-RED no entregue uno (ms)
POS_ACTUAL_SIN_DATO_MM = 0.0    # valor asumido si no llega la posición actual del PLC


# Mostrar V y a en la ventana de la cámara (también se alterna con la tecla 'p').
MOSTRAR_PERFIL_EN_VENTANA = True

# Ventana con la gráfica del perfil de velocidad (se abre/cierra con la tecla 'g').
MOSTRAR_GRAFICA_AL_INICIAR = False
GRAFICA_MARGEN_T_MS = 100       # el eje horizontal va de 0 a T + este margen (ms)
GRAFICA_MARGEN_V = 100          # el eje vertical se extiende este margen más allá de VelMax (mm/s)
NOMBRE_VENTANA_GRAFICA = "Perfil de velocidad"
# -----------------------------------------------

mp_hands = mp.solutions.hands
mp_draw = mp.solutions.drawing_utils


def calcular_perfil(x_mm, T_s):
    """
    Perfil de velocidad trapezoidal de 3 etapas:
        aceleración (T/5) -> velocidad constante (3T/5) -> desaceleración (T/5)

    x_mm : distancia a recorrer, en milímetros (valor absoluto)
    T_s  : duración total del movimiento, en segundos

    Devuelve (V, a): velocidad objetivo [mm/s] y aceleración/desaceleración [mm/s^2].
    El área bajo el trapecio es V*T/5 + 3VT/5 = 4VT/5 = x, de ahí V = 5x / (4T).
    """
    T_s = max(float(T_s), 1e-3)          # evita división entre cero
    x_mm = abs(float(x_mm))
    V = 5.0 * x_mm / (4.0 * T_s)
    a = V/(T_s/)
    return V, a


def _paso_agradable(rango, divisiones=6):
    """Paso 'redondo' (1, 2, 5 x 10^n) para repartir un rango en ~divisiones marcas."""
    crudo = max(rango, 1e-9) / divisiones
    magnitud = 10 ** math.floor(math.log10(crudo))
    for m in (1, 2, 5, 10):
        if crudo <= m * magnitud:
            return m * magnitud
    return 10 * magnitud


def dibujar_grafica_perfil(datos, ancho=820, alto=460):
    """
    Dibuja (con OpenCV) el perfil de velocidad trapezoidal calculado y devuelve la imagen.

    datos : (vel, acc, T_ms, positivo, x_mm)  o  None si aún no hay lectura.
        vel      velocidad objetivo VelMax [mm/s] (>= 0)
        acc      aceleración / desaceleración [mm/s^2]
        T_ms     duración total [ms]
        positivo True si posición objetivo >= posición actual
        x_mm     distancia a recorrer (valor absoluto) [mm]

    Eje horizontal: 0 .. T + GRAFICA_MARGEN_T_MS  (ms)
    Eje vertical:   positivo -> 0 .. VelMax + GRAFICA_MARGEN_V
                    negativo -> -(VelMax + GRAFICA_MARGEN_V) .. 0   (gráfica invertida)
    """
    fuente = cv2.FONT_HERSHEY_SIMPLEX
    img = np.full((alto, ancho, 3), 255, np.uint8)

    if datos is None:
        cv2.putText(img, "Esperando primera lectura con mano abierta...", (40, alto // 2),
                    fuente, 0.7, (80, 80, 80), 2)
        return img

    vel, acc, T_ms, positivo, x_mm = datos
    signo = 1.0 if positivo else -1.0

    izq, der, sup, inf = 85, 30, 70, 60          # márgenes del área de la gráfica
    w, h = ancho - izq - der, alto - sup - inf

    t_max = T_ms + GRAFICA_MARGEN_T_MS
    v_lim = vel + GRAFICA_MARGEN_V
    v_min, v_max = (0.0, v_lim) if positivo else (-v_lim, 0.0)

    def px(t, v):
        x = izq + t / t_max * w
        y = sup + (v_max - v) / (v_max - v_min) * h
        return int(round(x)), int(round(y))

    def texto_centrado(txt, cx, y, escala=0.45, color=(60, 60, 60)):
        (tw, _), _ = cv2.getTextSize(txt, fuente, escala, 1)
        cv2.putText(img, txt, (int(cx - tw / 2), int(y)), fuente, escala, color, 1, cv2.LINE_AA)

    # --- Rejilla y marcas del eje horizontal (ms) ---
    paso_t = _paso_agradable(t_max)
    for k in range(int(t_max / paso_t) + 1):
        t = k * paso_t
        x, _ = px(t, 0)
        cv2.line(img, (x, sup), (x, sup + h), (228, 228, 228), 1)
        texto_centrado(f"{t:g}", x, sup + h + 20)

    # --- Rejilla y marcas del eje vertical (mm/s) ---
    paso_v = _paso_agradable(v_lim)
    for k in range(int(v_lim / paso_v) + 1):
        v = 0.0 if k == 0 else signo * k * paso_v     # evita mostrar "-0"
        _, y = px(0, v)
        cv2.line(img, (izq, y), (izq + w, y), (228, 228, 228), 1)
        txt = f"{v:g}"
        (tw, _), _ = cv2.getTextSize(txt, fuente, 0.45, 1)
        cv2.putText(img, txt, (izq - 8 - tw, y + 5), fuente, 0.45, (60, 60, 60), 1, cv2.LINE_AA)

    # --- Perfil trapezoidal: aceleración T/5, velocidad constante 3T/5, desaceleración T/5 ---
    v_signada = signo * vel
    puntos = np.array([px(0, 0), px(T_ms / 5, v_signada), px(4 * T_ms / 5, v_signada), px(T_ms, 0)],
                      np.int32)
    relleno = img.copy()
    cv2.fillPoly(relleno, [puntos], (255, 225, 190))
    img = cv2.addWeighted(relleno, 0.6, img, 0.4, 0)

    # --- Líneas verticales de separación de etapas ---
    for t, etiqueta in ((T_ms / 5, "T/5"), (4 * T_ms / 5, "4T/5"), (T_ms, "T")): #---modificar estos valores para cambiar las marcaciones de tiempo en el perfil de movimienot
        x, _ = px(t, 0)
        for y in range(sup, sup + h, 10):                       # línea punteada
            cv2.line(img, (x, y), (x, min(y + 5, sup + h)), (150, 150, 150), 1)
        texto_centrado(etiqueta, x, sup - 8, 0.45, (110, 110, 110))

    cv2.polylines(img, [puntos], False, (200, 90, 0), 3, cv2.LINE_AA)
    for p in puntos:
        cv2.circle(img, (int(p[0]), int(p[1])), 4, (200, 90, 0), -1, cv2.LINE_AA)

    # --- Valor de VelMax sobre la meseta ---
    cx, cy = px(T_ms / 2, v_signada)
    texto_centrado(f"{v_signada:.1f} mm/s", cx, cy - 10 if positivo else cy + 22, 0.55, (200, 90, 0))

    # --- Línea de cero (eje de tiempo) y marco ---
    y0 = px(0, 0)[1]
    cv2.line(img, (izq, y0), (izq + w, y0), (0, 0, 0), 2)
    cv2.rectangle(img, (izq, sup), (izq + w, sup + h), (120, 120, 120), 1)

    # --- Títulos y etiquetas de ejes ---
    sentido = "POSITIVO" if positivo else "NEGATIVO"
    cv2.putText(img, f"Perfil de velocidad trapezoidal - desplazamiento {sentido}", (izq, 24),
                fuente, 0.6, (0, 0, 0), 1, cv2.LINE_AA)
    cv2.putText(img, f"x = {signo * x_mm:+.1f} mm | VelMax = {v_signada:.1f} mm/s | "
                     f"a = {acc:.1f} mm/s2 | T = {T_ms:.0f} ms", (izq, 48),
                fuente, 0.5, (60, 60, 60), 1, cv2.LINE_AA)
    cv2.putText(img, "V (mm/s)", (8, sup - 8), fuente, 0.5, (0, 0, 0), 1, cv2.LINE_AA)
    texto_centrado("t (ms)", izq + w / 2, alto - 10, 0.5, (0, 0, 0))
    return img


def ventana_visible(nombre):
    """True si la ventana de OpenCV existe y está visible."""
    try:
        return cv2.getWindowProperty(nombre, cv2.WND_PROP_VISIBLE) >= 1
    except cv2.error:
        return False


def cerrar_ventana(nombre):
    try:
        cv2.destroyWindow(nombre)
    except cv2.error:
        pass


def numero_valido(v):
    """True si v es un número real finito (excluye bool, None, NaN e inf)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


class EnviadorNodeRED(threading.Thread):
    """
    Envía periódicamente el último dato a Node-RED y recoge de la respuesta
    la posición actual del eje (mm) y T (ms).
    """

    def __init__(self, url, hz):
        super().__init__(daemon=True)
        self.url = url
        self.periodo = 1.0 / hz
        self.dato = None
        self.lock = threading.Lock()
        self.activo = True
        self.sesion = requests.Session()
        # Entradas que vienen de Node-RED (protegidas por self.lock)
        self.pos_actual_mm = POS_ACTUAL_SIN_DATO_MM
        self.T_ms = T_INICIAL_MS

    def actualizar(self, cm, crudo, abierta, vel_max, accel):
        with self.lock:
            self.dato = {
                "cm": round(cm, 3),
                "raw": round(crudo, 5),
                "abierta": abierta,
                "vel_max": round(vel_max, 3),   # mm/s   -> VelMax
                "accel": round(accel, 3),       # mm/s^2 -> Accel y DesAc
            }

    def leer_entradas(self):
        """Devuelve (posición actual en mm, T en ms)."""
        with self.lock:
            return self.pos_actual_mm, self.T_ms

    def _sin_posicion(self):
        with self.lock:
            self.pos_actual_mm = POS_ACTUAL_SIN_DATO_MM

    def _procesar_respuesta(self, resp):
        try:
            datos = resp.json()
        except ValueError:
            datos = {}
        if not isinstance(datos, dict):
            datos = {}

        pos = datos.get("pos_actual_mm")
        t_ms = datos.get("T_ms")
        with self.lock:
            # Sin dato de posición actual -> 0
            self.pos_actual_mm = float(pos) if numero_valido(pos) else POS_ACTUAL_SIN_DATO_MM
            # T: si no llega uno válido se conserva el último
            if numero_valido(t_ms) and t_ms > 0:
                self.T_ms = float(t_ms)

    def run(self):
        ultimo_error = 0
        while self.activo:
            with self.lock:
                dato = dict(self.dato) if self.dato else None
            if dato is not None:
                try:
                    resp = self.sesion.post(self.url, json=dato, timeout=0.5)
                    self._procesar_respuesta(resp)
                except requests.RequestException as e:
                    self._sin_posicion()
                    if time.time() - ultimo_error > 3:   # evita inundar la consola
                        print(f"[AVISO] No se pudo enviar a Node-RED: {e}")
                        ultimo_error = time.time()
            time.sleep(self.periodo)


def distancia(a, b):
    return ((a.x - b.x) ** 2 + (a.y - b.y) ** 2) ** 0.5


def mano_abierta(lm):
    """True si los 4 dedos largos están extendidos (punta más lejos de la muñeca que el PIP)."""
    muneca = lm[0]
    dedos = [(8, 6), (12, 10), (16, 14), (20, 18)]
    return all(distancia(lm[p], muneca) > distancia(lm[j], muneca) for p, j in dedos)


def centro_palma_x(lm):
    puntos = [0, 5, 9, 13, 17]
    return sum(lm[i].x for i in puntos) / len(puntos)


def main():
    cap = cv2.VideoCapture(0)
    if not cap.isOpened():
        print("No se pudo abrir la cámara.")
        return

    enviador = EnviadorNodeRED(NODERED_URL, FRECUENCIA_ENVIO_HZ)
    enviador.start()

    mostrar_perfil = MOSTRAR_PERFIL_EN_VENTANA
    mostrar_grafica = MOSTRAR_GRAFICA_AL_INICIAR
    ventana_grafica_creada = False
    ultimo_crudo = ultimo_px = ultimo_cm = None

    with mp_hands.Hands(
        static_image_mode=False,
        max_num_hands=1,
        min_detection_confidence=0.7,
        min_tracking_confidence=0.6,
    ) as hands:
        while True:
            ok, frame = cap.read()
            if not ok:
                break

            frame = cv2.flip(frame, 1)  # modo espejo
            ancho = frame.shape[1]
            resultado = hands.process(cv2.cvtColor(frame, cv2.COLOR_BGR2RGB))

            estado = "SIN MANO (valor retenido)"
            if resultado.multi_hand_landmarks:
                mano = resultado.multi_hand_landmarks[0]
                mp_draw.draw_landmarks(frame, mano, mp_hands.HAND_CONNECTIONS)
                lm = mano.landmark

                if mano_abierta(lm):
                    estado = "ABIERTA (actualizando)"
                    x = min(max(centro_palma_x(lm), 0.0), 1.0)
                    ultimo_crudo, ultimo_px, ultimo_cm = x, x * ancho, x * ANCHO_MAX_CM
                else:
                    estado = "CERRADA (valor retenido)"

            datos_grafica = None
            if ultimo_cm is not None:
                # --- Perfil trapezoidal ---
                pos_actual_mm, T_ms = enviador.leer_entradas()
                objetivo_mm = ultimo_cm * CM_A_MM
                x_mm = abs(objetivo_mm - pos_actual_mm)
                vel, acc = calcular_perfil(x_mm, T_ms / 1000.0)
                positivo = objetivo_mm >= pos_actual_mm      # sentido del desplazamiento
                datos_grafica = (vel, acc, T_ms, positivo, x_mm)

                enviador.actualizar(ultimo_cm, ultimo_crudo, estado.startswith("ABIERTA"), vel, acc)
                print(f"[{estado}] crudo: {ultimo_crudo:.4f} ({ultimo_px:.0f} px) | "
                      f"convertido: {ultimo_cm:.2f} cm | pos actual: {pos_actual_mm:.1f} mm | "
                      f"x: {x_mm:.1f} mm | T: {T_ms:.0f} ms | "
                      f"V: {vel:.1f} mm/s | a: {acc:.1f} mm/s2")
                texto = f"{ultimo_cm:.2f} cm"
                texto_perfil = f"V: {vel:.1f} mm/s | a: {acc:.1f} mm/s2"
            else:
                print(f"[{estado}] esperando primera lectura con mano abierta...")
                texto = "-- cm"
                texto_perfil = "V: -- mm/s | a: -- mm/s2"

            cv2.putText(frame, f"{texto} | {estado}", (10, 30),
                        cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 0), 2)
            if mostrar_perfil:
                cv2.putText(frame, texto_perfil, (10, 60),
                            cv2.FONT_HERSHEY_SIMPLEX, 0.7, (0, 255, 255), 2)
            cv2.imshow("Posicion de la mano", frame)

            # --- Ventana con la gráfica del perfil de velocidad ---
            if mostrar_grafica:
                cv2.imshow(NOMBRE_VENTANA_GRAFICA, dibujar_grafica_perfil(datos_grafica))
                ventana_grafica_creada = True

            tecla = cv2.waitKey(1) & 0xFF
            if tecla in (ord("q"), 27):
                break
            if tecla == ord("p"):
                mostrar_perfil = not mostrar_perfil
            if tecla == ord("g"):
                mostrar_grafica = not mostrar_grafica
                if not mostrar_grafica:
                    cerrar_ventana(NOMBRE_VENTANA_GRAFICA)
                    ventana_grafica_creada = False

            # Si el usuario cierra la gráfica con la X de la ventana, se actualiza el estado
            if mostrar_grafica and ventana_grafica_creada and not ventana_visible(NOMBRE_VENTANA_GRAFICA):
                mostrar_grafica = False
                ventana_grafica_creada = False

    enviador.activo = False
    cap.release()
    cv2.destroyAllWindows()


if __name__ == "__main__":
    main()