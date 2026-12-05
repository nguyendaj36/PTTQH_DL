from pathlib import Path
from datetime import datetime, timezone


ROOT = Path(__file__).resolve().parents[2]
RAW = ROOT / "data" / "raw"
PROCESSED = ROOT / "data" / "processed"
FIRST_YEAR = 2001
# Follow the calendar automatically. Source availability is checked again when
# raw data are prepared, so a delayed product cannot create an empty year.
LAST_YEAR = datetime.now(timezone.utc).year
# north, west, south, east. The window covers the fixed study boundaries.
ANALYSIS_BOUNDS = (24.0, 101.0, 7.5, 111.0)
RAIN_THRESHOLD = 50.0
HEAT_THRESHOLD = 35.0
STORM_DISTANCE_KM = 200.0
STORM_WIND_KT = 34.0
MIN_AREA_COVERAGE = 0.80
AREA_CRS = "EPSG:6933"
DISTANCE_CRS = "+proj=aeqd +lat_0=16 +lon_0=107 +datum=WGS84 +units=m +no_defs"
NATIONAL_ID = "VN"
CHIRPS_DATASET_URL = (
    "https://huggingface.co/datasets/aaguilar90/chirps-v3-daily-rnl/"
    "resolve/main/chirps-v3-daily-rnl.zarr/"
)
CHIRPS_MIRROR_PAGE = "https://huggingface.co/datasets/aaguilar90/chirps-v3-daily-rnl"
CHIRPS_CATALOG_URL = "https://cgiar-climate-data-hub.github.io/catalog/chirps-v3-daily/"
FLOOD_YEAR = 2020
FLOOD_MONTH = 10
FLOOD_IMAGE_TIME = "2020-10-13 10:57 UTC"
FLOOD_RAIN_FIRST = "2020-10-06"
FLOOD_RAIN_LAST = "2020-10-12"
FLOOD_PRODUCT = "EMSR472_AOI02_DEL_PRODUCT_r1_RTP01_v1"
FLOOD_BASE = (
    "https://cems-mapping-website.s3.eu-west-1.amazonaws.com/static/activations/EMSR472/"
)

SOURCES = {
    "rain": {
        "name": "CHIRPS v3.0 Final RNL (0,05°)",
        "url": "https://chc.ucsb.edu/data/chirps3",
        "access": CHIRPS_MIRROR_PAGE,
        "catalog": CHIRPS_CATALOG_URL,
        "download": CHIRPS_DATASET_URL,
    },
    "heat": {
        "name": "NASA POWER Daily T2M_MAX (MERRA-2, LST)",
        "url": "https://power.larc.nasa.gov/docs/services/api/temporal/daily/",
    },
    "storm": {
        "name": "NOAA NCEI IBTrACS v4r01, Tây Bắc Thái Bình Dương",
        "url": "https://www.ncei.noaa.gov/products/international-best-track-archive",
    },
    "boundary": {
        "name": "geoBoundaries v6, VNM ADM1",
        "url": "https://www.geoboundaries.org/api/v6/gbOpen/VNM/ADM1/",
    },
    "coast": {
        "name": "Natural Earth Coastline 1:10m",
        "url": "https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-coastline/",
    },
    "flood": {
        "name": "Copernicus EMS Rapid Mapping, EMSR472 AOI02 (Dong Ha)",
        "url": "https://mapping.emergency.copernicus.eu/activations/EMSR472/",
        "map": f"{FLOOD_BASE}{FLOOD_PRODUCT}.pdf",
    },
    "population": {
        "name": "WorldPop Việt Nam 2020, dân số ước tính theo ô 1 km",
        "url": "https://data.worldpop.org/GIS/Population/Global_2000_2020_1km/2020/VNM/",
    },
}
