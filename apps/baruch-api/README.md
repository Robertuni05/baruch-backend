# Baruch API

API de catálogo de solo lectura para [CompraInteligente V2](https://github.com/Robertuni05/CompraInteligente). Permite buscar productos canónicos y consultar sus publicaciones y precios entre tiendas. Está implementada con Python, FastAPI, Uvicorn, MySQL Connector y rapidfuzz.

Forma parte de [baruch-backend](../../README.md). El nombre interno de la base sigue siendo `presio` y el título actual de OpenAPI es `Presio API`.

## Instalación

Con Python 3.11 y el entorno del proyecto activado, desde la raíz del repositorio:

```bash
pip install -r apps/baruch-api/requirements.txt
```

Requiere una base MySQL accesible con las tablas `canonical_product`, `product` y `store`, además de sus relaciones. El esquema y las migraciones están documentados en el [README principal](../../README.md#esquema-y-migraciones).

## Configuración

`db.py` lee las siguientes variables del entorno del proceso:

| Variable | Descripción |
|---|---|
| `BARUCH_DB_HOST` | Host de MySQL; predeterminado `localhost` |
| `BARUCH_DB_USER` | Usuario; predeterminado `root` |
| `BARUCH_DB_PASSWORD` | Contraseña; configura un valor explícito para tu entorno |
| `BARUCH_DB_NAME` | Base de datos; predeterminado `presio` |

Ejemplo en PowerShell:

```powershell
$env:BARUCH_DB_HOST = "localhost"
$env:BARUCH_DB_USER = "baruch"
$env:BARUCH_DB_PASSWORD = "<tu-contraseña>"
$env:BARUCH_DB_NAME = "presio"
```

Usa los datos reales de tu instancia. La API no carga archivos `.env` automáticamente y no hay un `.env.example` en esta carpeta. En un alojamiento, configura estas variables en el entorno del servicio. Las conexiones del scraper y del procesamiento se configuran por separado.

## Ejecución

Desde la raíz del repositorio:

```bash
python -m uvicorn main:app --app-dir apps/baruch-api --reload --port 8000
```

O desde `apps/baruch-api`:

```bash
python -m uvicorn main:app --reload --port 8000
```

Los imports son relativos a esta carpeta de aplicación, por lo que debe estar en la ruta de importación. Al iniciar, la API conecta con MySQL y carga los nombres canónicos; si esa conexión falla, el arranque no termina correctamente.

- Servicio local: `http://localhost:8000`.
- Swagger UI: `http://localhost:8000/docs`.
- ReDoc: `http://localhost:8000/redoc`.

## Búsqueda

`GET /api/products/search?q=<texto>&limit=5`

| Parámetro | Restricción | Valor predeterminado |
|---|---|---|
| `q` | Obligatorio, al menos 2 caracteres | Ninguno |
| `limit` | Entero entre 1 y 20 | `5` |

```bash
curl "http://localhost:8000/api/products/search?q=laptop%20lenovo&limit=5"
```

Ejemplo de respuesta `200 OK` (datos ilustrativos):

```json
[
  { "id": 142, "name": "Laptop Lenovo IdeaPad 3 15.6", "score": 0.93 },
  { "id": 318, "name": "Laptop Lenovo V15 G4", "score": 0.81 }
]
```

La similitud se calcula con `token_sort_ratio(q.casefold(), name.casefold()) / 100`, redondeada a dos decimales. Los resultados se ordenan de mayor a menor puntuación. `score` mide similitud textual, no calidad del producto ni descuento.

No hay umbral mínimo, filtros de categoría ni paginación. Puede devolver nombres poco relevantes si no hay buenas coincidencias y devuelve `[]` si el caché está vacío. Los parámetros inválidos producen `422 Unprocessable Entity`.

Las sugerencias del frontend usan este mismo endpoint: no existe una ruta independiente de autocompletado. CompraInteligente solicita hasta 8 sugerencias y hasta 12 resultados en la búsqueda completa.

## Comparación

`GET /api/products/{canonical_id}/compare`

`canonical_id` es un entero obtenido, por ejemplo, de la búsqueda.

```bash
curl "http://localhost:8000/api/products/142/compare"
```

Ejemplo de respuesta `200 OK` (datos ilustrativos):

```json
{
  "canonical_id": 142,
  "name": "Laptop Lenovo IdeaPad 3 15.6",
  "image_url": null,
  "listings": [
    {
      "store": "Plaza Vea",
      "product_name": "Laptop Lenovo IdeaPad 3 15.6 8GB 256GB",
      "regular_price": 1899.0,
      "online_price": 1699.0,
      "discount_pct": 10.5,
      "currency": "PEN",
      "url": "https://www.plazavea.com.pe/ejemplo"
    }
  ]
}
```

- Solo incluye publicaciones con `match_status = 'auto_matched'`.
- `regular_price`, `online_price` y `discount_pct` pueden ser `null`. La URL procede de la base y también debe tratarse como potencialmente ausente según los datos.
- La consulta ordena por `online_price ASC`. En MySQL los valores `NULL` pueden aparecer primero: la primera fila no garantiza el menor precio efectivo. El frontend reordena usando el precio online o, si falta, el regular.
- Un canónico existente sin publicaciones elegibles devuelve `200` con `listings: []`. Una sola oferta también es válida; no garantiza cobertura entre varias tiendas.
- Un canónico inexistente devuelve `404 Not Found`. Un ID que no se pueda interpretar como entero produce `422`.

### Imagen del producto

La API selecciona la publicación de menor precio efectivo (`online_price`, o `regular_price` si el primero es `null`). Luego intenta leer la imagen de su página mediante metadatos `og:image`, `og:image:url` o `twitter:image`.

La lectura usa un timeout de 5 segundos y un máximo de 250 000 bytes de HTML. Una URL relativa de imagen se resuelve contra la URL del producto. Si no hay oferta, URL, metadatos o acceso a la página, `image_url` es `null`. No se prueban las otras ofertas si falla la seleccionada.

El resultado se guarda en un caché en memoria por URL de publicación, incluidos los fallos (`null`), sin caducidad. Reiniciar el proceso vacía ese caché. Las imágenes no se descargan ni se guardan en MySQL; el frontend carga la URL recibida y tiene una imagen de respaldo.

## Caché y vigencia de los datos

Al arrancar, `main.py` carga `id` y `name` de todos los canónicos en memoria. La búsqueda usa esa instantánea; después de crear o renombrar canónicos, reinicia el servicio. No existe un endpoint de refresco.

`/compare` lee las publicaciones y los precios desde MySQL en cada solicitud. Su vigencia depende del último scraping: la extracción de metadatos de imagen no actualiza los precios de la tienda. Cada proceso de la API mantiene sus propios cachés.

## CORS e integración

`main.py` permite actualmente estos orígenes exactos:

- `http://localhost:5173`
- `http://127.0.0.1:5173`
- `https://comprainteligente-cg7n.onrender.com`

La lista está en el código, no en una variable de entorno. Si cambia el dominio o puerto del frontend, actualiza la lista y reinicia o redespliega la API.

En CompraInteligente, configura `VITE_API_URL` con la URL base de esta API. En producción debe estar disponible durante la compilación del frontend y usar HTTPS cuando el sitio también use HTTPS.

## Despliegue

Ejemplo de comandos para un servicio que usa la raíz del repositorio como directorio de trabajo:

```bash
pip install -r apps/baruch-api/requirements.txt
python -m uvicorn main:app --app-dir apps/baruch-api --host 0.0.0.0 --port "$PORT"
```

El segundo comando usa la sintaxis de una shell Linux y requiere que el alojamiento defina `PORT`. Si la raíz del servicio es `apps/baruch-api`, instala con `pip install -r requirements.txt` y omite `--app-dir`. Configura las cuatro variables de MySQL y permite la conexión desde el servicio. No uses `--reload` en producción.

Estos comandos documentan la configuración necesaria; no confirman el estado de un despliegue concreto. No hay un endpoint de salud específico en el código actual.

## Estructura y comprobación

```text
apps/baruch-api/
├── main.py             # Aplicación, CORS y carga inicial del caché
├── db.py               # Conexión MySQL mediante variables de entorno
├── routes/
│   ├── __init__.py
│   └── products.py     # Búsqueda, comparación y metadatos de imágenes
├── requirements.txt
└── README.md
```

Para verificar el servicio, inicia con una base accesible, ejecuta una búsqueda de un producto conocido y consulta su comparación. Comprueba también una búsqueda inválida, un ID inexistente y un canónico sin ofertas. La integración completa requiere probar el frontend desde un origen permitido. Actualmente no hay una suite de pruebas de la API en esta carpeta.
