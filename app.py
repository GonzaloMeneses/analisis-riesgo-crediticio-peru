import sqlite3
from pathlib import Path
import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots
import streamlit as st

BASE_DIR = Path(__file__).resolve().parent
RUTA_DB = BASE_DIR / "datos" / "procesados" / "cartera_credisur.db"

COLOR_PRIMARIO = "#0F766E"
COLOR_SECUNDARIO = "#334155"
COLOR_ALERTA = "#B91C1C"
COLOR_AMBAR = "#D97706"
COLOR_SUAVE = "#94A3B8"
COLOR_TEXTO = "#1E293B"
COLOR_GRILLA = "#E2E8F0"

MESES_ES = {
    1: "Ene",
    2: "Feb",
    3: "Mar",
    4: "Abr",
    5: "May",
    6: "Jun",
    7: "Jul",
    8: "Ago",
    9: "Sep",
    10: "Oct",
    11: "Nov",
    12: "Dic",
}

ORDEN_SCORE = ["<550", "550-619", "620-699", "700+"]
ORDEN_DTI = ["<25%", "25-35%", "35-45%", ">45%"]

st.set_page_config(
    page_title="CrediSur | Riesgo Crediticio",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
    <style>
        .block-container {
            padding-top: 1.4rem;
            padding-bottom: 2rem;
        }
        div[data-testid="stMetric"] {
            background-color: #F8FAFC;
            border: 1px solid #E2E8F0;
            border-radius: 8px;
            padding: 14px 16px;
        }
        div[data-testid="stMetricLabel"] p {
            font-size: 0.85rem;
            color: #475569;
            font-weight: 600;
        }
        div[data-testid="stMetricValue"] {
            font-size: 1.55rem;
            color: #0F172A;
        }
        .caja-conclusiones {
            background-color: #F8FAFC;
            border-left: 4px solid #0F766E;
            border-top: 1px solid #E2E8F0;
            border-right: 1px solid #E2E8F0;
            border-bottom: 1px solid #E2E8F0;
            border-radius: 6px;
            padding: 16px 20px;
            margin-top: 10px;
        }
        .caja-conclusiones h4 {
            margin-top: 0;
            margin-bottom: 10px;
            color: #0F172A;
            font-size: 1.02rem;
        }
        .caja-conclusiones li {
            margin-bottom: 8px;
            color: #1E293B;
            line-height: 1.5;
            font-size: 0.94rem;
        }
        .subtitulo-encabezado {
            color: #475569;
            font-size: 0.95rem;
            margin-top: -10px;
            margin-bottom: 16px;
        }
    </style>
    """,
    unsafe_allow_html=True,
)


def fmt_soles(valor: float) -> str:
    return f"S/ {valor:,.0f}"


def fmt_soles_millones(valor: float) -> str:
    return f"S/ {valor / 1_000_000:,.2f} M"


@st.cache_data
def cargar_datos() -> tuple[pd.DataFrame, pd.DataFrame]:
    conn = sqlite3.connect(RUTA_DB)
    try:
        df_pre = pd.read_sql_query(
            """
            SELECT
                p.id_prestamo,
                p.id_cliente,
                p.fecha_desembolso,
                p.producto,
                p.canal_colocacion,
                p.monto_desembolsado,
                p.plazo_meses,
                p.tasa_tea_pct,
                p.cuota_mensual,
                p.estado_actual,
                p.saldo_actual,
                p.ratio_cuota_ingreso,
                p.tramo_score,
                p.tramo_dti,
                p.es_mora_30,
                p.saldo_en_riesgo,
                p.perdida_estimada,
                c.edad,
                c.region,
                c.tipo_ingreso,
                c.ingreso_mensual,
                c.score_crediticio,
                c.antiguedad_laboral_meses
            FROM prestamos p
            INNER JOIN clientes c ON p.id_cliente = c.id_cliente
            """,
            conn,
        )
        df_cos = pd.read_sql_query(
            """
            SELECT
                s.id_prestamo,
                s.mes_maduracion,
                s.saldo_pendiente,
                s.dias_atraso
            FROM seguimiento_cosechas s
            """,
            conn,
        )
    finally:
        conn.close()

    df_pre["fecha_desembolso"] = pd.to_datetime(df_pre["fecha_desembolso"])
    df_pre["anio"] = df_pre["fecha_desembolso"].dt.year
    df_pre["anio_mes"] = df_pre["fecha_desembolso"].dt.to_period("M").astype(str)
    df_pre["trimestre"] = (
        df_pre["fecha_desembolso"].dt.year.astype(str)
        + "-T"
        + df_pre["fecha_desembolso"].dt.quarter.astype(str)
    )
    return df_pre, df_cos


def etiqueta_mes_es(anio_mes: str) -> str:
    anio, mes = anio_mes.split("-")
    return f"{MESES_ES[int(mes)]} {anio}"


def grafico_evolucion_mensual(df: pd.DataFrame) -> go.Figure:
    mensual = (
        df.groupby("anio_mes", as_index=False)
        .agg(
            monto=("monto_desembolsado", "sum"),
            riesgo=("saldo_en_riesgo", "sum"),
            creditos=("id_prestamo", "count"),
            mora_cnt=("es_mora_30", "sum"),
        )
        .sort_values("anio_mes")
    )
    mensual["mora_saldo_pct"] = np.where(
        mensual["monto"] > 0, mensual["riesgo"] / mensual["monto"] * 100, 0.0
    )
    mensual["etiqueta"] = mensual["anio_mes"].map(etiqueta_mes_es)
    mensual["monto_texto"] = mensual["monto"].map(fmt_soles)

    # Marcas del eje X cada 3 meses (Ene, Abr, Jul, Oct) para evitar superposicion
    indices_tick = [
        i for i, am in enumerate(mensual["anio_mes"]) if int(am.split("-")[1]) in (1, 4, 7, 10)
    ]
    if not indices_tick:
        indices_tick = list(range(0, len(mensual), max(1, len(mensual) // 6)))
    tickvals = [mensual["etiqueta"].iloc[i] for i in indices_tick]

    fig = make_subplots(specs=[[{"secondary_y": True}]])
    fig.add_trace(
        go.Bar(
            x=mensual["etiqueta"],
            y=mensual["monto"] / 1_000_000,
            name="Monto desembolsado (S/ millones)",
            marker_color="rgba(15, 118, 110, 0.72)",
            customdata=np.stack([mensual["monto_texto"], mensual["creditos"]], axis=-1),
            hovertemplate="<b>%{x}</b><br>Desembolso: %{customdata[0]}<br>Créditos: %{customdata[1]:,}<extra></extra>",
        ),
        secondary_y=False,
    )
    fig.add_trace(
        go.Scatter(
            x=mensual["etiqueta"],
            y=mensual["mora_saldo_pct"],
            name="Mora 30+ sobre cartera (%)",
            mode="lines+markers",
            line=dict(color=COLOR_ALERTA, width=2.5),
            marker=dict(size=6, color=COLOR_ALERTA),
            hovertemplate="<b>%{x}</b><br>Mora 30+ (saldo): %{y:.2f}%<extra></extra>",
        ),
        secondary_y=True,
    )

    max_monto_m = float((mensual["monto"] / 1_000_000).max()) if len(mensual) else 1.0
    max_mora = float(mensual["mora_saldo_pct"].max()) if len(mensual) else 10.0

    fig.update_layout(
        height=390,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.06,
            xanchor="left",
            x=0.0,
            bgcolor="rgba(255,255,255,0)",
        ),
        margin=dict(l=55, r=55, t=55, b=50),
        hovermode="x unified",
    )
    fig.update_xaxes(
        tickmode="array",
        tickvals=tickvals,
        ticktext=tickvals,
        showgrid=False,
        linecolor=COLOR_GRILLA,
    )
    fig.update_yaxes(
        title_text="Desembolsos (S/ millones)",
        range=[0, max_monto_m * 1.25],
        gridcolor=COLOR_GRILLA,
        zeroline=False,
        secondary_y=False,
    )
    fig.update_yaxes(
        title_text="Mora 30+ (%)",
        range=[0, max(max_mora * 1.30, 5.0)],
        showgrid=False,
        ticksuffix="%",
        secondary_y=True,
    )
    return fig


def grafico_barras_mora(df: pd.DataFrame, columna: str, color_destacado: str) -> go.Figure:
    res = (
        df.groupby(columna, as_index=False)
        .agg(
            monto=("monto_desembolsado", "sum"),
            riesgo=("saldo_en_riesgo", "sum"),
            creditos=("id_prestamo", "count"),
            mora_cnt=("es_mora_30", "sum"),
        )
    )
    res["mora_saldo_pct"] = np.where(res["monto"] > 0, res["riesgo"] / res["monto"] * 100, 0.0)
    res["mora_cnt_pct"] = np.where(res["creditos"] > 0, res["mora_cnt"] / res["creditos"] * 100, 0.0)
    res = res.sort_values("mora_saldo_pct", ascending=True)
    res["riesgo_fmt"] = res["riesgo"].map(fmt_soles)
    res["monto_fmt"] = res["monto"].map(fmt_soles)

    max_val = float(res["mora_saldo_pct"].max()) if len(res) else 10.0
    colores = [
        color_destacado if v == max_val else COLOR_PRIMARIO for v in res["mora_saldo_pct"]
    ]

    fig = go.Figure(
        go.Bar(
            x=res["mora_saldo_pct"],
            y=res[columna],
            orientation="h",
            marker_color=colores,
            text=[f"{v:.2f}%" for v in res["mora_saldo_pct"]],
            textposition="outside",
            textfont=dict(color=COLOR_TEXTO, size=12),
            cliponaxis=False,
            customdata=np.stack(
                [res["mora_cnt_pct"], res["riesgo_fmt"], res["monto_fmt"], res["creditos"]],
                axis=-1,
            ),
            hovertemplate=(
                "<b>%{y}</b><br>"
                "Mora 30+ (saldo): %{x:.2f}%<br>"
                "Mora 30+ (créditos): %{customdata[0]:.2f}%<br>"
                "Cartera en riesgo: %{customdata[1]}<br>"
                "Desembolsado: %{customdata[2]} (%{customdata[3]:,} créditos)"
                "<extra></extra>"
            ),
        )
    )
    fig.update_layout(
        height=310,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        margin=dict(l=20, r=65, t=20, b=40),
        showlegend=False,
    )
    fig.update_xaxes(
        title_text="Mora 30+ sobre cartera (%)",
        range=[0, max(max_val * 1.28, 4.0)],
        gridcolor=COLOR_GRILLA,
        ticksuffix="%",
    )
    fig.update_yaxes(showgrid=False, automargin=True)
    return fig


def grafico_heatmap_cosechas(df_pre: pd.DataFrame, df_cos: pd.DataFrame) -> go.Figure:
    cos_fil = df_cos.merge(
        df_pre[["id_prestamo", "trimestre"]], on="id_prestamo", how="inner"
    )
    cos_fil["atraso_30"] = (cos_fil["dias_atraso"] > 30).astype(float)

    piv_tasa = (
        cos_fil.pivot_table(
            index="trimestre", columns="mes_maduracion", values="atraso_30", aggfunc="mean"
        )
        .reindex(columns=[1, 2, 3, 4, 5, 6])
        .mul(100)
    )
    piv_n = (
        cos_fil.pivot_table(
            index="trimestre", columns="mes_maduracion", values="id_prestamo", aggfunc="count"
        )
        .reindex(index=piv_tasa.index, columns=[1, 2, 3, 4, 5, 6])
    )

    x_labels = [f"Mes {m}" for m in [1, 2, 3, 4, 5, 6]]
    y_labels = list(piv_tasa.index)
    z_vals = piv_tasa.to_numpy()
    z_max = float(np.nanmax(z_vals)) if np.isfinite(z_vals).any() else 15.0

    custom_n = np.where(np.isnan(piv_n.to_numpy()), 0, piv_n.to_numpy()).astype(int)

    fig = go.Figure(
        go.Heatmap(
            z=z_vals,
            x=x_labels,
            y=y_labels,
            colorscale=[
                [0.0, "#F8FAFC"],
                [0.25, "#FEF3C7"],
                [0.55, "#FDBA74"],
                [0.80, "#EA580C"],
                [1.0, "#991B1B"],
            ],
            zmin=0,
            zmax=max(z_max, 5.0),
            xgap=2,
            ygap=2,
            customdata=custom_n,
            hovertemplate=(
                "<b>Cohorte %{y} | %{x}</b><br>"
                "Atraso > 30 días: %{z:.2f}%<br>"
                "Créditos observados: %{customdata:,}<extra></extra>"
            ),
            colorbar=dict(
                title=dict(text="Atraso > 30d (%)", side="right"),
                ticksuffix="%",
                len=0.92,
                x=1.02,
            ),
        )
    )

    anotaciones = []
    umbral_texto = max(z_max, 5.0) * 0.56
    for i, y_val in enumerate(y_labels):
        for j, x_val in enumerate(x_labels):
            val = z_vals[i, j]
            if np.isnan(val):
                continue
            color_txt = "#FFFFFF" if val >= umbral_texto else "#0F172A"
            anotaciones.append(
                dict(
                    x=x_val,
                    y=y_val,
                    text=f"{val:.1f}%",
                    showarrow=False,
                    font=dict(color=color_txt, size=11, family="sans-serif"),
                )
            )

    fig.update_layout(
        height=max(360, 34 * len(y_labels) + 100),
        annotations=anotaciones,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        margin=dict(l=80, r=90, t=20, b=50),
    )
    fig.update_xaxes(title_text="Mes de maduración desde el desembolso", side="bottom")
    fig.update_yaxes(title_text="Trimestre de origen", autorange="reversed")
    return fig


def grafico_heatmap_score_dti(df: pd.DataFrame) -> go.Figure:
    piv_mora = (
        df.pivot_table(
            index="tramo_score", columns="tramo_dti", values="es_mora_30", aggfunc="mean"
        )
        .reindex(index=ORDEN_SCORE, columns=ORDEN_DTI)
        .mul(100)
    )
    piv_cnt = (
        df.pivot_table(
            index="tramo_score", columns="tramo_dti", values="id_prestamo", aggfunc="count"
        )
        .reindex(index=ORDEN_SCORE, columns=ORDEN_DTI)
        .fillna(0)
        .astype(int)
    )
    piv_riesgo = (
        df.pivot_table(
            index="tramo_score", columns="tramo_dti", values="saldo_en_riesgo", aggfunc="sum"
        )
        .reindex(index=ORDEN_SCORE, columns=ORDEN_DTI)
        .fillna(0.0)
    )

    z_vals = piv_mora.to_numpy()
    z_max = float(np.nanmax(z_vals)) if np.isfinite(z_vals).any() else 60.0

    riesgo_fmt = np.empty(piv_riesgo.shape, dtype=object)
    for i in range(piv_riesgo.shape[0]):
        for j in range(piv_riesgo.shape[1]):
            riesgo_fmt[i, j] = fmt_soles(piv_riesgo.iloc[i, j])

    customdata = np.stack([piv_cnt.to_numpy(), riesgo_fmt], axis=-1)

    fig = go.Figure(
        go.Heatmap(
            z=z_vals,
            x=ORDEN_DTI,
            y=ORDEN_SCORE,
            colorscale=[
                [0.0, "#F0FDFA"],
                [0.20, "#FEF3C7"],
                [0.50, "#FB923C"],
                [0.78, "#DC2626"],
                [1.0, "#7F1D1D"],
            ],
            zmin=0,
            zmax=max(z_max, 10.0),
            xgap=3,
            ygap=3,
            customdata=customdata,
            hovertemplate=(
                "<b>Score %{y} | DTI %{x}</b><br>"
                "Mora 30+ (créditos): %{z:.2f}%<br>"
                "Créditos: %{customdata[0]:,}<br>"
                "Cartera en riesgo: %{customdata[1]}<extra></extra>"
            ),
            colorbar=dict(
                title=dict(text="Mora 30+ (%)", side="right"),
                ticksuffix="%",
                len=0.90,
                x=1.02,
            ),
        )
    )

    anotaciones = []
    umbral_texto = max(z_max, 10.0) * 0.45
    for i, sc in enumerate(ORDEN_SCORE):
        for j, dt in enumerate(ORDEN_DTI):
            val = z_vals[i, j]
            cnt = int(piv_cnt.iloc[i, j])
            if np.isnan(val) or cnt == 0:
                txt = "Sin datos"
                color_txt = "#64748B"
            else:
                txt = f"<b>{val:.1f}%</b><br>(n={cnt:,})"
                color_txt = "#FFFFFF" if val >= umbral_texto else "#0F172A"
            anotaciones.append(
                dict(
                    x=dt,
                    y=sc,
                    text=txt,
                    showarrow=False,
                    font=dict(color=color_txt, size=11),
                )
            )

    fig.update_layout(
        height=390,
        annotations=anotaciones,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        margin=dict(l=85, r=90, t=20, b=55),
    )
    fig.update_xaxes(title_text="Relación cuota / ingreso mensual (DTI)")
    fig.update_yaxes(title_text="Tramo de score crediticio")
    return fig


def grafico_comparacion_simulador(
    mora_act: float,
    mora_sim: float,
    perdida_pct_act: float,
    perdida_pct_sim: float,
    riesgo_act: float,
    riesgo_sim: float,
    perdida_act: float,
    perdida_sim: float,
) -> tuple[go.Figure, go.Figure]:
    # Grafico izquierdo: tasas porcentuales
    categorias_pct = ["Mora 30+ sobre cartera", "Pérdida sobre desembolso"]
    vals_act_pct = [mora_act, perdida_pct_act]
    vals_sim_pct = [mora_sim, perdida_pct_sim]
    max_pct = max(vals_act_pct + vals_sim_pct + [5.0])

    fig_pct = go.Figure()
    fig_pct.add_trace(
        go.Bar(
            name="Situación actual",
            x=categorias_pct,
            y=vals_act_pct,
            marker_color=COLOR_SUAVE,
            text=[f"{v:.2f}%" for v in vals_act_pct],
            textposition="outside",
            textfont=dict(color=COLOR_TEXTO, size=12),
            cliponaxis=False,
        )
    )
    fig_pct.add_trace(
        go.Bar(
            name="Política simulada",
            x=categorias_pct,
            y=vals_sim_pct,
            marker_color=COLOR_PRIMARIO,
            text=[f"{v:.2f}%" for v in vals_sim_pct],
            textposition="outside",
            textfont=dict(color=COLOR_TEXTO, size=12),
            cliponaxis=False,
        )
    )
    fig_pct.update_layout(
        barmode="group",
        height=350,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.05,
            xanchor="left",
            x=0.0,
        ),
        margin=dict(l=45, r=20, t=55, b=45),
    )
    fig_pct.update_yaxes(
        title_text="Porcentaje (%)",
        range=[0, max_pct * 1.28],
        gridcolor=COLOR_GRILLA,
        ticksuffix="%",
    )
    fig_pct.update_xaxes(showgrid=False)

    # Grafico derecho: montos en millones de soles
    categorias_s = ["Cartera en riesgo", "Pérdida estimada"]
    vals_act_s = [riesgo_act / 1_000_000, perdida_act / 1_000_000]
    vals_sim_s = [riesgo_sim / 1_000_000, perdida_sim / 1_000_000]
    max_s = max(vals_act_s + vals_sim_s + [1.0])

    fig_soles = go.Figure()
    fig_soles.add_trace(
        go.Bar(
            name="Situación actual",
            x=categorias_s,
            y=vals_act_s,
            marker_color=COLOR_SUAVE,
            text=[f"S/ {v:,.2f} M" for v in vals_act_s],
            textposition="outside",
            textfont=dict(color=COLOR_TEXTO, size=12),
            cliponaxis=False,
            customdata=[fmt_soles(riesgo_act), fmt_soles(perdida_act)],
            hovertemplate="<b>%{x}</b><br>Actual: %{customdata}<extra></extra>",
        )
    )
    fig_soles.add_trace(
        go.Bar(
            name="Política simulada",
            x=categorias_s,
            y=vals_sim_s,
            marker_color=COLOR_PRIMARIO,
            text=[f"S/ {v:,.2f} M" for v in vals_sim_s],
            textposition="outside",
            textfont=dict(color=COLOR_TEXTO, size=12),
            cliponaxis=False,
            customdata=[fmt_soles(riesgo_sim), fmt_soles(perdida_sim)],
            hovertemplate="<b>%{x}</b><br>Simulada: %{customdata}<extra></extra>",
        )
    )
    fig_soles.update_layout(
        barmode="group",
        height=350,
        plot_bgcolor="#FFFFFF",
        paper_bgcolor="#FFFFFF",
        font=dict(color=COLOR_TEXTO, size=12),
        legend=dict(
            orientation="h",
            yanchor="bottom",
            y=1.05,
            xanchor="left",
            x=0.0,
        ),
        margin=dict(l=55, r=20, t=55, b=45),
    )
    fig_soles.update_yaxes(
        title_text="Millones de soles (S/)",
        range=[0, max_s * 1.28],
        gridcolor=COLOR_GRILLA,
        tickprefix="S/ ",
    )
    fig_soles.update_xaxes(showgrid=False)

    return fig_pct, fig_soles


def construir_conclusiones(df: pd.DataFrame) -> list[str]:
    conclusiones = []

    # Hallazgo 1: Concentracion en score < 600 y DTI > 40%
    mascara_alto = (df["score_crediticio"] < 600) & (df["ratio_cuota_ingreso"] > 0.40)
    total_mora = int(df["es_mora_30"].sum())
    if total_mora > 0 and mascara_alto.any():
        share_cred = mascara_alto.mean() * 100
        share_mora = df.loc[mascara_alto, "es_mora_30"].sum() / total_mora * 100
        mora_seg = df.loc[mascara_alto, "es_mora_30"].mean() * 100
        conclusiones.append(
            f"Los clientes con score menor a 600 y cuota/ingreso superior a 40% representan "
            f"{share_cred:.1f}% de los desembolsos, pero acumulan {share_mora:.1f}% de los casos "
            f"en mora 30+ (tasa de {mora_seg:.1f}%). Acción sugerida: fijar un tope máximo de DTI "
            f"de 35% para solicitantes por debajo de 600 puntos."
        )
    else:
        conclusiones.append(
            "La selección actual no registra concentración simultánea de score menor a 600 y "
            "DTI mayor a 40%. Acción sugerida: mantener el monitoreo mensual de alertas tempranas "
            "por tramo de endeudamiento."
        )

    # Hallazgo 2: Canal de mayor riesgo
    res_canal = (
        df.groupby("canal_colocacion", as_index=False)
        .agg(monto=("monto_desembolsado", "sum"), riesgo=("saldo_en_riesgo", "sum"))
    )
    res_canal["mora_pct"] = np.where(
        res_canal["monto"] > 0, res_canal["riesgo"] / res_canal["monto"] * 100, 0.0
    )
    peor_canal = res_canal.sort_values("mora_pct", ascending=False).iloc[0]
    conclusiones.append(
        f"El canal con mayor deterioro es {peor_canal['canal_colocacion']} con {peor_canal['mora_pct']:.2f}% "
        f"de mora 30+ sobre cartera ({fmt_soles(peor_canal['riesgo'])} en riesgo). Acción sugerida: "
        f"auditar la verificación de ingresos y ajustar el esquema de comisiones por cobranza a 90 días."
    )

    # Hallazgo 3: Producto y plazo critico
    res_pp = (
        df.groupby(["producto", "plazo_meses"], as_index=False)
        .agg(
            creditos=("id_prestamo", "count"),
            monto=("monto_desembolsado", "sum"),
            riesgo=("saldo_en_riesgo", "sum"),
        )
    )
    res_pp = res_pp[res_pp["creditos"] >= 20] if (res_pp["creditos"] >= 20).any() else res_pp
    res_pp["mora_pct"] = np.where(
        res_pp["monto"] > 0, res_pp["riesgo"] / res_pp["monto"] * 100, 0.0
    )
    peor_pp = res_pp.sort_values("mora_pct", ascending=False).iloc[0]
    conclusiones.append(
        f"El segmento de mayor morosidad por producto y plazo es {peor_pp['producto']} a "
        f"{int(peor_pp['plazo_meses'])} meses, con {peor_pp['mora_pct']:.2f}% sobre cartera "
        f"({fmt_soles(peor_pp['riesgo'])} en riesgo). Acción sugerida: limitar el plazo máximo "
        f"a 18 meses para clientes de score medio-bajo y derivar saldos mayores hacia Compra de deuda."
    )
    return conclusiones


def main() -> None:
    df_pre, df_cos = cargar_datos()

    st.title("CrediSur: Seguimiento de Riesgo Crediticio")
    st.markdown(
        '<p class="subtitulo-encabezado">'
        "Cartera de créditos de consumo y capital de trabajo MYPE en Perú (enero 2024 a octubre 2026, montos en soles S/)"
        "</p>",
        unsafe_allow_html=True,
    )

    st.sidebar.header("Filtros de cartera")
    anios_disp = sorted(df_pre["anio"].unique().tolist())
    productos_disp = sorted(df_pre["producto"].unique().tolist())
    canales_disp = sorted(df_pre["canal_colocacion"].unique().tolist())
    regiones_disp = sorted(df_pre["region"].unique().tolist())

    anios_sel = st.sidebar.multiselect("Año de desembolso", anios_disp, default=anios_disp)
    productos_sel = st.sidebar.multiselect("Producto", productos_disp, default=productos_disp)
    canales_sel = st.sidebar.multiselect("Canal de colocación", canales_disp, default=canales_disp)
    regiones_sel = st.sidebar.multiselect("Región", regiones_disp, default=regiones_disp)

    df_fil = df_pre[
        df_pre["anio"].isin(anios_sel)
        & df_pre["producto"].isin(productos_sel)
        & df_pre["canal_colocacion"].isin(canales_sel)
        & df_pre["region"].isin(regiones_sel)
    ].copy()

    if df_fil.empty:
        st.warning("No existen créditos para la combinación de filtros seleccionada. Ajusta los criterios en la barra lateral.")
        st.stop()

    st.sidebar.markdown("---")
    st.sidebar.caption(
        f"Créditos visibles: {len(df_fil):,} de {len(df_pre):,} ({len(df_fil) / len(df_pre) * 100:.1f}%)"
    )

    tab1, tab2, tab3 = st.tabs(
        [
            "Panorama de cartera",
            "Cosechas y mapa de riesgo",
            "Simulador de política crediticia",
        ]
    )

    with tab1:
        monto_total = float(df_fil["monto_desembolsado"].sum())
        riesgo_total = float(df_fil["saldo_en_riesgo"].sum())
        mora_saldo_pct = (riesgo_total / monto_total * 100) if monto_total > 0 else 0.0
        mora_cnt_pct = float(df_fil["es_mora_30"].mean() * 100)
        score_prom = float(df_fil["score_crediticio"].mean())

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Monto desembolsado", fmt_soles(monto_total), f"{len(df_fil):,} créditos")
        c2.metric("Mora 30+ sobre cartera", f"{mora_saldo_pct:.2f}%", f"{mora_cnt_pct:.2f}% por créditos", delta_color="off")
        c3.metric("Cartera en riesgo", fmt_soles(riesgo_total), f"Pérdida est.: {fmt_soles_millones(df_fil['perdida_estimada'].sum())}", delta_color="off")
        c4.metric("Score promedio", f"{score_prom:.1f}", "Escala 300 a 850", delta_color="off")

        st.markdown("#### Evolución mensual de desembolsos y mora 30+")
        st.plotly_chart(grafico_evolucion_mensual(df_fil), width="stretch")

        col_izq, col_der = st.columns(2)
        with col_izq:
            st.markdown("#### Mora 30+ por canal de colocación")
            st.plotly_chart(
                grafico_barras_mora(df_fil, "canal_colocacion", COLOR_ALERTA),
                width="stretch",
            )
        with col_der:
            st.markdown("#### Mora 30+ por producto")
            st.plotly_chart(
                grafico_barras_mora(df_fil, "producto", COLOR_AMBAR),
                width="stretch",
            )

        conclusiones = construir_conclusiones(df_fil)
        items_html = "".join(f"<li>{texto}</li>" for texto in conclusiones)
        st.markdown(
            f"""
            <div class="caja-conclusiones">
                <h4>Conclusiones y acciones recomendadas para el área de Riesgos</h4>
                <ul>{items_html}</ul>
            </div>
            """,
            unsafe_allow_html=True,
        )

    with tab2:
        st.markdown("#### Análisis de cosechas: porcentaje con atraso mayor a 30 días (meses 1 a 6)")
        st.caption(
            "Cada fila agrupa los créditos originados en un trimestre y muestra qué porcentaje supera 30 días de atraso conforme maduran."
        )
        st.plotly_chart(grafico_heatmap_cosechas(df_fil, df_cos), width="stretch")

        st.markdown("#### Matriz de riesgo: tramo de score vs relación cuota/ingreso (DTI)")
        st.caption(
            "Porcentaje de créditos en mora mayor a 30 días y volumen de desembolsos en cada cruce de perfil."
        )
        st.plotly_chart(grafico_heatmap_score_dti(df_fil), width="stretch")

    with tab3:
        st.markdown("#### Reglas de originación propuestas")
        col_s1, col_s2, col_s3 = st.columns([1, 1, 1.2])
        with col_s1:
            score_min = st.slider(
                "Score mínimo exigido",
                min_value=450,
                max_value=720,
                value=580,
                step=10,
            )
        with col_s2:
            dti_max_pct = st.slider(
                "Tope máximo de cuota/ingreso (DTI %)",
                min_value=25,
                max_value=55,
                value=40,
                step=1,
            )
        with col_s3:
            opcion_externo = st.selectbox(
                "Política sobre Fuerza de ventas externa",
                options=[
                    "Mantener sin restricción adicional",
                    "Endurecer canal externo (+40 score y -5 pp DTI)",
                    "Suspender colocación por canal externo",
                ],
                index=1,
            )

        dti_max = dti_max_pct / 100.0
        aprobado = (df_fil["score_crediticio"] >= score_min) & (
            df_fil["ratio_cuota_ingreso"] <= dti_max
        )
        if opcion_externo == "Endurecer canal externo (+40 score y -5 pp DTI)":
            es_ext = df_fil["canal_colocacion"] == "Fuerza de ventas externa"
            pasa_ext = (df_fil["score_crediticio"] >= (score_min + 40)) & (
                df_fil["ratio_cuota_ingreso"] <= max(0.15, dti_max - 0.05)
            )
            aprobado = np.where(es_ext, pasa_ext, aprobado)
        elif opcion_externo == "Suspender colocación por canal externo":
            aprobado = aprobado & (df_fil["canal_colocacion"] != "Fuerza de ventas externa")

        df_sim = df_fil.loc[aprobado].copy()
        df_rech = df_fil.loc[~pd.Series(aprobado, index=df_fil.index)].copy()

        monto_act = float(df_fil["monto_desembolsado"].sum())
        riesgo_act = float(df_fil["saldo_en_riesgo"].sum())
        perdida_act = float(df_fil["perdida_estimada"].sum())
        mora_act = (riesgo_act / monto_act * 100) if monto_act > 0 else 0.0
        perdida_pct_act = (perdida_act / monto_act * 100) if monto_act > 0 else 0.0

        monto_sim = float(df_sim["monto_desembolsado"].sum())
        riesgo_sim = float(df_sim["saldo_en_riesgo"].sum())
        perdida_sim = float(df_sim["perdida_estimada"].sum())
        mora_sim = (riesgo_sim / monto_sim * 100) if monto_sim > 0 else 0.0
        perdida_pct_sim = (perdida_sim / monto_sim * 100) if monto_sim > 0 else 0.0

        perdida_evitada = perdida_act - perdida_sim
        perdida_evitada_pct = (perdida_evitada / perdida_act * 100) if perdida_act > 0 else 0.0

        buenos_act = float(df_fil.loc[df_fil["es_mora_30"] == 0, "monto_desembolsado"].sum())
        buenos_sacrificados = float(df_rech.loc[df_rech["es_mora_30"] == 0, "monto_desembolsado"].sum())
        buenos_sacrificados_pct = (
            buenos_sacrificados / buenos_act * 100 if buenos_act > 0 else 0.0
        )
        delta_mora_pp = mora_sim - mora_act

        if df_sim.empty:
            st.warning("Los parámetros elegidos rechazan el 100% de la cartera seleccionada. Reduce las restricciones para evaluar el efecto.")
        else:
            k1, k2, k3, k4 = st.columns(4)
            k1.metric(
                "Pérdida estimada evitada",
                fmt_soles(perdida_evitada),
                f"-{perdida_evitada_pct:.1f}% frente a pérdida actual",
                delta_color="off",
            )
            k2.metric(
                "Mora 30+ resultante",
                f"{mora_sim:.2f}%",
                f"{delta_mora_pp:+.2f} pp vs {mora_act:.2f}% actual",
                delta_color="off",
            )
            k3.metric(
                "Desembolsos buenos sacrificados",
                f"{buenos_sacrificados_pct:.1f}%",
                fmt_soles(buenos_sacrificados),
                delta_color="off",
            )
            k4.metric(
                "Volumen desembolsado retenido",
                fmt_soles(monto_sim),
                f"{len(df_sim):,} de {len(df_fil):,} créditos",
                delta_color="off",
            )

            st.markdown("#### Situación actual vs Política simulada")
            fig_pct, fig_soles = grafico_comparacion_simulador(
                mora_act,
                mora_sim,
                perdida_pct_act,
                perdida_pct_sim,
                riesgo_act,
                riesgo_sim,
                perdida_act,
                perdida_sim,
            )
            g1, g2 = st.columns(2)
            with g1:
                st.plotly_chart(fig_pct, width="stretch")
            with g2:
                st.plotly_chart(fig_soles, width="stretch")

            tabla_comp = pd.DataFrame(
                {
                    "Indicador": [
                        "Créditos aprobados",
                        "Monto desembolsado",
                        "Cartera en riesgo (mora 30+)",
                        "Pérdida estimada",
                        "Mora 30+ sobre cartera",
                        "Mora 30+ por número de créditos",
                    ],
                    "Situación actual": [
                        f"{len(df_fil):,}",
                        fmt_soles(monto_act),
                        fmt_soles(riesgo_act),
                        fmt_soles(perdida_act),
                        f"{mora_act:.2f}%",
                        f"{df_fil['es_mora_30'].mean() * 100:.2f}%",
                    ],
                    "Política simulada": [
                        f"{len(df_sim):,}",
                        fmt_soles(monto_sim),
                        fmt_soles(riesgo_sim),
                        fmt_soles(perdida_sim),
                        f"{mora_sim:.2f}%",
                        f"{df_sim['es_mora_30'].mean() * 100:.2f}%",
                    ],
                }
            )
            st.dataframe(tabla_comp, width="stretch", hide_index=True)


if __name__ == "__main__":
    main()
