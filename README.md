# AUF Analyzer

AUF Analyzer es una herramienta completa para explorar la Primera División Uruguaya 2024/2025. Incluye un scraper, una API FastAPI, un frontend en React y un consultor de IA local (sin servicios externos) que sugiere qué equipo llega mejor a un duelo según estadísticas propias.

## Requisitos previos
- Git
- Docker Desktop (modo recomendado)
- (Opcional) Python 3.10+ y Node 18+ si se desea correr en modo desarrollo sin Docker

## Ejecución rápida con Docker (modo recomendado)
1. Clonar la rama correcta:
   ```bash
   git clone -b frontend-api https://github.com/elsastre/webscraper-futbol.git
   cd webscraper-futbol
   ```
2. Abrir Docker Desktop.
3. Ejecutar el script incluido:
   ```bash
   run_docker.bat
   ```
4. Abrir en el navegador:
   - Backend: http://localhost:8000/docs
   - Frontend: http://localhost:5173

`docker-compose.yml` define dos servicios:
- **backend**: API FastAPI (puerto 8000). Usa `/app/data` como volumen para persistir CSV.
- **frontend**: React + Vite (puerto 5173). Consume la API en `http://localhost:8000` gracias a `VITE_API_BASE` (configurable).

## Ejecución en modo desarrollo sin Docker
Se mantiene el flujo previo para quienes prefieran ejecutarlo localmente:

```powershell
./run_dev.ps1 -Install   # instala dependencias Python + Node
./run_dev.ps1            # levanta backend y frontend en paralelo
```

También podés usar los .bat individuales (`run_backend.bat`, `run_frontend.bat`, etc.) ya incluidos.

## Cómo se refrescan los datos
- **Standings y tarjetas**: ejecutar `GET /standings/refresh` o `GET /estadisticas/disciplina/refresh` desde http://localhost:8000/docs. Ambas rutas disparan la pipeline simple (`run_simple_pipeline`) que descarga standings desde SportsMole y estadísticas de tarjetas desde Afriscores, generando CSV en `backend/data/`.
- **Consumo**: `/standings` y `/estadisticas/disciplina` sirven los CSV generados para el frontend y el consultor IA.

- **Scraping**: módulo simple (`backend/auf_analyzer/simple_scraper.py`) que extrae standings desde SportsMole y tarjetas (Yellow/Red Cards) desde Afriscores. Pipeline asincrónica (`auf_analyzer.pipeline.run_simple_pipeline`) que genera los CSV principales en `backend/data/`. El scraper previo de TheStatsDontLie se mantiene para uso offline, pero ya no se usa en Docker.
- **API FastAPI** (`backend/api.py`):
  - Standings, ranking, mejores ataques, goleadores.
  - Rutas de disciplina: `GET /estadisticas/disciplina` y `GET /estadisticas/disciplina/refresh` basadas en los CSV generados por SportsMole + Afriscores.
  - Consultor IA local: `POST /ai/consultor` para comparar dos equipos usando modelo ligero de scikit-learn.
- **Frontend React** (`auf-frontend/`):
  - Pestañas: Tabla cruda, Equipos, Ranking, Mejores ataques, Goleadores, Estadísticas de disciplina y Consultor IA.
  - Usa `VITE_API_BASE` (fallback `http://localhost:8000`) para apuntar al backend dentro o fuera de Docker.
- **Datos**: todos los CSV se guardan en `backend/data/` (montado como volumen en Docker).

## Módulo de IA local
El consultor IA vive en `backend/auf_analyzer/ai_advisor.py` y:
- Se entrena en memoria con standings y estadísticas de disciplina.
- Usa un modelo simple de `LogisticRegression` (scikit-learn) y solo depende de datos locales.
- Expone probabilidades y una recomendación explicable. Incluye siempre el disclaimer: "Modelo experimental basado en estadísticas históricas. No es asesoramiento financiero ni garantiza resultados reales."
- Accesible desde la pestaña **Consultor IA** del frontend.

## Notas sobre scraping y ética
- El scraping se hace con pocas requests y solo sobre datos públicos (SportsMole para standings, Afriscores para tarjetas). No se usan datos personales.
- Se evita Selenium en el flujo normal de Docker: todo pasa por `aiohttp`, `BeautifulSoup` y `pandas`.
- Los CSV procesados se guardan en `backend/data/` para inspección o reutilización.

## Estructura de carpetas
```
backend/
├── api.py                     # API FastAPI + nuevos endpoints de disciplina y IA
├── Dockerfile                 # Imagen del backend
├── auf_analyzer/
│   ├── advanced_stats.py      # Scraper de disciplina/tarjetas por equipo
│   ├── ai_advisor.py          # Consultor IA local (scikit-learn)
│   ├── services.py            # Modelo de dominio y helpers
│   └── pipeline.py            # Descarga asincrónica de standings
├── data/                      # CSV persistidos (montado como volumen en Docker)
├── requirements.txt
├── setup.py / pyproject.toml
└── src/webscraper_futbol/     # Scraper original con Selenium (best effort)
auf-frontend/
├── Dockerfile                 # Imagen del frontend
├── src/App.jsx                # UI con nuevas pestañas de estadísticas y consultor IA
└── package.json
run_docker.bat                 # Arranca backend + frontend vía docker-compose
docker-compose.yml             # Define servicios backend/frontend y volumen de datos
README.md                      # Este archivo
```

¡Listo! Con Docker Desktop abierto, `run_docker.bat` levanta todo y podés jugar con el tablero interactivo en minutos.
