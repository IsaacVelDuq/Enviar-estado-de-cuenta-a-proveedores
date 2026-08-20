import pandas as pd
from pathlib import Path

class Proveedores:
    def __init__(self, path:Path):
        self.path = path

    def cargar_proveedores(self):
        """Carga el archivo de proveedores desde la ruta especificada."""
        try:
            self.df_proveedores = pd.read_excel(self.path, sheet_name="Proveedores")
            self.df_proveedores.fillna("", inplace=True)  # Reemplaza NaN con cadenas vacías
            
            return self.df_proveedores
        except Exception as e:
            raise Exception(f"No se pudo cargar el archivo de proveedores desde {self.path}\n{e}")

    def cargar_asunto(self):
        """Carga el archivo de asunto desde la ruta especificada."""
        try:
            df_asunto = pd.read_excel(self.path, sheet_name="Asunto")
            self.asunto = df_asunto.loc[0, "Asunto"]  # Reemplaza NaN con cadenas vacías
            
            return str(self.asunto)
        except Exception as e:
            raise Exception(f"No se pudo cargar el archivo de asunto desde {self.path}\n{e}")