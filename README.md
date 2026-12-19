# Análisis de riesgo crediticio y morosidad: CrediSur

Este proyecto analiza el desempeño de cartera, la morosidad temprana por cosechas y el impacto de reglas de admisión en una financiera ficticia peruana llamada CrediSur, dedicada a créditos de consumo y capital de trabajo MYPE en soles (S/).

Soy estudiante de últimos ciclos de Ingeniería de Sistemas en Perú y construí este repositorio como práctica de análisis de riesgo crediticio con Python, SQLite, SQL y Streamlit. La base de datos es simulada entre enero de 2024 y octubre de 2026 con montos, tasas TEA y estados de cartera inspirados en el mercado de financieras peruanas.

## Datos y preparación

El flujo parte de tres archivos crudos (`clientes_crudos.csv`, `prestamos_crudos.csv` y `seguimiento_cosechas_crudo.csv`) que pasan por limpieza y carga a la base SQLite `datos/procesados/cartera_credisur.db` (11.74 MB).

Durante la preparación se ejecutaron las siguientes tareas:

- Se eliminaron 360 préstamos duplicados y 141 registros inválidos (72 montos no positivos y 69 préstamos asociados a clientes descartados por edad o score fuera de rango).
- Se normalizaron 1,120 variantes de escritura en la columna `region` y se estandarizaron 5,078 fechas expresadas en formato `DD-MM-YYYY` a `YYYY-MM-DD`.
- Se imputaron 347 nulos en `ingreso_mensual` y 350 en `antiguedad_laboral_meses` usando la mediana por `tipo_ingreso` (Dependiente: S/ 3,204.22, Independiente formal: S/ 3,679.72, MYPE informal: S/ 2,330.80) para evitar distorsiones por valores extremos.
- La base final retuvo 13,944 clientes (99.60%), 17,859 préstamos (97.27%) y 96,493 registros de seguimiento mensual en los primeros 6 meses de maduración (99.21%).

## Resultados obtenidos de la cartera

Los indicadores provienen directamente de las 8 consultas en `consultas/riesgo_cartera.sql`, cuyos resultados completos se guardan en `datos/procesados/resumen_sql.txt`.

| Indicador | Valor |
| --- | ---: |
| Créditos desembolsados | 17,859 |
| Monto total desembolsado | S/ 262,752,000 |
| Cartera activa (sin cancelados ni castigos) | S/ 96,371,112 |
| Saldo en riesgo (mora > 30 días y castigado) | S/ 24,268,449 |
| Pérdida estimada acumulada | S/ 15,764,840 |
| Mora 30+ ponderada por saldo | 9.24% |
| Mora 30+ por número de créditos | 8.75% |
| Tasa de castigo (> 90 días) por créditos / por saldo | 3.44% / 3.62% |
| Score crediticio promedio | 644.6 |

Hallazgos principales del análisis:

- Los cuatro cuadrantes con score menor a 620 y relación cuota/ingreso (DTI) igual o mayor a 35% suman 15.88% de los créditos desembolsados, pero concentran 65.13% de todos los casos en mora 30+ y S/ 17.00 millones del saldo en riesgo. En el tramo de score menor a 550 con DTI mayor a 45%, la tasa de mora 30+ llega a 60.83%.
- El canal Fuerza de ventas externa muestra un deterioro marcado a partir del tercer trimestre de 2025: pasa de 9.30% de mora 30+ en 2025-T2 a 22.03% en 2025-T3 (+12.73 puntos porcentuales), manteniéndose entre 15.03% y 19.37% en los trimestres siguientes, mientras Agencia y App digital se mantienen entre 7% y 9%.
- En el seguimiento de cosechas, las cohortes de 2024-T1 a 2025-T2 registraban entre 1.78% y 2.91% de atraso mayor a 30 días al tercer mes de maduración. Desde 2025-T3 ese indicador sube a 6.14% y se mantiene cerca de 5% a 6% hasta 2026-T3.
- Por producto y plazo, Consumo libre a 24 meses (15.40% por créditos y 16.04% por saldo) y a 36 meses (14.49% y 14.33%) superan ampliamente a Capital MYPE (6.99% a 9.16%) y a Compra de deuda (3.55% a 5.95%).
- Los clientes con score menor a 550 pagan la TEA promedio más alta (35.81%), pero su pérdida estimada alcanza 16.81% del monto desembolsado, frente a 2.46% en el segmento 620-699 y 1.23% en 700+. Los 10 segmentos con mayor pérdida acumulada (todos en Consumo libre y Capital MYPE con score menor a 620) explican S/ 8.78 millones, es decir, 55.67% de toda la pérdida de la cartera.

## Estructura del proyecto

```text
analisis-riesgo-crediticio-peru/
├── .streamlit/
│   └── config.toml
├── consultas/
│   └── riesgo_cartera.sql
├── datos/
│   ├── crudos/
│   │   ├── clientes_crudos.csv
│   │   ├── prestamos_crudos.csv
│   │   └── seguimiento_cosechas_crudo.csv
│   └── procesados/
│       ├── cartera_credisur.db
│       ├── clientes_limpios.csv
│       ├── control_calidad.json
│       ├── prestamos_limpios.csv
│       ├── resumen_sql.txt
│       └── seguimiento_cosechas_limpio.csv
├── notebooks/
│   └── exploracion_riesgo.ipynb
├── scripts/
│   ├── correr_consultas.py
│   ├── crear_cartera.py
│   └── preparar_datos.py
├── app.py
├── requirements.txt
└── README.md
```

## Cómo ejecutar el proyecto

1. Instalar las dependencias en un entorno de Python 3.11 o superior:

```bash
pip install -r requirements.txt
```

2. Si deseas regenerar los datos, la base SQLite y las salidas SQL desde cero:

```bash
python scripts/crear_cartera.py
python scripts/preparar_datos.py
python scripts/correr_consultas.py
```

3. Abrir la aplicación web con el tablero y el simulador de política crediticia:

```bash
streamlit run app.py
```

El notebook `notebooks/exploracion_riesgo.ipynb` se encuentra guardado con sus salidas y gráficos ejecutados para lectura directa en GitHub.
