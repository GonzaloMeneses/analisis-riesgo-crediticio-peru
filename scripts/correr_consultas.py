import re
import sqlite3
from pathlib import Path
import pandas as pd

BASE_DIR = Path(__file__).resolve().parent.parent
RUTA_DB = BASE_DIR / "datos" / "procesados" / "cartera_credisur.db"
RUTA_SQL = BASE_DIR / "consultas" / "riesgo_cartera.sql"
RUTA_SALIDA = BASE_DIR / "datos" / "procesados" / "resumen_sql.txt"


def parsear_consultas(ruta_sql: Path) -> list[tuple[str, str]]:
    contenido = ruta_sql.read_text(encoding="utf-8")
    bloques = re.split(r"(?m)(?=^-- Consulta \d+:)", contenido)
    consultas: list[tuple[str, str]] = []
    for bloque in bloques:
        bloque_limpio = bloque.strip()
        if not bloque_limpio:
            continue
        lineas = bloque_limpio.splitlines()
        titulo = lineas[0].lstrip("- ").strip()
        sql = "\n".join(lineas[1:]).strip()
        if sql:
            consultas.append((titulo, sql))
    return consultas


def main() -> None:
    consultas = parsear_consultas(RUTA_SQL)
    conn = sqlite3.connect(RUTA_DB)
    salida_partes: list[str] = [
        "RESUMEN DE CONSULTAS SQL: CARTERA CREDISUR (CORTE OCTUBRE 2026)",
        "",
    ]

    try:
        for titulo, sql in consultas:
            df = pd.read_sql_query(sql, conn)
            salida_partes.append(titulo)
            salida_partes.append("-" * len(titulo))
            salida_partes.append(df.to_string(index=False))
            salida_partes.append("")
    finally:
        conn.close()

    texto_final = "\n".join(salida_partes)
    RUTA_SALIDA.write_text(texto_final, encoding="utf-8")
    print(f"Consultas ejecutadas: {len(consultas)}")
    print(f"Resultados guardados en: {RUTA_SALIDA.relative_to(BASE_DIR)}")


if __name__ == "__main__":
    main()
