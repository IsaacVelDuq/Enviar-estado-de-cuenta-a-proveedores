from loaders.maestra import Proveedores
from SAP.conexion_sap import SAPConexion
from SAP.reporte_fbl1n import GenerarReporte
from pathlib import Path
import pandas as pd




if __name__ == "__main__":
    # Cargar proveedores
    path_proveedores = Path("C:/Users/auxtesoreria2/Desarrollo/Enviar estado de cuenta/maestra_envio_estado_cuenta.xlsx")
    proveedores_loader = Proveedores(path_proveedores)
    df_proveedores = proveedores_loader.cargar_proveedores()
    asunto = proveedores_loader.cargar_asunto()

    sap_connection = SAPConexion(
        url="https://saps4h.gco.com.co/sap/bc/gui/sap/its/webgui/?sap-client=300&sap-language=ES#",
        username="PRACPAGOS1",
        password="prac222818Ss*"

    )
    proveedores_procesados = pd.DataFrame(columns=["BP Proveedor", "Email", "CC", "Sociedades", "Asunto", "Reporte Generado", "Estado envío"])
    for index, row in df_proveedores.iterrows():
        try:
            cuenta = str(row["BP Proveedor"])
            email = str(row["Email"])
            cc = str(row["CC"])
            sociedad = str(row["Sociedades"])
            asunto_email = asunto
            layout = "/GASTOS"
            fecha = pd.to_datetime("today")
            output_dir = Path("C:/Users/auxtesoreria2/Desarrollo/Enviar estado de cuenta/reportes")
            nombre_reporte = f"{cuenta}_{fecha.strftime('%Y%m%d')}"
            # Conectar a SAP
            if index == 0:  # Solo iniciar la conexión una vez
                page = sap_connection.start()
            else:
                page = sap_connection.restart_page()
                
            reporte_fbl1n =GenerarReporte(
                page=page,
                sociedad=sociedad,
                cuenta=cuenta,
                fecha=fecha,
                layout=layout,
                output_dir=output_dir)

            resultado = reporte_fbl1n.generar(nombre_reporte=nombre_reporte)
            proveedor = {
                "BP Proveedor": cuenta,
                "Email": email,
                "CC": cc,
                "Sociedades": "sociedad",
                "Asunto": asunto_email,
                "Reporte Generado": resultado,
                "Estado envío": "Exitoso"
            }
            proveedores_procesados = pd.concat([proveedores_procesados, pd.DataFrame([proveedor])], ignore_index=True)

        except Exception as e:
            print(f"Error procesando proveedor {row['BP Proveedor']}: {e}")
            sap_connection.close()

    proveedores_procesados.to_excel("C:/Users/auxtesoreria2/Desarrollo/Enviar estado de cuenta/proveedores_procesados.xlsx", index=False)
    



