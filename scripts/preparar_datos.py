import json
import sqlite3
import unicodedata
from pathlib import Path
import numpy as np
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_CRUDOS = BASE_DIR / "datos" / "crudos"
RUTA_PROCESADOS = BASE_DIR / "datos" / "procesados"
RUTA_DB = RUTA_PROCESADOS / "cartera_credisur.db"
FECHA_CORTE = pd.Timestamp("2026-10-31")

MAPA_REGIONES = {
    "lima": "Lima",
    "arequipa": "Arequipa",
    "la libertad": "La Libertad",
    "piura": "Piura",
    "cusco": "Cusco",
    "lambayeque": "Lambayeque",
    "junin": "Junín",
}

TASA_PROVISION = {
    "Vigente al día": 0.01,
    "Mora leve 1-30d": 0.05,
    "Mora 31-90d": 0.45,
    "Castigado >90d": 0.85,
    "Cancelado": 0.00,
}


def normalizar_clave_texto(valor: str) -> str:
    texto = str(valor).strip().lower()
    texto = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode("ascii")
    return " ".join(texto.split())


def estandarizar_fechas(serie: pd.Series) -> tuple[pd.Series, int]:
    s_limpia = serie.astype(str).str.strip()
    mascara_iso = s_limpia.str.match(r"^\d{4}-\d{2}-\d{2}$")
    fechas = pd.Series(pd.NaT, index=serie.index, dtype="datetime64[ns]")
    fechas.loc[mascara_iso] = pd.to_datetime(s_limpia.loc[mascara_iso], format="%Y-%m-%d", errors="coerce")
    fechas.loc[~mascara_iso] = pd.to_datetime(s_limpia.loc[~mascara_iso], format="%d-%m-%Y", errors="coerce")
    fechas_convertidas_dmy = int((~mascara_iso & fechas.notna()).sum())
    return fechas, fechas_convertidas_dmy


def limpiar_clientes(df_cli: pd.DataFrame) -> tuple[pd.DataFrame, dict]:
    cli = df_cli.copy()
    filas_iniciales = len(cli)

    duplicados = int(cli.duplicated(subset=["id_cliente"]).sum())
    cli = cli.drop_duplicates(subset=["id_cliente"], keep="first").copy()

    # Normalizacion de texto en region y tipo_ingreso
    region_orig = cli["region"].astype(str)
    region_norm = region_orig.map(lambda x: MAPA_REGIONES.get(normalizar_clave_texto(x), x.strip()))
    regiones_normalizadas = int((region_orig != region_norm).sum())
    cli["region"] = region_norm
    cli["tipo_ingreso"] = cli["tipo_ingreso"].astype(str).str.strip()

    # Filtrado de registros fuera de rango valido
    valido_edad = cli["edad"].between(18, 85)
    valido_score = cli["score_crediticio"].between(300, 850)
    valido_region = cli["region"].isin(MAPA_REGIONES.values())
    mascara_valido = valido_edad & valido_score & valido_region

    descartados_edad = int((~valido_edad).sum())
    descartados_score = int((~valido_score).sum())
    descartados_total = int((~mascara_valido).sum())
    cli = cli.loc[mascara_valido].copy()

    # Imputacion de nulos con mediana por tipo_ingreso para evitar sesgo por distribucion asimetrica
    nulos_ingreso = int(cli["ingreso_mensual"].isna().sum())
    nulos_antiguedad = int(cli["antiguedad_laboral_meses"].isna().sum())

    medianas_ingreso = cli.groupby("tipo_ingreso")["ingreso_mensual"].median().round(2).to_dict()
    medianas_antiguedad = cli.groupby("tipo_ingreso")["antiguedad_laboral_meses"].median().round(0).to_dict()

    cli["ingreso_mensual"] = cli["ingreso_mensual"].fillna(cli["tipo_ingreso"].map(medianas_ingreso)).round(2)
    cli["antiguedad_laboral_meses"] = (
        cli["antiguedad_laboral_meses"]
        .fillna(cli["tipo_ingreso"].map(medianas_antiguedad))
        .round(0)
        .astype(int)
    )
    cli["edad"] = cli["edad"].astype(int)
    cli["score_crediticio"] = cli["score_crediticio"].astype(int)

    resumen = {
        "filas_iniciales": filas_iniciales,
        "duplicados_eliminados": duplicados,
        "regiones_normalizadas": regiones_normalizadas,
        "registros_fuera_de_rango_eliminados": descartados_total,
        "detalle_fuera_de_rango": {
            "edad_invalida": descartados_edad,
            "score_invalido": descartados_score,
        },
        "nulos_imputados": {
            "ingreso_mensual": nulos_ingreso,
            "antiguedad_laboral_meses": nulos_antiguedad,
            "metodo": "Mediana por tipo_ingreso (reduce sesgo por ingresos extremos en MYPE e independientes)",
            "medianas_ingreso_soles": medianas_ingreso,
            "medianas_antiguedad_meses": {k: int(v) for k, v in medianas_antiguedad.items()},
        },
        "filas_finales": len(cli),
        "tasa_retencion_pct": round(len(cli) / filas_iniciales * 100, 2),
    }
    return cli, resumen


def asignar_tramo_score(score: pd.Series) -> pd.Series:
    condiciones = [
        score < 550,
        score.between(550, 619),
        score.between(620, 699),
        score >= 700,
    ]
    etiquetas = ["<550", "550-619", "620-699", "700+"]
    return pd.Series(np.select(condiciones, etiquetas, default="620-699"), index=score.index)


def asignar_tramo_dti(dti: pd.Series) -> pd.Series:
    condiciones = [
        dti < 0.25,
        (dti >= 0.25) & (dti < 0.35),
        (dti >= 0.35) & (dti <= 0.45),
        dti > 0.45,
    ]
    etiquetas = ["<25%", "25-35%", "35-45%", ">45%"]
    return pd.Series(np.select(condiciones, etiquetas, default="25-35%"), index=dti.index)


def limpiar_prestamos_y_cosechas(
    df_pre: pd.DataFrame,
    df_cos: pd.DataFrame,
    df_cli_limpio: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame, dict, dict]:
    pre = df_pre.copy()
    filas_pre_ini = len(pre)

    dup_pre = int(pre.duplicated(subset=["id_prestamo"]).sum())
    pre = pre.drop_duplicates(subset=["id_prestamo"], keep="first").copy()

    for col in ("producto", "canal_colocacion", "estado_actual"):
        pre[col] = pre[col].astype(str).str.strip()

    fechas_std, fechas_dmy = estandarizar_fechas(pre["fecha_desembolso"])
    pre["fecha_desembolso"] = fechas_std

    valido_fecha = pre["fecha_desembolso"].notna()
    valido_monto = pre["monto_desembolsado"] > 0
    valido_cuota = pre["cuota_mensual"] > 0
    valido_tea = pre["tasa_tea_pct"].between(5, 120)
    valido_cli = pre["id_cliente"].isin(df_cli_limpio["id_cliente"])

    mascara_pre = valido_fecha & valido_monto & valido_cuota & valido_tea & valido_cli
    montos_invalidos = int((~valido_monto).sum())
    clientes_huerfanos = int((valido_monto & (~valido_cli)).sum())
    descartados_pre = int((~mascara_pre).sum())
    pre = pre.loc[mascara_pre].copy()

    # Limpieza de cosechas manteniendo integridad referencial con prestamos validos
    cos = df_cos.copy()
    filas_cos_ini = len(cos)
    dup_cos = int(cos.duplicated(subset=["id_prestamo", "mes_maduracion"]).sum())
    cos = cos.drop_duplicates(subset=["id_prestamo", "mes_maduracion"], keep="first").copy()
    mascara_cos = (
        cos["id_prestamo"].isin(pre["id_prestamo"])
        & cos["mes_maduracion"].between(1, 6)
        & (cos["saldo_pendiente"] >= 0)
        & (cos["dias_atraso"] >= 0)
    )
    descartados_cos = int((~mascara_cos).sum())
    cos = cos.loc[mascara_cos].copy()
    cos["mes_maduracion"] = cos["mes_maduracion"].astype(int)
    cos["dias_atraso"] = cos["dias_atraso"].astype(int)
    cos["saldo_pendiente"] = cos["saldo_pendiente"].round(2)

    # Cruce con cliente y ultimo saldo en cosechas para calcular variables analiticas
    cli_ref = df_cli_limpio[["id_cliente", "ingreso_mensual", "score_crediticio"]]
    pre = pre.merge(cli_ref, on="id_cliente", how="left")

    ultimo_saldo_cos = (
        cos.sort_values(["id_prestamo", "mes_maduracion"])
        .groupby("id_prestamo")["saldo_pendiente"]
        .last()
    )
    pre["saldo_cos"] = pre["id_prestamo"].map(ultimo_saldo_cos).fillna(pre["monto_desembolsado"])

    meses_trans = (
        (FECHA_CORTE.year - pre["fecha_desembolso"].dt.year) * 12
        + (FECHA_CORTE.month - pre["fecha_desembolso"].dt.month)
    )

    # Saldo actual consistente con estado y amortizacion del plazo
    saldo_amort = np.maximum(
        pre["monto_desembolsado"] * 0.08,
        pre["monto_desembolsado"] * (1.0 - np.clip(meses_trans / pre["plazo_meses"], 0.0, 0.92)),
    )
    saldo_vigente = np.where(meses_trans <= 6, pre["saldo_cos"], np.minimum(pre["saldo_cos"], saldo_amort))

    pre["saldo_actual"] = np.where(
        pre["estado_actual"] == "Cancelado",
        0.0,
        np.where(
            pre["estado_actual"].isin(["Mora 31-90d", "Castigado >90d"]),
            pre["saldo_cos"],
            saldo_vigente,
        ),
    )
    pre["saldo_actual"] = np.round(pre["saldo_actual"], 2)

    pre["ratio_cuota_ingreso"] = np.round(pre["cuota_mensual"] / pre["ingreso_mensual"], 4)
    pre["tramo_score"] = asignar_tramo_score(pre["score_crediticio"])
    pre["tramo_dti"] = asignar_tramo_dti(pre["ratio_cuota_ingreso"])
    pre["es_mora_30"] = pre["estado_actual"].isin(["Mora 31-90d", "Castigado >90d"]).astype(int)
    pre["saldo_en_riesgo"] = np.where(pre["es_mora_30"] == 1, pre["saldo_actual"], 0.0).round(2)
    pre["perdida_estimada"] = np.round(
        pre["saldo_actual"] * pre["estado_actual"].map(TASA_PROVISION), 2
    )

    pre["fecha_desembolso"] = pre["fecha_desembolso"].dt.strftime("%Y-%m-%d")
    pre = pre.drop(columns=["ingreso_mensual", "score_crediticio", "saldo_cos"])

    resumen_pre = {
        "filas_iniciales": filas_pre_ini,
        "duplicados_eliminados": dup_pre,
        "fechas_estandarizadas_desde_dmy": fechas_dmy,
        "registros_eliminados": descartados_pre,
        "detalle_eliminados": {
            "monto_no_positivo": montos_invalidos,
            "cliente_descartado_por_calidad": clientes_huerfanos,
        },
        "filas_finales": len(pre),
        "tasa_retencion_pct": round(len(pre) / filas_pre_ini * 100, 2),
    }

    resumen_cos = {
        "filas_iniciales": filas_cos_ini,
        "duplicados_eliminados": dup_cos,
        "registros_huerfanos_o_invalidos_eliminados": descartados_cos,
        "filas_finales": len(cos),
        "tasa_retencion_pct": round(len(cos) / filas_cos_ini * 100, 2),
    }

    return pre, cos, resumen_pre, resumen_cos


def cargar_sqlite(
    df_cli: pd.DataFrame,
    df_pre: pd.DataFrame,
    df_cos: pd.DataFrame,
) -> None:
    if RUTA_DB.exists():
        RUTA_DB.unlink()

    conn = sqlite3.connect(RUTA_DB)
    try:
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.executescript(
            """
            CREATE TABLE clientes (
                id_cliente TEXT PRIMARY KEY,
                edad INTEGER NOT NULL,
                region TEXT NOT NULL,
                tipo_ingreso TEXT NOT NULL,
                ingreso_mensual REAL NOT NULL,
                score_crediticio INTEGER NOT NULL,
                antiguedad_laboral_meses INTEGER NOT NULL
            );

            CREATE TABLE prestamos (
                id_prestamo TEXT PRIMARY KEY,
                id_cliente TEXT NOT NULL,
                fecha_desembolso TEXT NOT NULL,
                producto TEXT NOT NULL,
                canal_colocacion TEXT NOT NULL,
                monto_desembolsado REAL NOT NULL,
                plazo_meses INTEGER NOT NULL,
                tasa_tea_pct REAL NOT NULL,
                cuota_mensual REAL NOT NULL,
                estado_actual TEXT NOT NULL,
                saldo_actual REAL NOT NULL,
                ratio_cuota_ingreso REAL NOT NULL,
                tramo_score TEXT NOT NULL,
                tramo_dti TEXT NOT NULL,
                es_mora_30 INTEGER NOT NULL,
                saldo_en_riesgo REAL NOT NULL,
                perdida_estimada REAL NOT NULL,
                FOREIGN KEY (id_cliente) REFERENCES clientes (id_cliente)
            );

            CREATE TABLE seguimiento_cosechas (
                id_prestamo TEXT NOT NULL,
                mes_maduracion INTEGER NOT NULL,
                saldo_pendiente REAL NOT NULL,
                dias_atraso INTEGER NOT NULL,
                PRIMARY KEY (id_prestamo, mes_maduracion),
                FOREIGN KEY (id_prestamo) REFERENCES prestamos (id_prestamo)
            );
            """
        )

        df_cli.to_sql("clientes", conn, if_exists="append", index=False)
        df_pre.to_sql("prestamos", conn, if_exists="append", index=False)
        df_cos.to_sql("seguimiento_cosechas", conn, if_exists="append", index=False)

        conn.executescript(
            """
            CREATE INDEX idx_clientes_region ON clientes (region);
            CREATE INDEX idx_clientes_tipo_ingreso ON clientes (tipo_ingreso);
            CREATE INDEX idx_prestamos_cliente ON prestamos (id_cliente);
            CREATE INDEX idx_prestamos_fecha ON prestamos (fecha_desembolso);
            CREATE INDEX idx_prestamos_producto_plazo ON prestamos (producto, plazo_meses);
            CREATE INDEX idx_prestamos_canal ON prestamos (canal_colocacion);
            CREATE INDEX idx_prestamos_estado ON prestamos (estado_actual);
            CREATE INDEX idx_prestamos_score_dti ON prestamos (tramo_score, tramo_dti);
            CREATE INDEX idx_cosechas_mes ON seguimiento_cosechas (mes_maduracion);
            """
        )
        conn.commit()
        conn.execute("VACUUM;")
    finally:
        conn.close()


def main() -> None:
    RUTA_PROCESADOS.mkdir(parents=True, exist_ok=True)

    df_cli_raw = pd.read_csv(RUTA_CRUDOS / "clientes_crudos.csv")
    df_pre_raw = pd.read_csv(RUTA_CRUDOS / "prestamos_crudos.csv")
    df_cos_raw = pd.read_csv(RUTA_CRUDOS / "seguimiento_cosechas_crudo.csv")

    df_cli, res_cli = limpiar_clientes(df_cli_raw)
    df_pre, df_cos, res_pre, res_cos = limpiar_prestamos_y_cosechas(
        df_pre_raw, df_cos_raw, df_cli
    )

    df_cli.to_csv(RUTA_PROCESADOS / "clientes_limpios.csv", index=False)
    df_pre.to_csv(RUTA_PROCESADOS / "prestamos_limpios.csv", index=False)
    df_cos.to_csv(RUTA_PROCESADOS / "seguimiento_cosechas_limpio.csv", index=False)

    cargar_sqlite(df_cli, df_pre, df_cos)

    peso_db_mb = round(RUTA_DB.stat().st_size / (1024 * 1024), 2)
    control = {
        "fecha_corte": FECHA_CORTE.strftime("%Y-%m-%d"),
        "reglas_perdida_estimada_sobre_saldo": TASA_PROVISION,
        "clientes": res_cli,
        "prestamos": res_pre,
        "seguimiento_cosechas": res_cos,
        "base_sqlite": {
            "archivo": "datos/procesados/cartera_credisur.db",
            "peso_mb": peso_db_mb,
        },
    }

    with open(RUTA_PROCESADOS / "control_calidad.json", "w", encoding="utf-8") as f:
        json.dump(control, f, ensure_ascii=False, indent=2)

    print(f"Clientes limpios: {len(df_cli):,} (retencion {res_cli['tasa_retencion_pct']}%)")
    print(f"Prestamos limpios: {len(df_pre):,} (retencion {res_pre['tasa_retencion_pct']}%)")
    print(f"Seguimiento cosechas limpio: {len(df_cos):,} (retencion {res_cos['tasa_retencion_pct']}%)")
    print(f"Base SQLite creada: {RUTA_DB.name} ({peso_db_mb} MB)")


if __name__ == "__main__":
    main()
