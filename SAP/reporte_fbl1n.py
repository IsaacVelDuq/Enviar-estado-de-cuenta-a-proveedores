"""
generar_reporte.py

Genera reportes contables desde SAP WebGUI (transacción FBL1N) usando
Playwright (API síncrona), reutilizando una página ya autenticada.

Tras ejecutar la consulta (F8), detecta cuál de tres resultados ocurrió
primero:

    - ERROR                 -> el campo 'Sociedad' quedó con aria-invalid="true"
    - SIN_PARTIDAS           -> el diálogo de información indica que no hay partidas
    - PARTIDAS_SELECCIONADAS -> aparece "Se visualizan ... <n> ..." en pantalla

El método público `generar()` nunca lanza excepciones por condiciones
esperadas del negocio (sin datos, error de validación SAP). En su lugar
retorna:

    - Path  -> si el reporte se descargó correctamente (ruta del archivo)
    - str   -> "ERROR: <explicación>" si SAP marcó un error de validación
               o si ocurrió un fallo técnico (timeout, excepción, etc.)
    - str   -> mensaje descriptivo si no había partidas para mostrar
"""

from __future__ import annotations

import logging
import re
from enum import Enum
from pathlib import Path
from typing import Final, Union

import pyperclip
from playwright.sync_api import Page
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError


logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# RESULTADO DE LA EJECUCIÓN (F8)
# ---------------------------------------------------------------------------
class ResultadoEjecucion(str, Enum):
    """Posibles desenlaces tras ejecutar la consulta en SAP (F8)."""

    ERROR = "ERROR"
    SIN_PARTIDAS = "SIN_PARTIDAS"
    PARTIDAS_SELECCIONADAS = "PARTIDAS_SELECCIONADAS"


class ResultadoNoDetectadoError(RuntimeError):
    """Se agotaron los intentos de sondeo sin detectar ningún resultado."""


# Textos/patrones usados para detección. Centralizados para fácil ajuste.
_TEXTO_SIN_PARTIDAS: Final[str] = "No se ha seleccionado ninguna"
_PATRON_PARTIDAS: Final[re.Pattern] = re.compile(
    r"Se visualizan.*\d+",
    re.IGNORECASE,
)

_NOMBRE_CAMPO_SOCIEDAD: Final[str] = "Sociedad"
_LABEL_DIALOGO_INFO: Final[str] = "Diálogo de información"


# Tipo de retorno del método público `generar`
ReporteResult = Union[Path, str]


class GenerarReporte:
    """
    Genera reportes contables desde SAP utilizando la transacción FBL1N.
    Reutiliza una página de navegador ya autenticada (sesión compartida).
    """

    def __init__(
        self,
        page: Page,
        sociedad: str,
        cuenta: str,
        fecha: str,
        layout: str,
        output_dir: Path,
        max_intentos_resultado: int = 60,
        intervalo_resultado_ms: int = 500,
    ):
        self.page = page
        self.sociedad = sociedad
        self.cuenta = cuenta
        self.fecha = fecha
        self.layout = layout
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)

        # Parámetros de sondeo tras F8
        self.max_intentos_resultado = max_intentos_resultado
        self.intervalo_resultado_ms = intervalo_resultado_ms

        logger.info(
            "Inicializando GenerarReporte | "
            f"Cuentas={self.cuenta} | "
            f"fecha={self.fecha} | "
            f"layout={self.layout} | "
            f"output_dir={self.output_dir}"
        )

    # ------------------------------------------------------------------
    # PUNTO DE ENTRADA
    # ------------------------------------------------------------------
    def generar(self, nombre_reporte: str) -> ReporteResult:
        """
        Ejecuta el flujo completo: navega a FBL1N, ingresa datos, ejecuta
        la consulta y descarga el Excel.

        Returns:
            Path: ruta del archivo descargado, si todo salió bien.
            str:  "ERROR: <explicación>" si SAP marcó un error de
                  validación (ej. sociedad inválida) o si ocurrió un
                  fallo técnico durante el proceso.
            str:  mensaje indicando que no había partidas para mostrar.
        """

        logger.info(
            f"Iniciando generación de reporte | nombre_reporte={nombre_reporte}"
        )

        try:
            self._navigate_to_fbl1n()

            self._fill_fields()

            resultado, mensaje = self._execute()

            if resultado is ResultadoEjecucion.ERROR:
                logger.error(f"Ejecución finalizada con ERROR | {mensaje}")
                return f"ERROR: {mensaje}"

            if resultado is ResultadoEjecucion.SIN_PARTIDAS:
                logger.info(f"Ejecución finalizada sin partidas | {mensaje}")
                return mensaje

            # ResultadoEjecucion.PARTIDAS_SELECCIONADAS
            logger.info(f"Partidas encontradas | {mensaje}")

            output_path = self._download(nombre_reporte)

            logger.info(
                f"Reporte generado correctamente | path={output_path}"
            )

            return output_path

        except PlaywrightTimeoutError as e:
            logger.exception(
                f"Timeout durante la generación del reporte: {e}"
            )
            return f"ERROR: Timeout durante la generación del reporte: {e}"

        except ResultadoNoDetectadoError as e:
            logger.exception(f"No se pudo determinar el resultado: {e}")
            return f"ERROR: {e}"

        except Exception as e:
            logger.exception(f"Error inesperado generando reporte: {e}")
            return f"ERROR: Error inesperado: {e}"

    # ------------------------------------------------------------------
    # NAVEGACIÓN
    # ------------------------------------------------------------------
    def _navigate_to_fbl1n(self):
        """Ingresa a la transacción FBL1N."""

        logger.info("Navegando a transacción FBL1N")

        try:
            ok_field = self.page.locator("input[id='ToolbarOkCode']")

            ok_field.wait_for(state="visible", timeout=30_000)

            ok_field.click()

            ok_field.fill("/nFBL1N")

            self.page.keyboard.press("Enter")

            self.page.wait_for_load_state("networkidle")

            logger.info("Transacción FBL1N cargada correctamente")

        except Exception as e:
            logger.exception(f"Error navegando a FBL1N: {e}")
            raise

    def _fill_sociedad(self):
        """Rellena el campo sociedad."""

        logger.info("Diligenciando sociedad")

        try:
            sociedad_field = self.page.locator(
                "input[title='Sociedad']"
            ).nth(0)

            sociedad_field.wait_for(state="visible", timeout=10_000)

            sociedad_field.fill("1000")

            self.page.get_by_role(
                "button", name="Selección múltiple"
            ).nth(1).click()

            self._pegar_en_dialogo(self.sociedad)

        except Exception as e:
            logger.exception(f"Error diligenciando sociedad: {e}")
            raise

    def _localizar_boton_tomar(self, dialogo):
        """Busca el botón Tomar(F8)."""

        logger.info("Buscando botón 'Tomar (F8)'")

        intentos = [
            lambda: dialogo.get_by_role("button", name="Tomar (F8)").first,
            lambda: dialogo.get_by_role("button", name="Tomar").first,
            lambda: dialogo.locator("div[role='button'][title='Tomar (F8)']"),
            lambda: dialogo.locator("div[role='button'][title='Tomar']"),
            lambda: dialogo.get_by_title("Tomar (F8)"),
        ]

        for i, intento in enumerate(intentos, start=1):
            try:
                btn = intento()

                btn.wait_for(state="visible", timeout=3_000)

                logger.info(f"Botón Tomar localizado | intento={i}")

                return btn

            except Exception:
                logger.warning(f"Intento {i} falló buscando botón Tomar")
                continue

        logger.error("No se encontró el botón Tomar")

        raise RuntimeError(
            "No se encontró el botón 'Tomar (F8)' en el diálogo de selección múltiple."
        )

    def _pegar_en_dialogo(self, texto: str):
        """Pega información en diálogo SAP."""

        logger.info("Iniciando pegado en diálogo SAP")

        dialogo = self.page.locator("div[role='dialog']")

        try:
            dialogo.wait_for(state="visible", timeout=10_000)

            logger.info("Diálogo SAP detectado")

        except PlaywrightTimeoutError:
            logger.exception("El diálogo de selección múltiple no apareció")

            raise RuntimeError(
                "El diálogo de selección múltiple no apareció a tiempo."
            )

        area = dialogo.locator("textarea, input[type='text']").first

        try:
            area.wait_for(state="visible", timeout=5_000)

            area.click()

            logger.info("Área de texto enfocada")

        except PlaywrightTimeoutError:
            logger.warning("No se encontró área de texto; usando fallback")

            dialogo.click()

        logger.info("Limpiando contenido previo")

        self.page.keyboard.press("Control+a")
        self.page.keyboard.press("Delete")

        logger.info("Pegando información en diálogo")

        pyperclip.copy(texto)

        self.page.keyboard.press("Shift+F12")

        self.page.wait_for_timeout(800)

        btn_tomar = self._localizar_boton_tomar(dialogo)

        btn_tomar.click()

        logger.info("Botón Tomar presionado")

        try:
            dialogo.wait_for(state="hidden", timeout=8_000)

            logger.info("Diálogo cerrado correctamente")

        except PlaywrightTimeoutError:
            logger.exception("El diálogo no se cerró")

            raise RuntimeError(
                "El diálogo de selección múltiple no se cerró tras confirmar."
            )

        self.page.locator("body").click()

        self.page.wait_for_timeout(300)

    # ------------------------------------------------------------------
    # LLENADO DE CAMPOS
    # ------------------------------------------------------------------
    def _fill_fields(self):
        """Llena cuentas, fecha y layout."""

        logger.info("Iniciando llenado de campos")

        try:
            if not self.cuenta:
                logger.error("La cuenta está vacía")
                raise ValueError("La cuenta está vacía.")

            self._fill_sociedad()

            self._fill_cuenta()

            logger.info("Seleccionando partidas abiertas")

            partidas_abiertas = self.page.get_by_role(
                "radio", name="Partidas abiertas"
            )
            partidas_abiertas.wait_for(state="visible", timeout=10_000)
            partidas_abiertas.check()

            operaciones_cme = self.page.get_by_role(
                "checkbox", name="Operaciones CME"
            )
            operaciones_cme.wait_for(state="visible", timeout=10_000)
            operaciones_cme.check()

            apuntes_estadisticos = self.page.get_by_role(
                "checkbox", name="Apuntes estadísticos"
            )
            apuntes_estadisticos.wait_for(state="visible", timeout=10_000)
            apuntes_estadisticos.check()

            partidas_forma_preliminar = self.page.get_by_role(
                "checkbox", name="Part.reg.forma preliminar"
            )
            partidas_forma_preliminar.wait_for(state="visible", timeout=10_000)
            partidas_forma_preliminar.uncheck()

            partidas_deudores = self.page.get_by_role(
                "checkbox", name="Partidas deudores"
            )
            partidas_deudores.wait_for(state="visible", timeout=10_000)
            partidas_deudores.check()

            logger.info(f"Ingresando fecha: {self.fecha.strftime('%d.%m.%Y')}")

            fecha_field = self.page.get_by_role(
                "textbox", name="Abierto en fecha clave"
            ).first
            fecha_field.wait_for(state="visible", timeout=10_000)

            fecha_field.fill(self.fecha.strftime("%d.%m.%Y"))

            logger.info(f"Ingresando layout: {self.layout}")

            layout_field = self.page.get_by_role("textbox", name="Layout")

            layout_field.wait_for(state="visible", timeout=10_000)

            layout_field.fill(self.layout)

            logger.info("Campos diligenciados correctamente")

        except Exception as e:
            logger.exception(f"Error llenando campos: {e}")
            raise

    def _fill_cuenta(self):
        """Rellena el campo cuenta."""

        logger.info("Diligenciando cuenta")

        try:
            cuenta_field = self.page.get_by_role(
                "textbox", name="Cuenta de acreedor"
            )

            cuenta_field.wait_for(state="visible", timeout=10_000)

            cuenta_field.fill(self.cuenta)

        except Exception as e:
            logger.exception(f"Error diligenciando cuenta {self.cuenta}: {e}")
            raise

        self.page.locator("body").click()

    # ------------------------------------------------------------------
    # EJECUCIÓN
    # ------------------------------------------------------------------
    def _execute(self) -> tuple[ResultadoEjecucion, str]:
        """
        Ejecuta la consulta (F8) y, dentro del mismo flujo, sondea
        cuál de los tres resultados posibles ocurre primero:

            - ERROR: no requiere cerrar ningún popup, se retorna directo.
            - SIN_PARTIDAS: no requiere cerrar ningún popup, se retorna directo.
            - PARTIDAS_SELECCIONADAS ("Se visualizan..."): se hace clic
              en el botón OK del diálogo para cerrarlo y se continúa
              el flujo completo.

        Returns:
            tuple[ResultadoEjecucion, str]: el resultado detectado y un
            mensaje descriptivo asociado.

        Raises:
            ResultadoNoDetectadoError: si se agotan los intentos sin
                detectar ninguno de los tres resultados esperados.
        """

        logger.info("Ejecutando consulta SAP")

        try:
            self.page.keyboard.press("F8")

            resultado, mensaje = self._sondear_resultado_tras_f8()

            if resultado is ResultadoEjecucion.PARTIDAS_SELECCIONADAS:
                self._confirmar_dialogo_ok()

                self.page.wait_for_load_state("networkidle")

                logger.info("Consulta ejecutada correctamente")

            return resultado, mensaje

        except Exception as e:
            logger.exception(f"Error ejecutando consulta SAP: {e}")
            raise

    def _confirmar_dialogo_ok(self):
        """
        Hace clic en el botón OK del diálogo, si está visible. Es un
        paso tolerante: si el botón no aparece (porque SAP ya cerró el
        diálogo por sí solo, por ejemplo), simplemente continúa.
        """

        try:
            ok_btn = self.page.get_by_role("button", name="OK")

            ok_btn.wait_for(state="visible", timeout=5_000)

            ok_btn.click()

            logger.info("Popup OK detectado y cerrado")

        except PlaywrightTimeoutError:
            logger.info("No apareció popup OK (se continúa igualmente)")

    def _sondear_resultado_tras_f8(self) -> tuple[ResultadoEjecucion, str]:
        """
        Sondea la página tras F8 hasta detectar el primero de tres
        posibles resultados: ERROR, SIN_PARTIDAS o
        PARTIDAS_SELECCIONADAS.

        Returns:
            tuple[ResultadoEjecucion, str]: el resultado detectado y un
            mensaje descriptivo asociado.

        Raises:
            ResultadoNoDetectadoError: si se agotan los intentos sin
                detectar ninguno de los tres resultados esperados.
        """

        logger.info(
            "Iniciando espera de resultado tras F8 | "
            f"max_intentos={self.max_intentos_resultado} | "
            f"intervalo_ms={self.intervalo_resultado_ms}"
        )

        # Orden de verificación: ERROR primero (más bloqueante),
        # luego SIN_PARTIDAS, luego PARTIDAS_SELECCIONADAS.
        detectores = (
            (ResultadoEjecucion.ERROR, self._detectar_error),
            (ResultadoEjecucion.SIN_PARTIDAS, self._detectar_sin_partidas),
            (
                ResultadoEjecucion.PARTIDAS_SELECCIONADAS,
                self._detectar_partidas_seleccionadas,
            ),
        )

        for intento in range(1, self.max_intentos_resultado + 1):

            for resultado, detector in detectores:
                try:
                    encontrado, mensaje = detector()

                    if encontrado:
                        logger.info(
                            f"Resultado detectado: {resultado.value} | "
                            f"intento={intento}/{self.max_intentos_resultado} | "
                            f"mensaje={mensaje!r}"
                        )
                        return resultado, mensaje

                except Exception as e:
                    logger.warning(
                        f"Error inesperado evaluando detector "
                        f"'{resultado.value}' | intento={intento} | {e}"
                    )

            self.page.wait_for_timeout(self.intervalo_resultado_ms)

        logger.error(
            "Se agotaron los intentos sin detectar un resultado | "
            f"max_intentos={self.max_intentos_resultado}"
        )

        raise ResultadoNoDetectadoError(
            "No se detectó ninguno de los resultados esperados "
            "(ERROR, SIN_PARTIDAS, PARTIDAS_SELECCIONADAS) tras "
            f"{self.max_intentos_resultado} intentos."
        )

    # ------------------------------------------------------------------
    # DETECCIÓN DE RESULTADO TRAS F8
    # ------------------------------------------------------------------
    def _detectar_error(self) -> tuple[bool, str]:
        """
        Retorna (True, mensaje) si el campo 'Sociedad' está marcado
        como inválido (aria-invalid="true").
        """

        try:
            campo_sociedad = self.page.get_by_role(
                "textbox", name=_NOMBRE_CAMPO_SOCIEDAD
            )

            if campo_sociedad.count() == 0:
                return False, ""

            campo = campo_sociedad.first

            aria_invalid = campo.get_attribute("aria-invalid")

            if aria_invalid != "true":
                return False, ""

            mensaje = self._extraer_mensaje_error(campo)

            return True, mensaje

        except Exception:
            logger.debug(
                "No fue posible evaluar el campo 'Sociedad' en este intento",
                exc_info=True,
            )
            return False, ""

    def _extraer_mensaje_error(self, campo) -> str:
        """
        Intenta extraer una explicación legible del error de validación
        SAP, probando varias estrategias en orden de preferencia.
        """

        # 1. aria-describedby suele apuntar al id del texto de error
        try:
            describedby = campo.get_attribute("aria-describedby")

            if describedby:
                for id_candidato in describedby.split():
                    elemento = self.page.locator(f"#{id_candidato}")

                    if elemento.count() > 0:
                        texto = elemento.first.inner_text().strip()

                        if texto:
                            return texto

        except Exception:
            logger.debug("No se pudo leer aria-describedby", exc_info=True)

        # 2. Barra de estado / mensajes tipo alert en la pantalla SAP
        try:
            alerta = self.page.locator("[role='alert']").first

            if alerta.count() > 0:
                texto = alerta.inner_text().strip()

                if texto:
                    return texto

        except Exception:
            logger.debug("No se pudo leer [role='alert']", exc_info=True)

        # 3. Título/tooltip del propio campo
        try:
            titulo = campo.get_attribute("title")

            if titulo:
                return titulo

        except Exception:
            logger.debug("No se pudo leer title del campo", exc_info=True)

        # 4. Fallback genérico
        return (
            "El campo 'Sociedad' es inválido. Verifique que el código "
            "ingresado exista y esté correctamente escrito."
        )

    def _detectar_sin_partidas(self) -> tuple[bool, str]:
        """
        Retorna (True, mensaje) si el diálogo de información indica
        que no se seleccionó ninguna partida.
        """

        try:
            dialogo_info = self.page.get_by_label(_LABEL_DIALOGO_INFO)

            if dialogo_info.count() == 0:
                return False, ""

            texto_dialogo = dialogo_info.first.inner_text().strip()

            if _TEXTO_SIN_PARTIDAS in texto_dialogo:
                mensaje = texto_dialogo or (
                    "No se encontraron partidas para los criterios "
                    "seleccionados."
                )
                return True, mensaje

            return False, ""

        except Exception:
            logger.debug(
                "No fue posible evaluar el diálogo de información en este intento",
                exc_info=True,
            )
            return False, ""

    def _detectar_partidas_seleccionadas(self) -> tuple[bool, str]:
        """
        Retorna (True, mensaje) si aparece un texto del tipo
        "Se visualizan ... <n>" indicando partidas cargadas.
        """

        try:
            texto_pagina = self.page.locator("body").inner_text()

            coincidencia = _PATRON_PARTIDAS.search(texto_pagina)

            if coincidencia:
                return True, coincidencia.group(0).strip()

            return False, ""

        except Exception:
            logger.debug(
                "No fue posible evaluar el texto de la página en este intento",
                exc_info=True,
            )
            return False, ""

    def _esperar_resultado_ejecucion(self) -> tuple[ResultadoEjecucion, str]:
        """
        Sondea la página tras F8 hasta detectar el primero de tres
        posibles resultados: ERROR, SIN_PARTIDAS o
        PARTIDAS_SELECCIONADAS.

        Returns:
            tuple[ResultadoEjecucion, str]: el resultado detectado y un
            mensaje descriptivo asociado.

        Raises:
            ResultadoNoDetectadoError: si se agotan los intentos sin
                detectar ninguno de los tres resultados esperados.
        """

        logger.info(
            "Iniciando espera de resultado tras ejecución | "
            f"max_intentos={self.max_intentos_resultado} | "
            f"intervalo_ms={self.intervalo_resultado_ms}"
        )

        # Orden de verificación: ERROR primero (más bloqueante),
        # luego SIN_PARTIDAS, luego PARTIDAS_SELECCIONADAS.
        detectores = (
            (ResultadoEjecucion.ERROR, self._detectar_error),
            (ResultadoEjecucion.SIN_PARTIDAS, self._detectar_sin_partidas),
            (
                ResultadoEjecucion.PARTIDAS_SELECCIONADAS,
                self._detectar_partidas_seleccionadas,
            ),
        )

        for intento in range(1, self.max_intentos_resultado + 1):

            for resultado, detector in detectores:
                try:
                    encontrado, mensaje = detector()

                    if encontrado:
                        logger.info(
                            f"Resultado detectado: {resultado.value} | "
                            f"intento={intento}/{self.max_intentos_resultado} | "
                            f"mensaje={mensaje!r}"
                        )
                        return resultado, mensaje

                except Exception as e:
                    logger.warning(
                        f"Error inesperado evaluando detector "
                        f"'{resultado.value}' | intento={intento} | {e}"
                    )

            self.page.wait_for_timeout(self.intervalo_resultado_ms)

        logger.error(
            "Se agotaron los intentos sin detectar un resultado | "
            f"max_intentos={self.max_intentos_resultado}"
        )

        raise ResultadoNoDetectadoError(
            "No se detectó ninguno de los resultados esperados "
            "(ERROR, SIN_PARTIDAS, PARTIDAS_SELECCIONADAS) tras "
            f"{self.max_intentos_resultado} intentos."
        )

    # ------------------------------------------------------------------
    # DESCARGA
    # ------------------------------------------------------------------
    def _download(self, nombre_reporte: str) -> Path:
        """Descarga el reporte Excel."""

        logger.info(f"Iniciando descarga | nombre_reporte={nombre_reporte}")

        output_path = self.output_dir / f"{nombre_reporte}.xlsx"

        try:
            self.page.keyboard.press("Shift+F4")

            logger.info("Atajo Shift+F4 ejecutado")

            nombre_field = self.page.locator("[name='InputField']")

            try:
                nombre_field.wait_for(state="visible", timeout=10_000)

            except PlaywrightTimeoutError:
                logger.exception("No apareció popup de exportación")

                raise RuntimeError(
                    "No apareció el campo de nombre de fichero tras Shift+F4."
                )

            nombre_field.click(click_count=3)

            nombre_field.fill(nombre_reporte)

            logger.info("Nombre del reporte diligenciado")

            segundo_popup = False

            try:
                self.page.keyboard.press("Enter")

                self.page.wait_for_selector(
                    "text=Introducir el nombre del fichero", timeout=5_000
                )

                segundo_popup = True

                logger.info("Detectado flujo A de descarga")

            except PlaywrightTimeoutError:
                logger.info("Detectado flujo B de descarga")

            if segundo_popup:
                fichero_field = self.page.get_by_role("textbox", name="Fichero")

                try:
                    fichero_field.wait_for(state="visible", timeout=5_000)

                    fichero_field.click(click_count=3)

                    fichero_field.fill(f"{nombre_reporte}.xlsx")

                    logger.info("Nombre de fichero diligenciado")

                except PlaywrightTimeoutError:
                    logger.exception("No se encontró campo Fichero")

                    raise RuntimeError(
                        "No se encontró el campo 'Fichero' en el popup de ruta."
                    )

                with self.page.expect_download(timeout=30_000) as dl_info:
                    self.page.keyboard.press("Enter")

            else:
                with self.page.expect_download(timeout=30_000) as dl_info:
                    pass

            download = dl_info.value

            logger.info("Descarga capturada correctamente")

            download.save_as(output_path)

            logger.info(f"Archivo guardado | path={output_path}")

            if output_path.exists() and output_path.stat().st_size > 0:
                logger.info(
                    f"Reporte descargado correctamente | path={output_path}"
                )
                return output_path

            logger.error("Archivo descargado vacío o inexistente")

            raise RuntimeError(
                "La descarga no se completó correctamente (archivo vacío o inexistente)."
            )

        except Exception as e:
            logger.exception(f"Error descargando reporte: {e}")
            raise