from playwright.sync_api import sync_playwright, TimeoutError as PlaywrightTimeoutError
from pathlib import Path
import logging
import time
logger = logging.getLogger(__name__)




class SAPConexion:
    def __init__(
        self,
        url: str,
        username: str,
        password: str,
        user_data_dir: Path = Path("./perfil")
        
    ):
        logger.info("Inicializando SAPConexion")

        self.url = url
        self.username = username
        self.password = password
        self.user_data_dir = user_data_dir
        self._playwright = None
        self._context = None
        self._page = None

        logger.info(
            "SAPConexion inicializada | URL: %s | Perfil: %s",
            self.url,
            self.user_data_dir
        )

    def start(self):
            """Inicia Playwright, aprovecha la página por defecto y realiza el login."""
            logger.info("Iniciando Playwright")

            try:
                self._playwright = sync_playwright().start()

                logger.info("Lanzando contexto persistente de Chromium")
                self._context = self._playwright.chromium.launch_persistent_context(
                    user_data_dir=str(self.user_data_dir),
                    channel="chrome",
                    headless=False,
                    accept_downloads=True,
                    permissions=["clipboard-read", "clipboard-write"]
                )
                logger.info("Contexto Chromium iniciado correctamente")

                if self._context.pages:
                    self._page = self._context.pages[0]
                else:
                    self._page = self._context.new_page()

                logger.info("Página activa vinculada exitosamente")

                self._login()
                logger.info("Sesión SAP iniciada correctamente")

                return self.get_page()

            except Exception as e:
                logger.exception("Error iniciando SAPConexion: %s", e)
                raise Exception(f"Error reiniciando conexión en SAP\n{e}")

    def restart_page(self):
        """Reinicia el contexto limpiamente usando la página por defecto sin duplicar hilos."""
        logger.info("Reiniciando contexto SAP (playwright se mantiene)")
        try:
            if self._context:
                try:
                    self._context.close()
                except Exception as ce:
                    logger.warning("Error ligero al cerrar contexto viejo: %s", ce)
                finally:
                    self._context = None
                    self._page = None

            self._context = self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.user_data_dir),
                headless=False,
                accept_downloads=True,
                channel="chrome",
                permissions=["clipboard-read", "clipboard-write"],
            )
            
            # CORRECCIÓN ACÁ TAMBIÉN:
            if self._context.pages:
                self._page = self._context.pages[0]
            else:
                self._page = self._context.new_page()
                
            self._login()

            logger.info("Contexto SAP reiniciado correctamente")
            return self.get_page()

        except Exception as e:
            logger.exception("Error reiniciando contexto SAP: %s", e)
            raise Exception(f"Error reiniciando conexión en SAP\n{e}")

    def _login(self):
        logger.info("Ingresando al portal SAP")

        try:
            self._page.goto(self.url)

            logger.info("Página SAP cargada")

            self._page.fill("input[name='sap-user']", self.username)
            logger.info("Usuario ingresado")

            self._page.fill("input[name='sap-password']", self.password)
            logger.info("Contraseña ingresada")

            self._page.keyboard.press("Enter")

            logger.info("Intentando autenticación")

            self._page.wait_for_load_state("networkidle")
            self._wait_for_login_result()
            logger.info("Login exitoso en SAP")


        except CredencialesIncorrectasError:
            logger.exception("Credenciales incorrectas")
            raise Exception(
                "No fue posible iniciar sesión en SAP. Actualice el usuario y la contraseña desde Configuración e inténtelo nuevamente."
            )
        except PlaywrightTimeoutError as e:
            logger.exception("Timeout durante login SAP: %s", e)
            raise Exception(f"Error reiniciando sesión en SAP, El login no apareció correctamente,tal vez la conexión a internet es mala")

        except Exception as e:
            logger.exception("Error inesperado durante login SAP: %s", e)
            raise Exception(f"No se pudo navegar correctamente a la ventana principal de SAP\n{e}")

    def _wait_for_login_result(self, timeout=10):
        """
        Espera hasta que el login sea exitoso o falle por credenciales.
        """

        img_sap = self._page.get_by_role(
            "img",
            name="Imagen de acceso SAP Easy"
        )

        mensaje_error = self._page.get_by_text(
            "Mandante, nombre o clave no son correctos. Repita los datos de acceso.",
            exact=True
        )

        inicio = time.monotonic()

        while time.monotonic() - inicio < timeout:

            if img_sap.is_visible():
                return

            if mensaje_error.is_visible():
                raise CredencialesIncorrectasError(
                    "Usuario o contraseña incorrectos."
                )

            self._page.wait_for_timeout(100)

        raise PlaywrightTimeoutError(
            "No fue posible determinar el resultado del login."
        )

    def get_page(self):
        logger.debug("Retornando página activa de SAP")
        return self._page
    
    def close(self):
        logger.info("Cerrando conexión SAP completa")
        try:
            if self._context:
                self._context.close()
                self._context = None
            if self._playwright:
                self._playwright.stop()
                self._playwright = None
        except Exception as e:
            logger.error("Error cerrando conexión SAP: %s", e)



    # ------------------------------------------------------------------
    # NAVEGACIÓN
    # ------------------------------------------------------------------
    def navigate_home(self):
        """
        Regresa al home de SAP.
        """

        logger.info("Navegando al home")

        try:
            ok_field = self._page.locator("input[id='ToolbarOkCode']")

            ok_field.wait_for(
                state="visible",
                timeout=30_000
            )

            ok_field.click(timeout=2_000)

            ok_field.fill("/n")

            self._page.keyboard.press("Enter")

            self._page.wait_for_load_state("networkidle")
            self._page.wait_for_timeout(1500)

            logger.info("Home cargado correctamente")

        except Exception as e:
            logger.exception(
                f"Error navegando a Home: {e}"
            )
            raise Exception(f"No se pudo navegar correctamente a la ventana principal de SAP\n{e}")



class CredencialesIncorrectasError(Exception):
    """Se lanza cuando las credenciales de SAP son inválidas."""
    pass