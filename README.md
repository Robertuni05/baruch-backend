# Baruch Backend

Baruch reúne productos de tiendas peruanas, agrupa sus publicaciones en productos canónicos y ofrece búsqueda y comparación de precios mediante una API HTTP.

El frontend se mantiene en [CompraInteligente V2](https://github.com/Robertuni05/CompraInteligente). Este repositorio contiene el scraper, el procesamiento y la API; el nombre interno de los paquetes y de la base de datos sigue siendo `presio`.

## Estructura y responsabilidades

```text
baruch-backend/
├── apps/
│   ├── baruch-scraper/       # Recolección y escritura de publicaciones
│   ├── baruch-processing/    # Agrupación y asociación con productos canónicos
│   └── baruch-api/           # Búsqueda y comparación por HTTP
└── packages/
    └── db/                  # Migraciones y diagrama de la base
```

| Componente | Tecnologías | Acceso a datos |
|---|---|---|
| `baruch-scraper` | Scrapy, Playwright, nodriver | Inserta o actualiza `product` |
| `baruch-processing` | Python, rapidfuzz, MySQL Connector | Crea canónicos y actualiza las asociaciones de `product` |
| `baruch-api` | FastAPI, Uvicorn, rapidfuzz, MySQL Connector | Lee el catálogo; no modifica las tablas |

La capa de asesor conversacional es una idea futura; no existe una aplicación `baruch-advisor-api` en el árbol actual.

## Requisitos e instalación

Usa Python 3.11 y una instancia de MySQL con las tablas del proyecto. Por ejemplo, con Conda:

```bash
conda create --name presio python=3.11
conda activate presio
pip install -r apps/baruch-api/requirements.txt
pip install -r apps/baruch-processing/requirements.txt
```

Para trabajar con el scraper, instala además:

```bash
pip install scrapy scrapy-playwright mysql-connector-python pyyaml nodriver
playwright install chromium
```

### Base de datos

La API utiliza estas variables de entorno:

| Variable | Uso |
|---|---|
| `BARUCH_DB_HOST` | Host de MySQL |
| `BARUCH_DB_USER` | Usuario |
| `BARUCH_DB_PASSWORD` | Contraseña |
| `BARUCH_DB_NAME` | Nombre de la base; localmente se usa `presio` |

Consulta [la configuración y ejecución de la API](apps/baruch-api/README.md). La aplicación no carga automáticamente un archivo `.env`; exporta las variables en el proceso o configúralas en el alojamiento.

El scraper y el procesamiento conservan configuraciones de conexión propias. Las variables `BARUCH_DB_*` están implementadas en la API; no asumas que configuran los otros componentes. Revisa `apps/baruch-processing/db.py`, `apps/baruch-scraper/presio/pipelines.py` y el fetcher que vayas a ejecutar.

### Esquema y migraciones

- `packages/db/presio_dbdiagram.dbml` describe el modelo.
- `migration_001.sql` crea `canonical_product`, amplía `product` y crea la antigua tabla `product_match`.
- `migration_002.sql` traslada los campos de matching a `product` y elimina `product_match`.

Estas migraciones requieren una base existente con `store`, `category` y `product`; no constituyen una instalación completa desde cero. Revisa el esquema antes de aplicarlas: contienen cambios que no se pueden repetir indiscriminadamente.

El modelo actual usa:

| Tabla | Contenido principal |
|---|---|
| `store` | Identificador y nombre de tienda |
| `category` | Identificador y nombre de categoría |
| `canonical_product` | Nombre canónico y categoría |
| `product` | Publicación de tienda, precios, moneda, URL, `canonical_id`, `match_score`, `match_status` y fechas |

La clave del producto de tienda combina `id` y `store_id`. La asociación al canónico está en `product`; la API no utiliza la antigua tabla `product_match`.

## Recolección

Las tiendas y categorías se definen en `apps/baruch-scraper/config.yaml`: Plaza Vea, Wong y Falabella; categorías `tecnologia`, `higiene_y_belleza`, `electrohogar`, `mascotas` y `despensa`.

Ejecuta desde `apps/baruch-scraper` con el entorno activado:

```bash
python main.py --supermarket plazavea --category tecnologia --loglevel INFO
python main.py --supermarket wong --category tecnologia --max-pages 1
python -m fetchers.falabella_fetcher --category tecnologia --max-pages 1
```

`main.py` también registra un spider de Falabella. El fetcher independiente usa nodriver y tiene una ruta de Chromium fija en su función `main`; ajústala al equipo antes de ejecutarlo.

| Argumento de `main.py` | Valor predeterminado |
|---|---|
| `--supermarket` | `wong` |
| `--category` | Todas las categorías |
| `--max-pages` | Sin límite |
| `--max-scrolls` | `5` |
| `--no-change-limit` | `5` |
| `--output` | `out.json` |
| `--loglevel` | `INFO` |

Las publicaciones nuevas quedan pendientes de asociación hasta ejecutar el procesamiento.

## Procesamiento y matching

Desde `apps/baruch-processing`:

```bash
python -m match.run_match
```

El comando recorre las categorías y procesa publicaciones con `canonical_id IS NULL`. Compara sus nombres mediante `rapidfuzz.fuzz.token_sort_ratio`, crea grupos y guarda las asociaciones en MySQL. Es una operación que modifica datos.

| Similitud entre publicaciones | Resultado |
|---|---|
| `>= 0.85` | Asociación `auto_matched` |
| `>= 0.65` y `< 0.85` | Asociación `needs_review` |
| `< 0.65` | No asocia ese par |

El primer producto de un grupo se convierte en su canónico y se asocia con puntuación `1.0`. Los productos sin otro candidato suficiente quedan sin canónico. La implementación compara las publicaciones pendientes entre sí, sin buscar contra todos los canónicos existentes; no debe interpretarse como una deduplicación global del catálogo. El orden de los registros puede afectar la agrupación.

## API de catálogo

Desde la raíz del repositorio:

```bash
python -m uvicorn main:app --app-dir apps/baruch-api --reload --port 8000
```

| Endpoint | Función |
|---|---|
| `GET /api/products/search?q=<texto>&limit=5` | Busca nombres canónicos sin distinguir mayúsculas y minúsculas |
| `GET /api/products/{canonical_id}/compare` | Devuelve publicaciones `auto_matched` e imagen del producto |

Documentación interactiva local: `http://localhost:8000/docs` y `http://localhost:8000/redoc`.

La comparación incluye `image_url`, que puede ser `null`. La API intenta obtenerla de los metadatos de la página de la oferta con menor precio efectivo; no guarda esa imagen en MySQL. Los precios proceden de la base de datos, no de una consulta de precios en vivo a la tienda.

Consulta el [README de la API](apps/baruch-api/README.md) para los contratos de respuesta, errores, cachés, CORS y despliegue.

## Flujo de datos y operación

```text
Scraper -> product sin canonical_id
Procesamiento -> canonical_product y asociaciones en product
API -> búsqueda y comparación HTTP
CompraInteligente V2 -> resultados, detalle y enlaces a tiendas
```

La API carga los nombres canónicos al iniciar. Después de un procesamiento que cree canónicos, reiníciala para que aparezcan en la búsqueda. Las comparaciones consultan los precios guardados en MySQL en cada petición; su vigencia depende de la última recolección.

La búsqueda puede devolver coincidencias poco relevantes porque no aplica un corte mínimo de similitud. La comparación excluye `needs_review` y puede tener cero, una o varias ofertas. Una comparación entre tiendas requiere ofertas de al menos dos tiendas distintas.

## Validación

La ejecución de la API requiere conexión a MySQL desde el arranque. Para comprobar la integración, inicia la API, busca un nombre conocido y usa uno de sus IDs en `/compare`. Verifica también los casos sin ofertas y los errores de conexión desde el frontend. Una comprobación de sintaxis no valida la base de datos, el scraping ni las páginas externas.
