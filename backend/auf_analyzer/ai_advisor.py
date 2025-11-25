from __future__ import annotations

import itertools as it
from dataclasses import dataclass
from typing import Dict, List

import numpy as np
from sklearn.linear_model import LogisticRegression

from auf_analyzer.services import get_team_table
from auf_analyzer.simple_scraper import load_cards


FEATURE_KEYS = [
    "puntos_por_partido",
    "diferencia_goles_por_partido",
    "goles_favor_pp",
    "goles_contra_pp",
    "amarillas_pp",
    "rojas_pp",
]

DISCLAIMER = (
    "Modelo experimental basado en estadísticas históricas. "
    "No es asesoramiento financiero ni garantiza resultados reales."
)


@dataclass
class EquipoFeatures:
    nombre: str
    puntos: int
    gd: int
    datos: Dict[str, float]

    def vector(self) -> List[float]:
        return [self.datos.get(k, 0.0) for k in FEATURE_KEYS]


_MODEL_CACHE: dict[str, object] = {"model": None, "features": {}}


def _normalize_team_name(nombre: str, catalogo: list[str]) -> str | None:
    nombre_norm = nombre.strip().lower()
    for ref in catalogo:
        if nombre_norm == ref.lower():
            return ref
    for ref in catalogo:
        ref_norm = ref.lower()
        if nombre_norm in ref_norm or ref_norm in nombre_norm:
            return ref
    return None


def _load_discipline_map() -> dict[str, dict]:
    try:
        registros = load_cards()
    except FileNotFoundError:
        return {}

    return {r["equipo"]: r for r in registros}


def _build_features() -> dict[str, EquipoFeatures]:
    equipos = get_team_table()
    if not equipos:
        raise ValueError("No hay standings disponibles para entrenar el modelo.")

    disciplina_map = _load_discipline_map()

    features_map: dict[str, EquipoFeatures] = {}
    for equipo in equipos:
        mp = max(1, equipo.get("mp", 0))
        disc = disciplina_map.get(equipo["name"], {})
        partidos_disc = max(1, int(disc.get("partidos", mp)))

        datos = {
            "puntos_por_partido": equipo.get("pts", 0) / mp,
            "diferencia_goles_por_partido": equipo.get("gd", 0) / mp,
            "goles_favor_pp": equipo.get("gf", 0) / mp,
            "goles_contra_pp": equipo.get("ga", 0) / mp,
            "amarillas_pp": disc.get("amarillas", 0) / partidos_disc,
            "rojas_pp": disc.get("rojas", 0) / partidos_disc,
        }

        features_map[equipo["name"]] = EquipoFeatures(
            nombre=equipo["name"], puntos=equipo.get("pts", 0), gd=equipo.get("gd", 0), datos=datos
        )

    return features_map


def _label_for_pair(a: EquipoFeatures, b: EquipoFeatures) -> int:
    if a.puntos != b.puntos:
        return 1 if a.puntos > b.puntos else 0
    return 1 if a.gd >= b.gd else 0


def _prepare_training_data(features_map: dict[str, EquipoFeatures]) -> tuple[np.ndarray, np.ndarray]:
    pares = list(it.combinations(features_map.values(), 2))
    if not pares:
        raise ValueError("No hay pares suficientes para entrenar el consultor.")

    X: list[list[float]] = []
    y: list[int] = []

    for equipo_a, equipo_b in pares:
        diff = np.subtract(equipo_a.vector(), equipo_b.vector()).tolist()
        X.append(diff)
        y.append(_label_for_pair(equipo_a, equipo_b))

        diff_inv = np.subtract(equipo_b.vector(), equipo_a.vector()).tolist()
        X.append(diff_inv)
        y.append(1 - _label_for_pair(equipo_a, equipo_b))

    return np.array(X), np.array(y)


def _ensure_model():
    if _MODEL_CACHE.get("model") is not None and _MODEL_CACHE.get("features"):
        return

    features_map = _build_features()
    X, y = _prepare_training_data(features_map)

    model = LogisticRegression(max_iter=200)
    model.fit(X, y)

    _MODEL_CACHE["model"] = model
    _MODEL_CACHE["features"] = features_map


def _explain_choice(datos_a: dict[str, float], datos_b: dict[str, float]) -> str:
    razones: list[str] = []

    if datos_a["diferencia_goles_por_partido"] > datos_b["diferencia_goles_por_partido"]:
        razones.append("mejor diferencia de gol por partido")
    if datos_a["goles_favor_pp"] > datos_b["goles_favor_pp"]:
        razones.append("mayor promedio de goles a favor")
    if datos_a["goles_contra_pp"] < datos_b["goles_contra_pp"]:
        razones.append("recibe menos goles por partido")
    if datos_a["amarillas_pp"] < datos_b["amarillas_pp"]:
        razones.append("menos tarjetas amarillas por partido")
    if datos_a["rojas_pp"] < datos_b["rojas_pp"]:
        razones.append("menos tarjetas rojas por partido")

    if not razones:
        return "Los equipos están parejos en las métricas disponibles."
    if len(razones) == 1:
        return f"Destaca por {razones[0]}."
    return "Destaca por " + ", ".join(razones[:-1]) + f" y {razones[-1]}."


def consultar_enfrentamiento(equipo_a: str, equipo_b: str) -> dict:
    _ensure_model()

    features_map: dict[str, EquipoFeatures] = _MODEL_CACHE["features"]  # type: ignore
    catalogo = list(features_map.keys())

    nombre_a = _normalize_team_name(equipo_a, catalogo)
    nombre_b = _normalize_team_name(equipo_b, catalogo)

    if nombre_a is None or nombre_b is None:
        raise ValueError("Alguno de los equipos no tiene datos disponibles en standings.")
    if nombre_a == nombre_b:
        raise ValueError("Seleccioná dos equipos distintos para comparar.")

    model: LogisticRegression = _MODEL_CACHE["model"]  # type: ignore

    feats_a = features_map[nombre_a]
    feats_b = features_map[nombre_b]

    diff = np.subtract(feats_a.vector(), feats_b.vector()).reshape(1, -1)
    proba = model.predict_proba(diff)[0]

    prob_a = float(round(proba[1], 3))
    prob_b = float(round(proba[0], 3))

    recomendacion = (
        f"Según los datos disponibles, conviene apostar a {nombre_a}."
        if prob_a >= prob_b
        else f"Según los datos disponibles, conviene apostar a {nombre_b}."
    )

    explicacion = _explain_choice(feats_a.datos, feats_b.datos)

    return {
        "equipo_a": nombre_a,
        "equipo_b": nombre_b,
        "probabilidad_equipo_a": prob_a,
        "probabilidad_equipo_b": prob_b,
        "recomendacion": recomendacion,
        "explicacion": explicacion,
        "disclaimer": DISCLAIMER,
    }
