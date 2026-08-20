from pathlib import Path
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError
import pyperclip
import logging
logger = logging.getLogger(__name__)


class GenerarReporte:
    """
    Genera reportes contables desde SAP utilizando la transacción FAGll03H.
    Reutiliza una página de navegador ya autenticada (sesión compartida).
    """

    def __init__(
        self,
        page: object,
        sociedad: str,
        cuentas: str,
        fecha: str,
        layout: str,
        output_dir: Path,
        multiple_soc: bool = False,
        multiple_cuentas: bool = False,
    ):
        self.page = page
        self.sociedad = sociedad
        self.cuentas = cuentas
        self.fecha = fecha
        self.layout = layout
        self.output_dir = output_dir
        self.output_dir.mkdir(parents=True, exist_ok=True)
        self.multiple_soc = multiple_soc
        self.multiple_cuentas = multiple_cuentas

        logger.info(
            "Inicializando GenerarReporte | "
            f"sociedad={self.sociedad} | "
            f"fecha={self.fecha} | "
            f"layout={self.layout} | "
            f"multiple_soc={self.multiple_soc} | "
            f"multiple_cuentas={self.multiple_cuentas}"
        )

    # ------------------------------------------------------------------
    # PUNTO DE ENTRADA
    # ------------------------------------------------------------------
    def generar(self, nombre_reporte: str) -> Path:
        """
        Ejecuta el flujo completo: navega a FAGll03H,
        ingresa datos y descarga el Excel.
        """
        logger.info(
            f"Iniciando generación de reporte | nombre_reporte={nombre_reporte}"
        )

        try:
            self._navigate_to_fagll03H()

            self._fill_fields()

            self._execute()

            
            output_path = self._download(nombre_reporte)

            logger.info(
                f"Reporte generado correctamente | path={output_path}"
            )

            return output_path

        except PlaywrightTimeoutError as e:
            logger.exception(
                f"Timeout durante la generación del reporte: {e}"
            )

            raise RuntimeError(
                f"Timeout durante la generación del reporte: {e}"
            )

        except RuntimeError as e:
            logger.exception(f"RuntimeError en generación: {e}")
            raise

        except Exception as e:
            logger.exception(f"Error inesperado generando reporte: {e}")

            raise RuntimeError(f"Error inesperado: {e}")

    # ------------------------------------------------------------------
    # NAVEGACIÓN
    # ------------------------------------------------------------------
    def _navigate_to_fagll03H(self):
        """
        Ingresa a la transacción FAGll03H.
        """

        logger.info("Navegando a transacción FAGll03H")

        try:
            #self.page.wait_for_load_state("networkidle")
            ok_field = self.page.locator("input[id='ToolbarOkCode']")

            ok_field.wait_for(
                state="visible",
                timeout=30_000
            )

            ok_field.click()

            ok_field.fill("/nFAGll03H")

            self.page.keyboard.press("Enter")

            self.page.wait_for_load_state("networkidle")

            logger.info("Transacción FAGll03H cargada correctamente")

        except Exception as e:
            logger.exception(
                f"Error navegando a FAGll03H: {e}"
            )
            raise

    # ------------------------------------------------------------------
    # LLENADO DE CAMPOS
    # ------------------------------------------------------------------
    def _fill_fields(self):
        """
        Llena sociedad, cuentas, fecha y layout.
        """

        logger.info("Iniciando llenado de campos")

        try:
            if not self.cuentas:
                logger.error("La lista de cuentas está vacía")

                raise ValueError(
                    "La lista de cuentas está vacía."
                )

            self._fill_sociedad()

            self._fill_cuentas()

            # Fecha
            logger.info(
                f"Ingresando fecha: {self.fecha.strftime("%d.%m.%Y")}"
            )

            fecha_field = self.page.locator(
                "input[title='Partidas abiertas en fecha clave']"
            ).nth(0)

            fecha_field.wait_for(
                state="visible",
                timeout=10_000
            )

            fecha_field.fill(self.fecha.strftime("%d.%m.%Y"))

            # Layout
            logger.info(
                f"Ingresando layout: {self.layout}"
            )

            layout_field = self.page.locator(
                "input[title='Layout']"
            ).nth(0)

            layout_field.wait_for(
                state="visible",
                timeout=10_000
            )

            layout_field.fill(self.layout)

            logger.info(
                "Campos diligenciados correctamente"
            )

        except Exception as e:
            logger.exception(
                f"Error llenando campos: {e}"
            )
            raise

    def _fill_sociedad(self):
        """
        Rellena el campo sociedad.
        """

        logger.info(
            "Diligenciando sociedad"
        )

        try:
            sociedad_field = self.page.locator(
                "input[title='Sociedad']"
            ).nth(0)

            sociedad_field.wait_for(
                state="visible",
                timeout=10_000
            )

            if self.multiple_soc:
                logger.info(
                    "Modo múltiples sociedades activado"
                )

                sociedad_field.fill("1000")

                self.page.get_by_role(
                    "button",
                    name="Selección múltiple"
                ).nth(1).click()

                self._pegar_en_dialogo(
                    self.sociedad
                )

            else:
                logger.info(
                    f"Ingresando sociedad individual: {self.sociedad}"
                )

                sociedad_field.fill(
                    str(self.sociedad)
                )

        except Exception as e:
            logger.exception(
                f"Error diligenciando sociedad: {e}"
            )
            raise

    def _fill_cuentas(self):
        """
        Rellena el campo cuenta.
        """

        logger.info(
            "Diligenciando cuentas"
        )

        try:
            cuenta_field = self.page.locator(
                "input[title='Número de la cuenta de mayor']"
            ).nth(0)

            cuenta_field.wait_for(
                state="visible",
                timeout=10_000
            )

            if self.multiple_cuentas:
                logger.info(
                    "Modo múltiples cuentas activado"
                )

                cuenta_field.fill("1110050302")

                self.page.get_by_role(
                    "button",
                    name="Selección múltiple"
                ).nth(0).click()

                self._pegar_en_dialogo(
                    self.cuentas
                )

            else:
                logger.info(
                    f"Ingresando cuenta individual: {self.cuentas}"
                )

                cuenta_field.fill(
                    str(self.cuentas)
                )

        except Exception as e:
            logger.exception(
                f"Error diligenciando cuentas: {e}"
            )
            raise

    def _pegar_en_dialogo(self, texto: str):
        """
        Pega información en diálogo SAP.
        """

        logger.info(
            "Iniciando pegado en diálogo SAP"
        )
        dialogo = self.page.locator(
            "div[role='dialog']"
        )

        try:
            dialogo.wait_for(
                state="visible",
                timeout=10_000
            )

            logger.info(
                "Diálogo SAP detectado"
            )

        except PlaywrightTimeoutError:
            logger.exception(
                "El diálogo de selección múltiple no apareció"
            )

            raise RuntimeError(
                "El diálogo de selección múltiple no apareció a tiempo."
            )

        # Área texto
        area = dialogo.locator(
            "textarea, input[type='text']"
        ).first

        try:
            area.wait_for(
                state="visible",
                timeout=5_000
            )

            area.click()

            logger.info(
                "Área de texto enfocada"
            )

        except PlaywrightTimeoutError:
            logger.warning(
                "No se encontró área de texto; usando fallback"
            )

            dialogo.click()

        # Limpiar
        logger.info(
            "Limpiando contenido previo"
        )

        self.page.keyboard.press("Control+a")
        self.page.keyboard.press("Delete")

        # Copiar/Pegar
        logger.info(
            "Pegando información en diálogo"
        )

        pyperclip.copy(texto)

        self.page.keyboard.press("Shift+F12")

        self.page.wait_for_timeout(800)

        # Confirmar
        btn_tomar = self._localizar_boton_tomar(
            dialogo
        )

        btn_tomar.click()

        logger.info(
            "Botón Tomar presionado"
        )

        # Esperar cierre
        try:
            dialogo.wait_for(
                state="hidden",
                timeout=8_000
            )

            logger.info(
                "Diálogo cerrado correctamente"
            )

        except PlaywrightTimeoutError:
            logger.exception(
                "El diálogo no se cerró"
            )

            raise RuntimeError(
                "El diálogo de selección múltiple no se cerró tras confirmar."
            )

        self.page.locator("body").click()

        self.page.wait_for_timeout(300)

    def _localizar_boton_tomar(self, dialogo):
        """
        Busca el botón Tomar(F8).
        """

        logger.info(
            "Buscando botón 'Tomar (F8)'"
        )

        intentos = [
            lambda: dialogo.get_by_role(
                "button",
                name="Tomar (F8)"
            ).first,

            lambda: dialogo.get_by_role(
                "button",
                name="Tomar"
            ).first,

            lambda: dialogo.locator(
                "div[role='button'][title='Tomar (F8)']"
            ),

            lambda: dialogo.locator(
                "div[role='button'][title='Tomar']"
            ),

            lambda: dialogo.get_by_title(
                "Tomar (F8)"
            ),
        ]

        for i, intento in enumerate(intentos, start=1):
            try:
                btn = intento()

                btn.wait_for(
                    state="visible",
                    timeout=3_000
                )

                logger.info(
                    f"Botón Tomar localizado | intento={i}"
                )

                return btn

            except Exception:
                logger.warning(
                    f"Intento {i} falló buscando botón Tomar"
                )

                continue

        logger.error(
            "No se encontró el botón Tomar"
        )

        raise RuntimeError(
            "No se encontró el botón 'Tomar (F8)' en el diálogo de selección múltiple."
        )

    # ------------------------------------------------------------------
    # EJECUCIÓN
    # ------------------------------------------------------------------
    def _execute(self):
        """
        Ejecuta la consulta.
        """

        logger.info(
            "Ejecutando consulta SAP"
        )

        try:
            self.page.keyboard.press("F8")
            ok_btn = self.page.get_by_role(
                "button",
                name="OK"
            )

            try:
                ok_btn.wait_for(
                    state="visible",
                    timeout=50_000
                )

                ok_btn.click()

                logger.info(
                    "Popup OK detectado y cerrado"
                )

            except PlaywrightTimeoutError:
                logger.info(
                    "No apareció popup OK"
                )

            self.page.wait_for_load_state(
                "networkidle"
            )

            logger.info(
                "Consulta ejecutada correctamente"
            )

        except Exception as e:
            logger.exception(
                f"Error ejecutando consulta SAP: {e}"
            )
            raise

    # ------------------------------------------------------------------
    # DESCARGA
    # ------------------------------------------------------------------
    def _download(self, nombre_reporte: str) -> Path:
        """
        Descarga el reporte Excel.
        """

        logger.info(
            f"Iniciando descarga | nombre_reporte={nombre_reporte}"
        )

        output_path = (
            self.output_dir /
            f"{nombre_reporte}.xlsx"
        )

        try:
            first_field = self.page.get_by_role("textbox").first
            first_field.wait_for(
                    state="visible",
                    timeout=10_000
                )
            first_field.click(button="right")
            opcion_excel = self.page.get_by_text("Hoja de cálculo...")

            opcion_excel.wait_for(
                state="visible",
                timeout=10_000
            )

            opcion_excel.click()
            self.page.pause()

            nombre_field = self.page.locator(
                "[name='InputField']"
            )

            try:


                nombre_field.wait_for(
                    state="visible",
                    timeout=10_000
                )

            except PlaywrightTimeoutError:
                logger.exception(
                    "No apareció popup de exportación"
                )

                raise RuntimeError(
                    "No apareció el campo de nombre de fichero tras Shift+F4."
                )

            nombre_field.click(click_count=3)

            nombre_field.fill(nombre_reporte)

            logger.info(
                "Nombre del reporte diligenciado"
            )

            segundo_popup = False

            try:
                self.page.keyboard.press("Enter")

                self.page.wait_for_selector(
                    "text=Introducir el nombre del fichero",
                    timeout=5_000
                )

                segundo_popup = True

                logger.info(
                    "Detectado flujo A de descarga"
                )

            except PlaywrightTimeoutError:
                logger.info(
                    "Detectado flujo B de descarga"
                )

            if segundo_popup:
                fichero_field = self.page.get_by_role(
                    "textbox",
                    name="Fichero"
                )

                try:
                    fichero_field.wait_for(
                        state="visible",
                        timeout=5_000
                    )

                    fichero_field.click(click_count=3)

                    fichero_field.fill(
                        f"{nombre_reporte}.xlsx"
                    )

                    logger.info(
                        "Nombre de fichero diligenciado"
                    )

                except PlaywrightTimeoutError:
                    logger.exception(
                        "No se encontró campo Fichero"
                    )

                    raise RuntimeError(
                        "No se encontró el campo 'Fichero' en el popup de ruta."
                    )

                with self.page.expect_download(
                    timeout=30_000
                ) as dl_info:

                    self.page.keyboard.press("Enter")

            else:
                with self.page.expect_download(
                    timeout=30_000
                ) as dl_info:
                    pass

            download = dl_info.value

            logger.info(
                "Descarga capturada correctamente"
            )

            download.save_as(output_path)

            logger.info(
                f"Archivo guardado | path={output_path}"
            )

            if (
                output_path.exists()
                and output_path.stat().st_size > 0
            ):
                logger.info(
                    f"Reporte descargado correctamente | path={output_path}"
                )

                return output_path

            else:
                logger.error(
                    "Archivo descargado vacío o inexistente"
                )

                raise RuntimeError(
                    "La descarga no se completó correctamente (archivo vacío o inexistente)."
                )

        except Exception as e:
            logger.exception(
                f"Error descargando reporte: {e}"
            )
            raise