"""WorldPop exposure and relative screening scores."""

import geopandas as gpd
import numpy as np
import pandas as pd
import rasterio
from rasterio.features import geometry_window
from rasterio.mask import mask
import shapely

from weather.settings import AREA_CRS, NATIONAL_ID


def population_by_province(population_path, provinces: gpd.GeoDataFrame) -> pd.DataFrame:
    with rasterio.open(population_path) as population:
        regions = provinces.to_crs(population.crs)
        estimates = []
        for shape in regions.geometry:
            pixels, _ = mask(population, [shape], indexes=1, crop=True, filled=False)
            estimates.append(float(pixels.sum()) if pixels.count() else np.nan)
    area = provinces.to_crs(AREA_CRS).geometry.area / 1e6
    return provinces[["region_id", "region"]].assign(
        population_2020=estimates, area_km2=area, population_density_2020=np.asarray(estimates) / area,
    )


def flood_population(population_path, flooded: gpd.GeoSeries) -> float:
    with rasterio.open(population_path) as population:
        flooded_shape = flooded.to_crs(population.crs).union_all()
        window = geometry_window(population, [flooded_shape])
        raster = population.read(1, window=window, masked=True)
        transform = population.window_transform(window)
        rows, cols = np.nonzero(~np.ma.getmaskarray(raster))
        left, top = transform * (cols, rows)
        right, bottom = transform * (cols + 1, rows + 1)
        boxes = shapely.box(left, bottom, right, top)
        touching = shapely.intersects(boxes, flooded_shape)
        cells = gpd.GeoSeries(boxes[touching], crs=population.crs).to_crs(AREA_CRS)
        patch = gpd.GeoSeries([flooded_shape], crs=population.crs).to_crs(AREA_CRS).iloc[0]
        shares = cells.intersection(patch).area / cells.area
        return float((raster.data[rows[touching], cols[touching]] * shares.to_numpy()).sum())


def priority_scores(annual: pd.DataFrame, population: pd.DataFrame) -> pd.DataFrame:
    indicators = annual.loc[annual["region_id"].ne(NATIONAL_ID)]
    result = indicators.groupby(["indicator", "region_id"], as_index=False).agg(
        frequency=("value", "mean"), n_years=("value", "count")
    ).merge(population, on="region_id", how="left")
    result = result.dropna(subset=["frequency", "population_density_2020"]).copy()
    for source, name in [("frequency", "frequency_rank"), ("population_density_2020", "density_rank")]:
        ranks = result.groupby("indicator")[source].rank(method="average")
        count = result.groupby("indicator")[source].transform("size")
        result[name] = (ranks - 0.5) / count
    result["score"] = 100 * (result["frequency_rank"] + result["density_rank"]) / 2
    result.loc[result["frequency"].eq(0), "score"] = 0
    result["priority"] = pd.cut(result["score"], [-1, 100 / 3, 200 / 3, 100],
                                labels=["Thấp", "Vừa", "Cao"])
    return result.sort_values(["indicator", "score"], ascending=[True, False])
