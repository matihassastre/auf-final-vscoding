from __future__ import annotations

import asyncio
import csv
from pathlib import Path

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from auf_analyzer.services import (
    CSV_STANDINGS,
    _resolve_standings_csv,
    get_team_table,
    buscar_equipo_por_nombre,
    ranking_equipos_por_puntos,
    mejores_ataques,
    top_scorers,
)
from auf_analyzer.ai_advisor import consultar_enfrentamiento
from auf_analyzer.pipeline import run_simple_pipeline
from auf_analyzer.simple_scraper import CARDS_CSV, load_cards

API_TITLE = "AUF Analyzer API"
URL = "https://fbref.com/en/comps/45/table/Primera-Division-Uruguay-Stats"

DATA_DIR = Path("data")

app = FastAPI(title=API_TITLE)

# CORS para que el frontend pueda llamar a la API sin drama
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # si querés, después limitás a http://localhost:5173
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


class ConsultorRequest(BaseModel):
    equipo_a: str
    equipo_b: str


def _build_rows_from_soup(soup):
    """
    Extrae encabezados y filas de la tabla HTML.
    """
    table = soup.find("table")
    if table is None:
        return []

    headers = [th.get_text(strip=True) for th in table.select("thead tr th")]
    rows: list[list[str]] = []
    if headers:
        rows.append(headers)

    for tr in table.select("tbody tr"):
        cells = [c.get_text(strip=True) for c in tr.select("th,td")]
        if cells:
            rows.append(cells)

    return rows


def refresh_standings():
    """
    Ejecución síncrona de la pipeline asíncrona para refrescar standings.

    Ahora usa SportsMole + Afriscores como fuentes principales.
    """

    return asyncio.run(run_simple_pipeline())


def load_standings():
    """
    Lee el CSV local (si existe) y devuelve la matriz de filas crudas.
    """
    resolved = _resolve_standings_csv()
    if resolved is None:
        return []

    with resolved.open(newline="", encoding="utf-8") as f:
        reader = csv.reader(f)
        return list(reader)


@app.get("/standings/refresh")
async def api_refresh_standings():
    """
    Refresca standings vía pipeline asíncrona y devuelve filas crudas.
    """
    try:
        summary = await run_simple_pipeline()
        rows = load_standings()
        if not rows:
            raise HTTPException(
                status_code=500,
                detail=(
                    "No se generó el CSV de standings tras ejecutar la pipeline simple."
                ),
            )
        return {
            "count": len(rows),
            "rows": rows,
            "source": "sportsmole+afriscores",
            "summary": summary,
        }
    except HTTPException:
        raise
    except Exception as exc:
        # Si la pipeline falla, intentamos servir datos locales (CSV previo o sample)
        print(f"Fallo en pipeline de standings: {exc}")
        rows = load_standings()
        if rows:
            return {
                "count": len(rows),
                "rows": rows,
                "source": "local_csv",
                "warning": f"No se pudieron refrescar los datos desde SportsMole/Afriscores: {exc}",
            }

        raise HTTPException(
            status_code=503,
            detail=(
                "No se pudieron descargar standings desde SportsMole/Afriscores y no hay datos "
                f"locales disponibles: {exc}"
            ),
        )


@app.get("/standings")
def api_get_standings():
    """
    Devuelve la tabla de posiciones tal como está en el CSV local.
    Si no existe, devuelve lista vacía.
    """
    rows = load_standings()
    response = {
        "count": len(rows),
        "rows": rows,
        "source": "sportsmole+afriscores",
        "has_data": bool(rows),
    }
    if not rows:
        response["message"] = (
            "No hay datos locales de standings todavía; cargá un CSV o refrescá desde worldfootball."
        )

    return response


@app.get("/estadisticas/disciplina")
def api_get_discipline_stats():
    """Devuelve estadísticas de disciplina calculadas a partir del scraper."""

    try:
        stats = load_cards()
    except FileNotFoundError as exc:
        return {"count": 0, "rows": [], "source": str(CARDS_CSV), "message": str(exc)}
    except Exception as exc:  # pragma: no cover - defensa básica
        raise HTTPException(status_code=500, detail=f"No se pudieron cargar las estadísticas: {exc}")

    return {
        "count": len(stats),
        "rows": stats,
        "equipos": stats,
        "source": "sportsmole+afriscores",
    }


@app.get("/estadisticas/disciplina/refresh")
async def api_refresh_discipline_stats():
    """Refresca y guarda las estadísticas de disciplina desde SportsMole/Afriscores."""

    try:
        summary = await run_simple_pipeline()
        registros = load_cards()
    except HTTPException:
        raise
    except Exception as exc:  # pragma: no cover - defensa básica
        raise HTTPException(status_code=503, detail=f"Fallo al refrescar disciplina: {exc}")

    return {
        "count": len(registros),
        "csv": str(CARDS_CSV),
        "source": "sportsmole+afriscores",
        "rows": registros,
        "equipos": registros,
        "summary": summary,
    }


@app.get("/torneo/equipos")
def api_list_equipos():
    """
    Devuelve la tabla de equipos con stats básicas
    (mp, w, d, l, gf, ga, pts, gd).
    """
    try:
        equipos = get_team_table()
    except FileNotFoundError as e:
        return {"count": 0, "equipos": [], "message": str(e)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "count": len(equipos),
        "equipos": equipos,
    }


@app.get("/torneo/equipos/buscar")
def api_buscar_equipo(nombre: str):
    """
    Busca un equipo por nombre (búsqueda parcial, case-insensitive).
    """
    try:
        equipo = buscar_equipo_por_nombre(nombre)
    except FileNotFoundError as e:
        raise HTTPException(
            status_code=404,
            detail=(
                "No hay datos locales de standings. Ejecutá primero /standings/refresh "
                "o cargá un CSV de ejemplo."
            ),
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    if equipo is None:
        raise HTTPException(
            status_code=404,
            detail=f"No se encontró ningún equipo que coincida con '{nombre}'.",
        )

    return equipo


@app.get("/torneo/ranking")
def api_ranking_equipos():
    """
    Devuelve todos los equipos ordenados por puntos
    (y diferencia de goles como desempate).
    """
    try:
        ranking = ranking_equipos_por_puntos()
    except FileNotFoundError as e:
        return {"count": 0, "equipos": [], "message": str(e)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "count": len(ranking),
        "equipos": ranking,
    }


@app.get("/torneo/mejores-ataques")
def api_mejores_ataques(top: int = 5):
    """
    Devuelve los equipos con más goles a favor.
    """
    if top <= 0:
        top = 5

    try:
        equipos = mejores_ataques(top=top)
    except FileNotFoundError as e:
        return {"count": 0, "equipos": [], "message": str(e)}
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))

    return {
        "count": len(equipos),
        "equipos": equipos,
    }


@app.get("/goleadores")
def api_goleadores(top: int = Query(20, ge=1, le=100)):
    """
    Devuelve la tabla de goleadores, calculada a partir del CSV de standings.
    También genera/actualiza backend/data/top_scorers_uruguay.csv.
    """
    try:
        goleadores = top_scorers(limit=top)
    except FileNotFoundError as exc:
        return {
            "count": 0,
            "goleadores": [],
            "message": str(exc),
        }
    except Exception as exc:  # pragma: no cover - defensa básica
        raise HTTPException(
            status_code=500,
            detail=f"No se pudieron calcular los goleadores: {exc}",
        )

    return {"count": len(goleadores), "goleadores": goleadores}


@app.post("/ai/consultor")
def api_ai_consultor(payload: ConsultorRequest):
    """Devuelve una recomendación simple basada en estadísticas locales."""

    try:
        resultado = consultar_enfrentamiento(payload.equipo_a, payload.equipo_b)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    except Exception as exc:  # pragma: no cover - defensa básica
        raise HTTPException(
            status_code=500,
            detail=f"No se pudo generar la recomendación: {exc}",
        )

    return resultado
