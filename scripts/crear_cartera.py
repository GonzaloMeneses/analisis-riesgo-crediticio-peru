from pathlib import Path
import numpy as np
import pandas as pd

SEMILLA = 42
FECHA_CORTE = pd.Timestamp("2026-10-31")
FECHA_INICIO = pd.Timestamp("2024-01-01")
FECHA_CAMBIO_CANAL = pd.Timestamp("2025-07-01")

N_CLIENTES = 14000
N_PRESTAMOS = 18000

BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_CRUDOS = BASE_DIR / "datos" / "crudos"


def generar_clientes(rng: np.random.Generator) -> pd.DataFrame:
    regiones = [
        "Lima",
        "Arequipa",
        "La Libertad",
        "Piura",
        "Cusco",
        "Lambayeque",
        "Junín",
    ]
    pesos_region = [0.42, 0.14, 0.12, 0.10, 0.09, 0.07, 0.06]

    tipos_ingreso = ["Dependiente", "Independiente formal", "MYPE informal"]
    pesos_ingreso = [0.46, 0.24, 0.30]

    ids = [f"CLI-{i:05d}" for i in range(1, N_CLIENTES + 1)]
    edad = np.clip(rng.normal(37, 10.5, N_CLIENTES).round(), 21, 68).astype(int)
    region = rng.choice(regiones, size=N_CLIENTES, p=pesos_region)
    tipo_ingreso = rng.choice(tipos_ingreso, size=N_CLIENTES, p=pesos_ingreso)

    antiguedad = np.zeros(N_CLIENTES, dtype=int)
    ingreso = np.zeros(N_CLIENTES, dtype=float)
    score = np.zeros(N_CLIENTES, dtype=float)

    for idx, t_ing in enumerate(tipo_ingreso):
        if t_ing == "Dependiente":
            ant = int(np.clip(rng.gamma(3.2, 16), 4, 240))
            ing = float(np.clip(rng.lognormal(np.log(3200), 0.40), 1130, 18000))
            sc_base = 655
        elif t_ing == "Independiente formal":
            ant = int(np.clip(rng.gamma(2.8, 15), 6, 220))
            ing = float(np.clip(rng.lognormal(np.log(3750), 0.45), 1250, 22000))
            sc_base = 640
        else:
            ant = int(np.clip(rng.gamma(2.2, 13), 3, 180))
            ing = float(np.clip(rng.lognormal(np.log(2350), 0.44), 1025, 14000))
            sc_base = 595

        ajuste_reg = 10 if region[idx] in ("Lima", "Arequipa") else -5
        ajuste_ant = min(ant, 96) * 0.22
        sc = rng.normal(sc_base + ajuste_reg + ajuste_ant, 78)

        antiguedad[idx] = ant
        ingreso[idx] = round(ing, 2)
        score[idx] = int(np.clip(round(sc), 300, 850))

    return pd.DataFrame(
        {
            "id_cliente": ids,
            "edad": edad,
            "region": region,
            "tipo_ingreso": tipo_ingreso,
            "ingreso_mensual": ingreso,
            "score_crediticio": score.astype(int),
            "antiguedad_laboral_meses": antiguedad,
        }
    )


def calcular_cuota(monto: np.ndarray, tea_pct: np.ndarray, plazo: np.ndarray) -> np.ndarray:
    tem = (1.0 + tea_pct / 100.0) ** (1.0 / 12.0) - 1.0
    factor = (tem * (1.0 + tem) ** plazo) / ((1.0 + tem) ** plazo - 1.0)
    return np.round(monto * factor, 2)


def monto_desde_cuota(cuota_obj: float, tea_pct: float, plazo: int) -> float:
    tem = (1.0 + tea_pct / 100.0) ** (1.0 / 12.0) - 1.0
    factor = (tem * (1.0 + tem) ** plazo) / ((1.0 + tem) ** plazo - 1.0)
    return cuota_obj / factor


def generar_prestamos(rng: np.random.Generator, df_clientes: pd.DataFrame) -> pd.DataFrame:
    productos = ["Consumo libre", "Capital MYPE", "Compra de deuda", "Vehicular"]
    pesos_prod = [0.42, 0.30, 0.18, 0.10]

    canales = ["Agencia", "App digital", "Fuerza de ventas externa"]
    pesos_canal = [0.44, 0.31, 0.25]

    dias_totales = (FECHA_CORTE - FECHA_INICIO).days
    offsets = rng.integers(0, dias_totales + 1, size=N_PRESTAMOS)
    fechas = pd.DatetimeIndex(
        pd.to_datetime(FECHA_INICIO) + pd.to_timedelta(offsets, unit="D")
    ).sort_values()

    idx_cli = rng.integers(0, len(df_clientes), size=N_PRESTAMOS)
    cli_sel = df_clientes.iloc[idx_cli].reset_index(drop=True)

    producto = rng.choice(productos, size=N_PRESTAMOS, p=pesos_prod)
    canal = rng.choice(canales, size=N_PRESTAMOS, p=pesos_canal)

    # Clientes MYPE informal concentran mayor demanda en Capital MYPE
    mascara_mype = (cli_sel["tipo_ingreso"] == "MYPE informal") & (rng.random(N_PRESTAMOS) < 0.38)
    producto = np.where(mascara_mype, "Capital MYPE", producto)

    plazo = np.zeros(N_PRESTAMOS, dtype=int)
    monto = np.zeros(N_PRESTAMOS, dtype=float)
    tea = np.zeros(N_PRESTAMOS, dtype=float)

    scores = cli_sel["score_crediticio"].to_numpy()
    ingresos = cli_sel["ingreso_mensual"].to_numpy()

    for i in range(N_PRESTAMOS):
        prod = producto[i]
        sc = scores[i]
        ing = ingresos[i]

        # Relacion cuota/ingreso objetivo segun perfil crediticio
        if sc < 600:
            dti_obj = float(np.clip(rng.normal(0.34, 0.11), 0.12, 0.58))
        else:
            dti_obj = float(np.clip(rng.normal(0.26, 0.09), 0.10, 0.50))

        if prod == "Consumo libre":
            pl = int(rng.choice([6, 12, 18, 24, 36], p=[0.12, 0.22, 0.22, 0.26, 0.18]))
            t_base = 44.0 - (sc - 500) * 0.055 + rng.normal(0, 2.8)
            t = float(np.clip(t_base, 24.0, 62.0))
            m_raw = monto_desde_cuota(ing * dti_obj, t, pl)
            m = float(np.clip(m_raw, 1500, 32000))
        elif prod == "Capital MYPE":
            pl = int(rng.choice([6, 12, 18, 24, 36], p=[0.18, 0.34, 0.24, 0.18, 0.06]))
            t_base = 35.5 - (sc - 500) * 0.044 + rng.normal(0, 2.4)
            t = float(np.clip(t_base, 19.5, 49.0))
            m_raw = monto_desde_cuota(ing * dti_obj * 1.05, t, pl)
            m = float(np.clip(m_raw, 2500, 50000))
        elif prod == "Compra de deuda":
            pl = int(rng.choice([12, 18, 24, 36], p=[0.18, 0.26, 0.34, 0.22]))
            t_base = 27.5 - (sc - 500) * 0.036 + rng.normal(0, 2.0)
            t = float(np.clip(t_base, 16.0, 38.0))
            m_raw = monto_desde_cuota(ing * dti_obj * 0.98, t, pl)
            m = float(np.clip(m_raw, 3500, 45000))
        else:
            pl = int(rng.choice([18, 24, 36], p=[0.12, 0.36, 0.52]))
            t_base = 21.0 - (sc - 500) * 0.025 + rng.normal(0, 1.8)
            t = float(np.clip(t_base, 13.5, 29.5))
            m_raw = monto_desde_cuota(ing * dti_obj * 1.05, t, pl)
            m = float(np.clip(m_raw, 10000, 72000))

        monto[i] = round(m / 100.0) * 100.0
        plazo[i] = pl
        tea[i] = round(t, 2)

    cuota = calcular_cuota(monto, tea, plazo)
    dti = cuota / ingresos

    # Probabilidad de deterioro crediticio segun perfil, producto, plazo y canal
    logit = np.full(N_PRESTAMOS, -4.10, dtype=float)

    logit += np.where(scores < 550, 1.35, 0.0)
    logit += np.where((scores >= 550) & (scores < 600), 0.90, 0.0)
    logit += np.where((scores >= 600) & (scores < 650), 0.15, 0.0)
    logit += np.where(scores >= 700, -0.80, 0.0)

    logit += np.where(dti > 0.45, 1.30, 0.0)
    logit += np.where((dti > 0.40) & (dti <= 0.45), 0.95, 0.0)
    logit += np.where((dti > 0.35) & (dti <= 0.40), 0.35, 0.0)
    logit += np.where(dti < 0.25, -0.50, 0.0)

    # Interaccion de alto riesgo: DTI > 40% y score < 600
    alto_riesgo_combinado = (dti > 0.40) & (scores < 600)
    logit += np.where(alto_riesgo_combinado, 2.15, 0.0)

    # Diferencial por producto y plazo
    consumo_largo = (producto == "Consumo libre") & (plazo >= 24)
    consumo_corto = (producto == "Consumo libre") & (plazo < 24)
    logit += np.where(consumo_largo, 1.45, 0.0)
    logit += np.where(consumo_corto, 0.20, 0.0)
    logit += np.where(producto == "Capital MYPE", -0.45, 0.0)
    logit += np.where(producto == "Compra de deuda", -0.40, 0.0)
    logit += np.where(producto == "Vehicular", -0.75, 0.0)

    # Deterioro del canal externo a partir de julio 2025
    post_jul25 = fechas >= FECHA_CAMBIO_CANAL
    externo_post = (canal == "Fuerza de ventas externa") & post_jul25
    externo_pre = (canal == "Fuerza de ventas externa") & (~post_jul25)
    logit += np.where(externo_post, 1.55, 0.0)
    logit += np.where(externo_pre, 0.15, 0.0)
    logit += np.where(canal == "App digital", -0.05, 0.0)

    logit += np.where(cli_sel["tipo_ingreso"] == "MYPE informal", 0.25, 0.0)
    logit += np.where(cli_sel["region"].isin(["Piura", "La Libertad", "Lambayeque"]), 0.20, 0.0)

    prob_mora30 = 1.0 / (1.0 + np.exp(-logit))

    meses_transcurridos = (
        (FECHA_CORTE.year - fechas.year) * 12 + (FECHA_CORTE.month - fechas.month)
    ).to_numpy()
    factor_maduracion = np.clip((meses_transcurridos + 1) / 4.5, 0.25, 1.0)
    prob_mora30_adj = np.clip(prob_mora30 * factor_maduracion, 0.003, 0.90)

    u = rng.random(N_PRESTAMOS)
    estados = np.full(N_PRESTAMOS, "Vigente al día", dtype=object)

    es_mora30 = u < prob_mora30_adj
    prob_castigo_dado_m30 = np.where(
        meses_transcurridos >= 5, 0.42, np.where(meses_transcurridos >= 3, 0.22, 0.05)
    )
    es_castigado = es_mora30 & (rng.random(N_PRESTAMOS) < prob_castigo_dado_m30)
    es_mora31_90 = es_mora30 & (~es_castigado)

    prob_leve = np.clip(0.05 + 0.09 * prob_mora30, 0.035, 0.15)
    es_mora_leve = (~es_mora30) & (rng.random(N_PRESTAMOS) < prob_leve)

    ya_vencio = meses_transcurridos >= plazo
    prepago = (meses_transcurridos >= 6) & (rng.random(N_PRESTAMOS) < 0.08)
    es_cancelado = (~es_mora30) & (~es_mora_leve) & (ya_vencio | prepago)

    estados[es_mora_leve] = "Mora leve 1-30d"
    estados[es_mora31_90] = "Mora 31-90d"
    estados[es_castigado] = "Castigado >90d"
    estados[es_cancelado] = "Cancelado"

    return pd.DataFrame(
        {
            "id_prestamo": [f"PRE-{i:06d}" for i in range(1, N_PRESTAMOS + 1)],
            "id_cliente": cli_sel["id_cliente"].to_numpy(),
            "fecha_desembolso": fechas,
            "producto": producto,
            "canal_colocacion": canal,
            "monto_desembolsado": monto,
            "plazo_meses": plazo,
            "tasa_tea_pct": tea,
            "cuota_mensual": cuota,
            "estado_actual": estados,
        }
    )


def generar_seguimiento_cosechas(
    rng: np.random.Generator, df_prestamos: pd.DataFrame
) -> pd.DataFrame:
    fechas = pd.to_datetime(df_prestamos["fecha_desembolso"])
    meses_disp = (
        (FECHA_CORTE.year - fechas.dt.year) * 12 + (FECHA_CORTE.month - fechas.dt.month)
    ).to_numpy()
    max_mes = np.clip(meses_disp, 1, 6)

    ids = df_prestamos["id_prestamo"].to_numpy()
    montos = df_prestamos["monto_desembolsado"].to_numpy()
    plazos = df_prestamos["plazo_meses"].to_numpy()
    estados = df_prestamos["estado_actual"].to_numpy()
    canales = df_prestamos["canal_colocacion"].to_numpy()
    post_jul25 = (fechas >= FECHA_CAMBIO_CANAL).to_numpy()

    total_filas = int(max_mes.sum())
    out_id = np.empty(total_filas, dtype=object)
    out_mes = np.empty(total_filas, dtype=np.int8)
    out_saldo = np.empty(total_filas, dtype=np.float64)
    out_atraso = np.empty(total_filas, dtype=np.int16)

    pos = 0
    for i in range(len(df_prestamos)):
        n_m = int(max_mes[i])
        m_ini = montos[i]
        pl = plazos[i]
        est = estados[i]
        es_ext_post = (canales[i] == "Fuerza de ventas externa") and bool(post_jul25[i])

        if est in ("Mora 31-90d", "Castigado >90d"):
            if es_ext_post:
                mes_inicio_mora = int(rng.choice([1, 2, 3], p=[0.35, 0.45, 0.20]))
            else:
                mes_inicio_mora = int(rng.choice([1, 2, 3, 4, 5], p=[0.08, 0.16, 0.28, 0.28, 0.20]))
            base_incumpl = True
        elif est == "Mora leve 1-30d":
            mes_inicio_mora = int(rng.integers(2, 7))
            base_incumpl = False
        else:
            mes_inicio_mora = 99
            base_incumpl = False

        saldo = m_ini
        atraso = 0
        amort_mensual = m_ini / pl

        for mes in range(1, n_m + 1):
            if base_incumpl:
                if mes < mes_inicio_mora:
                    saldo = max(0.0, saldo - amort_mensual * rng.uniform(0.85, 1.0))
                    atraso = int(rng.choice([0, 0, 0, 5, 12]))
                elif mes == mes_inicio_mora:
                    atraso = int(rng.integers(14, 34))
                else:
                    salto = int(rng.integers(22, 32))
                    atraso = min(180, atraso + salto)
            elif est == "Mora leve 1-30d":
                saldo = max(0.0, saldo - amort_mensual * rng.uniform(0.75, 0.95))
                if mes >= mes_inicio_mora:
                    atraso = int(rng.integers(4, 28))
                else:
                    atraso = int(rng.choice([0, 0, 0, 4, 9]))
            else:
                saldo = max(0.0, saldo - amort_mensual * rng.uniform(0.90, 1.08))
                if rng.random() < 0.04:
                    atraso = int(rng.integers(1, 14))
                else:
                    atraso = 0

            out_id[pos] = ids[i]
            out_mes[pos] = mes
            out_saldo[pos] = round(saldo, 2)
            out_atraso[pos] = atraso
            pos += 1

    return pd.DataFrame(
        {
            "id_prestamo": out_id,
            "mes_maduracion": out_mes,
            "saldo_pendiente": out_saldo,
            "dias_atraso": out_atraso,
        }
    )


def aplicar_variaciones_captura(
    rng: np.random.Generator,
    df_clientes: pd.DataFrame,
    df_prestamos: pd.DataFrame,
) -> tuple[pd.DataFrame, pd.DataFrame]:
    cli = df_clientes.copy()
    pre = df_prestamos.copy()

    n_cli = len(cli)
    idx_nulo_ing = rng.choice(n_cli, size=int(n_cli * 0.025), replace=False)
    idx_nulo_ant = rng.choice(n_cli, size=int(n_cli * 0.025), replace=False)
    cli.loc[idx_nulo_ing, "ingreso_mensual"] = np.nan
    cli.loc[idx_nulo_ant, "antiguedad_laboral_meses"] = np.nan

    variantes_region = {
        "Lima": ["lima ", "LIMA", "Lima ", " lima"],
        "Arequipa": ["arequipa", "AREQUIPA", "Arequipa "],
        "La Libertad": ["La libertad", "LA LIBERTAD", "la libertad "],
        "Piura": ["piura", "PIURA ", "Piura "],
        "Cusco": ["cusco", "CUSCO", "Cusco "],
        "Lambayeque": ["lambayeque", "LAMBAYEQUE"],
        "Junín": ["Junin", "JUNIN", "junin "],
    }
    idx_reg = rng.choice(n_cli, size=int(n_cli * 0.08), replace=False)
    for idx in idx_reg:
        orig = cli.at[idx, "region"]
        cli.at[idx, "region"] = rng.choice(variantes_region[orig])

    idx_edad_err = rng.choice(n_cli, size=int(n_cli * 0.002), replace=False)
    cli.loc[idx_edad_err, "edad"] = rng.choice([14, 16, 108, 125, -5], size=len(idx_edad_err))

    idx_score_err = rng.choice(n_cli, size=int(n_cli * 0.002), replace=False)
    cli.loc[idx_score_err, "score_crediticio"] = rng.choice([180, 240, 890, 950, 999], size=len(idx_score_err))

    n_pre = len(pre)
    idx_monto_err = rng.choice(n_pre, size=int(n_pre * 0.004), replace=False)
    pre.loc[idx_monto_err, "monto_desembolsado"] = -np.abs(pre.loc[idx_monto_err, "monto_desembolsado"])

    fechas_dt = pd.to_datetime(pre["fecha_desembolso"])
    mascara_dmy = rng.random(n_pre) < 0.28
    fechas_str = np.where(
        mascara_dmy,
        fechas_dt.dt.strftime("%d-%m-%Y"),
        fechas_dt.dt.strftime("%Y-%m-%d"),
    )
    pre["fecha_desembolso"] = fechas_str

    n_dup = int(n_pre * 0.02)
    duplicados = pre.sample(n=n_dup, random_state=SEMILLA)
    pre = pd.concat([pre, duplicados], ignore_index=True)

    return cli, pre


def main() -> None:
    RUTA_CRUDOS.mkdir(parents=True, exist_ok=True)
    rng = np.random.default_rng(SEMILLA)

    df_clientes_base = generar_clientes(rng)
    df_prestamos_base = generar_prestamos(rng, df_clientes_base)
    df_cosechas = generar_seguimiento_cosechas(rng, df_prestamos_base)

    df_clientes, df_prestamos = aplicar_variaciones_captura(
        rng, df_clientes_base, df_prestamos_base
    )

    df_clientes.to_csv(RUTA_CRUDOS / "clientes_crudos.csv", index=False)
    df_prestamos.to_csv(RUTA_CRUDOS / "prestamos_crudos.csv", index=False)
    df_cosechas.to_csv(RUTA_CRUDOS / "seguimiento_cosechas_crudo.csv", index=False)

    print(f"clientes_crudos.csv: {len(df_clientes):,} filas")
    print(f"prestamos_crudos.csv: {len(df_prestamos):,} filas")
    print(f"seguimiento_cosechas_crudo.csv: {len(df_cosechas):,} filas")


if __name__ == "__main__":
    main()
