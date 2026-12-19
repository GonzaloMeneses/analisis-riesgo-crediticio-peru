-- Consulta 1: Resumen general de cartera
WITH base_cartera AS (
    SELECT
        p.id_prestamo,
        p.monto_desembolsado,
        p.saldo_actual,
        p.saldo_en_riesgo,
        p.perdida_estimada,
        p.es_mora_30,
        p.estado_actual,
        c.score_crediticio
    FROM prestamos p
    INNER JOIN clientes c ON p.id_cliente = c.id_cliente
)
SELECT
    COUNT(*) AS total_creditos,
    ROUND(SUM(monto_desembolsado), 2) AS monto_desembolsado_soles,
    ROUND(
        SUM(CASE WHEN estado_actual NOT IN ('Cancelado', 'Castigado >90d') THEN saldo_actual ELSE 0 END),
        2
    ) AS cartera_activa_soles,
    ROUND(SUM(saldo_en_riesgo), 2) AS saldo_en_riesgo_soles,
    ROUND(SUM(perdida_estimada), 2) AS perdida_estimada_soles,
    ROUND(100.0 * SUM(saldo_en_riesgo) / NULLIF(SUM(monto_desembolsado), 0), 2) AS mora_30_ponderada_saldo_pct,
    ROUND(100.0 * SUM(es_mora_30) / COUNT(*), 2) AS mora_30_por_creditos_pct,
    ROUND(
        100.0 * SUM(CASE WHEN estado_actual = 'Castigado >90d' THEN 1 ELSE 0 END) / COUNT(*),
        2
    ) AS tasa_castigo_creditos_pct,
    ROUND(
        100.0 * SUM(CASE WHEN estado_actual = 'Castigado >90d' THEN saldo_en_riesgo ELSE 0 END)
        / NULLIF(SUM(monto_desembolsado), 0),
        2
    ) AS tasa_castigo_saldo_pct,
    ROUND(AVG(score_crediticio), 1) AS score_promedio
FROM base_cartera;

-- Consulta 2: Morosidad y monto en riesgo por producto y plazo
SELECT
    producto,
    plazo_meses,
    COUNT(*) AS creditos,
    ROUND(SUM(monto_desembolsado), 2) AS monto_desembolsado_soles,
    ROUND(SUM(saldo_en_riesgo), 2) AS saldo_en_riesgo_soles,
    ROUND(100.0 * SUM(es_mora_30) / COUNT(*), 2) AS mora_30_creditos_pct,
    ROUND(100.0 * SUM(saldo_en_riesgo) / NULLIF(SUM(monto_desembolsado), 0), 2) AS mora_30_saldo_pct,
    ROUND(SUM(perdida_estimada), 2) AS perdida_estimada_soles
FROM prestamos
GROUP BY producto, plazo_meses
ORDER BY producto, plazo_meses;

-- Consulta 3: Evolucion trimestral de desembolsos y tasa de mora por canal de colocacion
WITH resumen_trimestral AS (
    SELECT
        SUBSTR(fecha_desembolso, 1, 4) || '-T' ||
            CASE
                WHEN CAST(SUBSTR(fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 1 AND 3 THEN '1'
                WHEN CAST(SUBSTR(fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 4 AND 6 THEN '2'
                WHEN CAST(SUBSTR(fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 7 AND 9 THEN '3'
                ELSE '4'
            END AS trimestre,
        canal_colocacion,
        COUNT(*) AS creditos,
        ROUND(SUM(monto_desembolsado), 2) AS monto_desembolsado_soles,
        ROUND(100.0 * SUM(es_mora_30) / COUNT(*), 2) AS mora_30_creditos_pct,
        ROUND(100.0 * SUM(saldo_en_riesgo) / NULLIF(SUM(monto_desembolsado), 0), 2) AS mora_30_saldo_pct
    FROM prestamos
    GROUP BY trimestre, canal_colocacion
)
SELECT
    trimestre,
    canal_colocacion,
    creditos,
    monto_desembolsado_soles,
    mora_30_creditos_pct,
    mora_30_saldo_pct,
    ROUND(
        mora_30_creditos_pct - LAG(mora_30_creditos_pct) OVER (
            PARTITION BY canal_colocacion
            ORDER BY trimestre
        ),
        2
    ) AS variacion_pp_vs_trim_ant
FROM resumen_trimestral
ORDER BY canal_colocacion, trimestre;

-- Consulta 4: Matriz de riesgo cruzada tramo_score vs tramo_dti
WITH matriz AS (
    SELECT
        tramo_score,
        tramo_dti,
        COUNT(*) AS creditos,
        ROUND(SUM(monto_desembolsado), 2) AS monto_desembolsado_soles,
        SUM(es_mora_30) AS creditos_mora_30,
        ROUND(SUM(saldo_en_riesgo), 2) AS saldo_en_riesgo_soles
    FROM prestamos
    GROUP BY tramo_score, tramo_dti
)
SELECT
    tramo_score,
    tramo_dti,
    creditos,
    ROUND(100.0 * creditos / SUM(creditos) OVER (), 2) AS share_creditos_pct,
    monto_desembolsado_soles,
    saldo_en_riesgo_soles,
    ROUND(100.0 * creditos_mora_30 / creditos, 2) AS mora_30_pct,
    ROUND(100.0 * creditos_mora_30 / NULLIF(SUM(creditos_mora_30) OVER (), 0), 2) AS share_casos_mora_pct
FROM matriz
ORDER BY
    CASE tramo_score
        WHEN '<550' THEN 1
        WHEN '550-619' THEN 2
        WHEN '620-699' THEN 3
        ELSE 4
    END,
    CASE tramo_dti
        WHEN '<25%' THEN 1
        WHEN '25-35%' THEN 2
        WHEN '35-45%' THEN 3
        ELSE 4
    END;

-- Consulta 5: Analisis de cosechas (vintage) con atraso > 30 dias por trimestre y mes de maduracion
WITH cosechas_base AS (
    SELECT
        SUBSTR(p.fecha_desembolso, 1, 4) || '-T' ||
            CASE
                WHEN CAST(SUBSTR(p.fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 1 AND 3 THEN '1'
                WHEN CAST(SUBSTR(p.fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 4 AND 6 THEN '2'
                WHEN CAST(SUBSTR(p.fecha_desembolso, 6, 2) AS INTEGER) BETWEEN 7 AND 9 THEN '3'
                ELSE '4'
            END AS cohorte_trimestre,
        s.mes_maduracion,
        CASE WHEN s.dias_atraso > 30 THEN 1.0 ELSE 0.0 END AS atraso_mayor_30
    FROM seguimiento_cosechas s
    INNER JOIN prestamos p ON s.id_prestamo = p.id_prestamo
)
SELECT
    cohorte_trimestre,
    COUNT(CASE WHEN mes_maduracion = 1 THEN 1 END) AS creditos_cohorte,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 1 THEN atraso_mayor_30 END), 2) AS mes_1_pct,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 2 THEN atraso_mayor_30 END), 2) AS mes_2_pct,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 3 THEN atraso_mayor_30 END), 2) AS mes_3_pct,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 4 THEN atraso_mayor_30 END), 2) AS mes_4_pct,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 5 THEN atraso_mayor_30 END), 2) AS mes_5_pct,
    ROUND(100.0 * AVG(CASE WHEN mes_maduracion = 6 THEN atraso_mayor_30 END), 2) AS mes_6_pct
FROM cosechas_base
GROUP BY cohorte_trimestre
ORDER BY cohorte_trimestre;

-- Consulta 6: Concentracion de riesgo por region y tipo de ingreso
WITH riesgo_geo AS (
    SELECT
        c.region,
        c.tipo_ingreso,
        COUNT(*) AS creditos,
        ROUND(SUM(p.monto_desembolsado), 2) AS monto_desembolsado_soles,
        ROUND(SUM(p.saldo_en_riesgo), 2) AS saldo_en_riesgo_soles,
        ROUND(100.0 * SUM(p.es_mora_30) / COUNT(*), 2) AS mora_30_creditos_pct,
        ROUND(SUM(p.perdida_estimada), 2) AS perdida_estimada_soles
    FROM prestamos p
    INNER JOIN clientes c ON p.id_cliente = c.id_cliente
    GROUP BY c.region, c.tipo_ingreso
)
SELECT
    region,
    tipo_ingreso,
    creditos,
    monto_desembolsado_soles,
    saldo_en_riesgo_soles,
    mora_30_creditos_pct,
    perdida_estimada_soles,
    ROUND(100.0 * saldo_en_riesgo_soles / NULLIF(SUM(saldo_en_riesgo_soles) OVER (), 0), 2) AS share_riesgo_pct
FROM riesgo_geo
ORDER BY saldo_en_riesgo_soles DESC;

-- Consulta 7: Comparacion de TEA cobrada frente a perdida estimada por segmento de score
SELECT
    tramo_score,
    COUNT(*) AS creditos,
    ROUND(AVG(tasa_tea_pct), 2) AS tea_promedio_pct,
    ROUND(
        SUM(tasa_tea_pct * monto_desembolsado) / NULLIF(SUM(monto_desembolsado), 0),
        2
    ) AS tea_ponderada_pct,
    ROUND(100.0 * SUM(es_mora_30) / COUNT(*), 2) AS mora_30_creditos_pct,
    ROUND(100.0 * SUM(perdida_estimada) / NULLIF(SUM(monto_desembolsado), 0), 2) AS perdida_sobre_desembolso_pct,
    ROUND(SUM(perdida_estimada), 2) AS perdida_estimada_soles,
    ROUND(
        AVG(tasa_tea_pct) - (100.0 * SUM(perdida_estimada) / NULLIF(SUM(monto_desembolsado), 0)),
        2
    ) AS margen_tasa_vs_perdida_pp
FROM prestamos
GROUP BY tramo_score
ORDER BY
    CASE tramo_score
        WHEN '<550' THEN 1
        WHEN '550-619' THEN 2
        WHEN '620-699' THEN 3
        ELSE 4
    END;

-- Consulta 8: Top 10 segmentos (producto, canal, tramo de score) con mayor perdida acumulada
WITH perdidas_segmento AS (
    SELECT
        producto,
        canal_colocacion,
        tramo_score,
        COUNT(*) AS creditos,
        ROUND(SUM(monto_desembolsado), 2) AS monto_desembolsado_soles,
        ROUND(100.0 * SUM(es_mora_30) / COUNT(*), 2) AS mora_30_creditos_pct,
        ROUND(SUM(saldo_en_riesgo), 2) AS saldo_en_riesgo_soles,
        ROUND(SUM(perdida_estimada), 2) AS perdida_acumulada_soles
    FROM prestamos
    GROUP BY producto, canal_colocacion, tramo_score
),
ranking_segmentos AS (
    SELECT
        DENSE_RANK() OVER (ORDER BY perdida_acumulada_soles DESC) AS puesto,
        producto,
        canal_colocacion,
        tramo_score,
        creditos,
        monto_desembolsado_soles,
        mora_30_creditos_pct,
        saldo_en_riesgo_soles,
        perdida_acumulada_soles,
        ROUND(
            100.0 * perdida_acumulada_soles / NULLIF(SUM(perdida_acumulada_soles) OVER (), 0),
            2
        ) AS share_perdida_pct
    FROM perdidas_segmento
)
SELECT
    puesto,
    producto,
    canal_colocacion,
    tramo_score,
    creditos,
    monto_desembolsado_soles,
    mora_30_creditos_pct,
    saldo_en_riesgo_soles,
    perdida_acumulada_soles,
    share_perdida_pct
FROM ranking_segmentos
WHERE puesto <= 10
ORDER BY puesto;
